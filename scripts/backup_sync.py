"""Backup, restore, sync, and verify for the dragon database.

Usage:
    python scripts/backup_sync.py dump --output /tmp/opencode/dragon_backup
    python scripts/backup_sync.py restore --input /tmp/opencode/dragon_backup/dragon.db --yes
    python scripts/backup_sync.py sync --target s3://bucket/dragon/ --dry-run
    python scripts/backup_sync.py verify --standby-url sqlite:////tmp/opencode/standby/dragon.db
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy.engine import make_url

from app.config import DATABASE_URL
from app.database import engine

TABLES = ("cities", "energy_usage", "weather_monthly", "tariff_versions", "tariff_tiers")


def _sqlite_db_path() -> Path | None:
    """Return the sqlite file path for DATABASE_URL, or None for other backends.

    ``make_url`` keeps a relative database path relative, which ``urlparse``
    would turn into ``/data/dragon.db`` for ``sqlite:///data/dragon.db``.
    """
    url = make_url(DATABASE_URL)
    if url.drivername.split("+")[0] != "sqlite":
        return None
    return Path(url.database) if url.database else None


def _plain_postgres_url() -> str:
    """pg_dump and pg_restore reject SQLAlchemy driver suffixes like +psycopg."""
    url = make_url(DATABASE_URL).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


def _require_command(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        print(f"error: required command not found: {name}", file=sys.stderr)
        sys.exit(2)
    return path


def _run(cmd: list[str], dry_run: bool = False) -> int:
    print(" ".join(cmd))
    if dry_run:
        return 0
    return subprocess.run(cmd).returncode


def cmd_dump(args: argparse.Namespace) -> None:
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = _sqlite_db_path()
    if db_path is None:
        _dump_postgres(output_dir)
        return
    if not db_path.exists():
        print(f"error: sqlite database not found: {db_path}", file=sys.stderr)
        sys.exit(1)
    target = output_dir / "dragon.db"
    sqlite3_bin = shutil.which("sqlite3")
    if sqlite3_bin is not None:
        # .backup uses the SQLite online backup API, safe against a live database.
        subprocess.run([sqlite3_bin, str(db_path), f".backup {target}"], check=True)
    else:
        shutil.copy2(db_path, target)
    print(f"dumped {db_path} -> {target}")


def _dump_postgres(output_dir: Path) -> None:
    _require_command("pg_dump")
    target = output_dir / "dragon.sql"
    subprocess.run(["pg_dump", _plain_postgres_url(), "-f", str(target)], check=True)
    print(f"dumped postgresql -> {target}")


def cmd_restore(args: argparse.Namespace) -> None:
    if not args.yes:
        print("error: restore is destructive; pass --yes to confirm", file=sys.stderr)
        sys.exit(2)
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"error: backup file not found: {input_path}", file=sys.stderr)
        sys.exit(1)
    db_path = _sqlite_db_path()
    if db_path is None:
        _restore_postgres(input_path)
        return
    engine.dispose()
    shutil.copy2(input_path, db_path)
    print(f"restored {input_path} -> {db_path}")


def _restore_postgres(input_path: Path) -> None:
    pg_restore = shutil.which("pg_restore")
    psql = shutil.which("psql")
    if pg_restore is None and psql is None:
        print("error: neither pg_restore nor psql is available for postgresql restore", file=sys.stderr)
        sys.exit(2)
    if pg_restore is not None:
        subprocess.run(["pg_restore", _plain_postgres_url(), str(input_path)], check=True)
    else:
        subprocess.run(["psql", _plain_postgres_url(), "-f", str(input_path)], check=True)
    print(f"restored postgresql from {input_path}")


def cmd_sync(args: argparse.Namespace) -> None:
    target = args.target
    if args.source is not None:
        source = Path(args.source)
    else:
        source = _sqlite_db_path()
    if source is None or not source.exists():
        print("error: no source database file to sync", file=sys.stderr)
        sys.exit(1)
    if target.startswith("s3://"):
        _require_command("aws")
        cmd = ["aws", "s3", "sync", str(source), target]
    elif target.startswith("gs://"):
        gcloud = shutil.which("gcloud")
        gsutil = shutil.which("gsutil")
        if gcloud is not None:
            cmd = ["gcloud", "storage", "cp", str(source), target]
        elif gsutil is not None:
            cmd = ["gsutil", "cp", str(source), target]
        else:
            print("error: neither gcloud nor gsutil is available for gs:// sync", file=sys.stderr)
            sys.exit(2)
    else:
        _require_command("rsync")
        cmd = ["rsync", "-av", str(source), target]
    _run(cmd, dry_run=args.dry_run)


def _table_counts(url: str) -> dict[str, int] | None:
    from sqlalchemy import create_engine, func, select

    from app.models import City, EnergyUsage, TariffTier, TariffVersion, WeatherMonthly

    models = {
        "cities": City,
        "energy_usage": EnergyUsage,
        "weather_monthly": WeatherMonthly,
        "tariff_versions": TariffVersion,
        "tariff_tiers": TariffTier,
    }
    try:
        eng = create_engine(url)
        with eng.connect() as conn:
            counts = {}
            for table in TABLES:
                counts[table] = int(conn.execute(select(func.count()).select_from(models[table])).scalar() or 0)
        eng.dispose()
    except Exception as exc:  # noqa: BLE001 - report any backend error as a verify failure
        print(f"error: cannot read {url}: {exc}", file=sys.stderr)
        return None
    return counts


def cmd_verify(args: argparse.Namespace) -> None:
    local = _table_counts(DATABASE_URL)
    standby = _table_counts(args.standby_url)
    if local is None or standby is None:
        print("FAIL: could not read local or standby database")
        sys.exit(1)
    ok = True
    for table in TABLES:
        left = local.get(table, 0)
        right = standby.get(table, 0)
        status = "OK" if left == right else "MISMATCH"
        if left != right:
            ok = False
        print(f"{table}: local={left} standby={right} {status}")
    if ok:
        print("PASS: local and standby row counts match")
    else:
        print("FAIL: local and standby row counts differ")
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_dump = sub.add_parser("dump", help="dump the local database to a directory")
    p_dump.add_argument("--output", required=True, help="output directory")
    p_dump.set_defaults(func=cmd_dump)

    p_restore = sub.add_parser("restore", help="restore the local database from a backup file (destructive)")
    p_restore.add_argument("--input", required=True, help="backup file to restore")
    p_restore.add_argument("--yes", action="store_true", help="confirm the destructive restore")
    p_restore.set_defaults(func=cmd_restore)

    p_sync = sub.add_parser("sync", help="sync a backup file to s3://, gs://, or rsync host:/path")
    p_sync.add_argument("--target", required=True, help="sync destination")
    p_sync.add_argument("--source", help="source file (defaults to the local database file)")
    p_sync.add_argument("--dry-run", action="store_true", help="print the command without running it")
    p_sync.set_defaults(func=cmd_sync)

    p_verify = sub.add_parser("verify", help="compare row counts between local and standby databases")
    p_verify.add_argument("--standby-url", required=True, help="standby database URL")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
