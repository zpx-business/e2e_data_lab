"""台電電價表 collector.

Two supply paths, in order:
1. CSV override via TAIPOWER_RATE_TABLE, a directory containing
   tariff_versions.csv + tariff_tiers.csv in the bundled schema
   (version, effective_from, name, ...) / (version, season, customer_type,
   tier_no, min_kwh, max_kwh, rate_per_kwh).
2. Best-effort HTML table parse of the public 台電 tariff page
   (https://www.taipower.com.tw/). 台電's page markup changes without notice,
   so this path is best-effort only: anything unexpected yields to the seed.

Validation: tiers are contiguous per (season, customer_type) starting at tier
1, min_kwh chains to the previous max_kwh, rates are positive, and
season/customer_type are present.

Load: load_tariffs. Fallback: data/seed tariff CSVs.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
from pathlib import Path

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.config import SEED_DIR
from ingest.common import (
    SEED_TARIFF_TIERS,
    SEED_TARIFF_VERSIONS,
    fetch_text,
    log_run,
    read_csv,
)
from ingest.load_seed import load_tariffs

logger = logging.getLogger(__name__)

SOURCE = "taipower_rates"
DEFAULT_RATE_DIR = SEED_DIR
DEFAULT_TARIFF_PAGE = "https://www.taipower.com.tw/"
SEASONS = ("summer", "non_summer")
DEFAULT_CUSTOMER_TYPE = "工業低壓"

TIER_HEADER_RE = re.compile(r"(級距|度數|售電度數|用電量|kwh)")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _validate_tiers(tier_rows: list[dict[str, str]], version: str) -> None:
    """Raise ValueError if tiers are not contiguous or rates are not positive."""
    grouped: dict[tuple[str, str, str], list[tuple[int, float, float | None, float]]] = {}
    for row in tier_rows:
        version = (row.get("version") or "").strip()
        season = (row.get("season") or "").strip()
        customer_type = (row.get("customer_type") or DEFAULT_CUSTOMER_TYPE).strip()
        if not season or season not in SEASONS:
            raise ValueError(f"version {version}: missing or invalid season {season!r}")
        if not customer_type:
            raise ValueError(f"version {version}: missing customer_type")
        try:
            tier_no = int(row["tier_no"])
            min_kwh = float(row["min_kwh"])
            max_kwh = float(row["max_kwh"]) if row.get("max_kwh") not in (None, "") else None
            rate = float(row["rate_per_kwh"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"version {version}: bad tier row {row}: {exc}") from exc
        if rate <= 0:
            raise ValueError(f"version {version}: non-positive rate {rate}")
        grouped.setdefault((version, season, customer_type), []).append(
            (tier_no, min_kwh, max_kwh, rate)
        )

    for (version, season, customer_type), items in grouped.items():
        items.sort(key=lambda item: item[0])
        expected = 1
        prev_max: float | None = None
        for tier_no, min_kwh, max_kwh, _rate in items:
            if tier_no != expected:
                raise ValueError(
                    f"version {version} {season}/{customer_type}: tiers not contiguous at {tier_no}"
                )
            if prev_max is not None and min_kwh != prev_max:
                raise ValueError(
                    f"version {version} {season}/{customer_type}: tier {tier_no} min_kwh {min_kwh} "
                    f"does not chain to previous max_kwh {prev_max}"
                )
            prev_max = max_kwh if max_kwh is not None else float("inf")
            expected += 1


def _parse_html_tariffs(html: str) -> tuple[list[dict[str, str]], list[dict[str, str]]] | None:
    """Best-effort parse of the 台電 tariff page. Returns None if no
    usable tier table is found."""
    soup = BeautifulSoup(html, "html.parser")
    today = dt.date.today().isoformat()
    for table in soup.find_all("table"):
        raw_rows = [
            [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
            for tr in table.find_all("tr")
        ]
        rows = [r for r in raw_rows if any(cell != "" for cell in r)]
        if len(rows) < 3:
            continue
        header = " ".join(rows[0])
        if not TIER_HEADER_RE.search(header):
            continue
        season = "summer" if ("夏" in header or "summer" in header.lower()) else "non_summer"
        version_rows = [
            {
                "version": today,
                "effective_from": today,
                "name": "台電電價表（HTML 最佳努力解析，請驗證）",
                "fixed_fee_per_month": "0",
                "source_url": DEFAULT_TARIFF_PAGE,
                "notes": "best-effort HTML parse of the public tariff page",
            }
        ]
        tier_rows: list[dict[str, str]] = []
        tier_no = 0
        for cells in rows[1:]:
            numbers = [float(m.group()) for cell in cells for m in NUMBER_RE.finditer(cell)]
            if len(numbers) < 3:
                continue
            tier_no += 1
            tier_rows.append(
                {
                    "version": today,
                    "season": season,
                    "customer_type": DEFAULT_CUSTOMER_TYPE,
                    "tier_no": str(tier_no),
                    "min_kwh": str(numbers[0]),
                    "max_kwh": str(numbers[1]) if len(numbers) > 2 else "",
                    "rate_per_kwh": str(numbers[-1]),
                }
            )
        if tier_rows:
            _validate_tiers(tier_rows, today)
            return version_rows, tier_rows
    return None


def collect(db: Session, use_fallback: bool = True) -> dict:
    """Load tariff versions and tiers from the CSV override, the HTML page,
    or (on any failure) the seed files."""
    rate_dir = Path(os.getenv("TAIPOWER_RATE_TABLE", str(DEFAULT_RATE_DIR)))
    status = "success"
    message = ""

    with log_run(db, SOURCE) as run:
        version_rows: list[dict[str, str]] | None = None
        tier_rows: list[dict[str, str]] | None = None
        try:
            version_rows = read_csv(rate_dir / "tariff_versions.csv")
            tier_rows = read_csv(rate_dir / "tariff_tiers.csv")
            _validate_tiers(tier_rows, "(csv override)")
            logger.info("rates: loaded CSV override from %s", rate_dir)
        except Exception as exc:
            logger.warning("rates: CSV override unavailable: %s", exc)
            parsed = None
            try:
                parsed = _parse_html_tariffs(fetch_text(DEFAULT_TARIFF_PAGE))
            except Exception as exc2:
                logger.warning("rates: HTML parse unavailable: %s", exc2)
            if parsed is None:
                if not use_fallback:
                    raise
                status = "fallback"
                message = f"seed tariff CSVs (override/HTML unavailable: {exc})"
                version_rows = read_csv(SEED_TARIFF_VERSIONS)
                tier_rows = read_csv(SEED_TARIFF_TIERS)
                _validate_tiers(tier_rows, "(seed)")
                logger.info("rates: using seed tariff CSVs")
            else:
                version_rows, tier_rows = parsed
                logger.info("rates: loaded HTML-parsed tariffs from %s", DEFAULT_TARIFF_PAGE)

        versions, tiers = load_tariffs(db, version_rows, tier_rows)
        run.rows_written = versions + tiers
        run.status = status
        run.message = message

    return {"source": SOURCE, "status": run.status, "rows": run.rows_written, "message": run.message}
