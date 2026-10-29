#!/usr/bin/env python3
import os
import sys
import time

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from app.db.session import engine


def wait_for_db(max_retries: int = 15, delay: float = 2.0, target_engine=None) -> bool:
    print("Waiting for database connection...")
    active_engine = target_engine or engine
    for attempt in range(1, max_retries + 1):
        try:
            with active_engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
            print(f"  [OK] Database connected on attempt {attempt}.")
            return True
        except Exception as exc:
            print(f"  [WAIT] Attempt {attempt}/{max_retries}: {exc}")
            if attempt < max_retries:
                time.sleep(delay)
    return False


if __name__ == "__main__":
    if not wait_for_db():
        print("Database failed to become ready in time.")
        sys.exit(1)
    print("All required dependencies ready.")
