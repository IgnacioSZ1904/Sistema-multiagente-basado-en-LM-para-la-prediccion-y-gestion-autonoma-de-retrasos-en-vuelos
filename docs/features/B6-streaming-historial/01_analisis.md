# Análisis: B6-streaming-historial

## 1. Petición original
> B6 (D5-C) del backlog: "Streaming SSE del progreso de la consulta + historial persistente."

## 2. Objetivo
Que el operador vea en tiempo real en qué punto está su consulta (qué agente trabaja, qué ha concluido ya) en lugar de mirar «Procesando...» durante varios minutos, y que las conversaciones y el panel de estado sobrevivan a un reinicio del backend o a recargar la página.

## 3. Estado actual del proyecto

### 3.1 Flujo de una consulta hoy
```
ChatPanel.jsx ── POST /api/query ──► QueryService.execute ──► run_query() ──► app.invoke(...)
      │                                                     (bloquea hasta el final: 4-10 min en tu CPU)
      ◄──────────────────── JSON con final_response, draft_notifications... ◄──┘
```
- El usuario no ve nada durante toda la ejecución. Con Ollama en CPU, cada llamada al LLM tarda 250-315 s y una consulta de disrupción hace 3 o más.
- Si se cierra la pestaña o se cae la conexión, el resultado se pierde, aunque el backend lo siga calculando.

### 3.2 Lo que se pierde hoy
| Dato | Dónde vive | Qué pasa al recargar o reiniciar |
|---|---|---|
| Mensajes del chat | Estado de React (`useState`) | Se pierden al recargar la página |
| Actividad del panel de estado | Lista en memoria en `history_service.py` (máx. 50) | Se pierde al reiniciar el backend (está documentado como limitación) |
| Estado de los borradores (enviado o no) | Estado de React | Se pierde al recargar |
| Notificaciones enviadas | `data/notifications_log/notifications.jsonl` | Persisten |

### 3.3 Conceptos
- **SSE (Server-Sent Events)**: una respuesta HTTP que no se cierra y por la que el servidor va enviando mensajes de texto (`event: ...` / `data: {...}`). Es unidireccional (servidor → navegador), funciona sobre HTTP normal y FastAPI lo soporta con `StreamingResponse`. El `EventSource` del navegador solo admite GET; con POST se lee igual con `fetch` y `response.body.getReader()`.
- **WebSocket**: canal bidireccional permanente. Más potente, pero aquí solo hace falta que el servidor hable.
- **`graph.stream()` de LangGraph**: en lugar de `invoke()` (que devuelve solo el estado final), emite una actualización cada vez que termina un nodo (`stream_mode="updates"`): primero el supervisor, luego el agente analítico con su `delay_prediction`, etc. Ya lo prevé el docstring de `build_graph()`.
- **Streaming de tokens**: ir mostrando el texto del LLM palabra a palabra. Aquí tiene poco recorrido: el agente de comunicación usa `with_structured_output` (devuelve un JSON con `final_response` y `draft_notifications`), así que los tokens que llegan son JSON a medio escribir, no texto legible.

### 3.4 Hallazgo
En `backend/` había compilados (`__pycache__`) de un `streaming_query_service.py` y una ruta `logs.py` de julio que no estaban en el código ni en ningún documento. Parece un intento anterior de streaming que se quitó. Si recuerdas por qué, conviene saberlo antes de decidir (P1).

## 4. Alcance
### Dentro de alcance
- Endpoint de streaming que emite el progreso por nodo y el resultado final. `POST /api/query` se mantiene igual.
- Persistencia de conversaciones (mensajes, resultados y estado de los borradores) y de la actividad del panel.
- Frontend: mostrar el progreso, recuperar la conversación al recargar, botón «Nueva conversación» y barra lateral con las conversaciones anteriores (P5-b).
- Tests del endpoint de streaming y del almacenamiento.

### Fuera de alcance
- Que los agentes usen los mensajes anteriores como contexto (conversación multiturno real): cambia prompts y agentes. Se puede plantear después.
- Migrar el frontend a TypeScript → B9.
- Autenticación o separación por usuario.

