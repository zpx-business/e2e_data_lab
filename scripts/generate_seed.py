"""Generate deterministic demo seed CSVs under ``data/seed``.

The numbers are a documented demonstration sample because the live open-data
endpoints are not reachable from every network. The collectors in ``ingest``
target the real sources and overwrite these rows when they succeed.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.config import SEED_DIR  # noqa: E402
from app.domain import CITIES  # noqa: E402

USAGE_SOURCE = "示範樣本（待接台電開放資料）"
WEATHER_SOURCE = "示範樣本（待接中央氣象署開放資料）"

# The real Taipower snapshot currently runs through 2026-09, so the demo
# weather series ends there too and every chart shares one timeline.
DEMO_END = (2026, 9)
MONTHS = [
    (year, month)
    for year in range(2023, 2027)
    for month in range(1, 13)
    if (year, month) <= DEMO_END
]

# Monthly industrial load in kWh, roughly the scale of these three industrial cities.
BASE_USAGE = {"TYN": 1.55e9, "TXG": 1.85e9, "KHH": 1.70e9}
GROWTH = {
    "TYN": {2023: 1.000, 2024: 1.032, 2025: 1.061, 2026: 1.086},
    "TXG": {2023: 1.000, 2024: 1.046, 2025: 1.087, 2026: 1.121},
    "KHH": {2023: 1.000, 2024: 1.021, 2025: 1.041, 2026: 1.058},
}
SEASON = {1: 0.92, 2: 0.88, 3: 0.95, 4: 0.97, 5: 1.02, 6: 1.10, 7: 1.16, 8: 1.15, 9: 1.08, 10: 1.00, 11: 0.95, 12: 0.93}

TEMP_MEAN = {"TYN": 22.5, "TXG": 23.2, "KHH": 25.0}
TEMP_AMP = {"TYN": 6.2, "TXG": 5.8, "KHH": 4.5}

TIERS = [(1, 0.0, 330.0), (2, 330.0, 700.0), (3, 700.0, 1500.0), (4, 1500.0, 3000.0), (5, 3000.0, None)]
RATES = {
    ("2023-04-01", "non_summer"): [1.85, 2.35, 2.95, 3.55, 4.05],
    ("2023-04-01", "summer"): [2.05, 2.65, 3.35, 4.05, 4.65],
    ("2024-10-16", "non_summer"): [1.98, 2.52, 3.16, 3.80, 4.34],
    ("2024-10-16", "summer"): [2.20, 2.84, 3.59, 4.34, 4.98],
}
VERSIONS = [
    ("2023-04-01", "2023-04-01", "示範工業電價（2023-04-01 版）", 0.0),
    ("2024-10-16", "2024-10-16", "示範工業電價（2024-10-16 版）", 0.0),
]
NOTE = "簡化示範級距，非台電正式公告；請以 ingest/taipower_rates.py 載入官方電價表。"


def usage_value(code: str, year: int, month: int) -> float:
    noise = 1.0 + 0.02 * math.sin((year * 12 + month) * 1.7 + len(code))
    return BASE_USAGE[code] * GROWTH[code][year] * SEASON[month] * noise


def temp_value(code: str, month: int) -> float:
    return TEMP_MEAN[code] - TEMP_AMP[code] * math.cos(2 * math.pi * (month - 1) / 12)


def rainfall_value(code: str, month: int) -> float:
    base = {"TYN": 150.0, "TXG": 140.0, "KHH": 160.0}[code]
    season = 1.6 if month in (5, 6, 7, 8, 9) else 0.7
    return round(base * season + 10 * math.sin(month), 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing real usage snapshot with the synthetic sample",
    )
    args = parser.parse_args()
    SEED_DIR.mkdir(parents=True, exist_ok=True)

    usage_path = SEED_DIR / "taipower_usage.csv"
    if args.force or not usage_path.exists():
        with usage_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["city", "year", "month", "sector", "usage_kwh", "source"])
            for city in CITIES:
                for year, month in MONTHS:
                    writer.writerow(
                        [city.name, year, month, "工業", round(usage_value(city.code, year, month), 0), USAGE_SOURCE]
                    )
    else:
        print(f"kept existing {usage_path} (real snapshot); pass --force to regenerate synthetic usage")

    with (SEED_DIR / "cwa_weather.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["city", "year", "month", "avg_temp_c", "rainfall_mm", "source"])
        for city in CITIES:
            for year, month in MONTHS:
                # A little inter-annual variation around the climatology.
                drift = 0.4 * math.sin((year - 2023) * 1.1 + month)
                writer.writerow(
                    [
                        city.name,
                        year,
                        month,
                        round(temp_value(city.code, month) + drift, 1),
                        rainfall_value(city.code, month),
                        WEATHER_SOURCE,
                    ]
                )

    with (SEED_DIR / "tariff_versions.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["version", "effective_from", "name", "fixed_fee_per_month", "source_url", "notes"])
        for version, effective, name, fixed in VERSIONS:
            writer.writerow([version, effective, name, fixed, "https://www.taipower.com.tw/", NOTE])

    with (SEED_DIR / "tariff_tiers.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["version", "season", "customer_type", "tier_no", "min_kwh", "max_kwh", "rate_per_kwh"])
        for version, _effective, _name, _fixed in VERSIONS:
            for season in ("non_summer", "summer"):
                for (tier_no, lo, hi), rate in zip(TIERS, RATES[(version, season)], strict=True):
                    writer.writerow([version, season, "工業低壓", tier_no, lo, "" if hi is None else hi, rate])

    print(f"seed written to {SEED_DIR}")


if __name__ == "__main__":
    main()
