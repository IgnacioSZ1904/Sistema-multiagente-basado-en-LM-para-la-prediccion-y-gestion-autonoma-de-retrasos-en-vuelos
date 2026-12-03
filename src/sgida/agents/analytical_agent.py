"""
src/sgida/agents/analytical_agent.py
====================================
Agente Analítico de SGIDA.

Responsabilidad: procesar el histórico de vuelos para identificar
patrones de retraso (rutas, aeropuertos, franjas horarias, causas) y,
cuando la consulta trae un vuelo concreto, calcular estadísticas
históricas y una predicción de retraso. La salida es SIEMPRE JSON
estructurado (`AnalyticsResult` / `DelayPrediction`) — este agente
nunca redacta texto en lenguaje natural para el operador; ese JSON es
lo que consumen `disruption_agent` (gestión de la disrupción) y
`communication_agent` (traducción a lenguaje natural).

Diseño en una sola fase con LLM (decisión documentada en la memoria
del TFG):
-------------------------------------------------------------------
Con Ollama como backend local, combinar `bind_tools()` (tool-calling)
y `with_structured_output()` (salida Pydantic) en una sola llamada es
poco fiable. La versión anterior de este agente resolvía esto con dos
llamadas LLM (ReAct + síntesis estructurada). Esa segunda llamada, sin
embargo, era redundante: las tools ya devuelven JSON con el shape
exacto que necesita el estado, así que pedirle al LLM que las
"reescriba" en un schema Pydantic solo añadía latencia y riesgo de que
transcribiera mal los números. Por eso aquí la fase de síntesis se
sustituye por un ENSAMBLAJE DETERMINISTA en código:

  FASE 1 (ReAct manual): el LLM con herramientas vinculadas decide qué
          consultas ejecutar contra DuckDB, en un bucle controlado por
          este código, hasta que deja de solicitar herramientas o se
          alcanza el máximo de turnos.

  FASE 2 (ensamblaje determinista): cada resultado de tool ya es JSON
          válido con el shape del campo de `AnalyticsResult` al que
          corresponde — se mapea `nombre_de_tool -> campo` y se hace
          `json.loads()`, sin ninguna llamada adicional al LLM. Si la
          consulta trajo estadísticas de un vuelo concreto
          (`flight_historical_stats`), se deriva además `delay_prediction`
          con una heurística determinista (umbral de disrupción +
          confianza según tamaño de muestra + causa dominante ya
          calculada por SQL).

Desde B11-supervisor-hibrido, la intención que da el supervisor ajusta
la fase 1:
  - con un `flight_context` completo (ya extraído y normalizado por el
    clasificador), se consulta `get_flight_historical_stats` en código,
    SIN ReAct: no queda nada que decidir;
  - con intención "general", el LLM solo ve las tools exploratorias;
  - en el resto de casos (vuelo parcial, sin intención), todas.

Desde B16-reducir-tokens, si el clasificador dice que la consulta no
encadena consultas, el bucle ReAct termina en cuanto las tools del
primer turno salen bien: el segundo turno solo servía para que el LLM
dijera «ya está» y costaba más que el primero.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from sgida.config.logging_config import get_logger
from sgida.config.llm import get_tool_llm, token_usage, unavailable_reason
from sgida.config.settings import Settings
from sgida.graph.state import AnalyticsResult, DelayPrediction, FlightContext, SGIDAState
from sgida.ml.predictor import DelayPredictor
from sgida.prompts.analytical_prompt import ANALYTICAL_REACT_SYSTEM_PROMPT
from sgida.tools.analytical_tools import ANALYTICAL_TOOLS, CODE_ONLY_TOOLS, EXPLORATORY_TOOLS
from sgida.tools.normalization import (
    EXPLORATORY_FILTERS,
    NormalizationError,
    format_hhmm,
    normalize_tool_args,
    parse_month,
    parse_time,
)

logger = get_logger("analytical_agent")

# Caché del modelo predictivo (`sgida-train`), cargado una sola vez por
# proceso. Ver _get_predictor().
_DELAY_MODEL_CACHE: dict[str, Any] = {}
_DELAY_MODEL_LOCK = threading.Lock()

# Máximo de turnos ReAct (llamadas al LLM) dentro de este agente. Un turno
# puede incluir varias tool_calls en paralelo. Distinto de
# Settings.GRAPH_MAX_ITERATIONS, que limita el grafo completo.
_MAX_REACT_TURNS = 3

# Reintentos por turno ante fallo de la llamada LLM (p. ej. timeout por una
# inferencia puntualmente lenta en CPU). No resuelve un Ollama caído, pero
# evita perder todo el bucle ReAct por una respuesta lenta aislada.
_LLM_INVOKE_MAX_ATTEMPTS = 2
_LLM_INVOKE_BACKOFF_SECONDS = 2.0

# Tools ejecutables: las del LLM y las que solo se llaman en código (B16).
_TOOLS_BY_NAME = {t.name: t for t in ANALYTICAL_TOOLS + CODE_ONLY_TOOLS}

# Mapa determinista tool -> campo de AnalyticsResult que rellena.
_TOOL_NAME_TO_FIELD = {
    "get_top_delay_airports": "top_delay_airports",
    "get_top_delay_airlines": "top_delay_airlines",
    "get_top_delay_routes": "top_delay_routes",
    "get_delay_by_month": "delay_by_month",
    "get_delay_by_hour": "delay_by_hour",
    "get_delay_causes_breakdown": "delay_causes_breakdown",
    "get_flight_historical_stats": "flight_historical_stats",
    "get_cascade_risk_context": "cascade_risk_context",
}


# ---------------------------------------------------------------------------
# Fase 1 — Bucle ReAct manual
# ---------------------------------------------------------------------------

def _invoke_with_retry(llm_with_tools: Any, messages: list, turn: int) -> AIMessage:
    """
    Invoca el LLM con reintento ante fallo (p. ej. timeout). Un único
    reintento con una breve espera basta para cubrir una inferencia
    puntualmente lenta en CPU sin duplicar la latencia en el caso normal.
    """
    last_exc: Exception | None = None

    for attempt in range(1, _LLM_INVOKE_MAX_ATTEMPTS + 1):
        start = time.perf_counter()
        try:
            response = llm_with_tools.invoke(messages)
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - start) * 1000
            last_exc = exc
            logger.error(
                "Llamada LLM (bind_tools, turno %d/%d, intento %d/%d) -> ERROR tras %.0f ms: %s",
                turn + 1, _MAX_REACT_TURNS, attempt, _LLM_INVOKE_MAX_ATTEMPTS, elapsed_ms, exc,
            )
            if attempt < _LLM_INVOKE_MAX_ATTEMPTS:
                time.sleep(_LLM_INVOKE_BACKOFF_SECONDS)
                continue
            raise
        else:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.info(
                "Llamada LLM (bind_tools, turno %d/%d, intento %d/%d) -> OK en %.0f ms%s",
                turn + 1, _MAX_REACT_TURNS, attempt, _LLM_INVOKE_MAX_ATTEMPTS, elapsed_ms,
                token_usage(response),
            )
            return response

    raise last_exc  # pragma: no cover - inalcanzable: el bucle siempre retorna o relanza


def _call_key(tool_call: dict) -> tuple[str, str]:
    """Clave de una tool_call: nombre y argumentos normalizados (orden de claves indiferente)."""
    return tool_call["name"], json.dumps(tool_call["args"], sort_keys=True, default=str)


def _tools_for_intent(intent: str | None, chained: bool | None = None) -> list:
    """
    Tools que ve el LLM según la intención (B11, decisión D5). Una consulta
    encadenada las ve todas aunque sea general (B16): la primera respuesta
    puede llevar a un vuelo o ruta concretos.
    """
    return EXPLORATORY_TOOLS if intent == "general" and not chained else ANALYTICAL_TOOLS


_FLIGHT_FIELDS = ("airline", "origin", "destination", "month", "scheduled_dep")


def _is_complete_flight(flight_context: Any | None) -> bool:
    return bool(flight_context) and all(flight_context.get(f) not in (None, "") for f in _FLIGHT_FIELDS)


def _direct_flight_lookup(flight_context: FlightContext) -> list[tuple[str, dict, str]]:
    """
    Ruta directa de B11 (decisión D3): el vuelo ya viene completo y
    normalizado, así que se consultan sus estadísticas en código, sin LLM.
    Devuelve el mismo formato que `_run_react_loop`.
    """
    args = {
        "airline": flight_context["airline"],
        "origin": flight_context["origin"],
        "destination": flight_context["destination"],
        "month": int(flight_context["month"]),
        "scheduled_dep": format_hhmm(int(flight_context["scheduled_dep"])),
    }
    start = time.perf_counter()
    content = str(_TOOLS_BY_NAME["get_flight_historical_stats"].invoke(args))
    logger.info(
        "Ruta directa (sin ReAct): get_flight_historical_stats(%s) -> OK en %.0f ms",
        args, (time.perf_counter() - start) * 1000,
    )
    return [("get_flight_historical_stats", args, content)]


def _run_react_loop(
    user_query: str,
    flight_context: Any | None,
    tools: list | None = None,
    single_turn: bool = False,
    chained: bool = False,
) -> list[tuple[str, dict, str]]:
    """
    Ejecuta el bucle ReAct manual: el LLM decide qué herramientas llamar,
    este código las ejecuta, hasta que el LLM no solicita más
    herramientas, solo repite llamadas ya ejecutadas o se alcanza
    _MAX_REACT_TURNS.

    Con `single_turn=True` (B16) termina además en cuanto un turno ejecuta
    sus tools sin ningún error, sin volver a llamar al LLM. Si alguna falló,
    sigue para que el LLM la corrija.

    Con `chained=True` (B23) termina tras dos turnos sin errores: una
    encadenada son dos pasos (resultado → consulta filtrada).

    Returns
    -------
    list[tuple[str, dict, str]]
        Tripletas (nombre_de_tool, argumentos, resultado_json) de cada
        tool invocada, en el orden de ejecución. Es la entrada del
        ensamblaje determinista de la fase 2 (ver _assemble_analytics_result)
        y de la derivación de `flight_context` (ver _derive_flight_context).
    """
    tools = tools or ANALYTICAL_TOOLS
    llm_with_tools = get_tool_llm().bind_tools(tools)

    context_line = (
        f"\nContexto del vuelo proporcionado: {flight_context}"
        if flight_context else "\nNo se ha proporcionado un vuelo concreto."
    )
    if tools is EXPLORATORY_TOOLS:
        # B11: la consulta es general; las tools de vuelo no están vinculadas.
        context_line += "\nConsulta general: usa solo las herramientas EXPLORATORIAS."

    messages: list = [
        SystemMessage(content=ANALYTICAL_REACT_SYSTEM_PROMPT),
        HumanMessage(content=f"Consulta del operador: {user_query}{context_line}"),
    ]
    # Texto contra el que se comprueba si el mes o la hora que da el LLM
    # aparecen en la consulta (B15, P7). Si el supervisor aporta un
    # flight_context, sus datos son fiables y no se comprueba nada.
    grounding_text = "" if flight_context else user_query

    tool_results: list[tuple[str, dict, str]] = []
    # Resultados ya obtenidos, por (tool, argumentos). Los modelos pequeños
    # (p. ej. qwen3:1.7b) repiten la misma llamada hasta agotar los turnos
    # (evolutivo B14-qwen-local-cpu).
    seen: dict[tuple[str, str], str] = {}

    ok_turns = 0
    for turn in range(_MAX_REACT_TURNS):
        response: AIMessage = _invoke_with_retry(llm_with_tools, messages, turn)
        messages.append(response)

        if not response.tool_calls:
            # El LLM considera que ya tiene suficiente información.
            break

        if all(_call_key(tc) in seen for tc in response.tool_calls):
            # Solo pide lo que ya tiene: otro turno no aportaría nada nuevo.
            logger.info(
                "El LLM repite tools ya ejecutadas (%s); se corta el bucle ReAct en el turno %d/%d.",
                [tc["name"] for tc in response.tool_calls], turn + 1, _MAX_REACT_TURNS,
            )
            break

        turn_failed = False
        for tool_call in response.tool_calls:
            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            key = _call_key(tool_call)
            if key in seen:
                # Repetida dentro de un turno con tools nuevas: se reutiliza el
                # resultado sin ejecutarla ni duplicarla en tool_results.
                messages.append(ToolMessage(content=seen[key], tool_call_id=tool_call["id"]))
                continue

            # Normalización y validación de argumentos (B15-normalizar-entradas):
            # «SW» → «WN», «DFW» → «Dallas/Fort Worth, TX», «13:00»… Si un valor
            # no se puede resolver sin adivinar, el error vuelve al LLM con
            # sugerencias para que corrija en el siguiente turno.
            try:
                tool_args, notes = normalize_tool_args(tool_name, tool_args, grounding_text)
            except NormalizationError as exc:
                result_content = (
                    f"Error de validación en '{tool_name}': {exc} "
                    "Corrige ese argumento y vuelve a llamar a la herramienta."
                )
                logger.warning("Tool '%s' args no válidos (%s): %s", tool_name, tool_call["args"], exc)
                turn_failed = True
                seen[key] = result_content
                messages.append(ToolMessage(content=result_content, tool_call_id=tool_call["id"]))
                continue
            if notes:
                logger.info("Tool '%s': argumentos normalizados: %s", tool_name, "; ".join(notes))
            norm_key = _call_key({"name": tool_name, "args": tool_args})
            if norm_key in seen:
                # Mismos argumentos que otra llamada tras normalizar (p. ej. «SW» y «WN»).
                seen[key] = seen[norm_key]
                messages.append(ToolMessage(content=seen[norm_key], tool_call_id=tool_call["id"]))
                continue
            tool_fn = _TOOLS_BY_NAME.get(tool_name)

            tool_start = time.perf_counter()
            if tool_fn is None:
                result_content = f"Error: herramienta '{tool_name}' no existe."
                turn_failed = True
                logger.error("Tool '%s' no existe (args=%s)", tool_name, tool_args)
            else:
                try:
                    result_content = tool_fn.invoke(tool_args)
                    tool_elapsed_ms = (time.perf_counter() - tool_start) * 1000
                    logger.info(
                        "Tool '%s'(%s) -> OK en %.0f ms", tool_name, tool_args, tool_elapsed_ms
                    )
                except Exception as exc:  # noqa: BLE001
                    tool_elapsed_ms = (time.perf_counter() - tool_start) * 1000
                    result_content = f"Error ejecutando '{tool_name}': {exc}"
                    turn_failed = True
                    logger.error(
                        "Tool '%s'(%s) -> ERROR tras %.0f ms: %s",
                        tool_name, tool_args, tool_elapsed_ms, exc,
                    )

            seen[key] = seen[norm_key] = str(result_content)
            tool_results.append((tool_name, tool_args, str(result_content)))
            messages.append(
                ToolMessage(content=str(result_content), tool_call_id=tool_call["id"])
            )

        if not turn_failed:
            ok_turns += 1
        if chained and not turn_failed and ok_turns >= 2:
            # B23: una encadenada son dos pasos (resultado → consulta filtrada).
            # Con los dos sin errores, el turno de cierre solo costaba tiempo
            # (11,7 s en la prueba manual).
            logger.info("Encadenada: dos turnos sin errores; fin del ReAct sin turno de cierre.")
            break
        if single_turn and not turn_failed:
            # B16: sin errores no hace falta otro turno solo para que el LLM
            # diga que ha terminado (costaba ~1.700-2.000 tokens).
            logger.info("Tools del turno %d sin errores; fin del ReAct sin turno de cierre.", turn + 1)
            break
    else:
        # Se alcanzó _MAX_REACT_TURNS sin que el LLM se detuviera por sí mismo.
        logger.warning(
            "Limite de %d turnos ReAct alcanzado; se ensambla el resultado con lo disponible.",
            _MAX_REACT_TURNS,
        )

    return tool_results


# ---------------------------------------------------------------------------
# Fase 2 — Ensamblaje determinista (sin LLM)
# ---------------------------------------------------------------------------

def _assemble_analytics_result(tool_results: list[tuple[str, dict, str]]) -> AnalyticsResult:
    """
    Construye AnalyticsResult a partir de los resultados JSON que ya
    devolvieron las herramientas, sin pasar por el LLM. Cada tool
    devuelve exactamente el shape que espera su campo correspondiente
    (ver _TOOL_NAME_TO_FIELD); si una tool se invocó más de una vez,
    gana la última invocación. Las exploratorias con filtros van a
    `filtered_results` (B23).
    """
    result: AnalyticsResult = {}
    tools_used: list[str] = []
    earlier_routes: list[dict] = []
    filtered: list[dict] = []

    for tool_name, tool_args, content in tool_results:
        tools_used.append(tool_name)
        field = _TOOL_NAME_TO_FIELD.get(tool_name)
        if field is None:
            continue
        try:
            parsed = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            continue
        if tool_name in EXPLORATORY_FILTERS:
            filters = {
                k: v for k, v in (tool_args or {}).items()
                if k != "limit" and v not in (None, "")
            }
            if filters:
                # Con filtros los datos son solo de esa aerolínea, aeropuerto,
                # mes u hora: van aparte y con sus filtros, para que
                # comunicación no los presente como el total y dos llamadas a
                # la misma tool no se pisen (B23, P5A).
                filtered.append({"tool": tool_name, "filters": filters, "result": parsed})
                continue
        if field == "flight_historical_stats" and isinstance(parsed, dict):
            # La tool no repite a qué vuelo o ruta se refieren las cifras; sin
            # esto, comunicación no sabe de qué ruta habla (consultas
            # encadenadas, B16).
            labels = {k: v for k, v in (tool_args or {}).items() if v not in (None, "")}
            parsed = {**labels, **parsed}
            if parsed.get("scope") == "ruta":
                # Sin mes u hora no es un vuelo concreto: se guarda aparte para
                # que no alimente la predicción de retraso (B15, P6B).
                field = "route_historical_stats"
                if "route_historical_stats" in result:
                    # Varias rutas consultadas (p. ej. la peor no tenía datos y
                    # el LLM probó otra): se conservan todas (B16).
                    earlier_routes.append(result["route_historical_stats"])
        result[field] = parsed  # type: ignore[literal-required]

    if earlier_routes:
        result["other_route_stats"] = earlier_routes
    if filtered:
        result["filtered_results"] = filtered
    result["tools_used"] = tools_used
    return result


def _derive_flight_context(tool_results: list[tuple[str, dict, str]]) -> Optional[FlightContext]:
    """
    Deriva FlightContext de forma determinista a partir de los argumentos
    ya usados para invocar `get_flight_historical_stats` (si se llamó),
    sin ninguna llamada LLM adicional — el LLM ya extrajo esos datos del
    texto de la consulta al decidir qué tool invocar, aquí solo se
    reutilizan. Desde B15 esos argumentos llegan ya normalizados
    (`sgida.tools.normalization`): códigos y ciudades de la BD, mes 1-12 y
    hora "HH:MM", que aquí se convierte al HHMM del estado.

    Solo hay vuelo concreto si están los cinco datos: una consulta sin mes
    u hora es de ruta y no genera FlightContext ni predicción (B15, P6B).
    Si se invocó más de una vez, gana la última invocación completa.
    Devuelve None si no se consultó ningún vuelo concreto.
    """
    derived: Optional[FlightContext] = None

    for tool_name, tool_args, _content in tool_results:
        if tool_name != "get_flight_historical_stats":
            continue
        fields = ("airline", "origin", "destination", "month", "scheduled_dep")
        if any(tool_args.get(f) in (None, "") for f in fields):
            continue
        try:
            derived = FlightContext(
                airline=tool_args["airline"],
                origin=tool_args["origin"],
                destination=tool_args["destination"],
                month=parse_month(tool_args["month"]),
                scheduled_dep=parse_time(tool_args["scheduled_dep"]),
            )
        except NormalizationError:
            continue

    return derived


def _ensure_cascade_risk_context(analytics_result: AnalyticsResult, flight_context: Any | None) -> None:
    """
    Garantiza que `cascade_risk_context` esté disponible cuando hay un
    vuelo concreto, invocando `get_cascade_risk_context` de forma
    determinista si el LLM no la solicitó por su cuenta durante el
    bucle ReAct. El "impacto sobre el resto de operaciones conectadas"
    es uno de los requisitos de sistema y no puede quedar a discreción
    del LLM. Modifica `analytics_result` in-place.
    """
    if "cascade_risk_context" in analytics_result or not flight_context:
        return

    origin = flight_context.get("origin")
    month = flight_context.get("month")
    scheduled_dep = flight_context.get("scheduled_dep")
    if not origin or not month or scheduled_dep is None:
        return

    tool_fn = _TOOLS_BY_NAME.get("get_cascade_risk_context")
    if tool_fn is None:
        return

    tool_args = {
        "origin": origin,
        "month": month,
        "dep_hour": scheduled_dep // 100,
        "delay_minutes": 0.0,
    }
    start = time.perf_counter()
    try:
        result_content = tool_fn.invoke(tool_args)
        analytics_result["cascade_risk_context"] = json.loads(result_content)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "Tool 'get_cascade_risk_context'(%s) -> OK en %.0f ms (invocacion determinista)",
            tool_args, elapsed_ms,
        )
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.error(
            "Tool 'get_cascade_risk_context'(%s) -> ERROR tras %.0f ms: %s",
            tool_args, elapsed_ms, exc,
        )
        return

    analytics_result.setdefault("tools_used", [])
    analytics_result["tools_used"].append("get_cascade_risk_context")


def _derive_delay_prediction_heuristic(analytics_result: AnalyticsResult) -> Optional[DelayPrediction]:
    """
    Deriva la predicción de retraso de forma determinista a partir de
    `flight_historical_stats` (si esa tool fue invocada), promediando
    por SQL la combinación exacta (aerolínea+ruta+mes+hora). Sin
    interpretación del LLM:

    - `is_disruption`: el retraso medio en llegada supera el umbral
      configurado (Settings.DELAY_THRESHOLD_MINUTES).
    - `confidence`: heurística por tramos de `sample_size` (menos de 30
      vuelos históricos comparables -> confianza baja; más de 200 ->
      confianza alta).
    - `main_cause`: la causa dominante ya calculada por SQL en la tool
      (`dominant_delay_cause`), no una interpretación adicional.

    Devuelve None si no se consultaron estadísticas de un vuelo concreto.

    FALLBACK: se usa solo cuando el modelo entrenado
    (src/sgida/pipeline/train.py) no está disponible o no puede
    calcularse para el vuelo consultado — ver `_derive_delay_prediction`.
    """
    stats = analytics_result.get("flight_historical_stats")
    if not stats:
        return None

    sample_size = stats.get("sample_size") or 0
    avg_arr = stats.get("avg_arr_delay_min")

    if sample_size == 0 or avg_arr is None:
        return DelayPrediction(
            expected_dep_delay_min=0.0,
            expected_arr_delay_min=0.0,
            is_disruption=False,
            confidence=0.0,
            main_cause="unknown",
            disruption_probability=0.0,
        )

    if sample_size < 30:
        confidence = round(0.3 + 0.2 * (sample_size / 30), 2)
    elif sample_size <= 200:
        confidence = round(0.5 + 0.3 * ((sample_size - 30) / 170), 2)
    else:
        confidence = round(min(0.8 + 0.15 * ((sample_size - 200) / 800), 0.95), 2)

    return DelayPrediction(
        expected_dep_delay_min=stats.get("avg_dep_delay_min") or 0.0,
        expected_arr_delay_min=avg_arr,
        is_disruption=avg_arr > Settings.DELAY_THRESHOLD_MINUTES,
        confidence=confidence,
        main_cause=stats.get("dominant_delay_cause") or "unknown",
        disruption_probability=round((stats.get("pct_over_threshold") or 0.0) / 100, 3),
    )


# ---------------------------------------------------------------------------
# Predicción de retraso vía modelo ML (evolutivos prediccion-ml-real y B7)
# ---------------------------------------------------------------------------

def _get_predictor() -> Optional[DelayPredictor]:
    """
    Carga perezosa y cacheada (una vez por proceso) del modelo publicado
    (`Settings.DELAY_MODEL_PATH`). None si no existe o no se puede usar;
    el llamador cae entonces al heurístico SQL. La carga, las features y
    la inferencia viven en `sgida.ml` (evolutivo B7), compartidas con el
    entrenamiento.
    """
    with _DELAY_MODEL_LOCK:  # dos consultas a la vez no cargan el modelo dos veces
        if "predictor" not in _DELAY_MODEL_CACHE:
            _DELAY_MODEL_CACHE["predictor"] = DelayPredictor.load(Settings.DELAY_MODEL_PATH)
        return _DELAY_MODEL_CACHE["predictor"]


def preload_delay_model() -> None:
    """
    Carga el modelo en un hilo aparte al arrancar la API o la CLI. La
    primera carga tarda segundos (importar CatBoost y leer el artefacto),
    y sin esto la pagaba la primera consulta (B13: 19 s en Windows).
    """
    threading.Thread(target=_get_predictor, name="preload-delay-model", daemon=True).start()


def _derive_delay_prediction(
    analytics_result: AnalyticsResult, flight_context: Optional[dict]
) -> Optional[DelayPrediction]:
    """
    Deriva `delay_prediction`. Intenta primero el modelo entrenado
    (`sgida.ml.predictor`); si el artefacto no está disponible,
    no carga, o `flight_context` no trae datos suficientes para
    construir sus features, cae al heurístico SQL determinista
    (`_derive_delay_prediction_heuristic`) -mismo patrón de modo
    degradado que el resto del proyecto, nunca deja al operador sin
    predicción-.

    Devuelve None si no se consultaron estadísticas de un vuelo
    concreto (ninguno de los dos caminos aplica).
    """
    stats = analytics_result.get("flight_historical_stats")
    if not stats:
        return None

    if flight_context:
        predictor = _get_predictor()
        if predictor is not None:
            prediction = predictor.predict(dict(flight_context))
            if prediction is not None:
                logger.info("delay_prediction calculada con el modelo ML (%s).", predictor.family)
                return prediction
            logger.warning(
                "No se pudo calcular delay_prediction con el modelo ML "
                "(datos del vuelo incompletos, ruta sin historial o fallo de inferencia); "
                "se usa el heurístico SQL."
            )

    logger.info("delay_prediction calculada con el heurístico SQL (fallback).")
    return _derive_delay_prediction_heuristic(analytics_result)


# ---------------------------------------------------------------------------
# Nodo del grafo
# ---------------------------------------------------------------------------

def analytical_agent(state: SGIDAState) -> dict:
    """
    Nodo LangGraph del agente analítico.

    Lee `user_query` y `flight_context` del estado, ejecuta el bucle
    ReAct sobre las herramientas analíticas, ensambla `analytics_result`
    de forma determinista y, si hay estadísticas de un vuelo concreto,
    deriva `delay_prediction`. Nunca escribe texto en lenguaje natural
    dirigido al operador; el único mensaje que añade al canal
    `messages` es una traza técnica construida en código (no por el
    LLM), para depuración.

    En caso de error, escribe en `error` en lugar de lanzar excepción,
    permitiendo que el supervisor redirija al agente de comunicación.
    """
    reason = unavailable_reason()
    if reason and not state.get("error"):
        return {
            "analytics_result": AnalyticsResult(tools_used=[]),
            "messages": [
                AIMessage(content=f"[analytical_agent] LLM no disponible ({reason}); modo degradado, "
                                  "sin consultas realizadas.")
            ],
        }

    try:
        given_flight = state.get("flight_context")
        if _is_complete_flight(given_flight):
            tool_results = _direct_flight_lookup(given_flight)
        else:
            tool_results = _run_react_loop(
                user_query=state["user_query"],
                flight_context=given_flight,
                tools=_tools_for_intent(state.get("intent"), state.get("chained")),
                # Un solo turno si el clasificador dice que no encadena
                # (B16); sin clasificación (None), como siempre.
                single_turn=state.get("chained") is False,
                chained=state.get("chained") is True,
            )
        analytics_result = _assemble_analytics_result(tool_results)
        flight_context = state.get("flight_context") or _derive_flight_context(tool_results)
        _ensure_cascade_risk_context(analytics_result, flight_context)
        delay_prediction = _derive_delay_prediction(analytics_result, flight_context)

    except Exception as exc:  # noqa: BLE001
        logger.error("analytical_agent fallo: %s", exc, exc_info=Settings.DEBUG_MODE)
        return {"error": f"Error en analytical_agent: {exc}"}

    tools_used = analytics_result.get("tools_used", [])
    trace_text = (
        f"[analytical_agent] tools consultadas: {', '.join(tools_used)}"
        if tools_used
        else "[analytical_agent] no se consultó ninguna herramienta."
    )
    logger.info(
        "analytical_agent resumen: tools=%s, delay_prediction=%s",
        tools_used or "[]", "is_disruption=" + str(delay_prediction["is_disruption"]) if delay_prediction else "N/A",
    )

    update: dict = {
        "analytics_result": analytics_result,
        "messages": [AIMessage(content=trace_text)],
    }
    if delay_prediction is not None:
        update["delay_prediction"] = delay_prediction
    if flight_context:
        update["flight_context"] = flight_context

    return update
