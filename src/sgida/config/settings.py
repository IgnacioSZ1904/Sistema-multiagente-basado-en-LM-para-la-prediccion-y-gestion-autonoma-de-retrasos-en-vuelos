"""
src/sgida/config/settings.py
============================
Configuración central de SGIDA.

Carga las variables de entorno desde .env y expone los parámetros
globales del sistema (proveedor de LLM, umbrales, rutas, debug).
La creación del LLM vive en `config/llm.py` (evolutivo
B13-proveedor-llm-configurable).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Raíz del proyecto y fichero .env (evolutivo B5-empaquetado-pyproject)
# ---------------------------------------------------------------------------
# Este fichero está en <raíz>/src/sgida/config/settings.py. El proyecto se
# instala en modo editable (`uv sync`), así que la ruta no cambia aunque se
# ejecute desde otra carpeta. Si algún día se instalara como copia, basta
# con definir DATA_DIR (y tener el .env en la carpeta de trabajo).
PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _parse_csv(value: str) -> list[str]:
    """
    Convierte una lista separada por comas en una lista de cadenas,
    quitando espacios y entradas vacías: " a, b ,, " -> ["a", "b"].
    """
    return [item.strip() for item in value.split(",") if item.strip()]


def _path(env_var: str, default: Path) -> str:
    """
    Ruta leída de `env_var` o, si no está definida, `default`. Una ruta
    relativa se interpreta desde la raíz del proyecto, no desde la carpeta
    en la que se ejecute el comando.
    """
    value = os.getenv(env_var)
    path = Path(value) if value else default
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return str(path)


def _groq_timeout_from_env() -> float:
    """
    Timeout de Groq (evolutivo B14-qwen-local-cpu). `LLM_REQUEST_TIMEOUT`
    era el nombre anterior, común a los dos proveedores; se sigue
    aceptando para no romper un .env existente.
    """
    return float(os.getenv("GROQ_REQUEST_TIMEOUT") or os.getenv("LLM_REQUEST_TIMEOUT") or "20")


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
class Settings:
    """Agrupa todos los parámetros de configuración del sistema."""

    # --- Proveedor de LLM (evolutivo B13-proveedor-llm-configurable) ------
    # "groq" (nube, rápido, necesita GROQ_API_KEY) u "ollama" (local).
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "groq").strip().lower()

    # Groq: API en la nube. La clave nunca se imprime ni se registra.
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    # Reintentos del cliente ante límites superados (HTTP 429) y errores de
    # red, con espera entre intentos. El plan gratuito permite 8.000
    # tokens/minuto: dos consultas seguidas pueden chocar con él.
    GROQ_MAX_RETRIES: int = int(os.getenv("GROQ_MAX_RETRIES", "3"))
    # Esfuerzo de razonamiento de los modelos gpt-oss ("low" | "medium" |
    # "high"; vacío = el del modelo). Su razonamiento cuenta dentro de
    # max_tokens: con el de serie, el agente analítico se quedaba sin tokens
    # antes de terminar la llamada a la tool (evolutivo B10-evaluacion-llm).
    GROQ_REASONING_EFFORT: str = os.getenv("GROQ_REASONING_EFFORT", "low").strip().lower()
    # Timeout por llamada (evolutivo B14-qwen-local-cpu). Groq responde en
    # 1-3 s, así que 20 s detecta un cuelgue pronto. `LLM_REQUEST_TIMEOUT`
    # era el nombre anterior (común a los dos proveedores) y se sigue
    # aceptando para no romper un .env existente.
    GROQ_REQUEST_TIMEOUT: float = _groq_timeout_from_env()

    # Ollama: modelo local.
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
    # --- Rendimiento en CPU (evolutivo B14-qwen-local-cpu) --------------
    # En CPU una llamada puede tardar minutos: timeout propio, mucho mayor
    # que el de Groq.
    OLLAMA_REQUEST_TIMEOUT: float = float(os.getenv("OLLAMA_REQUEST_TIMEOUT", "300"))
    # Ventana de contexto en tokens. Si se queda corta, Ollama recorta el
    # prompt SIN avisar; si es enorme, gasta RAM y tiempo. El prompt más
    # largo de SGIDA ronda 2.500 tokens + la salida.
    OLLAMA_NUM_CTX: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
    # Hilos de CPU. 0 = automático: núcleos físicos (ver llm.physical_cores).
    OLLAMA_NUM_THREAD: int = int(os.getenv("OLLAMA_NUM_THREAD", "0"))
    # Modo de razonamiento ("thinking") de modelos como Qwen3: escribe un
    # razonamiento interno antes de responder. En CPU multiplica el tiempo,
    # y nuestras tareas (extraer argumentos, redactar con datos dados) no
    # lo necesitan.
    OLLAMA_REASONING: bool = os.getenv("OLLAMA_REASONING", "false").strip().lower() in {"1", "true", "yes"}

    # --- Parámetros del LLM ----------------------------------------------
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))
    # Red de seguridad para disrupción y comunicación (B14: 2048 → 1024).
    # La longitud real la marcan los prompts; cortar la generación a mitad
    # dejaría el JSON de la salida estructurada incompleto. La salida más
    # larga medida (comunicación) ronda 890 tokens.
    LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "1024"))
    # Los turnos ReAct de bind_tools (analytical_agent) solo emiten
    # tool_calls, nunca prosa larga, así que usan un límite mucho menor que
    # LLM_MAX_TOKENS (que sí necesitan communication_agent/disruption_agent
    # para redactar su narrativa). Esto acota el peor caso de latencia de
    # decodificación en CPU sin tocar el límite de los otros agentes.
    # B10: 256 → 1024. Con gpt-oss el razonamiento cuenta dentro del límite
    # y 256 cortaba el JSON de la tool_call en la mitad de los casos. Los
    # modelos sin razonamiento paran solos mucho antes, así que no les cuesta nada.
    LLM_MAX_TOKENS_TOOLS: int = int(os.getenv("LLM_MAX_TOKENS_TOOLS", "1024"))
    LLM_CONNECT_TIMEOUT: float = float(os.getenv("LLM_CONNECT_TIMEOUT", "10"))
    # Cuanto tiempo mantiene Ollama el modelo cargado en memoria entre
    # llamadas (formato Ollama: "30m", "1h", etc.). Sin esto, Ollama usa su
    # default de 5 minutos y descarga el modelo entre turnos del grafo,
    # forzando una recarga completa (decenas de segundos) en cada llamada.
    # B14: 5m → 30m, para no recargar el modelo (10-30 s) entre consultas.
    OLLAMA_KEEP_ALIVE: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")

    # --- Datos (evolutivo B5-empaquetado-pyproject) ------------------------
    # Todas las rutas salen de DATA_DIR salvo que se definan una a una.
    DATA_DIR: str = _path("DATA_DIR", Path("data"))
    PARQUET_PATH: str = _path("PARQUET_PATH", Path(DATA_DIR) / "Flight_Delay.parquet")
    DB_PATH: str = _path("DB_PATH", Path(DATA_DIR) / "analytical_db.duckdb")
    NOTIFICATIONS_LOG_DIR: str = _path(
        "NOTIFICATIONS_LOG_DIR", Path(DATA_DIR) / "notifications_log"
    )
    # Estado de la aplicación: conversaciones, mensajes y borradores
    # (evolutivo B6-streaming-historial). SQLite, no DuckDB: muchas
    # escrituras pequeñas desde varios hilos.
    APP_DB_PATH: str = _path("APP_DB_PATH", Path(DATA_DIR) / "sgida.db")

    # --- Modelo predictivo de retrasos (evolutivos prediccion-ml-real y B7) --
    # Artefacto entrenado por `sgida-train`. Desde B7 se versiona en git
    # (carpeta `models/` de la raíz, no `data/`), para que la API funcione
    # sin entrenar. Si el fichero no existe o falla la carga,
    # analytical_agent cae al heurístico SQL.
    DELAY_MODEL_PATH: str = _path("DELAY_MODEL_PATH", Path("models") / "delay_model.joblib")
    # Probabilidad de retraso (> DELAY_THRESHOLD_MINUTES) a partir de la cual
    # el vuelo se considera disrupción (is_disruption). 0,30 elegido con
    # validación 2022 (`scripts/umbral_disrupcion.py`): marca ~1 de cada 4
    # vuelos, con 1,5 veces la tasa media de retraso. Con 0,5 no se marcaba
    # ninguno (el modelo nunca llega a esa probabilidad). Ver docs/model_card.md.
    DISRUPTION_PROBABILITY_THRESHOLD: float = float(
        os.getenv("DISRUPTION_PROBABILITY_THRESHOLD", "0.30")
    )
    # Dónde guarda MLflow los experimentos de `sgida-train` (B7).
    MLFLOW_TRACKING_URI: str = os.getenv(
        "MLFLOW_TRACKING_URI", "sqlite:///" + (PROJECT_ROOT / "mlruns" / "mlflow.db").as_posix()
    )

    # --- Parámetros del grafo -------------------------------------------
    GRAPH_MAX_ITERATIONS: int = int(os.getenv("GRAPH_MAX_ITERATIONS", "6"))
    # Cómo decide el supervisor el primer salto (evolutivo B11-supervisor-hibrido):
    #   "llm": un LLM clasifica la intención de la consulta (general / vuelo /
    #          fuera de dominio) y extrae el vuelo; las reglas lo validan.
    #   "deterministic": sin LLM, como antes de B11 (siempre al analítico).
    # Un valor desconocido cuenta como "deterministic".
    SUPERVISOR_MODE: str = os.getenv("SUPERVISOR_MODE", "llm").strip().lower()

    # --- Dominio aéreo ---------------------------------------------------
    DELAY_THRESHOLD_MINUTES: int = int(os.getenv("DELAY_THRESHOLD_MINUTES", "15"))

    # --- Criterio de optimización del agente de disrupción ---------------
    OPTIMIZATION_CRITERIA: tuple[str, ...] = ("min_passengers", "min_cost")
    DEFAULT_OPTIMIZATION_CRITERION: str = os.getenv(
        "DEFAULT_OPTIMIZATION_CRITERION", "min_passengers"
    )

    # --- API (evolutivo B2-cors-configurable) -----------------------------
    # Orígenes (esquema + host + puerto) a los que el navegador permite
    # llamar a la API. Por defecto, el servidor de desarrollo de Vite.
    # Al desplegar, añadir aquí la URL pública del frontend.
    CORS_ORIGINS: list[str] = _parse_csv(
        os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    )

    # --- Depuración ------------------------------------------------------
    DEBUG_MODE: bool = os.getenv("DEBUG_MODE", "false").lower() == "true"
