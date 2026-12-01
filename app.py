"""
WhatsApp Business AI Bot — web app receiving WhatsApp Cloud API webhooks.

Endpoints:
- GET  /webhook  — Meta's one-time verification handshake (hub.challenge)
- POST /webhook  — incoming messages/statuses/echoes; signature-checked, acknowledged
                   with 200 immediately and processed on a worker thread
- GET  /healthz  — liveness probe

Run with ONE process (gunicorn --workers 1 --threads N): debounce timers and
the status scheduler live in-process.
"""

import hashlib
import hmac
import logging
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, request

from config.settings import (
    GRAPH_API_VERSION,
    OWNER_ID,
    STATUS_INTERVAL_HOURS,
    WHATSAPP_APP_SECRET,
    WHATSAPP_PHONE_NUMBER_ID,
    WHATSAPP_TOKEN,
    WHATSAPP_VERIFY_TOKEN,
)
from database.db import init_db
from database.settings_repo import upsert_connection
from handlers.webhook_router import process_webhook
from services.scheduler import start_status_scheduler
from services.whatsapp_client import WhatsAppClient


def verify_signature(raw_body: bytes, header: str, app_secret: str) -> bool:
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[len("sha256="):], expected)


def _process_safely(client, payload: dict) -> None:
    try:
        process_webhook(client, payload)
    except Exception:
        logging.exception("Unhandled error while processing webhook")


def create_app(client=None, executor=None, start_background: bool = True) -> Flask:
    init_db()

    client = client or WhatsAppClient(WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, GRAPH_API_VERSION)
    # The single business number is the bot's one "connection"
    upsert_connection(client.phone_number_id, OWNER_ID, can_reply=True, is_active=True)

    executor = executor or ThreadPoolExecutor(max_workers=8, thread_name_prefix="webhook")

    app = Flask(__name__)

    @app.get("/webhook")
    def verify_webhook():
        if (
            request.args.get("hub.mode") == "subscribe"
            and request.args.get("hub.verify_token") == WHATSAPP_VERIFY_TOKEN
        ):
            return request.args.get("hub.challenge", ""), 200
        return "Forbidden", 403

    @app.post("/webhook")
    def receive_webhook():
        raw = request.get_data()
        if not verify_signature(raw, request.headers.get("X-Hub-Signature-256", ""), WHATSAPP_APP_SECRET):
            logging.warning("Rejected webhook with invalid signature")
            return "Invalid signature", 403

        payload = request.get_json(silent=True)
        if isinstance(payload, dict):
            executor.submit(_process_safely, client, payload)
        return "OK", 200

    @app.get("/healthz")
    def healthz():
        return "ok", 200

    if start_background:
        start_status_scheduler(client, STATUS_INTERVAL_HOURS)

    logging.info("WhatsApp bot ready (phone_number_id=%s)", client.phone_number_id)
    return app
