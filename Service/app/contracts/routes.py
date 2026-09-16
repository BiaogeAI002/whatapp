"""契约面路由：health（无 DB 依赖）与 version。业务 API 组一律不在此接入。"""

from fastapi import APIRouter

from app.contracts.schemas import HealthStatus, VersionInfo

router = APIRouter(tags=["contracts"])


@router.get("/health", response_model=HealthStatus)
def health() -> HealthStatus:
    return HealthStatus()


@router.get("/version", response_model=VersionInfo)
def version() -> VersionInfo:
    return VersionInfo()
