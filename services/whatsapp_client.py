"""
Thin client for the WhatsApp Cloud API (Meta Graph API) — the WhatsApp
counterpart of telebot's send_message.

Every send returns the new message's ID (wamid). Errors are raised as
WhatsAppAPIError carrying Meta's numeric error code, so callers can react to
specific ones (e.g. 131047: the 24-hour customer-service window has closed).
"""

import logging

import requests

# Meta's error code when a free-form message is sent more than 24h after the
# recipient's last message ("re-engagement message"). Only approved templates
# can be delivered then.
REENGAGEMENT_ERROR_CODE = 131047

# Platform limits for interactive messages
_MAX_TEXT_BODY = 4096
_MAX_INTERACTIVE_BODY = 1024
_MAX_BUTTONS = 3
_MAX_BUTTON_TITLE = 20
_MAX_LIST_ROWS = 10
_MAX_ROW_TITLE = 24
_MAX_ROW_DESCRIPTION = 72


class WhatsAppAPIError(Exception):
    def __init__(self, status_code: int, code, message: str):
        super().__init__(f"WhatsApp API error {code} (HTTP {status_code}): {message}")
        self.status_code = status_code
        self.code = code
        self.message = message


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class WhatsAppClient:
    def __init__(self, token: str, phone_number_id: str, api_version: str = "v23.0", session=None):
        self.phone_number_id = phone_number_id
        self._url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        # No automatic retries: sending a message is not idempotent, and a
        # retried POST that actually went through would message the customer twice.
        self._session = session or requests.Session()

    def _post(self, payload: dict) -> str:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", **payload}
        response = self._session.post(self._url, headers=self._headers, json=body, timeout=(5, 30))

        if response.status_code >= 400:
            try:
                error = response.json().get("error", {})
            except ValueError:
                error = {}
            raise WhatsAppAPIError(
                response.status_code,
                error.get("code"),
                error.get("message") or response.text[:300],
            )

        data = response.json()
        try:
            return data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            logging.warning("WhatsApp send succeeded but returned no message id: %s", data)
            return ""

    def send_text(self, to: str, text: str) -> str:
        return self._post(
            {
                "to": to,
                "type": "text",
                "text": {"body": _truncate(text, _MAX_TEXT_BODY), "preview_url": False},
            }
        )

    def send_buttons(self, to: str, body: str, buttons: list[tuple[str, str]]) -> str:
        """Up to 3 quick-reply buttons, each given as (id, title)."""
        if not buttons:
            return self.send_text(to, body)
        return self._post(
            {
                "to": to,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": _truncate(body, _MAX_INTERACTIVE_BODY)},
                    "action": {
                        "buttons": [
                            {
                                "type": "reply",
                                "reply": {"id": button_id, "title": _truncate(title, _MAX_BUTTON_TITLE)},
                            }
                            for button_id, title in buttons[:_MAX_BUTTONS]
                        ]
                    },
                },
            }
        )

    def send_list(self, to: str, body: str, button_label: str, rows: list[tuple[str, str, str]]) -> str:
        """A list picker with up to 10 rows, each given as (id, title, description)."""
        return self._post(
            {
                "to": to,
                "type": "interactive",
                "interactive": {
                    "type": "list",
                    "body": {"text": _truncate(body, _MAX_INTERACTIVE_BODY)},
                    "action": {
                        "button": _truncate(button_label, _MAX_BUTTON_TITLE),
                        "sections": [
                            {
                                "title": "Options",
                                "rows": [
                                    {
                                        "id": row_id,
                                        "title": _truncate(title, _MAX_ROW_TITLE),
                                        "description": _truncate(description, _MAX_ROW_DESCRIPTION),
                                    }
                                    for row_id, title, description in rows[:_MAX_LIST_ROWS]
                                ],
                            }
                        ],
                    },
                },
            }
        )

    def send_template(self, to: str, name: str, language: str, body_params: list[str]) -> str:
        components = []
        if body_params:
            components.append(
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": p} for p in body_params],
                }
            )
        return self._post(
            {
                "to": to,
                "type": "template",
                "template": {"name": name, "language": {"code": language}, "components": components},
            }
        )
