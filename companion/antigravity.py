"""Collect local usage recorded by the Antigravity desktop App."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path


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
            measured = bool(reported) and all(type(n) is int and n >= 0 for n in reported)
            index = row.get("step_index")
            key = index if type(index) is int else row["created_at"]
            steps[key] = at, sum(reported) if measured else None
    tokens, responses = Counter(), Counter()
    latest = 0
    for at, count in steps.values():
        latest = max(latest, at)
        day = date.fromtimestamp(at)
        responses[day] += 1
        if count is not None:
            tokens[day] += count
    return latest, tokens, responses


class AntigravityUsage:
    def __init__(self, root=None):
        self.brain = (root or Path.home() / ".gemini") / "antigravity" / "brain"
        self.files = {}

    def snapshot(self, now):
        tokens, responses = Counter(), Counter()
        observed = 0
        keep = {}
        for path in self.brain.glob("*/.system_generated/logs/transcript.jsonl"):
            try:
                stat = path.stat()
                stamp = (stat.st_mtime_ns, stat.st_size)
                cached = self.files.get(path)
                result = cached[1] if cached and cached[0] == stamp else read_transcript(path)
            except OSError:
                continue
            keep[path] = stamp, result
            at, counts, replies = result
            observed = max(observed, at)
            tokens.update(counts)
            responses.update(replies)
        self.files = keep
        if not observed:
            return None
        today = date.fromtimestamp(now)
        days = [today - timedelta(days=n) for n in reversed(range(30))]
        return {"observedAt": observed, "totalTokens": sum(tokens.values()) if tokens else None,
                "totalResponses": sum(responses.values()),
                "dailyUsage": [{"date": str(day), "tokens": tokens.get(day), "responses": responses[day]}
                               for day in days]}
