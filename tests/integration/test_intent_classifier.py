"""
tests/integration/test_intent_classifier.py
===========================================
Clasificador de intención del supervisor (evolutivo B11-supervisor-hibrido),
con el LLM simulado. Usa la BD de prueba porque los datos del vuelo pasan
por la normalización de B15 (ciudades y aerolíneas del catálogo).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from sgida.agents import intent_classifier as module
from sgida.agents.intent_classifier import IntentOutput, classify_intent
from sgida.tools import catalog

pytestmark = pytest.mark.requires_db


@pytest.fixture(autouse=True)
def _iata_csv(tmp_path, monkeypatch):
    path = tmp_path / "airports_iata.csv"
    path.write_text('iata,city\nORD,"Chicago, IL"\nPHX,"Phoenix, AZ"\n', encoding="utf-8")
    monkeypatch.setattr(catalog, "IATA_CSV_PATH", path)
    catalog.clear_cache()
    yield
    catalog.clear_cache()


def _classify(query: str, output=None, error: Exception | None = None, raise_errors: bool = False):
    structured = MagicMock()
    if error:
        structured.invoke.side_effect = error
    else:
        structured.invoke.return_value = output
    llm = MagicMock()
    llm.with_structured_output.return_value = structured
    with patch.object(module, "get_tool_llm", return_value=llm):
        return classify_intent(query, raise_errors=raise_errors)


def test_vuelo_completo_se_normaliza_y_da_flight_context():
    result = _classify(
        "Vuelo de Southwest de ORD a Phoenix el 3 de marzo a las 12:00",
        IntentOutput(intent="vuelo", airline="SW", origin="ORD", destination="Phoenix",
                     month="3", scheduled_dep="12:00"),
    )
    assert result.intent == "vuelo"
    assert result.flight_context == {"airline": "WN", "origin": "Chicago, IL",
                                     "destination": "Phoenix, AZ", "month": 3, "scheduled_dep": 1200}


def test_vuelo_parcial_no_da_flight_context():
    result = _classify(
        "¿Suelen retrasarse los vuelos de Southwest de Chicago a Phoenix?",
        IntentOutput(intent="vuelo", airline="WN", origin="Chicago, IL", destination="Phoenix, AZ"),
    )
    assert result.intent == "vuelo" and result.flight_context is None


def test_mes_inventado_se_descarta_y_no_hay_flight_context():
    # La consulta no menciona ningún mes: B15 descarta el que da el LLM.
    result = _classify(
        "Southwest de Chicago a Phoenix a las 12:00",
        IntentOutput(intent="vuelo", airline="WN", origin="Chicago, IL", destination="Phoenix, AZ",
                     month="7", scheduled_dep="12:00"),
    )
    assert result.flight_context is None
    assert any("month" in note for note in result.notes)


def test_ciudad_ambigua_no_rompe_y_deja_el_vuelo_al_analitico():
    result = _classify(
        "AA de Dallas a Chicago en marzo a las 14:00",
        IntentOutput(intent="vuelo", airline="AA", origin="Dallas", destination="Chicago, IL",
                     month="3", scheduled_dep="14:00"),
    )
    assert result.intent == "vuelo" and result.flight_context is None


@pytest.mark.parametrize("intent", ["general", "fuera_de_dominio"])
def test_otras_intenciones_ignoran_los_datos_de_vuelo(intent):
    result = _classify("consulta", IntentOutput(intent=intent, airline="AA", origin="Chicago, IL",
                                                destination="Phoenix, AZ", month="3", scheduled_dep="12:00"))
    assert result.intent == intent and result.flight_context is None


def test_error_del_llm_devuelve_none():
    assert _classify("consulta", error=RuntimeError("429")) is None


def test_intencion_fuera_de_la_lista_devuelve_none():
    assert _classify("consulta", {"intent": "otra_cosa"}) is None


def test_llm_no_disponible_devuelve_none(monkeypatch):
    monkeypatch.setattr(module, "unavailable_reason", lambda: "sin clave")
    assert classify_intent("consulta") is None


def test_raise_errors_propaga_el_error_para_el_eval():
    # La etapa `intent` del eval necesita ver los 429 de Groq para reintentar.
    with pytest.raises(RuntimeError, match="429"):
        _classify("consulta", error=RuntimeError("429"), raise_errors=True)


def test_mes_que_no_coincide_con_la_consulta_descarta_el_vuelo():
    # qwen en la etapa intent: «12 ago» → mes 12. Sin flight_context, el
    # analítico lo resuelve con su ReAct en vez de ir por la ruta directa.
    result = _classify(
        "Southwest de Chicago a Phoenix el 12 ago a las 12:00",
        IntentOutput(intent="vuelo", airline="WN", origin="Chicago, IL", destination="Phoenix, AZ",
                     month="12", scheduled_dep="12:00"),
    )
    assert result.intent == "vuelo" and result.flight_context is None
    assert any("descartado" in n for n in result.notes)


def test_mes_correcto_con_nombre_se_acepta():
    result = _classify(
        "Southwest de Chicago a Phoenix el 12 ago a las 12:00",
        IntentOutput(intent="vuelo", airline="WN", origin="Chicago, IL", destination="Phoenix, AZ",
                     month="8", scheduled_dep="12:00"),
    )
    assert result.flight_context["month"] == 8


def test_chained_se_propaga_al_resultado():
    # B16: el clasificador marca las consultas encadenadas.
    result = _classify("Las rutas con más retraso y cómo le va a Delta en la peor",
                       IntentOutput(intent="general", chained=True))
    assert result.chained is True
    assert _classify("¿Qué aerolíneas se retrasan más?", IntentOutput(intent="general")).chained is False


def test_encadenada_por_reglas_si_el_llm_no_la_marca():
    # B23: en la prueba manual el LLM devolvió chained=False para estas dos.
    for query in (
        "¿Qué aerolíneas tienen más retraso y qué tal va la peor en diciembre?",
        "¿Cuál es el aeropuerto con más retrasos y a qué horas se retrasan más sus vuelos?",
    ):
        result = _classify(query, IntentOutput(intent="general", chained=False))
        assert result.chained is True
        assert "encadenada detectada por reglas" in result.notes
