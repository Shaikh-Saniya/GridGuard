from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.motor.models.motor_alert import MotorAlert
from app.motor.models.motor_alert_hit_history import MotorAlertHitHistory


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def dedupe_key(motor_id: str, source: str, alert_kind: str, rule_id: str | None, reason_code: str):
    return motor_id, source, alert_kind, rule_id, reason_code


def qualifying_trigger(previous_level: str | None, new_level: str) -> bool:
    if new_level not in ("Warning", "Critical"):
        return False
    return previous_level not in ("Warning", "Critical")


def _record_hit(
    db: Session,
    alert: MotorAlert,
    event_ts: datetime,
    severity: str,
    reason_code: str,
    source: str,
    run_id: str | None,
    evidence: dict,
) -> None:
    db.add(
        MotorAlertHitHistory(
            alert_id=alert.id,
            event_ts=event_ts,
            severity=severity,
            reason_code=reason_code,
            source=source,
            run_id=run_id,
            evidence=evidence,
        )
    )


def _upsert_alert(
    db: Session,
    *,
    motor_id: str,
    source: str,
    run_id: str | None,
    ts: datetime,
    alert_kind: str,
    rule_id: str | None,
    reason_code: str,
    reason: str,
    severity: str,
    evidence: dict,
    cooldown_s: int = 900,
) -> MotorAlert:
    active = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.alert_kind == alert_kind,
            MotorAlert.rule_id == rule_id,
            MotorAlert.reason_code == reason_code,
            MotorAlert.status == "ACTIVE",
        )
        .first()
    )
    if active is not None:
        upgraded = severity == "CRITICAL" and active.severity != "CRITICAL"
        cooldown_elapsed = (
            active.last_seen_ts is not None
            and (ts - active.last_seen_ts).total_seconds() >= cooldown_s
        )
        active.last_seen_ts = ts
        active.reason = reason
        if upgraded:
            active.severity = "CRITICAL"
        if upgraded or cooldown_elapsed:
            active.hit_count = int(active.hit_count or 1) + 1
            _record_hit(db, active, ts, active.severity, reason_code, source, run_id, evidence)
        return active

    alert = MotorAlert(
        motor_id=motor_id,
        source=source,
        ts=ts,
        alert_kind=alert_kind,
        rule_id=rule_id,
        reason_code=reason_code,
        reason=reason,
        status="ACTIVE",
        severity=severity,
        hit_count=1,
        last_seen_ts=ts,
    )
    db.add(alert)
    db.flush()
    _record_hit(db, alert, ts, severity, reason_code, source, run_id, evidence)
    return alert


