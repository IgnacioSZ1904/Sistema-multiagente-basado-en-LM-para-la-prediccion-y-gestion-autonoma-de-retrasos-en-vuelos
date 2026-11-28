from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes.dashboard import router as dashboard_router
from backend.app.api.routes.flight_routes import router as flight_routes_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.notifications import router as notifications_router
from backend.app.api.routes.query import router as query_router
from config.settings import Settings


def create_app() -> FastAPI:
    app = FastAPI(title="SGIDA Backend", version="0.1.0")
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
    app.include_router(flight_routes_router, prefix="/api")
    return app


app = create_app()
