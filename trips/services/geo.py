"""Offline place lookup (US Census gazetteer) plus a Nominatim fallback."""
import csv
import functools
import re
from pathlib import Path
import requests
from django.conf import settings
from django.core.cache import cache


DATA_DIR = Path(__file__).resolve().parent.parent / "data"

US_STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
    "OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)

_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*$")
# USA incl. Alaska/Hawaii, loosely.
_LAT_RANGE, _LON_RANGE = (17.0, 72.0), (-180.0, -64.0)


class LocationError(ValueError):
    pass



def norm(s: str) -> str:
    s = s.lower().strip().replace(".", "")
    s = re.sub(r"\bst(?=\s)", "saint", s)
    s = re.sub(r"\bste(?=\s)", "sainte", s)
    s = re.sub(r"\bft(?=\s)", "fort", s)
    s = re.sub(r"\bmt(?=\s)", "mount", s)
    return re.sub(r"[^a-z0-9]", "", s)


@functools.lru_cache(maxsize=1)
def gazetteer():
    """{(STATE, normalised name): (lat, lon, display name)}; Census data + geocode cache."""
    index = {}
    for fname in ("us_places.csv", "geocode_cache.csv"):
        path = DATA_DIR / fname
        if not path.exists():
            continue
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                index.setdefault((r["state"], norm(r["name"])), (float(r["lat"]), float(r["lon"]), r["name"]))
    return index



@functools.lru_cache(maxsize=1)
def _bigger_cities():
    """geonamescache (offline) - covers consolidated cities the Census 'place' list misses."""
    import geonamescache

    out = {}
    for c in sorted(geonamescache.GeonamesCache().get_cities().values(), key=lambda c: c["population"]):
        if c["countrycode"] == "US":
            out[(c["admin1code"], norm(c["name"]))] = (c["latitude"], c["longitude"], c["name"])
    return out


def lookup_city(city: str, state: str):
    key = (state.strip().upper(), norm(city))
    return gazetteer().get(key) or _bigger_cities().get(key)

def nominatim(query: str):
    """Geocode free text via Nominatim (US only). Cached; returns (lat, lon, label) or None."""
    ck = "nominatim:" + norm(query)
    hit = cache.get(ck)
    if hit is not None:
        return hit or None
    resp = requests.get(
        f"{settings.NOMINATIM_URL}/search",
        params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "us"},
        headers={"User-Agent": settings.HTTP_USER_AGENT},
        timeout=settings.ROUTING_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    data = resp.json()
    result = (float(data[0]["lat"]), float(data[0]["lon"]), data[0]["display_name"]) if data else False
    print(f"test nominatim({query!r}) -> {result}")
    cache.set(ck, result, 24 * 3600)
    return result or None

def resolve_location(text: str):
    """'lat,lon' | 'City, ST' | free-form address  ->  (lat, lon, label)."""
    if not text or not text.strip():
        raise LocationError("empty location")
    m = _COORD_RE.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (_LAT_RANGE[0] <= lat <= _LAT_RANGE[1] and _LON_RANGE[0] <= lon <= _LON_RANGE[1]):
            raise LocationError(f"coordinates {lat},{lon} are outside the USA")
        return lat, lon, f"{lat:.5f},{lon:.5f}"

    m = re.match(r"^\s*([^,]+?)\s*,\s*([A-Za-z]{2})(?:\s*,?\s*(?:USA?|United States))?\s*$", text)
    if m and m.group(2).upper() in US_STATES:
        hit = lookup_city(m.group(1), m.group(2))
        if hit:
            return hit[0], hit[1], f"{hit[2]}, {m.group(2).upper()}"

    try:
        hit = nominatim(text)
    except requests.RequestException as exc:
        raise LocationError(f"could not geocode {text!r}: {exc}") from exc
    if not hit:
        raise LocationError(f"could not find a US location for {text!r}")
    return hit

