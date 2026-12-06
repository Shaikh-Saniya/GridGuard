"""Rule configuration model and startup configuration validation (§5, §13)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .reading import PARAMETERS

SUPPORTED_RULE_TYPES = ("upper", "lower", "upper_with_critical_tier")

REQUIRED_RULE_FIELDS = (
    "rule_id",
    "rule_name",
    "description",
    "enabled",
    "input_parameter",
    "rule_type",
    "activation_threshold",
    "recovery_threshold",
    "activation_count",
    "recovery_count",
    "severity",
    "unit",
    "threshold_classification",
)

REQUIRED_RULE_IDS = (
    "L1_ATI_HIGH",
    "L1_OTI_WARNING",
    "L1_DIFF_HIGH",
    "L1_CURRENT_HIGH",
    "L1_VOLTAGE_LOW",
    "L1_VOLTAGE_HIGH",
)

REQUIRED_SETTINGS_KEYS = (
    "configuration_version",
    "source_timezone",
    "expected_interval_seconds",
    "interval_min_seconds",
    "interval_max_seconds",
    "n_enter",
    "n_exit",
    "minimum_hold_seconds",
    "latching_enabled",
    "stale_timeout_seconds",
    "missing_readings_to_stale",
    "diff_validation_tolerance",
    "oti",
)


class ConfigInvalidError(Exception):
    """Raised when startup configuration validation fails (§13)."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("CONFIG_INVALID: " + "; ".join(self.errors))


@dataclass(frozen=True)
class CriticalTier:
    """OTI CRITICAL tier configuration (§6.4)."""

    activation_threshold: float
    downgrade_threshold: float
    activation_count: int
    downgrade_count: int
    close_count: int


@dataclass(frozen=True)
class RuleDefinition:
    """One immutable rule definition with its full configuration metadata."""

    rule_id: str
    rule_name: str
    description: str
    enabled: bool
    input_parameter: str
    rule_type: str
    activation_threshold: float
    recovery_threshold: float
    activation_count: int
    recovery_count: int
    severity: str
    unit: str
    threshold_classification: str
    configuration_version: str
    critical: CriticalTier | None = None

    def activation_condition(self, value: float) -> bool:
        if self.rule_type == "lower":
            return value <= self.activation_threshold
        return value >= self.activation_threshold

    def recovery_condition(self, value: float) -> bool:
        if self.rule_type == "lower":
            return value >= self.recovery_threshold
        return value <= self.recovery_threshold


@dataclass(frozen=True)
class Settings:
    """Validated global Layer 1 settings (§5.1)."""

    configuration_version: str
    source_timezone: ZoneInfo
    source_timezone_name: str
    expected_interval_seconds: int
    interval_min_seconds: int
    interval_max_seconds: int
    n_enter: int
    n_exit: int
    minimum_hold_seconds: int
    latching_enabled: bool
    stale_timeout_seconds: int
    missing_readings_to_stale: int
    diff_validation_tolerance: float
    oti: dict[str, Any]
    batch_max_size: int
    persistence: dict[str, Any]
    datasets: dict[str, str]
    settings_path: str
    configuration_hash: str


def _finite_number(value: Any, label: str, errors: list[str]) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{label} must be a number, got {type(value).__name__}")
        return math.nan
    number = float(value)
    if not math.isfinite(number):
        errors.append(f"{label} must be finite, got {value!r}")
        return math.nan
    return number


