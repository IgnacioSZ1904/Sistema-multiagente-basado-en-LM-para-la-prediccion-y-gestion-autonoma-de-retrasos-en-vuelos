# SGIDA — Sistema Multiagente para la Gestión Autónoma de Retrasos en el Tráfico Aéreo

[![CI](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml/badge.svg)](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml)

## 📌 Descripción del proyecto

Este repositorio contiene el Trabajo de Fin de Grado (TFG) centrado en el diseño y desarrollo de un sistema multiagente basado en un Modelo de Lenguaje (LLM) local (Ollama). El objetivo es mitigar el impacto operativo de los retrasos aéreos, un problema que genera un efecto dominó en la red aeroportuaria.

El sistema analiza el histórico de vuelos, predice retrasos y su impacto sobre operaciones conectadas, y propone respuestas de forma autónoma, usando como base de conocimiento un dataset real de vuelos comerciales en EE. UU. (BTS/Kaggle).

## 🧠 Arquitectura del sistema multiagente

El núcleo es un grafo de agentes (LangGraph) coordinados por un supervisor determinista:

- **Supervisor** (`src/sgida/graph/supervisor.py`): decide a qué agente salta el flujo en cada paso. Es 100% determinista (sin LLM) — las reglas de routing dependen solo de qué campos del estado ya están rellenos.
- **Agente Analítico** (`src/sgida/agents/analytical_agent.py`): procesa el histórico de vuelos (DuckDB) para detectar patrones de retraso (rutas, aeropuertos, franjas horarias, causas) y, ante una consulta de vuelo concreto, calcula estadísticas históricas y predice el retraso esperado y su impacto en operaciones conectadas (cascade risk). La predicción usa un modelo Random Forest (scikit-learn) entrenado sobre el histórico completo (`src/sgida/pipeline/train.py`), con un heurístico SQL como respaldo automático si el modelo no está disponible — ver `docs/features/06-prediccion-ml-real/`. Devuelve siempre JSON estructurado, nunca lenguaje natural.
- **Agente de Gestión de Disrupciones** (`src/sgida/agents/disruption_agent.py`): ante una disrupción detectada, evalúa alternativas de reasignación según un criterio configurable (minimizar pasajeros afectados o coste operativo) y propone acciones concretas.
- **Agente de Comunicación** (`src/sgida/agents/communication_agent.py`): traduce las decisiones del sistema a lenguaje natural para el operador, y redacta (sin enviar) borradores de notificación para operador y pasajeros afectados.

## ⚙️ Funcionalidades principales

- Análisis exploratorio automatizado de causas, aeropuertos y rutas con mayor incidencia de retrasos.
- Predicción de retrasos en tiempo real y estimación de su impacto sobre operaciones conectadas.
- Generación autónoma de propuestas de actuación, con criterio configurable (pasajeros afectados vs. coste operativo).
- Interfaz conversacional (chat) para interactuar con el sistema en lenguaje natural.
- Panel de estado (dashboard) con vuelos en riesgo, decisiones del sistema y métricas de rendimiento global.

## 🛠️ Stack tecnológico

- **Backend**: Python, FastAPI, LangChain + LangGraph, Ollama (LLM local).
- **Datos**: DuckDB sobre un dataset histórico de vuelos (Parquet).
- **Frontend**: React + Vite.
- **Tests**: pytest.

---

## 🚀 Guía de inicio rápido

### 1. Requisitos previos

- [uv](https://docs.astral.sh/uv/) (gestiona Python 3.13, el entorno virtual y las dependencias). En Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Node.js 18+ (para el frontend)
- [Ollama](https://ollama.com) instalado y corriendo localmente
- El dataset [Flight Delay (Kaggle)](https://www.kaggle.com/datasets/arvindnagaonkar/flight-delay) descargado como `data/Flight_Delay.parquet` (no se sube al repositorio, ver `.gitignore`)

Descarga el modelo de Ollama que vayas a usar (por defecto `llama3.1`):

```powershell
ollama pull llama3.1
```

### 2. Backend — instalación y datos

```powershell
uv sync

copy .env.example .env

uv run python scripts\sort_parquet.py
uv run sgida-ingest
```

`uv sync` crea el entorno virtual `.venv\` e instala el proyecto con las versiones exactas de `uv.lock` (las dependencias se declaran en `pyproject.toml`). Cualquier comando del proyecto se ejecuta con `uv run <comando>`, sin activar el entorno.

`sort_parquet.py` reordena el Parquet por ciudad de origen y mes, para que las consultas de un vuelo concreto lean solo los bloques que necesitan (de ~750 ms a ~30 ms). `sgida-ingest` lo valida y construye `data/analytical_db.duckdb` (~2 MB): una vista `flights` sobre el Parquet, sin copiarlo, y tablas agregadas para las consultas generales (de 70-300 ms a 1-3 ms). Ver `docs/features/B4-datos-vista-agregados/`. Es un paso único: solo hace falta repetirlo si cambia el dataset o se mueve el proyecto de carpeta (la vista guarda la ruta absoluta del Parquet).

Con la base de datos ya creada, entrena el modelo predictivo de retrasos (evolutivo `prediccion-ml-real`):

```powershell
uv run sgida-train
```

Este script entrena, sobre `data/analytical_db.duckdb`, un regresor y un clasificador (scikit-learn) que sustituyen al heurístico SQL como fuente de `delay_prediction`, y guarda el artefacto en `data/models/delay_model.joblib` (no versionado en git). Es también un paso único: solo hace falta repetirlo si cambia el dataset o si se quiere reentrenar con otros hiperparámetros. Si no se ejecuta (o el artefacto no existe), `analytical_agent` cae automáticamente al heurístico SQL anterior — el sistema funciona igualmente, solo que sin el modelo entrenado. Métricas y proceso de evaluación documentados en `docs/features/06-prediccion-ml-real/model_evaluacion.md`.

Revisa `.env` y ajusta lo que necesites (modelo de Ollama, umbral de disrupción, criterio de optimización por defecto, ruta del modelo predictivo, etc.) — ver `.env.example` para todas las variables disponibles.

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

La suite es autónoma: no necesita Ollama ni el dataset completo. Los tests `requires_db` usan una muestra real del dataset (`tests/fixtures/flights_sample.parquet`, regenerable con `scripts/make_test_db.py`) que se carga en una DuckDB temporal, y los tests de agentes simulan el LLM y la disponibilidad de Ollama.

Linter y cobertura, igual que en CI (`.github/workflows/ci.yml`, se ejecuta en cada push y pull request):

```powershell
uv run ruff check .
uv run pytest --cov=sgida --cov-report=term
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
data/               Solo datos: Parquet, base de datos DuckDB, modelo y logs (no versionados)
scripts/            Utilidades de desarrollo (benchmark, muestra de tests, ordenar el Parquet)
frontend/           Interfaz React (chat + panel de estado)
tests/              Suite de tests (unit/ e integration/)
docs/features/      Documentación de cada evolutivo
pyproject.toml      Dependencias, comandos y configuración de ruff y pytest
uv.lock             Versiones exactas de todas las dependencias
```

## 🔄 Metodología

El desarrollo de evolutivos (nuevas funcionalidades, refactors significativos) sigue la metodología descrita en [`AGENTS.md`](AGENTS.md): análisis → planificación → desglose de tareas → ejecución iterativa → cierre, con trazabilidad completa en `docs/features/<evolutivo>/`.
