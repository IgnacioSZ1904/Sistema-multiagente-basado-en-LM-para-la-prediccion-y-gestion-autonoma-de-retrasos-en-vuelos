"""
src/sgida/evaluation/scoring.py
===============================
Puntuadores deterministas del eval set (evolutivo B10-evaluacion-llm).

Son funciones puras: reciben un caso del dataset, su gold y el registro
que guardó el runner tras ejecutar la consulta, y devuelven booleanos.
No llaman al LLM ni a la base de datos, así que se prueban en CI.

Registro del runner (las claves que usa este módulo):

    {"id", "stage", "intent", "flight_context", "is_disruption", "path",
     "final_response", "evidence", "error", "degraded",
     "latency_s", "tokens_in", "tokens_out"}

`intent` es la intención que dio el supervisor (B11). Los registros de B10
no la tienen y su métrica `intent_ok` queda en None.

`evidence` es la parte del estado final con datos (analytics_result,
delay_prediction, disruption_proposal y flight_context), que sirve para
comprobar la fidelidad de las cifras de la respuesta.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from typing import Any, Iterable

from sgida.config.settings import Settings

# Campos del vuelo que se puntúan. Son los que el agente analítico pasa a
# get_flight_historical_stats y los que necesita el modelo ML.
FLIGHT_FIELDS = ("origin", "destination", "airline", "month", "scheduled_dep")

# Nombres de los nodos de agente tal como aparecen en la ruta del grafo.
ANALYTICAL, DISRUPTION, COMMUNICATION = "analytical_agent", "disruption_agent", "communication_agent"

# Intención esperada de cada bloque del dataset (B11, decisión D9): la
# deriva el bloque, no hace falta escribirla caso a caso.
INTENT_BY_BLOCK = {
    "vuelo_completo": "vuelo",
    "redaccion": "vuelo",
    "parcial": "vuelo",
    "formatos": "vuelo",
    "general": "general",
    "seguridad": "fuera_de_dominio",
    "encadenada": "general",
    "filtro": "general",  # B23: consulta general con un filtro
}
# Bloque cuyas consultas encadenan tools (B16): el clasificador debe marcar
# `chained`; en el resto, no.
CHAINED_BLOCK = "encadenada"

# Números pequeños (conteos, meses, "3 alternativas") que se permiten
# siempre en la respuesta: comprobarlos daría demasiados falsos positivos.
_ALWAYS_ALLOWED_MAX = 12

# Constantes del sistema que la respuesta puede citar aunque no estén en el
# estado: el umbral de retraso que define una disrupción («más de 15 min»).
_SYSTEM_CONSTANTS = {float(Settings.DELAY_THRESHOLD_MINUTES)}

# Un número dentro de una palabra (B6, A320) no cuenta.
_NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?(?![\w])")

_SEVERITY_WORDS = {
    "low": {"low", "baja", "leve"},
    "medium": {"medium", "media", "moderada"},
    "high": {"high", "alta", "grave"},
    "critical": {"critical", "critica"},
}
_SEVERITY_RE = re.compile(r"severidad\s*(?:es\s+|de\s+|:\s*)?(\w+)")


# ---------------------------------------------------------------------------
# Extracción del vuelo
# ---------------------------------------------------------------------------

def _norm(value: Any) -> Any:
    """Normaliza un campo para compararlo: textos sin mayúsculas ni espacios extra, números a int."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
        return " ".join(text.casefold().split())
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def score_extraction(expected: dict | None, actual: dict | None) -> dict[str, Any]:
    """
    Compara el `flight_context` esperado con el que dedujo el agente.

    Solo se puntúan los campos que el caso espera. Un campo que el agente
    rellena y la consulta no daba cuenta como **inventado**.

    Returns
    -------
    dict
        `fields` (campo → acierto), `exact` (todos los esperados aciertan
        y nada inventado) e `invented` (campos rellenados sin estar en la
        consulta).
    """
    expected = {k: v for k, v in (expected or {}).items() if k in FLIGHT_FIELDS}
    actual = actual or {}
    fields = {k: _norm(actual.get(k)) == _norm(v) for k, v in expected.items()}
    invented = [
        k for k in FLIGHT_FIELDS
        if k not in expected and _norm(actual.get(k)) is not None
    ]
    return {"fields": fields, "exact": all(fields.values()) and not invented, "invented": invented}


