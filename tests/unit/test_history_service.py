"""
tests/unit/test_history_service.py
==================================
Tests de src/sgida/api/services/history_service.py.

Desde el evolutivo B6-streaming-historial el panel lee de SQLite
(`conversation_store`); cada test parte de una base vacía (fixture
`_app_database` de conftest).
"""

from __future__ import annotations

from sgida.api.services import conversation_store as store
from sgida.api.services import history_service


def _record(query: str, criterion: str = "min_passengers", **result):
    """Simula una consulta terminada, como la deja `QueryService`."""
    conversation_id = store.create_conversation(query)
    message_id = store.create_assistant_message(conversation_id, query, criterion)
    store.finish_message(message_id, {"final_response": "ok", "error": None, **result})
    return message_id


class TestGetRecentActivity:
    def test_returns_most_recent_first(self):
        _record("primera")
        _record("segunda")

        recent = history_service.get_recent_activity()
        assert [entry["query"] for entry in recent] == ["segunda", "primera"]

    def test_respects_limit(self):
        for i in range(5):
            _record(f"consulta {i}")
        assert len(history_service.get_recent_activity(limit=3)) == 3

    def test_entry_has_relevant_state_fields(self):
        _record(
            "consulta", "min_cost",
            flight_context={"airline": "AA"},
            delay_prediction={"is_disruption": True},
            disruption_proposal={"severity": "high"},
        )

        entry = history_service.get_recent_activity()[0]
        assert entry["flight_context"] == {"airline": "AA"}
        assert entry["delay_prediction"] == {"is_disruption": True}
        assert entry["disruption_proposal"] == {"severity": "high"}
        assert entry["optimization_criterion"] == "min_cost"
        assert entry["timestamp"]

    def test_ignores_running_and_includes_errors(self):
        conversation_id = store.create_conversation("q")
        store.create_assistant_message(conversation_id, "en curso", None)
        failed = store.create_assistant_message(conversation_id, "fallida", None)
        store.fail_message(failed, "falló")

        [entry] = history_service.get_recent_activity()
        assert (entry["query"], entry["error"]) == ("fallida", "falló")


class TestGetMetrics:
    def test_empty_history(self):
        assert history_service.get_metrics() == {
            "total_queries": 0, "total_disruptions": 0, "severity_distribution": {},
        }

    def test_counts_queries_disruptions_and_severities(self):
        _record("a", delay_prediction={"is_disruption": True}, disruption_proposal={"severity": "high"})
        _record("b", delay_prediction={"is_disruption": True}, disruption_proposal={"severity": "high"})
        _record("c", delay_prediction={"is_disruption": False})
        _record("d", disruption_proposal={"actions": []})  # sin severidad

        assert history_service.get_metrics() == {
            "total_queries": 4,
            "total_disruptions": 2,
            "severity_distribution": {"high": 2, "unknown": 1},
        }

    def test_survives_a_new_process(self, _app_database):
        """Lo que antes se perdía al reiniciar: ahora está en el fichero."""
        _record("a")
        store._initialized.clear()  # como si el proceso empezara de cero
        assert history_service.get_metrics()["total_queries"] == 1
