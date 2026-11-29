# Planificación: B5-empaquetado-pyproject

## 1. Enfoque técnico
Todo el código del sistema pasa a un único paquete `src/sgida/`, instalable, descrito en `pyproject.toml` y con las versiones fijadas en `uv.lock`. Los imports se reescriben de `from config...` a `from sgida.config...`. El proyecto se instala en modo editable (`uv sync`), así que editar un fichero en `src/` tiene efecto inmediato, igual que ahora.

## 2. Decisiones de diseño
| Decisión | Alternativas | Justificación |
|---|---|---|
| Un paquete `src/sgida/` (P1-a) | Paquetes sueltos / sin mover | Estructura estándar; sin nombres genéricos |
| `uv` + `uv.lock` (P2-a) | pip-tools / sin lock | Reproducible y rápido; `uv.lock` es multiplataforma (el mismo para Windows y el Linux de CI) |
| Rangos `>=actual,<siguiente mayor` + grupo `dev` (P3-a) | `==` en pyproject | El pyproject dice qué es compatible; el lock, qué se usa |
| `[tool.ruff]` y `[tool.pytest.ini_options]` en pyproject (P4-a) | Ficheros sueltos | Un solo fichero de configuración |
| `sgida`, `sgida-ingest`, `sgida-train` (P5-a) | `python main.py` | Comandos instalados por el paquete |
| `Settings.DATA_DIR` (P6-a) | Rutas relativas a la carpeta actual | Funciona desde cualquier carpeta; Docker define una variable |
| **Backend de construcción `uv_build`** | hatchling, setuptools | Es el que propone `uv init`; no añade otra herramienta |
| **Raíz del proyecto = `Path(__file__).parents[3]`** en `settings.py` | Carpeta actual | Con instalación editable el fichero sigue en `src/sgida/config/`, así que la raíz es fija. `.env` se busca ahí. Si algún día se instalara no editable, basta con definir `DATA_DIR` |

## 3. Mapa de ficheros
| Hoy | Después |
|---|---|
| `agents/`, `graph/`, `tools/`, `prompts/`, `config/` | `src/sgida/agents/`, `.../graph/`, `.../tools/`, `.../prompts/`, `.../config/` |
| `backend/app/api/` (app.py, routes/) | `src/sgida/api/` |
| `backend/app/services/` | `src/sgida/api/services/` |
| `backend/app/schemas.py` | `src/sgida/api/schemas.py` |
| `backend/app/cli.py` | `src/sgida/cli.py` |
| `data/data_ingestion.py` | `src/sgida/pipeline/ingestion.py` |
| `data/train_delay_model.py` | `src/sgida/pipeline/train.py` |
| `main.py`, `backend/main.py`, `backend/__init__.py`, `backend/app/__init__.py`, `data/__init__.py` | Se borran |
| `requirements.txt`, `backend/requirements.txt`, `ruff.toml`, `pytest.ini` | Se borran → `pyproject.toml` + `uv.lock` |
| `backend/README.md`, `backend/.env`, `backend/.pytest_cache` | Reviso su contenido y te propongo borrarlos o fusionarlos con los de la raíz |
| `data/` | Solo datos (Parquet, `.duckdb`, modelo, logs) |
| `tests/`, `scripts/` | Se quedan; cambian sus imports |

## 4. Cambios por módulo
### `pyproject.toml` (nuevo)
- `[project]`: `name = "sgida"`, `requires-python = ">=3.13"`, dependencias de ejecución: fastapi, uvicorn, langchain-core, langgraph, langchain-ollama, duckdb, python-dotenv, pandas, numpy, scikit-learn, joblib, rich, pydantic, httpx, typing-extensions. Se quita `langchain`. `pyarrow` solo si `fetchdf()` lo necesita (lo compruebo).
- `[dependency-groups] dev`: pytest, pytest-asyncio, pytest-cov, ruff.
- `[project.scripts]`: `sgida = "sgida.cli:main"`, `sgida-ingest = "sgida.pipeline.ingestion:main"`, `sgida-train = "sgida.pipeline.train:main"`.
- `[tool.ruff]` y `[tool.pytest.ini_options]` con el contenido actual (cobertura sobre `sgida`).
- Los techos de versión se toman de las versiones que resuelva el lock.

### `src/sgida/config/settings.py`
- `PROJECT_ROOT`, `DATA_DIR` (env `DATA_DIR`), `DB_PATH` y `DELAY_MODEL_PATH` derivados de `DATA_DIR` salvo que se definan, y `PARQUET_PATH` y `NOTIFICATIONS_LOG_DIR` nuevos.

### `pipeline/ingestion.py` y `pipeline/train.py`
- Usan `Settings.DATA_DIR`/`PARQUET_PATH`/`DB_PATH`/`DELAY_MODEL_PATH` en lugar de `Path(__file__).parent`. Cada uno expone `main()` para su comando.

### `tools/communication_tools.py`
- Logs en `Settings.NOTIFICATIONS_LOG_DIR`.

### Imports y `patch(...)`
- Script de reescritura con expresiones regulares que solo toca `from X` / `import X` / `"X.` con X en los paquetes movidos (los revisas en el diff). Después: ruff (nombres no definidos) y la suite.

### `scripts/*.py`
- Sin `sys.path.insert`: importan `sgida` instalado. `sort_parquet.py` y `make_test_db.py` usan `Settings.PARQUET_PATH`.

### `tests/`
- Imports y `patch`; `test_sql_safety.py` apunta a `src/sgida/tools`. Un test nuevo: `DATA_DIR` desde variable de entorno cambia las rutas derivadas.

### CI (`.github/workflows/ci.yml`)
- `astral-sh/setup-uv`, `uv sync --locked` (falla si el lock no coincide con el pyproject), `uv run ruff check .`, `uv run pytest --cov=sgida`.

### README
- Instalación: instalar uv, `uv sync`, `sgida-ingest`, `sgida-train`, `uv run uvicorn sgida.api.app:app --reload`, `sgida`; tests con `uv run pytest`; árbol de carpetas actualizado. El frontend apuntará al mismo puerto, así que no cambia.

### CLAUDE.md
- Rutas actualizadas si menciona las antiguas (lo reviso).

## 5. Contratos
Sin cambios en la API HTTP ni en las tools. Cambian los comandos de arranque (P5) y las rutas de import.

## 6. Plan de pruebas
1. Lo hago en la nube sobre una copia: `uv sync`, ruff, suite completa, importar cada módulo y `sgida --help`/arranque de la API.
2. En tu PC (Remote Control): instalar uv, `uv sync`, suite, `sgida-ingest` sobre los datos reales (reconstruye la BD de 2 MB en segundos), benchmark (comprueba que las rutas a datos funcionan) y arrancar la API un momento.
3. Tu validación: frontend + una consulta en el chat.

## 7. Migración en tu PC
- El `venv\` actual queda obsoleto: uv crea `.venv\`. Te paso el comando para borrar el antiguo cuando todo funcione.
- Git: los ficheros movidos cambian pocas líneas, así que `git status` debe mostrarlos como `renamed`. Te paso los comandos.

## 8. Estimación
- Tareas: 12. Ficheros tocados: unos 70 (la mayoría solo cambian los imports).
- Mayor incertidumbre: imports dentro de cadenas o funciones (lazy imports como el de `langchain_ollama`) que el script no detecte; los cubre la suite.
