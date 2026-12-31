"""Read Antigravity quota through the signed-in CLI or the local desktop App.

Never publish raw replies, local service metadata, account IDs or error bodies.
"""
import ctypes
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import time

_PATH = "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary"
_BODY = json.dumps({"metadata": {"ideName": "antigravity", "extensionName": "antigravity",
                                "ideVersion": "unknown", "locale": "en"}}).encode("ascii")
_MAX_REPLY = 1024 * 1024


def reset_time(raw):
    if isinstance(raw, dict):
        raw = raw.get("seconds")
    try:
        if isinstance(raw, str) and not raw.isdigit():
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                return None
            raw = stamp.timestamp()
        seconds = int(raw)
        if seconds >= 10**12:
            seconds //= 1000
        if 0 < seconds < 253402300800:
            return seconds
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def parse_summary(data):
    """Normalize only measured percentage buckets; do not infer from transcripts."""
    if not isinstance(data, dict):
        return []
    summary = data.get("response", data)
    if not isinstance(summary, dict) or not isinstance(summary.get("groups"), list):
        return []
    groups = []
    for group in summary["groups"]:
        if not isinstance(group, dict) or not isinstance(group.get("buckets"), list):
            continue
        windows = {}
        family = ""
        for bucket in group["buckets"]:
            if not isinstance(bucket, dict) or bucket.get("disabled"):
                continue
            key = str(bucket.get("bucketId") or bucket.get("id") or "").lower()
            window = str(bucket.get("window") or bucket.get("displayName") or "").lower()
            label = key + " " + window
            if re.search(r"\b(weekly|week|7[- ]?days?|7d)\b", label):
                minutes = 10080
            elif re.search(r"\b(5[- ]?h(ours?)?|five[- ]?hours?|300m)\b", label):
                minutes = 300
            else:
                continue
            remaining = bucket.get("remaining")
            if not isinstance(remaining, dict):
                remaining = {}
            fraction = remaining.get("remainingFraction", bucket.get("remainingFraction", bucket.get("remaining_fraction")))
            if type(fraction) not in (float, int) or not 0 <= fraction <= 1:
                continue
            left = round(fraction * 100, 1)
            reset = reset_time(bucket.get("resetTime") or remaining.get("resetTime") or bucket.get("reset_time"))
            if minutes not in windows or left < windows[minutes]["left"]:
                windows[minutes] = {"slot": "primary" if minutes == 300 else "secondary",
                                    "minutes": minutes, "left": left, "reset": reset}
            if key.startswith("gemini"):
                family = "Gemini"
            elif key.startswith("3p"):
                family = "Claude / GPT"
        if not windows:
            continue
        name = group.get("displayName") or group.get("name")
        if not isinstance(name, str) or "@" in name or not name.strip():
            name = family or "Antigravity"
        name = re.sub(r"\s+models?$", "", " ".join(name.split()), flags=re.I)[:48]
        if re.fullmatch(r"claude (?:and|&|/|\+) gpt", name, re.I):
            name = "Claude / GPT"
        groups.append({"name": name, "windows": [windows[m] for m in sorted(windows)]})
    return groups


# Match the App's own server only. Its per-launch IPC header, if required,
# stays inside the local helper and is never written to a file or diagnostic.
_APP = r"""
$ErrorActionPreference = 'Stop'
$apps = @(Get-Process -Name 'Antigravity','Antigravity App' -ErrorAction SilentlyContinue)
if (!$apps.Count) { 'closed'; exit 0 }
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$found = @()
foreach ($worker in @(Get-Process -Name 'language_server','language_server_windows_x64','language_server_windows_arm64','language-server' -ErrorAction SilentlyContinue)) {
    if (!$worker.Path) { continue }
    $parent = $apps | Where-Object { $_.Path -and $worker.Path.StartsWith(
        [IO.Path]::GetDirectoryName($_.Path) + '\', [StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $worker.Id)
    if (!$parent -and $proc.ParentProcessId -notin $apps.Id) { continue }
    if (!$proc -or (Invoke-CimMethod -InputObject $proc -MethodName GetOwnerSid).Sid -ne $sid) { continue }
    if ($proc.CommandLine -match '--app_data_dir[= ]+"?antigravity-ide') { continue }
    $nonce = ''
    if ($proc.CommandLine -match '(?:^|\s)--csrf_token(?:=|\s+)"?([A-Za-z0-9._~+/=-]{1,512})') {
        $nonce = $Matches[1]
    }
    $found += @{pid=$worker.Id; localHeader=$nonce}
}
if (!$found.Count) { 'no_service'; exit 0 }
ConvertTo-Json -InputObject $found -Compress
"""


def app_services():
    if os.name != "nt":
        return "windows_only", []
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    proc = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", _APP],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        return "discovery_error", []
    raw = proc.stdout.decode("ascii").strip()
    if raw in ("closed", "no_service"):
        return raw, []
    return "found", json.loads(raw)


