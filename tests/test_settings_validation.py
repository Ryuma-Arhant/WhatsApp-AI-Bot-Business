"""
config/settings.py validates required env vars and the active LLM engine's API
key at import time — this can't be tested by monkeypatching os.environ in the
current process, since config.settings (and everything that imports it) is
already loaded once for the whole test session. Each scenario is run in a
fresh subprocess with a clean, explicit environment instead.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent

_BASE_ENV = {
    "WHATSAPP_TOKEN": "tok",
    "WHATSAPP_PHONE_NUMBER_ID": "1000000001",
    "WHATSAPP_APP_SECRET": "secret",
    "WHATSAPP_VERIFY_TOKEN": "verify",
    "OWNER_WHATSAPP_NUMBER": "+1 (555) 000-1111",
}


def _run(env_overrides, code="import config.settings"):
    env = {"PATH": os.environ.get("PATH", "")}
    # Windows needs SYSTEMROOT for Python's random/socket initialisation
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    env.update(_BASE_ENV)
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    "name",
    ["WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "OWNER_WHATSAPP_NUMBER"],
)
def test_missing_required_whatsapp_var_fails(name):
    result = _run({name: "", "GEMINI_API_KEY": "x"})
    assert result.returncode != 0
    assert name in result.stderr


def test_owner_number_without_digits_fails():
    result = _run({"OWNER_WHATSAPP_NUMBER": "abc", "GEMINI_API_KEY": "x"})
    assert result.returncode != 0
    assert "OWNER_WHATSAPP_NUMBER" in result.stderr


def test_owner_number_is_normalised_to_digits():
    result = _run({"GEMINI_API_KEY": "x"}, code="import config.settings as s; print(s.OWNER_ID)")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "15550001111"


def test_unknown_llm_engine_fails():
    result = _run({"LLM_ENGINE": "not-a-real-engine", "GEMINI_API_KEY": "x"})
    assert result.returncode != 0
    assert "Unknown LLM_ENGINE" in result.stderr


@pytest.mark.parametrize(
    "engine,key_name", [("gemini", "GEMINI_API_KEY"), ("openai", "OPENAI_API_KEY"), ("groq", "GROQ_API_KEY")]
)
def test_engine_without_key_fails(engine, key_name):
    result = _run({"LLM_ENGINE": engine, key_name: ""})
    assert result.returncode != 0
    assert key_name in result.stderr


def test_default_engine_is_gemini_and_succeeds_with_key():
    result = _run({"GEMINI_API_KEY": "g-fake"}, code="import config.settings as s; print(s.LLM_ENGINE)")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "gemini"


def test_groq_engine_succeeds_with_key():
    result = _run({"LLM_ENGINE": "groq", "GROQ_API_KEY": "gsk-fake"})
    assert result.returncode == 0, result.stderr
