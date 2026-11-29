from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from sgida.api.schemas import ConversationDetail, ConversationSummary, DraftSendResponse
from sgida.api.services import conversation_store
from sgida.tools.communication_tools import send_passenger_notification

router = APIRouter(tags=["conversations"])


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(limit: int = 50) -> list[dict]:
    """Conversaciones anteriores, la de actividad más reciente primero."""
    return conversation_store.list_conversations(limit)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str) -> dict:
    """Una conversación con sus mensajes, progreso y borradores."""
    conversation = conversation_store.get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")
    return conversation


@router.post("/drafts/{draft_id}/send", response_model=DraftSendResponse)
def send_draft(draft_id: int) -> dict:
    """
    Envía (simulado) un borrador guardado y lo marca como enviado.
    Acción explícita del operador desde el frontend, nunca automática.
    """
    draft = conversation_store.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if draft["status"] == "sent":
        raise HTTPException(status_code=409, detail="El borrador ya se envió")

    notification = json.loads(send_passenger_notification.invoke({
        "recipient_type": draft["recipient_type"],
        "message": draft["message"],
        "flight_reference": draft["flight_reference"],
        "channel": draft["channel"],
    }))
    return {"notification": notification, "draft": conversation_store.mark_draft_sent(draft_id)}
