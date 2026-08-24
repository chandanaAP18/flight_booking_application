"""
Static reference data for the demo: the five bookable cities, seat
classes, and a deterministic mock flight generator (no external
flight API needed).
"""

import random
from datetime import datetime, timedelta

CITIES = ["Delhi", "Mumbai", "Bengaluru", "Chennai", "Kolkata"]

SEAT_CLASSES = ["Economy", "Business"]
SEAT_CLASS_MULTIPLIER = {"Economy": 1.0, "Business": 2.5}

_AIRLINES = ["IndiGo", "Air India", "Vistara", "SpiceJet", "Akasa Air"]


def normalize_city(name: str | None) -> str | None:
    """Return the official city spelling, accepting any input capitalization."""
    if not isinstance(name, str):
        return None
    cleaned = name.strip()
    return next((city for city in CITIES if city.casefold() == cleaned.casefold()), None)


def is_valid_city(name: str) -> bool:
    return normalize_city(name) is not None


def is_valid_seat_class(name: str) -> bool:
    return name in SEAT_CLASSES


def search_flights(source: str, destination: str, date: str, seat_class: str = "Economy", count: int = 4):
    """
    Deterministically generate `count` mock flight options for a given
    source/destination/date/seat-class so the same query always returns
    the same flights (nice for demos, no external API needed).

    Returns a list of dicts:
      { flight_no, airline, departure, arrival, duration, seat_class,
        price_per_passenger, seats_available }
    """
    if source == destination:
        return []

    if not is_valid_seat_class(seat_class):
        seat_class = "Economy"

    seed_key = f"{source}-{destination}-{date}"
    rng = random.Random(seed_key)

    multiplier = SEAT_CLASS_MULTIPLIER[seat_class]

    flights = []
    for i in range(count):
        airline = rng.choice(_AIRLINES)
        flight_no = f"{airline[:2].upper()}{rng.randint(100, 999)}"
        dep_hour = rng.randint(5, 21)
        dep_minute = rng.choice([0, 15, 30, 45])
        duration_minutes = rng.randint(90, 210)

        dep_dt = datetime(2000, 1, 1, dep_hour, dep_minute)
        arr_dt = dep_dt + timedelta(minutes=duration_minutes)

        base_price = rng.randint(2800, 9500)
        seats_available = rng.randint(1, 9) if seat_class == "Business" else rng.randint(2, 40)

        flights.append(
            {
                "flight_no": flight_no,
                "airline": airline,
                "departure": dep_dt.strftime("%H:%M"),
                "arrival": arr_dt.strftime("%H:%M"),
                "duration": f"{duration_minutes // 60}h {duration_minutes % 60}m",
                "seat_class": seat_class,
                "price_per_passenger": int(base_price * multiplier),
                "seats_available": seats_available,
            }
        )

    flights.sort(key=lambda f: f["price_per_passenger"])
    return flights
