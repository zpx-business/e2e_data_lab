"""Time-series queries for usage and weather."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain import DEFAULT_SECTOR, City, month_label
from ..models import City as CityModel
from ..models import EnergyUsage, WeatherMonthly
from ..schemas import TrendOut, TrendPoint, TrendSeries, WeatherOut, WeatherPoint, WeatherSeries

_PERIOD = re.compile(r"^(\d{4})(?:-(\d{1,2}))?$")


def parse_period(value: str | None) -> tuple[int, int] | None:
    """Parse ``YYYY`` or ``YYYY-MM`` into ``(year, month)``; month 1 when omitted."""

    if not value:
        return None
    match = _PERIOD.match(value.strip())
    if not match:
        raise ValueError(f"invalid period {value!r}, expected YYYY or YYYY-MM")
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    if not 1 <= month <= 12:
        raise ValueError(f"invalid month in {value!r}")
    return year, month


def _within(year: int, month: int, start: tuple[int, int] | None, end: tuple[int, int] | None) -> bool:
    key = (year, month)
    if start and key < start:
        return False
    if end and key > end:
        return False
    return True


def usage_trend(
    db: Session,
    cities: list[City],
    *,
    start: str | None = None,
    end: str | None = None,
    sector: str = DEFAULT_SECTOR,
) -> TrendOut:
    start_key = parse_period(start)
    end_key = parse_period(end)
    # An end given as a bare year covers the whole year.
    if end and len(end.strip()) == 4:
        end_key = (int(end), 12)

    codes = [c.code for c in cities]
    rows = db.execute(
        select(EnergyUsage, CityModel)
        .join(CityModel, EnergyUsage.city_id == CityModel.id)
        .where(CityModel.code.in_(codes), EnergyUsage.sector == sector)
        .order_by(CityModel.code, EnergyUsage.year, EnergyUsage.month)
    ).all()

    bucket: dict[str, list[TrendPoint]] = {c.code: [] for c in cities}
    for usage, city in rows:
        if not _within(usage.year, usage.month, start_key, end_key):
            continue
        bucket[city.code].append(
            TrendPoint(
                year=usage.year,
                month=usage.month,
                label=month_label(usage.year, usage.month),
                value=round(usage.usage_kwh, 2),
            )
        )

    series = [
        TrendSeries(city=city.name, city_code=city.code, points=bucket[city.code])
        for city in cities
        if bucket[city.code]
    ]
    return TrendOut(metric="usage_kwh", start=start, end=end, series=series)


def weather_trend(
    db: Session,
    cities: list[City],
    *,
    start: str | None = None,
    end: str | None = None,
) -> WeatherOut:
    start_key = parse_period(start)
    end_key = parse_period(end)
    if end and len(end.strip()) == 4:
        end_key = (int(end), 12)

    codes = [c.code for c in cities]
    rows = db.execute(
        select(WeatherMonthly, CityModel)
        .join(CityModel, WeatherMonthly.city_id == CityModel.id)
        .where(CityModel.code.in_(codes))
        .order_by(CityModel.code, WeatherMonthly.year, WeatherMonthly.month)
    ).all()

    bucket: dict[str, list[WeatherPoint]] = {c.code: [] for c in cities}
    for weather, city in rows:
        if not _within(weather.year, weather.month, start_key, end_key):
            continue
        bucket[city.code].append(
            WeatherPoint(
                year=weather.year,
                month=weather.month,
                label=month_label(weather.year, weather.month),
                avg_temp_c=round(weather.avg_temp_c, 2),
                rainfall_mm=round(weather.rainfall_mm, 2) if weather.rainfall_mm is not None else None,
            )
        )

    series = [
        WeatherSeries(city=city.name, city_code=city.code, points=bucket[city.code])
        for city in cities
        if bucket[city.code]
    ]
    return WeatherOut(start=start, end=end, series=series)
