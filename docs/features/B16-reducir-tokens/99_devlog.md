# Devlog: B16-reducir-tokens

## 03-12-2026: implementación (T1-T7)

Plan aprobado por Ignacio. Se trabaja en main.

- **T1 (D1).** El clasificador de B11 devuelve `chained` (consulta encadenada: un resultado decide la siguiente consulta) y el supervisor lo guarda en el estado. El ReAct del analítico termina en cuanto un turno ejecuta sus tools sin errores si `chained` es False; con errores de validación o de ejecución sigue, para que el LLM corrija. Con `chained` True ve todas las tools y puede hacer varios turnos; sin clasificación (None) funciona como antes. Dataset: 3 consultas del bloque nuevo `encadenada` (en-01..en-03, `full: false`); métrica `chained_ok` y columna «Encadenada» en el informe.
- **T2 (D2).** `get_cascade_risk_context` pasa a `CODE_ONLY_TOOLS`: el analítico la sigue ejecutando en código, pero el LLM ya no la ve. Quitada del prompt del analítico.
- **T3 (D3).** Docstrings de las tools que ve el LLM reducidos a qué hacen y el formato de los argumentos; las notas para el programador, a comentarios. Esquemas de las 7 tools: de ~5.200 a ~2.100 caracteres; las 6 exploratorias, de ~2.250 a ~1.370.
- **T4 (D4).** Prompt de comunicación de ~3.700 a ~1.850 caracteres (−50 %), con las mismas reglas.
- **T5 (D5).** `_compact()` en comunicación: JSON sin nulos ni vacíos, decimales a 2 y sin espacios.
- **T6 (D6).** `tests/unit/test_prompt_sizes.py`: tope de caracteres de cada prompt y de los esquemas de tools (tamaño actual + ~10 %).
- Extra: `asyncio_default_fixture_loop_scope = "function"` en `pyproject.toml` para quitar el aviso de pytest-asyncio.
- **T7.** 613 tests en la nube y ruff limpio.

Nota: el dataset pasa de 50 a 53 casos. Las métricas de las etapas `extraction` e `intent` de B16 en adelante incluyen las 3 encadenadas; para comparar con B10/B11, el informe permite mirar por bloque.

## 03-12-2026: verificación (T8)

- Ignacio: pytest en su PC en verde y prueba manual con Groq.
- **Smoke `full --limit 5` (120b, `b16-smoke`), comparado con los mismos 5 casos en B10:** todo correcto; tokens de 38.202 a 17.986 (**−53 %**); latencia −14 % (sin contar vc-01). Es una muestra pequeña: la medición buena es la `full` final con todos los evolutivos.
- Consulta general: el ReAct termina tras el primer turno (analítico ≈1.020 tokens, una sola llamada).
- **Arreglo en consultas encadenadas.** «Rutas con más retraso y cómo le va a Delta en la peor»: Delta no vuela la peor ruta («sin datos»), el LLM probó otra ruta y la segunda estadística pisaba a la primera sin decir de qué ruta era, así que comunicación no podía responder. Cambios: las estadísticas de `get_flight_historical_stats` llevan aerolínea, origen y destino; si se consultan varias rutas, las anteriores se guardan en `other_route_stats`; el prompt del analítico dice «Si no hay datos, no pruebes otras rutas». Tests en `test_assemble_routes.py` (616 en la nube).
- Límite conocido: «qué aerolíneas tienen más retraso y qué tal va la peor en diciembre» solo responde la primera parte, porque las tools exploratorias no filtran por aerolínea, aeropuerto ni mes. Es el alcance de **B23**.

## 03-12-2026: caché de Groq (T9, D7) y cierre

Fuente: [documentación de prompt caching de Groq](https://console.groq.com/docs/prompt-caching).

- Es **automática** y sin coste: no se activa ni se puede desactivar. Incluye `openai/gpt-oss-120b` y `openai/gpt-oss-20b`.
- Los tokens cacheados cuestan un **50 % menos** y **no cuentan para el límite de tokens por minuto**, que es lo que nos frenaba en las evaluaciones.
- Solo acierta si el **prefijo es idéntico**: primero lo fijo (prompt de sistema, definición de tools), después lo variable (consulta). Dura unas 2 horas sin uso; prefijo mínimo de 128 a 1.024 tokens según el modelo.
- **SGIDA ya cumple las condiciones:** los cuatro prompts de sistema son constantes y van primero; la consulta y los datos van después en mensajes aparte; las tools se enlazan siempre en el mismo orden (dos juegos: exploratorias o todas, cada uno con su propio prefijo).
- Matiz: B16 reduce el tamaño de los prompts, así que algunos prefijos (clasificador, comunicación) pueden quedar por debajo del mínimo del modelo. Se acepta: menos tokens totales sigue siendo mejor que más tokens cacheados.
- **Decisión: no hace falta código.** Para la `full` final conviene registrar `usage.prompt_tokens_details.cached_tokens` y ver el porcentaje real de aciertos (cambio pequeño en el runner del eval; se propone al llegar a esa medición).

**B16 cerrado.** Resultado provisional: −53 % de tokens en el smoke de 5 casos; la cifra definitiva sale de la `full` final.
