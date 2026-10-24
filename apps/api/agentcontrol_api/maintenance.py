"""Operational retention for Postgres control-plane logs.

    python -m agentcontrol_api.maintenance prune [--dry-run]

Run daily (Cloud Scheduler -> Cloud Run job using the control-api image). BigQuery
event retention is handled separately by table partition expiration (Terraform).
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from .config import get_settings
from .db import Database
from .models import AnalyticsEvent, PolicyDecision, SecurityEvent

SECURITY_EVENT_RETENTION_DAYS = 90


async def prune(dry_run: bool = False) -> dict[str, int]:
    settings = get_settings()
    db = Database(settings)
    now = datetime.now(UTC)
    targets = [
        (PolicyDecision, PolicyDecision.created_at, settings.policy_decision_retention_days),
        (SecurityEvent, SecurityEvent.created_at, SECURITY_EVENT_RETENTION_DAYS),
        # local analytics sink only (BigQuery uses partition expiration)
        (AnalyticsEvent, AnalyticsEvent.event_timestamp, settings.max_lookback_days),
    ]
    out: dict[str, int] = {}
    async with db.sessionmaker() as s:
        for model, col, days in targets:
            cutoff = now - timedelta(days=days)
            if dry_run:
                n = (await s.execute(select(func.count()).select_from(model).where(col < cutoff))).scalar_one()
            else:
                n = (await s.execute(delete(model).where(col < cutoff))).rowcount or 0
            out[model.__tablename__] = int(n)
        if not dry_run:
            await s.commit()
    await db.dispose()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["prune"])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    result = asyncio.run(prune(args.dry_run))
    print(("would delete " if args.dry_run else "deleted ") + ", ".join(f"{k}={v}" for k, v in result.items()))


if __name__ == "__main__":
    main()
