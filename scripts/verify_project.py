"""End-to-end acceptance check for the whole deliverable.

Run after ``scripts/init_db.py``. Prints one PASS/FAIL line per check and
exits non-zero if any check fails. This is the falsifiable done-predicate:
it inspects the real database, the real API responses, and the real files,
not a self-report.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import City, EnergyUsage, IngestionRun, TariffTier, TariffVersion, WeatherMonthly  # noqa: E402
from ingest.load_seed import load_all  # noqa: E402

RESULTS: list[tuple[bool, str]] = []


def check(name: str, fn) -> None:
    try:
        detail = fn()
        RESULTS.append((True, f"{name}: {detail}" if detail else name))
    except Exception as exc:  # noqa: BLE001 - a check failure is data, not a crash
        RESULTS.append((False, f"{name}: {type(exc).__name__}: {exc}"))


def ensure_db() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if (db.scalar(select(func.count()).select_from(EnergyUsage)) or 0) == 0:
            load_all(db)


def main() -> int:
    ensure_db()
    client = TestClient(app)

    def health():
        body = client.get("/health").json()
        assert body["status"] == "ok", body
        return f"database={body['database']} cities={body['cities']}"

    def counts():
        with SessionLocal() as db:
            got = {
                "cities": db.scalar(select(func.count()).select_from(City)),
                "usage": db.scalar(select(func.count()).select_from(EnergyUsage)),
                "weather": db.scalar(select(func.count()).select_from(WeatherMonthly)),
                "tariff_versions": db.scalar(select(func.count()).select_from(TariffVersion)),
                "tariff_tiers": db.scalar(select(func.count()).select_from(TariffTier)),
            }
        assert got["cities"] == 3, got
        assert got["usage"] >= 135, got
        assert got["weather"] >= 135, got
        assert got["tariff_versions"] >= 2, got
        assert got["tariff_tiers"] >= 20, got
        return json.dumps(got, ensure_ascii=False)

    def usage():
        body = client.get("/energy/usage", params={"city": "桃園市", "year": 2024, "month": 6}).json()
        assert body["count"] == 1, body
        row = body["data"][0]
        assert row["city"] == "桃園市" and row["usage_kwh"] > 0, row
        return f"{row['city']} {row['year']}-{row['month']:02d} {row['usage_kwh']:.0f} kWh"

    def trend():
        body = client.get("/energy/trend", params={"start": "2023-01", "end": "2026-12"}).json()
        assert len(body["series"]) == 3, body
        lengths = {len(s["points"]) for s in body["series"]}
        assert len(lengths) == 1, lengths
        length = lengths.pop()
        assert 45 <= length <= 48, length
        return f"3 series x {length} points"

    def compare():
        body = client.get("/energy/compare", params={"year": 2024, "month": 6}).json()
        assert len(body["items"]) == 3, body
        total = sum(item["share_pct"] for item in body["items"])
        assert abs(total - 100.0) < 0.5, total
        assert all(item["yoy_pct"] is not None for item in body["items"]), body
        return f"share sums to {total:.2f}%"

    def summary():
        body = client.get("/energy/summary", params={"year": 2025}).json()
        assert body["year"] == 2025 and len(body["items"]) == 3, body
        return f"total {sum(i['total_kwh'] for i in body['items']):.0f} kWh"

    def weather():
        body = client.get("/energy/weather", params={"city": "高雄市", "start": "2024-01", "end": "2024-12"}).json()
        assert len(body["series"]) == 1 and len(body["series"][0]["points"]) == 12, body
        return "高雄市 12 months"

    def cost_math():
        body = client.get(
            "/energy/cost", params={"monthly_kwh": 500000, "month": 7, "tariff_version": "2024-10-16"}
        ).json()
        breakdown_sum = sum(item["cost"] for item in body["breakdown"])
        assert abs(breakdown_sum - body["energy_fee"]) < 1.0, (breakdown_sum, body["energy_fee"])
        assert abs(body["total_cost"] - (body["energy_fee"] + body["fixed_fee_per_month"])) < 1.0, body
        assert abs(body["effective_unit_price"] - body["total_cost"] / body["monthly_kwh"]) < 0.001, body
        return f"total {body['total_cost']:.0f} NTD, unit {body['effective_unit_price']:.4f}"

    def cost_seasons():
        summer = client.get("/energy/cost", params={"monthly_kwh": 400000, "month": 7}).json()
        winter = client.get("/energy/cost", params={"monthly_kwh": 400000, "month": 1}).json()
        assert summer["total_cost"] > winter["total_cost"], (summer["total_cost"], winter["total_cost"])
        return f"summer {summer['total_cost']:.0f} > winter {winter['total_cost']:.0f}"

    def openapi():
        spec = client.get("/openapi.json").json()
        paths = spec["paths"]
        for required in ("/energy/usage", "/energy/trend", "/energy/cost", "/energy/compare"):
            assert required in paths, required
        return f"{len(paths)} paths, /docs={client.get('/docs').status_code}"

    def dashboard():
        index = BASE / "app" / "dashboard" / "index.html"
        js = BASE / "app" / "dashboard" / "app.js"
        vendor = BASE / "app" / "dashboard" / "vendor" / "chart.umd.min.js"
        assert index.exists() and js.exists(), "dashboard files missing"
        assert vendor.exists(), "vendored Chart.js missing (offline demo would break)"
        html = index.read_text(encoding="utf-8")
        script = js.read_text(encoding="utf-8")
        canvases = html.count("<canvas")
        assert canvases >= 5, f"only {canvases} canvases"
        for endpoint in ("/energy/trend", "/energy/cost", "/energy/compare"):
            assert endpoint in script or endpoint in html, endpoint
        assert client.get("/").status_code == 200, "dashboard not served at /"
        assert client.get("/static/app.js").status_code == 200, "app.js not served"
        assert client.get("/static/vendor/chart.umd.min.js").status_code == 200, "Chart.js not served"
        return f"{canvases} charts, served and endpoints referenced"

    def docs():
        required = [
            "README.md",
            "docs/ARCHITECTURE.md",
            "docs/DB_SCHEMA.md",
            "docs/API.md",
            "docs/DATA_SOURCES.md",
            "docs/DEPLOYMENT_BACKUP.md",
            "docs/PRESENTATION.md",
            "docs/DECISIONS.md",
        ]
        for rel in required:
            path = BASE / rel
            assert path.exists(), rel
            assert path.stat().st_size > 500, f"{rel} too small"
        return f"{len(required)} documents"

    def ingestion_log():
        with SessionLocal() as db:
            rows = db.scalar(select(func.count()).select_from(IngestionRun)) or 0
        # Not every workflow runs the collectors; the table existing is the contract.
        return f"{rows} runs logged"

    checks = [
        ("health", health),
        ("db counts", counts),
        ("usage api", usage),
        ("trend api", trend),
        ("compare api", compare),
        ("summary api", summary),
        ("weather api", weather),
        ("cost math", cost_math),
        ("cost seasonality", cost_seasons),
        ("openapi + swagger", openapi),
        ("dashboard", dashboard),
        ("docs", docs),
        ("ingestion audit table", ingestion_log),
    ]
    for name, fn in checks:
        check(name, fn)

    width = max(len(line) for _, line in RESULTS) + 2
    failed = 0
    for ok, line in RESULTS:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{mark}] {line}")
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
