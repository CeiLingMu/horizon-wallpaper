"""Publish small, read-only Codex telemetry snapshots to local web wallpapers."""
import argparse
from datetime import date, datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unicodedata
if __package__:
    from .pricing import USAGE_PERIODS, estimate, period_costs
    from .displays import display_areas
    from .antigravity import AntigravityUsage
    from .ag_quota import DesktopQuota
    from .timing import Timing, start_control
else:
    from pricing import USAGE_PERIODS, estimate, period_costs
    from displays import display_areas
    from antigravity import AntigravityUsage
    from ag_quota import DesktopQuota
    from timing import Timing, start_control


HERE = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
PROJECT = "event-horizon-codex-telemetry"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def normalize(bucket, key="codex"):
    windows = []
    for slot in ("primary", "secondary"):
        row = bucket.get(slot) or {}
        used = row.get("usedPercent", row.get("used_percent"))
        if not isinstance(used, (float, int)) or not math.isfinite(used):
            continue
        windows.append({"slot": slot, "minutes": row.get("windowDurationMins", row.get("window_minutes")),
                        "left": min(100, max(0, 100 - used)), "reset": row.get("resetsAt", row.get("resets_at"))})
    name = bucket.get("limitName") or bucket.get("limit_name") or (key if key != "codex" else "")
    credits = bucket.get("credits") or {}
    credit_text = ""
    if credits.get("unlimited"):
        credit_text = "Unlimited credits"
    elif credits.get("hasCredits", credits.get("has_credits")) and credits.get("balance") is not None:
        credit_text = "Credit balance " + str(credits["balance"])
    return {"plan": bucket.get("planType") or bucket.get("plan_type") or "", "name": name,
            "windows": windows, "credits": credit_text}


def cli_path():
    path = shutil.which("codex.exe") or shutil.which("codex")
    if path or os.name != "nt":
        return path
    # A double-clicked launcher may have a different PATH from the Codex terminal.
    try:
        pkg = subprocess.check_output(["powershell", "-NoProfile", "-Command",
            "(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).InstallLocation"],
            creationflags=NO_WINDOW, timeout=12, text=True).strip()
        exe = Path(pkg) / "app" / "resources" / "codex.exe"
        return str(exe) if exe.is_file() else None
    except (OSError, subprocess.SubprocessError):
        return None


