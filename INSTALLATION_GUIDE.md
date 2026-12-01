# Installation Guide: WhatsApp Business AI Bot

This guide takes you from nothing to a running bot that answers customers on
your WhatsApp Business number using Google Gemini, hosted on Google Cloud.

**Time needed:** about 1–2 hours, most of it spent on the Meta setup.

---

## Contents

1. [Before you start](#1-before-you-start)
2. [Get a Gemini API key (Google AI Studio)](#2-get-a-gemini-api-key-google-ai-studio)
3. [Set up WhatsApp on Meta](#3-set-up-whatsapp-on-meta)
4. [Fill in the configuration file](#4-fill-in-the-configuration-file)
5. [Optional: test on your own computer](#5-optional-test-on-your-own-computer)
6. [Deploy on Google Cloud](#6-deploy-on-google-cloud)
7. [Connect the webhook](#7-connect-the-webhook)
8. [First run checklist](#8-first-run-checklist)
9. [Updating, logs and backups](#9-updating-logs-and-backups)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Before you start

You need:

| Item | Notes |
|---|---|
| A **WhatsApp Business app** number | The number your customers already message |
| A **personal WhatsApp** number | A *different* number. This is where you control the bot and receive alerts |
| A **Meta Business** account | business.facebook.com |
| A **Google account** | For AI Studio and Google Cloud |
| A **Google Cloud project with billing turned on** | The VM used here fits the free tier, but billing must still be enabled |
| A **domain name** (optional) | If you don't have one, a free `sslip.io` name works (step 6) |
| On your computer: **Google Cloud CLI** (`gcloud`) | cloud.google.com/sdk/docs/install |
| On your computer: **Python 3.11+** | Only needed for local testing (step 5) |

> **Keep secrets safe.** The token, app secret and API key give full control of
> your WhatsApp number and AI account. Never commit `.env` to git or share it.

---

## 2. Get a Gemini API key (Google AI Studio)

1. Open **https://aistudio.google.com** and sign in.
2. Click **Get API key** → **Create API key**, and pick (or create) a Google Cloud project.
3. Copy the key. This is your `GEMINI_API_KEY`.
4. On the models page, note the current names of a "Flash" model (for replies)
   and a "Flash-Lite" model (for quick tasks). The defaults are
   `gemini-2.5-flash` and `gemini-2.5-flash-lite`. Change them in `.env` if
   Google has newer ones.

---

## 3. Set up WhatsApp on Meta

### 3.1 Create the app

1. Go to **https://developers.facebook.com** → **My Apps** → **Create App**.
2. Choose the **Business** type and link it to your Meta Business account.
3. On the app dashboard, add the **WhatsApp** product.

### 3.2 Connect your existing business number ("coexistence")

Coexistence lets your number keep working in the WhatsApp Business app on your
phone *while* the bot uses it through the API.

- This is done through Meta's **Embedded Signup** flow, choosing to connect an
  **existing WhatsApp Business app** account. You'll confirm by scanning a QR
  code in the Business app on your phone.
- Depending on your account, Meta may require this to go through a **Meta
  Business Partner / Tech Provider**. Follow Meta's current guide titled
  *"Onboarding WhatsApp Business app users"* (coexistence).

> **Just want to try it first?** The app dashboard gives you a free **test
> number**. Everything except "your replies from the Business app" works with
> it. Add your personal number as an allowed recipient under **API Setup**.

### 3.3 Collect the IDs and secrets

| Value | Where to find it | `.env` name |
|---|---|---|
| Phone number ID | WhatsApp → **API Setup**. It's a long number, *not* the phone number | `WHATSAPP_PHONE_NUMBER_ID` |
| App secret | App settings → **Basic** → App secret → Show | `WHATSAPP_APP_SECRET` |
| Permanent token | See 3.4 | `WHATSAPP_TOKEN` |

### 3.4 Create a permanent access token

The token shown on the API Setup page expires after 24 hours. Create a permanent one instead:

1. **business.facebook.com** → **Settings** → **Users** → **System users** → **Add**
   (role: Admin).
2. **Assign assets**: add your app (full control) and your WhatsApp account.
3. Click **Generate new token** → pick your app → tick
   `whatsapp_business_messaging` and `whatsapp_business_management` → set
   expiry to **Never**.
4. Copy the token. This is your `WHATSAPP_TOKEN`.

### 3.5 Recommended: create an "owner alert" template

WhatsApp only lets a business send free-form messages to someone **within 24
hours of that person's last message**. Your personal number counts too: if
you haven't messaged the business number for a day, the bot can't send you
normal alerts.

To make sure alerts still arrive:

1. Open **WhatsApp Manager** → **Message templates** → **Create template**.
2. Category: **Utility**. Name: `owner_alert`. Language: English.
3. Body: `Bot update: {{1}}`
4. Submit and wait for approval (usually minutes).
5. Put `owner_alert` into `OWNER_NOTIFY_TEMPLATE` in `.env`.

Even simpler: send `/status` to the business number once a day.

---

## 4. Fill in the configuration file

In the project folder:

```bash
cp .env.example .env
```

Open `.env` and fill it in:

```ini
WHATSAPP_TOKEN=EAAG...                # from 3.4
WHATSAPP_PHONE_NUMBER_ID=1234567890   # from 3.3
WHATSAPP_APP_SECRET=abc123...         # from 3.3
WHATSAPP_VERIFY_TOKEN=make-up-any-long-random-string
GRAPH_API_VERSION=v23.0

OWNER_WHATSAPP_NUMBER=919876543210    # your PERSONAL number, country code first

OWNER_NOTIFY_TEMPLATE=owner_alert     # from 3.5 (or leave empty)
OWNER_NOTIFY_TEMPLATE_LANG=en
STATUS_INTERVAL_HOURS=10              # status report every 10 hours (0 = off)

LLM_ENGINE=gemini
GEMINI_API_KEY=AIza...                # from step 2
GEMINI_MODEL_TEXT=gemini-2.5-flash
GEMINI_MODEL_FAST=gemini-2.5-flash-lite
GEMINI_REASONING_EFFORT=none

PORT=8080
DOMAIN=                               # filled in during step 6
LOG_LEVEL=INFO
```

Notes:
- `OWNER_WHATSAPP_NUMBER` can include `+`, spaces or dashes. The bot keeps only the digits.
- Optional backup AI: if you also fill in `OPENAI_API_KEY` or `GROQ_API_KEY`,
  the bot switches to that provider automatically if Gemini runs out of quota.

---

## 5. Optional: test on your own computer

Skip this if you want to go straight to the cloud.

```bash
python -m venv .venv
# Windows:            .venv\Scripts\activate
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

pytest tests/ -q          # should report all tests passing
python main.py            # starts on http://localhost:8080
```

Open `http://localhost:8080/healthz`. It should say `ok`.

To receive real WhatsApp messages locally, Meta needs a public HTTPS address.
Run a tunnel in a second terminal:

```bash
cloudflared tunnel --url http://localhost:8080
```

It prints a URL like `https://something.trycloudflare.com`. Use
`https://something.trycloudflare.com/webhook` in step 7. The URL changes each
time you restart the tunnel.

---

## 6. Deploy on Google Cloud

We use one small always-on virtual machine (Compute Engine **e2-micro**). An
e2-micro in `us-central1`, `us-west1` or `us-east1` is covered by Google
Cloud's free tier. The reserved external IP address may cost a small
amount, so check the pricing page.

### 6.1 Create the VM

On your computer:

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable compute.googleapis.com

# Reserve a fixed IP address
gcloud compute addresses create bot-ip --region=us-central1

# Create the VM
gcloud compute instances create whatsapp-bot \
  --zone=us-central1-a --machine-type=e2-micro \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=30GB --boot-disk-type=pd-standard \
  --address=bot-ip --tags=web

# Allow web traffic
gcloud compute firewall-rules create allow-web \
  --allow=tcp:80,tcp:443 --target-tags=web

# Show the IP address
gcloud compute addresses describe bot-ip --region=us-central1 --format='value(address)'
```

### 6.2 Point a domain at the VM

- **Own domain:** in your DNS provider, create an `A` record (for example
  `bot.yourdomain.com`) pointing to the IP. Set `DOMAIN=bot.yourdomain.com` in `.env`.
- **No domain:** use the free name `<ip-with-dashes>.sslip.io`. For IP
  `34.123.45.67` that's `DOMAIN=34-123-45-67.sslip.io`.

### 6.3 Copy the project and start it

```bash
# From the project folder on your computer (includes your .env)
gcloud compute scp --recurse --zone=us-central1-a . whatsapp-bot:~/bot

# Log in to the VM
gcloud compute ssh whatsapp-bot --zone=us-central1-a
```

On the VM:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
exit
```

Log in again (so the Docker permission applies), then start the bot:

```bash
gcloud compute ssh whatsapp-bot --zone=us-central1-a
cd ~/bot
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml logs -f bot
```

You should see `WhatsApp bot ready`. Press `Ctrl+C` to stop watching the logs;
the bot keeps running.

### 6.4 Check HTTPS

Open `https://YOUR_DOMAIN/healthz` in a browser. It should show `ok`. Caddy
gets the HTTPS certificate automatically on first start, which can take up to a minute.

---

## 7. Connect the webhook

1. **developers.facebook.com** → your app → **WhatsApp** → **Configuration**.
2. Under **Webhook**, click **Edit**:
   - **Callback URL:** `https://YOUR_DOMAIN/webhook`
   - **Verify token:** exactly the value of `WHATSAPP_VERIFY_TOKEN`
3. Click **Verify and save**. Meta calls the bot, and the bot answers if the token matches.
4. Under **Webhook fields**, **Subscribe** to:
   - `messages`
   - `smb_message_echoes` (your replies from the Business app)

---

## 8. First run checklist

From your **personal** WhatsApp, message the **business** number:

| Send | Expected |
|---|---|
| `/help` | The list of commands |
| `/context We are Sunrise Bakery. Open 9am–9pm daily. Cakes from $20. Custom cakes need 2 days' notice.` | "✅ Business context saved." |
| `/autoreply on` | "Auto-reply on 🟢." |
| `/status` | Status report showing "Connection: ✅ Active" |

Then, from a **third** phone (or ask a friend), message the business number
"What time do you open?". Within about 45 seconds:
- the customer gets an AI reply, and
- your personal WhatsApp gets a notification, followed by "✅ Auto-reply sent … (after pause)".

Your setup is complete.

---

## 9. Updating, logs and backups

```bash
# On the VM, inside ~/bot
docker compose -f docker-compose.prod.yml logs -f bot          # live logs
docker compose -f docker-compose.prod.yml restart bot          # restart
docker compose -f docker-compose.prod.yml down                 # stop
```

**Update to new code:** copy the files again with `gcloud compute scp` (step
6.3), then run `docker compose -f docker-compose.prod.yml up -d --build`.

**Change settings in `.env`:** edit `~/bot/.env` on the VM, then run
`docker compose -f docker-compose.prod.yml up -d` to apply.

**Daily backup to Cloud Storage (optional):**

```bash
gcloud storage buckets create gs://YOUR_BUCKET --location=us-central1
chmod +x ~/bot/deploy/backup-db.sh
crontab -e
# add this line:
0 3 * * * /home/YOUR_USER/bot/deploy/backup-db.sh gs://YOUR_BUCKET
```

The VM's service account needs write access to the bucket (role *Storage Object Creator*).

---

## 10. Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| Meta says **"callback URL couldn't be validated"** | `WHATSAPP_VERIFY_TOKEN` doesn't match, or `https://YOUR_DOMAIN/healthz` isn't reachable. Check the firewall rule and DNS. |
| Logs show **"Rejected webhook with invalid signature"** | `WHATSAPP_APP_SECRET` is wrong. Copy it again from App settings → Basic. |
| Bot doesn't react at all | Webhook fields not subscribed (step 7.4), or the webhook is on a different app. Watch the logs while sending a message. |
| Your `/commands` are treated like a customer message | `OWNER_WHATSAPP_NUMBER` doesn't match the number WhatsApp reports. Some countries add or drop a digit. Compare it with the number shown in the notification and update `.env`. |
| Alerts to your personal number stopped | The 24-hour window closed. Send `/status`, or set up the template in 3.5. |
| "A message to +… was not delivered: more than 24 hours…" | You tapped **AI reply** or **Template** for a customer who last wrote more than 24h ago. WhatsApp only allows approved templates then. |
| Notification says **"⚠️ AI unavailable"** | Gemini key wrong, quota exhausted, or model name outdated. Check the logs. If the log shows an HTTP 400 mentioning reasoning, set `GEMINI_REASONING_EFFORT=` (empty). |
| Error **401 / "access token"** in the logs | Token expired or missing permissions. Create a permanent token (3.4). |
| Your replies from the Business app aren't noticed | `smb_message_echoes` isn't subscribed, or the number isn't onboarded in coexistence mode (the test number doesn't support this). |
| HTTPS certificate not issued | DNS doesn't point to the VM yet, or port 80 is blocked. Check `docker compose -f docker-compose.prod.yml logs caddy`. |
