"""Production-hardened FastAPI backend for FireWatch AI (SIH26162 v2.0)."""
import time
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ai_engine.fire_classifier import IndustrialFireClassifier
from backend.database import SessionLocal, ThermalHotspot, init_db

ROOT_DIR = Path(__file__).resolve().parent.parent
MAX_CSV_BYTES = 5 * 1024 * 1024
RATE_MAX = 40
RATE_WINDOW = 60
_rate_hits: dict[str, deque[float]] = defaultdict(deque)

init_db()
classifier = IndustrialFireClassifier()

app = FastAPI(title="FireWatch AI (SIH26162 v2.0) — Industrial Fire & Persistent Thermal Classification")
app.mount("/static", StaticFiles(directory=str(ROOT_DIR / "frontend" / "static")), name="static")
templates = Jinja2Templates(directory=str(ROOT_DIR / "frontend" / "templates"))


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    # IMPORTANT: strict-origin-when-cross-origin keeps OSM / Satellite map tile servers from returning 403!
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def _check_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    bucket = _rate_hits[client_ip]
    while bucket and (now - bucket[0]) > RATE_WINDOW:
        bucket.popleft()
    if len(bucket) >= RATE_MAX:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a moment.")
    bucket.append(now)


def _save_hotspot_dict(db, res: dict[str, Any]) -> ThermalHotspot:
    row = ThermalHotspot(
        lat=res["lat"], lng=res["lng"], frp_mw=res["frp_mw"], brightness_k=res["brightness_k"],
        confidence_pct=res["confidence_pct"], persistence_days=res["persistence_days"],
        is_night=res["is_night"], satellite=res["satellite"],
        classification=res["classification"], model_confidence_pct=res["model_confidence_pct"],
        severity=res["severity"], nearest_facility=res["nearest_facility"],
        facility_type=res["facility_type"], facility_state=res["facility_state"],
        distance_km=res["distance_km"], recommended_action=res["recommended_action"],
    )
    db.add(row)
    return row


def _bootstrap_seed_hotspots() -> None:
    db = SessionLocal()
    try:
        if db.query(ThermalHotspot).count() > 0:
            return
        seed_samples = [
            (17.5320, 78.1890, 148.5, 386.0, 94.0, 0.5, True, "VIIRS-SNPP"),
            (21.6290, 73.0180, 165.0, 395.0, 96.0, 1.0, True, "VIIRS-NOAA20"),
            (19.0970, 73.0280, 122.0, 372.0, 91.0, 0.5, False, "VIIRS-SNPP"),
            (18.7565, 79.4560, 42.0, 338.0, 88.0, 24.0, False, "VIIRS-SNPP"),
            (22.2260, 84.8650, 55.0, 344.0, 92.0, 28.0, True, "MODIS-Aqua"),
            (22.3695, 69.8595, 48.0, 340.0, 90.0, 30.0, False, "VIIRS-NOAA20"),
            (18.4200, 79.9500, 62.0, 351.0, 84.0, 1.5, False, "VIIRS-SNPP"),
            (17.9200, 78.8800, 6.5, 305.0, 28.0, 0.0, False, "MODIS-Terra"),
        ]
        for lat, lng, frp, br, conf, pers, night, sat in seed_samples:
            res = classifier.classify_hotspot(lat, lng, frp, br, conf, pers, night, sat)
            _save_hotspot_dict(db, res)
        db.commit()
    finally:
        db.close()


_bootstrap_seed_hotspots()


class HotspotRequest(BaseModel):
    lat: Any
    lng: Any
    frp_mw: Any
    brightness_k: Any = 340.0
    confidence_pct: Any = 85.0
    persistence_days: Any = 1.0
    is_night: bool = False
    satellite: str = "VIIRS-SNPP"


class FirmsConfigRequest(BaseModel):
    map_key: str | None = None


class FirmsFetchRequest(BaseModel):
    days: int = 1
    max_rows: int = 40


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/health")
def api_health():
    db = SessionLocal()
    try:
        return {
            "status": "ok",
            "sih_id": "SIH26162",
            "osm_facilities": len(classifier.osm_index.facilities),
            "hotspots_indexed": db.query(ThermalHotspot).count(),
            "spatial_index": "scipy.cKDTree",
            "model_metrics": classifier.metrics,
            "firms": classifier.get_firms_status(),
        }
    finally:
        db.close()


