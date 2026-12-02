"""Per-client, per-day, per-stage cost metering in SQLite.

Two rules learned in production:
  * Meter on ISSUE, not on success. A request that errors may still be billed, and a
    report that only counts successes under-reports spend.
  * The bucket key is (client, provider, operation, run, day, stage). An earlier version
    left `day` out of the writer's lookup, so every call re-updated the first row ever
    written and every windowed report was wrong. `stage` keeps a preview's calls apart
    from the real send's.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date
from typing import Dict, Iterator, List, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_call_log (
    client     TEXT NOT NULL,
    provider   TEXT NOT NULL,
    operation  TEXT NOT NULL,
    run_id     TEXT NOT NULL,
    day        TEXT NOT NULL,
    stage      TEXT NOT NULL,
    calls      INTEGER NOT NULL DEFAULT 0,
    cost       REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (client, provider, operation, run_id, day, stage)
)
"""


class CostMeter:
    """Records every provider call into one row per bucket."""

    def __init__(self, path: str = ":memory:", today: Optional[date] = None) -> None:
        self._db = sqlite3.connect(path)
        self._db.execute(_SCHEMA)
        self._today = today
        self.client = "system"
        self.stage = ""
        self.run_id = ""

    def set_day(self, day: date) -> None:
        """Pin the day (tests and the demo use this to simulate several days)."""
        self._today = day

    def _day(self) -> str:
        return (self._today or date.today()).isoformat()

    @contextmanager
    def stage_scope(self, stage: str) -> Iterator[None]:
        """Set the stage for a block and RESTORE the previous one on exit.

        Stages nest (a send can call a step that sets its own stage); clearing on exit
        would blank the outer stage for the rest of the run.
        """
        previous = self.stage
        self.stage = stage
        try:
            yield
        finally:
            self.stage = previous

    def log(self, provider: str, operation: str, cost: float, calls: int = 1) -> None:
        """Add calls and cost to the current bucket (upsert on the full key)."""
        key = (self.client, provider, operation, self.run_id, self._day(), self.stage)
        self._db.execute(
            "INSERT INTO api_call_log VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(client, provider, operation, run_id, day, stage) DO UPDATE SET "
            "calls = calls + excluded.calls, cost = cost + excluded.cost",
            (*key, calls, cost),
        )
        self._db.commit()

    def rows(self) -> List[Dict[str, object]]:
        """Every bucket, for reports and tests."""
        cur = self._db.execute(
            "SELECT client, provider, operation, run_id, day, stage, calls, cost "
            "FROM api_call_log ORDER BY day, client, stage, provider")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def breakdown(self, client: Optional[str] = None, day: Optional[str] = None,
                  stage_prefix: str = "") -> Dict[str, Dict[str, float]]:
        """Calls and cost per provider, filtered by client, day and stage prefix."""
        out: Dict[str, Dict[str, float]] = {}
        for r in self.rows():
            if client and r["client"] != client:
                continue
            if day and r["day"] != day:
                continue
            if stage_prefix and not str(r["stage"]).startswith(stage_prefix):
                continue
            slot = out.setdefault(str(r["provider"]), {"calls": 0, "cost": 0.0})
            slot["calls"] += int(r["calls"])
            slot["cost"] += float(r["cost"])
        return out

    def total(self, **filters: str) -> float:
        """Total cost for the same filters as `breakdown`."""
        return round(sum(v["cost"] for v in self.breakdown(**filters).values()), 6)
