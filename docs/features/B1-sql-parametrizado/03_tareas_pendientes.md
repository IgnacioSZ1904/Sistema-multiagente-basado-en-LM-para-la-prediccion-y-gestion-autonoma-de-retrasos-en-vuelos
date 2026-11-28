# Tareas pendientes: B1-sql-parametrizado

> Estado: 🟡 En curso
> Última actualización: 2026-11-28

## Bloque 1 — Preparación
- [x] T1.1 — Renombrar (hecho en el PC, sin git; la rama la crea Ignacio) los evolutivos antiguos (comandos en el hilo)
- [x] T1.2 — Ejecutar `test_analytical_tools.py` y `test_disruption_tools.py` antes de tocar nada y anotar el resultado de referencia en `99_devlog.md`

## Bloque 2 — Implementación
- [x] T2.1 — `tools/analytical_tools.py`: `_query(sql, params=None)` y las 5 tools con marcadores `$nombre`
- [x] T2.2 — `tools/disruption_tools.py`: `_query(sql, params=None)` y las 3 tools con marcadores `$nombre` (filtro opcional `exclude_airline` en consulta fija; `hour` rellenado en Python)

## Bloque 3 — Pruebas
- [x] T3.1 — Crear `tests/unit/test_sql_safety.py`: test estático (`ast`, sin base de datos) que prohíbe SQL en f-strings dentro de `tools/`
- [x] T3.2 — Añadir tests `requires_db`: ciudad con apóstrofo e intento de inyección en cada tool con texto
- [x] T3.3 — Ejecutar los tests existentes y los nuevos: todo en verde, sin modificar los existentes

## Bloque 4 — Cierre
- [ ] T4.1 — (Ignacio) Validación manual: consulta en el chat con una ciudad con apóstrofo
- [ ] T4.2 — Completar `99_devlog.md` y `04_lecciones_aprendidas.md` si hubo correcciones
- [ ] T4.3 — Generar `B1-sql-parametrizado-review.html` y pasarte los comandos git del commit final
