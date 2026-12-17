"""Create tables and load the bundled seed data.

Usage:
    python scripts/init_db.py
    python scripts/init_db.py --reset   # drop every table first
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.database import Base, SessionLocal, engine  # noqa: E402
from ingest.load_seed import load_all  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="drop existing tables before creating")
    args = parser.parse_args()

    if args.reset:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        summary = load_all(db)
    print("database ready:", summary)


if __name__ == "__main__":
    main()
