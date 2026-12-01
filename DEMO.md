# Demo Script: WhatsApp Business AI Bot

A 10–12 minute live demo showing an AI assistant that answers customers on a
WhatsApp Business number, using Google Gemini and running on Google Cloud,
while the owner stays in control from their personal WhatsApp.

---

## The pitch (30 seconds)

> Small businesses live on WhatsApp, but nobody can answer every message
> instantly, especially after hours. This bot plugs into the **business's
> existing WhatsApp number**. It replies to customers in the owner's own style
> using **Google Gemini**, never makes up facts, and keeps the owner in charge:
> every message is forwarded to the owner's **personal WhatsApp** with one-tap
> actions. It runs on **Google Cloud**.

---

## What you need on stage

| Device | Role | Shown on screen? |
|---|---|---|
| **Phone A**: personal WhatsApp | **Owner**: receives alerts, sends commands | Yes (screen mirror) |
| **Phone B**: any WhatsApp | **Customer** | Yes (screen mirror) |
| **Phone C**: WhatsApp Business app (business number) | **Business**: owner replies by hand here | Only for scene 6 |
| **Laptop** | Terminal with live logs, this script | Optional |

Tip: mirror Phones A and B side by side so the audience sees both sides of each conversation.

---

## Preparation (the day before)

1. The bot is deployed and `https://YOUR_DOMAIN/healthz` shows `ok`.
2. Make the demo fast. On the server, set these in `.env` and restart:
   ```ini
   STATUS_INTERVAL_HOURS=0.05      # status report every 3 minutes, for scene 8
   ```
   Restart: `docker compose -f docker-compose.prod.yml up -d`
3. From **Phone A** (owner), send these to the business number:
   ```
   /autoreply off
   /hours off
   /debounce 5
   /context We are Sunrise Bakery, 12 Main Street. Open 9am–9pm every day. Chocolate cake $25, cheesecake $30. Custom cakes need 2 days' notice. Free delivery within 5 km on orders over $40.
   /template add hours We're open 9am–9pm every day at 12 Main Street. See you soon!
   /template add thanks Thank you for your order! It will be ready in 30 minutes.
   ```
4. Send one message from **Phone B** to the business number, so both phones are
   inside WhatsApp's 24-hour window for the demo.
5. Run `/pending` and reply to anything listed, so the demo starts clean.

**One hour before:** send `/status` from Phone A to make sure everything responds.

**After the demo:** set `STATUS_INTERVAL_HOURS=10` and `/debounce 45` again.

---

## Scene 1: The owner's control panel (1 min)

**Phone A (owner)** → send:
```
/help
```
**Say:** "The owner controls the bot from their personal WhatsApp. No app to
install, no dashboard. Just commands."

Then send:
```
/status
```
**Show:** connection active, auto-reply off, business context set, today's counters.

---

## Scene 2: A customer writes, and the owner is notified (1.5 min)

Auto-reply is **off**, so the bot only watches and alerts the owner.

**Phone B (customer)** → send:
```
Hi! Do you have chocolate cake today?
```

**Phone A** receives:
```
💬 *Tushar (+1555…)*
_Inquiry_
────────────
Hi! Do you have chocolate cake today?
────────────
⏳ Awaiting your reply
      [📝 Template]  [🤖 AI reply]
```

**Say:** "Gemini has already classified this as an *inquiry*. Orders,
complaints and spam get their own labels, so the owner can triage at a glance."

---

## Scene 3: One-tap AI reply (1 min)

**Phone A** → tap **🤖 AI reply**.

**Show:** Phone B receives something like *"Yes! Chocolate cake is $25. Want
me to set one aside?"*, and Phone A gets "✅ AI reply sent".

**Say:** "The owner didn't type anything. The answer comes only from the
business context the owner gave the bot."

---

## Scene 4: One-tap template (1 min)

**Phone B** → send:
```
What are your opening hours?
```
**Phone A** → tap **📝 Template** → a list opens → choose **hours**.

