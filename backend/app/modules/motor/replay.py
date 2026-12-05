from uuid import uuid4


def create_replay_run_id() -> str:
    return f"replay_{uuid4().hex}"


def replay_payload(payload, replay_run_id: str):
    replay_data = payload.model_dump()
    replay_data["source"] = "REPLAY"
    replay_data["run_id"] = replay_run_id
    from app.modules.motor.schemas.ingest import IngestPayload
    return IngestPayload(**replay_data)
