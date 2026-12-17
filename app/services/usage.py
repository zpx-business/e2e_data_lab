"""Read-side queries for monthly industrial usage and annual summaries."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..domain import DEFAULT_SECTOR, City, month_label
from ..models import City as CityModel
from ..models import EnergyUsage
from ..schemas import AnnualUsageItem, CompareItem, CompareOut, SummaryOut, UsageOut, UsagePoint


def query_usage(
    db: Session,
    cities: list[City],
    *,
    year: int | None = None,
    month: int | None = None,
    sector: str = DEFAULT_SECTOR,
) -> UsageOut:
    codes = [c.code for c in cities]
    stmt = (
        select(EnergyUsage, CityModel)
        .join(CityModel, EnergyUsage.city_id == CityModel.id)
        .where(CityModel.code.in_(codes), EnergyUsage.sector == sector)
    )
    if year is not None:
        stmt = stmt.where(EnergyUsage.year == year)
    if month is not None:
        stmt = stmt.where(EnergyUsage.month == month)
    stmt = stmt.order_by(CityModel.code, EnergyUsage.year, EnergyUsage.month)

    rows = db.execute(stmt).all()
    points = [
        UsagePoint(
            city=city.name,
            city_code=city.code,
            year=usage.year,
            month=usage.month,
            sector=usage.sector,
            usage_kwh=round(usage.usage_kwh, 2),
            source=usage.source,
        )
        for usage, city in rows
    ]
    return UsageOut(count=len(points), data=points)


def _sum_by_city(
    db: Session,
    codes: list[str],
    *,
    year: int,
    month: int | None = None,
    months: list[int] | None = None,
    sector: str = DEFAULT_SECTOR,
) -> dict[str, float]:
    stmt = (
        select(CityModel.code, func.sum(EnergyUsage.usage_kwh))
        .join(CityModel, EnergyUsage.city_id == CityModel.id)
        .where(
            CityModel.code.in_(codes),
            EnergyUsage.sector == sector,
            EnergyUsage.year == year,
        )
        .group_by(CityModel.code)
    )
    if month is not None:
        stmt = stmt.where(EnergyUsage.month == month)
    elif months is not None:
        stmt = stmt.where(EnergyUsage.month.in_(months))
    return {code: float(total or 0.0) for code, total in db.execute(stmt).all()}


def _months_in_year(db: Session, codes: list[str], *, year: int, sector: str = DEFAULT_SECTOR) -> list[int]:
    stmt = (
        select(EnergyUsage.month)
        .join(CityModel, EnergyUsage.city_id == CityModel.id)
        .where(
            CityModel.code.in_(codes),
            EnergyUsage.sector == sector,
            EnergyUsage.year == year,
        )
        .distinct()
        .order_by(EnergyUsage.month)
    )
    return list(db.scalars(stmt).all())


def compare_cities(
    db: Session,
    cities: list[City],
    *,
    year: int,
    month: int | None = None,
    sector: str = DEFAULT_SECTOR,
) -> CompareOut:
    codes = [c.code for c in cities]
    if month is not None:
        current = _sum_by_city(db, codes, year=year, month=month, sector=sector)
        previous = _sum_by_city(db, codes, year=year - 1, month=month, sector=sector)
        scope = "monthly"
    else:
        # A partial year (for example 2026 through September) must be compared
        # with the same months of the previous year, not a full 12-month year.
        months = _months_in_year(db, codes, year=year, sector=sector)
        current = _sum_by_city(db, codes, year=year, months=months, sector=sector)
        previous = _sum_by_city(db, codes, year=year - 1, months=months, sector=sector)
        scope = "annual" if len(months) == 12 else "annual_ytd"
    total = sum(current.values())

    items: list[CompareItem] = []
    for city in cities:
        value = current.get(city.code, 0.0)
        prev = previous.get(city.code)
        yoy = round((value - prev) / prev * 100, 2) if prev else None
        items.append(
            CompareItem(
                city=city.name,
                city_code=city.code,
                usage_kwh=round(value, 2),
                share_pct=round(value / total * 100, 2) if total else 0.0,
                yoy_pct=yoy,
            )
        )
    items.sort(key=lambda item: item.usage_kwh, reverse=True)
    return CompareOut(year=year, month=month, scope=scope, items=items)


def annual_summary(db: Session, cities: list[City], *, year: int, sector: str = DEFAULT_SECTOR) -> SummaryOut:
    codes = [c.code for c in cities]
    totals = _sum_by_city(db, codes, year=year, month=None, sector=sector)
    # Divide by the months actually present; a year to date must not look like
    # a full year with a suspiciously low monthly average.
    month_count = len(_months_in_year(db, codes, year=year, sector=sector)) or 12
    grand = sum(totals.values())
    items = [
        AnnualUsageItem(
            city=city.name,
            city_code=city.code,
            total_kwh=round(totals.get(city.code, 0.0), 2),
            avg_monthly_kwh=round(totals.get(city.code, 0.0) / month_count, 2),
            share_pct=round(totals.get(city.code, 0.0) / grand * 100, 2) if grand else 0.0,
        )
        for city in cities
    ]
    items.sort(key=lambda item: item.total_kwh, reverse=True)
    return SummaryOut(year=year, items=items)


def latest_year(db: Session) -> int | None:
    return db.scalar(select(func.max(EnergyUsage.year)))


def latest_period(db: Session) -> tuple[int, int] | None:
    row = db.execute(
        select(EnergyUsage.year, EnergyUsage.month)
        .order_by(EnergyUsage.year.desc(), EnergyUsage.month.desc())
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else None
