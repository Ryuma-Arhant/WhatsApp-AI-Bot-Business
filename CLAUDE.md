# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the bot

```bash
# Local development
python main.py                     # Flask dev server on $PORT (default 8080)
docker compose up --build          # same, in Docker

# Production (Google Compute Engine VM): bot + Caddy for automatic HTTPS
docker compose -f docker-compose.prod.yml up -d --build
```

Copy `.env.example` to `.env` and fill in `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `OWNER_WHATSAPP_NUMBER`, and the API key for the chosen `LLM_ENGINE` (`GEMINI_API_KEY` by default). Optional: `OWNER_NOTIFY_TEMPLATE`, `STATUS_INTERVAL_HOURS` (default 10, 0 = off), `LOG_LEVEL`, `DB_PATH`, `DOMAIN` (prod compose only). Full Meta/GCP setup is in `README.md`.

## Testing

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/ -v
```

Root `conftest.py` sets fake required env vars (and `STATUS_INTERVAL_HOURS=0`) before any project module is imported (`config/settings.py` validates them at import time). `tests/conftest.py` gives every test an isolated temp-file SQLite DB via an autouse fixture. `tests/_helpers.py` has `FakeClient` (records every outgoing WhatsApp call; `fail_for=`/`fail_code=` simulate API errors) and builders for webhook payloads (`messages_payload`, `echoes_payload`, `text_message`, `button_reply_message`). `tests/test_app.py` drives the Flask app with an inline executor so webhook processing is synchronous. `config/settings.py`'s import-time validation is tested via subprocess (`tests/test_settings_validation.py`). CI (`.github/workflows/tests.yml`) runs the suite on push to `main` and on PRs targeting it.

## Architecture

A **WhatsApp Business AI bot** on the official **WhatsApp Cloud API**, attached to the owner's existing WhatsApp Business app number in Meta **coexistence** mode. It auto-replies to customers via a pluggable LLM engine (Gemini by default), and the owner controls it from their **personal** WhatsApp number (`OWNER_WHATSAPP_NUMBER`) by messaging the business number.

It is a **Flask webhook app** (no polling). `app.py::create_app()` initialises the DB, registers the business number as the single row in `business_connections`, exposes `GET /webhook` (Meta verify handshake), `POST /webhook` (checks `X-Hub-Signature-256` against `WHATSAPP_APP_SECRET`, returns 200 immediately and processes the payload on a `ThreadPoolExecutor`), and `GET /healthz`, and starts the status scheduler. Production runs gunicorn with **exactly one worker** (`--workers 1 --threads 8`) because debounce timers and the scheduler are in-process threads.

### Module layout

- `main.py` — logging setup; `python main.py` runs the dev server; gunicorn imports `main:create_app()`
- `app.py` — Flask app factory, signature verification
- `config/settings.py` — env loading via `require_env()`, WhatsApp settings, `LLM_ENGINE`/API key validation, model IDs, limits
- `handlers/webhook_router.py` — `process_webhook()`: walks `entry[].changes[]`, ignores other phone_number_ids, dedupes, routes owner vs customer
- `handlers/business_handler.py` — `handle_customer_message()`, `handle_owner_echo()`, debounced replies, contact-style refresh
- `handlers/command_handler.py` — owner slash commands (`handle_owner_command()`), `build_status_text()`
- `handlers/callback_handler.py` — owner button/list taps (`handle_owner_action()`)
- `services/whatsapp_client.py` — `WhatsAppClient` (send_text / send_buttons / send_list / send_template), `WhatsAppAPIError` with Meta's error `code`
- `services/messenger.py` — `send_to_customer()`, `notify_owner()`, `handle_failed_status()` (24-hour-window handling)
- `services/scheduler.py` — status report every `STATUS_INTERVAL_HOURS`; also prunes `processed_messages`
- `services/debounce.py` — per-chat `threading.Timer`s
- `core/brain.py` — builds prompts/messages arrays, delegates the model call to `core/llm`; `core/prompts.py` — all prompt templates
- `core/llm/` — pluggable LLM engine: `engine.py`, `base.py`, `gemini_provider.py`, `openai_provider.py`, `groq_provider.py`
- `database/` — `db.py` (connection + schema) and one repo module per concern
- `utils/` — `hours.py` (business-hours check), `formatting.py` (WhatsApp-markdown notification/status text + button specs)
- `deploy/` — `Caddyfile` (HTTPS reverse proxy), `backup-db.sh` (SQLite → Cloud Storage)

