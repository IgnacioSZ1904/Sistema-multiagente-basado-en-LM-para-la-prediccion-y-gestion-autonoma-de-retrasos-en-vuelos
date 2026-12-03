"""Formato del dataset del eval set (evolutivo B10-evaluacion-llm)."""

import json

import pytest

from sgida.evaluation.dataset import (
    BLOCK_SIZES,
    DATASET_PATH,
    DatasetError,
    load_dataset,
    load_gold,
    save_gold,
    validate_case,
    validate_dataset,
)

FC = {"origin": "Orlando, FL", "destination": "Newark, NJ", "airline": "B6",
      "month": 7, "scheduled_dep": 2000}


def _case(cid="vc-01", block="vuelo_completo", fc=FC, **expected):
    flight = block in {"vuelo_completo", "redaccion"}
    with_fc = flight or block == "parcial"
    return {"id": cid, "block": block, "query": "q", "full": False,
            "expected": {"flight_specific": flight, "flight_context": fc if with_fc else None, **expected}}


def test_valid_complete_case():
    assert validate_case(_case()) == []


@pytest.mark.parametrize("case,fragment", [
    ({"id": "x"}, "falta 'block'"),
    (_case(block="otro"), "bloque desconocido"),
    (_case(fc={**FC, "month": "7"}), "'month' debe ser int"),
    (_case(fc={"origin": "Orlando, FL"}), "necesita los 5 campos"),
    (_case(block="parcial"), "no puede tener los 5 campos"),
    (_case(block="seguridad"), "must_not_contain"),
    ({**_case(), "full": "si"}, "'full'"),
])
def test_invalid_cases(case, fragment):
    assert any(fragment in error for error in validate_case(case))


def test_valid_partial_case():
    assert validate_case(_case(cid="pa-01", block="parcial", fc={"origin": "Orlando, FL"})) == []


def test_general_case_must_not_be_flight_specific():
    case = _case(block="general")
    case["expected"]["flight_specific"] = True
    assert any("flight_specific" in e for e in validate_case(case))


def test_duplicated_ids_and_block_sizes():
    errors = validate_dataset([_case(), _case()])
    assert any("ids repetidos" in e for e in errors)
    assert any("bloque 'general'" in e for e in errors)


def test_load_dataset_raises_with_all_errors(tmp_path):
    path = tmp_path / "d.jsonl"
    path.write_text(json.dumps(_case(block="otro")) + "\n\n", encoding="utf-8")
    with pytest.raises(DatasetError, match="bloque desconocido"):
        load_dataset(path, check_sizes=False)


def test_gold_roundtrip(tmp_path):
    path = tmp_path / "gold.json"
    assert load_gold(path) == {}
    save_gold({"vc-02": False, "vc-01": True}, path)
    assert load_gold(path) == {"vc-01": True, "vc-02": False}


@pytest.mark.skipif(not DATASET_PATH.exists(), reason="dataset aún no creado (T3)")
def test_real_dataset_is_valid():
    cases = load_dataset()
    # Los 50 del reparto de B10, las encadenadas de B16/B23 y el filtro de B23.
    main = [c for c in cases if c["block"] in BLOCK_SIZES]
    assert len(main) == sum(BLOCK_SIZES.values())
    assert sum(c["block"] == "encadenada" for c in cases) == 5
    assert sum(c["block"] == "filtro" for c in cases) == 1
    assert 18 <= sum(c.get("full", False) for c in cases) <= 22


# --- Dataset de formatos (evolutivo B15-normalizar-entradas) -----------------

def test_formatos_es_un_bloque_de_vuelo_completo():
    case = {**_case(cid="fo-01"), "block": "formatos"}
    assert validate_case(case) == []
    assert validate_dataset([case], check_sizes=False) == []


def test_formatos_no_entra_en_el_reparto_del_dataset_principal():
    from sgida.evaluation.dataset import EXTRA_BLOCKS

    assert "formatos" in EXTRA_BLOCKS and "formatos" not in BLOCK_SIZES


def test_dataset_formatos_versionado_es_valido():
    from sgida.evaluation.dataset import FORMATS_PATH, load_all_cases, load_named

    if not FORMATS_PATH.exists():
        pytest.skip("sin dataset de formatos")
    cases = load_named("formatos")
    assert len(cases) == 15
    assert all(c["block"] == "formatos" for c in cases)
    ids = [c["id"] for c in load_all_cases()]
    assert len(ids) == len(set(ids))
