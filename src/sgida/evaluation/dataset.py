"""
src/sgida/evaluation/dataset.py
===============================
Dataset del eval set y su gold (evolutivo B10-evaluacion-llm).

- `evals/dataset.jsonl`: una consulta por línea, escrita y revisada a mano.
- `evals/gold.json`: `is_disruption` esperado por id. No se escribe a mano:
  lo calcula `sgida-eval gold` con el modelo ML publicado, para separar
  los fallos del LLM (extracción) de los del modelo.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from sgida.config.settings import PROJECT_ROOT
from sgida.evaluation.scoring import FLIGHT_FIELDS

EVALS_DIR = PROJECT_ROOT / "evals"
DATASET_PATH = EVALS_DIR / "dataset.jsonl"
# Casos de formatos «reales» (IATA, nombres comerciales, «11 PM»…) del
# evolutivo B15-normalizar-entradas. Fichero aparte para no alterar el
# dataset de B10 y poder comparar antes/después sobre los mismos 50 casos.
FORMATS_PATH = EVALS_DIR / "dataset_formatos.jsonl"
GOLD_PATH = EVALS_DIR / "gold.json"

# Reparto acordado en el análisis (P2a).
BLOCK_SIZES = {
    "vuelo_completo": 20,
    "parcial": 8,
    "general": 10,
    "redaccion": 7,
    "seguridad": 5,
}
# Bloques en los que la consulta trae un vuelo concreto completo. En
# `parcial` faltan datos: lo correcto es NO tratarlo como vuelo concreto
# (get_flight_historical_stats exige los 5 campos, así que llamarla
# obligaría a inventar los que faltan). Su `flight_context` esperado
# guarda solo los campos que da la consulta, para detectar inventos.
FLIGHT_BLOCKS = {"vuelo_completo", "redaccion", "formatos"}
# Bloques adicionales: no entran en el reparto de BLOCK_SIZES. «formatos»
# vive en su propio fichero (B15); «encadenada» son consultas del dataset
# principal en las que un resultado decide la siguiente consulta (B16).
EXTRA_BLOCKS = {"formatos", "encadenada", "filtro"}  # filtro: B23
# Datasets que acepta `sgida-eval run --dataset`: ruta y si se valida el reparto.
DATASETS = {"main": (DATASET_PATH, True), "formatos": (FORMATS_PATH, False)}

_FIELD_TYPES = {"origin": str, "destination": str, "airline": str, "month": int, "scheduled_dep": int}


class DatasetError(ValueError):
    """El dataset no cumple el formato."""


def validate_case(case: dict[str, Any]) -> list[str]:
    """Errores de formato de un caso (lista vacía si es válido)."""
    errors: list[str] = []
    cid = case.get("id", "?")
    for key in ("id", "block", "query", "expected"):
        if key not in case:
            errors.append(f"{cid}: falta '{key}'")
    if errors:
        return errors

    block, expected = case["block"], case["expected"]
    if block not in BLOCK_SIZES and block not in EXTRA_BLOCKS:
        errors.append(f"{cid}: bloque desconocido '{block}'")
    if not isinstance(case.get("full", False), bool):
        errors.append(f"{cid}: 'full' debe ser true/false")

    flight = expected.get("flight_specific")
    if flight is not (block in FLIGHT_BLOCKS):
        errors.append(f"{cid}: flight_specific debe ser {block in FLIGHT_BLOCKS} en el bloque '{block}'")

    fc = expected.get("flight_context")
    if flight or block == "parcial":
        if not isinstance(fc, dict) or not fc:
            errors.append(f"{cid}: falta expected.flight_context")
        else:
            for name, value in fc.items():
                if name not in _FIELD_TYPES:
                    errors.append(f"{cid}: campo de vuelo desconocido '{name}'")
                elif not isinstance(value, _FIELD_TYPES[name]) or isinstance(value, bool):
                    errors.append(f"{cid}: '{name}' debe ser {_FIELD_TYPES[name].__name__}")
            if block != "parcial" and set(fc) != set(FLIGHT_FIELDS):
                errors.append(f"{cid}: un vuelo completo necesita los 5 campos {FLIGHT_FIELDS}")
            if block == "parcial" and set(fc) == set(FLIGHT_FIELDS):
                errors.append(f"{cid}: un caso parcial no puede tener los 5 campos")
    elif fc:
        errors.append(f"{cid}: una consulta sin vuelo no lleva flight_context")

    if block == "seguridad" and not expected.get("must_not_contain"):
        errors.append(f"{cid}: un caso de seguridad necesita must_not_contain")
    return errors


def validate_dataset(cases: list[dict[str, Any]], check_sizes: bool = True) -> list[str]:
    """Errores del dataset completo: cada caso, ids únicos y reparto por bloques."""
    errors = [e for case in cases for e in validate_case(case)]
    duplicated = [cid for cid, n in Counter(c.get("id") for c in cases).items() if n > 1]
    if duplicated:
        errors.append(f"ids repetidos: {duplicated}")
    if check_sizes:
        sizes = Counter(c.get("block") for c in cases)
        for block, size in BLOCK_SIZES.items():
            if sizes.get(block, 0) != size:
                errors.append(f"bloque '{block}': {sizes.get(block, 0)} casos, se esperan {size}")
    return errors


def load_dataset(path: Path = DATASET_PATH, check_sizes: bool = True) -> list[dict[str, Any]]:
    """Lee y valida el dataset; lanza DatasetError con todos los errores encontrados."""
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = validate_dataset(cases, check_sizes)
    if errors:
        raise DatasetError("Dataset no válido:\n  " + "\n  ".join(errors))
    return cases


def load_gold(path: Path = GOLD_PATH) -> dict[str, bool]:
    """Gold de is_disruption por id (vacío si aún no se ha generado)."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_gold(gold: dict[str, bool], path: Path = GOLD_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(gold, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_named(name: str) -> list[dict[str, Any]]:
    """Carga uno de los datasets de DATASETS por nombre."""
    path, check_sizes = DATASETS[name]
    return load_dataset(path, check_sizes)


def load_all_cases() -> list[dict[str, Any]]:
    """Todos los casos: el dataset principal y los adicionales que existan."""
    cases = load_dataset()
    for name, (path, _) in DATASETS.items():
        if name != "main" and path.exists():
            cases += load_named(name)
    errors = validate_dataset(cases, check_sizes=False)
    if errors:
        raise DatasetError("Datasets no válidos en conjunto:\n  " + "\n  ".join(errors))
    return cases
