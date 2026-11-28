# Devlog: B3-ci-github-actions

## 2026-11-28
- Fases 1-3 aprobadas: P1-a, P2-b, P3-b, P4-a, P5-a (solo 3.13, README actualizado), P6-b, P7-b (sin pre-commit).
- **Suite autónoma** (`tests/conftest.py`): fixture que simula `Settings.ollama_available()` salvo en `requires_ollama`; DuckDB temporal construida desde `tests/fixtures/flights_sample.parquet`, con `Settings.DB_PATH` redirigido y restaurado al final.
- **Muestra** (`scripts/make_test_db.py`): 22.946 vuelos, 484 KB. `.gitignore` excluía `*.parquet`: se añade la excepción `!tests/fixtures/*.parquet`.
- **Resultado:** 245 passed, 0 skipped (antes ~50 saltados sin BD), idéntico en 2 pasadas y con `OLLAMA_ENABLED=false`. Desaparece el test inestable de `test_supervisor.py`. Cobertura 87 % (mínimos: `backend/app/cli.py` 0 %, `config/settings.py` 62 %).
- **ruff 0.17.6:** con sus reglas por defecto daba 51 avisos, casi todos de estilo (UP045 ×24, I001 ×10...). Decisión de Ignacio: fijar `select = ["E4", "E7", "E9", "F"]` (solo errores reales, estable entre versiones) y corregir los 3 F401 (imports sin usar en `test_disruption_tools.py` y `test_state.py`). `ruff check .` → All checks passed.
- **Workflow** `.github/workflows/ci.yml` (Python 3.13, `OLLAMA_ENABLED=false`, ruff + pytest con cobertura). Creado desde el PC porque las herramientas remotas no pueden escribir en `.github/`.
- README: Python 3.13, insignia de CI, sección de tests.

### Hallazgos fuera de alcance
- 37 `UserWarning` de sklearn ("X does not have valid feature names"): el agente pasa un `numpy` array al modelo entrenado con un DataFrame. Inofensivo hoy, pero se revisa en B7 (modelo ML).
- Aviso de Starlette sobre `httpx` en `TestClient`: se revisa al fijar versiones en B5.
- Reglas de estilo de ruff (UP, I, RUF...): commit de formato aparte, si se decide.
