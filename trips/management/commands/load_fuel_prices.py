import csv
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from trips.models import FuelStation
from trips.services import geo, stations


class Command(BaseCommand):
    help = "Load the OPIS fuel price CSV: de-duplicate by truckstop id, drop non-US rows, attach coordinates."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default="fuel-prices-for-be-assessment.csv")
        parser.add_argument(
            "--online",
            action="store_true",
            help="Geocode cities missing from the offline gazetteer with Nominatim (1 request/sec) "
            "and remember them in trips/data/geocode_cache.csv.",
        )


    def handle(self, *args, csv_path, online, **opts):
        path = Path(csv_path)
        if not path.exists():
            raise CommandError(f"{path} not found")

        best = {}  # opis id -> row with the lowest price
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                state = r["State"].strip().upper()
                if state not in geo.US_STATES:
                    continue  # Canadian provinces etc.
                row = {
                    "opis_id": int(r["OPIS Truckstop ID"]),
                    "name": " ".join(r["Truckstop Name"].split()),
                    "address": " ".join(r["Address"].split()),
                    "city": " ".join(r["City"].split()),
                    "state": state,
                    "rack_id": int(r["Rack ID"]) if r["Rack ID"].strip() else None,
                    "price": float(r["Retail Price"]),
                }
                cur = best.get(row["opis_id"])
                if cur is None or row["price"] < cur["price"]:
                    best[row["opis_id"]] = row

        cache_rows, objs, missing = [], [], []
        last_call = 0.0
        for row in best.values():
            hit = geo.lookup_city(row["city"], row["state"])
            if hit is None and online:
                wait = 1.1 - (time.time() - last_call)
                if wait > 0:
                    time.sleep(wait)
                last_call = time.time()
                try:
                    hit = geo.nominatim(f"{row['city']}, {row['state']}, USA")
                except Exception as exc:  # noqa: BLE001
                    self.stderr.write(f"geocode failed for {row['city']}, {row['state']}: {exc}")
                if hit and (row["state"], row["city"]) not in {(c[0], c[1]) for c in cache_rows}:
                    cache_rows.append((row["state"], row["city"], hit[0], hit[1]))
            if hit is None:
                missing.append(row)
                continue
            objs.append(FuelStation(lat=hit[0], lon=hit[1], **row))

        if cache_rows:
            cache_path = geo.DATA_DIR / "geocode_cache.csv"
            new = not cache_path.exists()
            with open(cache_path, "a", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["state", "name", "lat", "lon"])
                w.writerows(cache_rows)


        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(objs, batch_size=500)
        stations.reset_index()
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(objs)} stations ({len(best)} unique US stops)."))
        if missing:
            self.stdout.write(
                self.style.WARNING(
                    f"{len(missing)} stations skipped, city not found: "
                    + ", ".join(sorted({f"{m['city']}, {m['state']}" for m in missing})[:15])
                    + (" ..." if len({m['city'] for m in missing}) > 15 else "")
                    + "  (re-run with --online to geocode them)"
                )
            )
