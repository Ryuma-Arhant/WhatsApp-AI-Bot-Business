import pytest

from config.settings import OWNER_ID
from database.conversations_repo import save_message, upsert_conversation
from database.settings_repo import get_settings, upsert_connection
from database.templates_repo import list_templates, upsert_template
from handlers.command_handler import handle_owner_command
from tests._helpers import PHONE_NUMBER_ID, FakeClient


@pytest.fixture
def client():
    return FakeClient()


def _run(client, text):
    handle_owner_command(client, text)
    return client.texts_to(OWNER_ID)[-1]


def test_help_and_start(client):
    assert "Your AI assistant" in _run(client, "/help")
    assert "Your AI assistant" in _run(client, "/start")


def test_unknown_command(client):
    assert "Unknown command /nope" in _run(client, "/nope")


def test_command_name_is_case_insensitive(client):
    assert "Your AI assistant" in _run(client, "/HELP")


def test_status_without_connection(client):
    assert "❌ Not connected" in _run(client, "/status")


def test_status_with_connection_and_stats(client):
    upsert_connection(PHONE_NUMBER_ID, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(PHONE_NUMBER_ID, "1555", "1555", "Tushar", None, pending=True)
    save_message(PHONE_NUMBER_ID, "1555", "user", "hi")

    text = _run(client, "/status")
    assert "✅ Active" in text
    assert "Messages received: 1" in text
    assert "Awaiting reply: 1" in text


def test_autoreply_on_off(client):
    assert "on 🟢" in _run(client, "/autoreply on")
    assert get_settings(OWNER_ID)["auto_reply"] == 1
    assert "off 🔴" in _run(client, "/autoreply OFF")
    assert get_settings(OWNER_ID)["auto_reply"] == 0
    assert "Usage" in _run(client, "/autoreply maybe")


def test_hours_set_and_clear(client):
    assert "09:00 – 18:00" in _run(client, "/hours 09:00-18:00")
    settings = get_settings(OWNER_ID)
    assert (settings["hours_start"], settings["hours_end"]) == ("09:00", "18:00")

    assert "removed" in _run(client, "/hours off")
    assert get_settings(OWNER_ID)["hours_start"] is None


@pytest.mark.parametrize("arg", ["", "9", "25:00-18:00", "aa:bb-cc:dd"])
def test_hours_rejects_bad_input(client, arg):
    reply = _run(client, f"/hours {arg}".strip())
    assert "Usage" in reply or "Format" in reply or "Invalid" in reply
    assert get_settings(OWNER_ID)["hours_start"] is None


def test_timezone(client):
    assert "UTC+5.5" in _run(client, "/timezone +5.5")
    assert get_settings(OWNER_ID)["tz_offset_minutes"] == 330
    assert "Invalid" in _run(client, "/timezone +20")


def test_debounce(client):
    assert "wait 30s" in _run(client, "/debounce 30")
    assert get_settings(OWNER_ID)["debounce_seconds"] == 30
    assert "off" in _run(client, "/debounce off")
    assert get_settings(OWNER_ID)["debounce_seconds"] == 0
    assert "Invalid" in _run(client, "/debounce 9999")
    assert "Currently: off" in _run(client, "/debounce")


def test_context_set_show_and_limit(client):
    assert "No context set" in _run(client, "/context")
    assert "saved" in _run(client, "/context We sell cakes.")
    assert "We sell cakes." in _run(client, "/context show")
    assert "too long" in _run(client, "/context " + "x" * 3001)


def test_context_accepts_multiline_text(client):
    _run(client, "/context\nLine one.\nLine two.")
    assert get_settings(OWNER_ID)["business_context"] == "Line one.\nLine two."


def test_pending(client):
    assert "No chats" in _run(client, "/pending")
    upsert_conversation(PHONE_NUMBER_ID, "1555", "1555", "Tushar (+1555)", None, pending=True)
    assert "Tushar (+1555)" in _run(client, "/pending")


def test_template_add_list_del(client):
    assert "Usage" in _run(client, "/template add onlyname")
    assert "saved" in _run(client, "/template add Hello Hi there, how can I help?")
    assert [t["name"] for t in list_templates(OWNER_ID)] == ["hello"]
    assert "Hi there, how can I help?" in _run(client, "/template list")
    assert "deleted" in _run(client, "/template del hello")
    assert "not found" in _run(client, "/template del hello")
    assert "No templates" in _run(client, "/template list")
    assert "Unknown subcommand" in _run(client, "/template nope")


def test_template_existing_entry_is_overwritten(client):
    upsert_template(OWNER_ID, "hi", "old")
    _run(client, "/template add hi new text")
    assert list_templates(OWNER_ID)[0]["text"] == "new text"


def test_reply_failure_does_not_raise():
    client = FakeClient(fail_for=OWNER_ID)
    handle_owner_command(client, "/help")  # must not raise
