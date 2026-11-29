# Análisis: B5-empaquetado-pyproject

## 1. Petición original
> B5 del backlog: "`src/` + `pyproject.toml` + fijar versiones."

## 2. Objetivo
Que el proyecto se instale y se ejecute igual en cualquier máquina (tu PC, CI, Docker en B8) con las mismas versiones de todo, y que su estructura sea la que un revisor espera ver en un proyecto Python profesional.

## 3. Estado actual del proyecto

### 3.1 Estructura
```
agents/  graph/  tools/  prompts/  config/     ← código del sistema, en la raíz
backend/app/  (api, services, cli)             ← más código, con otro nivel de carpetas
data/   data_ingestion.py, train_delay_model.py ← código mezclado con 3,4 GB de datos
main.py, backend/main.py                       ← dos puntos de entrada
requirements.txt → -r backend/requirements.txt
ruff.toml, pytest.ini                          ← configuración repartida
```
Funciona porque siempre ejecutas desde la raíz: Python añade la carpeta actual al `sys.path` y encuentra `config`, `tools`, etc. Desde otra carpeta, o instalado, no funcionaría.

### 3.2 Conceptos
- **`pyproject.toml`**: el fichero estándar (PEP 621) que describe un proyecto Python: nombre, versión, dependencias, puntos de entrada y la configuración de herramientas (ruff, pytest). Sustituye a `requirements.txt` + `setup.py` + ficheros sueltos.
- **Layout `src/`**: el código va en `src/<paquete>/`. Así los tests prueban el paquete *instalado* y no "lo que haya en la carpeta actual", lo que destapa ficheros olvidados o imports que solo funcionan por casualidad. Es la estructura que recomienda la guía oficial de empaquetado de Python.
- **Rango vs. versión fijada vs. lock**: `langchain-core>=0.3.0` acepta cualquier versión futura. Un *lock file* guarda la versión exacta de cada paquete, también de los indirectos (unos 100), para reproducir el mismo entorno.

### 3.3 Problemas encontrados
| Problema | Evidencia | Por qué importa |
|---|---|---|
| Rangos sin techo | `requirements.txt` pide `langchain-core>=0.3.0`, `langgraph>=0.2.0`; un entorno nuevo instala hoy `langchain-core 1.8.5`, `langgraph 1.2.24`, `pandas 3.1.1` (dos versiones mayores por encima) | Una versión mayor nueva puede romper CI o tu PC sin que cambie tu código |
| Dependencia sin usar | `langchain` (el metapaquete) no se importa en ningún sitio; solo se usa `langchain_core` | Instala decenas de paquetes de más |
| Dependencias usadas sin declarar | `numpy`, `joblib`, `typing_extensions` se importan directamente pero solo llegan como dependencias de otras | Si `scikit-learn` dejara de traerlas, se rompería |
| Dependencias de desarrollo mezcladas | `pytest`, `ruff`, `pytest-cov` en el mismo fichero que `fastapi` | Una imagen Docker de producción (B8) llevaría las herramientas de test |
| Paquetes con nombres genéricos | `config`, `data`, `tools`, `graph` en la raíz | Si se instalaran, chocarían con otras librerías con esos nombres |
| Rutas calculadas con `__file__` | `settings.py` (`.env`), `data_ingestion.py` y `train_delay_model.py` (carpeta de datos), `communication_tools.py` (logs) | Al mover el código cambian; hay que centralizarlas |

### 3.4 Tamaño del cambio
40 ficheros importan los paquetes de la raíz y los tests tienen 65 rutas de `patch("agents....")`. Es un cambio mecánico (buscar y reemplazar), pero toca casi todo el repo. La suite (261 tests) es la red de seguridad.

**Importante:** haz antes el commit de B4. Si no, el diff de B5 se mezcla con el de B4.

## 4. Alcance
### Dentro de alcance
- `pyproject.toml` con metadatos, dependencias (de ejecución y de desarrollo por separado) y configuración de ruff y pytest.
- Lock file con versiones exactas.
- Mover el código a `src/` (según P1) y actualizar imports, `patch(...)`, scripts, CI y README.
- Rutas de datos centralizadas en `Settings`.
- Puntos de entrada de consola (según P5).

### Fuera de alcance
- Reglas de estilo de ruff y formateo → aparte, si lo decides.
- Docker → B8. Frontend → B9.
- Publicar el paquete en PyPI (no aporta nada aquí).

