"""Offline place lookup from the US Census gazetteer."""
import csv
import functools
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

US_STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
    "OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)


def norm(s: str) -> str:
    s = s.lower().strip().replace(".", "")
    s = re.sub(r"\bst(?=\s)", "saint", s)
    s = re.sub(r"\bste(?=\s)", "sainte", s)
    s = re.sub(r"\bft(?=\s)", "fort", s)
    s = re.sub(r"\bmt(?=\s)", "mount", s)
    return re.sub(r"[^a-z0-9]", "", s)


@functools.lru_cache(maxsize=1)
def gazetteer():
    """{(STATE, normalised name): (lat, lon, display name)}"""
    index = {}
    with open(DATA_DIR / "us_places.csv", encoding="utf-8", newline="") as f:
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

