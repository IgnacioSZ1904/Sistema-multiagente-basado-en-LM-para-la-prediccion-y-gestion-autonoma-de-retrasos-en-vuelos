# SGIDA — Sistema Multiagente para la Gestión Autónoma de Retrasos en el Tráfico Aéreo

[![CI](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml/badge.svg)](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml)

## 📌 Descripción del proyecto

Este repositorio contiene el Trabajo de Fin de Grado (TFG) centrado en el diseño y desarrollo de un sistema multiagente basado en un Modelo de Lenguaje (LLM), en la nube (Groq) o 100 % local (Ollama). El objetivo es mitigar el impacto operativo de los retrasos aéreos, un problema que genera un efecto dominó en la red aeroportuaria.

El sistema analiza el histórico de vuelos, predice retrasos y su impacto sobre operaciones conectadas, y propone respuestas de forma autónoma, usando como base de conocimiento un dataset real de vuelos comerciales en EE. UU. (BTS/Kaggle).

## 🧠 Arquitectura del sistema multiagente

El núcleo es un grafo de agentes (LangGraph) coordinados por un supervisor determinista:

- **Supervisor** (`src/sgida/graph/supervisor.py`): decide a qué agente salta el flujo en cada paso. Es híbrido (B11): en la primera pasada una llamada LLM clasifica la consulta (`general`, `vuelo` o `fuera_de_dominio`) y extrae el vuelo si lo hay; después, reglas deterministas validan cada salto según qué campos del estado ya están rellenos. Con un vuelo completo el analítico consulta su histórico directamente, sin bucle ReAct; con una consulta general solo ve las tools exploratorias; y una consulta fuera de dominio recibe una respuesta fija sin pasar por el LLM. Si el clasificador falla, o con `SUPERVISOR_MODE=deterministic` en `.env`, el supervisor funciona solo con reglas, como antes de B11.
- **Agente Analítico** (`src/sgida/agents/analytical_agent.py`): procesa el histórico de vuelos (DuckDB) para detectar patrones de retraso (rutas, aeropuertos, franjas horarias, causas) y, ante una consulta de vuelo concreto, calcula estadísticas históricas y predice el retraso esperado y su impacto en operaciones conectadas (cascade risk). La predicción usa un modelo de gradient boosting ya entrenado y publicado en el repositorio (`models/delay_model.joblib`, elegido entre cinco familias comparadas con MLflow), con un heurístico SQL como respaldo automático si el modelo no está o la ruta no tiene historial — ver `docs/model_card.md` y `docs/features/B7-comparacion-modelos-mlflow/`. Devuelve siempre JSON estructurado, nunca lenguaje natural.
- **Agente de Gestión de Disrupciones** (`src/sgida/agents/disruption_agent.py`): ante una disrupción detectada, evalúa alternativas de reasignación según un criterio configurable (minimizar pasajeros afectados o coste operativo) y propone acciones concretas.
- **Agente de Comunicación** (`src/sgida/agents/communication_agent.py`): traduce las decisiones del sistema a lenguaje natural para el operador, y redacta (sin enviar) borradores de notificación para operador y pasajeros afectados.

## ⚙️ Funcionalidades principales

- Análisis exploratorio automatizado de causas, aeropuertos y rutas con mayor incidencia de retrasos.
- Predicción de retrasos en tiempo real y estimación de su impacto sobre operaciones conectadas.
- Generación autónoma de propuestas de actuación, con criterio configurable (pasajeros afectados vs. coste operativo).
- Interfaz conversacional (chat) para interactuar con el sistema en lenguaje natural.
- Panel de estado (dashboard) con vuelos en riesgo, decisiones del sistema y métricas de rendimiento global.

## 🛠️ Stack tecnológico

- **Backend**: Python, FastAPI, LangChain + LangGraph; LLM con Groq (por defecto) u Ollama (local).
- **Datos**: DuckDB sobre un dataset histórico de vuelos (Parquet).
- **Frontend**: React + Vite.
- **Tests**: pytest.

