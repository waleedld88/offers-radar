"""Logging of each collector run to collector_runs (shown on the dashboard status panel)."""
import logging
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone

from common import db

log = logging.getLogger("radar")


class RunStats:
    def __init__(self):
        self.items_found = 0
        self.items_new = 0
        self.notes: list[str] = []   # non-fatal problems, e.g. "snapchat layout changed for @x"


@contextmanager
def collector_run(name: str):
    """Record start/end/error. A failure is logged and swallowed so other collectors keep running."""
    stats = RunStats()
    row = db.client().table("collector_runs").insert({"collector": name}).execute().data[0]
    ok, error = True, None
    try:
        yield stats
    except Exception as exc:  # noqa: BLE001 - one source failing must not stop the rest
        ok, error = False, f"{type(exc).__name__}: {exc}"
        log.error("collector %s failed:\n%s", name, traceback.format_exc())
    if stats.notes:
        error = "; ".join(filter(None, [error, *stats.notes]))[:2000]
    db.client().table("collector_runs").update({
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "ok": ok, "items_found": stats.items_found, "items_new": stats.items_new, "error": error,
    }).eq("id", row["id"]).execute()
    log.info("%s: ok=%s found=%d new=%d %s", name, ok, stats.items_found, stats.items_new, error or "")
