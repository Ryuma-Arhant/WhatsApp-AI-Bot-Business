"""
Owner taps on interactive buttons / list rows in notifications — the WhatsApp
counterpart of Telegram inline-keyboard callbacks. Each tap arrives as an
`interactive` message whose reply id is one of:

- tpl_list:{chat_id}               — show the template picker
- tpl_send:{template_id}:{chat_id} — send a template to the customer
- ar_now:{chat_id}                 — generate and send an AI reply now
- cancel                           — no-op

WhatsApp messages can't be edited to remove buttons, so a confirmation
message is sent instead.
"""

import logging

from config.settings import OWNER_ID
from core.brain import generate_reply
from database.conversations_repo import get_conversation_history, mark_not_pending, save_message
from database.settings_repo import get_connection, get_settings
from database.templates_repo import get_template_by_id, list_templates
from services.debounce import cancel as _cancel_debounce
from services.messenger import send_to_customer


def _reply_owner(client, text: str) -> None:
    try:
        client.send_text(OWNER_ID, text)
    except Exception as e:
        logging.error("Failed to reply to owner: %s", e)


def _connection_can_reply(client) -> bool:
    connection = get_connection(client.phone_number_id)
    return bool(connection and connection["is_active"] and connection["can_reply"])


def _on_template_list(client, chat_id: str) -> None:
    templates = list_templates(OWNER_ID)
    if not templates:
        _reply_owner(client, "No templates. Add one with /template add <name> <text>")
        return

    rows = [(f"tpl_send:{t['id']}:{chat_id}", t["name"], t["text"]) for t in templates[:10]]
    try:
        client.send_list(OWNER_ID, f"Pick a template to send to +{chat_id}:", "Templates", rows)
    except Exception as e:
        logging.error("Template picker failed: %s", e)
        _reply_owner(client, f"❌ Could not show templates: {e}")


def _on_template_send(client, template_id: int, chat_id: str) -> None:
    template = get_template_by_id(template_id)
    if not template:
        _reply_owner(client, "Template not found.")
        return

    if not _connection_can_reply(client):
        _reply_owner(client, "No active connection or no permission to reply.")
        return

    conn_id = client.phone_number_id
    _cancel_debounce((conn_id, chat_id))

    try:
        send_to_customer(client, chat_id, template["text"])
    except Exception as e:
        logging.error("Template send failed (chat=%s): %s", chat_id, e)
        _reply_owner(client, f"❌ Send failed: {e}")
        return

    save_message(conn_id, chat_id, "assistant", template["text"])
    mark_not_pending(conn_id, chat_id)
    _reply_owner(client, f"✅ Template “{template['name']}” sent to +{chat_id}")


def _on_autoreply_now(client, chat_id: str) -> None:
    if not _connection_can_reply(client):
        _reply_owner(client, "No active connection or no permission to reply.")
        return

    conn_id = client.phone_number_id
    history = get_conversation_history(conn_id, chat_id)
    last_user_msg = next((r["text"] for r in reversed(history) if r["role"] == "user"), None)
    if not last_user_msg:
        _reply_owner(client, "No messages to reply to.")
        return

    _cancel_debounce((conn_id, chat_id))

    settings = get_settings(OWNER_ID)
    reply = generate_reply(last_user_msg, history, settings.get("business_context"))
    if not reply:
        _reply_owner(client, "❌ Could not generate a reply. Try again later.")
        return

    try:
        send_to_customer(client, chat_id, reply)
    except Exception as e:
        logging.error("ar_now send failed (chat=%s): %s", chat_id, e)
        _reply_owner(client, f"❌ Send failed: {e}")
        return

    save_message(conn_id, chat_id, "assistant", reply)
    mark_not_pending(conn_id, chat_id)
    _reply_owner(client, f"✅ *AI reply sent to +{chat_id}:*\n\n{reply}")


def handle_owner_action(client, action_id: str) -> None:
    try:
        if action_id.startswith("tpl_list:"):
            _on_template_list(client, action_id.split(":", 1)[1])
        elif action_id.startswith("tpl_send:"):
            _, template_id, chat_id = action_id.split(":", 2)
            _on_template_send(client, int(template_id), chat_id)
        elif action_id.startswith("ar_now:"):
            _on_autoreply_now(client, action_id.split(":", 1)[1])
        elif action_id == "cancel":
            pass
        else:
            logging.warning("Unknown owner action id: %r", action_id)
    except ValueError:
        logging.warning("Malformed owner action id: %r", action_id)