### Identifiers

- `conn_id` = the business number's `WHATSAPP_PHONE_NUMBER_ID` (`client.phone_number_id`); the old Telegram `business_connection_id` role.
- `chat_id` = the customer's `wa_id` (digits, country code first, no `+`). All IDs are stored as **TEXT**.
- `OWNER_ID` (in `config.settings`) = `OWNER_WHATSAPP_NUMBER` reduced to digits. It keys `owner_settings`/`templates`/`business_connections`.

### Webhook routing (`handlers/webhook_router.py`)

1. Ignore payloads whose `object` isn't `whatsapp_business_account` and changes for any other `phone_number_id`.
2. `field == "messages"`: each message is first claimed in `processed_messages` (`database/dedupe_repo.claim_message`) — Meta redelivers webhooks, so a repeat ID is skipped.
   - Sender is `OWNER_ID`: an `interactive` button/list reply → `handle_owner_action(id)`; text starting with `/` → `handle_owner_command`; anything else → a "/help" hint. The owner is never treated as a customer.
   - Types `reaction`/`system`/`unsupported`/`request_welcome` are ignored.
   - Otherwise → `handle_customer_message(client, wa_id, profile_name, text_or_caption)`.
   - `statuses[]` with `status == "failed"` → `messenger.handle_failed_status`.
3. `field == "smb_message_echoes"` (owner typed in the Business app): claim the echo ID, then `handle_owner_echo` (saves an `owner` message, clears pending, cancels debounce). IDs of messages the bot itself sent are claimed at send time, so their echoes are dropped.

### Customer message flow (`handle_customer_message`)

1. Ignore if the connection row is missing or inactive.
2. Upsert the conversation (pending) with `user_name = "Name (+wa_id)"`; save the text as a `user` message.
3. Auto-reply if: non-empty text AND `connection.can_reply` AND (`auto_reply` on OR outside business hours).
4. With `debounce_seconds > 0` the reply is scheduled (`_send_debounced_reply` fires after the quiet period and only if the last history row is still a `user` message); with 0 it's generated and sent inline.
5. Replies go out via `messenger.send_to_customer` and are saved as `assistant` messages.
6. Always classify and `notify_owner()` with buttons from `build_notification_buttons` (`📝 Template` only if templates exist; `🤖 AI reply` only if not already auto-replied).

### WhatsApp 24-hour window

Free-form messages are only delivered within 24h of the recipient's last inbound message; otherwise Meta error **131047**, reported either synchronously (`WhatsAppAPIError.code`) or asynchronously as a failed status. For the owner: `notify_owner` falls back to the approved template `OWNER_NOTIFY_TEMPLATE` (one body param; newlines are flattened because template params can't contain them), and `handle_failed_status` re-sends recently remembered owner notifications as that template. For customers: the owner gets a "not delivered" alert. `notify_owner` never raises.

### Owner commands / actions

Commands live in `_COMMANDS` in `handlers/command_handler.py`; each is `(arg: str) -> reply_text`. `/start`, `/help`, `/status`, `/autoreply on|off`, `/hours HH:MM-HH:MM|off`, `/timezone ±H[.5]`, `/debounce N|off`, `/context [text]` (max 3000 chars; text may start on the next line), `/pending`, `/template list|add|del`. Access control is the router's `sender == OWNER_ID` check. Route DB writes through the repo layer.

Action IDs (button/list reply ids, `:`-separated): `tpl_list:{chat_id}` (sends a list picker of up to 10 templates), `tpl_send:{template_id}:{chat_id}`, `ar_now:{chat_id}`, `cancel`. Interactive limits are enforced in `WhatsAppClient`: ≤3 buttons, titles ≤20 chars, body ≤1024; lists ≤10 rows, row title ≤24, description ≤72. Messages can't be edited, so actions reply with a confirmation text instead.

### Contact-style learning

