import pytest

import handlers.business_handler as business_handler
from config.settings import OWNER_ID
from database.conversations_repo import (
    get_conversation_history,
    get_message_count,
    save_message,
    upsert_conversation,
)
from database.settings_repo import set_setting, upsert_connection
from database.style_repo import get_contact_style, save_contact_style
from handlers.business_handler import (
    _get_or_refresh_style,
    handle_customer_message,
    handle_owner_echo,
)
from tests._helpers import PHONE_NUMBER_ID, FakeClient

CONN = PHONE_NUMBER_ID
CHAT = "15557770000"


@pytest.fixture
def client():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    return FakeClient()


def _always(monkeypatch, name, value):
    """Patch a handlers.business_handler-level import to a fixed value/callable."""
    monkeypatch.setattr(business_handler, name, value)


def _owner_notification(client):
    kind, payload = client.last_to(OWNER_ID)
    return payload["text"]


# --------------------------------------------------
# guard clauses / owner echoes
# --------------------------------------------------


def test_message_ignored_when_connection_missing():
    client = FakeClient(phone_number_id="no-such-number")
    handle_customer_message(client, CHAT, "Tushar", "hi")
    assert client.sent == []
    assert get_message_count("no-such-number", CHAT) == 0


def test_message_ignored_when_connection_inactive():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    client = FakeClient()
    handle_customer_message(client, CHAT, "Tushar", "hi")
    assert client.sent == []
    assert get_message_count(CONN, CHAT) == 0


def test_owner_echo_saves_owner_message_and_clears_pending(client, monkeypatch):
    upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)
    cancelled = []
    _always(monkeypatch, "_cancel_debounce", lambda key: cancelled.append(key))

    handle_owner_echo(client, CHAT, "On it!")

    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "owner"
    assert history[-1]["text"] == "On it!"
    assert (CONN, CHAT) in cancelled
    assert client.sent == []  # no notification for the owner's own message


# --------------------------------------------------
# customer messages, no auto-reply
# --------------------------------------------------


def test_customer_message_within_hours_no_autoreply_notifies_pending(client, monkeypatch):
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert len(client.sent) == 1
    kind, to, payload = client.sent[0]
    assert to == OWNER_ID
    assert kind == "buttons"
    assert "⏳ Awaiting your reply" in payload["text"]
    assert "Inquiry" in payload["text"]
    assert "Tushar (+15557770000)" in payload["text"]
    assert (f"ar_now:{CHAT}", "🤖 AI reply") in payload["buttons"]


def test_notification_offers_template_button_when_templates_exist(client, monkeypatch):
    from database.templates_repo import upsert_template

    upsert_template(OWNER_ID, "hello", "Hi!")
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    handle_customer_message(client, CHAT, "Tushar", "hi")

    _, payload = client.last_to(OWNER_ID)
    assert (f"tpl_list:{CHAT}", "📝 Template") in payload["buttons"]


def test_customer_message_blocked_when_connection_cannot_reply(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=False, is_active=True)
    client = FakeClient()
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    def boom(*a, **kw):
        raise AssertionError("generate_reply should never be called when can_reply is False")

    _always(monkeypatch, "generate_reply", boom)

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert "⏳ Awaiting your reply" in _owner_notification(client)


def test_non_text_message_uses_placeholder_and_skips_classification(client, monkeypatch):
    calls = []
    _always(monkeypatch, "classify_message", lambda text: calls.append(text) or "inquiry")

    handle_customer_message(client, CHAT, None, "")

    assert calls == []
    text = _owner_notification(client)
    assert "[non-text message]" in text
    assert "📨" in text
    assert "+15557770000" in text


# --------------------------------------------------
# auto-reply paths
# --------------------------------------------------


def test_autoreply_on_generates_and_sends_reply(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert client.texts_to(CHAT) == ["Yes, we have it!"]
    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "assistant"
    assert history[-1]["text"] == "Yes, we have it!"
    assert "✅ Auto-reply sent" in _owner_notification(client)


def test_autoreply_records_sent_id_so_its_echo_is_ignored(client, monkeypatch):
    from database.dedupe_repo import claim_message

    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes!")
    sent_ids = []
    original = client.send_text

    def capture(to, text):
        mid = original(to, text)
        sent_ids.append(mid)
        return mid

    client.send_text = capture

    handle_customer_message(client, CHAT, "Tushar", "hi")

    assert sent_ids and claim_message(sent_ids[0]) is False  # already claimed


def test_autoreply_fires_outside_business_hours_even_when_off(client, monkeypatch):
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "is_within_business_hours", lambda *a, **kw: False)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "We're closed, but here's an answer.")

    handle_customer_message(client, CHAT, "Tushar", "Are you open?")

    assert client.texts_to(CHAT) == ["We're closed, but here's an answer."]


def test_autoreply_ai_failure_notifies_owner_and_keeps_pending(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: None)

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert client.texts_to(CHAT) == []
    assert "⚠️ AI unavailable" in _owner_notification(client)
    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)


