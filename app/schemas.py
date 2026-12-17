"""Pydantic request and response contracts, also shown in Swagger at /docs."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class HealthOut(BaseModel):
    status: str
    database: str
    cities: int


class CityOut(BaseModel):
    code: str
    name: str
    region: str


class CityListOut(BaseModel):
    cities: list[CityOut]


class UsagePoint(BaseModel):
    city: str
    city_code: str
    year: int
    month: int
    sector: str
    usage_kwh: float
    source: str = ""


class UsageOut(BaseModel):
    count: int
    data: list[UsagePoint]


class TrendPoint(BaseModel):
    year: int
    month: int
    label: str
    value: float


class TrendSeries(BaseModel):
    city: str
    city_code: str
    points: list[TrendPoint]


class TrendOut(BaseModel):
    metric: str
    start: str | None
    end: str | None
    series: list[TrendSeries]


class CompareItem(BaseModel):
    city: str
    city_code: str
    usage_kwh: float
    share_pct: float
    yoy_pct: float | None = None


class CompareOut(BaseModel):
    year: int
    month: int | None
    scope: str
    items: list[CompareItem]


class WeatherPoint(BaseModel):
    year: int
    month: int
    label: str
    avg_temp_c: float
    rainfall_mm: float | None = None


class WeatherSeries(BaseModel):
    city: str
    city_code: str
    points: list[WeatherPoint]


class WeatherOut(BaseModel):
    start: str | None
    end: str | None
    series: list[WeatherSeries]


class TariffTierOut(BaseModel):
    tier_no: int
    min_kwh: float
    max_kwh: float | None
    rate_per_kwh: float


class TariffVersionOut(BaseModel):
    version: str
    effective_from: dt.date
    name: str
    fixed_fee_per_month: float
    source_url: str = ""
    notes: str = ""


class TariffListOut(BaseModel):
    versions: list[TariffVersionOut]


class CostRequest(BaseModel):
    monthly_kwh: float = Field(gt=0, description="單月用電量 (kWh)")
    month: int = Field(default=7, ge=1, le=12, description="用於決定夏月/非夏月")
    city: str | None = Field(default=None, description="僅作情境標註，不影響費率")
    tariff_version: str | None = Field(default=None, description="未指定則用最新生效版本")
    customer_type: str = Field(default="工業低壓")


class CostBreakdownItem(BaseModel):
    tier_no: int
    min_kwh: float
    max_kwh: float | None
    rate_per_kwh: float
    kwh_in_tier: float
    cost: float


class CostOut(BaseModel):
    tariff_version: str
    effective_from: dt.date
    season: str
    customer_type: str
    monthly_kwh: float
    fixed_fee_per_month: float
    energy_fee: float
    total_cost: float
    effective_unit_price: float
    breakdown: list[CostBreakdownItem]
    disclaimer: str


class AnnualUsageItem(BaseModel):
    city: str
    city_code: str
    total_kwh: float
    avg_monthly_kwh: float
    share_pct: float


class SummaryOut(BaseModel):
    year: int
    items: list[AnnualUsageItem]
