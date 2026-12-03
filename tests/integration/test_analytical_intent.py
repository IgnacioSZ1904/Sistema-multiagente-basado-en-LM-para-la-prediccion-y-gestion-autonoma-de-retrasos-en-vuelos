"""
tests/integration/test_analytical_intent.py
===========================================
Agente analítico según la intención del supervisor (evolutivo
B11-supervisor-hibrido, decisiones D3-D5): ruta directa sin ReAct para un
vuelo completo y tools filtradas para consultas generales.
"""

from __future__ import annotations

from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from sgida.agents import analytical_agent as module
from sgida.graph.state import FlightContext, SGIDAState
from sgida.tools.analytical_tools import ANALYTICAL_TOOLS, EXPLORATORY_TOOLS

pytestmark = pytest.mark.requires_db


def _no_tools() -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = []
    return msg


def _mock_llm():
    react_llm = MagicMock()
    react_llm.invoke.return_value = _no_tools()
    base_llm = MagicMock()
    base_llm.bind_tools.return_value = react_llm
    return base_llm, react_llm


def _state(state_fresh, **kw) -> SGIDAState:
    state = dict(state_fresh)
    state.update(kw)
    return cast(SGIDAState, state)


def test_vuelo_completo_usa_ruta_directa_sin_llm(state_fresh, sample_flight_context):
    base_llm, _ = _mock_llm()
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        result = module.analytical_agent(_state(
            state_fresh, intent="vuelo", flight_context=sample_flight_context,
            user_query="AA de Chicago a Denver el 10 de marzo a las 14:00",
        ))
    base_llm.bind_tools.assert_not_called()
    assert result["analytics_result"]["flight_historical_stats"] is not None
    assert "delay_prediction" in result


def test_ruta_directa_pasa_hora_en_formato_hhmm(sample_flight_context):
    results = module._direct_flight_lookup(sample_flight_context)
    name, args, _ = results[0]
    assert name == "get_flight_historical_stats"
    assert args["scheduled_dep"] == "14:00"
    assert args["month"] == 3


def test_vuelo_parcial_sigue_por_react_con_todas_las_tools(state_fresh):
    partial = FlightContext(airline="AA", origin="Chicago, IL", destination="Denver, CO")
    base_llm, react_llm = _mock_llm()
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(
            state_fresh, intent="vuelo", flight_context=partial,
            user_query="¿Qué tal suele ir el AA de Chicago a Denver?",
        ))
    base_llm.bind_tools.assert_called_once_with(ANALYTICAL_TOOLS)
    assert react_llm.invoke.called


def test_intencion_general_solo_vincula_tools_exploratorias(state_fresh):
    base_llm, react_llm = _mock_llm()
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(
            state_fresh, intent="general", user_query="¿Qué aerolíneas se retrasan más?",
        ))
    base_llm.bind_tools.assert_called_once_with(EXPLORATORY_TOOLS)
    sent = react_llm.invoke.call_args_list[0].args[0]
    assert any("EXPLORATORIAS" in str(m.content) for m in sent if m.type == "human")


def test_sin_intencion_mantiene_todas_las_tools(state_fresh):
    base_llm, _ = _mock_llm()
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(state_fresh, user_query="Hola, ¿qué tal los retrasos?"))
    base_llm.bind_tools.assert_called_once_with(ANALYTICAL_TOOLS)


# --- Sin turno de cierre (evolutivo B16-reducir-tokens) ----------------------

def _calls(*calls):
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": n, "args": a, "id": f"c{i}"} for i, (n, a) in enumerate(calls)]
    return msg


def _llm_with(responses):
    react_llm = MagicMock()
    react_llm.invoke.side_effect = responses + [_no_tools()] * 3
    base_llm = MagicMock()
    base_llm.bind_tools.return_value = react_llm
    return base_llm, react_llm


def test_no_encadenada_termina_tras_un_turno_sin_errores(state_fresh):
    base_llm, react_llm = _llm_with([_calls(("get_top_delay_airlines", {"limit": 5}))])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        result = module.analytical_agent(_state(
            state_fresh, intent="general", chained=False, user_query="¿Qué aerolíneas se retrasan más?",
        ))
    assert react_llm.invoke.call_count == 1
    assert result["analytics_result"]["top_delay_airlines"]


def test_no_encadenada_con_error_de_validacion_hace_otro_turno(state_fresh):
    base_llm, react_llm = _llm_with([
        _calls(("get_flight_historical_stats", {"airline": "ZZZ", "origin": "Chicago, IL",
                                                "destination": "Denver, CO"})),
    ])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(
            state_fresh, intent="vuelo", chained=False, user_query="¿Qué tal el ZZZ de Chicago a Denver?",
        ))
    assert react_llm.invoke.call_count == 2  # el LLM ve el error y puede corregir


def test_encadenada_permite_varios_turnos_y_todas_las_tools(state_fresh):
    base_llm, react_llm = _llm_with([_calls(("get_top_delay_routes", {"limit": 5}))])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(
            state_fresh, intent="general", chained=True,
            user_query="Las rutas con más retraso y cómo le va a Delta en la peor",
        ))
    base_llm.bind_tools.assert_called_once_with(ANALYTICAL_TOOLS)
    assert react_llm.invoke.call_count == 2


def test_sin_clasificacion_mantiene_el_turno_de_cierre(state_fresh):
    base_llm, react_llm = _llm_with([_calls(("get_top_delay_airlines", {"limit": 5}))])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        module.analytical_agent(_state(state_fresh, user_query="¿Qué aerolíneas se retrasan más?"))
    assert react_llm.invoke.call_count == 2


def test_cascada_se_sigue_ejecutando_en_codigo(state_fresh, sample_flight_context):
    # B16: el LLM ya no la ve, pero el analítico la llama con un vuelo concreto.
    base_llm, _ = _mock_llm()
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        result = module.analytical_agent(_state(
            state_fresh, intent="vuelo", flight_context=sample_flight_context, user_query="AA Chicago-Denver",
        ))
    assert "cascade_risk_context" in result["analytics_result"]


def test_encadenada_termina_tras_dos_turnos_sin_errores(state_fresh):
    # B23: sin turno de cierre una vez hechos los dos pasos.
    base_llm, react_llm = _llm_with([
        _calls(("get_top_delay_airlines", {"limit": 5})),
        _calls(("get_delay_by_month", {"airline": "UA"})),
    ])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        result = module.analytical_agent(_state(
            state_fresh, intent="general", chained=True,
            user_query="¿Qué aerolíneas tienen más retraso y qué tal va la peor en diciembre?",
        ))
    assert react_llm.invoke.call_count == 2
    assert result["analytics_result"]["filtered_results"][0]["filters"] == {"airline": "UA"}


def test_encadenada_con_filtro_no_admitido_corrige_en_otro_turno(state_fresh):
    base_llm, react_llm = _llm_with([
        _calls(("get_top_delay_airlines", {"limit": 5})),
        _calls(("get_delay_by_month", {"month": 12})),
        _calls(("get_delay_by_month", {"airline": "UA"})),
    ])
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        result = module.analytical_agent(_state(
            state_fresh, intent="general", chained=True,
            user_query="¿Qué aerolíneas tienen más retraso y qué tal va la peor en diciembre?",
        ))
    assert react_llm.invoke.call_count == 3
    assert "delay_by_month" not in result["analytics_result"]
    assert result["analytics_result"]["filtered_results"][0]["filters"] == {"airline": "UA"}
