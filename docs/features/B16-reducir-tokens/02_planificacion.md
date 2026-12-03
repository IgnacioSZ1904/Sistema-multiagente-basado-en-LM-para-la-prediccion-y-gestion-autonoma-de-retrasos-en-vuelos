# B16-reducir-tokens: planificación

Decisiones de Ignacio (03-12): 1a (con consultas encadenadas), 2 A+B, 3b, 4a, 5a. P6 sin respuesta: se aplica la recomendada (solo investigar). Los filtros de las tools exploratorias (aeropuerto, aerolínea, mes) para consultas encadenadas van a un evolutivo nuevo tras B16.

## D1. Sin turno de cierre en el ReAct (P1a)
El clasificador de B11 devuelve un campo nuevo, `encadenada` (bool): la consulta necesita el resultado de una tool para pedir la siguiente (p. ej. «los peores aeropuertos y las horas del peor»). Se guarda en el estado.

En `_run_react_loop`, tras ejecutar las tools de un turno:
- si `encadenada` es False y ninguna tool dio error (validación de B15, tool inexistente o excepción), se sale del bucle sin volver a llamar al LLM;
- si alguna falló, se sigue al turno siguiente para que el LLM corrija, como ahora;
- si `encadenada` es True, o no hay clasificación (fallo del clasificador o `SUPERVISOR_MODE=deterministic`), el bucle funciona como hoy.

Una consulta encadenada ve todas las tools aunque sea `general`. `_MAX_REACT_TURNS` se queda en 3. Se añaden 2-3 casos encadenados al dataset (bloque `general`, campo `chained: true`) y la etapa `intent` puntúa también este campo.

## D2. `get_cascade_risk_context` fuera de las tools del LLM (P2a)
`FLIGHT_TOOLS` pasa a ser solo `[get_flight_historical_stats]`. La de cascada se sigue ejecutando en código (`_ensure_cascade_risk_context`), así que el diccionario de tools ejecutables del analítico la incluye aparte. Se quita su mención del prompt del analítico.

## D3. Descripciones de las tools más cortas (P2b)
En el docstring de cada tool (lo que LangChain envía al LLM) se deja: para qué sirve y el formato de cada argumento. Las notas para el programador (historia de evolutivos, cómo se interpreta, campos devueltos) pasan a comentarios `#` dentro de la función. La lógica no cambia.

## D4. Prompt de comunicación más corto (P3b)
Reescribir `COMMUNICATION_SYSTEM_PROMPT` quitando repeticiones, con objetivo de un 30-40 % menos de caracteres, manteniendo todas las reglas (fidelidad de cifras, borradores solo con disrupción, nunca enviar, idioma).

## D5. JSON compacto para comunicación (P4a)
Una función `_compact(obj)` en `communication_agent.py` que quita claves con `None`, listas o dicts vacíos, redondea los decimales a 2 y serializa sin espacios (`separators=(",", ":")`). La usan las tres líneas del bloque de contexto.

## D6. Control de tamaño y prueba corta (P5a)
- Test unitario nuevo con un tope de caracteres para cada prompt y para los esquemas de las tools (el tamaño de después de B16 más un 10 % de margen), para que no vuelvan a crecer sin darnos cuenta.
- Al terminar: `full --limit 5` con 120b, `--tag b16-smoke` y `--no-mlflow`, solo para comprobar que no se rompe nada. La medición buena, en la tanda final.

## D7. Caché de prompts de Groq (P6)
Investigar si Groq cachea el prefijo en gpt-oss y si los tokens cacheados cuentan para el límite gratuito. Se documenta en el devlog, sin código.
