import pytest

import handlers.business_handler as business_handler
import handlers.webhook_router as router
from config.settings import OWNER_ID
from database.conversations_repo import get_conversation_history, get_message_count
from database.dedupe_repo import claim_message
from database.settings_repo import get_settings, upsert_connection
from handlers.webhook_router import extract_text, process_webhook
from tests._helpers import (
    PHONE_NUMBER_ID,
    FakeClient,
    button_reply_message,
    echoes_payload,
    messages_payload,
    text_message,
)

CONN = PHONE_NUMBER_ID
CUSTOMER = "15557770000"


@pytest.fixture
def client(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    monkeypatch.setattr(business_handler, "classify_message", lambda text: "inquiry")
    return FakeClient()


def test_extract_text_variants():
    assert extract_text({"type": "text", "text": {"body": "hi"}}) == "hi"
    assert extract_text({"type": "image", "image": {"id": "x", "caption": "look"}}) == "look"
    assert extract_text({"type": "image", "image": {"id": "x"}}) == ""
    assert extract_text({"type": "audio", "audio": {"id": "x"}}) == ""
    assert extract_text({"type": "button", "button": {"text": "Yes"}}) == "Yes"
    assert extract_text({}) == ""


def test_customer_message_is_saved_and_owner_notified(client):
    process_webhook(client, messages_payload([text_message(CUSTOMER, "Hello!")], contacts=[(CUSTOMER, "Tushar")]))

    assert get_conversation_history(CONN, CUSTOMER)[-1]["text"] == "Hello!"
    _, payload = client.last_to(OWNER_ID)
    assert "Tushar (+15557770000)" in payload["text"]


def test_duplicate_delivery_is_processed_once(client):
    payload = messages_payload([text_message(CUSTOMER, "Hello!", msg_id="wamid.dup")])
    process_webhook(client, payload)
    process_webhook(client, payload)

    assert get_message_count(CONN, CUSTOMER) == 1
    assert len(client.sent) == 1


def test_owner_slash_command_is_routed_to_commands(client):
    process_webhook(client, messages_payload([text_message(OWNER_ID, "/autoreply on")]))

    assert get_settings(OWNER_ID)["auto_reply"] == 1
    assert get_message_count(CONN, OWNER_ID) == 0  # owner is never treated as a customer


def test_owner_plain_text_gets_help_hint(client):
    process_webhook(client, messages_payload([text_message(OWNER_ID, "hello bot")]))
    assert "/help" in client.texts_to(OWNER_ID)[-1]


def test_owner_button_tap_is_routed_to_actions(client, monkeypatch):
    calls = []
    monkeypatch.setattr(router, "handle_owner_action", lambda c, action_id: calls.append(action_id))

    process_webhook(client, messages_payload([button_reply_message(OWNER_ID, f"ar_now:{CUSTOMER}")]))

    assert calls == [f"ar_now:{CUSTOMER}"]


def test_reactions_are_ignored(client):
    reaction = {"from": CUSTOMER, "id": "wamid.r1", "type": "reaction", "reaction": {"emoji": "👍"}}
    process_webhook(client, messages_payload([reaction]))
    assert client.sent == []
    assert get_message_count(CONN, CUSTOMER) == 0


def test_media_without_caption_still_notifies(client):
    image = {"from": CUSTOMER, "id": "wamid.i1", "type": "image", "image": {"id": "media1"}}
    process_webhook(client, messages_payload([image]))
    assert "[non-text message]" in client.last_to(OWNER_ID)[1]["text"]


def test_other_phone_number_is_ignored(client):
    process_webhook(client, messages_payload([text_message(CUSTOMER, "hi")], phone_number_id="999"))
    assert client.sent == []


def test_non_whatsapp_object_is_ignored(client):
    process_webhook(client, {"object": "page", "entry": []})
    assert client.sent == []


def test_owner_echo_records_owner_reply(client):
    echo = {"from": "15550009999", "to": CUSTOMER, "id": "wamid.echo1", "type": "text", "text": {"body": "Sure!"}}
    process_webhook(client, echoes_payload([echo]))

    history = get_conversation_history(CONN, CUSTOMER)
    assert history[-1]["role"] == "owner"
    assert history[-1]["text"] == "Sure!"


def test_echo_of_bots_own_message_is_ignored(client):
    claim_message("wamid.bot-sent")  # as send_to_customer does
    echo = {"from": "15550009999", "to": CUSTOMER, "id": "wamid.bot-sent", "type": "text", "text": {"body": "AI"}}
    process_webhook(client, echoes_payload([echo]))
    assert get_conversation_history(CONN, CUSTOMER) == []


def test_failed_delivery_to_customer_alerts_owner(client):
    status = {
        "id": "wamid.x",
        "status": "failed",
        "recipient_id": CUSTOMER,
        "errors": [{"code": 131047, "title": "Re-engagement message"}],
    }
    process_webhook(client, messages_payload(statuses=[status]))
    assert "more than 24 hours" in client.texts_to(OWNER_ID)[-1]


def test_failed_owner_notification_retried_as_template(client, monkeypatch):
    import services.messenger as messenger

    monkeypatch.setattr(messenger, "OWNER_NOTIFY_TEMPLATE", "owner_alert")
    sent_id = "wamid.out.tracked"
    messenger._remember(sent_id, "Important\nnews")

    status = {"id": sent_id, "status": "failed", "recipient_id": OWNER_ID, "errors": [{"code": 131047}]}
    process_webhook(client, messages_payload(statuses=[status]))

    kind, payload = client.last_to(OWNER_ID)
    assert kind == "template"
    assert payload["params"] == ["Important news"]


def test_handler_exception_does_not_propagate(client, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(router, "handle_customer_message", boom)
    process_webhook(client, messages_payload([text_message(CUSTOMER, "hi")]))  # must not raise
