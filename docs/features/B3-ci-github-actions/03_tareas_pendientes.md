# Tareas pendientes: B3-ci-github-actions

> Estado: 🟡 En curso
> Última actualización: 2026-11-28

## Bloque 1 — Suite autónoma
- [ ] T1.1 — `tests/conftest.py`: fixture que simula `ollama_available()` (respetando `requires_ollama`)
- [ ] T1.2 — `scripts/make_test_db.py` y generar `tests/fixtures/flights_sample.parquet` en tu PC
- [ ] T1.3 — `tests/conftest.py`: DuckDB temporal desde la muestra y `Settings.DB_PATH` apuntando a ella
- [ ] T1.4 — Ejecutar `pytest` completo con Ollama apagado: todo en verde y sin `requires_db` saltados

## Bloque 2 — Calidad y CI
- [ ] T2.1 — `ruff.toml` y `ruff`/`pytest-cov` en `backend/requirements.txt`
- [ ] T2.2 — `ruff check .` y corregir lo que detecte
- [ ] T2.3 — `.github/workflows/ci.yml`

## Bloque 3 — Documentación y cierre
- [ ] T3.1 — README: Python 3.13, insignia de CI y sección de tests
- [ ] T3.2 — (Ignacio) Push de la rama y comprobar el check verde en GitHub
- [ ] T3.3 — `99_devlog.md` y comandos git
