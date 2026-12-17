"""Metadata endpoints: cities and tariff versions."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..domain import CITIES
from ..schemas import CityListOut, CityOut, TariffListOut, TariffVersionOut
from ..services import cost as cost_service

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/cities", response_model=CityListOut, summary="可查詢的城市")
def get_cities() -> CityListOut:
    return CityListOut(cities=[CityOut(code=c.code, name=c.name, region=c.region) for c in CITIES])


@router.get("/tariffs", response_model=TariffListOut, summary="已載入的電價版本")
def get_tariffs(db: Session = Depends(get_db)) -> TariffListOut:
    versions = [
        TariffVersionOut(
            version=v.version,
            effective_from=v.effective_from,
            name=v.name,
            fixed_fee_per_month=v.fixed_fee_per_month,
            source_url=v.source_url,
            notes=v.notes,
        )
        for v in cost_service.list_versions(db)
    ]
    return TariffListOut(versions=versions)
