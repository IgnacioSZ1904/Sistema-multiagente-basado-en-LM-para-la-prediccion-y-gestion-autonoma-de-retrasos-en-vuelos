# Devlog: B5-empaquetado-pyproject

## 2026-11-28/29 — Ejecución completa

### Estructura (T2.1-T2.2)
- Código movido a `src/sgida/` según el mapa de `02_planificacion.md` (38 ficheros). `backend/app/api` → `sgida/api`, `services` → `sgida/api/services`, `cli.py` → `sgida/cli.py`, `data/data_ingestion.py` → `sgida/pipeline/ingestion.py`, `data/train_delay_model.py` → `sgida/pipeline/train.py`.
- Imports y `patch(...)` reescritos con un script que solo toca `from/import X` y cadenas `"X.` de los paquetes movidos (38 ficheros). Un caso no lo cubría (`from data import train_delay_model as m`) y se corrigió a mano. También se actualizaron las rutas antiguas en docstrings y comentarios.
- Comprobado con un repositorio git temporal: 35 ficheros salen como `renamed`, así que se conserva el historial.

### Rutas (T2.3)
- `settings.py`: `PROJECT_ROOT = parents[3]`, `.env` en la raíz y `_path()`: una variable de entorno o, si no hay, el valor por defecto bajo `DATA_DIR`. Las rutas relativas se resuelven desde la raíz, así que el `DB_PATH=data/...` del `.env` actual sigue funcionando desde cualquier carpeta.
- Nuevas: `DATA_DIR`, `PARQUET_PATH`, `NOTIFICATIONS_LOG_DIR`. `pipeline/*`, `communication_tools` y `scripts/*` las usan. `main()` en `ingestion` y `train`.

### Empaquetado (T2.4)
- `pyproject.toml`: 15 dependencias de ejecución con rangos `>=actual,<siguiente mayor`; grupo `dev` (pytest, pytest-asyncio, pytest-cov, ruff); `[project.scripts]` (`sgida`, `sgida-ingest`, `sgida-train`); `[tool.ruff]` y `[tool.pytest.ini_options]`; backend `uv_build`.
- Quitados `langchain` (no se usaba) y `pyarrow` (no hace falta: la suite pasa sin él). Declarados `numpy`, `joblib` y `typing-extensions`.
- `uv.lock`: 72 paquetes.
- Ruff revisa ahora `pipeline/train.py`, que antes se saltaba porque `data/` estaba excluida. Encontró un `f` sin variables (F541), ya corregido.

### Tests (T2.6)
- `tests/unit/test_settings_paths.py` (6 tests): relativa desde la raíz, absoluta se mantiene, defaults bajo `DATA_DIR`, `DATA_DIR` mueve todas las rutas y, en un proceso nuevo desde otra carpeta, las rutas no dependen de la carpeta actual. Las variables de ruta se pasan vacías al subproceso para que no las rellene el `.env` (python-dotenv no sobrescribe variables existentes).
- `test_sql_safety.py` apunta a `src/sgida/tools`.

### CI y documentación (T3)
- `ci.yml`: `astral-sh/setup-uv@v6`, `uv sync --locked`, `uv run ruff check .`, `uv run pytest --cov=sgida`.
- README: instalación con uv, comandos nuevos y árbol. `.env.example`: rutas comentadas, con `DATA_DIR`. `.gitignore`: `.venv/`, cachés y `data/notifications_log/`.

### En tu PC (T4.1)
- Migración: el script de migración falló la primera vez por un error mío (`Split-Path` vacío para los ficheros de la raíz) antes de copiar nada. Después, el modo automático bloqueó su ejecución por ser destructiva, así que Ignacio lo ejecutó y borró a mano lo que quedaba.
- `uv sync` falló dentro de la sesión remota por un certificado TLS no reconocido al descargar de PyPI; con `--native-tls` (almacén de certificados de Windows) funcionó.
- `ruff check .`: limpio. `pytest`: **267 passed**.
- `sgida-ingest`: BD de 2,1 MB, 30.132.672 filas, agregados iguales que en B4.
- Benchmark: 173 ms en total (B4: 179 ms). Las rutas de datos funcionan.
- API: `/api/health` 200; `/api/routes` 200 con 382 orígenes. `sgida.cli` y `sgida.pipeline.train` importan.

### Hallazgos fuera de alcance
- `InconsistentVersionWarning`: el modelo se entrenó con scikit-learn 1.9.0 y el lock fija 1.9.1. Funciona, pero conviene reentrenar (`uv run sgida-train`) o hacerlo en B7.
- Datos: `"CONCORD, NC"` y `"Concord, NC"` aparecen como ciudades distintas (mayúsculas inconsistentes en el dataset BTS). Ya pasaba antes de B5. Posible limpieza en la ingesta.
- Aviso de pytest-asyncio por `asyncio_default_fixture_loop_scope` sin definir: una línea en `[tool.pytest.ini_options]`.
