import os

from dotenv import load_dotenv

load_dotenv()


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name!r} is not set")
    return value


def _digits_only(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


# --------------------------------------------------
# WhatsApp Cloud API (Meta)
# --------------------------------------------------
# Permanent access token of a System User with whatsapp_business_messaging permission
WHATSAPP_TOKEN = require_env("WHATSAPP_TOKEN")
# Phone number ID (not the phone number itself) of the business number
WHATSAPP_PHONE_NUMBER_ID = require_env("WHATSAPP_PHONE_NUMBER_ID")
# Meta app secret — used to verify the X-Hub-Signature-256 header on every webhook call
WHATSAPP_APP_SECRET = require_env("WHATSAPP_APP_SECRET")
# Any random string you choose; must match what you type in the Meta webhook settings
WHATSAPP_VERIFY_TOKEN = require_env("WHATSAPP_VERIFY_TOKEN")
GRAPH_API_VERSION = os.getenv("GRAPH_API_VERSION", "v23.0")

# The owner's *personal* WhatsApp number (country code + number, e.g. 919876543210).
# Messages from this number to the business number are treated as owner commands,
# and notifications/status reports are sent to it. Stored as digits only, which
# is how WhatsApp formats `wa_id`s in webhooks.
OWNER_ID = _digits_only(require_env("OWNER_WHATSAPP_NUMBER"))
if not OWNER_ID:
    raise RuntimeError("OWNER_WHATSAPP_NUMBER must contain the number's digits, e.g. 919876543210")

# Optional: name of an approved *utility* message template with exactly one body
# variable ({{1}}). Used to reach the owner when their 24-hour customer-service
# window has closed (WhatsApp error 131047) — free-form messages are rejected then.
OWNER_NOTIFY_TEMPLATE = os.getenv("OWNER_NOTIFY_TEMPLATE", "").strip()
OWNER_NOTIFY_TEMPLATE_LANG = os.getenv("OWNER_NOTIFY_TEMPLATE_LANG", "en").strip()

# Periodic status report to the owner. 0 disables it.
STATUS_INTERVAL_HOURS = float(os.getenv("STATUS_INTERVAL_HOURS", "10"))

PORT = int(os.getenv("PORT", "8080"))

# --------------------------------------------------
# LLM Engine
# --------------------------------------------------
# Selects which cloud LLM core/llm powers the bot with. Only the API key for
# the active engine is required; the other providers' keys may be left blank —
# but if another one is filled in, it's kept on standby and the bot
# automatically fails over to it when the active engine runs out of quota
# (see core/llm/engine.py).
# Add a new provider by adding a file under core/llm/ implementing
# LLMProvider and registering it in core/llm/engine.py's _PROVIDERS dict.

LLM_ENGINE = os.getenv("LLM_ENGINE", "gemini").strip().lower()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

_ENGINE_KEYS = {
    "gemini": ("GEMINI_API_KEY", GEMINI_API_KEY),
    "openai": ("OPENAI_API_KEY", OPENAI_API_KEY),
    "groq": ("GROQ_API_KEY", GROQ_API_KEY),
}

if LLM_ENGINE not in _ENGINE_KEYS:
    raise RuntimeError(f"Unknown LLM_ENGINE '{LLM_ENGINE}', expected one of {sorted(_ENGINE_KEYS)}")
_key_name, _key_value = _ENGINE_KEYS[LLM_ENGINE]
if not _key_value:
    raise RuntimeError(f"LLM_ENGINE={LLM_ENGINE} requires {_key_name} to be set")

# Google AI Studio (Gemini) — check https://aistudio.google.com for current model names
GEMINI_MODEL_TEXT = os.getenv("GEMINI_MODEL_TEXT", "gemini-2.5-flash")
GEMINI_MODEL_FAST = os.getenv("GEMINI_MODEL_FAST", "gemini-2.5-flash-lite")
# "none" turns off Gemini "thinking", which would otherwise eat into the small
# max_tokens budgets used for classification. Leave empty to use the model default.
GEMINI_REASONING_EFFORT = os.getenv("GEMINI_REASONING_EFFORT", "none").strip().lower()

GROQ_MODEL_TEXT = os.getenv("GROQ_MODEL_TEXT", "llama-3.3-70b-versatile")
GROQ_MODEL_FAST = os.getenv("GROQ_MODEL_FAST", "llama-3.1-8b-instant")
OPENAI_MODEL_TEXT = os.getenv("OPENAI_MODEL_TEXT", "gpt-4o-mini")
OPENAI_MODEL_FAST = os.getenv("OPENAI_MODEL_FAST", "gpt-4o-mini")

MAX_HISTORY_MESSAGES = 15
MAX_INPUT_CHARS = 2000
MAX_REPLY_TOKENS = 400
MAX_CONTEXT_CHARS = 3000

# Seconds to wait after a contact's last message before auto-replying, so a
# burst of quick messages gets answered once instead of once per message.
# 0 disables debouncing (reply immediately). Configurable via /debounce.
DEFAULT_DEBOUNCE_SECONDS = 45

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.getenv("DB_PATH", os.path.join(BASE_DIR, "data", "whatsapp_bot.db"))