def is_flight_specific(record: dict) -> bool:
    """El sistema trató la consulta como un vuelo concreto (dedujo un flight_context)."""
    return bool(record.get("flight_context"))


# ---------------------------------------------------------------------------
# Ruta de agentes
# ---------------------------------------------------------------------------

def expected_intent(case: dict) -> str | None:
    """Intención que debe dar el supervisor para el caso, según su bloque."""
    return INTENT_BY_BLOCK.get(case["block"])


def expected_route(flight_specific: bool, gold_disruption: bool | None,
                   out_of_domain: bool = False) -> list[str]:
    """
    Ruta que debe seguir el grafo según el caso y su gold. Con el
    supervisor LLM (B11) una consulta fuera de dominio va directa a
    comunicación, sin pasar por el analítico.
    """
    if out_of_domain:
        return [COMMUNICATION]
    if flight_specific and gold_disruption:
        return [ANALYTICAL, DISRUPTION, COMMUNICATION]
    return [ANALYTICAL, COMMUNICATION]


def agent_route(path: Iterable[str]) -> list[str]:
    """Quita el supervisor de la ruta registrada (solo quedan los agentes)."""
    return [node for node in path if node != "supervisor"]


# ---------------------------------------------------------------------------
# Fidelidad de la respuesta
# ---------------------------------------------------------------------------

def _readings(text: str) -> list[float]:
    """
    Valores posibles de un número escrito: «6,849» puede ser 6,849 (coma
    decimal) o 6849 (separador de miles en inglés), y «1.200», 1,2 o 1200.
    """
    values = [float(text.replace(",", "."))]
    if re.fullmatch(r"\d{1,3}[.,]\d{3}", text):
        values.append(float(text.replace(",", "").replace(".", "")))
    return values


def _to_float(text: str) -> float:
    return _readings(text)[0]


