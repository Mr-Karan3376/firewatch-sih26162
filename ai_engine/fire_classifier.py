"""CSV-Driven Scikit-learn Industrial Fire vs. Persistent Thermal Source Classifier (SIH26162 v2.0)."""
import csv
import io
import math
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*_args, **_kwargs):
        return False

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

from ai_engine.osm_facilities import OSMFacilityIndex

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
DEFAULT_TRAIN_CSV = ROOT_DIR / "data" / "fire_training.csv"

CLASSES = [
    "CRITICAL_INDUSTRIAL_FIRE",
    "PERSISTENT_THERMAL_SOURCE",
    "AGRICULTURAL_OR_FOREST_FIRE",
    "LOW_CONFIDENCE_NOISE",
]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}


def parse_finite_float(val: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(val, bool):
        raise ValueError(f"'{name}' must be numeric, not boolean.")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"'{name}' must be a valid number.") from exc
    if not math.isfinite(num):
        raise ValueError(f"'{name}' must be finite (NaN/Infinity rejected).")
    if num < lo or num > hi:
        raise ValueError(f"'{name}' must be between {lo} and {hi}.")
    return num


class IndustrialFireClassifier:
    """
    Trains on `data/fire_training.csv` (80/20 hold-out accuracy & Macro-F1 reported live)
    and uses O(log M) KD-Tree OSM facility lookup + optional live NASA FIRMS API ingestion.
    """

    def __init__(self, train_csv: Path | None = None, osm_csv: Path | None = None) -> None:
        self.osm_index = OSMFacilityIndex(osm_csv)
        self.firms_map_key: str = os.getenv("NASA_FIRMS_MAP_KEY", "").strip()
        self.last_firms_error: str | None = None
        self.metrics: dict[str, Any] = {}
        self.model = self._train_from_csv(train_csv or DEFAULT_TRAIN_CSV)

    def configure_firms(self, map_key: str | None = None) -> dict[str, Any]:
        if map_key is not None:
            self.firms_map_key = map_key.strip()
        self.last_firms_error = None
        return self.get_firms_status()

    def get_firms_status(self) -> dict[str, Any]:
        return {
            "firms_api_configured": bool(self.firms_map_key),
            "mode": "live_nasa_firms" if self.firms_map_key else "offline_csv_ready",
            "osm_source": self.osm_index.source,
            "osm_sites_count": len(self.osm_index.facilities),
            "last_error": self.last_firms_error,
        }

    def _train_from_csv(self, csv_path: Path) -> RandomForestClassifier:
        X_rows, y_rows = [], []
        source_label = "builtin_synthetic_fallback"

        if csv_path.exists():
            with csv_path.open("r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    lbl = (row.get("label") or "").strip().upper()
                    if lbl not in CLASS_TO_IDX:
                        continue
                    try:
                        X_rows.append([
                            float(row["frp_mw"]),
                            float(row["brightness_k"]),
                            float(row["confidence_pct"]),
                            float(row["persistence_days"]),
                            float(row["dist_km"]),
                            float(row["expected_thermal"]),
                            float(row["is_night"]),
                        ])
                        y_rows.append(CLASS_TO_IDX[lbl])
                    except (KeyError, ValueError):
                        continue
            if len(X_rows) >= 40:
                source_label = f"csv:{csv_path.name}"

        if len(X_rows) < 40:
            rng = np.random.default_rng(26162)
            X_rows, y_rows = [], []
            for _ in range(300):
                X_rows.append([rng.uniform(45, 260), rng.uniform(345, 420), rng.uniform(75, 100), rng.uniform(0, 2), rng.uniform(0.05, 3.2), rng.choice([0, 1]), rng.choice([0, 1])])
                y_rows.append(0)
                X_rows.append([rng.uniform(12, 75), rng.uniform(315, 358), rng.uniform(65, 98), rng.uniform(7, 30), rng.uniform(0.05, 2.5), 1.0, rng.choice([0, 1])])
                y_rows.append(1)
                X_rows.append([rng.uniform(18, 180), rng.uniform(320, 390), rng.uniform(60, 98), rng.uniform(0, 4), rng.uniform(5, 60), 0.0, rng.choice([0, 1])])
                y_rows.append(2)
                X_rows.append([rng.uniform(0.5, 14), rng.uniform(295, 318), rng.uniform(10, 48), rng.uniform(0, 2), rng.uniform(0.2, 40), rng.choice([0, 1]), rng.choice([0, 1])])
                y_rows.append(3)

        X = np.array(X_rows, dtype=np.float32)
        y = np.array(y_rows, dtype=np.int32)
        X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=26162)

        clf = RandomForestClassifier(n_estimators=100, max_depth=10, random_state=26162)
        clf.fit(X_tr, y_tr)
        preds = clf.predict(X_te)

        self.metrics = {
            "dataset_source": source_label,
            "osm_source": self.osm_index.source,
            "total_rows": int(len(X)),
            "train_rows": int(len(X_tr)),
            "test_rows": int(len(X_te)),
            "holdout_accuracy_pct": round(float(accuracy_score(y_te, preds)) * 100.0, 2),
            "holdout_macro_f1": round(float(f1_score(y_te, preds, average="macro")), 4),
            "algorithm": "RandomForestClassifier (100 trees) + scipy.cKDTree O(log M)",
        }
        return clf

    def classify_hotspot(
        self,
        lat: Any,
        lng: Any,
        frp_mw: Any,
        brightness_k: Any = 335.0,
        confidence_pct: Any = 82.0,
        persistence_days: Any = 1.0,
        is_night: bool = False,
        satellite: str = "VIIRS-SNPP",
    ) -> dict[str, Any]:
        lat_f = parse_finite_float(lat, "lat", -90.0, 90.0)
        lng_f = parse_finite_float(lng, "lng", -180.0, 180.0)
        frp = parse_finite_float(frp_mw, "frp_mw", 0.0, 2000.0)
        bright = parse_finite_float(brightness_k, "brightness_k", 250.0, 600.0)
        conf = parse_finite_float(confidence_pct, "confidence_pct", 0.0, 100.0)
        persist = parse_finite_float(persistence_days, "persistence_days", 0.0, 365.0)
        night_flag = 1.0 if bool(is_night) else 0.0

        nearest = self.osm_index.nearest_facility(lat_f, lng_f)
        fac = nearest["facility"]
        dist_km = nearest["distance_km"]
        exp_therm = 1.0 if fac["expected_thermal"] else 0.0

        vec = np.array([[frp, bright, conf, persist, dist_km, exp_therm, night_flag]], dtype=np.float32)
        pred_idx = int(self.model.predict(vec)[0])
        proba = float(np.max(self.model.predict_proba(vec)[0]))
        cls_name = CLASSES[pred_idx]

        # Domain guardrail: sudden extreme FRP spike (>110 MW) inside an industrial zone is ALWAYS escalated
        if dist_km <= 3.5 and frp >= 110.0 and conf >= 70.0 and persist <= 2.0:
            cls_name = "CRITICAL_INDUSTRIAL_FIRE"

        if cls_name == "CRITICAL_INDUSTRIAL_FIRE":
            severity = "CRITICAL"
            action = f"IMMEDIATE DISPATCH: Anomalous thermal spike ({frp} MW) {dist_km} km from {fac['name']} ({fac['type']}). Alert district fire control & plant safety."
        elif cls_name == "PERSISTENT_THERMAL_SOURCE":
            severity = "INFO"
            action = f"Routine persistent thermal signature ({persist:.0f} days) matching {fac['name']}. Suppress false alarm; continue passive monitoring."
        elif cls_name == "AGRICULTURAL_OR_FOREST_FIRE":
            severity = "MEDIUM"
            action = f"Non-industrial fire detected ({dist_km} km from nearest plant). Route to Forest/Revenue department for verification."
        else:
            severity = "LOW"
            action = "Low-confidence satellite artifact / glint. Hold for next VIIRS/MODIS overpass confirmation."

        return {
            "lat": round(lat_f, 5),
            "lng": round(lng_f, 5),
            "frp_mw": round(frp, 1),
            "brightness_k": round(bright, 1),
            "confidence_pct": round(conf, 1),
            "persistence_days": round(persist, 1),
            "is_night": bool(night_flag),
            "satellite": str(satellite)[:32] or "VIIRS-SNPP",
            "classification": cls_name,
            "model_confidence_pct": round(proba * 100.0, 1),
            "severity": severity,
            "nearest_facility": fac["name"],
            "facility_type": fac["type"],
            "facility_state": fac["state"],
            "distance_km": dist_km,
            "within_industrial_zone": nearest["within_industrial_zone"],
            "recommended_action": action,
        }

    def parse_firms_csv(self, csv_text: str, max_rows: int = 200) -> list[dict[str, Any]]:
        reader = csv.DictReader(io.StringIO(csv_text))
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or missing headers.")

        results = []
        for idx, row in enumerate(reader):
            if idx >= max_rows:
                break
            norm = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items() if k}
            lat = norm.get("latitude") or norm.get("lat")
            lng = norm.get("longitude") or norm.get("lng") or norm.get("lon")
            frp = norm.get("frp") or norm.get("frp_mw")
            if not lat or not lng or not frp:
                continue
            bright = norm.get("bright_ti4") or norm.get("brightness") or norm.get("brightness_k") or "335"
            conf_raw = norm.get("confidence") or norm.get("confidence_pct") or "80"
            conf_map = {"l": "35", "n": "75", "h": "95", "low": "35", "nominal": "75", "high": "95"}
            conf = conf_map.get(conf_raw.lower(), conf_raw)
            persist = norm.get("persistence_days") or "1"
            dn = (norm.get("daynight") or "D").upper()
            sat = norm.get("satellite") or "VIIRS-SNPP"
            try:
                results.append(self.classify_hotspot(lat, lng, frp, bright, conf, persist, dn == "N", sat))
            except ValueError:
                continue

        if not results:
            raise ValueError("No valid FIRMS hotspot rows found. Required columns: latitude, longitude, frp.")
        return results

    def fetch_live_nasa_firms(self, area_bbox: str = "68,6,98,37", days: int = 1, max_rows: int = 50) -> list[dict[str, Any]]:
        """Fetches live VIIRS_SNPP_NRT hotspots from NASA FIRMS Area API when MAP_KEY is configured."""
        if not self.firms_map_key:
            raise ValueError("NASA_FIRMS_MAP_KEY is not configured. Click 'NASA FIRMS API' in the navbar to enter a free key, or use Batch CSV Upload offline.")

        days_clamped = max(1, min(int(days), 5))
        url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{self.firms_map_key}/VIIRS_SNPP_NRT/{area_bbox}/{days_clamped}"
        req = urllib.request.Request(url, headers={"User-Agent": "FireWatch-SIH26162/2.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                csv_text = resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError) as exc:
            self.last_firms_error = str(exc)[:200]
            raise ValueError(f"Could not reach NASA FIRMS API ({self.last_firms_error}). You can upload sample_data/sample_nasa_firms.csv offline instead.") from exc

        if "Invalid MAP_KEY" in csv_text or "latitude" not in csv_text.lower():
            self.last_firms_error = csv_text[:160].strip()
            raise ValueError(f"NASA FIRMS returned an unexpected response: {self.last_firms_error}")

        self.last_firms_error = None
        return self.parse_firms_csv(csv_text, max_rows=max_rows)
