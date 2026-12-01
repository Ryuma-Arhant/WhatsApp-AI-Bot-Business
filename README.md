# WhatsApp Business AI Bot

An AI assistant for your **existing WhatsApp Business number**. It answers
customers for you with **Google Gemini** (Google AI Studio), learns how you
write to each contact, and keeps you in control from your **personal WhatsApp**:
notifications with one-tap actions, slash commands, and a status report every
10 hours.

Runs on **Google Cloud** (Compute Engine VM + Docker + automatic HTTPS).

## How it works

```
Customer ──► your business number ──► Meta WhatsApp Cloud API ──► webhook (this bot, on GCP)
                                                                      │
                     Gemini (AI Studio) ◄── generate reply ◄──────────┤
                                                                      │
Customer ◄── auto-reply ◄─────────────────────────────────────────────┤
Your personal WhatsApp ◄── notification + [📝 Template] [🤖 AI reply] ┘
```

- Your number stays in the WhatsApp Business app (Meta "coexistence"). When you
  reply to a customer from the app, the bot sees it (`smb_message_echoes`),
  marks the chat as handled and cancels any pending auto-reply.
- Auto-reply happens when `/autoreply on`, **or** outside your `/hours`.
- Quick message bursts are grouped: the bot waits `/debounce` seconds (default 45)
  after the customer's last message, then answers once.
- The AI only answers from your `/context`; anything else gets a polite
  "I'll get back to you shortly".

## 1. What you need

| Thing | Where |
|---|---|
| Meta Business account + developer app with the **WhatsApp** product | developers.facebook.com |
| Your existing WhatsApp Business **app** number onboarded to the Cloud API in **coexistence** mode | see step 2 |
| Gemini API key | aistudio.google.com → *Get API key* |
| Google Cloud project with billing enabled | console.cloud.google.com |
| A domain name (or a free `sslip.io` name, see step 4) | |

## 2. Meta / WhatsApp setup

1. **Create the app**: developers.facebook.com → *Create app* → type *Business* → add the **WhatsApp** product.
2. **Onboard your existing number (coexistence)**: your business number keeps working in the WhatsApp Business app *and* gets API access. This is done through Meta's **Embedded Signup** flow, choosing to connect an existing WhatsApp Business app account (you scan a QR code in the app). Depending on your setup, Meta may require this via a Meta Business Partner / Tech Provider — follow Meta's current guide *"Onboarding WhatsApp Business app users (coexistence)"*.
3. **Permanent token**: Business Settings → Users → *System users* → add an admin system user → *Generate token* for your app with `whatsapp_business_messaging` and `whatsapp_business_management`. → `WHATSAPP_TOKEN`
4. **IDs and secret**: WhatsApp → API Setup → *Phone number ID* → `WHATSAPP_PHONE_NUMBER_ID`. App settings → Basic → *App secret* → `WHATSAPP_APP_SECRET`.
5. **(Recommended) owner alert template**: WhatsApp Manager → Message templates → create a **Utility** template, e.g. name `owner_alert`, body `Bot update: {{1}}`. Put its name in `OWNER_NOTIFY_TEMPLATE`.
   *Why:* WhatsApp only allows free-form messages within **24 hours** of the recipient's last message. If you haven't messaged the business number for a day, notifications and the 10-hourly report are sent through this template instead of being dropped. Simplest habit: send `/status` once a day.

The webhook itself is configured after deployment (step 5).

## 3. Configure

```bash
cp .env.example .env
```

Fill in the `WHATSAPP_*` values, `OWNER_WHATSAPP_NUMBER` (your **personal** number, country code first, e.g. `919876543210`), `GEMINI_API_KEY`, and pick any long random string for `WHATSAPP_VERIFY_TOKEN`. Add `DOMAIN=bot.example.com` for production.

## 4. Deploy on Google Cloud (Compute Engine)

The bot keeps its data in SQLite and runs timers in-process, so it runs as one
always-on container on a small VM. An **e2-micro** in `us-central1`, `us-west1`
or `us-east1` is within Google Cloud's free tier (check current pricing for the
external IP address).

