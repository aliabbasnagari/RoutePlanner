from django.db import models


class FuelStation(models.Model):
    """A truck stop from the OPIS file, de-duplicated by OPIS id.

    lat/lon are the centroid of the station's city (the source file has no
    coordinates); ``price`` is the lowest retail price listed for the stop.
    """

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField(null=True, blank=True)
    price = models.FloatField(help_text="Retail price, USD per gallon")
    lat = models.FloatField()
    lon = models.FloatField()

    class Meta:
        ordering = ["opis_id"]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
