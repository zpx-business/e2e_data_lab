"""Domain constants and normalisation helpers.

The whole system speaks three city names, one industrial sector, and two
electricity-rate seasons. Everything else (codes, aliases, season mapping)
is derived here so no router or script hard-codes its own copy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class City:
    code: str
    name: str
    region: str
    aliases: tuple[str, ...] = ()

    @property
    def all_names(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)


CITIES: tuple[City, ...] = (
    City("TYN", "桃園市", "北部", ("桃園", "桃園縣")),
    City("TXG", "臺中市", "中部", ("台中市", "台中", "臺中")),
    City("KHH", "高雄市", "南部", ("高雄", "高雄縣")),
)

CITY_BY_CODE: dict[str, City] = {c.code: c for c in CITIES}
CITY_BY_NAME: dict[str, City] = {c.name: c for c in CITIES}

# 台/臺 are interchangeable in source files; normalise before lookup.
_ALIAS_TO_CITY: dict[str, City] = {}
for _city in CITIES:
    for _alias in _city.all_names:
        _ALIAS_TO_CITY[_alias.replace("台", "臺")] = _city

SECTOR_INDUSTRY = "工業"
SEASONS: tuple[str, ...] = ("summer", "non_summer")
SEASON_LABELS: dict[str, str] = {"summer": "夏月(6-9月)", "non_summer": "非夏月"}
CUSTOMER_TYPE_INDUSTRY = "工業低壓"

DEFAULT_SECTOR = SECTOR_INDUSTRY
DATA_YEAR_MIN = 2023
DATA_YEAR_MAX = 2026


def normalize_city(value: str | None) -> City | None:
    """Map a city name, alias, or code to its :class:`City`, else ``None``."""

    if not value:
        return None
    key = value.strip()
    if key.upper() in CITY_BY_CODE:
        return CITY_BY_CODE[key.upper()]
    return _ALIAS_TO_CITY.get(key.replace("台", "臺"))


def resolve_cities(value: str | None) -> list[City]:
    """Resolve a comma separated city filter to cities, defaulting to all."""

    if not value:
        return list(CITIES)
    resolved: list[City] = []
    for part in value.split(","):
        city = normalize_city(part)
        if city and city not in resolved:
            resolved.append(city)
    return resolved


def season_for_month(month: int) -> str:
    """Taipower summer pricing runs June through September inclusive."""

    return "summer" if 6 <= month <= 9 else "non_summer"


def month_label(year: int, month: int) -> str:
    return f"{year}-{month:02d}"
