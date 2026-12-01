"""
Customer-facing message handling.

- handle_customer_message(): a customer wrote to the business number.
- handle_owner_echo(): the owner replied to a customer from the WhatsApp
  Business app (coexistence "smb_message_echoes" webhook).

`conn_id` is the business number's phone_number_id (the WhatsApp counterpart
of Telegram's business_connection_id); `chat_id` is the customer's wa_id.
"""

import logging

from config.settings import DEFAULT_DEBOUNCE_SECONDS, OWNER_ID
from core.brain import analyze_style, classify_message, generate_reply
from database.conversations_repo import (
    get_conversation_history,
    get_message_count,
    mark_not_pending,
    save_message,
    upsert_conversation,
)
from database.settings_repo import get_connection, get_settings
from database.style_repo import get_contact_style, save_contact_style
from database.templates_repo import list_templates
from services.debounce import cancel as _cancel_debounce, schedule as _schedule_debounce
from services.messenger import notify_owner, send_to_customer
from utils.formatting import build_notification_buttons, format_contact, format_notification
from utils.hours import is_within_business_hours

# Minimum total messages in a conversation before style analysis is attempted
_MIN_MSGS_FOR_STYLE = 5
# Re-analyze style every N new messages to evolve with the relationship
_STYLE_REANALYSIS_INTERVAL = 20


def _get_or_refresh_style(conn_id: str, chat_id: str) -> str | None:
    """
    Returns cached style for this contact, refreshing it when needed.
    Analysis is skipped silently if there aren't enough messages yet.
    """
    style_row = get_contact_style(chat_id)
    current_count = get_message_count(conn_id, chat_id)

    analyzed_count = style_row["msg_count"] if style_row else 0
    needs_analysis = (
        style_row is None and current_count >= _MIN_MSGS_FOR_STYLE
    ) or (
        style_row is not None
        and current_count - analyzed_count >= _STYLE_REANALYSIS_INTERVAL
    )

    if not needs_analysis:
        return style_row["style_summary"] if style_row else None

    # Fetch a broader history window for analysis (not capped at 15)
    history = get_conversation_history(conn_id, chat_id, limit=30)
    new_style = analyze_style(history)

    if new_style:
        save_contact_style(chat_id, conn_id, new_style, current_count)
        logging.info(
            "Contact style %s for chat %s (%d msgs)",
            "updated" if style_row else "created",
            chat_id,
            current_count,
        )
        return new_style

    return style_row["style_summary"] if style_row else None


def _send_debounced_reply(client, conn_id: str, chat_id: str) -> None:
    """
    Fires once a contact has gone quiet for the configured debounce window —
    generates a single reply covering every message they sent during that
    window (each already saved to `messages` as it arrived) instead of one
    reply per message.
    """
    connection = get_connection(conn_id)
    if not connection or not connection["is_active"] or not connection["can_reply"]:
        return

    history = get_conversation_history(conn_id, chat_id)
    if not history or history[-1]["role"] != "user":
        return  # owner (or a manual/template reply) already answered in the meantime

    settings = get_settings(OWNER_ID)
    contact_style = _get_or_refresh_style(conn_id, chat_id)

    try:
        reply = generate_reply(
            history[-1]["text"], history, settings.get("business_context"), contact_style
        )
    except Exception as e:
        logging.error("generate_reply raised unexpectedly for chat %s: %s", chat_id, e)
        reply = None

    if not reply:
        notify_owner(client, f"⚠️ AI unavailable — the delayed auto-reply to +{chat_id} was not sent.")
        return

    try:
        send_to_customer(client, chat_id, reply)
    except Exception as e:
        logging.error("Failed to send debounced auto-reply to %s: %s", chat_id, e)
        notify_owner(client, f"❌ Could not send the delayed auto-reply to +{chat_id}: {e}")
        return

    save_message(conn_id, chat_id, "assistant", reply)
    mark_not_pending(conn_id, chat_id)
    logging.info("Debounced auto-reply sent to chat %s", chat_id)
    notify_owner(client, f"✅ *Auto-reply sent to +{chat_id} (after pause):*\n\n{reply}")


def handle_owner_echo(client, chat_id: str, text: str) -> None:
    """The owner replied to a customer from the WhatsApp Business app."""
    conn_id = client.phone_number_id
    if text:
        save_message(conn_id, chat_id, "owner", text)
    mark_not_pending(conn_id, chat_id)
    _cancel_debounce((conn_id, chat_id))


def handle_customer_message(client, chat_id: str, name: str | None, text: str) -> None:
    conn_id = client.phone_number_id

    connection = get_connection(conn_id)
    if not connection or not connection["is_active"]:
        return

    upsert_conversation(conn_id, chat_id, chat_id, format_contact(name, chat_id), None, pending=True)
    if text:
        save_message(conn_id, chat_id, "user", text)

    settings = get_settings(OWNER_ID)
    within_hours = is_within_business_hours(
        settings.get("hours_start"),
        settings.get("hours_end"),
        settings.get("tz_offset_minutes", 0),
    )

    should_auto_reply = (
        bool(text)
        and connection["can_reply"]
        and (settings.get("auto_reply") or not within_hours)
    )

    debounce_seconds = settings.get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS) or 0

    auto_replied = False
    ai_failed = False
    scheduled = False

    if should_auto_reply and debounce_seconds > 0:
        # Wait for a quiet period before replying, so a burst of quick
        # messages from this contact gets answered once, not once each.
        _schedule_debounce(
            (conn_id, chat_id),
            debounce_seconds,
            lambda: _send_debounced_reply(client, conn_id, chat_id),
        )
        scheduled = True
    elif should_auto_reply:
        contact_style = _get_or_refresh_style(conn_id, chat_id)
        history = get_conversation_history(conn_id, chat_id)
        try:
            reply = generate_reply(text, history, settings.get("business_context"), contact_style)
        except Exception as e:
            logging.error("generate_reply raised unexpectedly for chat %s: %s", chat_id, e)
            reply = None

        if reply:
            try:
                send_to_customer(client, chat_id, reply)
                save_message(conn_id, chat_id, "assistant", reply)
                mark_not_pending(conn_id, chat_id)
                auto_replied = True
                logging.info("Auto-replied to chat %s", chat_id)
            except Exception as e:
                logging.error("Failed to send auto-reply to %s: %s", chat_id, e)
        else:
            ai_failed = True

    classification = classify_message(text) if text else "other"
    templates = list_templates(OWNER_ID)

    notification = format_notification(
        name,
        chat_id,
        text or "[non-text message]",
        classification,
        auto_replied,
        ai_failed=ai_failed,
        debounce_seconds=debounce_seconds if scheduled else None,
    )
    buttons = build_notification_buttons(chat_id, auto_replied, bool(templates))
    notify_owner(client, notification, buttons)