def _positive_int(value: Any, label: str, errors: list[str], minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        errors.append(f"{label} must be an integer, got {type(value).__name__}")
        return -1
    if value < minimum:
        errors.append(f"{label} must be >= {minimum}, got {value}")
        return -1
    return int(value)


def validate_settings(payload: dict[str, Any], errors: list[str]) -> dict[str, Any]:
    """Validate global settings (§5.1, §13). Returns the raw payload."""

    for key in REQUIRED_SETTINGS_KEYS:
        if key not in payload:
            errors.append(f"settings: missing required key '{key}'")

    timezone_name = payload.get("source_timezone")
    if not isinstance(timezone_name, str) or not timezone_name:
        errors.append("settings: source_timezone must be a non-empty string")
    else:
        try:
            ZoneInfo(timezone_name)
        except Exception as exc:  # noqa: BLE001 - validation must not raise through
            errors.append(f"settings: invalid source_timezone '{timezone_name}': {exc}")

    expected = _positive_int(payload.get("expected_interval_seconds"), "expected_interval_seconds", errors)
    minimum = _positive_int(payload.get("interval_min_seconds"), "interval_min_seconds", errors)
    maximum = _positive_int(payload.get("interval_max_seconds"), "interval_max_seconds", errors)
    if minimum > 0 and maximum > 0 and expected > 0 and not (minimum <= expected <= maximum):
        errors.append(
            "settings: interval boundaries conflict: require "
            f"interval_min ({minimum}) <= expected ({expected}) <= interval_max ({maximum})"
        )

    _positive_int(payload.get("n_enter"), "n_enter", errors)
    _positive_int(payload.get("n_exit"), "n_exit", errors)
    _positive_int(payload.get("stale_timeout_seconds"), "stale_timeout_seconds", errors)
    _positive_int(payload.get("missing_readings_to_stale"), "missing_readings_to_stale", errors)

    minimum_hold = payload.get("minimum_hold_seconds")
    if minimum_hold != 0:
        errors.append("settings: minimum_hold_seconds must be 0 (no undocumented minimum hold)")
    if payload.get("latching_enabled") is not False:
        errors.append("settings: latching_enabled must be false")

    tolerance = payload.get("diff_validation_tolerance")
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or tolerance < 0:
        errors.append("settings: diff_validation_tolerance must be a non-negative number")

    batch = payload.get("batch_max_size", 500)
    _positive_int(batch, "batch_max_size", errors)

    oti = payload.get("oti")
    if isinstance(oti, dict):
        warning_activation = _finite_number(oti.get("warning_activation"), "oti.warning_activation", errors)
        warning_recovery = _finite_number(oti.get("warning_recovery"), "oti.warning_recovery", errors)
        critical_activation = _finite_number(oti.get("critical_activation"), "oti.critical_activation", errors)
        critical_downgrade = _finite_number(oti.get("critical_downgrade"), "oti.critical_downgrade", errors)
        _positive_int(oti.get("n_enter"), "oti.n_enter", errors)
        _positive_int(oti.get("n_critical_enter"), "oti.n_critical_enter", errors)
        _positive_int(oti.get("n_critical_downgrade"), "oti.n_critical_downgrade", errors)
        _positive_int(oti.get("n_critical_close"), "oti.n_critical_close", errors)
        _positive_int(oti.get("n_warning_close"), "oti.n_warning_close", errors)
        if all(math.isfinite(v) for v in (warning_recovery, warning_activation, critical_downgrade, critical_activation)):
            if not (warning_recovery < warning_activation < critical_downgrade < critical_activation):
                errors.append(
                    "settings: OTI thresholds must satisfy 42 < 45 < 47 < 50 ordering "
                    f"(got {warning_recovery} < {warning_activation} < {critical_downgrade} < {critical_activation})"
                )
    elif "oti" in payload:
        errors.append("settings: 'oti' must be an object")

    return payload


def validate_rules(payload: dict[str, Any], settings: dict[str, Any], errors: list[str]) -> list[RuleDefinition]:
    """Validate the rule list (§5.2, §13) and return parsed definitions."""

    rules_payload = payload.get("rules")
    if not isinstance(rules_payload, list) or not rules_payload:
        errors.append("rules: 'rules' must be a non-empty list")
        return []

    seen_ids: set[str] = set()
    definitions: list[RuleDefinition] = []
    required_ids = set(REQUIRED_RULE_IDS)

    for index, raw in enumerate(rules_payload):
        label = f"rules[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{label}: must be an object")
            continue
        missing = [field_name for field_name in REQUIRED_RULE_FIELDS if field_name not in raw]
        if missing:
            errors.append(f"{label}: missing required fields {missing}")
            continue

        rule_id = raw["rule_id"]
        if not isinstance(rule_id, str) or not rule_id:
            errors.append(f"{label}: rule_id must be a non-empty string")
            continue
        if rule_id in seen_ids:
            errors.append(f"{label}: duplicate rule_id '{rule_id}'")
            continue
        seen_ids.add(rule_id)

        parameter = raw["input_parameter"]
        if parameter not in PARAMETERS:
            errors.append(f"{rule_id}: unknown input_parameter '{parameter}'")

        rule_type = raw["rule_type"]
        if rule_type not in SUPPORTED_RULE_TYPES:
            errors.append(f"{rule_id}: unsupported rule_type '{rule_type}'")

        activation = _finite_number(raw["activation_threshold"], f"{rule_id}.activation_threshold", errors)
        recovery = _finite_number(raw["recovery_threshold"], f"{rule_id}.recovery_threshold", errors)
        activation_count = _positive_int(raw["activation_count"], f"{rule_id}.activation_count", errors)
        recovery_count = _positive_int(raw["recovery_count"], f"{rule_id}.recovery_count", errors)

        if math.isfinite(activation) and math.isfinite(recovery):
            if rule_type == "lower" and not recovery > activation:
                errors.append(
                    f"{rule_id}: lower-bound rule requires recovery ({recovery}) > activation ({activation})"
                )
            if rule_type in ("upper", "upper_with_critical_tier") and not activation > recovery:
                errors.append(
                    f"{rule_id}: upper-bound rule requires activation ({activation}) > recovery ({recovery})"
                )

        critical: CriticalTier | None = None
        if rule_type == "upper_with_critical_tier":
            tier = raw.get("critical_tier")
            if not isinstance(tier, dict):
                errors.append(f"{rule_id}: critical_tier object is required for upper_with_critical_tier")
            else:
                critical = CriticalTier(
                    activation_threshold=_finite_number(tier.get("activation_threshold"), f"{rule_id}.critical.activation", errors),
                    downgrade_threshold=_finite_number(tier.get("downgrade_threshold"), f"{rule_id}.critical.downgrade", errors),
                    activation_count=_positive_int(tier.get("activation_count"), f"{rule_id}.critical.activation_count", errors),
                    downgrade_count=_positive_int(tier.get("downgrade_count"), f"{rule_id}.critical.downgrade_count", errors),
                    close_count=_positive_int(tier.get("close_count"), f"{rule_id}.critical.close_count", errors),
                )
                oti = settings.get("oti", {}) if isinstance(settings, dict) else {}
                if (
                    critical.activation_threshold == critical.activation_threshold
                    and isinstance(oti, dict)
                    and oti
                ):
                    if critical.activation_threshold != oti.get("critical_activation"):
                        errors.append(
                            f"{rule_id}: critical activation {critical.activation_threshold} does not match "
                            f"settings.oti.critical_activation {oti.get('critical_activation')}"
                        )
                    if activation != oti.get("warning_activation"):
                        errors.append(
                            f"{rule_id}: activation {activation} does not match settings.oti.warning_activation {oti.get('warning_activation')}"
                        )
                    if recovery != oti.get("warning_recovery"):
                        errors.append(
                            f"{rule_id}: recovery {recovery} does not match settings.oti.warning_recovery {oti.get('warning_recovery')}"
                        )
                    if activation_count != oti.get("n_enter"):
                        errors.append(f"{rule_id}: activation_count does not match settings.oti.n_enter")
                    if recovery_count != oti.get("n_warning_close"):
                        errors.append(f"{rule_id}: recovery_count does not match settings.oti.n_warning_close")
        else:
            n_enter = settings.get("n_enter") if isinstance(settings, dict) else None
            n_exit = settings.get("n_exit") if isinstance(settings, dict) else None
            if n_enter is not None and activation_count != n_enter:
                errors.append(f"{rule_id}: activation_count {activation_count} != settings.n_enter {n_enter}")
            if n_exit is not None and recovery_count != n_exit:
                errors.append(f"{rule_id}: recovery_count {recovery_count} != settings.n_exit {n_exit}")

        definitions.append(
            RuleDefinition(
                rule_id=rule_id,
                rule_name=str(raw["rule_name"]),
                description=str(raw["description"]),
                enabled=bool(raw["enabled"]),
                input_parameter=parameter,
                rule_type=rule_type,
                activation_threshold=activation,
                recovery_threshold=recovery,
                activation_count=activation_count,
                recovery_count=recovery_count,
                severity=str(raw["severity"]),
                unit=str(raw["unit"]),
                threshold_classification=str(raw["threshold_classification"]),
                configuration_version=str(payload.get("configuration_version", "unknown")),
                critical=critical,
            )
        )

    missing_rules = sorted(required_ids - seen_ids)
    if missing_rules:
        errors.append(f"rules: required rules missing: {missing_rules}")

    return definitions


