"""Live flight-search tool used by ``BookingAgent``."""

import os
from datetime import datetime

import requests


class LiveFlightSearchError(RuntimeError):
    """Raised when live inventory cannot be retrieved or normalized."""


# The existing UI intentionally offers these cities only. The API needs IATA codes.
CITY_IATA_CODES = {
    "Delhi": "DEL", "Mumbai": "BOM", "Bengaluru": "BLR",
    "Chennai": "MAA", "Kolkata": "CCU",
}

DEFAULT_AMADEUS_BASE_URL = "https://test.api.amadeus.com"


def search_live_flights(source: str, destination: str, travel_date: str,
                        seat_class: str, passengers: int = 1,
                        preferred_departure_time: str | None = None) -> list[dict]:
    """Fetch and normalize Amadeus offers into the existing flight-card shape."""
    client_id = os.getenv("AMADEUS_CLIENT_ID")
    client_secret = os.getenv("AMADEUS_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise LiveFlightSearchError("Amadeus credentials are not configured.")
    base_url = os.getenv("AMADEUS_BASE_URL", DEFAULT_AMADEUS_BASE_URL).rstrip("/")

    try:
        token_response = requests.post(
            f"{base_url}/v1/security/oauth2/token",
            data={"grant_type": "client_credentials", "client_id": client_id,
                  "client_secret": client_secret},
            timeout=10,
        )
        token_response.raise_for_status()
        access_token = token_response.json()["access_token"]
        response = requests.get(
            f"{base_url}/v2/shopping/flight-offers",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "originLocationCode": CITY_IATA_CODES[source],
                "destinationLocationCode": CITY_IATA_CODES[destination],
                "departureDate": travel_date, "adults": passengers,
                "travelClass": "BUSINESS" if seat_class == "Business" else "ECONOMY",
                "currencyCode": "INR", "max": 10,
            },
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except (KeyError, ValueError, requests.RequestException) as exc:
        raise LiveFlightSearchError("Live flight search is unavailable.") from exc

    carriers = (payload.get("dictionaries") or {}).get("carriers") or {}
    flights = [_normalize_offer(offer, carriers, seat_class, passengers)
               for offer in payload.get("data", [])]
    flights = [flight for flight in flights if flight]
    if not flights:
        raise LiveFlightSearchError("Live flight search returned no usable offers.")
    if preferred_departure_time:
        flights.sort(key=lambda item: _time_distance(item["departure"], preferred_departure_time))
    else:
        flights.sort(key=lambda item: item["price_per_passenger"])
    return flights


def _normalize_offer(offer: dict, carriers: dict, requested_class: str,
                     passengers: int) -> dict | None:
    try:
        itinerary = offer["itineraries"][0]
        segments = itinerary["segments"]
        first_segment, last_segment = segments[0], segments[-1]
        carrier_code = first_segment["carrierCode"]
        fare_details = ((offer.get("travelerPricings") or [{}])[0]
                        .get("fareDetailsBySegment") or [{}])[0]
        return {
            "flight_no": f"{carrier_code}{first_segment['number']}",
            "airline": carriers.get(carrier_code, carrier_code),
            "departure": _clock(first_segment["departure"]["at"]),
            "arrival": _clock(last_segment["arrival"]["at"]),
            "duration": _duration(itinerary.get("duration", "")),
            "seat_class": {"ECONOMY": "Economy", "BUSINESS": "Business"}.get(
                fare_details.get("cabin"), requested_class),
            # ``grandTotal`` covers every requested traveler; downstream booking
            # code expects a per-passenger price and calculates the total itself.
            "price_per_passenger": int(round(float(offer["price"]["grandTotal"]) / passengers)),
            "seats_available": max(1, int(offer.get("numberOfBookableSeats", 1))),
        }
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def _clock(value: str) -> str:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%H:%M")


def _duration(value: str) -> str:
    """Turn an API duration such as PT2H15M into the app's display format."""
    hours = int(value.split("PT", 1)[1].split("H", 1)[0]) if "H" in value else 0
    minutes = int(value.split("H", 1)[-1].split("M", 1)[0].replace("PT", "")) if "M" in value else 0
    return f"{hours}h {minutes}m"


def _time_distance(actual: str, preferred: str) -> int:
    actual_minutes = int(actual[:2]) * 60 + int(actual[3:])
    preferred_minutes = int(preferred[:2]) * 60 + int(preferred[3:])
    return abs(actual_minutes - preferred_minutes)
