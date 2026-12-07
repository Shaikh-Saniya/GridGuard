"""Chronological Replay Engine with session isolation, playback controls, and WebSocket updates."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import pandas as pd
from fastapi import WebSocket

from .config import FROZEN_ANOMALY_THRESHOLD, FROZEN_WINDOW_SIZE, SystemConfig
from .database import DatabaseManager
from .layer1_rules import Layer1RuleDetector
from .layer2_anomaly import Layer2AnomalyDetector
from .layer3_engine import Layer3CombinedEngine
from .model_service import FrozenLSTMModelService, get_frozen_model_service
from .scenario_validator import validate_scenario_csv


SPEED_MULTIPLIERS: Dict[str, float] = {
    "1x": 1.0,
    "2x": 0.5,
    "5x": 0.2,
    "10x": 0.1,
    "Fast": 0.01,
}


@dataclass
class ReplayRuntimeState:
    """In-memory snapshot of the currently loaded or running replay session."""

    session_id: Optional[str] = None
    case_id: Optional[str] = None
    scenario_name: Optional[str] = None
    source_type: Optional[str] = None
    data_label: str = "SIMULATED"
    status: str = "idle"  # idle | running | paused | stopped | completed | error
    speed: str = "5x"
    total_observations: int = 0
    processed_observations: int = 0
    valid_observations: int = 0
    current_timestamp: Optional[str] = None
    ai_readiness_message: str = f"Collecting valid history: 0/{FROZEN_WINDOW_SIZE}"
    model_ready: bool = False
    latest_observation: Optional[Dict[str, Any]] = None
    latest_layer1: Optional[Dict[str, Any]] = None
    latest_layer2: Optional[Dict[str, Any]] = None
    latest_layer3: Optional[Dict[str, Any]] = None
    observations_history: List[Dict[str, Any]] = field(default_factory=list)
    layer1_events: List[Dict[str, Any]] = field(default_factory=list)
    layer2_scores: List[Dict[str, Any]] = field(default_factory=list)
    layer3_alerts: List[Dict[str, Any]] = field(default_factory=list)
    summary: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None

    def to_payload(self, include_history: bool = False) -> Dict[str, Any]:
        progress_pct = (
            round((self.processed_observations / self.total_observations) * 100.0, 2)
            if self.total_observations > 0
            else 0.0
        )
        payload: Dict[str, Any] = {
            "session_id": self.session_id,
            "case_id": self.case_id,
            "scenario_name": self.scenario_name,
            "source_type": self.source_type,
            "data_label": self.data_label,
            "status": self.status,
            "speed": self.speed,
            "total_observations": self.total_observations,
            "processed_observations": self.processed_observations,
            "valid_observations": self.valid_observations,
            "required_observations": FROZEN_WINDOW_SIZE,
            "progress_pct": progress_pct,
            "current_timestamp": self.current_timestamp,
            "model_ready": self.model_ready,
            "ai_readiness_message": self.ai_readiness_message,
            "latest_observation": self.latest_observation,
            "latest_layer1": self.latest_layer1,
            "latest_layer2": self.latest_layer2,
            "latest_layer3": self.latest_layer3,
            "counts": {
                "layer1_events": len(self.layer1_events),
                "layer1_active": len(self.latest_layer1.get("active_rules", []))
                if self.latest_layer1
                else 0,
                "layer2_windows": len(self.layer2_scores),
                "layer2_anomalies": sum(1 for s in self.layer2_scores if s["is_anomaly"]),
                "layer3_alerts": len(self.layer3_alerts),
                "layer3_rule_only": sum(
                    1 for a in self.layer3_alerts if a["source"] == "RULE_BASED"
                ),
                "layer3_ai_only": sum(
                    1 for a in self.layer3_alerts if a["source"] == "AI_BASED"
                ),
                "layer3_combined": sum(
                    1 for a in self.layer3_alerts if a["source"] == "COMBINED"
                ),
            },
            "layer1_events": self.layer1_events,
            "layer3_alerts": self.layer3_alerts,
            "summary": self.summary,
            "error_message": self.error_message,
        }
        if include_history:
            payload["observations_history"] = self.observations_history
            payload["layer2_scores"] = self.layer2_scores
        return payload


class ReplayManager:
    """Orchestrates single-session chronological scenario playback with WebSocket broadcast."""

    def __init__(
        self,
        db: DatabaseManager,
        config_provider,
        scenario_lookup,
        model_service: Optional[FrozenLSTMModelService] = None,
    ) -> None:
        self.db = db
        self.config_provider = config_provider
        self.scenario_lookup = scenario_lookup
        self.model_service = model_service or get_frozen_model_service()
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task[None]] = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._stop_requested = False
        self._state = ReplayRuntimeState()
        self._websockets: Set[WebSocket] = set()

    def register_ws(self, ws: WebSocket) -> None:
        self._websockets.add(ws)

    def unregister_ws(self, ws: WebSocket) -> None:
        self._websockets.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        if not self._websockets:
            return
        dead: List[WebSocket] = []
        for ws in list(self._websockets):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._websockets.discard(ws)

    def get_state(self, include_history: bool = False) -> Dict[str, Any]:
        return self._state.to_payload(include_history=include_history)

    async def _stop_current_task_unlocked(self) -> None:
        if self._task is not None and not self._task.done():
            self._stop_requested = True
            self._pause_event.set()
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
        self._task = None
        self._stop_requested = False
        self._pause_event.set()

    async def start(self, case_id: str, speed: str = "5x") -> Dict[str, Any]:
        """Stop any active session safely and start chronological replay for `case_id`."""
        async with self._lock:
            await self._stop_current_task_unlocked()

            scenario = self.scenario_lookup(case_id)
            if not scenario:
                raise ValueError(f"Scenario not found: {case_id}")

            csv_path = Path(scenario["csv_path"])
            report = validate_scenario_csv(csv_path, verify_preprocessing=False)
            if not report.valid:
                raise ValueError(f"Scenario validation failed: {'; '.join(report.errors)}")

            df = pd.read_csv(csv_path)
            session_id = str(uuid.uuid4())
            data_label = (
                "SIMULATED"
                if scenario["source_type"] == "generated"
                or scenario.get("data_origin") == "synthetic"
                else "REPLAY_DATA"
            )

            self._state = ReplayRuntimeState(
                session_id=session_id,
                case_id=case_id,
                scenario_name=scenario["name"],
                source_type=scenario["source_type"],
                data_label=data_label,
                status="running",
                speed=speed,
                total_observations=len(df),
                processed_observations=0,
                valid_observations=0,
                ai_readiness_message=f"Collecting valid history: 0/{FROZEN_WINDOW_SIZE}",
            )

            self.db.create_session(
                session_id=session_id,
                case_id=case_id,
                scenario_name=scenario["name"],
                source_type=scenario["source_type"],
                data_label=data_label,
                speed=speed,
                total_observations=len(df),
            )

            self._stop_requested = False
            self._pause_event.set()
            self._task = asyncio.create_task(self._run_loop(session_id, case_id, df))

        await self.broadcast({"type": "replay_started", "state": self._state.to_payload(include_history=True)})
        return self._state.to_payload(include_history=False)

    async def pause(self) -> Dict[str, Any]:
        async with self._lock:
            if self._state.status == "running":
                self._pause_event.clear()
                self._state.status = "paused"
                if self._state.session_id:
                    self.db.update_session_progress(
                        self._state.session_id,
                        "paused",
                        self._state.speed,
                        self._state.processed_observations,
                        self._state.valid_observations,
                        len(self._state.layer1_events),
                        sum(1 for s in self._state.layer2_scores if s["is_anomaly"]),
                        len(self._state.layer3_alerts),
                    )
        await self.broadcast({"type": "replay_status", "state": self._state.to_payload()})
        return self._state.to_payload()

    async def resume(self) -> Dict[str, Any]:
        async with self._lock:
            if self._state.status == "paused":
                self._state.status = "running"
                self._pause_event.set()
                if self._state.session_id:
                    self.db.update_session_progress(
                        self._state.session_id,
                        "running",
                        self._state.speed,
                        self._state.processed_observations,
                        self._state.valid_observations,
                        len(self._state.layer1_events),
                        sum(1 for s in self._state.layer2_scores if s["is_anomaly"]),
                        len(self._state.layer3_alerts),
                    )
        await self.broadcast({"type": "replay_status", "state": self._state.to_payload()})
        return self._state.to_payload()

    async def stop(self) -> Dict[str, Any]:
        async with self._lock:
            await self._stop_current_task_unlocked()
            if self._state.status in ("running", "paused"):
                self._state.status = "stopped"
                self._persist_current_state("stopped")
        await self.broadcast({"type": "replay_status", "state": self._state.to_payload()})
        return self._state.to_payload()

    async def reset(self, case_id: Optional[str] = None) -> Dict[str, Any]:
        async with self._lock:
            await self._stop_current_task_unlocked()
            target_case = case_id or self._state.case_id
            scenario = self.scenario_lookup(target_case) if target_case else None
            self._state = ReplayRuntimeState(
                case_id=target_case,
                scenario_name=scenario["name"] if scenario else None,
                source_type=scenario["source_type"] if scenario else None,
                data_label="SIMULATED",
                status="idle",
                speed=self._state.speed,
                total_observations=scenario["observation_count"] if scenario else 0,
                ai_readiness_message=f"Collecting valid history: 0/{FROZEN_WINDOW_SIZE}",
            )
        await self.broadcast({"type": "replay_reset", "state": self._state.to_payload(include_history=True)})
        return self._state.to_payload(include_history=True)

    async def set_speed(self, speed: str) -> Dict[str, Any]:
        if speed not in SPEED_MULTIPLIERS:
            raise ValueError(f"Unsupported speed: {speed}")
        async with self._lock:
            self._state.speed = speed
        await self.broadcast({"type": "replay_status", "state": self._state.to_payload()})
        return self._state.to_payload()

    def _build_summary(self) -> Dict[str, Any]:
        l2_scores = self._state.layer2_scores
        max_rec = max((s["reconstruction_error"] for s in l2_scores), default=None)
        mean_rec = (
            round(sum(s["reconstruction_error"] for s in l2_scores) / len(l2_scores), 6)
            if l2_scores
            else None
        )
        dom_counts: Dict[str, int] = {}
        for s in l2_scores:
            if s["is_anomaly"]:
                sig = s["dominant_signal"]
                dom_counts[sig] = dom_counts.get(sig, 0) + 1
        top_dom = max(dom_counts, key=dom_counts.get) if dom_counts else None

        return {
            "session_id": self._state.session_id,
            "case_id": self._state.case_id,
            "scenario_name": self._state.scenario_name,
            "total_observations": self._state.total_observations,
            "processed_observations": self._state.processed_observations,
            "valid_windows_evaluated": len(l2_scores),
            "layer1_rule_events": len(self._state.layer1_events),
            "layer2_anomalies": sum(1 for s in l2_scores if s["is_anomaly"]),
            "frozen_threshold": FROZEN_ANOMALY_THRESHOLD,
            "max_reconstruction_error": round(max_rec, 6) if max_rec is not None else None,
            "mean_reconstruction_error": mean_rec,
            "top_anomalous_signal": top_dom,
            "layer3_total_alerts": len(self._state.layer3_alerts),
            "layer3_rule_only": sum(
                1 for a in self._state.layer3_alerts if a["source"] == "RULE_BASED"
            ),
            "layer3_ai_only": sum(
                1 for a in self._state.layer3_alerts if a["source"] == "AI_BASED"
            ),
            "layer3_combined": sum(
                1 for a in self._state.layer3_alerts if a["source"] == "COMBINED"
            ),
        }

    def _persist_current_state(self, status: str) -> None:
        if not self._state.session_id or not self._state.case_id:
            return
        summary = self._build_summary()
        self._state.summary = summary
        self.db.save_session_results(
            session_id=self._state.session_id,
            case_id=self._state.case_id,
            observations=self._state.observations_history,
            layer1_events=self._state.layer1_events,
            layer2_scores=self._state.layer2_scores,
            layer3_alerts=self._state.layer3_alerts,
        )
        self.db.update_session_progress(
            session_id=self._state.session_id,
            status=status,
            speed=self._state.speed,
            processed_observations=self._state.processed_observations,
            valid_observations=self._state.valid_observations,
            rule_event_count=len(self._state.layer1_events),
            ai_anomaly_count=summary["layer2_anomalies"],
            combined_alert_count=summary["layer3_total_alerts"],
            summary=summary,
        )

    async def _run_loop(self, session_id: str, case_id: str, df: pd.DataFrame) -> None:
        cfg: SystemConfig = self.config_provider()
        l1 = Layer1RuleDetector(config=cfg.layer1, case_id=case_id)
        l2 = Layer2AnomalyDetector(
            model_service=self.model_service, case_id=case_id, segment=case_id
        )
        l3 = Layer3CombinedEngine(config=cfg.layer3, case_id=case_id)

        try:
            for idx, row in df.iterrows():
                if self._stop_requested:
                    break
                await self._pause_event.wait()
                if self._stop_requested:
                    break

                ts = str(row["timestamp"])
                amb = float(row["ambient"])
                cur = float(row["current"])
                volt = float(row["voltage"])

                l1_out = l1.process_observation(ts, amb, cur, volt)
                l2_out = l2.process_observation(ts, amb, cur, volt)
                l3_out = l3.process_step(ts, l1_out, l2_out)

                obs_record = {
                    "step_index": int(idx),
                    "timestamp": l2_out.get("timestamp", ts),
                    "ambient": amb,
                    "current": cur,
                    "voltage": volt,
                    "expected_temperature": l2_out.get("expected_temperature"),
                    "temperature_deviation": l2_out.get("temperature_deviation"),
                }

                self._state.processed_observations = int(idx) + 1
                self._state.valid_observations = int(l2_out.get("valid_observation_count", 0))
                self._state.current_timestamp = obs_record["timestamp"]
                self._state.model_ready = bool(l2_out.get("model_ready", False))
                self._state.ai_readiness_message = (
                    "Model ready (96/96)"
                    if self._state.model_ready
                    else f"Collecting valid history: {self._state.valid_observations}/{FROZEN_WINDOW_SIZE}"
                )
                self._state.latest_observation = obs_record
                self._state.latest_layer1 = l1_out
                self._state.latest_layer2 = l2_out
                self._state.latest_layer3 = l3_out
                self._state.observations_history.append(obs_record)
                self._state.layer1_events = l1.get_events_dicts()
                self._state.layer2_scores = l2.get_scores_dicts()
                self._state.layer3_alerts = l3.get_events_dicts()

                await self.broadcast(
                    {
                        "type": "replay_tick",
                        "observation": obs_record,
                        "layer2_score": self._state.layer2_scores[-1]
                        if self._state.model_ready and self._state.layer2_scores
                        else None,
                        "state": self._state.to_payload(include_history=False),
                    }
                )

                mult = SPEED_MULTIPLIERS.get(self._state.speed, 0.2)
                delay = max(0.002, cfg.replay.base_interval_seconds * mult)
                await asyncio.sleep(delay)

            if not self._stop_requested:
                self._state.status = "completed"
                self._persist_current_state("completed")
                await self.broadcast(
                    {"type": "replay_completed", "state": self._state.to_payload(include_history=False)}
                )
        except asyncio.CancelledError:
            self._state.status = "stopped"
            self._persist_current_state("stopped")
            raise
        except Exception as exc:
            self._state.status = "error"
            self._state.error_message = str(exc)
            self._persist_current_state("error")
            await self.broadcast(
                {"type": "replay_error", "error": str(exc), "state": self._state.to_payload()}
            )