def _sha256_of_files(paths: list[Path]) -> str:
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


@dataclass(frozen=True)
class RuleSet:
    """Validated, immutable Layer 1 configuration."""

    rules: tuple[RuleDefinition, ...]
    settings: Settings
    rules_configuration_version: str

    @property
    def configuration_version(self) -> str:
        return f"{self.settings.configuration_version}/{self.rules_configuration_version}"

    def by_id(self, rule_id: str) -> RuleDefinition:
        for rule in self.rules:
            if rule.rule_id == rule_id:
                return rule
        raise KeyError(rule_id)

    def rules_for_parameter(self, parameter: str) -> list[RuleDefinition]:
        return [rule for rule in self.rules if rule.input_parameter == parameter and rule.enabled]

    @classmethod
    def load(cls, config_dir: str | Path) -> "RuleSet":
        config_dir = Path(config_dir)
        rules_path = config_dir / "rules.json"
        settings_path = config_dir / "settings.json"
        errors: list[str] = []

        try:
            rules_payload = json.loads(rules_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ConfigInvalidError([f"rules.json could not be read: {exc}"]) from exc
        try:
            settings_payload = json.loads(settings_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ConfigInvalidError([f"settings.json could not be read: {exc}"]) from exc

        validate_settings(settings_payload, errors)
        definitions = validate_rules(rules_payload, settings_payload, errors)

        if errors:
            raise ConfigInvalidError(errors)

        settings = Settings(
            configuration_version=str(settings_payload["configuration_version"]),
            source_timezone=ZoneInfo(settings_payload["source_timezone"]),
            source_timezone_name=str(settings_payload["source_timezone"]),
            expected_interval_seconds=int(settings_payload["expected_interval_seconds"]),
            interval_min_seconds=int(settings_payload["interval_min_seconds"]),
            interval_max_seconds=int(settings_payload["interval_max_seconds"]),
            n_enter=int(settings_payload["n_enter"]),
            n_exit=int(settings_payload["n_exit"]),
            minimum_hold_seconds=int(settings_payload["minimum_hold_seconds"]),
            latching_enabled=bool(settings_payload["latching_enabled"]),
            stale_timeout_seconds=int(settings_payload["stale_timeout_seconds"]),
            missing_readings_to_stale=int(settings_payload["missing_readings_to_stale"]),
            diff_validation_tolerance=float(settings_payload["diff_validation_tolerance"]),
            oti=dict(settings_payload["oti"]),
            batch_max_size=int(settings_payload.get("batch_max_size", 500)),
            persistence=dict(settings_payload.get("persistence", {})),
            datasets=dict(settings_payload.get("datasets", {})),
            settings_path=str(settings_path),
            configuration_hash=_sha256_of_files([rules_path, settings_path]),
        )
        return cls(
            rules=tuple(definitions),
            settings=settings,
            rules_configuration_version=str(rules_payload.get("configuration_version", "unknown")),
        )
