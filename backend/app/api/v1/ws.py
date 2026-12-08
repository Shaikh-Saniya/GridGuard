"""Transformer real-time WebSocket stream."""

import asyncio
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(prefix="/ws", tags=["Real-time WebSockets"])
_main_loop: asyncio.AbstractEventLoop | None = None
replay_connections: list[WebSocket] = []


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, list[WebSocket]] = {}

    async def connect(self, transformer_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.setdefault(transformer_id, []).append(websocket)

    def disconnect(self, transformer_id: str, websocket: WebSocket):
        connections = self.active_connections.get(transformer_id)
        if connections and websocket in connections:
            connections.remove(websocket)
            if not connections:
                self.active_connections.pop(transformer_id, None)

    async def broadcast(self, transformer_id: str, message: dict):
        for connection in list(self.active_connections.get(transformer_id, [])):
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(transformer_id, connection)

    async def broadcast_many(self, targets, message: dict):
        if targets:
            await asyncio.gather(*(self.broadcast(t, message) for t in targets))


manager = ConnectionManager()


async def broadcast_telemetry(transformer_code: str, payload: dict) -> None:
    """Push a flat telemetry frame to every subscriber of a transformer.

    The frontend live-monitoring stream reads fields such as ``temperature``
    directly from the message root, so the payload is sent flat.
    """
    await manager.broadcast(transformer_code, payload)


@router.websocket("/transformers/{transformer_id}")
async def websocket_endpoint(websocket: WebSocket, transformer_id: str):
    await manager.connect(transformer_id, websocket)
    try:
        while True:
            # Keep the connection alive; clients may send heartbeats.
            data = await websocket.receive_text()
            await websocket.send_json({"event": "pong", "payload": data})
    except WebSocketDisconnect:
        manager.disconnect(transformer_id, websocket)


async def broadcast_replay(message: dict[str, Any]) -> None:
    for connection in list(replay_connections):
        try:
            await connection.send_json(message)
        except Exception:
            if connection in replay_connections:
                replay_connections.remove(connection)


def schedule_replay_broadcast(message: dict[str, Any]) -> None:
    loop = _main_loop
    if loop is None or loop.is_closed():
        return
    asyncio.run_coroutine_threadsafe(broadcast_replay(message), loop)


def _latest_replay_snapshot() -> dict[str, Any]:
    from app.database.session import SessionLocal
    from app.modules.replay.models import ReplayRun

    db = SessionLocal()
    try:
        run = db.query(ReplayRun).order_by(ReplayRun.created_at.desc()).first()
        if run is None:
            return {"status": "idle", "processed_observations": 0, "total_observations": 0}
        return {
            "run_id": run.run_id,
            "case_id": run.case_id,
            "device_id": run.device_id,
            "status": run.status,
            "speed": run.speed,
            "processed_observations": run.processed_readings,
            "total_observations": run.total_readings,
            "valid_observations": run.valid_readings,
            "current_timestamp": run.current_source_timestamp,
            "error_message": run.error_message,
        }
    finally:
        db.close()


@router.websocket("/replay")
async def replay_websocket(websocket: WebSocket):
    set_main_loop(asyncio.get_running_loop())
    await websocket.accept()
    replay_connections.append(websocket)
    try:
        await websocket.send_json({"type": "replay_snapshot", "state": _latest_replay_snapshot()})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        if websocket in replay_connections:
            replay_connections.remove(websocket)
    except Exception:
        if websocket in replay_connections:
            replay_connections.remove(websocket)