## 5. Riesgos
| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| La conexión SSE se corta en consultas de varios minutos (proxy, suspensión del portátil) | Media | Medio | Mensaje `ping` cada 15 s; la consulta sigue en el servidor y su resultado se guarda (ver P6) |
| Dos consultas a la vez escriban en la base de datos | Baja | Medio | SQLite con una conexión por operación y transacciones cortas |
| Tests lentos o frágiles con streaming | Media | Bajo | Grafo simulado (como ya hacen los tests de la API) y `TestClient` lee el stream completo |
| Romper el panel de estado | Baja | Medio | Mismas funciones públicas en `history_service`; sus tests existentes deben seguir pasando |

## 6. Preguntas abiertas (decididas por Ignacio el 2026-11-29)
- [x] **P1. Transporte → (a) SSE.** (a) **SSE** con `StreamingResponse` en un nuevo `POST /api/query/stream`, leído en el frontend con `fetch`. (b) WebSocket. (c) Trabajo en segundo plano + consulta periódica (`POST` devuelve un id; el frontend pregunta cada N s). *Recomiendo (a)*: la comunicación es solo servidor → cliente, no requiere librerías nuevas y es lo estándar para progreso de LLMs.
- [x] **P2. Qué se emite → (a) Un evento por nodo.** (a) **Un evento por nodo**: `agent_start`, `agent_end` con un resumen (p. ej. «predicción: 52 min, disrupción»), `final` con la respuesta completa y `error`. (b) Además los tokens del LLM. *Recomiendo (a)*: (b) en este proyecto daría JSON a medio escribir (ver 3.3) y obligaría a cambiar el agente de comunicación.
- [x] **P3. Dónde se guarda → (a) SQLite.** (a) **SQLite** (`data/sgida.db`, módulo `sqlite3` de la biblioteca estándar). (b) Otra base DuckDB. (c) Ficheros JSON Lines. *Recomiendo (a)*: es la base de datos estándar para estado de aplicación (muchas escrituras pequeñas); DuckDB es para análisis y bloquea el fichero para un único escritor; JSONL no permite consultar ni actualizar (p. ej. marcar un borrador como enviado).
- [x] **P4. Qué se guarda → (a) Conversaciones y mensajes; el panel sale de ahí.** (a) **Conversaciones** (id, título, fecha), **mensajes** (rol, texto, resultado completo de la consulta, borradores con su estado) y la **actividad del panel** sale de esos mismos datos, sin lista aparte. (b) Solo la actividad del panel. *Recomiendo (a)*: una única fuente de verdad. Las notificaciones enviadas siguen en su JSONL (no se tocan).
- [x] **P5. Frontend → (b) Además, barra lateral con conversaciones anteriores.** (a) **Una conversación activa** por navegador (su id en `localStorage`), que se recupera al recargar, y un botón «Nueva conversación». (b) Además una barra lateral con la lista de conversaciones anteriores. *Recomiendo (a)* ahora: cubre el problema real con poco código; la lista encaja mejor en B9, cuando se rehaga el frontend. La API sí tendrá ya `GET /api/conversations`.
- [x] **P6. Si el usuario cierra la pestaña a mitad → (a) La consulta sigue en el servidor.** (a) **La consulta sigue en el servidor** y su resultado se guarda; al volver, el mensaje aparece con la respuesta (mientras tanto, «en curso»). (b) Se cancela. *Recomiendo (a)*: con 5-10 minutos por consulta, perder el trabajo por recargar sería frustrante, y cancelar a mitad de una llamada a Ollama no es fiable.
- [x] **P7. Endpoint actual → (a) Se mantiene `POST /api/query`.** (a) **Mantener `POST /api/query`** (sin streaming) para la CLI, los tests y quien lo use, y que también guarde en el historial. (b) Sustituirlo. *Recomiendo (a)*: no rompe nada y es útil para scripts.

## 7. Criterios de aceptación
- [ ] Durante una consulta, el chat muestra qué agente está trabajando y lo que ya ha concluido.
- [ ] Al recargar la página, la conversación vuelve a aparecer, incluido el estado de los borradores.
- [ ] Tras reiniciar el backend, el panel de estado conserva la actividad.
- [ ] Una consulta cuya pestaña se cerró termina igualmente y su respuesta aparece al volver (si P6-a).
- [ ] Tests del stream y del almacenamiento; suite completa y ruff en verde.