def process_rule_alerts(
    db: Session,
    motor_id: str,
    run_id: str,
    source: str,
    rule_results: list,
    evidence: dict,
    *,
    ts: datetime | None = None,
    watchdog_alert: bool = False,
    protective_result=None,
    cfg=None,
) -> None:
    if source == "DUMMY" and os.getenv("MOTOR_ALERTS_ON_DUMMY", "0") == "0":
        return

    now = ts or _utcnow()
    cooldown_s = int(cfg.alerting["cooldown_s"]) if cfg else 900
    esc_window_s = int(cfg.alerting["alarm_on_two_criticals_within_s"]) if cfg else 60

    # 1. Watchdog alert (once per episode)
    if watchdog_alert:
        _upsert_alert(
            db,
            motor_id=motor_id,
            source=source,
            run_id=run_id,
            ts=now,
            alert_kind="RULE_WARNING",
            rule_id="STARTUP_WATCHDOG",
            reason_code="STARTING_TIMEOUT",
            reason="Motor remained in STARTING beyond watchdog timeout without reaching running current",
            severity="WARNING",
            evidence={**evidence, "rule_id": "STARTUP_WATCHDOG"},
            cooldown_s=cooldown_s,
        )

    # 2. Protective trip alert (latched until reset)
    if protective_result is not None and getattr(protective_result, "newly_latched", False):
        _upsert_alert(
            db,
            motor_id=motor_id,
            source=source,
            run_id=run_id,
            ts=now,
            alert_kind="PROTECTIVE_TRIP",
            rule_id=protective_result.trip_rule,
            reason_code=protective_result.reason or "PROTECTIVE_TRIP",
            reason=(
                f"Software protective trip latched ({protective_result.trip_rule}): "
                f"value={protective_result.trigger_value}, threshold={protective_result.threshold}"
            ),
            severity="CRITICAL",
            evidence={
                **evidence,
                "trip_rule": protective_result.trip_rule,
                "trigger_value": protective_result.trigger_value,
                "threshold": protective_result.threshold,
            },
            cooldown_s=cooldown_s,
        )

    # 3. Evaluate R1-R7 triggers & auto-clear recovered rules
    for rule in rule_results:
        rule_id = getattr(rule, "rule_id", None)
        status = getattr(rule, "status", None)
        level = getattr(rule, "level", None)

        if status in ("SKIPPED", "UNAVAILABLE"):
            # Skipped/unavailable never clears or refreshes active alerts
            continue

        if level not in ("Warning", "Critical"):
            # Confirmed Normal evaluation: auto-clear active rule alerts for this rule_id
            active_alerts = (
                db.query(MotorAlert)
                .filter(
                    MotorAlert.motor_id == motor_id,
                    MotorAlert.source == source,
                    MotorAlert.rule_id == rule_id,
                    MotorAlert.alert_kind.in_(("RULE_WARNING", "RULE_CRITICAL")),
                    MotorAlert.status == "ACTIVE",
                )
                .all()
            )
            for al in active_alerts:
                al.status = "CLEARED"
                al.cleared_ts = now
                al.auto_cleared = True
            continue

        alert_kind = "RULE_CRITICAL" if level == "Critical" else "RULE_WARNING"
        other_kind = "RULE_WARNING" if level == "Critical" else "RULE_CRITICAL"
        # Clear opposite tier if transitioned between Warning and Critical
        for old_al in (
            db.query(MotorAlert)
            .filter(
                MotorAlert.motor_id == motor_id,
                MotorAlert.source == source,
                MotorAlert.rule_id == rule_id,
                MotorAlert.alert_kind == other_kind,
                MotorAlert.status == "ACTIVE",
            )
            .all()
        ):
            old_al.status = "CLEARED"
            old_al.cleared_ts = now
            old_al.auto_cleared = True

        reason_code = getattr(rule, "reason_code", "THRESHOLD")
        _upsert_alert(
            db,
            motor_id=motor_id,
            source=source,
            run_id=run_id,
            ts=now,
            alert_kind=alert_kind,
            rule_id=rule_id,
            reason_code=reason_code,
            reason=getattr(rule, "reason", "Motor rule triggered"),
            severity="CRITICAL" if level == "Critical" else "WARNING",
            evidence={
                **evidence,
                "rule_id": rule_id,
                "level": level,
                "value": getattr(rule, "value", None),
                "threshold": getattr(rule, "threshold", None),
            },
            cooldown_s=cooldown_s,
        )

    # Flush status transitions above so escalation query sees newly cleared/updated alerts under autoflush=False
    db.flush()

    # 4. Escalation: >= 2 active Critical rules within alarm_on_two_criticals_within_s
    window_start = now - timedelta(seconds=esc_window_s)
    recent_criticals = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.alert_kind == "RULE_CRITICAL",
            MotorAlert.status == "ACTIVE",
            MotorAlert.last_seen_ts >= window_start,
        )
        .all()
    )
    distinct_crit_rules = sorted({al.rule_id for al in recent_criticals if al.rule_id})
    if len(distinct_crit_rules) >= 2:
        _upsert_alert(
            db,
            motor_id=motor_id,
            source=source,
            run_id=run_id,
            ts=now,
            alert_kind="ESCALATION",
            rule_id="MULTI_RULE",
            reason_code="TWO_CRITICALS",
            reason=f"Multiple critical motor rules active within {esc_window_s}s: {', '.join(distinct_crit_rules)}",
            severity="CRITICAL",
            evidence={**evidence, "critical_rules": distinct_crit_rules},
            cooldown_s=cooldown_s,
        )
    else:
        for esc in (
            db.query(MotorAlert)
            .filter(
                MotorAlert.motor_id == motor_id,
                MotorAlert.source == source,
                MotorAlert.alert_kind == "ESCALATION",
                MotorAlert.status == "ACTIVE",
            )
            .all()
        ):
            esc.status = "CLEARED"
            esc.cleared_ts = now
            esc.auto_cleared = True

    db.commit()


def clear_protective_trip_alerts(
    db: Session,
    motor_id: str,
    source: str,
    *,
    reset_by: str = "operator",
    ts: datetime | None = None,
) -> None:
    now = ts or _utcnow()
    active_trips = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.alert_kind == "PROTECTIVE_TRIP",
            MotorAlert.status == "ACTIVE",
        )
        .all()
    )
    for al in active_trips:
        al.status = "CLEARED"
        al.cleared_ts = now
        al.reset_at = now
        al.reset_by = reset_by
        al.auto_cleared = False
