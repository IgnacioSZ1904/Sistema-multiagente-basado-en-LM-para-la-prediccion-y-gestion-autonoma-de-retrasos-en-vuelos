"""
tests/integration/test_react_loop_normalization.py
==================================================
Normalización de argumentos dentro del bucle ReAct (evolutivo
B15-normalizar-entradas), con las tools reales sobre la BD de prueba y un
LLM simulado que repite los errores observados en B10.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from sgida.agents import analytical_agent as module
from sgida.tools import catalog

pytestmark = pytest.mark.requires_db

STATS = "get_flight_historical_stats"


@pytest.fixture(autouse=True)
def _iata_csv(tmp_path, monkeypatch):
    path = tmp_path / "airports_iata.csv"
    path.write_text(
        'iata,city\nORD,"Chicago, IL"\nMDW,"Chicago, IL"\nPHX,"Phoenix, AZ"\n'
        'DFW,"Dallas/Fort Worth, TX"\nDAL,"Dallas, TX"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(catalog, "IATA_CSV_PATH", path)
    catalog.clear_cache()
    yield
    catalog.clear_cache()


def _ai(*calls: tuple[str, dict]) -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": n, "args": a, "id": f"call_{i}"} for i, (n, a) in enumerate(calls)]
    return msg


def _run(query: str, responses: list[AIMessage], flight_context=None):
    react_llm = MagicMock()
    react_llm.invoke.side_effect = responses + [_ai()] * 3
    base_llm = MagicMock()
    base_llm.bind_tools.return_value = react_llm
    with patch.object(module, "get_tool_llm", return_value=base_llm):
        results = module._run_react_loop(query, flight_context)
    return results, react_llm


def _tool_messages(react_llm, call_index: int) -> list[str]:
    sent = react_llm.invoke.call_args_list[call_index].args[0]
    return [m.content for m in sent if m.type == "tool"]


def test_corrige_aerolinea_iata_y_hora_y_deriva_flight_context():
    results, _ = _run(
        "Vuelo de Southwest de ORD a Phoenix el 3 de marzo a las 12:00",
        [_ai((STATS, {"airline": "SW", "origin": "ORD", "destination": "Phoenix",
                      "month": 3, "scheduled_dep": 12}))],
    )
    assert len(results) == 1
    name, args, content = results[0]
    assert args == {"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                    "month": 3, "scheduled_dep": "12:00"}
    data = json.loads(content)
    assert data["scope"] == "vuelo" and data["sample_size"] > 0

    fc = module._derive_flight_context(results)
    assert fc == {"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                  "month": 3, "scheduled_dep": 1200}


def test_ciudad_ambigua_devuelve_error_y_el_llm_corrige():
    query = "AA de Dallas a Chicago en marzo a las 14:00"
    results, react_llm = _run(query, [
        _ai((STATS, {"airline": "AA", "origin": "Dallas", "destination": "Chicago, IL",
                     "month": 3, "scheduled_dep": "14:00"})),
        _ai((STATS, {"airline": "AA", "origin": "DFW", "destination": "Chicago, IL",
                     "month": 3, "scheduled_dep": "14:00"})),
    ])
    error = _tool_messages(react_llm, 1)[0]
    assert "Error de validación" in error
    assert "Dallas, TX" in error and "Dallas/Fort Worth, TX" in error
    # Solo la llamada válida llega a tool_results.
    assert [r[1]["origin"] for r in results] == ["Dallas/Fort Worth, TX"]


def test_parcial_descarta_mes_y_hora_inventados_y_agrega_la_ruta():
    # gpt-oss-20b en B10: month=0 y scheduled_dep=0 sin que la consulta los dé.
    results, _ = _run(
        "¿Suelen retrasarse los vuelos de Southwest de Chicago a Phoenix?",
        [_ai((STATS, {"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                      "month": 0, "scheduled_dep": 0}))],
    )
    assert len(results) == 1
    assert "month" not in results[0][1] and "scheduled_dep" not in results[0][1]

    analytics = module._assemble_analytics_result(results)
    assert "flight_historical_stats" not in analytics
    assert analytics["route_historical_stats"]["scope"] == "ruta"
    assert module._derive_flight_context(results) is None


def test_mes_mencionado_pero_invalido_devuelve_error():
    _, react_llm = _run(
        "Southwest de Chicago a Phoenix en enero a las 12:00",
        [_ai((STATS, {"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                      "month": 0, "scheduled_dep": "12:00"}))],
    )
    assert "month=0" in _tool_messages(react_llm, 1)[0]


def test_flight_context_del_supervisor_no_se_contrasta_con_el_texto():
    # Si el supervisor ya aporta el vuelo, la consulta puede no repetir mes ni hora.
    results, _ = _run(
        "¿Riesgo de este vuelo?",
        [_ai((STATS, {"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                      "month": 3, "scheduled_dep": "12:00"}))],
        flight_context={"airline": "WN", "origin": "Chicago, IL", "destination": "Phoenix, AZ",
                        "month": 3, "scheduled_dep": 1200},
    )
    assert results[0][1]["month"] == 3


def test_alias_y_codigo_correcto_no_ejecutan_dos_veces():
    query = "Southwest de Chicago a Phoenix el 3 de marzo a las 12:00"
    base = {"origin": "Chicago, IL", "destination": "Phoenix, AZ", "month": 3, "scheduled_dep": "12:00"}
    results, _ = _run(query, [_ai((STATS, {**base, "airline": "SW"})),
                              _ai((STATS, {**base, "airline": "WN"}))])
    assert len(results) == 1