def endpoints(pid, established=False):
    """Windows IP Helper: only IPv4 loopback sockets owned by this App process."""
    table = ctypes.windll.iphlpapi.GetExtendedTcpTable
    length = ctypes.c_ulong()
    kind = 4 if established else 3  # TCP_TABLE_OWNER_PID_CONNECTIONS / LISTENER
    for _ in range(4):
        buf = ctypes.create_string_buffer(length.value) if length.value else None
        code = table(buf, ctypes.byref(length), False, socket.AF_INET, kind, 0)
        if code == 122:  # table grew
            continue
        if code or not buf:
            raise OSError("Cannot read local App endpoints")
        rows = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))
        found = set()
        for i in range(rows[0]):
            state, address, port, peer, remote, owner = rows[1+6*i:7+6*i]
            if owner != pid or address != 0x0100007f:
                continue
            if established and (state != 5 or peer != 0x0100007f):
                continue
            found.add((socket.ntohs(port & 65535), socket.ntohs(remote & 65535) if established else 0))
        return found
    return set()


def query(pid, port, header):
    # App certificates are ephemeral. Verify the actual connected socket's
    # owning process before sending any request. No redirects, proxy or HTTP.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=2.5, context=context)
    try:
        conn.connect()
        if (port, conn.sock.getsockname()[1]) not in endpoints(pid, established=True):
            return "owner_mismatch", []
        headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
        if header:
            headers["X-Codeium-Csrf-Token"] = header
        conn.request("POST", _PATH, _BODY, headers)
        reply = conn.getresponse()
        if reply.status in (401, 403):
            return "not_authorized", []
        if reply.status != 200:
            return "http_" + str(reply.status), []
        data = reply.read(_MAX_REPLY + 1)
        if len(data) > _MAX_REPLY:
            return "unexpected_reply", []
        groups = parse_summary(json.loads(data))
        return ("ok" if groups else "no_percentages"), groups
    finally:
        conn.close()


def read_desktop():
    try:
        status, services = app_services()
        if not services:
            return status, []
        result = "no_listener"
        deadline = time.monotonic() + 10
        for service in services:
            pid = service["pid"]
            for port, _ in sorted(endpoints(pid)):
                if time.monotonic() >= deadline:
                    return result, []
                try:
                    code, groups = query(pid, port, service["localHeader"])
                except (OSError, http.client.HTTPException, ValueError):
                    if result == "no_listener":
                        result = "not_ready"
                    continue
                if groups:
                    return code, groups
                if result not in ("not_authorized", "no_percentages"):
                    result = code
        return result, []
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError, subprocess.SubprocessError):
        return "discovery_error", []


def parse_cli_usage(payload):
    # "response" is a human-readable table. Only consume structured usage data.
    if not isinstance(payload, dict) or payload.get("status") != "SUCCESS":
        return []
    command = payload.get("command")
    if not isinstance(command, dict) or command.get("name") != "usage":
        return []
    return parse_summary(command.get("data"))


def read_quota():
    # The bundled CLI is often absent from the Windows Startup shortcut's PATH.
    if os.name == "nt":
        paths = [Path.home() / ".gemini/bin/agy.exe"]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            paths.append(Path(local) / "agy/bin/agy.exe")
        for exe in paths:
            if not exe.is_file():
                continue
            try:
                proc = subprocess.run([str(exe), "usage", "--json"], cwd=exe.parent,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, timeout=30,
                                      creationflags=subprocess.CREATE_NO_WINDOW)
                if proc.returncode == 0 and 0 < len(proc.stdout) <= _MAX_REPLY:
                    groups = parse_cli_usage(json.loads(proc.stdout))
                    if groups:
                        return "ok", groups
            except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
                pass
            break
    return read_desktop()


class DesktopQuota:
    def __init__(self):
        self.latest = None

    def refresh(self):
        status, groups = read_quota()
        self.latest = (int(time.time()), status, groups)
        return status

    def poll(self, timing):
        while True:
            status = self.refresh()
            if status == "closed" and os.name == "nt":
                # Skip frequent process checks before the App is installed.
                # Periodically recheck even if it uses a custom profile path.
                profile = Path(os.getenv("APPDATA", "")) / "Antigravity"
                for _ in range(8):
                    if profile.is_dir():
                        break
                    timing.wait(quota=True, maximum=15)
            timing.wait(quota=True, maximum=None if status == "ok" else 30)


if __name__ == "__main__":
    status, groups = read_quota()
    print("Horizon / Antigravity:", status)
    for index, group in enumerate(groups, 1):
        print("Group", index, "|", " | ".join(
            "{}: {}% left, reset {}".format("5h" if w["minutes"] == 300 else "weekly", w["left"],
                datetime.fromtimestamp(w["reset"]).strftime("%Y-%m-%d %H:%M") if w["reset"] else "unknown")
            for w in group["windows"]))
    if not groups:
        if status == "closed":
            print("The Antigravity desktop App was not detected.")
        elif status in ("no_service", "no_listener", "not_ready"):
            print("The App was found but its local quota service is not ready.")
        elif status == "no_percentages":
            print("The App replied without supported 5-hour or weekly percentages.")
        print("Check agy usage --json or open the signed-in desktop App's Settings > Usage, then retry.")
    raise SystemExit(0 if groups else 1)
