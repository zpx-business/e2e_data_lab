"""中央氣象署 open API weather collector.

Dataset: O-A0001-001 (氣象觀測站-全測站逐時氣象資料), fetched from
{CWA_BASE_URL}/datastore/O-A0001-001?Authorization={CWA_API_KEY}.
Station ids mapped to the three project cities (verify against the live CWA
CODiS station list, ids can change):
    桃園市 -> 467050 (新屋)
    臺中市 -> 467490 (臺中)
    高雄市 -> 467441 (高雄; earlier station 467440)
Hourly AirTemperature and Precipitation are averaged per city/month and
loaded with load_weather. Empty CWA_API_KEY or any request/parse failure
falls back to data/seed/cwa_weather.csv.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections import defaultdict

from sqlalchemy.orm import Session

from app.config import CWA_API_KEY, CWA_BASE_URL, SEED_DIR
from app.domain import normalize_city
from ingest.common import (
    fetch_text,
    log_run,
    read_csv,
)
from ingest.load_seed import load_cities, load_weather

logger = logging.getLogger(__name__)

SOURCE = "cwa_weather"
DATASET_ID = "O-A0001-001"
SEED_FILE = SEED_DIR / "cwa_weather.csv"

# Station ids observed in the CWA CODiS station list; mark for verification
# whenever the collector is connected to a live network.
STATION_BY_CITY = {
    "桃園市": "467050",
    "臺中市": "467490",
    "高雄市": "467441",
}
MISSING_VALUES = {"-99", "-98", "X", "T", "", None}
TEMP_NAMES = {"airtemperature", "temperature", "溫度", "氣溫"}
RAIN_NAMES = {"precipitation", "降水量", "rainfall"}


def _element_number(value: object) -> float | None:
    """Extract a number from an elementValue that may be a scalar or a nested
    dict such as {"Now": {"Precipitation": "0.0"}}."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if text in MISSING_VALUES:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    if isinstance(value, dict):
        found: list[float] = []
        for sub in value.values():
            number = _element_number(sub)
            if number is not None:
                found.append(number)
        if not found:
            return None
        return sum(found) / len(found)
    return None


def _resolve_city(record: dict[str, str]):
    """Resolve a CWA record to one of the three project cities."""
    city = normalize_city(record.get("stationName")) or normalize_city(record.get("CountyName"))
    if city is None:
        station_id = (record.get("stationId") or record.get("StationId") or "").strip()
        for name, sid in STATION_BY_CITY.items():
            if station_id == sid:
                return normalize_city(name)
    return city


def _parse_cwa_payload(payload: dict) -> list[dict[str, str]]:
    """Aggregate hourly observations into monthly (city, avg_temp, rainfall) rows."""
    records = payload.get("records", {}) if isinstance(payload, dict) else {}
    locations = records.get("location", [])
    if isinstance(locations, dict):
        locations = [locations]

    buckets: dict[tuple[str, int, int], dict[str, list[float]]] = defaultdict(
        lambda: {"temp": [], "rain": []}
    )
    for record in locations:
        if not isinstance(record, dict):
            continue
        city = _resolve_city(record)
        if city is None:
            continue
        time_block = record.get("time", {})
        obs_time = (
            time_block.get("obsTime") if isinstance(time_block, dict) else record.get("obsTime")
        )
        if not obs_time:
            continue
        try:
            moment = dt.datetime.fromisoformat(str(obs_time).replace(" ", "T"))
        except ValueError:
            continue
        elements = record.get("weatherElement", [])
        if isinstance(elements, dict):
            elements = [elements]
        temp: float | None = None
        rain: float | None = None
        for element in elements:
            if not isinstance(element, dict):
                continue
            name = (element.get("elementName") or "").strip().lower()
            number = _element_number(element.get("elementValue"))
            if number is None:
                continue
            if name in TEMP_NAMES:
                temp = number
            elif name in RAIN_NAMES:
                rain = number
        key = (city.code, moment.year, moment.month)
        if temp is not None:
            buckets[key]["temp"].append(temp)
        if rain is not None:
            buckets[key]["rain"].append(rain)

    rows: list[dict[str, str]] = []
    for (city_code, year, month), values in buckets.items():
        if not values["temp"]:
            continue
        city = next(c for c in STATION_BY_CITY.keys() if normalize_city(c).code == city_code)
        avg_temp = sum(values["temp"]) / len(values["temp"])
        rainfall = sum(values["rain"]) / len(values["rain"]) if values["rain"] else None
        rows.append(
            {
                "city": city,
                "year": year,
                "month": month,
                "avg_temp_c": format(avg_temp, ".2f"),
                "rainfall_mm": format(rainfall, ".2f") if rainfall is not None else "",
                "source": f"CWA O-A0001-001 ({CWA_BASE_URL})",
            }
        )
    return rows


def collect(db: Session, use_fallback: bool = True) -> dict:
    """Call the CWA open API and load monthly weather per city.

    Returns a summary dict with source, status, rows and message.
    """
    status = "success"
    message = ""
    rows_written = 0

    with log_run(db, SOURCE) as run:
        if not CWA_API_KEY:
            reason = "CWA_API_KEY is empty"
            logger.warning("weather: %s", reason)
            if not use_fallback:
                raise ValueError(reason)
            status = "fallback"
            message = reason
            raw = read_csv(SEED_FILE)
        else:
            url = f"{CWA_BASE_URL.rstrip('/')}/datastore/{DATASET_ID}"
            try:
                text = fetch_text(url, params={"Authorization": CWA_API_KEY})
                payload = json.loads(text)
                raw = _parse_cwa_payload(payload)
                logger.info("weather: fetched %d monthly rows from CWA %s", len(raw), DATASET_ID)
            except Exception as exc:
                reason = f"request/parse failed: {exc}"
                logger.warning("weather: %s", reason)
                if not use_fallback:
                    raise
                status = "fallback"
                message = reason
                raw = read_csv(SEED_FILE)

        cities = load_cities(db)
        rows_written = load_weather(db, cities, raw)
        run.rows_written = rows_written
        run.status = status
        run.message = message

    return {"source": SOURCE, "status": run.status, "rows": run.rows_written, "message": run.message}
