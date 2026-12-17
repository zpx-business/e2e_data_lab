"""Shared helpers for the ingestion collectors.

Seed paths, the HTTP client, CSV helpers and the ingestion_runs audit log live
here so every collector uses the same timeouts and records runs the same way.
"""

from __future__ import annotations

import contextlib
import csv
import datetime as dt
import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import DATA_DIR, REQUEST_TIMEOUT, SEED_DIR
from app.models import IngestionRun

logger = logging.getLogger(__name__)

# Seed fallback files, one per collector.
SEED_USAGE = SEED_DIR / "taipower_usage.csv"
SEED_WEATHER = SEED_DIR / "cwa_weather.csv"
SEED_TARIFF_VERSIONS = SEED_DIR / "tariff_versions.csv"
SEED_TARIFF_TIERS = SEED_DIR / "tariff_tiers.csv"

# Absurd-value guard: a city's monthly industrial sales cannot plausibly exceed
# this, so a garbage parse result is dropped instead of loaded.
MAX_USAGE_KWH = 1_000_000_000_000.0

_http_client: httpx.Client | None = None


def http_client() -> httpx.Client:
    """Shared httpx client with the configured timeout and a UA header."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.Client(
            timeout=httpx.Timeout(REQUEST_TIMEOUT),
            headers={"User-Agent": "dragon-ingest/1.0"},
            follow_redirects=True,
        )
    return _http_client


def fetch_text(url: str, params: dict[str, str] | None = None) -> str:
    """GET url and return its text, raising on network or HTTP errors."""
    response = http_client().get(url, params=params)
    response.raise_for_status()
    return response.text


def read_csv(path: Path | str) -> list[dict[str, str]]:
    """Read a UTF-8 CSV file into a list of dict rows."""
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path | str, rows: list[dict[str, str]], fields: list[str]) -> None:
    """Write dict rows to a UTF-8 CSV file with the given header fields."""
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def parse_text(text: str) -> list[dict[str, str]]:
    """Parse a payload as JSON when it looks like JSON, otherwise as CSV."""
    # Government CSVs are often UTF-8 with a BOM; strip it so the first header
    # key is "年月" rather than "\ufeff年月".
    text = text.lstrip("\ufeff")
    stripped = text.lstrip()
    if stripped and stripped[0] in "{[":
        data: Any = json.loads(text)
        items: Any = data
        if isinstance(data, dict):
            for key in ("records", "data", "result", "items"):
                if isinstance(data.get(key), list):
                    items = data[key]
                    break
            else:
                items = [data]
        rows: list[dict[str, str]] = []
        for item in items:
            if isinstance(item, dict):
                rows.append({str(k).lstrip("\ufeff"): ("" if v is None else str(v)) for k, v in item.items()})
        return rows
    return [{str(k).lstrip("\ufeff"): v for k, v in row.items()} for row in csv.DictReader(io.StringIO(text))]


@contextlib.contextmanager
def log_run(session: Session, source: str) -> Iterator[IngestionRun]:
    """Record one collector run in ingestion_runs.

    Yields the IngestionRun row so collectors can update rows_written and
    message. A normal exit marks the run success; an unhandled exception marks
    it failed and re-raises. Collectors that fall back to seed data set the
    status themselves, so nothing is re-raised on fallback.
    """

    run = IngestionRun(source=source, status="running", started_at=dt.datetime.utcnow())
    session.add(run)
    session.flush()
    try:
        yield run
    except BaseException as exc:  # audit every collector failure, then re-raise
        run.finished_at = dt.datetime.utcnow()
        run.status = "failed"
        run.message = f"{type(exc).__name__}: {exc}"
        session.add(run)
        session.commit()
        logger.error("ingestion run failed: source=%s message=%s", source, run.message)
        raise
    finally:
        if run.finished_at is None:
            run.finished_at = dt.datetime.utcnow()
            if run.status == "running":
                run.status = "success"
        session.add(run)
        session.commit()
        logger.info(
            "ingestion run finished: source=%s status=%s rows=%s message=%s",
            run.source,
            run.status,
            run.rows_written,
            run.message,
        )
