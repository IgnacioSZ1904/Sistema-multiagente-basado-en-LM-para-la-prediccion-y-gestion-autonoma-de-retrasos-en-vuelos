"""
tests/unit/test_graph_termination.py
====================================
El grafo termina siempre, aunque un agente no deje respuesta (bug
detectado en B10: el supervisor giraba sin fin cuando el agente de
comunicación devolvía `final_response` vacío). Agentes falsos, sin LLM.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from langgraph.errors import GraphRecursionError

from sgida.graph import supervisor as sup


def _analytical(state):
    return {"analytics_result": {"summary": "ok"}}


def _silent_communication(state):
    return {"final_response": ""}


@patch.object(sup, "communication_agent", _silent_communication)
@patch.object(sup, "analytical_agent", _analytical)
def test_graph_ends_when_communication_never_answers():
    final = sup.run_query("consulta")
    assert not final["final_response"]
    assert final["iteration"] == sup.Settings.GRAPH_MAX_ITERATIONS + 2  # contador tras el último paso


@patch.object(sup, "communication_agent", _silent_communication)
@patch.object(sup, "analytical_agent", _analytical)
def test_recursion_limit_stops_a_broken_router():
    # Si el router fallara y nunca devolviera END, LangGraph corta el grafo.
    with patch.object(sup, "safe_next_node", lambda state, decision: "communication_agent"):
        with pytest.raises(GraphRecursionError):
            list(sup.stream_query("consulta"))
