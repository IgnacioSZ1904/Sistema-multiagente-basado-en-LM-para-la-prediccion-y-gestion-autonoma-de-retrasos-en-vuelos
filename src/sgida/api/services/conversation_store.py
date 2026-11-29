"""
src/sgida/api/services/conversation_store.py
============================================
Almacén persistente de conversaciones, mensajes y borradores de
notificación (evolutivo B6-streaming-historial).

Usa SQLite (`Settings.APP_DB_PATH`, por defecto `data/sgida.db`) con el
módulo `sqlite3` de la biblioteca estándar:
  - Es la base de datos habitual para estado de aplicación: muchas
    escrituras pequeñas (cada paso del grafo actualiza el progreso).
  - DuckDB (que ya usamos para los vuelos) está pensada para análisis y
    solo admite un proceso escritor por fichero.

Concurrencia: cada consulta se ejecuta en su propio hilo
(`query_service`), y `sqlite3` no deja usar una conexión desde otro
hilo distinto del que la creó. Por eso cada operación abre su propia
conexión, hace una transacción corta y la cierra (abrir una conexión
SQLite cuesta microsegundos). El modo WAL permite leer mientras otro
hilo escribe.

Las tablas se crean la primera vez que se usa cada fichero, así que no
hace falta un paso de instalación.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from sgida.config.settings import Settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id         TEXT NOT NULL REFERENCES conversations(id),
    role                    TEXT NOT NULL,   -- 'user' | 'assistant'
    content                 TEXT NOT NULL,   -- consulta o final_response
    status                  TEXT NOT NULL,   -- 'done' | 'running' | 'error' | 'interrupted'
    query                   TEXT,            -- (assistant) consulta que responde
    optimization_criterion  TEXT,
    progress                TEXT,            -- JSON: pasos del grafo
    result                  TEXT,            -- JSON: QueryResponse + flight_context
    error                   TEXT,
    created_at              TEXT NOT NULL,
    finished_at             TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS drafts (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id        INTEGER NOT NULL REFERENCES messages(id),
    recipient_type    TEXT NOT NULL,
    message           TEXT NOT NULL,
    flight_reference  TEXT NOT NULL DEFAULT '',
    channel           TEXT NOT NULL DEFAULT 'email',
    status            TEXT NOT NULL DEFAULT 'draft',   -- 'draft' | 'sent'
    sent_at           TEXT
);
"""

_TITLE_MAX_CHARS = 60

# Ficheros cuyo esquema ya se ha creado en este proceso.
_initialized: set[str] = set()
_init_lock = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _ensure_schema(path: str) -> None:
    with _init_lock:
        if path in _initialized:
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(_SCHEMA)
        finally:
            con.close()
        _initialized.add(path)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """
    Abre una conexión a `Settings.APP_DB_PATH` dentro de una transacción:
    confirma al salir sin error, deshace si hay excepción y siempre cierra.
    Se lee la ruta en cada llamada para que los tests puedan cambiarla.
    """
    path = str(Settings.APP_DB_PATH)
    _ensure_schema(path)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:  # transacción: commit o rollback
            yield con
    finally:
        con.close()


def _loads(value: str | None) -> Any:
    return json.loads(value) if value else None


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------

def create_conversation(first_query: str) -> str:
    """Crea una conversación titulada con el inicio de su primera consulta."""
    conversation_id = str(uuid.uuid4())
    title = " ".join(first_query.split())[:_TITLE_MAX_CHARS] or "Conversación"
    now = _now()
    with connect() as con:
        con.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conversation_id, title, now, now),
        )
    return conversation_id


def conversation_exists(conversation_id: str) -> bool:
    with connect() as con:
        row = con.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    return row is not None


def _touch(con: sqlite3.Connection, conversation_id: str, now: str) -> None:
    con.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))


def add_user_message(conversation_id: str, content: str) -> int:
    now = _now()
    with connect() as con:
        cur = con.execute(
            "INSERT INTO messages (conversation_id, role, content, status, created_at, finished_at) "
            "VALUES (?, 'user', ?, 'done', ?, ?)",
            (conversation_id, content, now, now),
        )
        _touch(con, conversation_id, now)
    return int(cur.lastrowid)


def create_assistant_message(conversation_id: str, query: str, optimization_criterion: str | None) -> int:
    """Mensaje de respuesta vacío, en estado 'running', que se irá completando."""
    now = _now()
    with connect() as con:
        cur = con.execute(
            "INSERT INTO messages (conversation_id, role, content, status, query, "
            "optimization_criterion, progress, created_at) "
            "VALUES (?, 'assistant', '', 'running', ?, ?, '[]', ?)",
            (conversation_id, query, optimization_criterion, now),
        )
        _touch(con, conversation_id, now)
    return int(cur.lastrowid)


