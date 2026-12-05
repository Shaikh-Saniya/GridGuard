"""Seed demonstration data for local development.

This module never creates the database schema. Schema ownership belongs to
Alembic (``alembic upgrade head``). The application only calls
:func:`seed_demo_data` when ``SEED_DEMO_DATA=true``; production deployments
must leave that flag disabled.

Run manually with::

    python -m scripts.seed
"""

import logging
import os
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.database.session import SessionLocal
from app.modules.alerts.models import Alert
from app.modules.anomaly.models import AnomalyResult
from app.modules.auth.models import User
from app.modules.dashboard.models import HealthScore
from app.modules.environment.models import EnvironmentalReading
from app.modules.maintenance.models import MaintenanceRecommendation
from app.modules.reports.models import Report
from app.modules.telemetry.models import SensorReading
from app.modules.transformer.models import Transformer

logger = logging.getLogger(__name__)

DEMO_OPERATOR_EMAIL = os.getenv("DEMO_OPERATOR_EMAIL", "operator@gridguard.ai")
DEMO_ADMIN_EMAIL = os.getenv("DEMO_ADMIN_EMAIL", "admin@gridguard.ai")
DEMO_OPERATOR_PASSWORD = os.getenv("DEMO_OPERATOR_PASSWORD", "gridguard123")
DEMO_ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "admin123")


def seed_demo_data() -> None:
    """Insert idempotent demonstration records.

    Existing rows are never overwritten, so the function is safe to call on
    every startup while demo mode is enabled.
    """
    db: Session = SessionLocal()
    try:
        _seed_users(db)
        _seed_transformers(db)
        tx1 = db.query(Transformer).filter(Transformer.transformer_code == "TX-101").first()
        if not tx1:
            return
        _seed_environment(db)
        _seed_telemetry(db, tx1)
        _seed_anomaly(db, tx1)
        _seed_maintenance(db, tx1)
        _seed_alerts(db, tx1)
        _seed_reports(db)
        db.commit()
        logger.info("Demo data seeding completed")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _seed_users(db: Session) -> None:
    if db.query(User).filter(User.email == DEMO_OPERATOR_EMAIL).first():
        return
    logger.warning(
        "Seeding demo accounts with development passwords. "
        "Never enable SEED_DEMO_DATA in production."
    )
    db.add_all(
        [
            User(
                email=DEMO_OPERATOR_EMAIL,
                hashed_password=get_password_hash(DEMO_OPERATOR_PASSWORD),
                full_name="Grid Control Operator",
                role="OPERATOR",
            ),
            User(
                email=DEMO_ADMIN_EMAIL,
                hashed_password=get_password_hash(DEMO_ADMIN_PASSWORD),
                full_name="Chief Grid Engineer",
                role="ADMIN",
            ),
        ]
    )
    db.flush()


def _seed_transformers(db: Session) -> None:
    if db.query(Transformer).filter(Transformer.transformer_code == "TX-101").first():
        return
    db.add_all(
        [
            Transformer(
                transformer_code="TX-101",
                name="Main Substation Transformer",
                location="North Substation - Bay 4",
                capacity="100 MVA",
                installation_date="2020-01-15",
                status="Normal",
            ),
            Transformer(
                transformer_code="TX-102",
                name="Auxiliary Power Transformer",
                location="East Substation - Bay 2",
                capacity="50 MVA",
                installation_date="2021-06-20",
                status="Normal",
            ),
        ]
    )
    db.flush()


def _seed_environment(db: Session) -> None:
    if db.query(EnvironmentalReading).count():
        return
    db.add(
        EnvironmentalReading(
            timestamp=datetime.utcnow(),
            location="Regional Substation Hub",
            ambient_temperature=32.7,
            humidity=63.0,
            pressure=1008.0,
            wind_speed=12.4,
            sea_surface_temp=29.1,
            enso_status="Active",
            enso_intensity="Moderate to Strong",
            oni=1.4,
            nino34=28.8,
            condition="Clear Sky",
        )
    )
    db.flush()


