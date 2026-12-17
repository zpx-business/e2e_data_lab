"""Versioned tiered electricity-cost simulation.

The calculation is deliberately transparent: a monthly kWh figure is walked
through the tariff tiers for the chosen version, season and customer type,
and every tier slice is returned in the breakdown.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain import CUSTOMER_TYPE_INDUSTRY, SEASON_LABELS, season_for_month
from ..models import TariffTier, TariffVersion
from ..schemas import CostBreakdownItem, CostOut

DISCLAIMER = (
    "此試算依所選電價版本與假設月用電量情境計算，使用系統內的簡化級距表，"
    "僅供示範與趨勢比較；實際電費以台電當期公告之電價表、基本電費、功率因數與時間電價為準。"
)


def list_versions(db: Session) -> list[TariffVersion]:
    return list(db.scalars(select(TariffVersion).order_by(TariffVersion.effective_from.desc())))


def resolve_version(db: Session, version: str | None) -> TariffVersion:
    if version:
        found = db.get(TariffVersion, version)
        if not found:
            raise LookupError(f"unknown tariff version {version!r}")
        return found
    found = db.scalar(select(TariffVersion).order_by(TariffVersion.effective_from.desc()).limit(1))
    if not found:
        raise LookupError("no tariff version loaded")
    return found


def simulate_cost(
    db: Session,
    *,
    monthly_kwh: float,
    month: int,
    version: str | None = None,
    customer_type: str = CUSTOMER_TYPE_INDUSTRY,
) -> CostOut:
    if monthly_kwh <= 0:
        raise ValueError("monthly_kwh must be positive")
    if not 1 <= month <= 12:
        raise ValueError("month must be 1..12")

    tariff = resolve_version(db, version)
    season = season_for_month(month)

    tiers = list(
        db.scalars(
            select(TariffTier)
            .where(
                TariffTier.version == tariff.version,
                TariffTier.season == season,
                TariffTier.customer_type == customer_type,
            )
            .order_by(TariffTier.tier_no)
        )
    )
    if not tiers:
        raise LookupError(
            f"no tiers for version={tariff.version} season={season} customer_type={customer_type}"
        )

    remaining = monthly_kwh
    energy_fee = 0.0
    breakdown: list[CostBreakdownItem] = []
    for tier in tiers:
        upper = tier.max_kwh if tier.max_kwh is not None else float("inf")
        capacity = max(0.0, upper - tier.min_kwh)
        take = min(remaining, capacity)
        if take <= 0:
            continue
        cost = take * tier.rate_per_kwh
        energy_fee += cost
        breakdown.append(
            CostBreakdownItem(
                tier_no=tier.tier_no,
                min_kwh=tier.min_kwh,
                max_kwh=tier.max_kwh,
                rate_per_kwh=tier.rate_per_kwh,
                kwh_in_tier=round(take, 2),
                cost=round(cost, 2),
            )
        )
        remaining -= take
        if remaining <= 0:
            break

    if remaining > 0:  # usage above the last open-ended tier
        top = tiers[-1]
        cost = remaining * top.rate_per_kwh
        energy_fee += cost
        breakdown.append(
            CostBreakdownItem(
                tier_no=top.tier_no,
                min_kwh=top.min_kwh,
                max_kwh=top.max_kwh,
                rate_per_kwh=top.rate_per_kwh,
                kwh_in_tier=round(remaining, 2),
                cost=round(cost, 2),
            )
        )

    fixed_fee = tariff.fixed_fee_per_month
    total = energy_fee + fixed_fee
    return CostOut(
        tariff_version=tariff.version,
        effective_from=tariff.effective_from,
        season=season,
        customer_type=customer_type,
        monthly_kwh=round(monthly_kwh, 2),
        fixed_fee_per_month=round(fixed_fee, 2),
        energy_fee=round(energy_fee, 2),
        total_cost=round(total, 2),
        effective_unit_price=round(total / monthly_kwh, 4),
        breakdown=breakdown,
        disclaimer=DISCLAIMER,
    )
