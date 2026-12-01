import os

# Must be set before any project module is imported — config/settings.py
# validates required env vars and the active LLM_ENGINE's API key at import
# time. In CI these are also set at the job level in the workflow.
os.environ.setdefault("WHATSAPP_TOKEN", "fake_wa_token")
os.environ.setdefault("WHATSAPP_PHONE_NUMBER_ID", "1000000001")
os.environ.setdefault("WHATSAPP_APP_SECRET", "fake_app_secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "fake_verify_token")
os.environ.setdefault("OWNER_WHATSAPP_NUMBER", "15550001111")
os.environ.setdefault("STATUS_INTERVAL_HOURS", "0")
os.environ.setdefault("LLM_ENGINE", "openai")
os.environ.setdefault("OPENAI_API_KEY", "fake_openai_key")
os.environ.setdefault("GROQ_API_KEY", "fake_groq_key")