## 5. Riesgos
| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| Un import o un `patch` mal reescrito | Alta | Medio | Suite completa + ruff (detecta nombres no definidos) + `python -c "import ..."` de cada módulo |
| Git no detecte los ficheros como movidos y se pierda el historial | Baja | Medio | Los imports cambian pocas líneas por fichero, así que git detecta el renombrado (>50 % de similitud). Lo compruebas con `git status` |
| Tu `venv` actual deje de servir | Segura | Bajo | Se recrea con un comando (lo ejecuto yo) |
| Rutas a `data/` rotas al ejecutar desde otra carpeta | Media | Medio | P6 + test |

## 6. Preguntas abiertas (decisiones tuyas)
- [x] **P1. Estructura.** (a) **Un solo paquete `src/sgida/`**: `agents`, `graph`, `tools`, `prompts`, `config`, `api` (lo que hoy es `backend/app`) y `pipeline` (ingesta y entrenamiento, que salen de `data/`). Los imports pasan a `from sgida.config.settings import Settings`. `data/` queda solo para datos. (b) `src/` con los paquetes sueltos (`src/agents`, `src/config`...): no cambian los imports, pero mantiene los nombres genéricos del punto 3.3. (c) Sin mover nada, solo `pyproject.toml`. *Recomiendo (a)*: es la estructura estándar, elimina la doble carpeta `backend/app` y separa código de datos. Coste: el cambio mecánico del punto 3.4. → **Decidido: (a).**
- [x] **P2. Gestor de dependencias y lock.** (a) **`uv`**: herramienta de Astral (los de ruff), hoy la más extendida en proyectos nuevos. `uv sync` crea el `venv` e instala desde `uv.lock` en segundos; CI usa la acción oficial `astral-sh/setup-uv`. (b) `pip` + `pip-tools`: `pip-compile` genera un `requirements.txt` con versiones exactas desde `pyproject.toml`. Más clásico, más lento. (c) Sin lock: solo rangos con techo en `pyproject.toml`. *Recomiendo (a)*: reproducible, rápido y una línea de CV reconocible. Requiere instalar `uv` una vez en tu PC (un comando). → **Decidido: (a).**
- [x] **P3. Rangos en `pyproject.toml`.** (a) **Compatibles con la versión actual y con techo en la siguiente mayor** (`langchain-core>=1.8,<2`); el lock fija la versión exacta. (b) Versiones exactas (`==`) en `pyproject.toml`. *Recomiendo (a)*: es la convención (el `pyproject` dice qué versiones son compatibles y el lock, cuál usas). Además: quitar `langchain`, declarar `numpy` y `joblib`, y `pytest`/`ruff`/`pytest-cov`/`pytest-asyncio` en un grupo `dev`. → **Decidido: (a).**
- [x] **P4. Configuración de herramientas.** (a) **`ruff.toml` y `pytest.ini` dentro de `pyproject.toml`** (`[tool.ruff]`, `[tool.pytest.ini_options]`) y se borran. (b) Dejarlos como están. *Recomiendo (a)*: un solo fichero de configuración; ya lo anunciaba el comentario de `ruff.toml`. → **Decidido: (a).**
- [x] **P5. Puntos de entrada.** (a) **Comandos de consola** en `[project.scripts]`: `sgida` (CLI de chat), `sgida-ingest` (ingesta), `sgida-train` (entrenamiento). La API se arranca con `uvicorn sgida.api.app:app`. Se borran `main.py` y `backend/main.py`. (b) Mantener `python main.py`, `python data\data_ingestion.py`... *Recomiendo (a)*: son los comandos que pondría el README de cualquier proyecto instalable. `sort_parquet.py`, `make_test_db.py` y `benchmark_tools.py` siguen en `scripts/` (son utilidades de desarrollo). → **Decidido: (a).**
- [x] **P6. Rutas de datos.** (a) **`Settings.DATA_DIR`** (variable de entorno, por defecto `<raíz del proyecto>/data`) y de ella salen la BD, el Parquet, el modelo y los logs de notificaciones; `DB_PATH` y `DELAY_MODEL_PATH` siguen pudiendo sobrescribirse. (b) Rutas relativas a la carpeta desde la que ejecutes, como hoy. *Recomiendo (a)*: el comando funciona desde cualquier carpeta y Docker (B8) solo tendrá que definir `DATA_DIR`. → **Decidido: (a).**

## 7. Criterios de aceptación
- [x] `uv sync` (o el equivalente de P2) en una carpeta limpia deja el proyecto listo, con las versiones del lock.
- [x] Ningún código de Python fuera de `src/` salvo `tests/` y `scripts/`.
- [x] Suite completa y `ruff check .` en verde, en tu PC y en CI.
- [x] La API, la CLI y la ingesta arrancan con los comandos nuevos y el README los documenta.
- [x] `requirements.txt`, `backend/requirements.txt`, `ruff.toml` y `pytest.ini` eliminados (si P2-a y P4-a).
