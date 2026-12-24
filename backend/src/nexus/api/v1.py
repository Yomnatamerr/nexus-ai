from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1")


class ApiInfo(BaseModel):
    name: str
    version: str


@router.get("", tags=["platform"], response_model=ApiInfo)
def api_info() -> ApiInfo:
    return ApiInfo(name="NEXUS AI", version="v1")
