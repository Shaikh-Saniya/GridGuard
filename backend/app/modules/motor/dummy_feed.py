import random
import uuid
from datetime import datetime

from app.modules.motor.config import motor_config
from app.modules.motor.schemas.ingest import IngestPayload


class DummyFeed:
    def __init__(self, motor_id: str = "motor-A", scenario: str = "normal", cfg=None, run_id: str | None = None):
        self.motor_id = motor_id
        self.scenario = scenario
        self.cfg = cfg or motor_config
        self.run_id = run_id or str(uuid.uuid4())
        self.t_amb = 32.0
        self.t_motor = 32.0
        spike_cfg = self.cfg.dummy_feed["scenarios"]["spike"]
        self.current_mA = float(spike_cfg["baseline_mA"])
        self.tick_count = 0

    def tick(self) -> IngestPayload:
        self.tick_count += 1
        scenario_cfg = self.cfg.dummy_feed["scenarios"][self.scenario]
        t_amb = self.t_amb
        current = self.current_mA

        if self.scenario == "high_ambient":
            t_amb += scenario_cfg["t_amb_offset_C"]
        if self.scenario == "high_load":
            current = self.cfg.motor["rated_current_mA"] * scenario_cfg["current_fraction_of_rated"]
        if self.scenario == "restricted_airflow":
            t_amb += random.uniform(-0.2, 0.2)
        if self.scenario == "spike" and self.tick_count % 30 == 0:
            current = scenario_cfg["baseline_mA"] + scenario_cfg["delta_mA"]

        if self.scenario == "flatline" and self.tick_count >= 60:
            t_amb = scenario_cfg["value"]
        else:
            t_amb += random.uniform(-0.3, 0.3)

        thermal_factor = 1.60 if self.scenario == "restricted_airflow" else 1.0
        self.t_motor = t_amb + random.uniform(20.0, 26.0) * thermal_factor
        voltage = random.uniform(228.0, 232.0)

        return IngestPayload(
            timestamp=datetime.utcnow(),
            run_id=self.run_id,
            source="DUMMY",
            motor_id=self.motor_id,
            t_amb=round(t_amb, 3),
            humidity=round(random.uniform(52.0, 56.0), 3),
            t_motor=round(self.t_motor, 3),
            current_mA=round(current, 3),
            voltage_V=round(voltage, 3),
            power_W=round(voltage * current / 1000.0, 3),
            vibration_count=random.randint(2, 8),
            pwm_setting=5,
            motor_state="RUNNING",
            sensor_ok=True,
            reason_code="OK",
            label=self.scenario,
        )
