"""Deliver queued emails and process due 14-day reminders once (for cron / Task Scheduler).

    python scripts/process_notifications.py

Safe to run alongside the API's own worker: rows are leased atomically. Prints counts only.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.api.database import SessionLocal  # noqa: E402
from src.api.services.worker import run_once  # noqa: E402

if __name__ == "__main__":
    print(json.dumps(run_once(SessionLocal), default=str))