def read_account(exe):
    if not exe:
        return None
    with subprocess.Popen([exe, "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW) as proc:
        timer = threading.Timer(25, proc.kill)
        timer.start()
        def send(msg):
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()
        try:
            send({"id": 1, "method": "initialize", "params": {"clientInfo": {
                "name": "horizon_wallpaper", "version": "1.1", "title": "Horizon"}}})
            for line in proc.stdout:
                msg = json.loads(line)
                if msg.get("id") == 1 and "result" in msg:
                    send({"method": "initialized"})
                    send({"id": 2, "method": "account/rateLimits/read", "params": {"excludeResetCreditDetails": True}})
                elif msg.get("id") == 2:
                    result = msg.get("result")
                    if not isinstance(result, dict):
                        return None
                    pools = result.get("rateLimitsByLimitId") or {}
                    pools = dict(pools)
                    legacy = result.get("rateLimits")
                    if legacy:
                        pools.setdefault(legacy.get("limitId") or "codex", legacy)
                    ordered = sorted(pools.items(), key=lambda pair: (pair[0] != "codex", pair[0]))
                    return [normalize(pool, key) for key, pool in ordered if isinstance(pool, dict)]
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
    return None


class Account:
    def __init__(self):
        self.latest = None

    def poll(self, timing):
        exe = None
        while True:
            data = None
            try:
                exe = exe or cli_path()
                data = read_account(exe)
                if data:
                    self.latest = (int(time.time()), data)
            except OSError:
                exe = None
            except (ValueError, subprocess.SubprocessError):
                pass
            timing.wait(quota=True, maximum=None if data else 10)


def catalog():
    """Use the thread index for renamed titles and for sessions resumed on later dates."""
    dbs = sorted(HOME.glob("state_[0-9]*.sqlite"),
                 key=lambda path: int(path.stem.split("_")[-1]) if path.stem.split("_")[-1].isdigit() else 0,
                 reverse=True)
    found = {}
    total_tokens = None
    if dbs:
        try:
            db = sqlite3.connect(dbs[0].resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
            try:
                cols = {r[1] for r in db.execute("pragma table_info(threads)")}
                if "tokens_used" in cols:
                    total_tokens = db.execute("select coalesce(sum(tokens_used), 0) from threads").fetchone()[0]
                title = "coalesce(nullif(name,''),title)" if "name" in cols else "title"
                query = f"select rollout_path,{title},cwd from threads where archived=0 order by updated_at desc limit 120"
                for path, name, cwd in db.execute(query):
                    if path:
                        found[Path(path)] = (name, Path(cwd or "").name)
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            pass
    for offset in (0, 1):
        directory = HOME / "sessions" / (datetime.now() - timedelta(days=offset)).strftime("%Y/%m/%d")
        for file in directory.glob("*.jsonl"):
            found.setdefault(file, ("", ""))
    return found, total_tokens


class Session:
    def __init__(self):
        self.offset = 0
        self.active = None
        self.last = 0
        self.observed = 0
        self.total = None
        self.last_call = None
        self.model = None
        self.turn_models = {}
        self.pending_models = {}
        self.free_review_sessions = set()
        self.activity = {}
        self.limit = None
        self.title = ""

    def read(self, path, size, first_day):
        if size == self.offset:
            return
        if size < self.offset:
            self.__init__()
        with path.open("rb") as fh:
            fh.seek(self.offset)
            for raw in fh:
                if not raw.endswith(b"\n"):
                    break
                self.offset += len(raw)
                prefix = raw[:160]
                if not any(tag in prefix for tag in (b'"event_msg"', b'"token_usage_record"', b'"turn_context"', b'"session_meta"')):
                    continue
                try:
                    record = json.loads(raw)
                    ts = int(datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).timestamp())
                    p = record["payload"]
                    if record["type"] == "session_meta":
                        source = p.get("source")
                        if (p.get("account_scoped") is True and p.get("creator_account_id")
                                and p.get("model_provider") == "openai" and isinstance(source, dict)
                                and source.get("subagent") == {"other": "guardian"}):
                            session_id = p.get("session_id") or p.get("id")
                            if session_id:
                                self.free_review_sessions.add(session_id)
                    elif record["type"] == "turn_context":
                        self.model = p.get("model")
                        if p.get("turn_id") and self.model:
                            self.turn_models[p["turn_id"]] = self.model
                            for key, stamp, usage, sid in self.pending_models.pop(p["turn_id"], []):
                                self.add_usage(key, stamp, usage, self.model, first_day, sid)
                    elif record["type"] == "token_usage_record":
                        count = (p.get("usage") or {}).get("total_tokens")
                        if isinstance(count, int) and count >= 0:
                            self.last_call = count
                            key = p.get("response_id") or (record["timestamp"], count)
                            model = p.get("model") or (self.turn_models.get(p["turn_id"])
                                                       if p.get("turn_id") else self.model)
                            sid = p.get("session_id")
                            self.add_usage(key, ts, p["usage"], model, first_day, sid)
                            if not model and p.get("turn_id") and date.fromtimestamp(ts).toordinal() >= first_day:
                                self.pending_models.setdefault(p["turn_id"], []).append((key, ts, p["usage"], sid))
                    elif record["type"] == "event_msg":
                        self.event(p, ts, record["timestamp"], first_day)
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue

    def add_usage(self, key, ts, usage, model, first_day, session_id=None):
        self.observed = max(self.observed, ts)
        day = date.fromtimestamp(ts).toordinal()
        if day >= first_day:
            free = model == "codex-auto-review" and session_id in self.free_review_sessions
            usd = 0.0 if free else estimate(model, usage)
            events = self.activity.setdefault(day, {})
            if key not in events or events[key][1] is None:
                events[key] = (usage["total_tokens"], usd, model)

    def event(self, p, ts, stamp, first_day):
        kind = p.get("type")
        self.last = max(self.last, ts)
        if kind in ("task_started", "turn_started", "task_complete", "turn_complete", "user_message") or (
                kind == "token_count" and (p.get("info") or p.get("rate_limits"))):
            self.observed = max(self.observed, ts)
        if kind in ("task_started", "turn_started"):
            self.active = p.get("turn_id") or True
        elif kind in ("task_complete", "turn_complete", "turn_aborted", "turn_cancelled", "turn_failed"):
            if not p.get("turn_id") or self.active in (True, p.get("turn_id")):
                self.active = None
        elif kind == "user_message":
            self.title = " ".join(str(p.get("message") or "").split())[:72]
        elif kind == "token_count":
            info = p.get("info") or {}
            cumulative = (info.get("total_token_usage") or {}).get("total_tokens")
            if cumulative is not None and cumulative != self.total:
                count = (info.get("last_token_usage") or {}).get("total_tokens") or 0
                # Older clients only emit token_count. Newer ones also emit a per-response record.
                if self.last_call != count and count > 0:
                    self.add_usage((stamp, cumulative, count), ts, info["last_token_usage"], self.model, first_day)
                self.total = cumulative
            self.last_call = None
            limits = p.get("rate_limits")
            if limits:
                self.limit = (ts, [normalize(limits, limits.get("limit_id") or "codex")])


class Collector:
    def __init__(self):
        self.files = {}
        self.total_tokens = None
        self.sessions = {}
        self.history_paths = set()
        self.last_history_scan = 0
        self.antigravity = AntigravityUsage()

    def snapshot(self, account, quota_minutes=5):
        now = int(time.time())
        today = date.fromtimestamp(now).toordinal()
        first_day = today - max(USAGE_PERIODS) + 1
        midnight = datetime.combine(date.fromordinal(first_day), datetime.min.time()).timestamp()
        self.files, self.total_tokens = catalog()
        recent = []
        if now - self.last_history_scan >= 60:
            self.history_paths = {path for folder in ("sessions", "archived_sessions")
                                  for path in (HOME / folder).rglob("*.jsonl")}
            self.last_history_scan = now
        for path in self.history_paths.union(self.files):
            try:
                stat = path.stat()
                if stat.st_mtime >= midnight or path in self.files:
                    recent.append((stat.st_mtime, path, stat.st_size))
            except OSError:
                continue
        recent.sort(reverse=True)
        tasks, cached = [], None
        daily = {day: {} for day in range(first_day, today + 1)}
        keep = {}
        for i, (modified, path, size) in enumerate(recent):
            if i >= 3 and modified < midnight:
                break
            session = self.sessions.get(path) or Session()
            keep[path] = session
            try:
                session.read(path, size, first_day)
            except OSError:
                continue
            if path in self.files and session.active and now - max(session.last, modified) < 1800:
                title, project = self.files[path]
                label = " ".join((title or session.title).split())
                if not label or any("CJK" in unicodedata.name(c, "") for c in label):
                    context = project if project and project.isascii() else "Codex task"
                    label = f"{context} · {path.stem[-6:]}"
                tasks.append(label[:76])
            for day in list(session.activity):
                if day < first_day:
                    del session.activity[day]
                elif day <= today:
                    for key, row in session.activity[day].items():
                        # A fork can contain the same response without its original turn context.
                        if key not in daily[day] or daily[day][key][1] is None:
                            daily[day][key] = row
            if session.limit and (not cached or session.limit[0] > cached[0]):
                cached = session.limit
        self.sessions = keep
        direct = account.latest
        if direct and now - direct[0] <= quota_minutes * 60 + 60:
            at, groups = direct
            source = "Account usage"
        else:
            at, groups = max((s for s in [direct, cached, (0, [])] if s), key=lambda s:s[0])
            source = "Session snapshot"
        bars = [{"date": date.fromordinal(day).isoformat(), "tokens": sum(row[0] for row in events.values())}
                for day, events in daily.items()]
        costs = []
        for events in daily.values():
            responses = [row for row in events.values() if row[0] > 0]
            priced = [usd for _, usd, _ in responses if usd is not None]
            free_reviews = sum(1 for _, usd, model in responses if model == "codex-auto-review" and usd == 0)
            costs.append({"usd": math.fsum(priced), "priced": len(priced) - free_reviews,
                          "freeReviews": free_reviews, "skipped": len(responses) - len(priced),
                          "missingModels": {model or "unknown model" for _, usd, model in responses if usd is None}})
        readable = (HOME / "sessions").is_dir()
        estimates = period_costs(costs, date.fromordinal(today)) if readable or any(daily.values()) else None
        codex_at = max((s.observed for s in keep.values()), default=0)
        return {"at": now, "readable": readable, "tasks": tasks, "dailyUsage": bars,
                "codexAt": codex_at, "antigravity": self.antigravity.snapshot(now),
                "totalTokens": self.total_tokens, "costByDays": estimates,
                "quotaAt": at, "quotaSource": source, "groups": groups}


def retain_usage(current, previous, desktop=None):
    """Keep each provider's last readable fields through startup and failed reads."""
    result = current.copy()
    has_history = bool(current.get("codexAt"))
    has_index = current.get("totalTokens") is not None
    has_quota = any(g.get("windows") or g.get("credits") for g in current.get("groups", []))
    account_read = has_quota and current.get("quotaSource") == "Account usage"
    result["codexAvailable"] = has_history or has_index or account_read
    result["codexReadAt"] = current["at"] if has_index or has_history else previous.get("codexReadAt", 0)
    if has_quota:
        result["codexReadAt"] = max(result["codexReadAt"], current["quotaAt"])
    if not has_history:
        for key in ("codexAt", "dailyUsage", "tasks", "costByDays"):
            if key in previous:
                result[key] = previous[key]
    if not has_index:
        result["totalTokens"] = previous.get("totalTokens")
    if not has_quota or previous.get("quotaAt", 0) > current.get("quotaAt", 0):
        for key in ("quotaAt", "groups", "quotaSource"):
            if key in previous:
                result[key] = previous[key]
    if not current.get("antigravity"):
        result["antigravity"] = previous.get("antigravity")
    result["agAvailable"] = bool(current.get("antigravity"))
    # A fresh transcript does not imply a successful account quota refresh.
    cached = previous.get("agQuota")
    if desktop and desktop[2]:
        result["agQuota"] = {"at": desktop[0], "groups": desktop[2], "stale": False}
    elif cached:
        result["agQuota"] = dict(cached, stale=True)
    return result


def last_snapshot(targets):
    states = []
    prefix = "window.redshiftUpdate("
    for target in targets:
        try:
            raw = (target / "status.js").read_text(encoding="utf-8").strip()
            if raw.startswith(prefix) and raw.endswith(");"):
                state = json.loads(raw[len(prefix):-2])
                if isinstance(state, dict) and isinstance(state.get("at"), int):
                    states.append(state)
        except (OSError, ValueError):
            continue
    if not states:
        return {}
    last = max(states, key=lambda s: s["at"])
    # Older helpers published only one price. Keep it tied to its original period.
    for provider in (last, last.get("antigravity")):
        if isinstance(provider, dict):
            for days, key in (("7", "sevenDayCost"), ("30", "thirtyDayCost")):
                cost = provider.pop(key, None)
                if cost:
                    provider["costByDays"] = {**(provider.get("costByDays") or {}), days: cost}
    if "codexReadAt" not in last:
        last = retain_usage(last, {})
    return last


def steam_project():
    if os.name != "nt":
        return None
    import re
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        config = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
        libraries = [steam] + [Path(x.replace("\\\\", "\\")) for x in re.findall(r'"path"\s+"([^"]+)"', config)]
        for library in libraries:
            engine = library / "steamapps/common/wallpaper_engine"
            if (engine / "wallpaper64.exe").is_file() or (engine / "wallpaper32.exe").is_file():
                projects = engine / "projects/myprojects"
                legacy = projects / "redshift-codex-telemetry"
                return legacy if legacy.is_dir() else projects / PROJECT
    except (OSError, ValueError):
        pass
    return None


def publish(dest, state):
    target = dest / "status.js"
    tmp = target.with_suffix(".tmp")
    tmp.write_text("window.redshiftUpdate(" + json.dumps(state, ensure_ascii=True, separators=(",", ":")) + ");\n",
                   encoding="utf-8")
    os.replace(tmp, target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--project", type=Path, action="append")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    source = HERE / "Horizon"
    identity = hashlib.sha256(str(HERE).casefold().encode()).hexdigest()[:16]
    lock_path = Path(tempfile.gettempdir()) / ("redshift-" + identity + ".lock")
    stop_path = lock_path.with_suffix(".stop")
    if args.stop:
        stop_path.touch()
        if os.name == "nt" and lock_path.exists():
            import msvcrt
            deadline = time.monotonic() + 90
            with lock_path.open("a+b") as lock:
                while True:
                    lock.seek(0)
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            parser.error("The previous sync helper is still running.")
                        time.sleep(.25)
        return
    installed = steam_project()
    if args.install:
        if installed:
            if installed.exists():
                manifest = json.loads((installed / "project.json").read_text(encoding="utf-8-sig"))
                if manifest.get("title") not in ("Redshift · 红移 | Codex Telemetry", "Event Horizon · 事件视界 | Codex Telemetry", "Horizon"):
                    parser.error("Destination belongs to another project: " + str(installed))
            shutil.copytree(source, installed, dirs_exist_ok=True, ignore=shutil.ignore_patterns("status.js", "status.tmp"))
            if not (installed / "status.js").is_file():
                publish(installed, None)
            print("Installed:", installed)
        else:
            print("Steam project folder not found. Use the manual import instructions.")
        return
    targets = args.project or [source] + ([installed] if installed and installed.is_dir() else [])
    for target in targets:
        if not (target / "project.json").is_file():
            parser.error("Missing project.json: " + str(target))
    with lock_path.open("a+b") as lock:
        if os.name == "nt" and not args.once:
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
        if not args.once:
            stop_path.unlink(missing_ok=True)
        account = Account()
        desktop = DesktopQuota()
        timing = Timing()
        control = None
        if not args.once:
            control = start_control(timing)
            threading.Thread(target=account.poll, args=(timing,), daemon=True).start()
            threading.Thread(target=desktop.poll, args=(timing,), daemon=True).start()
        else:
            desktop.refresh()
        collector = Collector()
        previous = last_snapshot(targets)
        if not args.once:
            # Show the thread index immediately while the first history scan runs.
            _, total = catalog()
            if total is not None:
                early = retain_usage({"at": int(time.time()), "totalTokens": total}, previous)
                early["displayAreas"] = display_areas()
                early.update(timingControl=control, syncSeconds=timing.sync_seconds, quotaMinutes=timing.quota_minutes)
                for target in targets:
                    try:
                        publish(target, early)
                    except OSError:
                        pass
                previous = early
        while True:
            state = retain_usage(collector.snapshot(account, timing.quota_minutes), previous, desktop.latest)
            previous = state
            state["displayAreas"] = display_areas()
            state.update(timingControl=control, syncSeconds=timing.sync_seconds, quotaMinutes=timing.quota_minutes)
            for target in targets:
                try:
                    publish(target, state)
                except OSError:
                    if args.once:
                        raise
            if args.once or stop_path.exists():
                return
            timing.wait(stop=stop_path, maximum=None if state["codexAvailable"] else 2)
            if stop_path.exists():
                return


if __name__ == "__main__":
    main()
