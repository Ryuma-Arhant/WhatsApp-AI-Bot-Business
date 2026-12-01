"""
Routes one WhatsApp Cloud API webhook payload to the right handler.

Webhook fields handled:
- "messages"            — incoming messages (customers, or the owner's commands/button
                          taps from their personal number) and delivery statuses
- "smb_message_echoes"  — messages the owner sent from the WhatsApp Business app
                          (coexistence), i.e. the owner replying to a customer by hand
"""

import logging

from config.settings import OWNER_ID
from database.dedupe_repo import claim_message
from handlers.business_handler import handle_customer_message, handle_owner_echo
from handlers.callback_handler import handle_owner_action
from handlers.command_handler import handle_owner_command
from services.messenger import handle_failed_status

# Message types that carry nothing worth replying to
_IGNORED_TYPES = {"reaction", "system", "unsupported", "request_welcome"}


def extract_text(message: dict) -> str:
    """Text of a message, or a media caption; empty string for anything else."""
    msg_type = message.get("type")
    if msg_type == "text":
        return (message.get("text") or {}).get("body", "")
    if msg_type == "button":  # quick-reply button on a template message
        return (message.get("button") or {}).get("text", "")
    media = message.get(msg_type) if msg_type else None
    if isinstance(media, dict):
        return media.get("caption", "") or ""
    return ""


def _interactive_reply_id(message: dict) -> str | None:
    interactive = message.get("interactive") or {}
    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
    return reply.get("id")


def _handle_owner_message(client, message: dict) -> None:
    action_id = _interactive_reply_id(message) if message.get("type") == "interactive" else None
    if action_id:
        handle_owner_action(client, action_id)
        return

    text = extract_text(message).strip()
    if text.startswith("/"):
        handle_owner_command(client, text)
        return

    try:
        client.send_text(OWNER_ID, "👋 Send /help to see what I can do.")
    except Exception as e:
        logging.error("Failed to reply to owner: %s", e)


def _handle_messages_change(client, value: dict) -> None:
    names = {
        c.get("wa_id"): (c.get("profile") or {}).get("name")
        for c in value.get("contacts") or []
    }

    for message in value.get("messages") or []:
        if not claim_message(message.get("id", "")):
            logging.debug("Duplicate webhook delivery of %s ignored", message.get("id"))
            continue

        sender = message.get("from", "")
        if sender == OWNER_ID:
            _handle_owner_message(client, message)
            continue

        if message.get("type") in _IGNORED_TYPES:
            continue

        handle_customer_message(client, sender, names.get(sender), extract_text(message))

    for status in value.get("statuses") or []:
        if status.get("status") == "failed":
            handle_failed_status(client, status)


def _handle_echoes_change(client, value: dict) -> None:
    for echo in value.get("message_echoes") or []:
        # IDs of messages the bot sent itself were claimed when sent, so this
        # also filters out echoes of the bot's own replies.
        if not claim_message(echo.get("id", "")):
            continue
        chat_id = echo.get("to", "")
        if not chat_id or chat_id == OWNER_ID:
            continue
        handle_owner_echo(client, chat_id, extract_text(echo))


def process_webhook(client, payload: dict) -> None:
    if payload.get("object") != "whatsapp_business_account":
        logging.debug("Ignoring webhook for object %r", payload.get("object"))
        return

    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            field = change.get("field")
            value = change.get("value") or {}

            phone_number_id = (value.get("metadata") or {}).get("phone_number_id")
            if phone_number_id and phone_number_id != client.phone_number_id:
                logging.debug("Ignoring webhook for another number %s", phone_number_id)
                continue

            try:
                if field == "messages":
                    _handle_messages_change(client, value)
                elif field == "smb_message_echoes":
                    _handle_echoes_change(client, value)
                else:
                    logging.debug("Ignoring webhook field %r", field)
            except Exception:
                logging.exception("Error while processing webhook field %r", field)
