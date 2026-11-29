from __future__ import annotations

from fastapi import APIRouter

from sgida.api.schemas import HealthResponse
from sgida.config.settings import Settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def healthcheck() -> HealthResponse:
    return HealthResponse(
        status="ok",
        model=Settings.OLLAMA_MODEL,
        db_path=Settings.DB_PATH,
    )
