import pytest

import handlers.callback_handler as callback_handler
from config.settings import OWNER_ID
from database.conversations_repo import get_all_pending, get_conversation_history, save_message, upsert_conversation
from database.settings_repo import upsert_connection
from database.templates_repo import list_templates, upsert_template
from handlers.callback_handler import handle_owner_action
from tests._helpers import PHONE_NUMBER_ID, FakeClient

CONN = PHONE_NUMBER_ID
CHAT = "15557770000"


@pytest.fixture
def client():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    return FakeClient()


def _template_id(name):
    return next(t["id"] for t in list_templates(OWNER_ID) if t["name"] == name)


# -- tpl_list --


def test_template_list_sends_picker(client):
    upsert_template(OWNER_ID, "hello", "Hi there!")
    upsert_template(OWNER_ID, "bye", "Goodbye!")

    handle_owner_action(client, f"tpl_list:{CHAT}")

    kind, payload = client.last_to(OWNER_ID)
    assert kind == "list"
    row_ids = [row[0] for row in payload["rows"]]
    assert f"tpl_send:{_template_id('hello')}:{CHAT}" in row_ids
    assert len(row_ids) == 2


def test_template_list_without_templates(client):
    handle_owner_action(client, f"tpl_list:{CHAT}")
    assert "No templates" in client.texts_to(OWNER_ID)[-1]


# -- tpl_send --


def test_template_send_delivers_and_records(client, monkeypatch):
    cancelled = []
    monkeypatch.setattr(callback_handler, "_cancel_debounce", lambda key: cancelled.append(key))
    upsert_template(OWNER_ID, "hello", "Hi there!")
    upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)

    handle_owner_action(client, f"tpl_send:{_template_id('hello')}:{CHAT}")

    assert client.texts_to(CHAT) == ["Hi there!"]
    assert get_conversation_history(CONN, CHAT)[-1]["role"] == "assistant"
    assert get_all_pending() == []
    assert (CONN, CHAT) in cancelled
    assert "sent to +15557770000" in client.texts_to(OWNER_ID)[-1]


def test_template_send_unknown_template(client):
    handle_owner_action(client, f"tpl_send:999:{CHAT}")
    assert client.texts_to(CHAT) == []
    assert "Template not found" in client.texts_to(OWNER_ID)[-1]


def test_template_send_blocked_when_connection_inactive():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    client = FakeClient()
    upsert_template(OWNER_ID, "hello", "Hi there!")

    handle_owner_action(client, f"tpl_send:{_template_id('hello')}:{CHAT}")

    assert client.texts_to(CHAT) == []
    assert "No active connection" in client.texts_to(OWNER_ID)[-1]


def test_template_send_failure_reports_to_owner():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    client = FakeClient(fail_for=CHAT)
    upsert_template(OWNER_ID, "hello", "Hi there!")

    handle_owner_action(client, f"tpl_send:{_template_id('hello')}:{CHAT}")

    assert "Send failed" in client.texts_to(OWNER_ID)[-1]
    assert get_conversation_history(CONN, CHAT) == []


# -- ar_now --


def test_ar_now_generates_and_sends(client, monkeypatch):
    save_message(CONN, CHAT, "user", "Do you deliver?")
    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: "Yes, we do!")

    handle_owner_action(client, f"ar_now:{CHAT}")

    assert client.texts_to(CHAT) == ["Yes, we do!"]
    assert get_conversation_history(CONN, CHAT)[-1]["text"] == "Yes, we do!"
    assert "AI reply sent" in client.texts_to(OWNER_ID)[-1]


def test_ar_now_without_customer_messages(client):
    handle_owner_action(client, f"ar_now:{CHAT}")
    assert "No messages to reply to" in client.texts_to(OWNER_ID)[-1]


def test_ar_now_ai_failure(client, monkeypatch):
    save_message(CONN, CHAT, "user", "Do you deliver?")
    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: None)

    handle_owner_action(client, f"ar_now:{CHAT}")

    assert client.texts_to(CHAT) == []
    assert "Could not generate" in client.texts_to(OWNER_ID)[-1]


# -- misc --


@pytest.mark.parametrize("action", ["cancel", "bogus", "tpl_send:notanumber:123", "tpl_send:1"])
def test_unknown_or_malformed_actions_are_ignored(client, action):
    handle_owner_action(client, action)
    assert client.sent == []
