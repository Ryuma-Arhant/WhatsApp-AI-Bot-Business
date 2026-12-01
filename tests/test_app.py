import hashlib
import hmac
import json

import pytest

from app import create_app, verify_signature
from config.settings import OWNER_ID, WHATSAPP_APP_SECRET, WHATSAPP_VERIFY_TOKEN
from database.settings_repo import get_connection
from tests._helpers import PHONE_NUMBER_ID, FakeClient, messages_payload, text_message


class _InlineExecutor:
    """Runs submitted work immediately so tests can assert on its effects."""

    def __init__(self):
        self.calls = 0

    def submit(self, fn, *args):
        self.calls += 1
        fn(*args)


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def setup():
    client = FakeClient()
    executor = _InlineExecutor()
    app = create_app(client=client, executor=executor, start_background=False)
    return app.test_client(), client, executor


def test_verify_signature():
    body = b'{"a":1}'
    assert verify_signature(body, _sign(body), WHATSAPP_APP_SECRET)
    assert not verify_signature(body, _sign(b"other"), WHATSAPP_APP_SECRET)
    assert not verify_signature(body, "", WHATSAPP_APP_SECRET)
    assert not verify_signature(body, "md5=abc", WHATSAPP_APP_SECRET)


def test_create_app_registers_business_number_as_connection(setup):
    row = get_connection(PHONE_NUMBER_ID)
    assert row["owner_id"] == OWNER_ID
    assert row["is_active"] == 1


def test_webhook_verification_handshake(setup):
    http, _, _ = setup
    ok = http.get(
        "/webhook",
        query_string={"hub.mode": "subscribe", "hub.verify_token": WHATSAPP_VERIFY_TOKEN, "hub.challenge": "1234"},
    )
    assert ok.status_code == 200
    assert ok.data == b"1234"

    bad = http.get(
        "/webhook", query_string={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1234"}
    )
    assert bad.status_code == 403


def test_webhook_rejects_bad_signature(setup):
    http, client, executor = setup
    body = json.dumps(messages_payload([text_message("1555", "hi")])).encode()
    resp = http.post("/webhook", data=body, headers={"X-Hub-Signature-256": "sha256=deadbeef"})
    assert resp.status_code == 403
    assert executor.calls == 0


def test_webhook_accepts_signed_payload_and_processes_it(setup, monkeypatch):
    import handlers.business_handler as business_handler

    monkeypatch.setattr(business_handler, "classify_message", lambda text: "greeting")
    http, client, executor = setup
    body = json.dumps(messages_payload([text_message("1555", "hi")])).encode()

    resp = http.post(
        "/webhook",
        data=body,
        headers={"X-Hub-Signature-256": _sign(body), "Content-Type": "application/json"},
    )

    assert resp.status_code == 200
    assert executor.calls == 1
    assert client.last_to(OWNER_ID) is not None


def test_healthz(setup):
    http, _, _ = setup
    assert http.get("/healthz").status_code == 200
