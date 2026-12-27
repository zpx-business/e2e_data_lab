"""Idempotent loaders that move seed CSVs into the relational model.

Every loader can run repeatedly: rows are matched on their natural key and
updated in place, so a collector can re-run without duplicating history.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import SEED_DIR
from app.domain import CITIES, normalize_city
from app.models import City, EnergyUsage, TariffTier, TariffVersion, WeatherMonthly


def _read(name: str) -> list[dict[str, str]]:
    path = Path(SEED_DIR) / name
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_cities(db: Session) -> dict[str, City]:
    existing = {city.code: city for city in db.scalars(select(City))}
    for spec in CITIES:
        city = existing.get(spec.code)
        if city is None:
            city = City(code=spec.code, name=spec.name, region=spec.region)
            db.add(city)
            existing[spec.code] = city
        else:
            city.name = spec.name
            city.region = spec.region
    db.flush()
    return existing


def load_usage(db: Session, cities: dict[str, City], rows: list[dict[str, str]] | None = None) -> int:
    rows = rows if rows is not None else _read("taipower_usage.csv")
    written = 0
    for row in rows:
        city = normalize_city(row["city"])
        if city is None:
            continue
        city_model = cities[city.code]
        year, month = int(row["year"]), int(row["month"])
        sector = row.get("sector") or "工業"
        usage = db.scalar(
            select(EnergyUsage).where(
                EnergyUsage.city_id == city_model.id,
                EnergyUsage.year == year,
                EnergyUsage.month == month,
                EnergyUsage.sector == sector,
            )
        )
        if usage is None:
            usage = EnergyUsage(city_id=city_model.id, year=year, month=month, sector=sector)
            db.add(usage)
        usage.usage_kwh = float(row["usage_kwh"])
        usage.source = row.get("source", "")
        written += 1
    db.flush()
    return written


def load_weather(db: Session, cities: dict[str, City], rows: list[dict[str, str]] | None = None) -> int:
    default_source = ""
    if rows is None:
        summary_path = Path(SEED_DIR) / "weather_summary.csv"
        if summary_path.exists():
            rows = _read("weather_summary.csv")
            default_source = "月氣象彙整資料（weather_summary.csv）"
        else:
            rows = _read("cwa_weather.csv")
    written = 0
    for row in rows:
        city = normalize_city(row["city"])
        if city is None:
            continue
        city_model = cities[city.code]
        year, month = int(row["year"]), int(row["month"])
        weather = db.scalar(
            select(WeatherMonthly).where(
                WeatherMonthly.city_id == city_model.id,
                WeatherMonthly.year == year,
                WeatherMonthly.month == month,
            )
        )
        if weather is None:
            weather = WeatherMonthly(city_id=city_model.id, year=year, month=month)
            db.add(weather)
        weather.avg_temp_c = float(row["avg_temp_c"])
        weather.rainfall_mm = float(row["rainfall_mm"]) if row.get("rainfall_mm") not in (None, "") else None
        weather.source = row.get("source") or default_source
        written += 1
    db.flush()
    return written


def load_tariffs(
    db: Session,
    version_rows: list[dict[str, str]] | None = None,
    tier_rows: list[dict[str, str]] | None = None,
) -> tuple[int, int]:
    version_rows = version_rows if version_rows is not None else _read("tariff_versions.csv")
    tier_rows = tier_rows if tier_rows is not None else _read("tariff_tiers.csv")

    for row in version_rows:
        tariff = db.get(TariffVersion, row["version"])
        if tariff is None:
            tariff = TariffVersion(version=row["version"])
            db.add(tariff)
        tariff.effective_from = _date(row["effective_from"])
        tariff.name = row["name"]
        tariff.fixed_fee_per_month = float(row.get("fixed_fee_per_month") or 0)
        tariff.source_url = row.get("source_url", "")
        tariff.notes = row.get("notes", "")
    db.flush()

    versions = {row["version"] for row in version_rows}
    for version in versions:
        db.execute(delete(TariffTier).where(TariffTier.version == version))
    db.flush()

    for row in tier_rows:
        db.add(
            TariffTier(
                version=row["version"],
                season=row["season"],
                customer_type=row.get("customer_type") or "工業低壓",
                tier_no=int(row["tier_no"]),
                min_kwh=float(row["min_kwh"]),
                max_kwh=float(row["max_kwh"]) if row.get("max_kwh") not in (None, "") else None,
                rate_per_kwh=float(row["rate_per_kwh"]),
            )
        )
    db.flush()
    return len(version_rows), len(tier_rows)


def _date(value: str):
    from datetime import date

    return date.fromisoformat(value)


def load_all(db: Session) -> dict[str, int]:
    cities = load_cities(db)
    usage = load_usage(db, cities)
    weather = load_weather(db, cities)
    versions, tiers = load_tariffs(db)
    db.commit()
    return {"cities": len(cities), "usage": usage, "weather": weather, "tariff_versions": versions, "tariff_tiers": tiers}
