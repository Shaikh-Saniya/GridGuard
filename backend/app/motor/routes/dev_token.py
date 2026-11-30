import os

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/auth", tags=["Motor"])


@router.post("/dev-token")
def dev_token():
    if os.getenv("ENV", "dev").lower() == "production":
        raise HTTPException(status_code=404, detail="Not found")
    from app.core.security import create_access_token
    return {"access_token": create_access_token(subject="motor-dev"), "token_type": "bearer"}