def _seed_telemetry(db: Session, tx: Transformer) -> None:
    if db.query(SensorReading).filter(SensorReading.transformer_id == tx.id).count():
        return
    now = datetime.utcnow()
    for i in range(14, -1, -1):
        ts = now - timedelta(hours=i * 12)
        temp = 68.4 if i == 0 else (64.0 + (i % 5) * 1.2)
        vib = 2.35 if i == 0 else (1.8 + (i % 3) * 0.2)
        curr = 156.8 if i == 0 else (145.0 + (i % 4) * 3.5)
        hum = 54.0 if i == 0 else (50.0 + (i % 6) * 1.5)

        db.add(
            SensorReading(
                transformer_id=tx.id,
                timestamp=ts,
                temperature=temp,
                ambient_temperature=32.7,
                humidity=hum,
                vibration=vib,
                current=curr,
                voltage=230.0,
                load=curr,
                power_factor=0.95,
            )
        )

        h_score = 87.0 if i == 0 else (70.0 + (i * 2) % 25)
        db.add(
            HealthScore(
                transformer_id=tx.id,
                timestamp=ts,
                health_score=h_score,
                status="Normal" if h_score >= 75 else "Warning",
                trend="stable",
            )
        )
    db.flush()


def _seed_anomaly(db: Session, tx: Transformer) -> None:
    if db.query(AnomalyResult).filter(AnomalyResult.transformer_id == tx.id).count():
        return
    db.add(
        AnomalyResult(
            transformer_id=tx.id,
            timestamp=datetime.utcnow(),
            anomaly_score=0.82,
            reconstruction_error=0.78,
            threshold=0.50,
            is_anomaly=True,
            status="High Anomaly",
            explanation=(
                "The current sensor pattern is significantly different from normal "
                "behavior. Possible cause: High thermal stress due to El Nino conditions."
            ),
            raw_features={"temperature": 68.4, "vibration": 2.35, "current": 156.8},
        )
    )
    db.flush()


def _seed_maintenance(db: Session, tx: Transformer) -> None:
    if db.query(MaintenanceRecommendation).filter(
        MaintenanceRecommendation.transformer_id == tx.id
    ).count():
        return
    db.add(
        MaintenanceRecommendation(
            transformer_id=tx.id,
            timestamp=datetime.utcnow(),
            risk_level="High Risk",
            risk_score=78.0,
            recommended_actions=[
                "Inspect cooling system",
                "Check transformer oil condition",
                "Verify load balancing",
                "Monitor temperature closely",
            ],
            reasons=[
                "High transformer temperature",
                "Increased vibration level",
                "High thermal stress due to El Nino conditions",
            ],
            suggested_timeframe="Within 3 Days",
            is_resolved=False,
        )
    )
    db.flush()


def _seed_alerts(db: Session, tx: Transformer) -> None:
    if db.query(Alert).filter(Alert.transformer_id == tx.id).count():
        return
    now = datetime.utcnow()
    db.add_all(
        [
            Alert(
                transformer_id=tx.id,
                timestamp=now - timedelta(minutes=10),
                alert_type="HIGH_TEMPERATURE",
                severity="CRITICAL",
                title="High Temperature Alert",
                message="Transformer Temperature reached 68.4 C",
                acknowledged=False,
            ),
            Alert(
                transformer_id=tx.id,
                timestamp=now - timedelta(minutes=14),
                alert_type="HIGH_VIBRATION",
                severity="HIGH",
                title="High Vibration Alert",
                message="Vibration level is 2.35 mm/s",
                acknowledged=False,
            ),
            Alert(
                transformer_id=tx.id,
                timestamp=now - timedelta(minutes=19),
                alert_type="HIGH_THERMAL_STRESS",
                severity="WARNING",
                title="High Thermal Stress",
                message="Thermal Stress Index is 0.78",
                acknowledged=False,
            ),
            Alert(
                transformer_id=tx.id,
                timestamp=now - timedelta(minutes=44),
                alert_type="SYSTEM_NORMAL",
                severity="INFO",
                title="System Normal",
                message="All parameters are within normal range",
                acknowledged=True,
            ),
        ]
    )
    db.flush()


def _seed_reports(db: Session) -> None:
    """Create the three demonstration reports once, in demo mode only."""
    if db.query(Report).count():
        return
    # Imported lazily so seeding does not require reportlab for other flows.
    from app.modules.reports.service import ReportService

    for report_type, title, date_range in (
        ("DAILY", "Daily Transformer Health Report", "May 25, 2025"),
        ("WEEKLY", "Weekly Operational Analytics Report", "May 19 - May 25, 2025"),
        ("MONTHLY", "Monthly Thermal Stress Overview", "May 2025"),
    ):
        try:
            ReportService.generate_report(db, report_type, title, date_range, "pdf")
        except Exception:  # pragma: no cover - optional demo convenience
            logger.exception("Could not seed %s demo report", report_type)


def seed_db() -> None:
    """Backward-compatible alias for older callers."""
    seed_demo_data()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_demo_data()
