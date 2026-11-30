"""
tests/integration/test_analytical_agent.py
==========================================
Tests de integración del agente analítico CON EL LLM MOCKEADO.

No requieren Ollama corriendo. Se mockea get_llm() para simular
únicamente la fase ReAct (bind_tools + tool_calls); ya NO existe una
fase de síntesis con LLM — el ensamblaje de `analytics_result` y la
derivación de `delay_prediction` son deterministas (código puro), así
que se validan directamente sobre el resultado del nodo y, para la
predicción, también de forma unitaria.

Desde el evolutivo `prediccion-ml-real`, `delay_prediction` se calcula
con dos caminos posibles: el modelo entrenado (`sgida.ml.predictor`,
evolutivo B7) o, si no está disponible, el heurístico SQL
(`_derive_delay_prediction_heuristic`). El dispatcher
(`_derive_delay_prediction`) decide cuál usar. Aquí el modelo se simula;
la inferencia real se prueba en tests/unit/test_predictor.py.

Nota: los tests marcados con `requires_db` SÍ ejecutan las
herramientas reales contra DuckDB (no se mockean las tools), porque
son deterministas y rápidas; lo que se mockea es únicamente el LLM (y,
en su caso, el modelo predictivo). Los tests unitarios de predicción no
tocan la base de datos ni el LLM, por eso no llevan ese marcador.
"""

from __future__ import annotations

from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from sgida.agents import analytical_agent as analytical_agent_module
from sgida.agents.analytical_agent import (
    _derive_delay_prediction,
    _derive_delay_prediction_heuristic,
    _derive_flight_context,
    _get_predictor,
    analytical_agent,
)
from sgida.config.settings import Settings
from sgida.graph.state import AnalyticsResult, SGIDAState


def _copy_state(state: dict) -> SGIDAState:
    """
    Copia superficial de un estado de prueba con el tipo correcto para
    el comprobador estático (Pylance/mypy). dict(state) en tiempo de
    ejecución ya produce un objeto perfectamente válido como SGIDAState
    (un TypedDict es un dict normal); este cast solo informa al analizador
    estático, no cambia el comportamiento en tiempo de ejecución.
    """
    return cast(SGIDAState, dict(state))


@pytest.fixture(autouse=True)
def _reset_delay_model_cache():
    """Evita fugas de estado entre tests a través de la caché a nivel de módulo."""
    analytical_agent_module._DELAY_MODEL_CACHE.clear()
    yield
    analytical_agent_module._DELAY_MODEL_CACHE.clear()


def _make_ai_message_with_tool_calls(calls: list[tuple[str, dict]]):
    """Construye un AIMessage que simula que el LLM pidió una o varias tools en el mismo turno."""
    msg = AIMessage(content="")
    msg.tool_calls = [
        {"name": name, "args": args, "id": f"call_{i}"}
        for i, (name, args) in enumerate(calls)
    ]
    return msg


def _make_ai_message_no_tool_call(content: str = ""):
    """Construye un AIMessage que simula que el LLM ya no necesita más tools."""
    msg = AIMessage(content=content)
    msg.tool_calls = []
    return msg


