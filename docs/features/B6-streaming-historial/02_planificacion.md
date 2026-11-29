# Planificación: B6-streaming-historial

## 1. Enfoque técnico
Cada consulta se convierte en una **ejecución en segundo plano** (un hilo) que recorre el grafo con `graph.stream()` y va guardando su progreso en SQLite. El endpoint SSE no ejecuta el grafo: crea la ejecución, recibe sus eventos a través de una cola y los reenvía al navegador. Si el navegador se desconecta, el endpoint deja de leer la cola, pero el hilo sigue hasta el final y guarda el resultado (P6-a). `POST /api/query` usa el mismo código y espera al final (P7-a).

```
ChatPanel ── POST /api/query/stream ──► routes/query.py ──► QueryService.start()
     ▲                                        │                   │ crea conversación + mensajes (SQLite)
     │   event: agent_start / agent_end       │                   │ lanza hilo ─► stream_query() ─► graph.stream()
     └────── final / error / ping ◄── cola ◄──┴───────────────────┘      cada nodo: guarda progreso + evento a la cola
```

## 2. Decisiones de diseño
| Decisión | Alternativas | Justificación |
|---|---|---|
| SSE sobre `POST` leído con `fetch` (P1-a) | WebSocket, sondeo | Solo habla el servidor; sin librerías nuevas |
| Eventos por nodo (P2-a) | Tokens | El agente de comunicación devuelve JSON estructurado |
| SQLite `data/sgida.db` con `sqlite3` (P3-a) | DuckDB, JSONL | Muchas escrituras pequeñas y actualizaciones |
| **Hilo + `queue.Queue`** para la ejecución | `BackgroundTasks` de FastAPI, `asyncio` | `BackgroundTasks` solo arranca al terminar la respuesta; el grafo es síncrono (llamadas bloqueantes a Ollama), así que un hilo es lo natural. La cola desacopla al productor (hilo) del consumidor (SSE) |
| **`stream_mode=["updates", "values"]`** | Solo `updates` y reconstruir el estado | `updates` dice qué nodo terminó y qué produjo; el último `values` es el estado final completo, sin reimplementar cómo LangGraph fusiona campos (p. ej. `messages` usa un *reducer*) |
| **`agent_start` sale de la decisión del supervisor** | Envolver cada nodo | Cuando el supervisor devuelve `next_agent = X`, X empieza; no hay que tocar los agentes |
| **Progreso guardado en el mensaje** (lista de pasos en JSON) | Solo en la cola | Al recargar a mitad se ve en qué punto va |
| **Al arrancar el backend, los mensajes «en curso» pasan a «interrumpida»** | Dejarlos | Si el proceso se reinicia, ese hilo ya no existe; si no, quedarían «en curso» para siempre |
| **Borradores en tabla propia + `POST /api/drafts/{id}/send`** | Seguir enviando desde el frontend a `/notifications/send` y guardar el estado aparte | Un solo paso hace el envío y lo marca en la base; `/notifications/send` se mantiene igual |
| **`conversation_id` opcional en `QueryRequest`** | Obligatorio | Sin él se crea una conversación nueva (útil para `/api/query`, curl y B10) |
| **El panel lee de SQLite** con las mismas funciones públicas (P4-a) | Mantener la lista en memoria | Una fuente de verdad; las métricas cuentan todo el historial, no solo 50 |
| Una conexión SQLite por operación | Conexión compartida | `sqlite3` no permite por defecto usar una conexión desde varios hilos; abrirla es muy barato |

Concurrencia: no se limita el número de consultas simultáneas. Con Ollama en CPU, dos a la vez irán más lentas, igual que hoy.

## 3. Modelo de datos (`data/sgida.db`)
```sql
CREATE TABLE conversations (
  id TEXT PRIMARY KEY,              -- uuid4
  title TEXT NOT NULL,              -- primeros 60 caracteres de la primera consulta
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id TEXT NOT NULL REFERENCES conversations(id),
  role TEXT NOT NULL,               -- 'user' | 'assistant'
  content TEXT NOT NULL,            -- consulta o final_response
  status TEXT NOT NULL,             -- 'done' | 'running' | 'error' | 'interrupted'
  query TEXT,                       -- (assistant) consulta que responde
  optimization_criterion TEXT,
  progress TEXT,                    -- JSON: [{agent, status, summary, at}]
  result TEXT,                      -- JSON: QueryResponse + flight_context
  error TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE TABLE drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  message_id INTEGER NOT NULL REFERENCES messages(id),
  recipient_type TEXT NOT NULL, message TEXT NOT NULL,
  flight_reference TEXT, channel TEXT,
  status TEXT NOT NULL DEFAULT 'draft',  -- 'draft' | 'sent'
  sent_at TEXT
);
```
El panel de estado sale de los mensajes `assistant` terminados (`json_extract` sobre `result`).