```bash
# On your computer (with the gcloud CLI installed and logged in)
gcloud config set project YOUR_PROJECT_ID
gcloud compute addresses create bot-ip --region=us-central1
gcloud compute instances create whatsapp-bot \
  --zone=us-central1-a --machine-type=e2-micro \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=30GB --boot-disk-type=pd-standard \
  --address=bot-ip --tags=web
gcloud compute firewall-rules create allow-web --allow=tcp:80,tcp:443 --target-tags=web
gcloud compute addresses describe bot-ip --region=us-central1 --format='value(address)'
```

**Domain**: point an `A` record for your domain at that IP. No domain? Use
`<ip-with-dashes>.sslip.io` (e.g. `34-123-45-67.sslip.io`) as `DOMAIN`.

```bash
# Copy the project to the VM (from the project folder)
gcloud compute scp --recurse --zone=us-central1-a . whatsapp-bot:~/bot

# On the VM
gcloud compute ssh whatsapp-bot --zone=us-central1-a
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && exit       # log out and back in
gcloud compute ssh whatsapp-bot --zone=us-central1-a
cd ~/bot && docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml logs -f bot
```

Check `https://YOUR_DOMAIN/healthz` returns `ok`.

**Updating** after code changes: copy the files again, then
`docker compose -f docker-compose.prod.yml up -d --build`.

**Backups (optional)**: create a bucket (`gcloud storage buckets create gs://YOUR_BUCKET`)
and add `deploy/backup-db.sh gs://YOUR_BUCKET` to the VM's crontab.

## 5. Connect the webhook

developers.facebook.com → your app → WhatsApp → **Configuration** → Webhook:

- Callback URL: `https://YOUR_DOMAIN/webhook`
- Verify token: your `WHATSAPP_VERIFY_TOKEN`
- Subscribe to the fields **`messages`** and **`smb_message_echoes`**

Then send `/help` from your personal WhatsApp to the business number.

## Owner commands

Send these from your personal number to the business number:

| Command | What it does |
|---|---|
| `/status` | Connection, settings, today's stats |
| `/autoreply on\|off` | Always auto-reply, or only outside business hours |
| `/hours 09:00-18:00` / `/hours off` | Business hours (overnight spans work) |
| `/timezone +5.5` | UTC offset for business hours |
| `/debounce 45` / `/debounce off` | Wait before replying, to group quick messages |
| `/context <text>` / `/context` | Set / show what the AI knows about your business (max 3000 chars) |
| `/pending` | Chats waiting for your reply |
| `/template list` · `add <name> <text>` · `del <name>` | Quick-reply templates |

Each customer-message notification has buttons: **📝 Template** (pick a saved
reply) and **🤖 AI reply** (generate and send now).

## Local development

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/ -v
python main.py                                    # serves on http://localhost:8080
```

To receive real webhooks locally, expose port 8080 with a tunnel (e.g.
`cloudflared tunnel --url http://localhost:8080`) and use that HTTPS URL in
the Meta webhook settings.

## LLM engines

`LLM_ENGINE=gemini` (default), `openai` or `groq`. Fill in more than one API
key and the bot automatically switches to another engine if the active one runs
out of quota. Gemini model names are configurable (`GEMINI_MODEL_TEXT`,
`GEMINI_MODEL_FAST`); check AI Studio for the current ones.

## Project structure

```
main.py / app.py          Flask app: webhook verify/receive, healthz, startup
config/settings.py        env loading and validation
handlers/webhook_router.py  Meta payload → handlers (dedupe, owner vs customer)
handlers/business_handler.py  customer messages, auto-reply, owner echoes
handlers/command_handler.py   owner slash commands
handlers/callback_handler.py  owner button / list taps
services/whatsapp_client.py   WhatsApp Cloud API client
services/messenger.py     send helpers, owner notifications, 24h-window fallback
services/scheduler.py     status report every STATUS_INTERVAL_HOURS
services/debounce.py      per-chat reply timers
core/brain.py, prompts.py reply generation, style learning, classification
core/llm/                 Gemini / OpenAI / Groq providers + fallback engine
database/                 SQLite schema and repositories
deploy/                   Caddy (HTTPS) config and DB backup script
```

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Misha Topchilo (original
Telegram bot) and Tushar (WhatsApp version).
