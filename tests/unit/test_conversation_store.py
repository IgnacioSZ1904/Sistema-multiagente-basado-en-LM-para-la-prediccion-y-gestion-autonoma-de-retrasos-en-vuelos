"""
tests/unit/test_conversation_store.py
=====================================
Tests de src/sgida/api/services/conversation_store.py (evolutivo
B6-streaming-historial). Cada test usa una base SQLite vacía en
`tmp_path` (fixture `_app_database` de conftest).
"""

from __future__ import annotations

import sqlite3

from sgida.api.services import conversation_store as store


def _result(**overrides):
    result = {"final_response": "Respuesta.", "draft_notifications": [], "error": None}
    result.update(overrides)
    return result


class TestSchema:
    def test_tables_are_created_on_first_use(self, _app_database):
        store.list_conversations()

        con = sqlite3.connect(_app_database)
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        con.close()
        assert {"conversations", "messages", "drafts"} <= tables


class TestConversations:
    def test_title_is_first_query_trimmed(self):
        conversation_id = store.create_conversation("  ¿Retraso   del AA1?  " + "x" * 100)

        title = store.get_conversation(conversation_id)["title"]
        assert title.startswith("¿Retraso del AA1?")
        assert len(title) == 60

    def test_get_unknown_conversation_returns_none(self):
        assert store.get_conversation("no-existe") is None
        assert store.conversation_exists("no-existe") is False

    def test_messages_come_back_in_order_with_parsed_json(self):
        conversation_id = store.create_conversation("q")
        store.add_user_message(conversation_id, "q")
        message_id = store.create_assistant_message(conversation_id, "q", "min_cost")
        store.update_progress(message_id, [{"agent": "analytical_agent", "status": "running"}])

        user, assistant = store.get_conversation(conversation_id)["messages"]
        assert (user["role"], user["status"]) == ("user", "done")
        assert assistant["status"] == "running"
        assert assistant["optimization_criterion"] == "min_cost"
        assert assistant["progress"] == [{"agent": "analytical_agent", "status": "running"}]
        assert assistant["result"] is None


class TestFinishAndFail:
    def test_finish_stores_result_and_drafts(self):
        conversation_id = store.create_conversation("q")
        message_id = store.create_assistant_message(conversation_id, "q", None)
        drafts = store.finish_message(message_id, _result(draft_notifications=[
            {"recipient_type": "passenger", "message": "Retraso.", "flight_reference": "AA1", "channel": "sms"},
        ]))

        assert drafts[0]["status"] == "draft"
        assert drafts[0]["channel"] == "sms"
        message = store.get_conversation(conversation_id)["messages"][0]
        assert message["status"] == "done"
        assert message["content"] == "Respuesta."
        assert message["result"]["final_response"] == "Respuesta."
        assert message["drafts"][0]["id"] == drafts[0]["id"]

    def test_fail_marks_error(self):
        conversation_id = store.create_conversation("q")
        message_id = store.create_assistant_message(conversation_id, "q", None)
        store.fail_message(message_id, "falló")

        message = store.get_conversation(conversation_id)["messages"][0]
        assert (message["status"], message["error"]) == ("error", "falló")
        assert message["finished_at"] is not None

    def test_mark_interrupted_only_touches_running(self):
        conversation_id = store.create_conversation("q")
        running = store.create_assistant_message(conversation_id, "q", None)
        finished = store.create_assistant_message(conversation_id, "q", None)
        store.finish_message(finished, _result())

        assert store.mark_interrupted_running() == 1
        statuses = {m["id"]: m["status"] for m in store.get_conversation(conversation_id)["messages"]}
        assert statuses == {running: "interrupted", finished: "done"}


class TestDrafts:
    def test_mark_draft_sent(self):
        conversation_id = store.create_conversation("q")
        message_id = store.create_assistant_message(conversation_id, "q", None)
        [draft] = store.finish_message(message_id, _result(draft_notifications=[
            {"recipient_type": "operator", "message": "Aviso."},
        ]))

        sent = store.mark_draft_sent(draft["id"])
        assert sent["status"] == "sent"
        assert sent["sent_at"] is not None
        assert store.get_draft(draft["id"])["status"] == "sent"

    def test_unknown_draft_returns_none(self):
        assert store.get_draft(999) is None
        assert store.mark_draft_sent(999) is None