## 4. Eventos SSE
Formato: `event: <tipo>\ndata: <json>\n\n`.
| Evento | Cuándo | `data` |
|---|---|---|
| `start` | Nada más crear la ejecución | `conversation_id`, `message_id` |
| `agent_start` | El supervisor elige agente | `agent` |
| `agent_end` | Termina un agente | `agent`, `summary` (p. ej. «Predicción: 52 min, disrupción»), `elapsed_ms` |
| `final` | Fin del grafo | `QueryResponse` completo + `drafts` con su id |
| `error` | Excepción | `message` |
| `ping` | Cada 15 s sin eventos | `{}` |

## 5. Cambios por módulo
### `config/settings.py` y `.env.example`
- `APP_DB_PATH` = `DATA_DIR/sgida.db` (sobrescribible). `.gitignore`: `data/sgida.db`.

### `graph/supervisor.py`
- Nueva `stream_query(user_query, criterion)`: generador que produce `("update", nodo, cambios)` y, al final, `("final", estado)`. `run_query` no cambia (lo usa la CLI).

### `api/services/conversation_store.py` (nuevo)
- `init_db()`, `create_conversation`, `add_user_message`, `create_assistant_message`, `append_progress`, `finish_message`, `fail_message`, `mark_interrupted_running()`, `list_conversations`, `get_conversation`, `mark_draft_sent`, más las consultas del panel.

### `api/services/query_service.py`
- `start(query, criterion, conversation_id) -> Run`: guarda los mensajes, lanza el hilo y devuelve el objeto con la cola. `execute()` (P7-a) llama a `start()` y espera al final.
- Resúmenes de `agent_end` en una función pura `summarize(agent, update)` (fácil de probar).

### `api/services/history_service.py`
- `get_recent_activity()` y `get_metrics()` leen de SQLite con la misma forma de salida; se elimina `record_activity` y la lista en memoria.

### Rutas
- `routes/query.py`: `POST /api/query/stream` (`StreamingResponse`, `media_type="text/event-stream"`, cabeceras `Cache-Control: no-cache`, `X-Accel-Buffering: no`).
- `routes/conversations.py` (nueva): `GET /api/conversations`, `GET /api/conversations/{id}`, `POST /api/drafts/{id}/send`.
- `app.py`: `init_db()` y `mark_interrupted_running()` al arrancar (evento `lifespan`).

### Frontend
- `src/lib/sse.js`: lee la respuesta con `getReader()` + `TextDecoder` y separa eventos por línea en blanco.
- `App.jsx`: guarda `conversationId` en estado y en `localStorage`.
- `ConversationList.jsx` (nuevo): barra lateral en la pestaña Chat con «Nueva conversación» y la lista.
- `ChatPanel.jsx`: carga la conversación por id; al enviar, muestra el mensaje en curso con sus pasos («✓ Agente analítico: predicción 52 min» / «⏳ Agente de disrupciones… 3:12»); si al cargar hay un mensaje `running`, consulta la conversación cada 10 s hasta que termine; enviar borrador → `/api/drafts/{id}/send`.
- `DashboardPanel.jsx`: se quita el aviso «historial en memoria».

## 6. Tests
- `tests/unit/test_conversation_store.py`: CRUD, progreso, borradores, interrumpidas, métricas (base temporal en `tmp_path`).
- `tests/unit/test_history_service.py`: se reescribe sobre la base temporal.
- `tests/unit/test_query_service.py`: `summarize` y el hilo con un `stream_query` simulado: guarda el resultado aunque nadie lea la cola.
- `tests/integration/test_api_routes.py`: los de `/api/query` se adaptan al nuevo simulado; nuevos para `/query/stream` (orden de eventos, `final`, `error`), `/conversations` y `/drafts/{id}/send`.
- `test_supervisor.py`: `stream_query` con LLM simulado produce los nodos en orden y el mismo estado final que `run_query`.
- Frontend: no tiene tests (llegan con B9); prueba manual tuya.

## 7. Documentación
README (endpoints y `sgida.db`), docstrings de `history_service` y `99_devlog.md`.
