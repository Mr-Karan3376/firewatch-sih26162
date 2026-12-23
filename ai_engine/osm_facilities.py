"""CSV-driven OSM Industrial Facilities registry + fast O(log M) KD-Tree spatial proximity index."""
import csv
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

EARTH_RADIUS_KM = 6371.0
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OSM_CSV = ROOT_DIR / "data" / "osm_facilities.csv"

FALLBACK_FACILITIES = [
    {"id": "osm_01", "name": "NTPC Ramagundam Super Thermal Power", "type": "power_plant", "state": "Telangana", "lat": 18.7557, "lng": 79.4552, "hazard_tier": "HIGH", "expected_thermal": True},
    {"id": "osm_03", "name": "Pashamylaram Chemical & Pharma Park", "type": "chemical_plant", "state": "Telangana", "lat": 17.5305, "lng": 78.1872, "hazard_tier": "CRITICAL", "expected_thermal": False},
    {"id": "osm_07", "name": "Rourkela Steel Plant (SAIL)", "type": "steel_plant", "state": "Odisha", "lat": 22.2255, "lng": 84.8644, "hazard_tier": "HIGH", "expected_thermal": True},
]


def load_osm_facilities_csv(csv_path: Path | None = None) -> tuple[list[dict[str, Any]], str]:
    path = csv_path or DEFAULT_OSM_CSV
    if not path.exists():
        return list(FALLBACK_FACILITIES), "builtin_fallback"

    loaded = []
    with path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                lat = float(row["lat"])
                lng = float(row["lng"])
                if not (math.isfinite(lat) and math.isfinite(lng)):
                    continue
                loaded.append({
                    "id": row.get("id", f"osm_{len(loaded)+1}").strip(),
                    "name": row["name"].strip(),
                    "type": row.get("type", "industrial").strip(),
                    "state": row.get("state", "India").strip(),
                    "lat": lat,
                    "lng": lng,
                    "hazard_tier": row.get("hazard_tier", "HIGH").strip().upper(),
                    "expected_thermal": str(row.get("expected_thermal", "0")).strip().lower() in {"1", "true", "yes"},
                })
            except (KeyError, ValueError, TypeError):
                continue

    if not loaded:
        return list(FALLBACK_FACILITIES), "builtin_fallback"
    return loaded, f"csv:{path.name}"


def _latlng_to_unit_xyz(lat: float, lng: float) -> tuple[float, float, float]:
    lat_r = math.radians(lat)
    lng_r = math.radians(lng)
    return (
        math.cos(lat_r) * math.cos(lng_r),
        math.cos(lat_r) * math.sin(lng_r),
        math.sin(lat_r),
    )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


class OSMFacilityIndex:
    """Fast O(log M) spatial KD-Tree index built from swappable data/osm_facilities.csv."""

    def __init__(self, csv_path: Path | None = None) -> None:
        self.facilities, self.source = load_osm_facilities_csv(csv_path)
        coords = np.array([_latlng_to_unit_xyz(f["lat"], f["lng"]) for f in self.facilities], dtype=np.float64)
        self.tree = cKDTree(coords)

    def nearest_facility(self, lat: float, lng: float) -> dict[str, Any]:
        xyz = np.array(_latlng_to_unit_xyz(lat, lng), dtype=np.float64)
        _, idx = self.tree.query(xyz, k=1)
        fac = self.facilities[int(idx)]
        dist_km = round(haversine_km(lat, lng, fac["lat"], fac["lng"]), 2)
        return {
            "facility": fac,
            "distance_km": dist_km,
            "within_industrial_zone": dist_km <= 3.5,
        }
