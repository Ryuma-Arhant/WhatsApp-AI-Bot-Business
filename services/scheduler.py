"""Background thread that sends the owner a status report every N hours."""

import logging
import threading

from database.dedupe_repo import prune_processed
from handlers.command_handler import build_status_text
from services.messenger import notify_owner


def send_status_report(client) -> bool:
    return notify_owner(client, "⏰ *Scheduled report*\n\n" + build_status_text())


def start_status_scheduler(client, interval_hours: float) -> threading.Event | None:
    """
    Starts the report loop and returns an Event that stops it when set.
    Returns None (and starts nothing) when interval_hours <= 0.
    """
    if interval_hours <= 0:
        logging.info("Scheduled status reports disabled")
        return None

    stop = threading.Event()

    def _loop():
        while not stop.wait(interval_hours * 3600):
            try:
                send_status_report(client)
                prune_processed()
            except Exception:
                logging.exception("Scheduled status report failed")

    threading.Thread(target=_loop, name="status-scheduler", daemon=True).start()
    logging.info("Status report every %g hours", interval_hours)
    return stop
