import pytest

from services.whatsapp_client import WhatsAppAPIError, WhatsAppClient


class _Resp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body
        self.text = str(body)

    def json(self):
        return self._body


class _Session:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, headers, json, timeout):
        self.calls.append((url, headers, json))
        return self.response


def _client(response):
    session = _Session(response)
    return WhatsAppClient("tok", "PNID", "v23.0", session=session), session


def test_send_text_posts_expected_payload_and_returns_id():
    client, session = _client(_Resp(200, {"messages": [{"id": "wamid.1"}]}))

    assert client.send_text("1555", "hello") == "wamid.1"

    url, headers, body = session.calls[0]
    assert url == "https://graph.facebook.com/v23.0/PNID/messages"
    assert headers["Authorization"] == "Bearer tok"
    assert body["messaging_product"] == "whatsapp"
    assert body["to"] == "1555"
    assert body["text"]["body"] == "hello"


def test_send_buttons_truncates_to_platform_limits():
    client, session = _client(_Resp(200, {"messages": [{"id": "wamid.2"}]}))
    buttons = [(f"id{i}", "A very long button title indeed") for i in range(5)]

    client.send_buttons("1555", "x" * 2000, buttons)

    interactive = session.calls[0][2]["interactive"]
    assert len(interactive["body"]["text"]) == 1024
    assert len(interactive["action"]["buttons"]) == 3
    assert all(len(b["reply"]["title"]) <= 20 for b in interactive["action"]["buttons"])


def test_send_buttons_without_buttons_falls_back_to_text():
    client, session = _client(_Resp(200, {"messages": [{"id": "wamid.3"}]}))
    client.send_buttons("1555", "plain", [])
    assert session.calls[0][2]["type"] == "text"


def test_send_list_limits_rows():
    client, session = _client(_Resp(200, {"messages": [{"id": "wamid.4"}]}))
    rows = [(f"r{i}", f"title {i}" * 5, "d" * 100) for i in range(15)]

    client.send_list("1555", "pick", "Templates", rows)

    section = session.calls[0][2]["interactive"]["action"]["sections"][0]
    assert len(section["rows"]) == 10
    assert all(len(r["title"]) <= 24 and len(r["description"]) <= 72 for r in section["rows"])


def test_send_template_payload():
    client, session = _client(_Resp(200, {"messages": [{"id": "wamid.5"}]}))
    client.send_template("1555", "owner_alert", "en", ["hello"])
    template = session.calls[0][2]["template"]
    assert template["name"] == "owner_alert"
    assert template["components"][0]["parameters"] == [{"type": "text", "text": "hello"}]


def test_api_error_carries_meta_error_code():
    client, _ = _client(_Resp(400, {"error": {"code": 131047, "message": "Re-engagement message"}}))
    with pytest.raises(WhatsAppAPIError) as exc:
        client.send_text("1555", "hi")
    assert exc.value.code == 131047
    assert exc.value.status_code == 400
