from utils.formatting import (
    build_notification_buttons,
    format_contact,
    format_notification,
    format_status,
)


def test_format_contact():
    assert format_contact("Tushar", "15551234") == "Tushar (+15551234)"
    assert format_contact(None, "15551234") == "+15551234"
    assert format_contact("  ", "15551234") == "+15551234"


def test_notification_statuses():
    assert "⏳ Awaiting your reply" in format_notification("A", "1", "hi", "other", False)
    assert "✅ Auto-reply sent" in format_notification("A", "1", "hi", "other", True)
    assert "⚠️ AI unavailable" in format_notification("A", "1", "hi", "other", False, ai_failed=True)
    assert "🕒 Auto-reply in 45s" in format_notification("A", "1", "hi", "other", False, debounce_seconds=45)


def test_notification_classification_and_bold_name():
    text = format_notification("Tushar", "1555", "I want to order", "order", False)
    assert text.startswith("🛒 *Tushar (+1555)*")
    assert "_Order_" in text


def test_notification_unknown_classification_defaults():
    text = format_notification("Tushar", "1555", "x", "weird", False)
    assert text.startswith("📨")
    assert "_Message_" in text


def test_notification_truncates_long_text():
    text = format_notification("Tushar", "1555", "a" * 500, "other", False)
    assert "a" * 300 + "..." in text
    assert "a" * 301 not in text


def test_buttons():
    assert build_notification_buttons("1555", auto_replied=False, has_templates=True) == [
        ("tpl_list:1555", "📝 Template"),
        ("ar_now:1555", "🤖 AI reply"),
    ]
    assert build_notification_buttons("1555", auto_replied=True, has_templates=False) == []


def test_button_titles_fit_whatsapp_limit():
    for _, title in build_notification_buttons("1", False, True):
        assert len(title) <= 20


def test_status_not_connected_and_defaults():
    text = format_status(None, {"auto_reply": False}, {})
    assert "❌ Not connected" in text
    assert "🔴 Off" in text
    assert "not set" in text
    assert "Messages received: 0" in text


def test_status_full():
    connection = {"is_active": 1, "can_reply": 1}
    settings = {
        "auto_reply": True,
        "hours_start": "09:00",
        "hours_end": "18:00",
        "tz_offset_minutes": 330,
        "business_context": "x",
        "debounce_seconds": 0,
    }
    text = format_status(connection, settings, {"received": 3, "sent": 2, "pending": 1})
    assert "✅ Active — 🟢 can reply" in text
    assert "09:00 – 18:00 (UTC+5.5)" in text
    assert "Business context: ✅ Set" in text
    assert "off (replies immediately)" in text
    assert "Auto-replies sent: 2" in text
