from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sgida.api.routes.conversations import router as conversations_router
from sgida.api.routes.dashboard import router as dashboard_router
from sgida.api.routes.flight_routes import router as flight_routes_router
from sgida.api.routes.health import router as health_router
from sgida.api.routes.notifications import router as notifications_router
from sgida.api.routes.query import router as query_router
from sgida.agents.analytical_agent import preload_delay_model
from sgida.api.services import conversation_store
from sgida.config import llm
from sgida.config.logging_config import get_logger
from sgida.config.settings import Settings

logger = get_logger("api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Código que se ejecuta al arrancar el backend (antes del `yield`).
    Las consultas que quedaron 'running' de una ejecución anterior ya no
    tienen hilo que las termine: se marcan como interrumpidas.
    """
    reason = llm.unavailable_reason()
    if reason:
        # Error claro al arrancar (B13, P3-a): la API arranca igualmente y
        # las consultas van en modo degradado hasta que se corrija.
        logger.error("LLM no disponible: %s", reason)
    preload_delay_model()
    interrupted = conversation_store.mark_interrupted_running()
    if interrupted:
        logger.warning("%d consulta(s) en curso se marcaron como interrumpidas", interrupted)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="SGIDA Backend", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        # Mínimo privilegio (evolutivo B2-cors-configurable): solo los
        # orígenes de CORS_ORIGINS, sin credenciales (el frontend no envía
        # cookies) y solo los métodos y cabeceras que usa la API.
        allow_origins=Settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(health_router, prefix="/api")
    app.include_router(query_router, prefix="/api")
    app.include_router(dashboard_router, prefix="/api")
    app.include_router(notifications_router, prefix="/api")
    app.include_router(conversations_router, prefix="/api")
    app.include_router(flight_routes_router, prefix="/api")
    return app


app = create_app()
