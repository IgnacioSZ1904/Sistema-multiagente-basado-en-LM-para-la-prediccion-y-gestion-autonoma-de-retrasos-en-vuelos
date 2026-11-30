# Tareas pendientes: B13-proveedor-llm-configurable

## Bloque 1 — Configuración y factoría
- [x] T1.1 — Dependencia `langchain-groq` y `uv.lock`
- [x] T1.2 — Variables nuevas en `settings.py` y `.env.example` (con aviso de privacidad)
- [x] T1.3 — `config/llm.py` (proveedor, factoría, disponibilidad, motivo) + `test_llm_factory.py`

## Bloque 2 — Agentes
- [x] T2.1 — `llm_available()` y `unavailable_reason()` en los tres agentes
- [x] T2.2 — Tokens por llamada en el log

## Bloque 3 — API y frontend
- [x] T3.1 — `/api/health` con proveedor, modelo y `llm_external`; sin `db_path` + test
- [x] T3.2 — Aviso en la interfaz si el proveedor es externo

## Bloque 4 — Tests y limpieza
- [x] T4.1 — Migrar `conftest.py` y tests de integración; sin reexportaciones (los agentes importan de `config/llm.py`)
- [x] T4.2 — Suite, ruff y build del frontend en verde

## Bloque 5 — Prueba real y cierre
- [x] T5.1 — (Ignacio) Clave en `.env`; consulta por CLI y web; medir tiempo y tokens
- [x] T5.2 — Ajustes según la medida (método de salida estructurada, recorte de tools si hace falta)
- [ ] T5.3 — Prueba con `LLM_PROVIDER=ollama`
- [x] T5.5 — Precarga del modelo de B7 y prompt de comunicación (datos inventados, `confidence`)
- [ ] T5.4 — README, `99_devlog.md` y comandos git