`business_handler._get_or_refresh_style()` reads the cached style from `contact_styles`, and (re)analyzes via `core/brain.py::analyze_style()` when there's no cached style and the conversation has ≥ 5 customer messages (`_MIN_MSGS_FOR_STYLE`), or ≥ 20 new ones (`_STYLE_REANALYSIS_INTERVAL`) since the last analysis. `analyze_style()` needs ≥ 2 owner/assistant turns and uses the fast model. Owner replies typed in the Business app (echoes) count as owner turns.

### Database (SQLite)

Seven tables in `data/whatsapp_bot.db` (override with `DB_PATH`), all accessed through repo modules (never raw SQL in handlers):
- `business_connections` — the business number (`connection_id` = phone_number_id) with `can_reply`/`is_active` (`settings_repo.py`)
- `conversations` — one row per customer chat: `is_pending`, `message_count` (customer messages only), `user_name` (`conversations_repo.py`)
- `messages` — full log; roles `user` (customer), `assistant` (bot reply / template), `owner` (owner's own reply) (`conversations_repo.py`)
- `contact_styles` — per-chat learned style + `msg_count` at last analysis (`style_repo.py`)
- `templates` — owner's quick replies (`templates_repo.py`)
- `owner_settings` — `auto_reply`, `hours_start`/`hours_end`, `tz_offset_minutes`, `business_context`, `debounce_seconds` (`settings_repo.py`)
- `processed_messages` — handled/sent wamids for dedupe and echo filtering, pruned after 7 days (`dedupe_repo.py`)

`settings_repo.set_setting()` interpolates the column name only after checking the `_ALLOWED_SETTINGS` whitelist — intentional and safe. `db.py` gives each thread its own connection (WAL + `busy_timeout=5000`).

### LLM engine (`core/llm/`)

`core/brain.py` never talks to a cloud API directly — every call goes through `core/llm.llm_engine.complete(messages, *, kind, temperature, max_tokens)` where `kind` is `"text"` (replies) or `"fast"` (classification/style). `LLMEngine` picks a provider from `_PROVIDERS` by `LLM_ENGINE` (`gemini` default, `openai`, `groq`). **To add a provider:** one file implementing `LLMProvider.complete()` plus one entry in `_PROVIDERS` and `_PROVIDER_API_KEYS`.

`GeminiProvider` uses Google AI Studio's **OpenAI-compatible** endpoint (`generativelanguage.googleapis.com/v1beta/openai/chat/completions`) with a Bearer API key, so it shares `build_session`/`post_with_retry` with the others. It sends `reasoning_effort` (`GEMINI_REASONING_EFFORT`, default `"none"`) so thinking tokens don't consume the tiny classification budget; set it empty for models that can't disable thinking.

**Retries / quota fallback.** `post_with_retry` retries transient errors and ordinary 429s (honoring `Retry-After`); a billing/quota error (`is_quota_error()`: 402, or 429 with `insufficient_quota`-style codes; tolerates list-wrapped error bodies) propagates immediately as `LLMQuotaExceededError`. If another provider's key is set, the engine permanently switches to it (first other key in `_PROVIDERS` order) and retries once. Gemini's plain `RESOURCE_EXHAUSTED` 429 is treated as a rate limit. `brain._call_llm()` returns `None` on any failure, so callers degrade gracefully ("AI unavailable").

- `generate_reply()` — `kind="text"`; last `MAX_HISTORY_MESSAGES` (15) rows, DB roles `owner`/`assistant` → `assistant`. Strict grounding: only answer from the business context, otherwise defer.
- `analyze_style()` — `kind="fast"`; 2–4 sentence style guide.
- `classify_message()` — `kind="fast"`; one of `inquiry`, `order`, `complaint`, `spam`, `greeting`, `other`.

### Deployment (Google Cloud)

Target is a Compute Engine e2-micro VM running `docker-compose.prod.yml` (bot + Caddy with automatic Let's Encrypt for `DOMAIN`). It is not Cloud Run–ready as-is: SQLite needs a persistent disk and the debounce/scheduler threads need an always-running single instance. Moving to Cloud Run would mean replacing the repo layer with Firestore/Cloud SQL and the timers with Cloud Tasks/Cloud Scheduler.
