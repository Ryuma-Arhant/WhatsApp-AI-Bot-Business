from config.settings import DEFAULT_DEBOUNCE_SECONDS

# WhatsApp formatting: *bold*, _italic_, ~strike~, ```mono``` — no HTML.

CLASSIFICATION_EMOJI = {
    "inquiry": "💬",
    "order": "🛒",
    "complaint": "🔴",
    "spam": "🗑️",
    "greeting": "👋",
    "other": "📨",
}

CLASSIFICATION_LABEL = {
    "inquiry": "Inquiry",
    "order": "Order",
    "complaint": "Complaint ⚠️",
    "spam": "Spam",
    "greeting": "Greeting",
    "other": "Message",
}

_DIVIDER = "────────────"


def format_contact(name: str | None, wa_id: str) -> str:
    """'Tushar (+15551234567)', or just the number when no profile name is known."""
    phone = f"+{wa_id}"
    name = (name or "").strip()
    return f"{name} ({phone})" if name else phone


def format_notification(
    name: str | None,
    wa_id: str,
    text: str,
    classification: str,
    auto_replied: bool,
    ai_failed: bool = False,
    debounce_seconds: int | None = None,
) -> str:
    emoji = CLASSIFICATION_EMOJI.get(classification, "📨")
    label = CLASSIFICATION_LABEL.get(classification, "Message")

    preview = text[:300] + ("..." if len(text) > 300 else "")

    if ai_failed:
        status = "⚠️ AI unavailable — please reply manually"
    elif auto_replied:
        status = "✅ Auto-reply sent"
    elif debounce_seconds:
        status = f"🕒 Auto-reply in {debounce_seconds}s if no new messages arrive"
    else:
        status = "⏳ Awaiting your reply"

    return (
        f"{emoji} *{format_contact(name, wa_id)}*\n"
        f"_{label}_\n"
        f"{_DIVIDER}\n"
        f"{preview}\n"
        f"{_DIVIDER}\n"
        f"{status}"
    )


def build_notification_buttons(
    chat_id: str,
    auto_replied: bool,
    has_templates: bool,
) -> list[tuple[str, str]]:
    """Quick-reply buttons as (id, title) — the WhatsApp counterpart of an inline keyboard."""
    buttons = []
    if has_templates:
        buttons.append((f"tpl_list:{chat_id}", "📝 Template"))
    if not auto_replied:
        buttons.append((f"ar_now:{chat_id}", "🤖 AI reply"))
    return buttons


def format_status(connection, settings: dict, stats: dict) -> str:
    if connection and connection["is_active"]:
        conn_status = "✅ Active"
        can_reply = "🟢 can reply" if connection["can_reply"] else "🔴 read-only"
    else:
        conn_status = "❌ Not connected"
        can_reply = ""

    ar_status = "🟢 On" if settings.get("auto_reply") else "🔴 Off"

    if settings.get("hours_start") and settings.get("hours_end"):
        offset = settings.get("tz_offset_minutes", 0)
        hours_val = offset / 60
        sign = "+" if hours_val >= 0 else ""
        tz_str = f"UTC{sign}{hours_val:.4g}"
        hours = f"{settings['hours_start']} – {settings['hours_end']} ({tz_str})"
    else:
        hours = "not set (auto-reply does not depend on time)"

    context = "✅ Set" if settings.get("business_context") else "❌ Not set"

    debounce = settings.get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS)
    debounce_str = f"{debounce}s" if debounce else "off (replies immediately)"

    lines = [
        "🤖 *Assistant status*",
        _DIVIDER,
        f"Connection: {conn_status}" + (f" — {can_reply}" if can_reply else ""),
        f"Auto-reply: {ar_status}",
        f"Business hours: {hours}",
        f"Business context: {context}",
        f"Reply delay: {debounce_str}",
        _DIVIDER,
        "📊 *Today:*",
        f"  • Messages received: {stats.get('received', 0)}",
        f"  • Auto-replies sent: {stats.get('sent', 0)}",
        f"  • Awaiting reply: {stats.get('pending', 0)}",
    ]
    return "\n".join(lines)
