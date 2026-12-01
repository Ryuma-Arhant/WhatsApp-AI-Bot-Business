"""
Owner slash commands, sent from the owner's personal WhatsApp number to the
business number. The webhook router only calls handle_owner_command() for
messages whose sender is OWNER_ID, so no other access check is needed here.
"""

import logging

from config.settings import DEFAULT_DEBOUNCE_SECONDS, MAX_CONTEXT_CHARS, OWNER_ID
from database.conversations_repo import get_all_pending, get_today_stats
from database.settings_repo import get_active_connections, get_settings, set_setting
from database.templates_repo import delete_template, list_templates, upsert_template
from utils.formatting import format_status

HELP_TEXT = (
    "🤖 *Your AI assistant*\n\n"
    "*Bot control:*\n"
    "  /status — status and today's stats\n"
    "  /autoreply on|off — turn auto-reply on / off\n"
    "  /hours 09:00-18:00 — business hours (auto-reply outside them)\n"
    "  /hours off — remove business hours\n"
    "  /timezone +5.5 — time zone (UTC±N)\n"
    "  /debounce 45 — wait (seconds) before auto-replying, groups quick messages\n"
    "  /debounce off — reply immediately\n"
    "  /context — show the business context\n"
    "  /context <text> — set the business context for the AI\n"
    "  /pending — chats awaiting your reply\n\n"
    "*Quick-reply templates:*\n"
    "  /template list\n"
    "  /template add <name> <text>\n"
    "  /template del <name>\n\n"
    "_Tip: WhatsApp only lets the bot message you freely within 24 hours of your "
    "last message here — send anything (e.g. /status) at least once a day to keep "
    "notifications flowing._"
)


def build_status_text() -> str:
    settings = get_settings(OWNER_ID)
    connections = get_active_connections(OWNER_ID)
    connection = connections[0] if connections else None
    stats = get_today_stats(connection["connection_id"]) if connection else {}
    return format_status(connection, settings, stats)


def _cmd_help(arg: str) -> str:
    return HELP_TEXT


def _cmd_status(arg: str) -> str:
    return build_status_text()


def _cmd_autoreply(arg: str) -> str:
    value = arg.lower()
    if value not in ("on", "off"):
        return "Usage: /autoreply on|off"
    enabled = value == "on"
    set_setting(OWNER_ID, "auto_reply", enabled)
    return f"Auto-reply {'on 🟢' if enabled else 'off 🔴'}."


def _cmd_hours(arg: str) -> str:
    value = arg.lower().split()[0] if arg else ""
    if not value:
        return "Usage: /hours 09:00-18:00 or /hours off"

    if value == "off":
        set_setting(OWNER_ID, "hours_start", None)
        set_setting(OWNER_ID, "hours_end", None)
        return "Business hours removed."

    if "-" not in value:
        return "Format: /hours 09:00-18:00"

    try:
        start_str, end_str = value.split("-", 1)
        sh, sm = start_str.split(":")
        eh, em = end_str.split(":")
        if not (0 <= int(sh) <= 23 and 0 <= int(sm) <= 59 and 0 <= int(eh) <= 23 and 0 <= int(em) <= 59):
            raise ValueError
    except ValueError:
        return "Invalid format. Example: /hours 09:00-18:00"

    set_setting(OWNER_ID, "hours_start", start_str)
    set_setting(OWNER_ID, "hours_end", end_str)
    return f"✅ Business hours: {start_str} – {end_str}\nOutside these hours auto-reply turns on automatically."


def _cmd_timezone(arg: str) -> str:
    value = arg.split()[0] if arg else ""
    if not value:
        return "Usage: /timezone +5.5 or /timezone -5"
    try:
        offset_hours = float(value.replace(",", "."))
        offset_min = int(offset_hours * 60)
        if not (-12 * 60 <= offset_min <= 14 * 60):
            raise ValueError
    except ValueError:
        return "Invalid format. Example: /timezone +5.5"

    set_setting(OWNER_ID, "tz_offset_minutes", offset_min)
    sign = "+" if offset_hours >= 0 else ""
    return f"✅ Time zone: UTC{sign}{offset_hours:.4g}"


