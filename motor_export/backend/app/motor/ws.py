from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["Motor"])

motor_connections: dict[str, list[WebSocket]] = defaultdict(list)
motor_state_connections: dict[str, list[WebSocket]] = defaultdict(list)
_main_loop: asyncio.AbstractEventLoop | None = None


def set_ws_event_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    global _main_loop
    _main_loop = loop


@router.websocket("/ws/motor")
async def motor_websocket(websocket: WebSocket, motor_id: str = "motor-A", source: str = "LIVE"):
    await websocket.accept()
    channel = f"motor:{motor_id}:source:{source}"
    motor_connections[channel].append(websocket)
    try:
        await websocket.send_json(
            {"type": "motor_ws_connected", "motor_id": motor_id, "source": source}
        )
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if websocket in motor_connections[channel]:
            motor_connections[channel].remove(websocket)


@router.websocket("/ws/motor/{motor_id}/state")
async def motor_state_websocket(websocket: WebSocket, motor_id: str):
    await websocket.accept()
    channel = f"motor:{motor_id}:state"
    motor_state_connections[channel].append(websocket)
    try:
        await websocket.send_json({"type": "motor_state_ws_connected", "motor_id": motor_id})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if websocket in motor_state_connections[channel]:
            motor_state_connections[channel].remove(websocket)


async def broadcast_motor(channel: str, payload: dict[str, Any]) -> None:
    dead: list[WebSocket] = []
    for connection in list(motor_connections.get(channel, [])):
        try:
            await connection.send_json(payload)
        except Exception:
            dead.append(connection)
    for connection in dead:
        if connection in motor_connections.get(channel, []):
            motor_connections[channel].remove(connection)


async def broadcast_motor_state(motor_id: str, payload: dict[str, Any]) -> None:
    channel = f"motor:{motor_id}:state"
    dead: list[WebSocket] = []
    for connection in list(motor_state_connections.get(channel, [])):
        try:
            await connection.send_json(payload)
        except Exception:
            dead.append(connection)
    for connection in dead:
        if connection in motor_state_connections.get(channel, []):
            motor_state_connections[channel].remove(connection)


def schedule_broadcast(channel: str, payload: dict[str, Any], state_motor_id: str | None = None, state_payload: dict[str, Any] | None = None) -> None:
    """Thread-safe helper to emit WS broadcasts from synchronous or background workers."""
    loop = _main_loop
    if loop is None or loop.is_closed():
        return
    asyncio.run_coroutine_threadsafe(broadcast_motor(channel, payload), loop)
    if state_motor_id and state_payload is not None:
        asyncio.run_coroutine_threadsafe(broadcast_motor_state(state_motor_id, state_payload), loop)
