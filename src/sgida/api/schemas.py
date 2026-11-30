from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    query: str = Field(min_length=1)
    optimization_criterion: str | None = Field(
        default=None,
        description='Criterio de optimización para el agente de disrupciones: '
        '"min_passengers" | "min_cost". Si se omite, se usa el valor por '
        "defecto configurado en el sistema.",
    )
    conversation_id: str | None = Field(
        default=None,
        description="Conversación a la que se añade la consulta. Si se omite, se crea una nueva.",
    )


class QueryResponse(BaseModel):
    final_response: str
    next_agent: str
    iteration: int
    analytics_result: dict[str, Any] | None = None
    delay_prediction: dict[str, Any] | None = None
    disruption_proposal: dict[str, Any] | None = None
    draft_notifications: list[dict[str, Any]] | None = None
    error: str | None = None
    # Evolutivo B6-streaming-historial: dónde quedó guardada la consulta y
    # los borradores con su id (para enviarlos con POST /api/drafts/{id}/send).
    conversation_id: str | None = None
    message_id: int | None = None
    drafts: list[dict[str, Any]] | None = None


class HealthResponse(BaseModel):
    status: str
    llm_provider: str
    model: str
    # True si las consultas salen a un servicio externo (Groq): la interfaz
    # lo avisa (evolutivo B13-proveedor-llm-configurable).
    llm_external: bool


class NotificationSendRequest(BaseModel):
    recipient_type: str = Field(description='"operator" | "passenger" | "ground_staff"')
    message: str = Field(min_length=1)
    flight_reference: str = ""
    channel: str = "email"


class DashboardResponse(BaseModel):
    recent_activity: list[dict[str, Any]]
    metrics: dict[str, Any]
    notifications: list[dict[str, Any]]


class RoutesResponse(BaseModel):
    origins: list[str]
    routes: dict[str, list[str]]


# --- Conversaciones (evolutivo B6-streaming-historial) -------------------

class DraftOut(BaseModel):
    id: int
    message_id: int
    recipient_type: str
    message: str
    flight_reference: str
    channel: str
    status: str  # "draft" | "sent"
    sent_at: str | None = None


class MessageOut(BaseModel):
    id: int
    role: str    # "user" | "assistant"
    content: str
    status: str  # "done" | "running" | "error" | "interrupted"
    query: str | None = None
    optimization_criterion: str | None = None
    progress: list[dict[str, Any]] = []
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str
    finished_at: str | None = None
    drafts: list[DraftOut] = []


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class ConversationDetail(ConversationSummary):
    messages: list[MessageOut]


class DraftSendResponse(BaseModel):
    notification: dict[str, Any]
    draft: DraftOut
