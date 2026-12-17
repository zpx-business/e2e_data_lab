"""台電縣市別工業用電統計 collector.

Real source resource:
    https://service.taipower.com.tw/data/opendata/apply/file/d007012/001.csv
    (data.gov.tw dataset 29935)

The dataset covers every use type in one file, so this collector keeps only
rows whose 用電性質 is 工業. That filter is a hard requirement: the project
must not treat 住宅 (residential) or 服務業 (service) load as industrial load.

Fields in the source file: 年月, 縣市, 用電性質, 售電量(度), 用電佔比(%).
年月 is a Republic of China year plus month, for example 11509 is 115 年 09 月
(2026-09). 售電量 may carry thousands separators. Set TAIPOWER_USAGE_URL to a
different resource to override the default.
"""

from __future__ import annotations

import logging
import os
import re

from sqlalchemy.orm import Session

from app.config import SEED_DIR
from app.domain import DATA_YEAR_MAX, DATA_YEAR_MIN, normalize_city
from ingest.common import (
    MAX_USAGE_KWH,
    fetch_text,
    log_run,
    parse_text,
    read_csv,
)
from ingest.load_seed import load_cities, load_usage

logger = logging.getLogger(__name__)

SOURCE = "taipower_usage"
DEFAULT_URL = "https://service.taipower.com.tw/data/opendata/apply/file/d007012/001.csv"
SEED_FILE = SEED_DIR / "taipower_usage.csv"
SOURCE_LABEL = "data.gov.tw 29935 台電各縣市用電統計（工業）"
INDUSTRIAL = "工業"

CITY_KEYS = ("city", "縣市", "城市", "county")
PERIOD_KEYS = ("年月", "period", "yyyymm", "年月別")
YEAR_KEYS = ("year", "年度", "年")
MONTH_KEYS = ("month", "月份", "月")
USAGE_KEYS = ("usage_kwh", "售電量(度)", "售電量（度）", "售電度數", "kwh", "用電量")
SECTOR_KEYS = ("sector", "用電性質", "部門")


def _first(row: dict[str, str], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = row.get(key)
        if value is not None and value.strip() != "":
            return value.strip()
    return None


def _roc_to_gregorian(value: int) -> int:
    return value + 1911 if value < 1000 else value


def _parse_period(row: dict[str, str]) -> tuple[int, int] | None:
    """Return a Gregorian (year, month) from a combined or split period field."""
    raw = _first(row, PERIOD_KEYS)
    if raw:
        if "-" in raw or "/" in raw:
            parts = re.split(r"[-/]", raw)
            if len(parts) >= 2:
                return _roc_to_gregorian(int(parts[0])), int(parts[1])
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 6:  # 202609
            return int(digits[:4]), int(digits[4:])
        if len(digits) == 5:  # 11509 -> ROC 115 + month 09
            return _roc_to_gregorian(int(digits[:3])), int(digits[3:])
        if len(digits) == 4:  # 9901 -> ROC 99 + month 01
            return _roc_to_gregorian(int(digits[:2])), int(digits[2:])

    year_raw = _first(row, YEAR_KEYS)
    month_raw = _first(row, MONTH_KEYS)
    if year_raw and month_raw:
        return _roc_to_gregorian(int(float(year_raw))), int(float(month_raw))
    return None


def _clean_rows(raw: list[dict[str, str]]) -> list[dict[str, str]]:
    """Keep industrial rows for the target cities, normalise, and de-duplicate."""
    cleaned: list[dict[str, str]] = []
    seen: set[tuple[str, int, int, str]] = set()
    for row in raw:
        sector_raw = _first(row, SECTOR_KEYS) or ""
        if INDUSTRIAL not in sector_raw:
            continue  # never load residential, service, or agricultural load as industry
        city = normalize_city(_first(row, CITY_KEYS))
        if city is None:
            continue
        period = _parse_period(row)
        if period is None:
            continue
        year, month = period
        if not (DATA_YEAR_MIN <= year <= DATA_YEAR_MAX) or not (1 <= month <= 12):
            continue
        usage_raw = _first(row, USAGE_KEYS)
        if usage_raw is None:
            continue
        try:
            usage = float(usage_raw.replace(",", "").replace(" ", ""))
        except ValueError:
            logger.debug("usage: dropping unparseable usage %r", usage_raw)
            continue
        if usage <= 0 or usage > MAX_USAGE_KWH:
            logger.debug("usage: dropping non-positive/absurd usage %s", usage)
            continue
        key = (city.code, year, month, INDUSTRIAL)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(
            {
                "city": city.name,
                "year": year,
                "month": month,
                "sector": INDUSTRIAL,
                "usage_kwh": format(usage, ".6f"),
                "source": SOURCE_LABEL,
            }
        )
    return cleaned


def collect(db: Session, use_fallback: bool = True) -> dict:
    """Collect county-level industrial electricity usage.

    Returns a summary dict with source, status, rows and message.
    """
    url = os.getenv("TAIPOWER_USAGE_URL", DEFAULT_URL)
    status = "success"
    message = ""
    rows_written = 0

    with log_run(db, SOURCE) as run:
        try:
            rows = _clean_rows(parse_text(fetch_text(url)))
            if not rows:
                raise ValueError("live fetch yielded 0 industrial rows")
            logger.info("usage: loaded %d industrial rows from %s", len(rows), url)
        except Exception as exc:
            reason = f"fetch/parse failed: {exc}"
            logger.warning("usage: %s", reason)
            if not use_fallback:
                raise
            status = "fallback"
            message = reason
            rows = _clean_rows(read_csv(SEED_FILE))
            logger.info("usage: fell back to seed %s (%d rows)", SEED_FILE, len(rows))

        cities = load_cities(db)
        rows_written = load_usage(db, cities, rows)
        run.rows_written = rows_written
        run.status = status
        run.message = message

    return {"source": SOURCE, "status": run.status, "rows": run.rows_written, "message": run.message}