**Show:** Phone B receives the saved hours message instantly.

**Say:** "For questions they get all the time, owners keep ready-made answers.
Two taps, and the answer is always exactly right."

---

## Scene 5: Full auto-pilot, and it doesn't make things up (2 min)

**Phone A** → send:
```
/autoreply on
```

**Phone B** → send:
```
Do you deliver? I'd order 2 cheesecakes
```
After about 5 seconds, Phone B gets an answer about free delivery (2 × $30 = $60, over $40).
Phone A gets the notification, then "✅ Auto-reply sent … (after pause)".

Now the trust moment. **Phone B** → send:
```
Do you have gluten-free options?
```
**Show:** the bot does **not** invent an answer. It replies along the lines of
*"I'll check and get back to you shortly."*

**Say:** "This is deliberate. The bot only states facts the owner gave it.
Anything else, it hands back to the owner instead of guessing. That's what
makes it safe to leave on."

---

## Scene 6: Message bursts get one answer (1 min)

**Phone B** → quickly send three messages:
```
hello
I want a custom cake
for Saturday, is that possible?
```
**Show:** after a short pause, **one** combined reply arrives (custom cakes
need 2 days' notice), not three separate ones.

**Say:** "People type in bursts. The bot waits until the customer stops
typing, then answers everything at once, like a human would. The owner sets
the wait time with `/debounce`."

---

## Scene 7: The owner jumps in (1 min)

**Phone A** → send `/autoreply off`.

**Phone B** → send:
```
Can I pick up at 8:30pm?
```
**Phone C (Business app)** → reply by hand: `Sure, see you at 8:30!`

**Phone A** → send:
```
/pending
```
**Show:** the chat is **not** listed. The bot noticed the owner's reply from the Business app.

**Say:** "The owner keeps using WhatsApp Business exactly as before. When they
answer personally, the bot steps back and cancels any reply it had queued."

---

## Scene 8: After-hours mode and scheduled reports (1 min)

**Phone A** → send a business-hours window that **excludes the current time**
(for example, at 3pm use `/hours 09:00-10:00`):
```
/hours 09:00-10:00
```
**Phone B** → send `Are you open now?`, and the bot answers even though auto-reply is off.

**Say:** "Typical setup: the owner answers during the day, and the bot covers
nights and weekends automatically."

If 3 minutes have passed, **Phone A** has also received a
**⏰ Scheduled report** with today's stats. **Say:** "In production this
arrives every 10 hours."

---

## Scene 9: Under the hood (1 min, optional, on the laptop)

Show the live logs:
```bash
docker compose -f docker-compose.prod.yml logs -f bot
```
Talking points:
- **WhatsApp Cloud API** (official, from Meta). No unofficial libraries, so no risk of the number being banned.
- **Google Gemini via AI Studio**, with automatic fallback to another AI provider if quota runs out.
- **Google Cloud** Compute Engine VM with automatic HTTPS, about $0 per month on the free tier.
- **Learns tone per contact**: after a few conversations it picks up how the owner writes to each person (formal or casual, emojis, language).
- **Secure**: every webhook is signature-checked; only the owner's number can run commands.

---

## Closing line

> One WhatsApp number, no new app for the owner, customers answered in
> seconds at any hour, and the owner can take over at any moment.

---

## If something goes wrong on stage

| Symptom | Quick fix |
|---|---|
| No notification on Phone A | Send `/status` from Phone A (this reopens the 24h window), then retry |
| Auto-reply takes too long | Check `/debounce`. Set `/debounce 5` or `/debounce off` |
| "⚠️ AI unavailable" | Gemini quota or key issue. Use **📝 Template** for the rest of the demo and mention the automatic fallback |
| Nothing happens at all | Check `https://YOUR_DOMAIN/healthz`, then the logs |
| Scene 7 doesn't clear `/pending` | Echoes need coexistence mode. Skip the scene if you're on a Meta test number |

**Backup plan:** screen-record a full successful run the day before, and
play it if the venue's internet fails.
