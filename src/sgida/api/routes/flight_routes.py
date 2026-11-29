from __future__ import annotations

from fastapi import APIRouter

from sgida.api.schemas import RoutesResponse
from sgida.api.services import routes_service

router = APIRouter(tags=["routes"])


@router.get("/routes", response_model=RoutesResponse)
def get_routes() -> RoutesResponse:
    return RoutesResponse(**routes_service.get_routes())
