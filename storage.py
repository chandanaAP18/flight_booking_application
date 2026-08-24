"""
Simple persistent storage for confirmed bookings.

Every confirmed booking is appended to a local JSON file (bookings.json,
created next to this file the first time a booking is saved). This is
intentionally simple — a single JSON array on disk — so the whole app
stays easy to read and run without setting up a database.

If you need concurrent multi-user writes or querying at scale, swap this
module for a real database (e.g. SQLite) — save_booking() and
load_bookings() are the only two functions the rest of the app calls,
so that's a self-contained change.
"""

import json
import os
import hashlib
import secrets
from datetime import datetime
from threading import Lock

BOOKINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bookings.json")
USERS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "users.json")

_lock = Lock()  # avoid interleaved writes if multiple requests land at once


def _load_users() -> list:
    if not os.path.exists(USERS_FILE):
        return []
    with open(USERS_FILE, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def create_user(name: str, email: str, password: str) -> tuple[bool, str]:
    """Create a local demo account with a salted password hash, never plaintext."""
    normalized_email = email.strip().lower()
    with _lock:
        users = _load_users()
        if any(user["email"] == normalized_email for user in users):
            return False, "An account with this email already exists."
        salt = secrets.token_hex(16)
        password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 310_000).hex()
        users.append({"name": name.strip(), "email": normalized_email, "salt": salt, "password_hash": password_hash})
        with open(USERS_FILE, "w") as f:
            json.dump(users, f, indent=2)
    return True, "Account created."


def authenticate_user(email: str, password: str) -> dict | None:
    normalized_email = email.strip().lower()
    for user in _load_users():
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), user["salt"].encode(), 310_000).hex()
        if user["email"] == normalized_email and secrets.compare_digest(candidate, user["password_hash"]):
            return {"name": user["name"], "email": user["email"]}
    return None


def load_bookings() -> list:
    """Returns all saved bookings, oldest first. Empty list if none saved yet."""
    if not os.path.exists(BOOKINGS_FILE):
        return []
    with open(BOOKINGS_FILE, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def load_bookings_for_account(account_email: str, status: str | None = None) -> list:
    """Return only bookings belonging to the signed-in account."""
    email = account_email.strip().lower()
    return [
        booking for booking in load_bookings()
        if booking.get("account_email", "").lower() == email
        and (status is None or booking.get("status") == status)
    ]


def save_booking(confirmation: dict) -> dict:
    """
    Appends a confirmed booking to bookings.json and returns the saved
    record (confirmation + a saved_at timestamp).
    """
    record = dict(confirmation)
    record["saved_at"] = datetime.now().isoformat(timespec="seconds")

    with _lock:
        bookings = load_bookings()
        bookings.append(record)
        with open(BOOKINGS_FILE, "w") as f:
            json.dump(bookings, f, indent=2)

    return record


def save_feedback(booking_id: str, account_email: str, rating: int, comment: str) -> bool:
    """Attach feedback to one booking, only when it belongs to the signed-in user."""
    with _lock:
        bookings = load_bookings()
        for booking in bookings:
            if (booking.get("booking_id") == booking_id
                    and booking.get("account_email", "").lower() == account_email.strip().lower()):
                booking["feedback"] = {
                    "rating": rating,
                    "comment": comment.strip(),
                    "submitted_at": datetime.now().isoformat(timespec="seconds"),
                }
                with open(BOOKINGS_FILE, "w") as f:
                    json.dump(bookings, f, indent=2)
                return True
    return False
