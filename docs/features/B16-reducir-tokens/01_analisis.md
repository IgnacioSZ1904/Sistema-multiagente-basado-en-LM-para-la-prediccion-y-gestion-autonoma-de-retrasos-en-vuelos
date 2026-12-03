# B16-reducir-tokens: análisis

## Objetivo

Reducir los tokens que gasta cada consulta, sobre todo los de entrada, sin perder calidad. Menos tokens significa más consultas dentro de la cuota gratuita de Groq (y de cada tanda del eval), menos latencia y menos contexto para qwen en CPU.

## Punto de partida (tras B11)

Tokens de entrada / salida medidos en los logs del 03-12 con gpt-oss-120b:

| Llamada | Entrada | Salida | Qué lleva |
|---|---|---|---|
| Clasificador (B11) | ~640 | 50-130 | prompt de intención (~1.900 caracteres) + esquema `IntentOutput` |
| Analítico, turno 1 | 1.250 (general) / 1.850 (vuelo) | 10-110 | prompt ReAct (~3.400 car.) + esquemas de las tools (2.200 car. las 6 exploratorias, 5.200 las 8) |
| Analítico, turno 2 | 1.670-1.960 | **9** | todo lo anterior otra vez + resultados de las tools, solo para que el LLM diga «ya está» |
| Disrupción | ~930 | ~200 | prompt (~2.800 car.) + datos de las tools |
| Comunicación | 1.200-1.650 | 90-470 | prompt (~4.100 car.) + estado en JSON |

Con B11, un vuelo completo ya se salta el analítico y una consulta fuera de dominio se queda en ~690 tokens. Lo que queda caro:

1. **El turno 2 del ReAct**: ~1.700-2.000 tokens de entrada para 9 de salida. En una consulta general o un vuelo parcial es cerca de un tercio del total.
2. **Los esquemas de las tools de vuelo**: `get_flight_historical_stats` ocupa 1.800 caracteres y `get_cascade_risk_context` 1.160, y se reenvían en cada turno.
3. **El prompt de comunicación**: el más largo (4.100 caracteres), en todas las consultas.
4. **El JSON del estado** que recibe comunicación: lleva nulos, decimales largos y campos que la respuesta no usa.

Hallazgo: `get_cascade_risk_context` se llama siempre en código cuando hay vuelo (`_ensure_cascade_risk_context`), así que tenerla también entre las tools del LLM no aporta nada y cuesta ~330 tokens por turno.

## Decisiones

### P1. Turno de cierre del ReAct
- **A (recomendada).** Si en el turno 1 el LLM pidió tools y todas se ejecutaron sin error, se termina sin volver a llamar al LLM. Solo hay turno 2 si hubo un error de validación (B15) que corregir. El LLM ya puede pedir varias tools a la vez en el turno 1.
- B. Dejarlo como está (el LLM decide cuándo para).

A ahorra ~1.700-2.000 tokens y ~0,3-0,5 s por consulta con ReAct. Riesgo: una consulta que necesite encadenar dos tools (usar el resultado de una para pedir otra). En el dataset no hay ninguna.

### P2. Tools que ve el LLM
- **A (recomendada).** Quitar `get_cascade_risk_context` de las tools del LLM (se sigue llamando en código).
- B. Además, acortar las descripciones de las tools de vuelo (sobre todo `get_flight_historical_stats`), dejando los formatos y quitando explicaciones que ya da el prompt.
- C. Ninguna.

Recomiendo A+B.

### P3. Prompts
- **A (recomendada).** Reescribir más cortos los prompts de comunicación, analítico y disrupción: quitar repeticiones y ejemplos que no cambian el comportamiento. Objetivo orientativo: un 30-40 % menos de caracteres.
- B. Solo el de comunicación (el más largo y el que se usa siempre).
- C. No tocarlos.

Riesgo: perder calidad (fidelidad, seguridad). Por eso se mide con el eval antes de darlo por bueno.

### P4. Contexto de comunicación
- **A (recomendada).** JSON compacto: sin espacios, sin campos nulos o vacíos y con los decimales redondeados (p. ej. 2).
- B. Además, enviar solo los campos que la respuesta usa (lista blanca por bloque del estado).
- C. Dejarlo.

Ojo con B: el puntuador de fidelidad compara las cifras de la respuesta con la evidencia del estado; si redondeamos aquí, la respuesta citará cifras redondeadas y el puntuador las acepta (tolerancia ±1 o ±1 %).

### P5. Medición
Por tu decisión del 03-12, la etapa `full` se pasa al final con todos los cambios. Como B16 sí puede afectar a la calidad, propongo:
- **A (recomendada).** Una prueba corta con `--limit 5` en `full` con 120b al terminar B16 (unos 30-35k tokens), solo para comprobar que no se rompe nada; la medición buena, en la tanda final.
- B. Nada hasta la tanda final.

Además, un test unitario que compruebe el tamaño de los prompts y de los esquemas de las tools, para que no vuelvan a crecer sin darnos cuenta.

### P6. Caché de prompts de Groq
Groq tiene caché de prompts en algunos modelos (los tokens del prefijo repetido salen más baratos). Hay que comprobar si aplica a gpt-oss y si cuenta para el límite gratuito. Propongo solo investigarlo y documentarlo, sin cambiar código: nuestros mensajes ya empiezan por el prompt fijo, que es lo que la caché aprovecha.

## Fuera de alcance

- Cambiar de modelo o de proveedor.
- La memoria entre mensajes (descartada el 03-12).
- `_ensure_cascade_risk_context` pasa `delay_minutes=0.0` porque se ejecuta antes de la predicción. Podría usar el retraso predicho; es un cambio de comportamiento, no de tokens. Lo anoto como posible mejora aparte.

## Estimación

Con P1A + P2A/B + P4A, una consulta general o de vuelo parcial bajaría de ~5.300-6.000 a ~3.000-3.500 tokens (−40 %), y la de vuelo completo, de ~4.000 a ~3.500 (solo P4). P3 sumaría otro 10-15 % en todas.
