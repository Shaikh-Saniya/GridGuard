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

    def clear_source(self, motor_id: str, source: str) -> None:
        with self._lock:
            keys = [k for k in self._baselines if k[0] == motor_id and k[1] == source]
            for k in keys:
                self._baselines.pop(k, None)

    def snapshot(self, motor_id: str, source: str, db=None) -> dict:
        snap = {}
        with self._lock:
            for (m_id, src, metric), b in self._baselines.items():
                if m_id == motor_id and src == source:
                    snap[metric] = {
                        "mean": getattr(b, "mean", 0.0),
                        "std": getattr(b, "std", 1.0),
                        "min": getattr(b, "min", 0.0),
                        "max": getattr(b, "max", 0.0),
                        "p50": getattr(b, "p50", 0.0),
                        "p95": getattr(b, "p95", 0.0),
                        "sample_count": getattr(b, "sample_count", 0),
                        "seeded": getattr(b, "seeded", False),
                        "source": source,
                    }
        return snap

    def restore_snapshot(self, motor_id: str, source: str, snap: dict, db=None) -> None:
        if not snap:
            return
        for metric, data in snap.items():
            baseline = type("Baseline", (), {
                "mean": data.get("mean", 0.0),
                "std": data.get("std", 1.0),
                "min": data.get("min", 0.0),
                "max": data.get("max", 0.0),
                "p50": data.get("p50", 0.0),
                "p95": data.get("p95", 0.0),
                "sample_count": data.get("sample_count", 0),
                "seeded": data.get("seeded", True),
                "source": source,
            })()
            self.put(motor_id, source, metric, baseline)


baseline_store = BaselineStore()
