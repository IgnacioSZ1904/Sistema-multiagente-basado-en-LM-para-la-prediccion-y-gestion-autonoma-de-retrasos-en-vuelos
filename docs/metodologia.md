# Metodología de desarrollo

SGIDA se ha desarrollado en **evolutivos**: cada cambio relevante (una funcionalidad, un refactor, una mejora de calidad) sigue el mismo ciclo y deja su rastro en `docs/features/<evolutivo>/`. Así cualquier persona puede reconstruir qué se decidió, por qué y cómo se comprobó.

## El ciclo

| Fase | Fichero | Qué contiene |
|---|---|---|
| 1. Análisis | `01_analisis.md` | El problema, el estado actual del código y, para cada decisión abierta, las opciones con sus pros y contras y una recomendación |
| 2. Decisión | (al final del análisis) | El autor elige punto por punto. Nada avanza sin esa aprobación |
| 3. Planificación | `02_planificacion.md` | Decisiones de diseño, cambios por fichero y plan de pruebas |
| 4. Tareas | `03_tareas_pendientes.md` | Desglose en tareas pequeñas y verificables, con su casilla |
| 5. Implementación | código + tests | Cada tarea con sus tests; `pytest` y `ruff` en verde antes de darla por hecha. La CI los repite en cada push |
| 6. Bitácora | `99_devlog.md` | Qué se hizo, qué falló y cómo se resolvió, con fecha |

Los evolutivos más antiguos (`01-` a `07-`) incluyen además `04_lecciones_aprendidas.md`.

## Reglas

- **Ninguna fase avanza sin aprobación explícita** del autor, fichero a fichero.
- **Las decisiones se documentan con alternativas.** No basta con «se hizo así»: queda escrito qué otras opciones había y por qué se descartaron.
- **La calidad del LLM se mide aparte.** Los tests simulan el LLM para ser rápidos y deterministas; el comportamiento real se mide con el eval set (`sgida-eval`, ver [evaluacion.md](evaluacion.md)), con las mediciones agrupadas para no agotar la cuota de la API.
- **Nombres.** Los evolutivos del backlog de la auditoría técnica se llaman `B<n>-<nombre>` (por ejemplo `B1-sql-parametrizado`); los anteriores, `01-` a `07-` por orden cronológico.

## Uso de asistentes de IA

El desarrollo se ha apoyado en un asistente de IA (Claude) como colaborador: analiza el código, propone opciones, implementa las tareas aprobadas y ejecuta los tests. Las decisiones de diseño, la revisión y los commits son del autor. La metodología existe precisamente para que ese trabajo sea trazable y revisable.

## Ejemplos

- [B1-sql-parametrizado](features/B1-sql-parametrizado/): un evolutivo corto de seguridad (inyección SQL).
- [B7-comparacion-modelos-mlflow](features/B7-comparacion-modelos-mlflow/): una decisión con datos (cinco familias de modelos comparadas con una regla fijada antes de entrenar).
- [B11-supervisor-hibrido](features/B11-supervisor-hibrido/): un cambio de arquitectura medido con el eval set.