def test_autoreply_exception_is_treated_as_failure(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    def boom(*a, **kw):
        raise RuntimeError("gemini is down")

    _always(monkeypatch, "generate_reply", boom)

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert "⚠️ AI unavailable" in _owner_notification(client)


def test_autoreply_send_failure_is_swallowed_and_reported_as_not_replied(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")

    client = FakeClient(fail_for=CHAT)
    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)
    assert "⏳ Awaiting your reply" in _owner_notification(client)


def test_owner_notification_failure_does_not_raise(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    client = FakeClient(fail_for=OWNER_ID)
    handle_customer_message(client, CHAT, "Tushar", "Hi!")

    assert client.sent == []


def test_owner_window_closed_falls_back_to_template(monkeypatch):
    import services.messenger as messenger
    from services.whatsapp_client import REENGAGEMENT_ERROR_CODE

    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    monkeypatch.setattr(messenger, "OWNER_NOTIFY_TEMPLATE", "owner_alert")
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    client = FakeClient(fail_for=OWNER_ID, fail_code=REENGAGEMENT_ERROR_CODE)
    handle_customer_message(client, CHAT, "Tushar", "Hi!\nAre you open?")

    kind, payload = client.last_to(OWNER_ID)
    assert kind == "template"
    assert payload["name"] == "owner_alert"
    assert "\n" not in payload["params"][0]  # templates reject newlines in params
    assert "Are you open?" in payload["params"][0]


# --------------------------------------------------
# debounced auto-reply
# --------------------------------------------------


def test_autoreply_schedules_debounced_reply_by_default(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)  # debounce_seconds left at its default (45)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    scheduled = []
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: scheduled.append((key, seconds, cb)))

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert len(scheduled) == 1
    key, seconds, _ = scheduled[0]
    assert key == (CONN, CHAT)
    assert seconds == 45
    assert client.texts_to(CHAT) == []
    assert "🕒 Auto-reply in 45s" in _owner_notification(client)


def test_debounced_reply_fires_after_quiet_period(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: cb())

    handle_customer_message(client, CHAT, "Tushar", "Do you have this?")

    assert client.texts_to(CHAT) == ["Yes, we have it!"]
    assert get_conversation_history(CONN, CHAT)[-1]["role"] == "assistant"
    assert any("after pause" in t for t in client.texts_to(OWNER_ID))


def test_debounce_collapses_burst_into_one_reply(client, monkeypatch):
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    reply_calls = []

    def fake_generate_reply(text, history, *a, **kw):
        reply_calls.append(text)
        return "Got all three, here's one answer."

    _always(monkeypatch, "generate_reply", fake_generate_reply)

    scheduled = []
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: scheduled.append(cb))

    for text in ("msg one", "msg two", "msg three"):
        handle_customer_message(client, CHAT, "Tushar", text)

    assert len(scheduled) == 3
    assert client.texts_to(CHAT) == []

    scheduled[-1]()

    assert client.texts_to(CHAT) == ["Got all three, here's one answer."]
    assert len(reply_calls) == 1
    history = get_conversation_history(CONN, CHAT)
    assert [r["text"] for r in history if r["role"] == "user"] == ["msg one", "msg two", "msg three"]


def test_send_debounced_reply_skips_if_owner_already_replied(client):
    save_message(CONN, CHAT, "user", "hi")
    save_message(CONN, CHAT, "owner", "already handled it")

    business_handler._send_debounced_reply(client, CONN, CHAT)

    assert client.sent == []


def test_send_debounced_reply_notifies_on_ai_failure(client, monkeypatch):
    save_message(CONN, CHAT, "user", "hi")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: None)

    business_handler._send_debounced_reply(client, CONN, CHAT)

    assert client.texts_to(CHAT) == []
    assert "⚠️ AI unavailable" in _owner_notification(client)


def test_send_debounced_reply_noop_when_connection_inactive():
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    client = FakeClient()
    save_message(CONN, CHAT, "user", "hi")

    business_handler._send_debounced_reply(client, CONN, CHAT)

    assert client.sent == []


# --------------------------------------------------
# _get_or_refresh_style
# --------------------------------------------------


def test_style_not_analyzed_below_threshold(monkeypatch):
    upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)

    calls = []
    _always(monkeypatch, "analyze_style", lambda history: calls.append(1) or "should not be used")

    assert _get_or_refresh_style(CONN, CHAT) is None
    assert calls == []


def test_style_analyzed_once_threshold_reached(monkeypatch):
    for _ in range(5):
        upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)
    save_message(CONN, CHAT, "user", "hi")
    save_message(CONN, CHAT, "owner", "hello")

    _always(monkeypatch, "analyze_style", lambda history: "When writing to this person, match this style: casual.")

    result = _get_or_refresh_style(CONN, CHAT)
    assert result == "When writing to this person, match this style: casual."
    assert get_contact_style(CHAT)["style_summary"] == result


def test_style_uses_cache_when_below_reanalysis_interval(monkeypatch):
    for _ in range(5):
        upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)
    save_contact_style(CHAT, CONN, "Cached style.", 5)

    calls = []
    _always(monkeypatch, "analyze_style", lambda history: calls.append(1) or "new style")

    assert _get_or_refresh_style(CONN, CHAT) == "Cached style."
    assert calls == []


def test_style_reanalyzes_after_interval(monkeypatch):
    for _ in range(25):
        upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)
    save_contact_style(CHAT, CONN, "Old style.", 5)

    _always(monkeypatch, "analyze_style", lambda history: "New style.")

    assert _get_or_refresh_style(CONN, CHAT) == "New style."
    assert get_contact_style(CHAT)["style_summary"] == "New style."


def test_style_falls_back_to_cache_when_reanalysis_fails(monkeypatch):
    for _ in range(25):
        upsert_conversation(CONN, CHAT, CHAT, "Tushar", None, pending=True)
    save_contact_style(CHAT, CONN, "Old style.", 5)

    _always(monkeypatch, "analyze_style", lambda history: None)

    assert _get_or_refresh_style(CONN, CHAT) == "Old style."
