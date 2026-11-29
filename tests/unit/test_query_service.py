"""
tests/unit/test_query_service.py
================================
Tests de src/sgida/api/services/query_service.py (evolutivo
B6-streaming-historial): resúmenes de cada agente y ejecución en
segundo plano con el grafo simulado `fake_stream_query` (conftest).
"""

from __future__ import annotations

import pytest

from sgida.api.services import conversation_store as store
from sgida.api.services.query_service import ConversationNotFoundError, QueryService, summarize


class TestSummarize:
    def test_analytical_with_prediction(self):
        changes = {"delay_prediction": {"expected_arr_delay_min": 52.4, "is_disruption": True}}
        assert summarize("analytical_agent", changes) == (
            "Predicción: 52 min de retraso en llegada (disrupción)."
        )

    def test_analytical_exploratory(self):
        assert summarize("analytical_agent", {"analytics_result": {}}) == "Análisis histórico completado."

    def test_disruption(self):
        changes = {"disruption_proposal": {"severity": "high", "affected_passengers_est": 180}}
        assert summarize("disruption_agent", changes) == (
            "Propuesta de severidad high, ~180 pasajeros afectados."
        )

    def test_communication(self):
        changes = {"draft_notifications": [{}, {}]}
        assert summarize("communication_agent", changes) == (
            "Respuesta redactada, 2 borrador(es) de notificación."
        )

    def test_error_wins(self):
        assert summarize("analytical_agent", {"error": "x"}) == "Terminó con un aviso de error."


class TestBackgroundRun:
    def test_result_is_saved_even_if_nobody_reads_the_events(self, fake_stream_query):
        """P6-a: el navegador se ha ido, pero la consulta termina y se guarda."""
        run = QueryService().start("consulta", "min_cost")

        assert run.done.wait(timeout=5)
        assistant = store.get_conversation(run.conversation_id)["messages"][1]
        assert assistant["status"] == "done"
        assert assistant["result"]["optimization_criterion"] == "min_passengers"  # el del estado final
        assert [step["agent"] for step in assistant["progress"]] == [
            "analytical_agent", "communication_agent",
        ]

    def test_events_end_with_none(self, fake_stream_query):
        run = QueryService().start("consulta")
        run.done.wait(timeout=5)

        events = []
        while (item := run.events.get(timeout=1)) is not None:
            events.append(item[0])
        assert events == ["agent_start", "agent_end", "agent_start", "agent_end", "final"]

    def test_failure_is_saved_as_error(self, fake_stream_query):
        fake_stream_query.raise_after = "analytical_agent"
        run = QueryService().start("consulta")
        run.done.wait(timeout=5)

        assistant = store.get_conversation(run.conversation_id)["messages"][1]
        assert assistant["status"] == "error"
        assert assistant["progress"][0]["status"] == "done"

    def test_unknown_conversation_raises(self, fake_stream_query):
        with pytest.raises(ConversationNotFoundError):
            QueryService().start("consulta", conversation_id="no-existe")
