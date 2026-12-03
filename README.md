# SGIDA: sistema multiagente para la gestión de retrasos aéreos

[![CI](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml/badge.svg)](https://github.com/IgnacioSZ1904/Sistema-multiagente-basado-en-LM-para-la-prediccion-y-gestion-autonoma-de-retrasos-en-vuelos/actions/workflows/ci.yml)

Un operador pregunta en lenguaje natural por un vuelo o por el estado de la red; un grafo de agentes LLM consulta 30 millones de vuelos históricos, predice el riesgo de retraso con un modelo de ML, propone cómo gestionar la disrupción y redacta la respuesta y los avisos a pasajeros.

Trabajo Fin de Grado del Grado en Ingeniería del Software, Universidad de Málaga (2026).

## Qué problema resuelve

Un retraso no se queda en un vuelo: el avión, la tripulación y los pasajeros en conexión lo arrastran a los siguientes (efecto dominó). SGIDA ayuda a un centro de control a:

- **Analizar** dónde, cuándo y por qué se producen los retrasos (aeropuertos, aerolíneas, rutas, horas, causas), con filtros combinables.
- **Predecir** para un vuelo concreto la probabilidad de retraso, los minutos esperados, la causa probable y el riesgo para las operaciones conectadas.
- **Proponer** acciones ante una disrupción según un criterio configurable (minimizar pasajeros afectados o coste operativo).
- **Comunicar** el resultado al operador y redactar, sin enviarlos, los avisos a pasajeros. La decisión final es siempre de una persona.

## Arquitectura

```mermaid
flowchart LR
    U["Operador<br/>(chat React + TS)"] -->|consulta| API["API FastAPI<br/>streaming SSE"]
    API --> S{"Supervisor híbrido<br/>LLM clasifica · reglas validan"}
    S -->|"vuelo o consulta general"| A["Agente analítico"]
    S -->|"disrupción detectada"| D["Agente de disrupciones"]
    S -->|"redactar respuesta"| C["Agente de comunicación"]
    A --> S
    D --> S
    C -->|"respuesta + borradores"| API
    A --> DB[("DuckDB<br/>30 M vuelos + agregados")]
    A --> M[["Modelo CatBoost<br/>riesgo de retraso"]]
    A -.-> LLM(["LLM: Groq u Ollama local"])
    D -.-> LLM
    C -.-> LLM
```

- **Supervisor** (LangGraph): una llamada LLM clasifica la consulta (vuelo, general o fuera de dominio) y extrae el vuelo; después, reglas deterministas deciden cada salto según el estado. Si el LLM falla, funciona solo con reglas.
- **Analítico**: consulta DuckDB con tools parametrizadas y predice con el modelo de ML. Devuelve siempre JSON estructurado.
- **Disrupciones**: evalúa alternativas de reasignación y propone acciones.
- **Comunicación**: traduce el resultado a lenguaje natural para el operador y redacta los borradores de aviso.

El detalle de cada pieza está en la [guía de desarrollo](docs/guia-desarrollo.md#arquitectura-en-detalle).

## Resultados

Medidos el 03-12-2026; se actualizarán con la evaluación final.

**Calidad del LLM** (eval set propio, métricas deterministas; informe completo en [docs/evaluacion.md](docs/evaluacion.md)):

| Modelo | Extracción exacta del vuelo: solo analítico (50 consultas) | Extracción exacta: grafo completo (20 consultas) | Latencia p50 (grafo completo) |
|---|---|---|---|
| gpt-oss-120b (Groq) | 93 % | 100 % | 2,1 s |
| gpt-oss-20b (Groq) | 74 % | 100 % | 2,5 s |
| qwen3:1.7b (Ollama, CPU) | 59 % | 82 % | 90 s |

**Modelo de predicción** (test con 2023, entrenado con 2018-2021; ver [model card](docs/model_card.md)): CatBoost, elegido entre cinco familias comparadas con MLflow. Brier 0,184 frente a 0,236 del heurístico anterior y ≈ 0,189 de predecir siempre la tasa base; ROC-AUC 0,62; 10,5 ms por vuelo en CPU.

**Datos**: las consultas exploratorias bajaron de 1,6 s a 0,18 s en total gracias a tablas agregadas precalculadas en DuckDB.

## Decisiones técnicas destacadas

Cada decisión se tomó comparando alternativas; el análisis completo está en su carpeta de `docs/features/`.

| Decisión | Por qué | Evolutivo |
|---|---|---|
| Supervisor híbrido: el LLM clasifica, las reglas validan | Entiende consultas libres sin perder un flujo predecible y comprobable | [B11](docs/features/B11-supervisor-hibrido/) |
| SQL siempre parametrizado en las tools | Los argumentos los escribe el LLM: evita inyección SQL | [B1](docs/features/B1-sql-parametrizado/) |
| DuckDB sobre Parquet + tablas agregadas | 30 M de filas sin servidor de BD; consultas generales en milisegundos | [B4](docs/features/B4-datos-vista-agregados/), [B23](docs/features/B23-filtros-tools-exploratorias/) |
| Comparar cinco familias de modelos con MLflow y una regla fijada antes de entrenar | Elegir el modelo por datos (Brier, tamaño, latencia), no por costumbre | [B7](docs/features/B7-comparacion-modelos-mlflow/) |
| Eval set propio del LLM, aparte de los tests | Los tests simulan el LLM; la calidad real se mide con métricas deterministas | [B10](docs/features/B10-evaluacion-llm/) |
| Proveedor LLM configurable: Groq por defecto, Qwen local en CPU | Rapidez en la nube o privacidad total en local, sin tocar código | [B13](docs/features/B13-proveedor-llm-configurable/), [B14](docs/features/B14-qwen-local-cpu/) |
| Normalizar los argumentos del LLM antes de cada tool | «Southwest», «DFW» u «11 PM» se traducen al formato de la BD; si hay ambigüedad, se pregunta en vez de adivinar | [B15](docs/features/B15-normalizar-entradas/) |
| Menos llamadas y prompts más cortos | −53 % de tokens en la prueba de humo, sin perder calidad | [B16](docs/features/B16-reducir-tokens/) |
| Streaming (SSE) e historial persistente | El operador ve el progreso de cada agente en vez de esperar sin respuesta | [B6](docs/features/B6-streaming-historial/) |
| Frontend TypeScript con tipos generados del OpenAPI | Si el backend cambia un contrato, falla la compilación o un test | [B9](docs/features/B9-frontend-typescript/) |
| CI con GitHub Actions y empaquetado con uv | Tests y linter en cada push; entorno reproducible con `uv.lock` | [B3](docs/features/B3-ci-github-actions/), [B5](docs/features/B5-empaquetado-pyproject/) |

## Stack

- **Backend**: Python 3.13, LangGraph + LangChain, FastAPI (SSE), Pydantic.
- **LLM**: Groq (gpt-oss) u Ollama (Qwen3) en local.
- **Datos y ML**: DuckDB sobre Parquet, CatBoost, scikit-learn, MLflow.
- **Frontend**: React + TypeScript + Vite, Vitest.
- **Calidad**: pytest, ruff, GitHub Actions; dependencias con uv.

## Inicio rápido

Requisitos: [uv](https://docs.astral.sh/uv/), Node.js 22.12+, una clave gratuita de [Groq](https://console.groq.com/keys) y el dataset [Flight Delay (Kaggle)](https://www.kaggle.com/datasets/arvindnagaonkar/flight-delay) guardado como `data/Flight_Delay.parquet`.

```powershell
uv sync
copy .env.example .env          # y pon tu GROQ_API_KEY
uv run python scripts\sort_parquet.py
uv run sgida-ingest             # prepara la base de datos (una sola vez)
uv run uvicorn sgida.api.app:app --reload
```

En otra terminal:

```powershell
cd frontend
npm install
npm run dev                     # http://localhost:5173
```

El modelo de predicción ya viene entrenado. Para usar Ollama en local, la CLI, los tests, el eval set o reentrenar el modelo, ver la [guía de desarrollo](docs/guia-desarrollo.md).

## Estructura del repositorio

```
src/sgida/
  agents/       Agentes del grafo (analítico, disrupciones, comunicación) y clasificador de intención
  graph/        Estado compartido, supervisor y ensamblaje del grafo
  tools/        Tools que consultan DuckDB y normalización de sus argumentos
  prompts/      Prompts de sistema de cada agente
  ml/           Features y predicción del modelo de retrasos
  api/          API FastAPI (rutas, schemas, servicios)
  pipeline/     Ingesta de datos (sgida-ingest) y entrenamiento (sgida-train)
  evaluation/   Eval set del LLM (sgida-eval)
  config/       Configuración, LLM y acceso a DuckDB
  cli.py        Chat por terminal (sgida)
frontend/       Interfaz React + TypeScript (chat y panel de estado)
models/         Modelo de predicción publicado
data/           Parquet, base de datos DuckDB y logs (no versionados)
evals/          Consultas del eval set
tests/          Tests unitarios y de integración
scripts/        Utilidades (benchmark, ordenar el Parquet, muestra de tests)
docs/           Guía, evaluación, model card y un análisis por evolutivo (features/)
```

## Limitaciones

- **No es tiempo real**: trabaja con datos históricos de 2018-2023; no conoce el tiempo meteorológico ni el estado de la flota del día.
- **Solo vuelos nacionales de EE. UU.** (datos públicos del BTS).
- **El modelo aporta poco sobre la tasa base**: mejora el Brier un 3 %. Con solo aerolínea, ruta, fecha y hora, el retraso es difícil de predecir.
- **Las notificaciones son simuladas**: se redactan y se registran, no se envían.
- **En local es lento**: con Ollama en CPU una consulta completa tarda en torno a 1,5-3 minutos.
- **El eval set es pequeño** (56 consultas) y lo ha escrito el autor.

## Metodología

Cada cambio se ha desarrollado como un evolutivo documentado: análisis con alternativas, decisión, plan, tareas, implementación con tests y bitácora. Ver [docs/metodologia.md](docs/metodologia.md).

## Autor y licencia

**Ignacio Segovia**, Trabajo Fin de Grado, Grado en Ingeniería del Software, Universidad de Málaga.

Todos los derechos reservados. Al ser un Trabajo Fin de Grado, la propiedad intelectual de este proyecto corresponde también a la Universidad de Málaga, por lo que no se publica con una licencia abierta: el código está disponible para consulta, pero no puede usarse, copiarse ni modificarse sin permiso. Ver [LICENSE](LICENSE).
