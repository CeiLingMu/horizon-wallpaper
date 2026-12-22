"""Collect local usage recorded by the Antigravity desktop App."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
import re

if __package__:
    from .pricing import USAGE_PERIODS, period_costs
else:
    from pricing import USAGE_PERIODS, period_costs


# USD per million uncached input, cached input and output tokens (2026-12-18).
# https://aistudio.google.com/docs/pricing
# https://cloud.google.com/model-garden/pricing
# https://platform.claude.com/docs/en/about-claude/pricing
RATES = {
    "gemini-4-carbon": (4, .20, 20),
    "gemini-4-neon": (3, .15, 15),
    "gemini-4-hydrogen": (1.50, .075, 7.50),
    "gemini-3.5-flash-lite": (.30, .03, 2.50),
    "gemini-3.1-flash-lite": (.25, .025, 1.50),
    "claude-sonnet-5.5": (2, .10, 10),
    "claude-opus-5.5": (4, .20, 20),
    "claude-sonnet-4.5": (3, .30, 15),
    "claude-sonnet-4.6": (3, .30, 15),
    "claude-opus-4.5": (5, .50, 25),
    "claude-opus-4.6": (5, .50, 25),
    "claude-opus-4.7": (5, .50, 25),
    "claude-opus-4.8": (5, .50, 25),
}


def model_name(row):
    name = row.get("model") or row.get("model_name") or row.get("modelName")
    if not isinstance(name, str) or len(name) > 100:
        return ""
    name = re.sub(r"[ _()]+", "-", name.lower().strip()).strip("-")
    name = re.sub(r"^models/", "", name)
    name = re.sub(r"-(?:low|medium|high|xhigh|extra|thinking|minimal)$", "", name)
    name = re.sub(r"^(claude-(?:sonnet|opus)-\d+)-(\d+)$", r"\1.\2", name)
    return name if re.fullmatch(r"[a-z0-9.-]+", name) else ""


def estimate(model, day, inputs, cached, outputs):
    # Transcript input_tokens excludes cache reads. Output already includes thinking.
    if model in ("gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.8-flash"):
        rates = (.75, .075, 3.75) if day < date(2027, 1, 1) else (1.50, .15, 7.50)
    elif model == "gemini-4-argon":
        rates = (2, .10, 10) if day < date(2026, 12, 1) else (4, .20, 20)
    elif model in ("gemini-3.1-pro", "gemini-3.1-pro-preview", "gemini-3.1-pro-preview-customtools"):
        rates = (4, .40, 18) if inputs + cached > 200_000 else (2, .20, 12)
    else:
        rates = RATES.get(model)
    if rates is None:
        return None
    return (inputs * rates[0] + cached * rates[1] + outputs * rates[2]) / 1_000_000


def timestamp(value):
    if not isinstance(value, str):
        return 0
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0


def read_transcript(path):
    steps = {}
    with path.open("rb") as stream:
        for line in stream:
            if b'PLANNER_RESPONSE' not in line or not line.endswith(b"\n"):
                continue
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(row, dict) or (row.get("type") or row.get("event")) != "PLANNER_RESPONSE":
                continue
            at = timestamp(row.get("created_at"))
            counters = [row.get(k) for k in ("input_tokens", "cache_read_tokens", "output_tokens")]
            reported = [n for n in counters if n is not None]
            if not at:
                continue
            measured = bool(reported) and all(type(n) is int and 0 <= n < 2**53 for n in reported)
            index = row.get("step_index")
            key = index if type(index) is int else row["created_at"]
            steps[key] = at, model_name(row), reported if measured else []
    tokens, responses = Counter(), Counter()
    costs = {}
    latest = 0
    for at, model, counts in steps.values():
        latest = max(latest, at)
        day = date.fromtimestamp(at)
        responses[day] += 1
        if counts:
            tokens[day] += sum(counts)
        usd = estimate(model, day, *counts) if len(counts) == 3 else None
        if day not in costs:
            costs[day] = ([], Counter())
        amounts, missing = costs[day]
        if usd is None:
            missing[model or "unknown model"] += 1
        else:
            amounts.append(usd)
    # Only daily summaries survive between scans of unchanged transcripts.
    costs = {day: (math.fsum(amounts), len(amounts), missing)
             for day, (amounts, missing) in costs.items()}
    return latest, tokens, responses, costs


class AntigravityUsage:
    def __init__(self, root=None):
        self.brain = (root or Path.home() / ".gemini") / "antigravity" / "brain"
        self.files = {}

    def snapshot(self, now):
        tokens, responses = Counter(), Counter()
        today = date.fromtimestamp(now)
        days = [today - timedelta(days=n) for n in reversed(range(max(USAGE_PERIODS)))]
        summaries = {day: {"usd": 0.0, "priced": 0, "skipped": 0, "missingModels": set()} for day in days}
        observed = 0
        keep = {}
        for folder in self.brain.glob("*/.system_generated/logs"):
            path = folder / "transcript.jsonl"
            if not path.is_file():
                path = folder / "transcript_full.jsonl"
            try:
                stat = path.stat()
                stamp = (stat.st_mtime_ns, stat.st_size)
                cached = self.files.get(path)
                result = cached[1] if cached and cached[0] == stamp else read_transcript(path)
            except OSError:
                continue
            keep[path] = stamp, result
            at, counts, replies, costs = result
            observed = max(observed, at)
            tokens.update(counts)
            responses.update(replies)
            for day, (usd, count, missing) in costs.items():
                if day in summaries:
                    summary = summaries[day]
                    summary["usd"] += usd
                    summary["priced"] += count
                    summary["skipped"] += sum(missing.values())
                    summary["missingModels"].update(missing)
        self.files = keep
        if not observed:
            return None
        return {"observedAt": observed, "totalTokens": sum(tokens.values()) if tokens else None,
                "costByDays": period_costs(list(summaries.values()), today),
                "totalResponses": sum(responses.values()),
                "dailyUsage": [{"date": str(day), "tokens": tokens.get(day), "responses": responses[day]}
                               for day in days]}
