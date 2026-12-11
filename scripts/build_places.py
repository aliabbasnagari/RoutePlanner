"""Build trips/data/us_places.csv from the US Census Gazetteer files.

Usage: python scripts/build_places.py <Gaz_place_national.txt> <Gaz_cousubs_national.txt> trips/data/us_places.csv
Places take priority over county subdivisions (New England towns, townships).
Only needed to regenerate the data file; the CSV is committed.
"""
import csv
import re
import sys

PLACE_SUFFIX = re.compile(
    r"\s+(city and borough|municipality|urban county|consolidated government|metro government|"
    r"unified government|\(balance\)|city|town|village|borough|CDP|comunidad|zona urbana)$", re.I)
SUB_SUFFIX = re.compile(r"\s+(town|township|city|village|borough|CCD|plantation|UT|gore|grant|location|purchase)$", re.I)


def load(path, suffix, out):
    with open(path, encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        delim = "|" if header.count("|") > header.count("\t") else "\t"
        cols = [c.strip().upper() for c in header.rstrip("\r\n").split(delim)]
        i_st, i_name = cols.index("USPS"), cols.index("NAME")
        i_lat, i_lon = cols.index("INTPTLAT"), cols.index("INTPTLONG")
        need = max(i_st, i_name, i_lat, i_lon)
        for line in f:
            r = line.rstrip("\r\n").split(delim)
            if len(r) <= need:
                continue  # skip blank/short lines
            name = suffix.sub("", r[i_name].strip())
            out.setdefault((r[i_st].strip(), name), (r[i_lat].strip(), r[i_lon].strip()))


places, cousubs, dst = sys.argv[1:4]
out = {}
load(places, PLACE_SUFFIX, out)   # places first so they take priority
load(cousubs, SUB_SUFFIX, out)
with open(dst, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["state", "name", "lat", "lon"])
    for (st, n), (la, lo) in sorted(out.items()):
        w.writerow([st, n, la, lo])
print(len(out), "places written")