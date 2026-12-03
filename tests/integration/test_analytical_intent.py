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
