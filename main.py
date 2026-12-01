"""
WhatsApp Business AI Bot — entrypoint.

Local development:   python main.py            (Flask dev server on $PORT, default 8080)
Production / Docker: gunicorn --workers 1 --threads 8 --bind :$PORT "main:create_app()"
"""

import logging
import os
import sys

from dotenv import load_dotenv

load_dotenv()

_log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, _log_level, logging.INFO),
    format="[%(levelname)s] %(name)s: %(message)s",
)

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import create_app  # noqa: E402
from config.settings import PORT  # noqa: E402

__all__ = ["create_app"]


if __name__ == "__main__":
    logging.info("WhatsApp Business AI Bot starting...")
    create_app().run(host="0.0.0.0", port=PORT)
