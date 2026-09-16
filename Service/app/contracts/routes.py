from fastapi import APIRouter

router = APIRouter(tags=["contracts"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}
