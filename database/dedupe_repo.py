from database.db import get_db


def claim_message(message_id: str) -> bool:
    """
    Records a WhatsApp message ID. Returns True the first time an ID is seen
    and False on every later call, so a redelivered webhook is processed once.
    """
    if not message_id:
        return True
    db = get_db()
    cursor = db.execute(
        "INSERT OR IGNORE INTO processed_messages (message_id) VALUES (?)",
        (message_id,),
    )
    db.commit()
    return cursor.rowcount == 1


def prune_processed(days: int = 7) -> int:
    """Deletes IDs older than `days` — Meta stops redelivering long before that."""
    db = get_db()
    cursor = db.execute(
        "DELETE FROM processed_messages WHERE created_at < datetime('now', ?)",
        (f"-{int(days)} days",),
    )
    db.commit()
    return cursor.rowcount
