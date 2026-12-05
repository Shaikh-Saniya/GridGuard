import threading


class BaselineStore:
    def __init__(self):
        self._baselines = {}
        self._lock = threading.Lock()

    def get(self, motor_id: str, source: str, metric: str):
        with self._lock:
            return self._baselines.get((motor_id, source, metric))

    def put(self, motor_id: str, source: str, metric: str, baseline):
        with self._lock:
            self._baselines[(motor_id, source, metric)] = baseline

    def seed_dummy(self, motor_id: str, cfg):
        motor = cfg.motor
        physics = cfg.physics
        min_samples = cfg.baseline["min_samples"]
        seeded_values = {
            "t_amb": (30.0, 2.0),
            "t_motor": (motor["rated_temp_C"], motor["rated_temp_C"] * 0.05),
            "current_mA": (motor["rated_current_mA"] * 0.8, motor["rated_current_mA"] * 0.1),
            "voltage_V": (motor["rated_voltage_V"], 2.0),
            "vibration_count_per_min": (motor["expected_vibration_count_per_min"], 2.0),
            "residual_K": (0.0, 2.0),
            "rise_rate_c_per_min": (0.5, 0.3),
            "tau_s": (physics["tau_s"], physics["tau_s"] * 0.15),
        }
        for metric, (mean, std) in seeded_values.items():
            baseline = type("Baseline", (), {
                "mean": mean,
                "std": std,
                "min": mean - std,
                "max": mean + std,
                "p50": mean,
                "p95": mean + 1.645 * std,
                "sample_count": min_samples,
                "seeded": True,
                "source": "DUMMY",
            })()
            self.put(motor_id, "DUMMY", metric, baseline)

    def seed_source(self, motor_id: str, source: str, cfg):
        motor = cfg.motor
        physics = cfg.physics
        min_samples = cfg.baseline["min_samples"]
        values = {
            "t_amb": (30.0, 2.0),
            "t_motor": (motor["rated_temp_C"], motor["rated_temp_C"] * 0.05),
            "current_mA": (motor["rated_current_mA"] * 0.8, motor["rated_current_mA"] * 0.1),
            "voltage_V": (motor["rated_voltage_V"], 2.0),
            "vibration_count_per_min": (motor["expected_vibration_count_per_min"], 2.0),
            "residual_K": (0.0, 2.0),
            "rise_rate_c_per_min": (0.5, 0.3),
            "tau_s": (physics["tau_s"], physics["tau_s"] * 0.15),
        }
        for metric, (mean, std) in values.items():
            baseline = type("Baseline", (), {
                "mean": mean,
                "std": std,
                "min": mean - std,
                "max": mean + std,
                "p50": mean,
                "p95": mean + 1.645 * std,
                "sample_count": min_samples,
                "seeded": True,
                "source": source,
            })()
            self.put(motor_id, source, metric, baseline)


baseline_store = BaselineStore()
