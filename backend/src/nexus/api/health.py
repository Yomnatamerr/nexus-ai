from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from nexus.platform.database import Database, get_database

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(database: Annotated[Database, Depends(get_database)]) -> dict[str, str]:
    if not database.is_ready():
        raise HTTPException(status_code=503)
    return {"status": "ready"}