---

## 🚀 Guía de inicio rápido

### 1. Requisitos previos

- [uv](https://docs.astral.sh/uv/) (gestiona Python 3.13, el entorno virtual y las dependencias). En Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Node.js 22.12+ (para el frontend)
- Un LLM, a elegir con `LLM_PROVIDER` en `.env`:
  - **Groq** (por defecto): crea una clave gratuita en [console.groq.com/keys](https://console.groq.com/keys) y ponla en `GROQ_API_KEY`. Cada consulta tarda segundos. Las preguntas y los resultados de las consultas se envían a Groq (EE. UU.); la interfaz lo avisa.
  - **Ollama** (`LLM_PROVIDER=ollama`): [Ollama](https://ollama.com) instalado y corriendo. Todo se queda en tu máquina, pero en CPU cada consulta tarda minutos.
- El dataset [Flight Delay (Kaggle)](https://www.kaggle.com/datasets/arvindnagaonkar/flight-delay) descargado como `data/Flight_Delay.parquet` (no se sube al repositorio, ver `.gitignore`)

Solo si usas Ollama, descarga el modelo (por defecto `qwen3:1.7b`, elegido para CPU con `scripts/benchmark_llm.py`: completa una consulta con disrupción en unos 2,8 min; resultados en `docs/benchmark_llm.md`):

```powershell
ollama pull qwen3:1.7b
```

**Ollama en CPU (sin GPU dedicada).** SGIDA ya fija lo que depende de él (`.env`): hilos = núcleos físicos (`OLLAMA_NUM_THREAD=0`), contexto de 4.096 tokens (`OLLAMA_NUM_CTX`), sin modo de razonamiento (`OLLAMA_REASONING=false`), modelo en memoria 30 min (`OLLAMA_KEEP_ALIVE`) y timeout de 300 s (`OLLAMA_REQUEST_TIMEOUT`). Además, se pueden probar estas variables del **servidor** de Ollama (variables de entorno de Windows; reinicia Ollama tras cambiarlas) y comparar con el benchmark:

- `OLLAMA_FLASH_ATTENTION=1` y `OLLAMA_KV_CACHE_TYPE=q8_0`: menos memoria y, a veces, más velocidad.
- Backend Vulkan para usar la GPU integrada (Intel Iris Xe): experimental; mídelo antes de dejarlo activo.

### 2. Backend — instalación y datos

```powershell
uv sync

copy .env.example .env

uv run python scripts\sort_parquet.py
uv run sgida-ingest
```

`uv sync` crea el entorno virtual `.venv\` e instala el proyecto con las versiones exactas de `uv.lock` (las dependencias se declaran en `pyproject.toml`). Cualquier comando del proyecto se ejecuta con `uv run <comando>`, sin activar el entorno.

`sort_parquet.py` reordena el Parquet por ciudad de origen y mes, para que las consultas de un vuelo concreto lean solo los bloques que necesitan (de ~750 ms a ~30 ms). `sgida-ingest` lo valida y construye `data/analytical_db.duckdb` (~2 MB): una vista `flights` sobre el Parquet, sin copiarlo, y tablas agregadas para las consultas generales (de 70-300 ms a 1-3 ms). Ver `docs/features/B4-datos-vista-agregados/`. Es un paso único: solo hace falta repetirlo si cambia el dataset o se mueve el proyecto de carpeta (la vista guarda la ruta absoluta del Parquet).

Desde B23 hay además una tabla `agg_cube` (por aerolínea, origen, destino, mes y hora) con la que las tools exploratorias admiten filtros opcionales: «horas con más retraso en Atlanta», «la peor aerolínea en diciembre». Si tu BD es anterior, regenérala con `uv run sgida-ingest`; la API avisa en el log si falta la tabla.

El modelo predictivo de retrasos **ya viene entrenado** en `models/delay_model.joblib`: no hace falta entrenar para usar la API. Cómo se entrenó, sus métricas y sus límites están en `docs/model_card.md`.

Para reentrenarlo (opcional; solo si cambia el dataset o se quieren probar otros parámetros):

```powershell
uv sync --group train                     # mlflow, lightgbm, catboost, matplotlib
uv run sgida-train --sample-rows 50000    # prueba rápida (no toca el modelo publicado)
uv run sgida-train                        # entrenamiento completo: compara 5 familias y publica la ganadora
uv run --group train mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db   # ver los experimentos en http://127.0.0.1:5000
```

`sgida-train` compara el heurístico, regresión logística, Random Forest, LightGBM y CatBoost con un split temporal (entrena 2018-2021, valida 2022, evalúa 2023), elige la de menor Brier que cumpla tamaño < 100 MB y latencia < 50 ms, y regenera `models/delay_model.joblib`, `docs/model_card.md` y `docs/img/calibration.png`. Ver `docs/features/B7-comparacion-modelos-mlflow/`.

Revisa `.env` y ajusta lo que necesites (proveedor y modelo del LLM, umbral de disrupción, criterio de optimización por defecto, ruta del modelo predictivo, etc.) — ver `.env.example` para todas las variables disponibles.

### 3. Levantar el backend (API)

```powershell
uv run uvicorn sgida.api.app:app --reload
```

La API queda disponible en `http://127.0.0.1:8000` (documentación interactiva en `http://127.0.0.1:8000/docs`). Endpoints principales, todos bajo `/api`:

| Endpoint | Para qué |
|---|---|
| `GET /health` | Estado del backend |
| `POST /query` | Ejecuta una consulta y devuelve el resultado al terminar |
| `POST /query/stream` | Igual, pero emite el progreso con Server-Sent Events (`start`, `agent_start`, `agent_end`, `final`, `error`, `ping`) |
| `GET /conversations`, `GET /conversations/{id}` | Historial de conversaciones |
| `POST /drafts/{id}/send` | Envía (simulado) un borrador de notificación y lo marca como enviado |
| `GET /dashboard` | Métricas y actividad para el panel de estado |
| `POST /notifications/send` | Envía (simulada) una notificación cualquiera |

Las conversaciones se guardan en `data/sgida.db` (SQLite, se crea solo; ruta configurable con `APP_DB_PATH`). Si el navegador se cierra a mitad de una consulta, el backend la termina y la guarda.

### 4. Levantar el frontend

En otra terminal:

```powershell
cd frontend
npm install
npm run dev
```

Vite sirve el frontend en `http://localhost:5173` (por defecto), con dos pestañas: **Chat** (consulta en lenguaje natural + selector de criterio de optimización) y **Panel de estado** (métricas y actividad reciente). El frontend espera el backend en `http://127.0.0.1:8000/api` (ver `frontend/src/api.js`).

### 5. Alternativa: CLI sin frontend

Para probar el sistema por terminal sin levantar API ni frontend:

```powershell
uv run sgida
```

### 6. Ejecutar los tests

```powershell
uv run pytest
```

La suite es autónoma: no necesita Ollama ni el dataset completo. Los tests `requires_db` usan una muestra real del dataset (`tests/fixtures/flights_sample.parquet`, regenerable con `scripts/make_test_db.py`) que se carga en una DuckDB temporal, y los tests de agentes simulan el LLM y su disponibilidad (ningún test llama a Groq ni a Ollama).

Linter y cobertura, igual que en CI (`.github/workflows/ci.yml`, se ejecuta en cada push y pull request):

```powershell
uv run ruff check .
uv run pytest --cov=sgida --cov-report=term
```

### 7. Evaluar la calidad del LLM (eval set)

Los tests simulan el LLM; para medir el modelo real hay un eval set de 53 consultas (`evals/dataset.jsonl`: las 50 de B10 y 3 encadenadas de B16) y el comando `sgida-eval`, que puntúa con métricas deterministas y registra cada ejecución en MLflow (experimento `sgida-eval`). Gasta cuota de Groq, así que no va en CI.

```powershell
uv run sgida-eval gold                                              # is_disruption esperado, con el modelo ML
uv run sgida-eval run --model openai/gpt-oss-120b --stage extraction  # solo el agente analítico (53 consultas)
uv run sgida-eval run --model openai/gpt-oss-120b --stage full        # grafo completo (20 consultas)
uv run sgida-eval run --model qwen3:1.7b --provider ollama --stage full
uv run sgida-eval run --model openai/gpt-oss-120b --stage intent     # solo el clasificador del supervisor (53 consultas)
uv run sgida-eval report                                            # escribe docs/evaluacion.md
```

`run` se puede interrumpir y relanzar: continúa donde lo dejó. Resultados y conclusiones en [`docs/evaluacion.md`](docs/evaluacion.md).

Opciones de `run`:
- `--tag b15`: guarda los resultados en `<modelo>@b15_<etapa>.jsonl` para comparar versiones del código sin pisar los runs anteriores.
- `--dataset formatos`: usa los 15 casos de `evals/dataset_formatos.jsonl`, con códigos IATA, nombres comerciales y horas como «11 PM».

La etapa `intent` (B11) mide si el supervisor clasifica bien cada consulta (columna «Intención» del informe) y el vuelo que extrae, con una sola llamada LLM por consulta.

Ahorro de tokens (B16): si el supervisor ve que la consulta no encadena consultas (columna «Encadenada»), el analítico no repite la llamada al LLM tras ejecutar las tools. Además, la tool de cascada solo se llama en código, las descripciones de las tools y el prompt de comunicación son más cortos y comunicación recibe el estado en JSON compacto. `tests/unit/test_prompt_sizes.py` avisa si los prompts vuelven a crecer.

### 8. Normalización de las entradas de las tools

El LLM escribe los argumentos de las tools de vuelo y no siempre en el formato de la BD. Antes de ejecutar cada tool, `src/sgida/tools/normalization.py` los traduce:
- «Southwest» o «SW» → `WN`;
- «DFW» → `Dallas/Fort Worth, TX`;
- «11 PM» → `23:00`.

Si un valor es ambiguo («Dallas») o no existe, devuelve el error al LLM con las opciones válidas en vez de adivinar. También descarta el mes o la hora que la consulta no menciona. Las ciudades y aerolíneas válidas se leen de la BD. La tabla IATA → ciudad (`src/sgida/data/airports_iata.csv`) se genera desde el lookup oficial de BTS:

```powershell
uv run python scripts/build_airport_lookup.py
```

---

## 📂 Estructura relevante del repositorio

```
src/sgida/          Paquete Python del sistema
  agents/           Nodos LangGraph de cada agente (analítico, disrupción, comunicación)
  graph/            Estado compartido, supervisor y ensamblaje del grafo
  prompts/          Prompts de sistema de cada agente
  tools/            Herramientas (@tool) que consultan DuckDB o simulan notificaciones
  config/           Configuración (Settings, rutas de datos, LLM) y acceso a DuckDB (db.py)
  api/              API FastAPI (rutas, schemas, servicios)
  pipeline/         Ingesta del Parquet (sgida-ingest) y entrenamiento del modelo (sgida-train)
  cli.py            Chat por terminal (sgida)
models/             Modelo de retrasos publicado (delay_model.joblib, versionado)
data/               Solo datos: Parquet, base de datos DuckDB y logs (no versionados)
scripts/            Utilidades de desarrollo (benchmark, muestra de tests, ordenar el Parquet)
frontend/           Interfaz React (chat + panel de estado)
tests/              Suite de tests (unit/ e integration/)
docs/features/      Documentación de cada evolutivo
pyproject.toml      Dependencias, comandos y configuración de ruff y pytest
uv.lock             Versiones exactas de todas las dependencias
```

## 🔄 Metodología

El desarrollo de evolutivos (nuevas funcionalidades, refactors significativos) sigue la metodología descrita en [`AGENTS.md`](AGENTS.md): análisis → planificación → desglose de tareas → ejecución iterativa → cierre, con trazabilidad completa en `docs/features/<evolutivo>/`.
