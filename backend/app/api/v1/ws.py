"""Transformer real-time WebSocket stream."""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(prefix="/ws", tags=["Real-time WebSockets"])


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
