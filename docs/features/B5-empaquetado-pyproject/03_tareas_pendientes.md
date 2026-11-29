# Tareas pendientes: B5-empaquetado-pyproject

> Estado: 🟡 Pendiente de validar la planificación
> Última actualización: 2026-11-28

## Bloque 1 — Preparación
- [ ] T1.1 — (Ignacio) Commit de B4
- [ ] T1.2 — Revisar `backend/README.md`, `backend/.env` y CLAUDE.md

## Bloque 2 — Estructura (en la nube, sobre una copia)
- [ ] T2.1 — Mover ficheros según el mapa
- [ ] T2.2 — Reescribir imports y `patch(...)`
- [ ] T2.3 — `Settings.DATA_DIR` y rutas derivadas; `pipeline/*` y `communication_tools` las usan; `main()` en pipeline
- [ ] T2.4 — `pyproject.toml` + `uv.lock`; borrar requirements, `ruff.toml`, `pytest.ini`, `main.py`
- [ ] T2.5 — `scripts/` sin `sys.path.insert`
- [ ] T2.6 — Test de `DATA_DIR`; `uv run ruff check .` y suite en verde

## Bloque 3 — CI y documentación
- [ ] T3.1 — `ci.yml` con uv
- [ ] T3.2 — README (instalación, comandos, árbol) y CLAUDE.md

## Bloque 4 — Tu PC y cierre
- [ ] T4.1 — Copiar a tu PC; instalar uv; `uv sync`; suite; `sgida-ingest`; benchmark; arrancar API
- [ ] T4.2 — (Ignacio) Frontend + consulta de prueba; borrar `venv\` antiguo
- [ ] T4.3 — `99_devlog.md` y comandos git
