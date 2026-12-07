"""Declarative SQLAlchemy base and model registry."""

from sqlalchemy.orm import declarative_base

Base = declarative_base()


def load_models() -> None:
    """Import every ORM model module so it registers on ``Base.metadata``.

    Importing models inside the function keeps this module free of circular
    imports: model modules import ``Base`` from here at import time.
    """
    # Transformer-side domain models
    import app.modules.alerts.models
    import app.modules.anomaly.models
    import app.modules.auth.models
    import app.modules.dashboard.models
    import app.modules.environment.models
    import app.modules.maintenance.models

    # Isolated motor domain models
    import app.modules.motor.models

    # Layer 3 unified incident management
    import app.modules.incidents.models

    import app.modules.reports.models
    import app.modules.telemetry.models
    import app.modules.transformer.models  # noqa: F401
    import app.modules.transformer.layer1_models  # noqa: F401
    import app.modules.replay.models  # noqa: F401