def _cmd_debounce(arg: str) -> str:
    value = arg.lower().split()[0] if arg else ""
    if not value:
        current = get_settings(OWNER_ID).get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS)
        return f"Usage: /debounce 45 or /debounce off\nCurrently: {f'{current}s' if current else 'off'}."

    if value == "off":
        seconds = 0
    else:
        try:
            seconds = int(value)
            if not 0 <= seconds <= 600:
                raise ValueError
        except ValueError:
            return "Invalid format. Example: /debounce 45 (0–600 seconds)"

    set_setting(OWNER_ID, "debounce_seconds", seconds)
    if seconds == 0:
        return "✅ Reply delay off — the bot answers every message immediately."
    return (
        f"✅ The bot will wait {seconds}s after a contact's last message, "
        f"then answer everything in one reply."
    )


def _cmd_context(arg: str) -> str:
    if not arg or arg.lower() == "show":
        ctx = get_settings(OWNER_ID).get("business_context")
        if ctx:
            return f"*Business context:*\n\n{ctx}"
        return (
            "No context set.\n\nUse /context <text> to set it.\n\n"
            "_Example: /context We are Sunrise Bakery, open 9am–9pm daily at 12 Main Street. "
            "Custom cakes need 2 days' notice. If unsure, say we'll get back shortly._"
        )

    if len(arg) > MAX_CONTEXT_CHARS:
        return f"Text too long (max {MAX_CONTEXT_CHARS} characters)."

    set_setting(OWNER_ID, "business_context", arg)
    return "✅ Business context saved."


def _cmd_pending(arg: str) -> str:
    pending = get_all_pending()
    if not pending:
        return "✅ No chats awaiting a reply."

    lines = ["⏳ *Awaiting reply:*\n"]
    for conv in pending[:20]:
        lines.append(f"• {conv['user_name'] or '+' + conv['chat_id']}")
    if len(pending) > 20:
        lines.append(f"\n_...and {len(pending) - 20} more_")
    return "\n".join(lines)


def _cmd_template(arg: str) -> str:
    usage = "Template commands:\n  /template list\n  /template add <name> <text>\n  /template del <name>"
    parts = arg.split(maxsplit=1)
    if not parts:
        return usage

    subcmd = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""

    if subcmd == "list":
        templates = list_templates(OWNER_ID)
        if not templates:
            return "No templates. Add one: /template add <name> <text>"
        lines = ["📝 *Templates:*\n"]
        for t in templates:
            preview = t["text"][:80] + ("..." if len(t["text"]) > 80 else "")
            lines.append(f"*{t['name']}*: {preview}")
        return "\n".join(lines)

    if subcmd == "add":
        name_text = rest.split(maxsplit=1)
        if len(name_text) < 2:
            return "Usage: /template add <name> <text>"
        name, text = name_text[0].lower(), name_text[1]
        upsert_template(OWNER_ID, name, text)
        return f"✅ Template *{name}* saved."

    if subcmd == "del":
        name = rest.strip().lower()
        if not name:
            return "Usage: /template del <name>"
        if delete_template(OWNER_ID, name):
            return f"🗑️ Template *{name}* deleted."
        return f"Template *{name}* not found."

    return "Unknown subcommand. Available: list, add, del"


_COMMANDS = {
    "start": _cmd_help,
    "help": _cmd_help,
    "status": _cmd_status,
    "autoreply": _cmd_autoreply,
    "hours": _cmd_hours,
    "timezone": _cmd_timezone,
    "debounce": _cmd_debounce,
    "context": _cmd_context,
    "pending": _cmd_pending,
    "template": _cmd_template,
}


def handle_owner_command(client, text: str) -> None:
    """Runs one owner command (text starting with '/') and replies to the owner."""
    body = text.strip()[1:]
    name, _, arg = body.partition(" ")
    # Allow a newline right after the command name, e.g. "/context\nmulti-line text"
    if "\n" in name:
        name, _, extra = name.partition("\n")
        arg = f"{extra} {arg}".strip() if arg else extra
    command = _COMMANDS.get(name.lower())

    reply = command(arg.strip()) if command else f"Unknown command /{name}. Send /help for the list."

    try:
        client.send_text(OWNER_ID, reply)
    except Exception as e:
        logging.error("Failed to reply to owner command /%s: %s", name, e)
