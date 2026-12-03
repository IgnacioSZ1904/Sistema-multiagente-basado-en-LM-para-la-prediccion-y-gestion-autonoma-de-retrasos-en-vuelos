"""
src/sgida/tools/normalization.py
================================
Normalización y validación de los argumentos que el LLM pasa a las tools
de vuelo (evolutivo B15-normalizar-entradas).

El LLM entiende «Southwest», «DFW» o «13:00»; la BD necesita «WN»,
«Dallas/Fort Worth, TX» y 1300. Estas funciones traducen lo primero a lo
segundo de forma determinista. Cuando un valor no se puede resolver sin
adivinar (no existe, o encaja con varias opciones) lanzan
`NormalizationError` con sugerencias, que el agente devuelve al LLM para
que corrija el argumento (decisión P2A). Nunca eligen por su cuenta entre
varias opciones.

Las funciones son puras: los catálogos se pueden inyectar (tests) y, si
no, se leen de `sgida.tools.catalog`.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from sgida.tools import catalog


class NormalizationError(ValueError):
    """Argumento de tool que no se puede normalizar sin adivinar."""

    def __init__(self, field: str, value: Any, reason: str, suggestions: Iterable[str] = ()):
        self.field = field
        self.value = value
        self.reason = reason
        self.suggestions = list(suggestions)
        msg = f"{field}={value!r}: {reason}"
        if self.suggestions:
            msg += " Opciones válidas: " + "; ".join(self.suggestions) + "."
        super().__init__(msg)


def _key(text: str) -> str:
    """Clave de comparación: sin tildes, minúsculas, sin comas y espacios simples."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace(",", " ")
    text = re.sub(r"\s*/\s*", "/", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Aerolínea
# ---------------------------------------------------------------------------

def normalize_airline(value: Any, valid: Iterable[str] | None = None) -> str:
    """
    Devuelve el código de aerolínea de la BD (`Marketing_Airline_Network`).

    Acepta el código («wn»), el nombre comercial («Southwest Airlines») o
    un alias erróneo inequívoco («SW»). Rechaza lo demás con sugerencias.
    """
    valid_codes = frozenset(valid) if valid is not None else catalog.valid_airlines()
    options = [f"{c} ({catalog.AIRLINE_DISPLAY_NAMES.get(c, c)})" for c in sorted(valid_codes)]

    if not isinstance(value, str) or not value.strip():
        raise NormalizationError("airline", value, "falta la aerolínea.", options)

    raw = value.strip()
    code = raw.upper()
    if code in valid_codes:
        return code
    if code in catalog.AIRLINE_WRONG_CODES and catalog.AIRLINE_WRONG_CODES[code] in valid_codes:
        return catalog.AIRLINE_WRONG_CODES[code]

    key = _key(raw).replace(".", "")
    for suffix in (" inc", " co", " corp"):
        if key.endswith(suffix):
            key = key[: -len(suffix)].strip()
    alias = catalog.AIRLINE_ALIASES.get(key)
    if alias and alias in valid_codes:
        return alias

    close = difflib.get_close_matches(key, catalog.AIRLINE_ALIASES, n=1, cutoff=0.75)
    hint = ""
    if close and catalog.AIRLINE_ALIASES[close[0]] in valid_codes:
        c = catalog.AIRLINE_ALIASES[close[0]]
        hint = f" ¿Quisiste decir {c} ({catalog.AIRLINE_DISPLAY_NAMES.get(c, c)})?"
    raise NormalizationError(
        "airline", value, f"no es un código ni un nombre de aerolínea del dataset.{hint}", options
    )


# ---------------------------------------------------------------------------
# Ciudad (origen / destino)
# ---------------------------------------------------------------------------

def normalize_city(
    value: Any,
    field: str = "origin",
    cities: Iterable[str] | None = None,
    iata: Mapping[str, str] | None = None,
) -> str:
    """
    Devuelve la ciudad en el formato de la BD («Dallas/Fort Worth, TX»).

    Orden de búsqueda:
      1. Coincidencia exacta (sin distinguir mayúsculas, tildes ni comas).
      2. Código IATA de 3 letras («DFW»).
      3. Nombre sin estado («Fort Lauderdale»), comparando con cada parte
         del nombre antes de la coma (también las separadas por «/»).
    Si hay varias coincidencias («Dallas») o ninguna, lanza
    `NormalizationError` con las opciones; nunca elige una.
    """
    city_list = tuple(cities) if cities is not None else catalog.valid_cities()
    iata_map = iata if iata is not None else catalog.iata_to_city()

    if not isinstance(value, str) or not value.strip():
        raise NormalizationError(field, value, "falta la ciudad.")

    raw = value.strip()
    key = _key(raw)
    by_key = {_key(c): c for c in city_list}

    # 1. Exacta
    if key in by_key:
        return by_key[key]

    # 2. IATA
    if re.fullmatch(r"[A-Za-z]{3}", raw):
        city = iata_map.get(raw.upper())
        if city and _key(city) in by_key:
            return by_key[_key(city)]
        if city:
            raise NormalizationError(field, value, f"el aeropuerto {raw.upper()} ({city}) no está en el dataset.")

    # 3. Nombre sin estado
    matches = [
        c for c in city_list
        if key in {_key(part) for part in c.split(",")[0].split("/")}
        or key == _key(c.split(",")[0])
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise NormalizationError(field, value, "es ambigua; elige una ciudad exacta.", sorted(matches))

    close = difflib.get_close_matches(key, list(by_key), n=3, cutoff=0.75)
    raise NormalizationError(
        field, value,
        "no es una ciudad del dataset (formato «Ciudad, ST» o código IATA).",
        [by_key[k] for k in close],
    )


# ---------------------------------------------------------------------------
# Mes
# ---------------------------------------------------------------------------

_MONTHS: dict[str, int] = {}
for _n, _names in enumerate(
    [
        ("enero", "ene", "january", "jan"),
        ("febrero", "feb", "february"),
        ("marzo", "mar", "march"),
        ("abril", "abr", "april", "apr"),
        ("mayo", "may"),
        ("junio", "jun", "june"),
        ("julio", "jul", "july"),
        ("agosto", "ago", "august", "aug"),
        ("septiembre", "setiembre", "sep", "sept", "september"),
        ("octubre", "oct", "october"),
        ("noviembre", "nov", "november"),
        ("diciembre", "dic", "december", "dec"),
    ],
    start=1,
):
    for _name in _names:
        _MONTHS[_name] = _n

MONTH_NAMES: frozenset[str] = frozenset(_MONTHS)


def parse_month(value: Any) -> int:
    """Devuelve el mes (1-12). Acepta 7, "07", "julio", "July", "jul"."""
    if isinstance(value, bool):
        raise NormalizationError("month", value, "debe ser un mes entre 1 y 12.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str):
        text = _key(value).rstrip(".")
        if text.isdigit():
            value = int(text)
        elif text in _MONTHS:
            return _MONTHS[text]
    if isinstance(value, int) and 1 <= value <= 12:
        return value
    raise NormalizationError(
        "month", value, "debe ser un mes entre 1 y 12; si la consulta no lo da, omítelo."
    )


# ---------------------------------------------------------------------------
# Hora de salida
# ---------------------------------------------------------------------------

_AMPM = r"(a\.?\s?m\.?|p\.?\s?m\.?)"
_DAYPART = r"de la (manana|tarde|noche|madrugada)"


def _apply_ampm(hour: int, marker: str) -> int:
    marker = marker.replace(".", "").replace(" ", "")
    if not 1 <= hour <= 12:
        raise ValueError
    if marker == "am":
        return 0 if hour == 12 else hour
    return 12 if hour == 12 else hour + 12


def _apply_daypart(hour: int, part: str) -> int:
    if hour > 12:
        return hour
    if part == "tarde":
        return hour if hour == 12 else hour + 12
    if part == "noche":
        if hour == 12:
            return 0
        return hour + 12 if hour >= 6 else hour
    return hour  # mañana / madrugada


def parse_time(value: Any) -> int:
    """
    Devuelve la hora en formato HHMM de la BD (13:00 → 1300).

    Acepta "13:00", "13.00", "13h", "1300", "0705", "1:30 PM", "11 PM",
    "6 de la tarde", "a las 7", "mediodía", y enteros: 0-23 se leen como
    hora en punto (los LLM escriben 5 por las 05:00); 24-2359 como HHMM.
    """
    error = NormalizationError(
        "scheduled_dep", value,
        "hora no válida; usa el formato \"HH:MM\" (p. ej. \"13:00\"); si la consulta no la da, omítela.",
    )
    if isinstance(value, bool):
        raise error
    if isinstance(value, float) and value.is_integer():
        value = int(value)

    hour: int
    minute = 0
    try:
        if isinstance(value, int):
            if 0 <= value <= 23:
                hour = value
            else:
                hour, minute = divmod(value, 100)
        elif isinstance(value, str):
            text = _key(value)
            text = re.sub(r"^(a )?las? ", "", text).replace("hrs", "h").strip()
            if text in ("mediodia", "12 del mediodia"):
                return 1200
            if text == "medianoche":
                return 0
            if m := re.fullmatch(rf"(\d{{1,2}})(?:[:.h](\d{{2}}))?\s*{_AMPM}", text):
                hour = _apply_ampm(int(m.group(1)), m.group(3))
                minute = int(m.group(2) or 0)
            elif m := re.fullmatch(rf"(\d{{1,2}})(?:[:.h](\d{{2}}))?\s*(?:h\s*)?{_DAYPART}", text):
                hour = _apply_daypart(int(m.group(1)), m.group(3))
                minute = int(m.group(2) or 0)
            elif m := re.fullmatch(r"(\d{1,2})[:.h](\d{2})(?:\s*h)?", text):
                hour, minute = int(m.group(1)), int(m.group(2))
            elif m := re.fullmatch(r"(\d{1,2})\s*h?", text):
                hour = int(m.group(1))
            elif m := re.fullmatch(r"(\d{3,4})", text):
                hour, minute = divmod(int(m.group(1)), 100)
            else:
                raise error
        else:
            raise error
    except ValueError:
        raise error from None

    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise error
    return hour * 100 + minute


def format_hhmm(hhmm: int) -> str:
    """1300 → "13:00"."""
    return f"{hhmm // 100:02d}:{hhmm % 100:02d}"


# ---------------------------------------------------------------------------
# Detección de inventos contra el texto de la consulta (P7)
# ---------------------------------------------------------------------------

_MONTH_WORDS = "|".join(sorted((re.escape(m) for m in MONTH_NAMES), key=len, reverse=True))
_MONTH_MENTION = re.compile(
    rf"\b({_MONTH_WORDS})\b"            # julio, jul, July, sept…
    r"|\b\d{1,2}/\d{1,2}(/\d{2,4})?\b"  # 14/03, 3/14/2023
    r"|\b\d{4}-\d{1,2}\b"               # 2023-07
    r"|\bmes \d{1,2}\b|\bmonth \d{1,2}\b"
)
_HOUR_MENTION = re.compile(
    r"\b\d{1,2}[:.]\d{2}\b"                         # 13:00, 8.30
    r"|\b\d{1,2}\s*h(\d{2})?\b"                     # 13h, 13h30
    r"|\b\d{1,2}(:\d{2})?\s*(a\.?\s?m\b|p\.?\s?m\b)"  # 11 PM, 8:00 a.m.
    r"|\ba las \d{1,2}\b|\bat \d{1,2}\b"
    r"|\bde la (manana|tarde|noche|madrugada)\b"
    r"|\bmediodia\b|\bmedianoche\b|\bnoon\b|\bmidnight\b"
)


def grounded_in_query(text: str, field: str) -> bool:
    """
    True si el texto menciona algún mes (`field="month"`) o alguna hora
    (`field="scheduled_dep"`).

    Es conservador a propósito: no comprueba que el valor del LLM coincida
    con lo mencionado (eso sería volver a hacer la extracción con reglas),
    solo detecta el caso claro de invento: el LLM da un mes o una hora y
    la consulta no menciona ninguno.
    """
    plain = _key(text or "")
    pattern = _MONTH_MENTION if field == "month" else _HOUR_MENTION
    return bool(pattern.search(plain))


# Abreviaturas que también son palabras corrientes («mar», «may»): solo
# cuentan como mes junto a un número («15 mar», «May 3»).
_AMBIGUOUS_MONTHS = {"mar", "may"}
_MONTH_WORD_RE = re.compile(rf"\b({_MONTH_WORDS})\b")


def months_named(text: str) -> set[int]:
    """
    Meses que la consulta nombra con palabras («abril», «12 ago», «July»).
    Las fechas solo numéricas («3/4») no cuentan: el orden día/mes es ambiguo.
    Lo usa el clasificador de intención (B11) para descartar un mes que no
    coincide con el de la consulta.
    """
    plain = _key(text or "")
    found: set[int] = set()
    for match in _MONTH_WORD_RE.finditer(plain):
        word = match.group(1)
        if word in _AMBIGUOUS_MONTHS:
            around = plain[max(0, match.start() - 4):match.end() + 4]
            if not re.search(r"\d", around):
                continue
        found.add(_MONTHS[word])
    return found


# Consulta encadenada (B23): una segunda parte que se refiere al resultado
# de la primera («… y qué tal va LA PEOR», «… y a qué horas SUS vuelos»,
# «… ¿cómo LE VA en…?»). Red de seguridad del clasificador: si el LLM no la
# marca, el analítico pararía tras el primer turno sin poder responder.
_CHAINED_RE = re.compile(
    r"(\by\b|[?.;,]).*?\b("
    r"la peor|el peor|los peores|las peores|la mejor|el mejor|los mejores|las mejores|"
    r"ese|esa|esos|esas|sus|dich[oa]s?|ell[oa]s?|le va|les va"
    r")\b",
    re.IGNORECASE,
)


def looks_chained(text: str) -> bool:
    """True si la consulta parece encadenada (una parte depende de otra)."""
    return bool(_CHAINED_RE.search(text or ""))


# ---------------------------------------------------------------------------
# Punto de entrada: argumentos de una tool
# ---------------------------------------------------------------------------

def _is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _optional_grounded(args: dict, field: str, query_text: str, notes: list[str]) -> Any:
    """Devuelve el valor si existe y la consulta lo respalda; None si no (y lo anota)."""
    value = args.get(field)
    if _is_empty(value):
        return None
    if query_text and not grounded_in_query(query_text, field):
        notes.append(f"{field}={value!r} descartado: la consulta no menciona ningún "
                     f"{'mes' if field == 'month' else 'horario'}")
        return None
    return value


def _note_change(notes: list[str], field: str, before: Any, after: Any) -> None:
    if before != after:
        notes.append(f"{field} {before!r} → {after!r}")


def normalize_tool_args(
    tool_name: str, args: dict[str, Any], query_text: str = ""
) -> tuple[dict[str, Any], list[str]]:
    """
    Normaliza y valida los argumentos de una tool de vuelo o los filtros
    de una tool exploratoria (B23).

    Returns
    -------
    (args_normalizados, notas)
        `notas` describe cada corrección («origin 'DFW' → 'Dallas/Fort
        Worth, TX'») para el log. Las tools sin datos de vuelo se devuelven
        sin cambios.

    Raises
    ------
    NormalizationError
        Si algún argumento no se puede resolver sin adivinar.
    """
    notes: list[str] = []

    if tool_name == "get_flight_historical_stats":
        out = {
            "airline": normalize_airline(args.get("airline")),
            "origin": normalize_city(args.get("origin"), "origin"),
            "destination": normalize_city(args.get("destination"), "destination"),
        }
        for field in ("airline", "origin", "destination"):
            _note_change(notes, field, args.get(field), out[field])

        month = _optional_grounded(args, "month", query_text, notes)
        if month is not None:
            out["month"] = parse_month(month)
            _note_change(notes, "month", month, out["month"])

        dep = _optional_grounded(args, "scheduled_dep", query_text, notes)
        if dep is not None:
            out["scheduled_dep"] = format_hhmm(parse_time(dep))
            _note_change(notes, "scheduled_dep", dep, out["scheduled_dep"])
        return out, notes

    if tool_name == "get_cascade_risk_context":
        out = {"origin": normalize_city(args.get("origin"), "origin")}
        _note_change(notes, "origin", args.get("origin"), out["origin"])

        month = _optional_grounded(args, "month", query_text, notes)
        if month is None:
            raise NormalizationError(
                "month", args.get("month"),
                "esta tool necesita el mes y la consulta no lo indica; no lo inventes.",
            )
        out["month"] = parse_month(month)

        dep_hour = args.get("dep_hour")
        if isinstance(dep_hour, str) and not dep_hour.strip().isdigit():
            dep_hour = parse_time(dep_hour) // 100
        try:
            dep_hour = int(dep_hour)
        except (TypeError, ValueError):
            raise NormalizationError("dep_hour", args.get("dep_hour"), "debe ser una hora entre 0 y 23.") from None
        if not 0 <= dep_hour <= 23:
            raise NormalizationError("dep_hour", args.get("dep_hour"), "debe ser una hora entre 0 y 23.")
        out["dep_hour"] = dep_hour
        _note_change(notes, "dep_hour", args.get("dep_hour"), dep_hour)

        try:
            out["delay_minutes"] = float(args.get("delay_minutes") or 0.0)
        except (TypeError, ValueError):
            out["delay_minutes"] = 0.0
        return out, notes

    if tool_name in EXPLORATORY_FILTERS:
        return _normalize_filters(tool_name, args, notes), notes

    return dict(args), notes


# Filtros que admite cada tool exploratoria (B23-filtros-tools-exploratorias).
EXPLORATORY_FILTERS: dict[str, tuple[str, ...]] = {
    "get_top_delay_airports": ("airline", "month", "hour"),
    "get_top_delay_airlines": ("origin", "month", "hour"),
    "get_top_delay_routes": ("airline", "origin", "month", "hour"),
    "get_delay_by_month": ("airline", "origin", "hour"),
    "get_delay_by_hour": ("airline", "origin", "month"),
    "get_delay_causes_breakdown": ("airline", "origin", "month", "hour"),
}


def parse_hour(value: Any) -> int:
    """Hora 0-23: acepta 14, "14", "14:00", "2 PM"… (B23)."""
    if isinstance(value, bool):
        raise NormalizationError("hour", value, "debe ser una hora entre 0 y 23.")
    if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
        hour = int(value)
        if 0 <= hour <= 23:
            return hour
        raise NormalizationError("hour", value, "debe ser una hora entre 0 y 23.")
    return parse_time(value) // 100


def _normalize_filters(tool_name: str, args: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """
    Normaliza los filtros de una tool exploratoria (B23). A diferencia de
    la tool de vuelo, no se exige que el valor aparezca en la consulta: en
    una consulta encadenada sale del resultado anterior («la peor
    aerolínea» → B6). Los filtros vacíos o nulos se quitan, porque la tool
    no acepta null.
    """
    out: dict[str, Any] = {}
    if not _is_empty(args.get("limit")):
        out["limit"] = args["limit"]
    parsers = {
        "airline": normalize_airline,
        "origin": lambda v: normalize_city(v, "origin"),
        "month": parse_month,
        "hour": parse_hour,
    }
    for field in EXPLORATORY_FILTERS[tool_name]:
        value = args.get(field)
        if _is_empty(value):
            continue
        out[field] = parsers[field](value)
        _note_change(notes, field, value, out[field])
    unsupported = sorted(k for k in args if k not in out and k != "limit" and not _is_empty(args[k]))
    if unsupported:
        # Error y no aviso: en la prueba manual el LLM pidió
        # get_delay_by_month(month=12) para «B6 en diciembre»; ignorar el
        # filtro devolvía la media de todas las aerolíneas sin que nadie lo
        # notara. Con el error, el LLM corrige en el siguiente turno.
        raise NormalizationError(
            unsupported[0], args[unsupported[0]],
            f"{tool_name} no admite ese filtro; admite: "
            f"{', '.join(EXPLORATORY_FILTERS[tool_name])}.",
        )
    return out
