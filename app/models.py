"""Relational model.

Data shape, in one sentence: monthly industrial electricity usage per city,
priced by a versioned table of seasonal tariff tiers, alongside monthly
weather that explains the seasonal demand curve.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class City(Base):
    __tablename__ = "cities"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    region: Mapped[str] = mapped_column(String(8))

    usages: Mapped[list["EnergyUsage"]] = relationship(back_populates="city", cascade="all, delete-orphan")
    weather: Mapped[list["WeatherMonthly"]] = relationship(back_populates="city", cascade="all, delete-orphan")


class EnergyUsage(Base):
    __tablename__ = "energy_usage"
    __table_args__ = (
        UniqueConstraint("city_id", "year", "month", "sector", name="uq_usage_city_ym_sector"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    sector: Mapped[str] = mapped_column(String(16), default="工業")
    usage_kwh: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(128), default="")

    city: Mapped[City] = relationship(back_populates="usages")


class WeatherMonthly(Base):
    __tablename__ = "weather_monthly"
    __table_args__ = (UniqueConstraint("city_id", "year", "month", name="uq_weather_city_ym"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    avg_temp_c: Mapped[float] = mapped_column(Float)
    rainfall_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(128), default="")

    city: Mapped[City] = relationship(back_populates="weather")


class TariffVersion(Base):
    __tablename__ = "tariff_versions"

    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    effective_from: Mapped[dt.date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(96))
    fixed_fee_per_month: Mapped[float] = mapped_column(Float, default=0.0)
    source_url: Mapped[str] = mapped_column(String(256), default="")
    notes: Mapped[str] = mapped_column(Text, default="")

    tiers: Mapped[list["TariffTier"]] = relationship(
        back_populates="tariff", cascade="all, delete-orphan", order_by="TariffTier.tier_no"
    )


class TariffTier(Base):
    __tablename__ = "tariff_tiers"
    __table_args__ = (
        UniqueConstraint("version", "season", "customer_type", "tier_no", name="uq_tier_identity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(ForeignKey("tariff_versions.version"), index=True)
    season: Mapped[str] = mapped_column(String(16))
    customer_type: Mapped[str] = mapped_column(String(32), default="工業低壓")
    tier_no: Mapped[int] = mapped_column(Integer)
    min_kwh: Mapped[float] = mapped_column(Float)
    max_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    rate_per_kwh: Mapped[float] = mapped_column(Float)

    tariff: Mapped[TariffVersion] = relationship(back_populates="tiers")


class IngestionRun(Base):
    """Audit log for every collector run, so data provenance is visible."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime, default=dt.datetime.utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    rows_written: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
