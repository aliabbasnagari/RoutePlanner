import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from trips.models import FuelStation
from trips.services import geo


class Command(BaseCommand):
    help = "Load the OPIS fuel price CSV: de-duplicate by truckstop id, drop non-US rows, attach coordinates."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default="fuel-prices-for-be-assessment.csv")

    def handle(self, *args, csv_path, **opts):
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

        objs, missing = [], []
        for row in best.values():
            hit = geo.lookup_city(row["city"], row["state"])
            if hit is None:
                missing.append(row)
                continue
            objs.append(FuelStation(lat=hit[0], lon=hit[1], **row))

        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(objs, batch_size=500)
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(objs)} stations ({len(best)} unique US stops)."))
        if missing:
            self.stdout.write(
                self.style.WARNING(
                    f"{len(missing)} stations skipped, city not found: "
                    + ", ".join(sorted({f"{m['city']}, {m['state']}" for m in missing})[:15])
                    + (" ..." if len({m['city'] for m in missing}) > 15 else "")
                )
            )
