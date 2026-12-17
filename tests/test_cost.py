"""Tariff cost simulation behavior tests.

Asserts calculation behavior, not implementation details.
"""

COST_PARAMS = {"monthly_kwh": 1000, "month": 7, "tariff_version": "2023-04-01"}


def _get_cost(client, **params):
    return client.get("/energy/cost", params={**COST_PARAMS, **params})


def test_breakdown_cost_sums_to_energy_fee(client):
    body = _get_cost(client).json()
    breakdown_total = sum(item["cost"] for item in body["breakdown"])
    assert abs(breakdown_total - body["energy_fee"]) < 0.01


def test_total_equals_energy_fee_plus_fixed_fee(client):
    body = _get_cost(client).json()
    assert abs(body["total_cost"] - (body["energy_fee"] + body["fixed_fee_per_month"])) < 0.01


def test_effective_unit_price_equals_total_divided_by_kwh(client):
    body = _get_cost(client).json()
    assert abs(body["effective_unit_price"] - body["total_cost"] / body["monthly_kwh"]) < 1e-6


def test_summer_cost_ge_non_summer_same_version_and_kwh(client):
    summer = _get_cost(client, month=8).json()
    non_summer = _get_cost(client, month=1).json()
    assert summer["season"] == "summer"
    assert non_summer["season"] == "non_summer"
    assert summer["total_cost"] >= non_summer["total_cost"]


def test_unknown_version_returns_404(client):
    response = _get_cost(client, tariff_version="no-such-version")
    assert response.status_code == 404


def test_non_positive_monthly_kwh_returns_422(client):
    response = _get_cost(client, monthly_kwh=0)
    assert response.status_code == 422
    response = _get_cost(client, monthly_kwh=-10)
    assert response.status_code == 422


def test_tiers_contiguous_and_cover_whole_consumption(client):
    body = _get_cost(client).json()
    tiers = body["breakdown"]
    assert tiers, "expected at least one tier slice"
    previous_max = None
    covered = 0.0
    for item in tiers:
        if previous_max is not None:
            assert abs(item["min_kwh"] - previous_max) < 1e-9, "tiers must be contiguous"
        covered += item["kwh_in_tier"]
        previous_max = item["max_kwh"] if item["max_kwh"] is not None else float("inf")
    assert abs(covered - body["monthly_kwh"]) < 0.01
