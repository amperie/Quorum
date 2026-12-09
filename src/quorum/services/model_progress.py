"""Constant-size completed-call counters plus currently waiting gateway attempts."""
from collections import Counter
from time import monotonic

from rich.panel import Panel
from rich.text import Text


class ModelProgress:
    def __init__(self):
        self.active = {}
        self.counts = Counter()
        self.statuses = Counter()

    def update(self, event):
        if event["started"]:
            self.active[event["key"]] = monotonic()
            return
        self.active.pop(event["key"], None)
        self.counts["attempts"] += 1
        self.counts["retries"] += event["attempt"] > 1
        self.counts["rate_limited"] += event.get("rate_limited", False)
        self.statuses[event["status"]] += 1
        if event["dispatched"]:
            self.counts["timed"] += 1
            self.counts["seconds"] += event["seconds"]
            self.counts["max_seconds"] = max(self.counts["max_seconds"], event["seconds"])
        for key in ("provider_seconds", "pacing_seconds", "input_tokens", "output_tokens"):
            self.counts[key] += max(0, event.get(key) or 0)
        self.counts["usage_calls"] += event.get("input_tokens") is not None and event.get("output_tokens") is not None

    def snapshot(self):
        return {**self.counts, "statuses": dict(self.statuses), "active": len(self.active),
                "oldest_seconds": monotonic() - min(self.active.values()) if self.active else 0}


def model_panel(rows, age=0):
    totals, statuses = Counter(), Counter()
    oldest = maximum = 0
    for row in rows:
        statuses.update(row.get("statuses", {}))
        totals.update({k: v for k, v in row.items() if k != "statuses"})
        maximum = max(maximum, row.get("max_seconds", 0))
        oldest = max(oldest, row.get("oldest_seconds", 0) + age if row.get("active") else 0)
    attempts, success = totals["attempts"], statuses["success"]
    failed = attempts - success
    ratio = success / attempts if attempts else 0
    filled = round(ratio * 16)
    meter = "[" + "=" * filled + "." * (16 - filled) + "]"
    def percent(n):
        return f"{100 * n / attempts:.1f}%" if attempts else "—"
    latency = f"{totals['seconds'] / totals['timed']:.2f}s avg / {maximum:.2f}s max" if totals["timed"] else "—"
    breakdown = ", ".join(f"{key}: {value}" for key, value in sorted(statuses.items()) if key != "success") or "none"
    text = Text(f"Success {meter} {percent(success)} | Attempts {attempts} | Failed {failed} ({percent(failed)}) | "
                f"Retries {totals['retries']} ({percent(totals['retries'])})\n"
                f"Waiting {totals['active']} | Oldest wait {oldest:.1f}s | Call latency {latency}\n"
                f"Provider {totals['provider_seconds']:.1f}s | Pacing {totals['pacing_seconds']:.1f}s | "
                f"Reported tokens in/out {totals['input_tokens']}/{totals['output_tokens']} "
                f"({totals['usage_calls']}/{attempts} attempts with full usage)\n"
                f"Failures: {breakdown} | Rate limited: {totals['rate_limited']}\n"
                "Attempts may recover on retry. Timing excludes retry backoff/storage; concurrent durations add.")
    return Panel(text, title="Model calls · observed gateway attempts", border_style="cyan")
