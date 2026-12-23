"""SQLAlchemy SQLite database for FireWatch SIH26162 (Thermal Detections & Alert Dispatch)."""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT_DIR / "artifacts"
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = ARTIFACTS_DIR / "firewatch.db"
engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class ThermalHotspot(Base):
    __tablename__ = "thermal_hotspots"

    id = Column(Integer, primary_key=True, index=True)
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    frp_mw = Column(Float, nullable=False)
    brightness_k = Column(Float, nullable=False)
    confidence_pct = Column(Float, nullable=False)
    persistence_days = Column(Float, nullable=False)
    is_night = Column(Boolean, nullable=False, default=False)
    satellite = Column(String(32), nullable=False, default="VIIRS-SNPP")

    classification = Column(String(48), nullable=False)
    model_confidence_pct = Column(Float, nullable=False)
    severity = Column(String(16), nullable=False)
    nearest_facility = Column(String(160), nullable=False)
    facility_type = Column(String(48), nullable=False)
    facility_state = Column(String(48), nullable=False)
    distance_km = Column(Float, nullable=False)
    recommended_action = Column(String(320), nullable=False)
    acknowledged = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lat": self.lat,
            "lng": self.lng,
            "frp_mw": self.frp_mw,
            "brightness_k": self.brightness_k,
            "confidence_pct": self.confidence_pct,
            "persistence_days": self.persistence_days,
            "is_night": self.is_night,
            "satellite": self.satellite,
            "classification": self.classification,
            "model_confidence_pct": self.model_confidence_pct,
            "severity": self.severity,
            "nearest_facility": self.nearest_facility,
            "facility_type": self.facility_type,
            "facility_state": self.facility_state,
            "distance_km": self.distance_km,
            "recommended_action": self.recommended_action,
            "acknowledged": self.acknowledged,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
