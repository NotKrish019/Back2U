"""Runs the durable jobs periodically: deliver queued emails, process due reminders.

The *state* lives in the database (email_outbox, report_reminders), so this loop can stop, crash
or restart at any time without losing work: the next run picks up whatever is due. Rows are
leased atomically, so several API processes (or the cron script) may run it at once safely.
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time

from src.api.config import settings

log = logging.getLogger("back2u.worker")
_started = False


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def run_once(session_factory, now=None) -> dict:
    from src.api.services import mailer, reminders
    out = {"reminders": reminders.process_due(session_factory, now=now, worker_id=worker_id())}
    out["emails"] = mailer.deliver_due(session_factory, now=now, worker_id=worker_id())
    return out


def start_background(session_factory) -> None:
    global _started
    if _started or not settings.NOTIFICATIONS_WORKER:
        return
    _started = True

    def loop():
        from src.api.services import mailer, reminders
        last_reminders = 0.0
        while True:
            try:
                if time.monotonic() - last_reminders >= settings.REMINDER_POLL_SECONDS:
                    reminders.process_due(session_factory, worker_id=worker_id())
                    last_reminders = time.monotonic()
                mailer.deliver_due(session_factory, worker_id=worker_id())
            except Exception as e:  # keep running; state is in the database
                log.warning("notification worker pass failed: %s", type(e).__name__)
            time.sleep(max(5, settings.OUTBOX_POLL_SECONDS))

    threading.Thread(target=loop, name="back2u-notifications", daemon=True).start()
