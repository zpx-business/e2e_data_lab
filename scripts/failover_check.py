"""Read-only pre-failover gate.

Checks that the local primary and the standby are both reachable, that per-table
row counts match, and that the latest (year, month) of energy_usage matches.
Prints a clear PASS/FAIL plus the next manual step. Performs no writes.

Usage:
    python scripts/failover_check.py --standby-url sqlite:////tmp/opencode/standby/dragon.db
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config import DATABASE_URL
from app.models import City, EnergyUsage, TariffTier, TariffVersion, WeatherMonthly

TABLES = ("cities", "energy_usage", "weather_monthly", "tariff_versions", "tariff_tiers")
MODELS = {
    "cities": City,
    "energy_usage": EnergyUsage,
    "weather_monthly": WeatherMonthly,
    "tariff_versions": TariffVersion,
    "tariff_tiers": TariffTier,
}


def _sqlite_path(url: str) -> Path | None:
    parsed = make_url(url)
    if parsed.drivername.split("+")[0] != "sqlite":
        return None
    return Path(parsed.database) if parsed.database else None


def _reachable(url: str) -> bool:
    sqlite_path = _sqlite_path(url)
    if sqlite_path is not None and not sqlite_path.exists():
        return False
    try:
        engine = create_engine(url)
        with engine.connect() as conn:
            conn.execute(select(func.count()).select_from(City)).scalar()
        engine.dispose()
    except SQLAlchemyError:
        return False
    return True


def _read_standby(url: str):
    """Return (counts, latest_period) for a database, or None if unreadable.

    Read-only: never creates a missing sqlite file, never issues writes.
    """
    sqlite_path = _sqlite_path(url)
    if sqlite_path is not None and not sqlite_path.exists():
        return None
    try:
        engine = create_engine(url)
        with engine.connect() as conn:
            counts = {}
            for table in TABLES:
                counts[table] = int(conn.execute(select(func.count()).select_from(MODELS[table])).scalar() or 0)
            row = conn.execute(
                select(EnergyUsage.year, EnergyUsage.month)
                .order_by(EnergyUsage.year.desc(), EnergyUsage.month.desc())
                .limit(1)
            ).first()
        engine.dispose()
    except SQLAlchemyError:
        return None
    return counts, row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standby-url", required=True, help="standby database URL")
    args = parser.parse_args()

    standby = args.standby_url
    print("primary:  " + DATABASE_URL)
    print("standby:  " + standby)

    primary_ok = _reachable(DATABASE_URL)
    standby_ok = _reachable(standby)
    print("primary reachable:  " + str(primary_ok))
    print("standby reachable:  " + str(standby_ok))

    if not primary_ok or not standby_ok:
        print("FAIL: primary or standby is not reachable")
        print("next step: fix network or database connectivity before failing over")
        sys.exit(1)

    local = _read_standby(DATABASE_URL)
    remote = _read_standby(standby)
    if local is None or remote is None:
        print("FAIL: could not read tables from primary or standby")
        print("next step: check database connectivity and credentials")
        sys.exit(1)

    local_counts, local_latest = local
    remote_counts, remote_latest = remote

    match = True
    for table in TABLES:
        left = local_counts.get(table, 0)
        right = remote_counts.get(table, 0)
        status = "OK" if left == right else "MISMATCH"
        if left != right:
            match = False
        print(table + ": primary=" + str(left) + " standby=" + str(right) + " " + status)

    if local_latest and remote_latest:
        latest_match = (local_latest[0], local_latest[1]) == (remote_latest[0], remote_latest[1])
        latest_str = "OK" if latest_match else "MISMATCH"
        if not latest_match:
            match = False
        print("latest period: primary=" + str(local_latest[0]) + "-" + str(local_latest[1]).zfill(2) +
              " standby=" + str(remote_latest[0]) + "-" + str(remote_latest[1]).zfill(2) + " " + latest_str)
    else:
        print("latest period: missing data on one side")
        match = False

    if match:
        print("PASS: pre-failover checks passed")
        print("next step: promote the standby and point the application at its DATABASE_URL")
    else:
        print("FAIL: pre-failover checks failed")
        print("next step: re-sync the standby with scripts/backup_sync.py sync, then re-run this check")
        sys.exit(1)


if __name__ == "__main__":
    main()
