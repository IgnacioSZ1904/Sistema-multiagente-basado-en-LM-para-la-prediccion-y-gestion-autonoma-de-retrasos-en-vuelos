from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from sgida.graph.state import DelayPrediction, DisruptionProposal, FlightContext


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
    # Evolutivo B9-frontend-typescript: tipos del estado del grafo, para que
    # el OpenAPI (y los tipos TS generados de él) describan estos campos.
    delay_prediction: DelayPrediction | None = None
    disruption_proposal: DisruptionProposal | None = None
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


# --- Panel (evolutivo B9-frontend-typescript) -----------------------------
# La actividad se lee de consultas guardadas en SQLite, algunas anteriores a
# cambios del estado (p. ej. sin `disruption_probability`, de B7). Por eso
# aquí van resúmenes con solo los campos que usa el panel, casi todos
# opcionales: Pydantic ignora las claves sobrantes y una consulta antigua no
# rompe el panel.

class DelaySummary(BaseModel):
    is_disruption: bool = False
    disruption_probability: float | None = None
    expected_arr_delay_min: float | None = None
    main_cause: str | None = None


class ProposalSummary(BaseModel):
    severity: str = "unknown"
    actions: list[str] = []


class ActivityEntry(BaseModel):
    timestamp: str | None = None
    query: str | None = None
    optimization_criterion: str = ""
    flight_context: FlightContext | None = None
    delay_prediction: DelaySummary | None = None
    disruption_proposal: ProposalSummary | None = None
    error: str | None = None


class Metrics(BaseModel):
    total_queries: int
    total_disruptions: int
    severity_distribution: dict[str, int]


class NotificationEntry(BaseModel):
    # Líneas de logs/notifications.jsonl; valores por defecto por si alguna
    # línea antigua no trae todas las claves.
    notification_id: str = ""
    timestamp: str = ""
    recipient_type: str = ""
    channel: str = ""
    flight_reference: str = ""
    message: str = ""


class DashboardResponse(BaseModel):
    recent_activity: list[ActivityEntry]
    metrics: Metrics
    notifications: list[NotificationEntry]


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


class ProgressStep(BaseModel):
    """Un paso del progreso en vivo (evento SSE `agent_start`/`agent_end`)."""
    agent: str
    label: str
    status: str  # "running" | "done"
    started_at: str | None = None
    summary: str | None = None
    elapsed_ms: int | None = None


class MessageOut(BaseModel):
    id: int
    role: str    # "user" | "assistant"
    content: str
    status: str  # "done" | "running" | "error" | "interrupted"
    query: str | None = None
    optimization_criterion: str | None = None
    progress: list[ProgressStep] = []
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
