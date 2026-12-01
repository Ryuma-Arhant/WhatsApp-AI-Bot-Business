"""
Higher-level sending helpers shared by all handlers.

- send_to_customer(): sends a reply into a customer chat and records its ID
  so the coexistence echo of it is not mistaken for an owner reply.
- notify_owner(): sends a notification to the owner's personal number, falling
  back to an approved template when the owner's 24-hour window has closed.
- handle_failed_status(): reacts to "failed" delivery statuses from the
  webhook — WhatsApp often reports the 24h-window error (131047) there,
  asynchronously, instead of failing the send call itself.
"""

import logging
import re
import threading
from collections import OrderedDict

from config.settings import OWNER_ID, OWNER_NOTIFY_TEMPLATE, OWNER_NOTIFY_TEMPLATE_LANG
from database.dedupe_repo import claim_message
from services.whatsapp_client import REENGAGEMENT_ERROR_CODE, WhatsAppAPIError

# Recently sent owner notifications (message id -> text), kept so that if
# delivery later fails with 131047 the same text can be re-sent as a template.
_MAX_REMEMBERED = 200
_recent_owner_notifications: "OrderedDict[str, str]" = OrderedDict()
_recent_lock = threading.Lock()


def _remember(message_id: str, text: str) -> None:
    if not message_id:
        return
    with _recent_lock:
        _recent_owner_notifications[message_id] = text
        while len(_recent_owner_notifications) > _MAX_REMEMBERED:
            _recent_owner_notifications.popitem(last=False)


def _forget(message_id: str) -> str | None:
    with _recent_lock:
        return _recent_owner_notifications.pop(message_id, None)


def _template_param(text: str) -> str:
    # Template parameters may not contain newlines, tabs or 4+ consecutive spaces
    flat = re.sub(r"\s+", " ", text).strip()
    return flat[:1000] or "-"


def send_to_customer(client, chat_id: str, text: str) -> str:
    """Sends a free-form text to a customer. Raises on API failure."""
    message_id = client.send_text(chat_id, text)
    claim_message(message_id)
    return message_id


def _send_owner_template(client, text: str) -> bool:
    if not OWNER_NOTIFY_TEMPLATE:
        logging.error(
            "Owner's 24-hour window is closed and OWNER_NOTIFY_TEMPLATE is not set — "
            "notification dropped. Send any message from your personal number to the "
            "business number to reopen the window."
        )
        return False
    try:
        message_id = client.send_template(
            OWNER_ID, OWNER_NOTIFY_TEMPLATE, OWNER_NOTIFY_TEMPLATE_LANG, [_template_param(text)]
        )
        claim_message(message_id)
        return True
    except Exception as e:
        logging.error("Owner template notification failed: %s", e)
        return False


def notify_owner(client, text: str, buttons: list[tuple[str, str]] | None = None) -> bool:
    """Best effort: never raises. Returns True if WhatsApp accepted a message."""
    try:
        if buttons:
            message_id = client.send_buttons(OWNER_ID, text, buttons)
        else:
            message_id = client.send_text(OWNER_ID, text)
        claim_message(message_id)
        _remember(message_id, text)
        return True
    except WhatsAppAPIError as e:
        if e.code == REENGAGEMENT_ERROR_CODE:
            return _send_owner_template(client, text)
        logging.error("Failed to notify owner: %s", e)
        return False
    except Exception as e:
        logging.error("Failed to notify owner: %s", e)
        return False


def handle_failed_status(client, status: dict) -> None:
    """Handles one `statuses[]` entry with status == "failed" from the webhook."""
    message_id = status.get("id", "")
    recipient = status.get("recipient_id", "")
    errors = status.get("errors") or [{}]
    code = errors[0].get("code")
    title = errors[0].get("title") or errors[0].get("message") or "unknown error"

    logging.warning("Delivery failed for %s to %s: %s (%s)", message_id, recipient, title, code)

    if recipient == OWNER_ID:
        text = _forget(message_id)
        if text is not None and code == REENGAGEMENT_ERROR_CODE:
            _send_owner_template(client, text)
        return

    if code == REENGAGEMENT_ERROR_CODE:
        reason = "more than 24 hours have passed since their last message, so WhatsApp only allows approved templates"
    else:
        reason = f"{title} (code {code})"
    notify_owner(client, f"⚠️ A message to +{recipient} was not delivered: {reason}.")
