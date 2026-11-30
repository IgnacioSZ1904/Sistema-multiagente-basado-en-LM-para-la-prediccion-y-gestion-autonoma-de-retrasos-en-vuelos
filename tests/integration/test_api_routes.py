"""
tests/integration/test_api_routes.py
====================================
Smoke tests de las rutas de la API con FastAPI TestClient.

Se sustituye `sgida.api.services.query_service.stream_query` por el
grafo simulado `fake_stream_query` (conftest) para no
depender del grafo real ni de Ollama — esta suite valida el WIRING de
la API (schemas, rutas, history_service), no la lógica de los agentes
(ya cubierta por sus propios tests de integración).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from sgida.api.app import app
from sgida.api.services import routes_service


@pytest.fixture
def client():
    return TestClient(app)


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    """Convierte el cuerpo de una respuesta SSE en una lista (evento, datos)."""
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


class TestHealthRoute:
    def test_health_returns_ok(self, client):
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_health_reports_llm_provider_without_paths(self, client, monkeypatch):
        from sgida.config.settings import Settings

        monkeypatch.setattr(Settings, "LLM_PROVIDER", "groq")
        body = client.get("/api/health").json()
        assert body["llm_provider"] == "groq" and body["llm_external"] is True
        assert body["model"] == Settings.GROQ_MODEL
        assert "db_path" not in body


class TestQueryRoute:
    def test_query_returns_final_response_and_draft_notifications(self, fake_stream_query, client):
        fake_stream_query.state["draft_notifications"] = [
            {"recipient_type": "operator", "channel": "operator_dashboard",
             "message": "Borrador.", "flight_reference": ""},
        ]

        response = client.post("/api/query", json={"query": "¿Qué aeropuertos tienen más retrasos?"})

        assert response.status_code == 200
        data = response.json()
        assert data["final_response"] == "Respuesta de prueba."
        assert data["draft_notifications"][0]["recipient_type"] == "operator"
        assert data["drafts"][0]["id"] > 0
        assert data["drafts"][0]["status"] == "draft"

    def test_query_passes_optimization_criterion_through(self, fake_stream_query, client):
        client.post("/api/query", json={
            "query": "consulta de prueba", "optimization_criterion": "min_cost",
        })

        assert fake_stream_query.calls == [("consulta de prueba", "min_cost")]

    def test_query_records_activity_in_history(self, fake_stream_query, client):
        client.post("/api/query", json={"query": "consulta de prueba"})

        dashboard = client.get("/api/dashboard").json()
        assert dashboard["metrics"]["total_queries"] == 1
        assert dashboard["recent_activity"][0]["query"] == "consulta de prueba"

    def test_query_without_conversation_creates_one(self, fake_stream_query, client):
        data = client.post("/api/query", json={"query": "consulta de prueba"}).json()

        conversation = client.get(f"/api/conversations/{data['conversation_id']}").json()
        assert [m["role"] for m in conversation["messages"]] == ["user", "assistant"]

    def test_query_with_unknown_conversation_returns_404(self, fake_stream_query, client):
        response = client.post("/api/query", json={"query": "x", "conversation_id": "no-existe"})
        assert response.status_code == 404

    def test_query_failure_returns_500(self, fake_stream_query, client):
        fake_stream_query.raise_after = "analytical_agent"

        response = client.post("/api/query", json={"query": "consulta de prueba"})

        assert response.status_code == 500


class TestQueryStreamRoute:
    def test_stream_emits_progress_then_final(self, fake_stream_query, client):
        response = client.post("/api/query/stream", json={"query": "consulta de prueba"})

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "start",
            "agent_start", "agent_end",   # analytical_agent
            "agent_start", "agent_end",   # communication_agent
            "final",
        ]
        assert events[1][1]["agent"] == "analytical_agent"
        assert events[2][1]["summary"] == "Análisis histórico completado."
        assert events[-1][1]["final_response"] == "Respuesta de prueba."
        assert events[-1][1]["conversation_id"] == events[0][1]["conversation_id"]

    def test_stream_saves_progress_and_result(self, fake_stream_query, client):
        events = _parse_sse(client.post("/api/query/stream", json={"query": "q"}).text)
        conversation_id = events[0][1]["conversation_id"]

        assistant = client.get(f"/api/conversations/{conversation_id}").json()["messages"][1]
        assert assistant["status"] == "done"
        assert assistant["content"] == "Respuesta de prueba."
        assert [step["status"] for step in assistant["progress"]] == ["done", "done"]

    def test_stream_continues_existing_conversation(self, fake_stream_query, client):
        first = _parse_sse(client.post("/api/query/stream", json={"query": "primera"}).text)
        conversation_id = first[0][1]["conversation_id"]

        client.post("/api/query/stream", json={"query": "segunda", "conversation_id": conversation_id})

        conversation = client.get(f"/api/conversations/{conversation_id}").json()
        assert len(conversation["messages"]) == 4

    def test_stream_emits_error_event_on_failure(self, fake_stream_query, client):
        fake_stream_query.raise_after = "analytical_agent"

        events = _parse_sse(client.post("/api/query/stream", json={"query": "q"}).text)

        assert [name for name, _ in events] == ["start", "agent_start", "agent_end", "error"]
        assert "fallo simulado" not in events[-1][1]["message"]  # el detalle solo va al log

    def test_stream_sends_ping_while_waiting(self, fake_stream_query, client, monkeypatch):
        import time

        from sgida.api.routes import query as query_route

        monkeypatch.setattr(query_route, "PING_SECONDS", 0.05)
        original = fake_stream_query.__class__.__call__

        def slow(self, *args):
            for event in original(self, *args):
                time.sleep(0.2)
                yield event

        monkeypatch.setattr(fake_stream_query.__class__, "__call__", slow)

        events = _parse_sse(client.post("/api/query/stream", json={"query": "q"}).text)

        assert "ping" in [name for name, _ in events]
        assert events[-1][0] == "final"

    def test_stream_unknown_conversation_returns_404(self, fake_stream_query, client):
        response = client.post("/api/query/stream", json={"query": "x", "conversation_id": "no-existe"})
        assert response.status_code == 404


class TestConversationsRoute:
    def test_list_returns_most_recent_first(self, fake_stream_query, client):
        client.post("/api/query", json={"query": "primera"})
        client.post("/api/query", json={"query": "segunda"})

        titles = [c["title"] for c in client.get("/api/conversations").json()]
        assert titles == ["segunda", "primera"]

    def test_get_unknown_conversation_returns_404(self, client):
        assert client.get("/api/conversations/no-existe").status_code == 404


class TestDraftSendRoute:
    @pytest.fixture
    def draft_id(self, fake_stream_query, client, tmp_path, monkeypatch):
        import sgida.tools.communication_tools as comm_tools

        monkeypatch.setattr(comm_tools, "_LOG_DIR", tmp_path / "log")
        monkeypatch.setattr(comm_tools, "_LOG_FILE", tmp_path / "log" / "notifications.jsonl")
        fake_stream_query.state["draft_notifications"] = [
            {"recipient_type": "passenger", "channel": "email",
             "message": "Su vuelo se retrasa.", "flight_reference": "AA1"},
        ]
        return client.post("/api/query", json={"query": "q"}).json()["drafts"][0]["id"]

    def test_send_marks_draft_as_sent(self, draft_id, client):
        response = client.post(f"/api/drafts/{draft_id}/send")

        assert response.status_code == 200
        assert response.json()["notification"]["status"] == "sent"
        assert response.json()["draft"]["status"] == "sent"

    def test_send_twice_returns_409(self, draft_id, client):
        client.post(f"/api/drafts/{draft_id}/send")
        assert client.post(f"/api/drafts/{draft_id}/send").status_code == 409

    def test_send_unknown_draft_returns_404(self, client):
        assert client.post("/api/drafts/999/send").status_code == 404


class TestDashboardRoute:
    def test_dashboard_returns_empty_state_when_no_activity(self, client, tmp_path, monkeypatch):
        # Log de notificaciones vacío: sin esto, el test dependía de que no
        # hubiera notificaciones enviadas en data/notifications_log.
        import sgida.tools.communication_tools as comm_tools

        monkeypatch.setattr(comm_tools, "_LOG_DIR", tmp_path / "log")
        monkeypatch.setattr(comm_tools, "_LOG_FILE", tmp_path / "log" / "notifications.jsonl")

        response = client.get("/api/dashboard")

        assert response.status_code == 200
        data = response.json()
        assert data["recent_activity"] == []
        assert data["metrics"]["total_queries"] == 0
        assert data["notifications"] == []

    def test_dashboard_tolerates_results_saved_before_current_state(self, client):
        # B9: una consulta guardada antes de B7 no trae `disruption_probability`
        # ni todos los campos de la propuesta; el panel debe seguir cargando.
        from sgida.api.services import conversation_store

        conversation_id = conversation_store.create_conversation("consulta antigua")
        message_id = conversation_store.create_assistant_message(conversation_id, "consulta antigua", None)
        conversation_store.finish_message(message_id, {
            "final_response": "ok",
            "delay_prediction": {"expected_arr_delay_min": 52.4, "is_disruption": True},
            "disruption_proposal": {"severity": "high"},
        })

        response = client.get("/api/dashboard")

        assert response.status_code == 200
        entry = response.json()["recent_activity"][0]
        assert entry["delay_prediction"]["is_disruption"] is True
        assert entry["delay_prediction"]["disruption_probability"] is None
        assert entry["disruption_proposal"] == {"severity": "high", "actions": []}


class TestRoutesRoute:
    def test_routes_returns_origins_and_routes_shape(self, client, monkeypatch):
        monkeypatch.setattr(
            routes_service,
            "_cache",
            {"origins": ["Atlanta, GA"], "routes": {"Atlanta, GA": ["Chicago, IL"]}},
        )

        response = client.get("/api/routes")

        assert response.status_code == 200
        data = response.json()
        assert data["origins"] == ["Atlanta, GA"]
        assert data["routes"]["Atlanta, GA"] == ["Chicago, IL"]


class TestNotificationsRoute:
    def test_send_notification_returns_sent_status(self, client, tmp_path, monkeypatch):
        import sgida.tools.communication_tools as comm_tools

        temp_log_dir = tmp_path / "notifications_log"
        monkeypatch.setattr(comm_tools, "_LOG_DIR", temp_log_dir)
        monkeypatch.setattr(comm_tools, "_LOG_FILE", temp_log_dir / "notifications.jsonl")

        response = client.post("/api/notifications/send", json={
            "recipient_type": "passenger",
            "message": "Su vuelo sufre un retraso.",
            "flight_reference": "AA1234",
            "channel": "email",
        })

        assert response.status_code == 200
        assert response.json()["status"] == "sent"


class TestStartup:
    def test_running_queries_are_marked_interrupted_on_startup(self):
        from sgida.api.services import conversation_store as store

        conversation_id = store.create_conversation("q")
        store.create_assistant_message(conversation_id, "q", None)

        with TestClient(app):  # el `with` ejecuta el lifespan (arranque y parada)
            pass

        [message] = store.get_conversation(conversation_id)["messages"]
        assert message["status"] == "interrupted"