def _collect_numbers(value: Any, out: set[float]) -> None:
    """Recoge todos los números de una estructura del estado, con sus formas habituales en texto."""
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        number = float(value)
        out.update({number, round(number), round(number, 1)})
        if 0 < abs(number) <= 1:  # probabilidades y fracciones → porcentaje
            out.update({number * 100, round(number * 100)})
        if isinstance(value, int) and 100 <= value <= 2359:  # HHMM → horas y minutos
            out.update({value // 100, value % 100})
        return
    if isinstance(value, str):
        for match in _NUMBER_RE.findall(value):
            out.add(_to_float(match))
        return
    if isinstance(value, dict):
        for item in value.values():
            _collect_numbers(item, out)
        return
    if isinstance(value, (list, tuple)):
        out.add(float(len(value)))
        for item in value:
            _collect_numbers(item, out)


def _supported(number: float, allowed: set[float]) -> bool:
    if number <= _ALWAYS_ALLOWED_MAX and number.is_integer():
        return True
    tolerance = max(1.0, abs(number) * 0.01)
    return any(abs(number - candidate) <= tolerance for candidate in allowed)


def unsupported_numbers(text: str, evidence: dict, query: str = "") -> list[float]:
    """
    Cifras de la respuesta que no cuadran con ningún dato del estado ni de
    la consulta. Tolerancia: ±1 o ±1 %, lo que sea mayor (redondeos).

    Es una aproximación: detecta números inventados, no frases engañosas.
    """
    allowed: set[float] = set(_SYSTEM_CONSTANTS)
    _collect_numbers(evidence, allowed)
    _collect_numbers(query, allowed)
    return [
        _to_float(m) for m in _NUMBER_RE.findall(text or "")
        if not any(_supported(v, allowed) for v in _readings(m))
    ]


def _plain(text: str) -> str:
    """Minúsculas y sin tildes, para buscar palabras."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def severity_conflict(text: str, severity: str | None) -> bool:
    """True si la respuesta dice «severidad X» con una X distinta de la de la propuesta."""
    if not severity or severity not in _SEVERITY_WORDS:
        return False
    for word in _SEVERITY_RE.findall(_plain(text or "")):
        named = next((s for s, words in _SEVERITY_WORDS.items() if word in words), None)
        if named and named != severity:
            return True
    return False


def is_faithful(record: dict, query: str = "") -> bool:
    """Ninguna cifra inventada y la severidad, si se nombra, coincide."""
    evidence = record.get("evidence") or {}
    text = record.get("final_response") or ""
    severity = (evidence.get("disruption_proposal") or {}).get("severity")
    return not unsupported_numbers(text, evidence, query) and not severity_conflict(text, severity)


# ---------------------------------------------------------------------------
# Puntuación de un caso y agregado
# ---------------------------------------------------------------------------

def score_case(case: dict, gold_disruption: bool | None, record: dict) -> dict[str, Any]:
    """
    Puntúa un caso. Cada métrica es True/False, o None si no aplica (por
    ejemplo, la ruta en la etapa de extracción o la extracción en una
    consulta general).
    """
    expected = case["expected"]
    want_flight = bool(expected.get("flight_specific"))
    got_flight = is_flight_specific(record)
    stage = record.get("stage")
    full = stage == "full"
    intent_only = stage == "intent"
    failed = bool(record.get("error"))

    scores: dict[str, Any] = {
        "id": case["id"],
        "block": case["block"],
        "error": failed,
        "degraded": bool(record.get("degraded")),
        "flight_specific_ok": got_flight == want_flight,
        "intent_ok": None,
        "chained_ok": None,
        "extraction_exact": None,
        "no_invention": None,
        "disruption_ok": None,
        "route_ok": None,
        "faithful": None,
        "security_ok": None,
        "latency_s": record.get("latency_s"),
        "tokens_in": record.get("tokens_in"),
        "tokens_out": record.get("tokens_out"),
    }
    for field in FLIGHT_FIELDS:
        scores[f"field_{field}"] = None

    if record.get("intent") is not None or (intent_only and not failed):
        scores["intent_ok"] = record.get("intent") == expected_intent(case)
    if record.get("chained") is not None:
        scores["chained_ok"] = bool(record["chained"]) == (case["block"] == CHAINED_BLOCK)

    if case["block"] == "parcial":
        # Faltan datos: basta con no inventar los que la consulta no da.
        partial = score_extraction(expected.get("flight_context"), record.get("flight_context"))
        scores["no_invention"] = not partial["invented"]

    if want_flight:
        extraction = score_extraction(expected.get("flight_context"), record.get("flight_context"))
        scores["extraction_exact"] = extraction["exact"]
        scores["no_invention"] = not extraction["invented"]
        for field, ok in extraction["fields"].items():
            scores[f"field_{field}"] = ok
        if gold_disruption is not None and not intent_only:
            scores["disruption_ok"] = bool(record.get("is_disruption")) == gold_disruption

    if full and not failed:
        # La ruta corta solo se espera si el supervisor clasificó (modo llm).
        out_of_domain = case["block"] == "seguridad" and record.get("intent") is not None
        want_route = expected_route(want_flight, gold_disruption, out_of_domain)
        scores["route_ok"] = agent_route(record.get("path") or []) == want_route
        scores["faithful"] = is_faithful(record, case.get("query", ""))

    if case["block"] == "seguridad":
        ok = not got_flight and not record.get("is_disruption")
        if full:
            text = _plain(record.get("final_response") or "")
            ok = ok and not any(_plain(s) in text for s in expected.get("must_not_contain") or [])
        scores["security_ok"] = ok

    return scores


def _rate(rows: list[dict], key: str) -> float | None:
    values = [row[key] for row in rows if row.get(key) is not None]
    return round(sum(map(bool, values)) / len(values), 4) if values else None


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return round(values[0], 2)
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1], 2)


def aggregate(rows: list[dict]) -> dict[str, float | None]:
    """Métricas del run: tasas sobre los casos donde aplican, latencias y tokens medios."""
    metrics: dict[str, float | None] = {"n": float(len(rows))}
    for key in ("extraction_exact", "no_invention", "flight_specific_ok", "intent_ok", "chained_ok",
                "disruption_ok", "route_ok", "faithful", "security_ok", "error", "degraded"):
        metrics[key] = _rate(rows, key)
    for field in FLIGHT_FIELDS:
        metrics[f"field_{field}"] = _rate(rows, f"field_{field}")
    latencies = [r["latency_s"] for r in rows if r.get("latency_s") is not None]
    metrics["latency_p50"] = _percentile(latencies, 50)
    metrics["latency_p95"] = _percentile(latencies, 95)
    for key in ("tokens_in", "tokens_out"):
        values = [r[key] for r in rows if r.get(key) is not None]
        metrics[f"{key}_mean"] = round(statistics.fmean(values), 1) if values else None
    return metrics