def update_progress(message_id: int, steps: list[dict[str, Any]]) -> None:
    """Sustituye la lista de pasos del grafo de un mensaje en curso."""
    with connect() as con:
        con.execute("UPDATE messages SET progress = ? WHERE id = ?", (_dumps(steps), message_id))


def finish_message(message_id: int, result: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Guarda el resultado final de una consulta y sus borradores de
    notificación. Devuelve los borradores ya con su id, que es lo que el
    frontend necesita para enviarlos.
    """
    now = _now()
    with connect() as con:
        con.execute(
            "UPDATE messages SET status = 'done', content = ?, result = ?, error = ?, finished_at = ? "
            "WHERE id = ?",
            (result.get("final_response") or "", _dumps(result), result.get("error"), now, message_id),
        )
        for draft in result.get("draft_notifications") or []:
            con.execute(
                "INSERT INTO drafts (message_id, recipient_type, message, flight_reference, channel) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    message_id,
                    draft.get("recipient_type", "operator"),
                    draft.get("message", ""),
                    draft.get("flight_reference") or "",
                    draft.get("channel") or "email",
                ),
            )
        _touch_by_message(con, message_id, now)
        rows = con.execute("SELECT * FROM drafts WHERE message_id = ? ORDER BY id", (message_id,)).fetchall()
    return [dict(row) for row in rows]


def fail_message(message_id: int, error: str) -> None:
    now = _now()
    with connect() as con:
        con.execute(
            "UPDATE messages SET status = 'error', error = ?, finished_at = ? WHERE id = ?",
            (error, now, message_id),
        )
        _touch_by_message(con, message_id, now)


def _touch_by_message(con: sqlite3.Connection, message_id: int, now: str) -> None:
    con.execute(
        "UPDATE conversations SET updated_at = ? "
        "WHERE id = (SELECT conversation_id FROM messages WHERE id = ?)",
        (now, message_id),
    )


def mark_interrupted_running() -> int:
    """
    Al arrancar el backend, ningún hilo de consulta sigue vivo: los
    mensajes que quedaron 'running' (el proceso se paró a mitad) pasan a
    'interrupted' para que no aparezcan «en curso» para siempre.
    Devuelve cuántos ha marcado.
    """
    with connect() as con:
        cur = con.execute(
            "UPDATE messages SET status = 'interrupted', "
            "error = 'La consulta se interrumpió porque el backend se reinició.', finished_at = ? "
            "WHERE status = 'running'",
            (_now(),),
        )
    return cur.rowcount


def mark_draft_sent(draft_id: int) -> dict[str, Any] | None:
    with connect() as con:
        con.execute("UPDATE drafts SET status = 'sent', sent_at = ? WHERE id = ?", (_now(), draft_id))
        row = con.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

def get_draft(draft_id: int) -> dict[str, Any] | None:
    with connect() as con:
        row = con.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    return dict(row) if row else None


def list_conversations(limit: int = 50) -> list[dict[str, Any]]:
    """Conversaciones más recientes primero (por última actividad)."""
    with connect() as con:
        rows = con.execute(
            "SELECT id, title, created_at, updated_at FROM conversations "
            "ORDER BY updated_at DESC, rowid DESC LIMIT ?",  # rowid: desempate en el mismo segundo
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_conversation(conversation_id: str) -> dict[str, Any] | None:
    """Conversación con sus mensajes en orden y los borradores de cada uno."""
    with connect() as con:
        conversation = con.execute(
            "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if conversation is None:
            return None
        messages = con.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,)
        ).fetchall()
        drafts = con.execute(
            "SELECT d.* FROM drafts d JOIN messages m ON m.id = d.message_id "
            "WHERE m.conversation_id = ? ORDER BY d.id",
            (conversation_id,),
        ).fetchall()

    drafts_by_message: dict[int, list[dict[str, Any]]] = {}
    for draft in drafts:
        drafts_by_message.setdefault(draft["message_id"], []).append(dict(draft))

    result = dict(conversation)
    result["messages"] = [
        {
            **dict(message),
            "progress": _loads(message["progress"]) or [],
            "result": _loads(message["result"]),
            "drafts": drafts_by_message.get(message["id"], []),
        }
        for message in messages
    ]
    return result
