"""Replay control and WebSocket streaming endpoints."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

from ..schemas import ReplaySpeedRequest, ReplayStartRequest

router = APIRouter(tags=["replay"])


@router.get("/api/v1/replay/status")
def get_replay_status(request: Request, include_history: bool = True) -> Dict[str, Any]:
    return request.app.state.replay_manager.get_state(include_history=include_history)


@router.post("/api/v1/replay/start")
async def start_replay(request: Request, payload: ReplayStartRequest) -> Dict[str, Any]:
    try:
        return await request.app.state.replay_manager.start(payload.case_id, payload.speed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/replay/pause")
async def pause_replay(request: Request) -> Dict[str, Any]:
    return await request.app.state.replay_manager.pause()


@router.post("/api/v1/replay/resume")
async def resume_replay(request: Request) -> Dict[str, Any]:
    return await request.app.state.replay_manager.resume()


@router.post("/api/v1/replay/stop")
async def stop_replay(request: Request) -> Dict[str, Any]:
    return await request.app.state.replay_manager.stop()


@router.post("/api/v1/replay/reset")
async def reset_replay(request: Request, case_id: Optional[str] = None) -> Dict[str, Any]:
    return await request.app.state.replay_manager.reset(case_id=case_id)


@router.post("/api/v1/replay/speed")
async def set_replay_speed(request: Request, payload: ReplaySpeedRequest) -> Dict[str, Any]:
    try:
        return await request.app.state.replay_manager.set_speed(payload.speed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.websocket("/ws/replay")
async def replay_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    mgr = websocket.app.state.replay_manager
    mgr.register_ws(websocket)
    try:
        await websocket.send_json(
            {"type": "replay_snapshot", "state": mgr.get_state(include_history=True)}
        )
        while True:
            # Keep connection alive and allow optional ping messages from client
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        mgr.unregister_ws(websocket)
    except Exception:
        mgr.unregister_ws(websocket)
