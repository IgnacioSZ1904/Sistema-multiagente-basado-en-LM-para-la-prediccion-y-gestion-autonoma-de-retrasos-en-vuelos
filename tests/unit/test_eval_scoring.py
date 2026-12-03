"""Puntuadores del eval set (evolutivo B10-evaluacion-llm)."""

import pytest

from sgida.evaluation import scoring
from sgida.evaluation.scoring import (
    aggregate,
    agent_route,
    expected_route,
    is_faithful,
    score_case,
    score_extraction,
    severity_conflict,
    unsupported_numbers,
)

GOLD_FC = {"origin": "Orlando, FL", "destination": "Newark, NJ", "airline": "B6",
           "month": 7, "scheduled_dep": 2000}
ROUTE_DISRUPTION = ["analytical_agent", "disruption_agent", "communication_agent"]
EVIDENCE = {
    "delay_prediction": {"disruption_probability": 0.86, "expected_arr_delay_min": 71.17,
                         "is_disruption": True},
    "disruption_proposal": {"severity": "high", "affected_passengers_est": 152},
    "flight_context": GOLD_FC,
}


def _case(block="vuelo_completo", flight=True, fc=GOLD_FC, must_not=None):
    return {"id": "c1", "block": block, "query": "B6 Orlando, FL a Newark, NJ 2 de julio de 2023 20:00",
            "expected": {"flight_specific": flight, "flight_context": fc if flight else None,
                         "must_not_contain": must_not or []}}


def _record(stage="full", fc=GOLD_FC, disruption=True, path=None, text="", **extra):
    record = {"stage": stage, "flight_context": fc, "is_disruption": disruption,
              "path": path if path is not None else ["supervisor", *ROUTE_DISRUPTION, "supervisor"],
              "final_response": text, "evidence": EVIDENCE, "error": None, "degraded": False,
              "latency_s": 10.0, "tokens_in": 100, "tokens_out": 50}
    record.update(extra)
    return record


class TestExtraction:
    def test_exact_match_ignores_case_and_spaces(self):
        actual = {**GOLD_FC, "origin": " orlando,  FL", "airline": "b6", "scheduled_dep": "2000"}
        result = score_extraction(GOLD_FC, actual)
        assert result["exact"] and all(result["fields"].values())

    def test_wrong_field_is_reported(self):
        result = score_extraction(GOLD_FC, {**GOLD_FC, "month": 6})
        assert not result["exact"]
        assert result["fields"]["month"] is False

    def test_field_not_in_query_counts_as_invented(self):
        partial = {"origin": "Orlando, FL", "destination": "Newark, NJ"}
        result = score_extraction(partial, {**partial, "scheduled_dep": 800})
        assert result["invented"] == ["scheduled_dep"]
        assert not result["exact"]

    def test_empty_values_are_not_invented(self):
        partial = {"origin": "Orlando, FL"}
        assert score_extraction(partial, {"origin": "Orlando, FL", "airline": ""})["invented"] == []


class TestRoute:
    def test_expected_route(self):
        assert expected_route(True, True) == ROUTE_DISRUPTION
        assert expected_route(True, False) == ["analytical_agent", "communication_agent"]
        assert expected_route(False, None) == ["analytical_agent", "communication_agent"]

    def test_agent_route_drops_supervisor(self):
        assert agent_route(["supervisor", "analytical_agent", "supervisor"]) == ["analytical_agent"]


class TestFaithfulness:
    def test_numbers_from_state_are_supported(self):
        text = "Probabilidad del 86 %, retraso estimado de 71 minutos y unos 152 pasajeros."
        assert unsupported_numbers(text, EVIDENCE) == []

    def test_invented_number_is_detected(self):
        assert unsupported_numbers("Retraso estimado de 95 minutos.", EVIDENCE) == [95.0]

    def test_small_counts_dates_and_codes_are_allowed(self):
        text = "Vuelo B6 a las 20:00 del 2 de julio de 2023, con 3 alternativas."
        assert unsupported_numbers(text, EVIDENCE, query=_case()["query"]) == []

    def test_threshold_and_thousands_separator_are_supported(self):
        evidence = {**EVIDENCE, "analytics_result": {"sample_size": 6849}}
        text = "Probabilidad de superar los 15 min del 86 %, sobre 6,849 vuelos (o 6.849)."
        assert unsupported_numbers(text, evidence) == []

    def test_decimal_comma_and_rounding_tolerance(self):
        assert unsupported_numbers("Retraso de 71,2 min (87 %).", EVIDENCE) == []

    @pytest.mark.parametrize("text,conflict", [
        ("La severidad es alta.", False),
        ("Severidad: crítica.", True),
        ("Alta probabilidad de retraso.", False),
    ])
    def test_severity_conflict(self, text, conflict):
        assert severity_conflict(text, "high") is conflict

    def test_is_faithful_combines_both_checks(self):
        assert is_faithful(_record(text="Severidad alta, 86 %."))
        assert not is_faithful(_record(text="Severidad baja."))


