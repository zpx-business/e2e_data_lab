"""Run all ingestion collectors and print a summary table.

Usage from the project root:

    python -m ingest.run_all --source all
    python -m ingest.run_all --source usage --no-fallback

--no-fallback makes a collector raise instead of falling back to seed data.
"""

from __future__ import annotations

import argparse
import logging
import sys

from app.database import Base, engine, SessionLocal
from ingest.cwa_weather import collect as collect_weather
from ingest.taipower_rates import collect as collect_rates
from ingest.taipower_usage import collect as collect_usage

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("run_all")

COLLECTORS = {
    "usage": collect_usage,
    "rates": collect_rates,
    "weather": collect_weather,
}
ALL_SOURCES = ("usage", "rates", "weather")


def print_summary(results: list[dict]) -> None:
    width_source = max(len(result["source"]) for result in results)
    print("source" + " " * (width_source - 6) + "  status    rows")
    for result in results:
        print(
            result["source"]
            + " " * (width_source - len(result["source"]))
            + f"  {result['status']:<9} {result['rows']}"
        )
        if result["message"]:
            print("     " + " " * (width_source - 6) + f"  message: {result['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ingestion collectors.")
    parser.add_argument(
        "--source",
        choices=["all", "usage", "rates", "weather"],
        default="all",
        help="Which collector to run (default: all).",
    )
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="Raise on source failure instead of falling back to seed data.",
    )
    args = parser.parse_args(argv)

    Base.metadata.create_all(bind=engine)

    sources = ALL_SOURCES if args.source == "all" else (args.source,)
    use_fallback = not args.no_fallback

    results: list[dict] = []
    for name in sources:
        db = SessionLocal()
        try:
            result = COLLECTORS[name](db, use_fallback=use_fallback)
        finally:
            db.close()
        results.append(result)

    print_summary(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
