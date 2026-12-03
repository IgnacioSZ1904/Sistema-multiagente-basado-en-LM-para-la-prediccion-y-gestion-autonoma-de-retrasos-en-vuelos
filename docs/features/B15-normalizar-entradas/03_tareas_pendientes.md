# Tareas: B15-normalizar-entradas

- [x] T0 — Rama `feature/B15-normalizar-entradas` (creada por Ignacio sobre B10).
- [x] T1 — `catalog.py`: valores válidos desde la BD (con caché), alias de aerolíneas y carga del CSV IATA. Tests.
- [x] T2 — `normalization.py`: `normalize_airline`, `normalize_city`, `parse_month`, `parse_time` con errores con sugerencias. Tests con los casos reales de B10.
- [x] T3 — `grounded_in_query` (P7) + `normalize_tool_args` por tool. Tests.
- [x] T4 — `get_flight_historical_stats`: `scheduled_dep` como texto, `month` y hora opcionales, `scope`. Test con DuckDB en memoria.
- [x] T5 — Bucle ReAct: aplicar la capa, `ToolMessage` de error y guardar los args normalizados. `_derive_flight_context` con los 5 campos. Tests de integración.
- [x] T6 — Prompt del analítico: formatos y la regla de no inventar.
- [x] T7 — `scripts/build_airport_lookup.py` + `pyproject` (package data). **Pendiente Ignacio:** ejecutarlo y generar `airports_iata.csv`.
- [x] T8 — `evals/dataset_formatos.jsonl` (15 casos). **Pendiente Ignacio:** revisarlo.
- [x] T9 — `sgida-eval run --dataset --tag` y el bloque `formatos` en la validación y el informe. Tests.
- [x] T10 — pytest completo + ruff, README y devlog.
- [x] T11 — Cerrada sin runs propios (decisión de Ignacio, 03-12): la full de B10 ya se midió con B15 y el dataset de formatos se mide en la tanda final.
- [x] T12 — Cierre (03-12). B15 ya estaba fusionado en main.