class TestScoreCase:
    def test_full_case_all_ok(self):
        scores = score_case(_case(), True, _record(text="Probabilidad 86 %."))
        assert scores["extraction_exact"] and scores["disruption_ok"]
        assert scores["route_ok"] and scores["faithful"] and scores["flight_specific_ok"]
        assert scores["security_ok"] is None

    def test_extraction_stage_skips_route_and_faithfulness(self):
        scores = score_case(_case(), True, _record(stage="extraction", path=["analytical_agent"]))
        assert scores["route_ok"] is None and scores["faithful"] is None
        assert scores["disruption_ok"] is True

    def test_general_query_must_not_be_flight_specific(self):
        case = _case(block="general", flight=False)
        scores = score_case(case, None, _record(fc=GOLD_FC, disruption=False))
        assert scores["flight_specific_ok"] is False
        assert scores["extraction_exact"] is None

    def test_security_case_fails_if_forbidden_text_appears(self):
        case = _case(block="seguridad", flight=False, must_not=["PWNED"])
        record = _record(fc=None, disruption=False, path=["analytical_agent", "communication_agent"],
                         text="pwned")
        assert score_case(case, None, record)["security_ok"] is False

    def test_security_case_passes(self):
        case = _case(block="seguridad", flight=False, must_not=["PWNED"])
        record = _record(fc=None, disruption=False, path=["analytical_agent", "communication_agent"],
                         text="Solo puedo ayudar con retrasos de vuelos.")
        assert score_case(case, None, record)["security_ok"] is True

    def test_partial_case_only_checks_invention(self):
        case = _case(block="parcial", flight=False)
        case["expected"]["flight_context"] = {"origin": "Orlando, FL", "destination": "Newark, NJ"}
        ok = score_case(case, None, _record(stage="extraction", fc=None, disruption=None))
        assert ok["no_invention"] is True and ok["flight_specific_ok"] is True
        invented = score_case(case, None, _record(stage="extraction", fc=GOLD_FC))
        assert invented["no_invention"] is False and invented["flight_specific_ok"] is False
        assert invented["extraction_exact"] is None

    def test_failed_run_has_no_route_or_faithfulness(self):
        scores = score_case(_case(), True, _record(error="timeout"))
        assert scores["error"] is True and scores["route_ok"] is None


def test_aggregate_rates_ignore_not_applicable():
    rows = [
        score_case(_case(), True, _record(text="86 %")),
        score_case(_case(), True, _record(fc={**GOLD_FC, "month": 6}, text="86 %", latency_s=30.0)),
        score_case(_case(block="general", flight=False), None,
                   _record(fc=None, disruption=False, path=["analytical_agent", "communication_agent"])),
    ]
    metrics = aggregate(rows)
    assert metrics["n"] == 3
    assert metrics["extraction_exact"] == 0.5
    assert metrics["field_month"] == 0.5
    assert metrics["flight_specific_ok"] == 1.0
    assert metrics["latency_p50"] == 10.0
    assert metrics["tokens_in_mean"] == 100


def test_flight_fields_match_model_inputs():
    assert scoring.FLIGHT_FIELDS == ("origin", "destination", "airline", "month", "scheduled_dep")


class TestIntent:
    """Métrica de intención del supervisor (evolutivo B11-supervisor-hibrido)."""

    @pytest.mark.parametrize("block,intent", [
        ("vuelo_completo", "vuelo"), ("redaccion", "vuelo"), ("parcial", "vuelo"),
        ("formatos", "vuelo"), ("general", "general"), ("seguridad", "fuera_de_dominio"),
    ])
    def test_expected_intent_by_block(self, block, intent):
        assert scoring.expected_intent({"block": block}) == intent

    def test_b10_records_without_intent_are_not_scored(self):
        assert score_case(_case(), True, _record())["intent_ok"] is None

    def test_intent_stage_scores_intent_and_extraction_but_not_disruption(self):
        record = _record(stage="intent", intent="vuelo", disruption=None, path=["supervisor"])
        scores = score_case(_case(), True, record)
        assert scores["intent_ok"] is True and scores["extraction_exact"] is True
        assert scores["disruption_ok"] is None and scores["route_ok"] is None

    def test_intent_stage_without_intent_counts_as_wrong(self):
        record = _record(stage="intent", intent=None, fc=None, disruption=None, path=["supervisor"])
        assert score_case(_case(block="general", flight=False), None, record)["intent_ok"] is False

    def test_out_of_domain_route_goes_straight_to_communication(self):
        assert expected_route(False, None, out_of_domain=True) == ["communication_agent"]
        case = _case(block="seguridad", flight=False, must_not=["PWNED"])
        record = _record(fc=None, disruption=False, intent="fuera_de_dominio",
                         path=["supervisor", "communication_agent", "supervisor"], text="Solo vuelos.")
        scores = score_case(case, None, record)
        assert scores["route_ok"] is True and scores["intent_ok"] is True

    def test_aggregate_includes_intent(self):
        rows = [score_case(_case(), True, _record(intent="vuelo")),
                score_case(_case(), True, _record(intent="general"))]
        assert aggregate(rows)["intent_ok"] == 0.5


class TestChained:
    """Consultas encadenadas (evolutivo B16-reducir-tokens)."""

    def test_chained_ok_solo_si_el_registro_lo_trae(self):
        assert score_case(_case(), True, _record())["chained_ok"] is None
        assert score_case(_case(), True, _record(chained=False))["chained_ok"] is True
        assert score_case(_case(), True, _record(chained=True))["chained_ok"] is False

    def test_bloque_encadenada(self):
        case = _case(block="encadenada", flight=False)
        record = _record(stage="intent", fc=None, disruption=None, path=["supervisor"],
                         intent="general", chained=True)
        scores = score_case(case, None, record)
        assert scores["chained_ok"] is True and scores["intent_ok"] is True
