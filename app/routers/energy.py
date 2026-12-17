"""Energy data endpoints: usage, trend, compare, annual summary, weather, cost."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..domain import DEFAULT_SECTOR, resolve_cities
from ..schemas import (
    CompareOut,
    CostOut,
    CostRequest,
    SummaryOut,
    TrendOut,
    UsageOut,
    WeatherOut,
)
from ..services import cost as cost_service
from ..services import trend as trend_service
from ..services import usage as usage_service

router = APIRouter(prefix="/energy", tags=["energy"])


def _cities(city: str | None):
    cities = resolve_cities(city)
    if not cities:
        raise HTTPException(status_code=422, detail=f"unknown city filter: {city!r}")
    return cities


@router.get("/usage", response_model=UsageOut, summary="查詢縣市月度工業用電量")
def get_usage(
    city: str | None = Query(None, description="城市名稱或代碼，可用逗號分隔；省略為全部"),
    year: int | None = Query(None, ge=2023, le=2026),
    month: int | None = Query(None, ge=1, le=12),
    sector: str = Query(DEFAULT_SECTOR),
    db: Session = Depends(get_db),
) -> UsageOut:
    return usage_service.query_usage(db, _cities(city), year=year, month=month, sector=sector)


@router.get("/trend", response_model=TrendOut, summary="查詢歷史用電趨勢")
def get_trend(
    city: str | None = Query(None, description="城市名稱或代碼，可用逗號分隔；省略為全部"),
    start: str | None = Query(None, description="起始期間 YYYY 或 YYYY-MM"),
    end: str | None = Query(None, description="結束期間 YYYY 或 YYYY-MM"),
    sector: str = Query(DEFAULT_SECTOR),
    db: Session = Depends(get_db),
) -> TrendOut:
    try:
        return trend_service.usage_trend(db, _cities(city), start=start, end=end, sector=sector)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/compare", response_model=CompareOut, summary="縣市用電量比較與年增率")
def get_compare(
    year: int | None = Query(None, ge=2023, le=2026),
    month: int | None = Query(None, ge=1, le=12),
    city: str | None = Query(None),
    sector: str = Query(DEFAULT_SECTOR),
    db: Session = Depends(get_db),
) -> CompareOut:
    if year is None:
        year = usage_service.latest_year(db)
        if year is None:
            raise HTTPException(status_code=404, detail="no usage data loaded")
    return usage_service.compare_cities(db, _cities(city), year=year, month=month, sector=sector)


@router.get("/summary", response_model=SummaryOut, summary="年度總用電量與占比")
def get_summary(
    year: int | None = Query(None, ge=2023, le=2026),
    city: str | None = Query(None),
    sector: str = Query(DEFAULT_SECTOR),
    db: Session = Depends(get_db),
) -> SummaryOut:
    if year is None:
        year = usage_service.latest_year(db)
        if year is None:
            raise HTTPException(status_code=404, detail="no usage data loaded")
    return usage_service.annual_summary(db, _cities(city), year=year, sector=sector)


@router.get("/weather", response_model=WeatherOut, summary="月平均氣溫與氣候資料")
def get_weather(
    city: str | None = Query(None),
    start: str | None = Query(None),
    end: str | None = Query(None),
    db: Session = Depends(get_db),
) -> WeatherOut:
    try:
        return trend_service.weather_trend(db, _cities(city), start=start, end=end)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/cost", response_model=CostOut, summary="用電量電費試算 (GET)")
def get_cost(
    monthly_kwh: float = Query(..., gt=0, description="單月用電量 kWh"),
    month: int = Query(7, ge=1, le=12, description="決定夏月/非夏月"),
    tariff_version: str | None = Query(None),
    customer_type: str = Query("工業低壓"),
    db: Session = Depends(get_db),
) -> CostOut:
    try:
        return cost_service.simulate_cost(
            db,
            monthly_kwh=monthly_kwh,
            month=month,
            version=tariff_version,
            customer_type=customer_type,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/cost", response_model=CostOut, summary="用電量電費試算 (POST)")
def post_cost(payload: CostRequest, db: Session = Depends(get_db)) -> CostOut:
    try:
        return cost_service.simulate_cost(
            db,
            monthly_kwh=payload.monthly_kwh,
            month=payload.month,
            version=payload.tariff_version,
            customer_type=payload.customer_type,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