@pytest.mark.requires_db
class TestAnalyticalAgentExploratoryMode:
    """Integración: consulta exploratoria de extremo a extremo, LLM mockeado."""

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_multiple_tools_requested_in_one_turn_are_all_assembled(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([
                ("get_top_delay_airports", {"limit": 5}),
                ("get_delay_by_hour", {}),
            ]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        state = _copy_state(state_fresh)
        state["user_query"] = "¿Qué aeropuertos y qué franjas horarias son problemáticas?"

        result = analytical_agent(state)

        assert result["analytics_result"]["top_delay_airports"] is not None
        assert result["analytics_result"]["delay_by_hour"] is not None
        assert set(result["analytics_result"]["tools_used"]) == {
            "get_top_delay_airports", "get_delay_by_hour",
        }
        # Solo un turno para pedir ambas tools + un turno para confirmar que no hace falta más.
        assert react_llm.invoke.call_count == 2

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_exploratory_query_does_not_fill_delay_prediction(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.return_value = _make_ai_message_no_tool_call()

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        result = analytical_agent(_copy_state(state_fresh))

        assert "delay_prediction" not in result

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_no_second_llm_call_is_made_for_synthesis(self, mock_get_llm, state_fresh):
        # Diseño clave de este evolutivo: el ensamblaje es determinista,
        # no debe existir ninguna llamada a with_structured_output().
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([("get_top_delay_routes", {"limit": 5})]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        analytical_agent(_copy_state(state_fresh))

        assert base_llm.with_structured_output.call_count == 0

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_messages_trace_is_built_deterministically_not_by_llm(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([("get_top_delay_airlines", {"limit": 5})]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        result = analytical_agent(_copy_state(state_fresh))

        trace = result["messages"][0].content
        assert "get_top_delay_airlines" in trace


@pytest.mark.requires_db
class TestAnalyticalAgentFlightSpecificMode:
    """Integración: consulta sobre un vuelo concreto, LLM mockeado."""

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_flight_context_query_invokes_historical_stats_tool(
        self, mock_get_llm, state_fresh, sample_flight_context
    ):
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([
                ("get_flight_historical_stats", {
                    "airline": "AA", "origin": "Chicago, IL",
                    "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
                }),
            ]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        state = _copy_state(state_fresh)
        state["flight_context"] = sample_flight_context
        state["user_query"] = "Analiza el histórico del vuelo AA Chicago-Denver en marzo a las 14:00"

        result = analytical_agent(state)

        assert result["analytics_result"]["flight_historical_stats"] is not None
        # sample_size puede ser 0 en el dataset real para esta combinación
        # concreta, pero delay_prediction siempre debe derivarse (con
        # confidence 0.0 en ese caso) porque la tool sí se invocó.
        assert "delay_prediction" in result
        assert result["delay_prediction"]["main_cause"] in {
            "carrier", "weather", "nas", "security", "late_aircraft", "unknown",
        }

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_flight_context_is_derived_without_being_pre_supplied(self, mock_get_llm, state_fresh):
        # Caso real de producción (ver revision-supervisor): nadie
        # rellena `flight_context` de antemano — el operador solo
        # escribe texto libre. El agente debe derivarlo él mismo de los
        # argumentos con los que el LLM invocó get_flight_historical_stats.
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([
                ("get_flight_historical_stats", {
                    "airline": "AA", "origin": "Chicago, IL",
                    "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
                }),
            ]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        state = _copy_state(state_fresh)
        assert state["flight_context"] is None
        state["user_query"] = "Predice el retraso del vuelo AA en la ruta de Chicago, IL a Denver, CO en marzo a las 14:00"

        result = analytical_agent(state)

        assert result["flight_context"] == {
            "airline": "AA", "origin": "Chicago, IL",
            "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
        }

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_cascade_risk_context_is_invoked_deterministically_even_if_llm_did_not_request_it(
        self, mock_get_llm, state_fresh, sample_flight_context
    ):
        # El LLM solo pide get_flight_historical_stats; nunca solicita
        # get_cascade_risk_context. Aun así, debe acabar presente en
        # analytics_result porque es un requisito de sistema, no una
        # decisión discrecional del LLM (ver refactor-agente-disrupcion).
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([
                ("get_flight_historical_stats", {
                    "airline": "AA", "origin": "Chicago, IL",
                    "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
                }),
            ]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        state = _copy_state(state_fresh)
        state["flight_context"] = sample_flight_context
        state["user_query"] = "Analiza el histórico del vuelo AA Chicago-Denver en marzo a las 14:00"

        result = analytical_agent(state)

        assert "cascade_risk_context" in result["analytics_result"]
        assert "get_cascade_risk_context" in result["analytics_result"]["tools_used"]

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_cascade_risk_context_not_forced_without_flight_context(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.return_value = _make_ai_message_no_tool_call()

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        result = analytical_agent(_copy_state(state_fresh))

        assert "cascade_risk_context" not in result["analytics_result"]


class TestDeriveFlightContext:
    """
    Tests unitarios puros (sin DB, sin LLM) de la derivación determinista
    de FlightContext a partir de los argumentos de tool ya usados.
    """

    def test_returns_none_without_flight_historical_stats_call(self):
        assert _derive_flight_context([]) is None

    def test_returns_none_when_only_exploratory_tools_were_called(self):
        tool_results = [("get_top_delay_airports", {"limit": 5}, "[]")]
        assert _derive_flight_context(tool_results) is None

    def test_derives_flight_context_from_tool_args(self):
        tool_results = [
            ("get_flight_historical_stats", {
                "airline": "AA", "origin": "Chicago, IL",
                "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
            }, "{}"),
        ]

        flight_context = _derive_flight_context(tool_results)

        assert flight_context == {
            "airline": "AA", "origin": "Chicago, IL",
            "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
        }

    def test_last_call_wins_when_invoked_more_than_once(self):
        tool_results = [
            ("get_flight_historical_stats", {
                "airline": "AA", "origin": "Chicago, IL",
                "destination": "Denver, CO", "month": 3, "scheduled_dep": 1400,
            }, "{}"),
            ("get_flight_historical_stats", {
                "airline": "UA", "origin": "New York, NY",
                "destination": "Los Angeles, CA", "month": 6, "scheduled_dep": 900,
            }, "{}"),
        ]

        flight_context = _derive_flight_context(tool_results)

        assert flight_context["airline"] == "UA"

    def test_coerces_string_month_and_scheduled_dep_to_int(self):
        # Bug real detectado en validación manual (2026-07-27): un LLM
        # local puede devolver los argumentos numéricos de la tool_call
        # como string ("12", "0700") en vez de int. tool_call["args"]
        # guarda el valor tal cual el LLM lo generó, sin la coerción de
        # tipos que sí aplica LangChain al invocar la tool de verdad, así
        # que _derive_flight_context debe normalizarlos él mismo -si no,
        # el consumidor (_ensure_cascade_risk_context, _build_model_features)
        # revienta al hacer scheduled_dep // 100 sobre un string.
        tool_results = [
            ("get_flight_historical_stats", {
                "airline": "F9", "origin": "Denver, CO",
                "destination": "Chicago, IL", "month": "12", "scheduled_dep": "0700",
            }, "{}"),
        ]

        flight_context = _derive_flight_context(tool_results)

        assert flight_context["month"] == 12
        assert flight_context["scheduled_dep"] == 700
        assert isinstance(flight_context["month"], int)
        assert isinstance(flight_context["scheduled_dep"], int)


class TestDeriveDelayPredictionHeuristic:
    """
    Tests unitarios puros (sin DB, sin LLM) del heurístico SQL
    determinista que deriva delay_prediction a partir de
    flight_historical_stats. Es el camino FALLBACK cuando el modelo ML
    no está disponible (ver TestDeriveDelayPredictionDispatcher) — se
    conserva porque nunca deja al sistema sin predicción posible.
    """

    def test_returns_none_without_flight_historical_stats(self):
        assert _derive_delay_prediction_heuristic(AnalyticsResult()) is None

    def test_returns_zeroed_prediction_when_sample_size_is_zero(self):
        analytics_result = AnalyticsResult(flight_historical_stats={
            "airline": "ZZ", "origin": "X", "destination": "Y", "month": 1,
            "scheduled_dep": 100, "avg_dep_delay_min": None,
            "avg_arr_delay_min": None, "pct_over_threshold": None,
            "sample_size": 0, "dominant_delay_cause": "unknown",
        })
        prediction = _derive_delay_prediction_heuristic(analytics_result)
        assert prediction["is_disruption"] is False
        assert prediction["confidence"] == 0.0
        assert prediction["main_cause"] == "unknown"

    def test_is_disruption_true_when_avg_arrival_delay_exceeds_threshold(self):
        analytics_result = AnalyticsResult(flight_historical_stats={
            "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
            "month": 3, "scheduled_dep": 1400, "avg_dep_delay_min": 40.0,
            "avg_arr_delay_min": Settings.DELAY_THRESHOLD_MINUTES + 30.0,
            "pct_over_threshold": 70.0, "sample_size": 250,
            "dominant_delay_cause": "weather",
        })
        prediction = _derive_delay_prediction_heuristic(analytics_result)
        assert prediction["is_disruption"] is True
        assert prediction["main_cause"] == "weather"

    def test_is_disruption_false_when_avg_arrival_delay_below_threshold(self):
        analytics_result = AnalyticsResult(flight_historical_stats={
            "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
            "month": 3, "scheduled_dep": 1400, "avg_dep_delay_min": 2.0,
            "avg_arr_delay_min": max(Settings.DELAY_THRESHOLD_MINUTES - 10.0, 0.0),
            "pct_over_threshold": 5.0, "sample_size": 250,
            "dominant_delay_cause": "unknown",
        })
        prediction = _derive_delay_prediction_heuristic(analytics_result)
        assert prediction["is_disruption"] is False

    def test_confidence_increases_with_sample_size(self):
        def _confidence_for(sample_size: int) -> float:
            analytics_result = AnalyticsResult(flight_historical_stats={
                "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
                "month": 3, "scheduled_dep": 1400, "avg_dep_delay_min": 10.0,
                "avg_arr_delay_min": 10.0, "pct_over_threshold": 20.0,
                "sample_size": sample_size, "dominant_delay_cause": "carrier",
            })
            return _derive_delay_prediction_heuristic(analytics_result)["confidence"]

        confidence_low = _confidence_for(10)
        confidence_mid = _confidence_for(100)
        confidence_high = _confidence_for(500)

        assert confidence_low < confidence_mid < confidence_high
        assert confidence_low <= 0.5
        assert confidence_high >= 0.8

    def test_main_cause_is_taken_verbatim_from_dominant_delay_cause(self):
        analytics_result = AnalyticsResult(flight_historical_stats={
            "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
            "month": 3, "scheduled_dep": 1400, "avg_dep_delay_min": 10.0,
            "avg_arr_delay_min": 10.0, "pct_over_threshold": 20.0,
            "sample_size": 50, "dominant_delay_cause": "nas",
        })
        prediction = _derive_delay_prediction_heuristic(analytics_result)
        assert prediction["main_cause"] == "nas"


# ---------------------------------------------------------------------------
# Modelo ML (evolutivos prediccion-ml-real y B7). La inferencia en sí se
# prueba en tests/unit/test_predictor.py; aquí solo la decisión del agente
# entre modelo y heurístico, y la caché.
# ---------------------------------------------------------------------------

_SAMPLE_FLIGHT_CONTEXT_FOR_MODEL = {
    "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
    "month": 3, "scheduled_dep": 1400,
}


class TestGetPredictor:
    def test_returns_none_when_file_does_not_exist(self, tmp_path):
        with patch.object(Settings, "DELAY_MODEL_PATH", str(tmp_path / "no_existe.joblib")):
            assert _get_predictor() is None

    def test_loads_once_and_caches(self, tmp_path):
        with patch.object(Settings, "DELAY_MODEL_PATH", str(tmp_path / "m.joblib")), \
                patch("sgida.agents.analytical_agent.DelayPredictor.load") as load:
            first = _get_predictor()
            second = _get_predictor()
        assert first is second
        load.assert_called_once()


class TestDeriveDelayPredictionDispatcher:
    """
    Tests del despachador `_derive_delay_prediction`: decide entre el
    modelo ML y el heurístico SQL (el modelo se simula).
    """

    _STATS_WITH_DATA = {
        "airline": "AA", "origin": "Chicago, IL", "destination": "Denver, CO",
        "month": 3, "scheduled_dep": 1400, "avg_dep_delay_min": 10.0,
        "avg_arr_delay_min": 10.0, "pct_over_threshold": 20.0,
        "sample_size": 50, "dominant_delay_cause": "carrier",
    }

    def test_returns_none_without_flight_historical_stats(self):
        assert _derive_delay_prediction(AnalyticsResult(), _SAMPLE_FLIGHT_CONTEXT_FOR_MODEL) is None

    @patch("sgida.agents.analytical_agent._get_predictor")
    def test_does_not_attempt_ml_without_flight_context(self, mock_get_predictor):
        analytics_result = AnalyticsResult(flight_historical_stats=self._STATS_WITH_DATA)
        prediction = _derive_delay_prediction(analytics_result, None)

        mock_get_predictor.assert_not_called()
        assert prediction == _derive_delay_prediction_heuristic(analytics_result)

    @patch("sgida.agents.analytical_agent._get_predictor", return_value=None)
    def test_falls_back_to_heuristic_when_model_not_available(self, mock_get_predictor):
        analytics_result = AnalyticsResult(flight_historical_stats=self._STATS_WITH_DATA)
        prediction = _derive_delay_prediction(analytics_result, _SAMPLE_FLIGHT_CONTEXT_FOR_MODEL)

        assert prediction == _derive_delay_prediction_heuristic(analytics_result)

    @patch("sgida.agents.analytical_agent._get_predictor")
    def test_uses_ml_prediction_when_available(self, mock_get_predictor):
        ml_prediction = {
            "expected_dep_delay_min": 12.0, "expected_arr_delay_min": 18.0,
            "is_disruption": True, "confidence": 0.8, "main_cause": "weather",
            "disruption_probability": 0.8,
        }
        mock_get_predictor.return_value.predict.return_value = ml_prediction

        analytics_result = AnalyticsResult(flight_historical_stats=self._STATS_WITH_DATA)
        prediction = _derive_delay_prediction(analytics_result, _SAMPLE_FLIGHT_CONTEXT_FOR_MODEL)

        assert prediction == ml_prediction

    @patch("sgida.agents.analytical_agent._get_predictor")
    def test_falls_back_to_heuristic_when_ml_returns_none(self, mock_get_predictor):
        # El modelo está cargado pero no pudo predecir (ruta sin historial,
        # datos incompletos): no debe dejar al sistema sin predicción.
        mock_get_predictor.return_value.predict.return_value = None

        analytics_result = AnalyticsResult(flight_historical_stats=self._STATS_WITH_DATA)
        prediction = _derive_delay_prediction(analytics_result, _SAMPLE_FLIGHT_CONTEXT_FOR_MODEL)

        assert prediction == _derive_delay_prediction_heuristic(analytics_result)

    def test_heuristic_probability_is_historical_share(self):
        analytics_result = AnalyticsResult(flight_historical_stats=self._STATS_WITH_DATA)
        assert _derive_delay_prediction_heuristic(analytics_result)["disruption_probability"] == 0.2


@pytest.mark.requires_db
class TestAnalyticalAgentReactLoopBehavior:
    """Integración: comportamiento del bucle ReAct ante distintos escenarios del LLM."""

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_stops_loop_when_llm_requests_no_tool_calls(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.return_value = _make_ai_message_no_tool_call()

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        analytical_agent(_copy_state(state_fresh))

        # El bucle debe parar tras la primera invocación, sin más llamadas.
        assert react_llm.invoke.call_count == 1

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_respects_max_react_turns_limit(self, mock_get_llm, state_fresh):
        # El LLM "insiste" en pedir tools nuevas indefinidamente; el bucle debe
        # detenerse tras _MAX_REACT_TURNS turnos (3), no continuar para siempre.
        # Son tools distintas: si repitiera la misma, el bucle se cortaría antes
        # (evolutivo B14-qwen-local-cpu).
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([("get_delay_by_month", {})]),
            _make_ai_message_with_tool_calls([("get_delay_by_hour", {})]),
            _make_ai_message_with_tool_calls([("get_top_delay_airports", {"limit": 5})]),
            _make_ai_message_with_tool_calls([("get_delay_causes_breakdown", {})]),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        result = analytical_agent(_copy_state(state_fresh))

        assert react_llm.invoke.call_count == 3  # _MAX_REACT_TURNS
        assert "error" not in result  # debe ensamblar igualmente, no fallar

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_unknown_tool_name_does_not_crash_the_agent(self, mock_get_llm, state_fresh):
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([("herramienta_inexistente", {})]),
            _make_ai_message_no_tool_call(),
        ]

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        result = analytical_agent(_copy_state(state_fresh))

        assert "error" not in result
        assert result["analytics_result"] is not None
        # La tool desconocida no debe rellenar ningún campo real.
        assert "herramienta_inexistente" not in result["analytics_result"]


class TestAnalyticalAgentDegradedMode:
    """Modo degradado: LLM no disponible."""

    @patch("sgida.agents.analytical_agent.unavailable_reason", return_value="Falta GROQ_API_KEY")
    def test_degraded_mode_returns_typed_empty_result_without_calling_llm(
        self, mock_unavailable_reason, state_fresh
    ):
        with patch("sgida.agents.analytical_agent.get_tool_llm") as mock_get_llm:
            result = analytical_agent(_copy_state(state_fresh))

            mock_get_llm.assert_not_called()

        assert result["analytics_result"]["tools_used"] == []
        assert "delay_prediction" not in result


class TestAnalyticalAgentErrorHandling:
    """Integración: el agente debe degradar a state['error'], no lanzar excepción."""

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_llm_exception_is_captured_as_state_error(self, mock_get_llm, state_fresh):
        mock_get_llm.side_effect = RuntimeError("Ollama no responde")

        result = analytical_agent(_copy_state(state_fresh))

        assert "error" in result
        assert "analytical_agent" in result["error"]

    @patch("sgida.agents.analytical_agent.get_tool_llm")
    def test_malformed_tool_json_is_skipped_without_crashing(self, mock_get_llm, state_fresh):
        # Simula una tool que devuelve texto no-JSON (p.ej. un error de
        # ejecución capturado como string): el ensamblaje determinista
        # debe ignorarlo sin lanzar excepción.
        react_llm = MagicMock()
        react_llm.invoke.side_effect = [
            _make_ai_message_with_tool_calls([("get_top_delay_airports", {"limit": -1})]),
            _make_ai_message_no_tool_call(),
        ]

        broken_tool = MagicMock()
        broken_tool.invoke.side_effect = Exception("boom")

        base_llm = MagicMock()
        base_llm.bind_tools.return_value = react_llm
        mock_get_llm.return_value = base_llm

        with patch.dict("sgida.agents.analytical_agent._TOOLS_BY_NAME", {"get_top_delay_airports": broken_tool}):
            result = analytical_agent(_copy_state(state_fresh))

        assert "error" not in result
        assert result["analytics_result"] is not None
