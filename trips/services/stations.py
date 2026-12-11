"""In-memory station table (loaded once per process) so requests never hit the DB."""
import threading
from dataclasses import dataclass

import numpy as np

from ..models import FuelStation

_lock = threading.Lock()
_index = None


@dataclass
class StationIndex:
    rows: list  # list[FuelStation], parallel to the arrays below
    lat: np.ndarray
    lon: np.ndarray
    price: np.ndarray


def get_index() -> StationIndex:
    global _index
    if _index is None:
        with _lock:
            if _index is None:
                rows = list(FuelStation.objects.all())
                _index = StationIndex(
                    rows,
                    np.array([r.lat for r in rows]),
                    np.array([r.lon for r in rows]),
                    np.array([r.price for r in rows]),
                )
    return _index


def reset_index():
    global _index
    _index = None
