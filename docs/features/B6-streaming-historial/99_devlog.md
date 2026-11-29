# Devlog: B6-streaming-historial

## 2026-11-29 — Análisis y planificación
- Decisiones de Ignacio: P1a (SSE), P2a (evento por nodo), P3a (SQLite), P4a (conversaciones y mensajes como única fuente), P5b (barra lateral de conversaciones), P6a (la consulta sigue si se cierra la pestaña), P7a (se mantiene `POST /api/query`).
- Plan validado sin cambios.

## 2026-11-29 — Implementación
Trabajo hecho en la copia de la nube (igual a tu PC tras B5) y copiado después.

### Backend
- `config/settings.py`: `APP_DB_PATH` (por defecto `data/sgida.db`). `.env.example` y `.gitignore` (`data/sgida.db*`, que incluye los ficheros `-wal`/`-shm` del modo WAL).
- `api/services/conversation_store.py` (nuevo): tablas `conversations`, `messages`, `drafts`. Una conexión por operación (los hilos no pueden compartir una conexión `sqlite3`), modo WAL y esquema creado en el primer uso.
- `graph/supervisor.py`: `stream_query()` con `stream_mode=["updates", "values"]`. `run_query()` no cambia (lo usa la CLI).
- `api/services/query_service.py`: `start()` lanza un hilo (`daemon=True`) que recorre el grafo, guarda el progreso y deja eventos en una `queue.Queue`; `execute()` llama a `start()` y espera. `summarize()` genera el resumen de cada agente.
- `api/services/history_service.py`: lee de SQLite con `json_extract`; se elimina la lista en memoria y `record_activity`.
- Rutas: `POST /api/query/stream` (SSE con `ping` cada 15 s), `GET /api/conversations`, `GET /api/conversations/{id}`, `POST /api/drafts/{id}/send` (404 si no existe, 409 si ya se envió). `QueryRequest` acepta `conversation_id`; `QueryResponse` devuelve `conversation_id`, `message_id` y `drafts`.
- `app.py`: `lifespan` que al arrancar marca como `interrupted` las consultas que quedaron `running`.

### Decisiones tomadas durante la implementación
- **El error que ve el navegador es genérico** («Error interno al procesar la consulta…»); el detalle va al log del backend con la traza. No conviene enseñar excepciones internas al cliente.
- **Las métricas cuentan mensajes `done` y `error`**, igual que antes (antes se registraba toda consulta terminada). No cuentan `running` ni `interrupted`.
- **Desempate por `rowid`** en la lista de conversaciones: las fechas van al segundo y dos conversaciones del mismo segundo salían en orden arbitrario (lo detectó un test).
- **Ancho máximo del layout 1140 → 1320 px** para que quepan barra lateral, chat y explorador de rutas.
- **El botón «Ejecutar consulta» se desactiva con el prompt vacío.**
- **El chat baja solo al último mensaje** (antes no lo hacía; con el progreso en directo se hacía necesario).

### Frontend
- `lib/sse.js`: lee SSE de un POST con `fetch` + `getReader()`.
- `App.jsx`: conversación activa en estado y `localStorage`.
- `ConversationList.jsx` (nuevo): barra lateral.
- `ChatPanel.jsx`: progreso en directo con tiempo transcurrido, pasos plegables al terminar, recarga desde el backend, sondeo cada 10 s si hay una consulta en curso que no se sigue por streaming, envío de borradores por id.
- `DashboardPanel.jsx`: textos sin «en memoria».

### Tests
- Nuevos: `test_conversation_store.py` (9), `test_query_service.py` (9), en `test_api_routes.py` los de stream, conversaciones, borradores y arranque (13 nuevos), `TestStreamQuery` en `test_supervisor.py`.
- `conftest.py`: base SQLite vacía por test (`_app_database`) y grafo simulado `fake_stream_query`.
- Reescritos: `test_history_service.py`; los de `/api/query` usan el grafo simulado.
- **Resultado: 300 passed (antes 267), ruff sin avisos, `npm run build` sin errores.**

### Prueba de extremo a extremo (nube, grafo simulado con pausas de 3 s)
Con Playwright sobre el frontend real (Vite) y el backend con `stream_query` simulado:
- El progreso aparece en directo («✓ Agente analítico: Predicción: 52 min… (0:03)» / «⏳ Agente de disrupciones trabajando… 0:01»).
- Recargar a mitad: la consulta aparece «en curso» y el sondeo trae la respuesta al terminar.
- Enviar borrador → «Enviada», y sigue así al reabrir la conversación.
- Nueva conversación / reabrir una anterior desde la barra lateral.
- Panel de estado con métricas y actividad desde SQLite.
- Cortar el backend a mitad y arrancarlo: el mensaje queda `interrupted` con su aviso.

### Hallazgos fuera de alcance
- `test_dashboard_returns_empty_state_when_no_activity` leía el log real de notificaciones (`data/notifications_log`): fallaba si habías enviado alguna. Corregido (usa un log temporal).
- Sin límite de consultas simultáneas: con Ollama en CPU, dos a la vez van más lentas (igual que antes).
- Las conversaciones no se pueden borrar desde la interfaz (no estaba en alcance).

## Pendiente
- (Ignacio) Prueba manual con Ollama real y commit.
