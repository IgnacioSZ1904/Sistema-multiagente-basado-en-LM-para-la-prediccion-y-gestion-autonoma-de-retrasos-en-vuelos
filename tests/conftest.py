"""
tests/conftest.py
=================
Fixtures compartidas por toda la suite de tests de SGIDA.

Incluye, entre otras:
  - `_test_database`: crea una DuckDB temporal a partir de la muestra
    real `tests/fixtures/flights_sample.parquet`, con el mismo esquema
    que la BD real (`build_schema`: vista `flights` + tablas `agg_*`,
    evolutivo B4-datos-vista-agregados), y apunta
    `Settings.DB_PATH` a ella durante toda la suite (evolutivo
    B3-ci-github-actions). Así los tests `requires_db` dan el mismo
    resultado en cualquier máquina (tu PC o CI) y no necesitan el
    dataset completo. La muestra se regenera con
    `scripts/make_test_db.py`.
  - `_app_database`: base SQLite de conversaciones vacía por test (B6).
  - `_llm_available_by_default`: simula que el LLM está disponible
    para que los agentes no entren en modo degradado por depender de
    un servicio externo (Groq u Ollama). Los tests `requires_llm` usan
    el real. Además vacía `GROQ_API_KEY`: ningún test puede llamar a Groq
    con la clave de tu `.env` (B13).
  - Constructores de SGIDAState de ejemplo para distintos escenarios,
    reutilizables en tests unitarios y de integración.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from sgida.config import db
from sgida.config.settings import Settings
from sgida.pipeline.ingestion import build_schema
from sgida.graph.state import (
    AnalyticsResult,
    DelayPrediction,
    DisruptionProposal,
    FlightContext,
    initial_state,
)


# ---------------------------------------------------------------------------
# Base de datos de prueba (muestra real del dataset)
# ---------------------------------------------------------------------------

SAMPLE_PARQUET = Path(__file__).resolve().parent / "fixtures" / "flights_sample.parquet"


@pytest.fixture(scope="session", autouse=True)
def _test_database(tmp_path_factory):
    """
    Construye una DuckDB temporal con `build_schema()` a partir de la
    muestra y redirige `Settings.DB_PATH` a ella. `src/sgida/config/db.py` abre la
    conexión según `Settings.DB_PATH`, así que no hay que tocar las tools.
    Al terminar la suite se cierran las conexiones y se restaura la ruta.
    """
    if not SAMPLE_PARQUET.exists():
        yield None
        return

    db_path = tmp_path_factory.mktemp("db") / "test_flights.duckdb"
    with duckdb.connect(str(db_path)) as con:
        build_schema(con, SAMPLE_PARQUET, Settings.DELAY_THRESHOLD_MINUTES)

    original = Settings.DB_PATH
    Settings.DB_PATH = str(db_path)
    yield db_path
    db.close_all()
    Settings.DB_PATH = original


@pytest.fixture(autouse=True)
def _no_published_delay_model(tmp_path, monkeypatch):
    """
    Los tests no usan el modelo publicado en `models/` (evolutivo B7): con
    él, el resultado de los tests del agente dependería de un fichero que
    cambia al reentrenar. Cada test que necesita un modelo lo construye o
    lo simula. La caché del agente se vacía para no arrastrar uno anterior.
    """
    from sgida.agents import analytical_agent

    monkeypatch.setattr(Settings, "DELAY_MODEL_PATH", str(tmp_path / "sin_modelo.joblib"))
    analytical_agent._DELAY_MODEL_CACHE.clear()
    # La precarga en segundo plano (API y CLI) podría escribir en la caché
    # en mitad de otro test: en los tests no se precarga.
    monkeypatch.setattr("sgida.api.app.preload_delay_model", lambda: None)
    yield
    analytical_agent._DELAY_MODEL_CACHE.clear()


@pytest.fixture(autouse=True)
def _app_database(tmp_path, monkeypatch):
    """
    Base SQLite de conversaciones nueva y vacía para cada test (evolutivo
    B6-streaming-historial), para no escribir nunca en `data/sgida.db` ni
    depender del orden de los tests. `conversation_store` lee
    `Settings.APP_DB_PATH` en cada operación.
    """
    path = tmp_path / "sgida.db"
    monkeypatch.setattr(Settings, "APP_DB_PATH", str(path))
    return path


@pytest.fixture(scope="session")
def db_available(_test_database) -> bool:
    """True si la base de datos de prueba se ha podido construir."""
    return _test_database is not None


@pytest.fixture(autouse=True)
def _skip_if_no_db(request, db_available):
    """
    Salta cualquier test marcado con @pytest.mark.requires_db si no
    existe la muestra (no debería pasar: está versionada en git).
    """
    if request.node.get_closest_marker("requires_db") and not db_available:
        pytest.skip(
            f"No se encuentra la muestra '{SAMPLE_PARQUET}'; "
            "regenérala con scripts/make_test_db.py."
        )


# ---------------------------------------------------------------------------
# Ollama simulado por defecto
# ---------------------------------------------------------------------------

_AGENT_MODULES = ("analytical_agent", "disruption_agent", "communication_agent", "intent_classifier")


@pytest.fixture(autouse=True)
def _llm_available_by_default(request, monkeypatch):
    """
    `unavailable_reason()` mira la clave de Groq o hace una petición HTTP a
    Ollama. Sin esta fixture, los tests de agentes (que ya simulan el LLM)
    dependerían de tu `.env` o de tener Ollama encendido. Cada agente
    importa la función con su nombre, así que se simula en cada módulo.
    Un test que quiera el caso "LLM no disponible" pone su propio `patch`,
    que se aplica después y tiene prioridad.
    """
    if request.node.get_closest_marker("requires_llm"):
        yield
        return
    monkeypatch.setattr(Settings, "GROQ_API_KEY", "")
    from sgida.config import llm

    llm.get_llm.cache_clear()
    llm.get_tool_llm.cache_clear()
    for module in _AGENT_MODULES:
        monkeypatch.setattr(f"sgida.agents.{module}.unavailable_reason", lambda: None)
    yield


@pytest.fixture(autouse=True)
def _deterministic_supervisor_by_default(monkeypatch):
    """
    Los tests anteriores a B11 simulan solo el LLM de cada agente y esperan
    que el supervisor no llame a ninguno. Por defecto se usa el modo
    determinista; los tests del supervisor híbrido ponen "llm".
    """
    monkeypatch.setattr(Settings, "SUPERVISOR_MODE", "deterministic")


# ---------------------------------------------------------------------------
# Datos de vuelo de ejemplo, coherentes con el dataset BTS real
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_flight_context() -> FlightContext:
    """Contexto de vuelo de ejemplo, con valores plausibles del dataset BTS."""
    return FlightContext(
        airline="AA",
        origin="Chicago, IL",
        destination="Denver, CO",
        flight_date="2018-03-10",
        year=2018,
        month=3,
        day=10,
        scheduled_dep=1400,
        scheduled_arr=1545,
        distance=920.0,
    )


@pytest.fixture
def sample_delay_prediction_disrupted() -> DelayPrediction:
    """Predicción de ejemplo que SÍ constituye una disrupción."""
    return DelayPrediction(
        expected_dep_delay_min=45.0,
        expected_arr_delay_min=52.0,
        is_disruption=True,
        confidence=0.75,
        main_cause="weather",
        disruption_probability=0.75,
    )


@pytest.fixture
def sample_delay_prediction_ok() -> DelayPrediction:
    """Predicción de ejemplo que NO constituye una disrupción."""
    return DelayPrediction(
        expected_dep_delay_min=5.0,
        expected_arr_delay_min=3.0,
        is_disruption=False,
        confidence=0.9,
        main_cause="unknown",
        disruption_probability=0.1,
    )


@pytest.fixture
def sample_disruption_proposal(sample_delay_prediction_disrupted, sample_flight_context) -> DisruptionProposal:
    """Propuesta de disrupción de ejemplo."""
    return DisruptionProposal(
        proposal_id="PROP-test0001",
        severity="high",
        actions=[
            "Reasignar pasajeros al vuelo UA890 de las 16:10",
            "Notificar a personal de puerta sobre posible saturación",
        ],
        affected_passengers_est=150,
        alternative_flights=["UA890 - 16:10"],
        reasoning="Retraso de 52 min por causa meteorológica, sin margen "
        "operativo suficiente en el aeropuerto de origen.",
        optimization_criterion="min_passengers",
        alternatives_considered=[
            {
                "airline": "UA890", "scheduled_dep": 1610, "avg_arr_delay_min": 10.0,
                "reliability_pct": 92.0, "score": 92.0, "selected": True,
            },
            {
                "airline": "DL220", "scheduled_dep": 1700, "avg_arr_delay_min": 25.0,
                "reliability_pct": 78.0, "score": 78.0, "selected": False,
            },
        ],
        estimated_operational_cost=34.5,
        source_context={
            "delay_prediction": sample_delay_prediction_disrupted,
            "cascade_risk_context": [],
            "flight_context": sample_flight_context,
        },
    )


@pytest.fixture
def sample_analytics_result() -> AnalyticsResult:
    """Resultado analítico exploratorio de ejemplo."""
    return AnalyticsResult(
        top_delay_airports=[
            {"origin": "Chicago, IL", "avg_dep_delay_min": 18.4, "total_flights": 50000, "pct_delayed": 22.5},
        ],
        delay_causes_breakdown=[
            {"cause": "nas", "total_minutes": 350000.0, "pct": 35.0},
            {"cause": "carrier", "total_minutes": 300000.0, "pct": 30.0},
            {"cause": "late_aircraft", "total_minutes": 190000.0, "pct": 19.0},
            {"cause": "weather", "total_minutes": 150000.0, "pct": 15.0},
            {"cause": "security", "total_minutes": 10000.0, "pct": 1.0},
        ],
        tools_used=["get_top_delay_airports", "get_delay_causes_breakdown"],
    )


# ---------------------------------------------------------------------------
# Estados completos de ejemplo (para tests de router / supervisor)
# ---------------------------------------------------------------------------

@pytest.fixture
def state_fresh():
    """Estado recién creado, sin ningún agente ejecutado todavía."""
    return initial_state("¿Qué aeropuertos tienen más retrasos?")


@pytest.fixture
def state_with_exploratory_result(state_fresh, sample_analytics_result):
    """Estado tras ejecutar el agente analítico en modo exploratorio."""
    state = dict(state_fresh)
    state["analytics_result"] = sample_analytics_result
    state["iteration"] = 1
    return state


@pytest.fixture
def state_with_disruption_prediction(state_fresh, sample_flight_context, sample_delay_prediction_disrupted):
    """Estado tras ejecutar el agente analítico, con una disrupción detectada."""
    state = dict(state_fresh)
    state["flight_context"] = sample_flight_context
    state["delay_prediction"] = sample_delay_prediction_disrupted
    state["iteration"] = 1
    return state


@pytest.fixture
def state_with_disruption_proposal(state_with_disruption_prediction, sample_disruption_proposal):
    """Estado tras ejecutar también el agente de disrupciones."""
    state = dict(state_with_disruption_prediction)
    state["disruption_proposal"] = sample_disruption_proposal
    state["iteration"] = 2
    return state


@pytest.fixture
def state_with_error(state_fresh):
    """Estado en el que un agente ha fallado."""
    state = dict(state_fresh)
    state["error"] = "Error en analytical_agent: timeout de conexión a la base de datos."
    state["iteration"] = 1
    return state


@pytest.fixture
def state_with_final_response(state_with_exploratory_result):
    """Estado completo, listo para terminar (final_response ya generado)."""
    state = dict(state_with_exploratory_result)
    state["final_response"] = "Los aeropuertos con más retrasos son..."
    state["iteration"] = 2
    return state

# ---------------------------------------------------------------------------
# Grafo simulado para la API (evolutivo B6-streaming-historial)
# ---------------------------------------------------------------------------

class FakeStreamQuery:
    """
    Sustituto de `stream_query()` que produce la misma secuencia de
    eventos que el grafo real (supervisor → agente → supervisor → ... →
    final) sin LLM ni base de datos. Se configura cambiando sus
    atributos antes de lanzar la consulta.
    """

    def __init__(self) -> None:
        self.state: dict = {
            "final_response": "Respuesta de prueba.",
            "next_agent": "END",
            "iteration": 3,
            "analytics_result": None,
            "delay_prediction": None,
            "disruption_proposal": None,
            "draft_notifications": [],
            "optimization_criterion": "min_passengers",
            "flight_context": None,
            "error": None,
        }
        self.agents = ["analytical_agent", "communication_agent"]
        self.raise_after: str | None = None  # agente tras el que se lanza una excepción
        self.calls: list[tuple] = []

    def __call__(self, query, optimization_criterion=None):
        self.calls.append((query, optimization_criterion))
        for iteration, agent in enumerate(self.agents, start=1):
            yield "update", "supervisor", {"next_agent": agent, "iteration": iteration}
            yield "update", agent, dict(self.state)
            if agent == self.raise_after:
                raise RuntimeError("fallo simulado")
        yield "update", "supervisor", {"next_agent": "END", "iteration": len(self.agents) + 1}
        yield "final", "", dict(self.state)


@pytest.fixture
def fake_stream_query(monkeypatch) -> FakeStreamQuery:
    fake = FakeStreamQuery()
    monkeypatch.setattr("sgida.api.services.query_service.stream_query", fake)
    return fake
