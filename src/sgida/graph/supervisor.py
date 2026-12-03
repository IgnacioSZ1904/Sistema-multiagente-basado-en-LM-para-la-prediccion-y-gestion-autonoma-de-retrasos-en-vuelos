"""
src/sgida/graph/supervisor.py
=============================
Agente orquestador (supervisor) y ensamblaje del StateGraph de SGIDA.

El supervisor es un nodo más del grafo, igual que los agentes
especializados, pero con una responsabilidad distinta: no produce
resultados de dominio, decide el routing.

Diseño híbrido (evolutivo B11-supervisor-hibrido):

- **Primer salto, con LLM** (`SUPERVISOR_MODE="llm"`): el clasificador
  (`sgida.agents.intent_classifier`) lee la consulta y devuelve su
  intención ("general" / "vuelo" / "fuera_de_dominio") y, si es un vuelo,
  sus datos ya normalizados. La intención se traduce en un nodo
  (`router.intent_to_node`) y `safe_next_node` lo valida.
- **Saltos siguientes, deterministas**: dependen de los datos que dejan
  los agentes (`is_disruption`, `final_response`, `error`), y para eso
  las reglas de `safe_next_node` son exactas.

Historia: el supervisor original consultaba un LLM que solo podía elegir
"analytical_agent", porque no tenía nada que decidir (evolutivo
`revision-supervisor`), y se eliminó. Con llama3.1 en CPU, darle una
decisión real costaba minutos por consulta (D1-A). B10 mostró que con
Groq la clasificación es fiable y cuesta unos 2 s, así que B11 le da al
supervisor una decisión real: qué hace falta para esta consulta.

Si el clasificador falla o `SUPERVISOR_MODE="deterministic"`, la
intención queda en None y el grafo sigue el flujo determinista de antes.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Iterator, cast

from langgraph.graph import END, StateGraph

from sgida.agents.analytical_agent import analytical_agent
from sgida.agents.communication_agent import communication_agent
from sgida.agents.disruption_agent import disruption_agent
from sgida.agents.intent_classifier import classify_intent
from sgida.config.logging_config import get_logger
from sgida.config.settings import Settings
from sgida.graph.router import END_NODE, intent_to_node, safe_next_node
from sgida.graph.state import SGIDAState, initial_state

logger = get_logger("supervisor")
node_logger = get_logger("sgida.graph.node")


def _graph_config() -> dict[str, Any]:
    """
    Última red de seguridad contra bucles: tope de pasos de LangGraph.

    Cada iteración son 2 pasos (supervisor + agente). El router devuelve
    END como muy tarde al pasar el contador de GRAPH_MAX_ITERATIONS
    (unos 2·MAX + 3 pasos), así que este tope solo salta si el router
    falla; entonces LangGraph lanza GraphRecursionError en vez de girar
    sin fin.
    """
    return {"recursion_limit": 2 * (Settings.GRAPH_MAX_ITERATIONS + 2) + 1}


# ---------------------------------------------------------------------------
# Nodo del supervisor
# ---------------------------------------------------------------------------

def _should_classify(state: SGIDAState) -> bool:
    """Solo en la primera pasada, con el modo LLM y sin un vuelo ya dado."""
    return (
        Settings.SUPERVISOR_MODE == "llm"
        and state["iteration"] == 0
        and state.get("intent") is None
        and not state.get("flight_context")
    )


def supervisor(state: SGIDAState) -> dict:
    """
    Nodo LangGraph del supervisor.

    En la primera pasada (modo "llm") clasifica la intención y propone el
    primer agente; en las demás, o si el clasificador falla, la decisión
    es "" y `safe_next_node` aplica sus reglas deterministas. En todos los
    casos `safe_next_node` valida la decisión y aplica las salvaguardas
    (límite de iteraciones, nodo inválido, no repetir un agente).
    """
    update: dict[str, Any] = {}
    decision = ""
    if _should_classify(state):
        result = classify_intent(state["user_query"])
        if result is not None:
            update["intent"] = result.intent
            update["chained"] = result.chained
            if result.flight_context:
                update["flight_context"] = result.flight_context
            decision = intent_to_node(result.intent)

    next_agent = safe_next_node(cast(SGIDAState, {**state, **update}), decision)
    iteration = state["iteration"] + 1
    logger.info(
        "Supervisor -> %s (iteracion %d%s)", next_agent, iteration,
        f", intención {update['intent']}" if "intent" in update else "",
    )
    return {**update, "next_agent": next_agent, "iteration": iteration}


def _route_from_supervisor(state: SGIDAState) -> str:
    """
    Funcion de arista condicional: lee next_agent (ya validado por
    safe_next_node dentro de supervisor()) y lo traduce al
    identificador de destino que espera add_conditional_edges.
    """
    return END if state["next_agent"] == END_NODE else state["next_agent"]


# ---------------------------------------------------------------------------
# Instrumentación de nodos (trazabilidad de "qué agente está activo")
# ---------------------------------------------------------------------------

def _with_node_logging(name: str, fn: Callable[[SGIDAState], dict]) -> Callable[[SGIDAState], dict]:
    """
    Envuelve un nodo del grafo para loggear su entrada, salida y
    duración sin modificar el cuerpo de cada agente. Único punto de
    instrumentación para las 4 transiciones de nodo del grafo.
    """

    def _wrapped(state: SGIDAState) -> dict:
        node_logger.info(">> Entrando en nodo '%s'", name)
        start = time.perf_counter()
        result = fn(state)
        elapsed_ms = (time.perf_counter() - start) * 1000
        node_logger.info("<< Nodo '%s' completado en %.0f ms", name, elapsed_ms)
        return result

    return _wrapped


# ---------------------------------------------------------------------------
# Ensamblaje del grafo
# ---------------------------------------------------------------------------

def build_graph():
    """
    Construye y compila el StateGraph de SGIDA.

    Topologia:
        supervisor -> {analytical_agent, disruption_agent,
                       communication_agent, END}
        analytical_agent -> supervisor
        disruption_agent -> supervisor
        communication_agent -> supervisor

    Todos los agentes especializados devuelven SIEMPRE el control al
    supervisor; es el supervisor quien decide si el flujo continua o
    termina. Esto mantiene una unica fuente de verdad para el routing.

    Returns
    -------
    CompiledGraph
        Grafo compilado, listo para .invoke() o .stream().
    """
    graph = StateGraph(SGIDAState)

    graph.add_node("supervisor", _with_node_logging("supervisor", supervisor))
    graph.add_node("analytical_agent", _with_node_logging("analytical_agent", analytical_agent))
    graph.add_node("disruption_agent", _with_node_logging("disruption_agent", disruption_agent))
    graph.add_node("communication_agent", _with_node_logging("communication_agent", communication_agent))

    graph.set_entry_point("supervisor")

    graph.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "analytical_agent": "analytical_agent",
            "disruption_agent": "disruption_agent",
            "communication_agent": "communication_agent",
            END: END,
        },
    )

    # Todos los agentes vuelven al supervisor tras completar su trabajo.
    graph.add_edge("analytical_agent", "supervisor")
    graph.add_edge("disruption_agent", "supervisor")
    graph.add_edge("communication_agent", "supervisor")

    return graph.compile()


# ---------------------------------------------------------------------------
# Punto de entrada de conveniencia
# ---------------------------------------------------------------------------

def run_query(user_query: str, optimization_criterion: str | None = None) -> SGIDAState:
    """
    Ejecuta una consulta completa de extremo a extremo a traves del grafo.

    Parameters
    ----------
    user_query : str
        Consulta del operador en lenguaje natural.
    optimization_criterion : str | None
        Criterio de optimización elegido por el operador ("min_passengers" |
        "min_cost") para el agente de disrupciones. Si se omite, se usa
        Settings.DEFAULT_OPTIMIZATION_CRITERION.

    Returns
    -------
    SGIDAState
        Estado final tras la ejecucion del grafo (incluye final_response).
    """
    app = build_graph()
    return cast(SGIDAState, app.invoke(
        initial_state(user_query, optimization_criterion), config=_graph_config()
    ))


def stream_query(
    user_query: str, optimization_criterion: str | None = None
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """
    Igual que `run_query`, pero va informando de cada paso del grafo
    (evolutivo B6-streaming-historial). Es un generador que produce:

        ("update", <nodo>, <campos que ese nodo ha cambiado>)   por cada nodo
        ("final", "", <estado final completo>)                  una vez, al final

    Se piden dos modos de stream a la vez:
      - "updates": tras cada nodo, solo lo que ese nodo devolvió. Dice
        QUÉ nodo acaba de terminar y qué ha producido.
      - "values": tras cada nodo, el estado completo. Solo se usa el
        último, que es el estado final. Así no hay que reconstruirlo
        sumando "updates" a mano (LangGraph fusiona algunos campos con
        reglas propias, p. ej. `messages` usa el reducer `add_messages`).
    """
    app = build_graph()
    final_state: dict[str, Any] | None = None
    for mode, chunk in app.stream(
        initial_state(user_query, optimization_criterion),
        stream_mode=["updates", "values"],
        config=_graph_config(),
    ):
        if mode == "updates":
            for node, changes in chunk.items():
                yield "update", node, changes or {}
        else:
            final_state = chunk
    yield "final", "", cast(dict[str, Any], final_state)
