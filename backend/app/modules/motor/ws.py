import asyncio
import logging
from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["Motor"])

motor_connections = defaultdict(list)
motor_state_connections = defaultdict(list)
_main_loop: asyncio.AbstractEventLoop | None = None
logger = logging.getLogger(__name__)


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


@router.websocket("/ws/motor")
async def motor_websocket(websocket: WebSocket, motor_id: str, source: str = "LIVE"):
    set_main_loop(asyncio.get_running_loop())
    await websocket.accept()
    channel = f"motor:{motor_id}:source:{source}"
    motor_connections[channel].append(websocket)
    logger.info("Motor WebSocket connected motor_id=%s source=%s", motor_id, source)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in motor_connections[channel]:
            motor_connections[channel].remove(websocket)
        logger.info("Motor WebSocket disconnected motor_id=%s source=%s", motor_id, source)


@router.websocket("/ws/motor/{motor_id}/state")
async def motor_state_websocket(websocket: WebSocket, motor_id: str):
    set_main_loop(asyncio.get_running_loop())
    await websocket.accept()
    channel = f"motor:{motor_id}:state"
    motor_state_connections[channel].append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in motor_state_connections[channel]:
            motor_state_connections[channel].remove(websocket)


async def broadcast_motor(channel: str, payload: dict) -> int:
    delivered = 0
    for connection in list(motor_connections.get(channel, [])):
        try:
            await connection.send_json(payload)
            delivered += 1
        except (WebSocketDisconnect, RuntimeError, OSError) as error:
            logger.warning("Motor WebSocket delivery failed channel=%s: %s", channel, error)
            if connection in motor_connections[channel]:
                motor_connections[channel].remove(connection)
    return delivered


async def broadcast_motor_state(motor_id: str, payload: dict):
    channel = f"motor:{motor_id}:state"
    for connection in list(motor_state_connections.get(channel, [])):
        try:
            await connection.send_json(payload)
        except Exception:
            if connection in motor_state_connections[channel]:
                motor_state_connections[channel].remove(connection)


def schedule_broadcast(
    channel: str,
    payload: dict,
    state_motor_id: str | None = None,
    state_payload: dict | None = None,
) -> None:
    loop = _main_loop
    if loop is None or loop.is_closed():
        return
    asyncio.run_coroutine_threadsafe(broadcast_motor(channel, payload), loop)
    if state_motor_id and state_payload:
        asyncio.run_coroutine_threadsafe(broadcast_motor_state(state_motor_id, state_payload), loop)
