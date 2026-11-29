from __future__ import annotations

from fastapi import APIRouter

from sgida.api.schemas import QueryRequest, QueryResponse
from sgida.api.services.query_service import QueryService

router = APIRouter(tags=["query"])
service = QueryService()


@router.post("/query", response_model=QueryResponse)
def execute_query(payload: QueryRequest) -> QueryResponse:
    return service.execute(payload.query, payload.optimization_criterion)
