from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["Motor"])

motor_connections = defaultdict(list)
motor_state_connections = defaultdict(list)


@router.websocket("/ws/motor")
async def motor_websocket(websocket: WebSocket, motor_id: str, source: str = "LIVE"):
    await websocket.accept()
    channel = f"motor:{motor_id}:source:{source}"
    motor_connections[channel].append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        motor_connections[channel].remove(websocket)


@router.websocket("/ws/motor/{motor_id}/state")
async def motor_state_websocket(websocket: WebSocket, motor_id: str):
    await websocket.accept()
    channel = f"motor:{motor_id}:state"
    motor_state_connections[channel].append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        motor_state_connections[channel].remove(websocket)


async def broadcast_motor(channel: str, payload: dict):
    for connection in motor_connections.get(channel, []):
        await connection.send_json(payload)


async def broadcast_motor_state(motor_id: str, payload: dict):
    channel = f"motor:{motor_id}:state"
    for connection in motor_state_connections.get(channel, []):
        await connection.send_json(payload)
