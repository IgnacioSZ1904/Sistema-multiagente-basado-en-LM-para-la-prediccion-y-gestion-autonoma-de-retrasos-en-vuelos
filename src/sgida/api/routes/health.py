from __future__ import annotations

from fastapi import APIRouter

from sgida.api.schemas import HealthResponse
from sgida.config import llm
from sgida.config.settings import Settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def healthcheck() -> HealthResponse:
    # Sin rutas de disco ni claves: esta respuesta es pública.
    try:
        return HealthResponse(status="ok", llm_provider=llm.provider(), model=llm.model_name(),
                              llm_external=llm.is_external())
    except llm.LLMConfigError:
        # LLM_PROVIDER inválido: la API sigue viva y lo dice.
        return HealthResponse(status="llm_misconfigured", llm_provider=Settings.LLM_PROVIDER,
                              model="", llm_external=False)
