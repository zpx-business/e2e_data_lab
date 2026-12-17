"""API behavior tests.

Asserts response behavior, not implementation details.
"""

from fastapi.testclient import TestClient

EXPECTED_CITY_CODES = {"TYN", "TXG", "KHH"}


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "sqlite"
    assert body["cities"] == 3


def test_cities_count(client: TestClient) -> None:
    response = client.get("/meta/cities")
    assert response.status_code == 200
    cities = response.json()["cities"]
    assert len(cities) == 3
    assert {city["code"] for city in cities} == EXPECTED_CITY_CODES


def test_usage_filter_by_city_year_month(client: TestClient) -> None:
    response = client.get(
        "/energy/usage",
        params={"city": "桃園市", "year": 2024, "month": 6},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    point = body["data"][0]
    assert point["city"] == "桃園市"
    assert point["city_code"] == "TYN"
    assert point["year"] == 2024
    assert point["month"] == 6
    assert point["sector"] == "工業"
    assert point["usage_kwh"] > 0


def test_trend_full_range(client: TestClient) -> None:
    response = client.get(
        "/energy/trend",
        params={"start": "2023-01", "end": "2026-12"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["metric"] == "usage_kwh"
    series = body["series"]
    assert len(series) == 3
    lengths = {len(s["points"]) for s in series}
    assert len(lengths) == 1, lengths
    length = lengths.pop()
    # The real Taipower snapshot currently runs through 2026-09; a regenerated
    # synthetic sample may run through 2026-12.
    assert 45 <= length <= 48, length
    for s in series:
        months = {(point["year"], point["month"]) for point in s["points"]}
        assert (2023, 1) in months
        assert all(year <= 2026 for year, _ in months)


def test_compare_shares_sum_to_about_100(client: TestClient) -> None:
    response = client.get("/energy/compare", params={"year": 2024})
    assert response.status_code == 200
    body = response.json()
    items = body["items"]
    assert len(items) == 3
    total_share = sum(item["share_pct"] for item in items)
    assert abs(total_share - 100.0) < 1.0


def test_weather_series(client: TestClient) -> None:
    response = client.get(
        "/energy/weather",
        params={"start": "2023-01", "end": "2026-12"},
    )
    assert response.status_code == 200
    body = response.json()
    series = body["series"]
    assert len(series) == 3
    lengths = {len(s["points"]) for s in series}
    assert len(lengths) == 1, lengths
    assert 45 <= lengths.pop() <= 48


def test_summary_totals(client: TestClient) -> None:
    response = client.get("/energy/summary", params={"year": 2024})
    assert response.status_code == 200
    body = response.json()
    assert body["year"] == 2024
    items = body["items"]
    assert len(items) == 3
    summary_total = sum(item["total_kwh"] for item in items)
    usage = client.get("/energy/usage", params={"year": 2024}).json()["data"]
    usage_total = sum(point["usage_kwh"] for point in usage)
    assert abs(summary_total - usage_total) < 1.0
