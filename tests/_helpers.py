"""
Shared test doubles: a FakeClient standing in for services.whatsapp_client.WhatsAppClient
that records every outgoing call, plus builders for WhatsApp webhook payloads.

Not a test module itself (no test_ functions here), so pytest won't collect it.
"""

import itertools

from services.whatsapp_client import WhatsAppAPIError

PHONE_NUMBER_ID = "1000000001"

_ids = itertools.count(1)


class FakeClient:
    def __init__(self, phone_number_id=PHONE_NUMBER_ID, fail_for=None, fail_code=500):
        self.phone_number_id = phone_number_id
        self.sent = []  # list of (kind, to, payload)
        self._fail_for = fail_for
        self._fail_code = fail_code

    def _record(self, kind, to, payload):
        if self._fail_for is not None and to == self._fail_for and kind != "template":
            raise WhatsAppAPIError(400, self._fail_code, "simulated failure")
        self.sent.append((kind, to, payload))
        return f"wamid.out.{next(_ids)}"

    def send_text(self, to, text):
        return self._record("text", to, {"text": text})

    def send_buttons(self, to, body, buttons):
        return self._record("buttons", to, {"text": body, "buttons": buttons})

    def send_list(self, to, body, button_label, rows):
        return self._record("list", to, {"text": body, "rows": rows})

    def send_template(self, to, name, language, body_params):
        return self._record("template", to, {"name": name, "params": body_params})

    # -- assertion helpers --

    def texts_to(self, to):
        return [p.get("text") for kind, dest, p in self.sent if dest == to and "text" in p]

    def last_to(self, to):
        msgs = [(kind, p) for kind, dest, p in self.sent if dest == to]
        return msgs[-1] if msgs else None


def text_message(sender, text, msg_id=None):
    return {
        "from": sender,
        "id": msg_id or f"wamid.in.{next(_ids)}",
        "timestamp": "1700000000",
        "type": "text",
        "text": {"body": text},
    }


def button_reply_message(sender, reply_id, msg_id=None):
    return {
        "from": sender,
        "id": msg_id or f"wamid.in.{next(_ids)}",
        "timestamp": "1700000000",
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": reply_id, "title": "x"}},
    }


def messages_payload(messages=(), contacts=(), statuses=(), phone_number_id=PHONE_NUMBER_ID):
    value = {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "15550009999", "phone_number_id": phone_number_id},
    }
    if contacts:
        value["contacts"] = [{"wa_id": wa_id, "profile": {"name": name}} for wa_id, name in contacts]
    if messages:
        value["messages"] = list(messages)
    if statuses:
        value["statuses"] = list(statuses)
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": value}]}],
    }


def echoes_payload(echoes, phone_number_id=PHONE_NUMBER_ID):
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA",
                "changes": [
                    {
                        "field": "smb_message_echoes",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": phone_number_id},
                            "message_echoes": list(echoes),
                        },
                    }
                ],
            }
        ],
    }