@app.get("/api/firms-config")
def get_firms_config():
    return classifier.get_firms_status()


@app.post("/api/firms-config")
def set_firms_config(body: FirmsConfigRequest):
    return classifier.configure_firms(body.map_key)


@app.post("/api/hotspots/fetch-live-firms")
def fetch_live_firms(body: FirmsFetchRequest, request: Request):
    _check_rate_limit(request.client.host if request.client else "local")
    try:
        parsed = classifier.fetch_live_nasa_firms(days=body.days, max_rows=min(max(body.max_rows, 5), 100))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db = SessionLocal()
    try:
        for res in parsed:
            _save_hotspot_dict(db, res)
        db.commit()
        return {"status": "fetched", "rows_processed": len(parsed), "sample": parsed[:3]}
    finally:
        db.close()


@app.get("/api/facilities")
def list_facilities():
    return {
        "count": len(classifier.osm_index.facilities),
        "source": classifier.osm_index.source,
        "facilities": classifier.osm_index.facilities,
    }


@app.get("/api/hotspots")
def list_hotspots(classification: str = "", limit: int = 100):
    limit = max(1, min(limit, 250))
    db = SessionLocal()
    try:
        q = db.query(ThermalHotspot)
        if classification.strip():
            q = q.filter(ThermalHotspot.classification == classification.strip().upper())
        rows = q.order_by(ThermalHotspot.id.desc()).limit(limit).all()
        items = [r.to_dict() for r in rows]

        all_rows = db.query(ThermalHotspot).all()
        counts = Counter(r.classification for r in all_rows)
        return {
            "count": len(items),
            "model_metrics": classifier.metrics,
            "summary": {
                "total": len(all_rows),
                "critical_industrial_fires": counts["CRITICAL_INDUSTRIAL_FIRE"],
                "persistent_thermal_sources": counts["PERSISTENT_THERMAL_SOURCE"],
                "agri_forest_fires": counts["AGRICULTURAL_OR_FOREST_FIRE"],
                "low_confidence_noise": counts["LOW_CONFIDENCE_NOISE"],
                "unacknowledged_critical": sum(1 for r in all_rows if r.severity == "CRITICAL" and not r.acknowledged),
            },
            "hotspots": items,
        }
    finally:
        db.close()


@app.post("/api/hotspots/classify")
def classify_single_hotspot(body: HotspotRequest, request: Request):
    _check_rate_limit(request.client.host if request.client else "local")
    try:
        res = classifier.classify_hotspot(
            lat=body.lat, lng=body.lng, frp_mw=body.frp_mw,
            brightness_k=body.brightness_k, confidence_pct=body.confidence_pct,
            persistence_days=body.persistence_days, is_night=body.is_night, satellite=body.satellite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db = SessionLocal()
    try:
        row = _save_hotspot_dict(db, res)
        db.commit()
        db.refresh(row)
        return {"status": "classified", "hotspot": row.to_dict()}
    finally:
        db.close()


@app.post("/api/hotspots/upload-firms")
async def upload_firms_csv(file: UploadFile = File(...)):
    filename = (file.filename or "firms.csv").lower()
    if not filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv NASA FIRMS files are supported.")
    raw = await file.read(MAX_CSV_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV exceeds 5 MB upload limit.")

    try:
        parsed = classifier.parse_firms_csv(raw.decode("utf-8", errors="replace"), max_rows=150)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db = SessionLocal()
    try:
        for res in parsed:
            _save_hotspot_dict(db, res)
        db.commit()
        return {"status": "ingested", "rows_processed": len(parsed), "sample": parsed[:3]}
    finally:
        db.close()


@app.post("/api/hotspots/{hotspot_id}/ack")
def acknowledge_hotspot(hotspot_id: int):
    db = SessionLocal()
    try:
        row = db.get(ThermalHotspot, hotspot_id)
        if not row:
            raise HTTPException(status_code=404, detail="Hotspot not found.")
        row.acknowledged = True
        db.commit()
        return {"status": "acknowledged", "id": hotspot_id}
    finally:
        db.close()


@app.post("/api/demo/reset")
def reset_demo():
    db = SessionLocal()
    try:
        db.query(ThermalHotspot).delete()
        db.commit()
        _bootstrap_seed_hotspots()
        return {"status": "reset_complete"}
    finally:
        db.close()
