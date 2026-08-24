"""
Two agents:

1. IntentAgent   - understands the free-text travel request and extracts
                    ALL details needed for booking: source, destination,
                    travel date, passenger count, seat class preference,
                    primary passenger name, and contact details (email/phone).
                    Anything it cannot confidently resolve is left blank so
                    the UI can ask the user for it directly.
2. BookingAgent  - takes the finalized (user-confirmed) details, searches
                    flights priced for the requested seat class, and
                    completes the booking, producing a full confirmation
                    with the passenger manifest.
"""

import os
import re
import json
import uuid
from datetime import date

from langchain_openai import ChatOpenAI

from data import CITIES, SEAT_CLASSES, normalize_city, is_valid_seat_class, search_flights
from flight_search import LiveFlightSearchError, search_live_flights

MODEL_NAME = os.getenv("GROK_MODEL", "grok-4-fast")
XAI_BASE_URL = "https://api.x.ai/v1"


def _get_llm(temperature: float = 0.0) -> ChatOpenAI:
    return ChatOpenAI(
        model=MODEL_NAME,
        temperature=temperature,
        max_tokens=600,
        base_url=XAI_BASE_URL,
        api_key=os.getenv("GROK_API_KEY") or os.getenv("XAI_API_KEY"),
    )


class IntentAgent:
    """Agent 1: Intent Agent — extracts every booking-relevant detail from free text."""

    def __init__(self):
        self.llm = _get_llm(temperature=0.0)

    def extract(self, user_text: str) -> dict:
        """
        Returns a dict:
        {
            "source": str or None,
            "destination": str or None,
            "date": "YYYY-MM-DD" or None,
            "passengers": int or None,
            "seat_class": "Economy" | "Business" or None,
            "passenger_name": str or None,   # primary traveler's name, if mentioned
            "gender": str or None,           # only when explicitly mentioned
            "contact_email": str or None,
            "contact_phone": str or None,
            "notes": str
        }
        Only values from CITIES / SEAT_CLASSES are considered valid; anything
        else is returned as None so the UI can ask the user to fill it in.
        """
        today = date.today().isoformat()
        prompt = (
            "You extract structured flight-booking details from a user's travel request.\n\n"
            f"The ONLY valid cities are: {', '.join(CITIES)}. "
            "If the user mentions a city that is not in this list, leave that field null.\n\n"
            f"The ONLY valid seat classes are: {', '.join(SEAT_CLASSES)}. "
            "Map anything like 'econ'/'cheap' to Economy and 'biz'/'first class'/'premium' to Business. "
            "If not mentioned, leave null.\n\n"
            f"Today's date is {today}. Resolve relative dates (e.g. 'next Friday', "
            "'tomorrow') into an absolute YYYY-MM-DD date. Accept compact numeric "
            "dates such as 20260831 and natural-language dates such as '13th October', "
            "but always return them as YYYY-MM-DD.\n\n"
            "Also extract, if explicitly mentioned: the primary passenger's full name, "
            "gender, a contact email address, and a contact phone number. Never infer "
            "gender from a person's name. Leave any of these null if not mentioned.\n\n"
            f"User request: \"{user_text}\"\n\n"
            "Respond with ONLY a valid JSON object (no markdown fences, no extra "
            "text) in exactly this shape:\n"
            "{\n"
            '  "source": "<one of the valid cities, or null>",\n'
            '  "destination": "<one of the valid cities, or null>",\n'
            '  "date": "<YYYY-MM-DD, or null>",\n'
            '  "departure_time": "<HH:MM in 24-hour time, or null>",\n'
            '  "passengers": <integer, or null>,\n'
            '  "seat_class": "<Economy or Business, or null>",\n'
            '  "passenger_name": "<full name, or null>",\n'
            '  "gender": "<Female, Male, Non-binary, Prefer not to say, or null>",\n'
            '  "contact_email": "<email, or null>",\n'
            '  "contact_phone": "<phone number, or null>",\n'
            '  "notes": "<short note on anything unclear or unresolved, or empty string>"\n'
            "}\n"
        )
        try:
            response = self.llm.invoke(prompt)
            data = self._parse_json(response.content.strip())
        except Exception:
            # The booking form must remain usable when an API key, network, or model
            # response is unavailable. Extract the unambiguous basics locally.
            data = self._fallback_extract(user_text)

        data["source"] = normalize_city(data.get("source"))
        data["destination"] = normalize_city(data.get("destination"))
        route = self._route_from_text(user_text)
        if route[0]:
            data["source"] = route[0]
        if route[1]:
            data["destination"] = route[1]
        data["date"] = self._normalize_date(data.get("date"))
        data["departure_time"] = self._normalize_time(data.get("departure_time"))
        data["passenger_name"] = self._clean_passenger_name(data.get("passenger_name"))
        if data.get("seat_class") and not is_valid_seat_class(data["seat_class"]):
            data["seat_class"] = None
        if not data.get("passengers") or int(data.get("passengers") or 0) < 1:
            data["passengers"] = None
        else:
            data["passengers"] = int(data["passengers"])
        data["unsupported_locations"] = self._find_unsupported_locations(user_text)

        return data

    @staticmethod
    def _normalize_time(value: str | None) -> str | None:
        if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            return None
        return value

    @staticmethod
    def _time_from_text(text: str) -> str | None:
        """Parse 24-hour and common 12-hour times from a travel request."""
        match = re.search(r"\b(\d{1,2})(?::([0-5]\d))?\s*(am|pm)\b", text, re.IGNORECASE)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(2) or 0)
            meridiem = match.group(3).lower()
            if hour < 1 or hour > 12:
                return None
            if meridiem == "pm" and hour != 12:
                hour += 12
            if meridiem == "am" and hour == 12:
                hour = 0
            return f"{hour:02d}:{minute:02d}"

        match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
        return f"{int(match.group(1)):02d}:{match.group(2)}" if match else None

    @staticmethod
    def _clean_passenger_name(value: str | None) -> str | None:
        """Keep the name and discard booking instructions accidentally captured after it."""
        if not isinstance(value, str):
            return None
        cleaned = re.split(
            r"\s+(?:book|reserve|want|need|please|fly)\b",
            value.strip(), maxsplit=1, flags=re.IGNORECASE,
        )[0].strip(" ,.;:")
        return cleaned or None

    @staticmethod
    def _normalize_date(value: str | None) -> str | None:
        """Accept ISO, compact, and common written dates as an ISO date."""
        if not isinstance(value, str):
            return None
        if re.fullmatch(r"20\d{2}(?:-?\d{2}){2}", value):
            try:
                return date.fromisoformat(value).isoformat()
            except ValueError:
                return None
        return IntentAgent._written_date(value)

    @staticmethod
    def _written_date(value: str) -> str | None:
        """Parse dates such as '13th October' or 'October 13, 2027'."""
        months = {
            "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
            "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
            "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
            "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
        }
        month_names = "|".join(months)
        date_patterns = (
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({month_names})(?:,?\s+(20\d{{2}}))?\b",
            rf"\b({month_names})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(20\d{{2}}))?\b",
        )
        for pattern in date_patterns:
            match = re.search(pattern, value, re.IGNORECASE)
            if match:
                if match.group(1).isdigit():
                    day, month_name, explicit_year = match.group(1), match.group(2), match.group(3)
                else:
                    month_name, day, explicit_year = match.group(1), match.group(2), match.group(3)
                year = int(explicit_year) if explicit_year else date.today().year
                try:
                    parsed = date(year, months[month_name.lower()], int(day))
                except ValueError:
                    return None
                if not explicit_year and parsed < date.today():
                    parsed = date(year + 1, parsed.month, parsed.day)
                return parsed.isoformat()

        matches = re.finditer(
            r"\b(?:(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)|"
            r"([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?)(?:,?\s+(20\d{2}))?\b",
            value,
            re.IGNORECASE,
        )
        for match in matches:
            day = int(match.group(1) or match.group(4))
            month = months.get((match.group(2) or match.group(3)).lower())
            if not month:
                continue
            explicit_year = match.group(5)
            year = int(explicit_year) if explicit_year else date.today().year
            try:
                parsed = date(year, month, day)
            except ValueError:
                return None
            if not explicit_year and parsed < date.today():
                parsed = date(year + 1, month, day)
            return parsed.isoformat()
        return None

    @staticmethod
    def _date_from_text(text: str) -> str | None:
        numeric = re.search(r"\b(20\d{2}(?:-?\d{2}){2})\b", text)
        return IntentAgent._normalize_date(numeric.group(1)) if numeric else IntentAgent._written_date(text)

    @staticmethod
    def _find_unsupported_locations(user_text: str) -> list[str]:
        """Find locations used in a from/to request that are outside this demo's routes."""
        candidates = re.findall(
            r"\b(?:from|to)\s+([A-Za-z][A-Za-z .'-]*?)(?=\s+(?:to|on|for|in|with)\b|[,.;]|$)",
            user_text,
            re.IGNORECASE,
        )
        unsupported = []
        for candidate in candidates:
            city = candidate.strip()
            if city and city.lower() not in {valid.lower() for valid in CITIES} and city not in unsupported:
                unsupported.append(city)
        return unsupported

    @staticmethod
    def _route_from_text(user_text: str) -> tuple[str | None, str | None]:
        """Resolve an explicitly stated from/to route without relying on model order."""
        city_pattern = "|".join(re.escape(city) for city in CITIES)
        match = re.search(
            rf"\bfrom\s+({city_pattern})\b.*?\bto\s+({city_pattern})\b",
            user_text, re.IGNORECASE,
        )
        if not match:
            return None, None
        return normalize_city(match.group(1)), normalize_city(match.group(2))

    @staticmethod
    def _fallback_extract(user_text: str) -> dict:
        """Best-effort local extraction used only when the AI provider cannot respond."""
        text = user_text.strip()
        lower = text.lower()
        found_cities = []
        for match in re.finditer(rf"\b({ '|'.join(re.escape(city) for city in CITIES)})\b", text, re.I):
            city = normalize_city(match.group(1))
            if city and city not in found_cities:
                found_cities.append(city)
        email = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)
        phone = re.search(r"(?<!\d)(?:\+91[ -]?)?\d{10}(?!\d)", text)
        pax = re.search(r"\b(\d+)\s*(?:passengers?|people|travellers?|members?|adults?|guests?)\b", lower)
        name = re.search(
            r"(?:my name is|name is)\s+([A-Za-z][A-Za-z .'-]{1,60}?)(?=,|\.|\s+(?:email|phone|from|book|reserve|want|need|please|fly)\b|$)",
            text, re.I,
        )
        gender_match = re.search(r"(?:gender|i am|identify as)\s*(?:is|:)?\s*(female|male|non-binary)\b", text, re.I)
        return {
            "source": IntentAgent._route_from_text(text)[0] or (found_cities[0] if found_cities else None),
            "destination": IntentAgent._route_from_text(text)[1] or (found_cities[1] if len(found_cities) > 1 else None),
            "date": IntentAgent._date_from_text(text),
            "departure_time": IntentAgent._time_from_text(text),
            "passengers": int(pax.group(1)) if pax else None,
            "seat_class": "Business" if "business" in lower or "biz" in lower else ("Economy" if "economy" in lower else None),
            "passenger_name": IntentAgent._clean_passenger_name(name.group(1)) if name else None,
            "gender": gender_match.group(1).title() if gender_match else None,
            "contact_email": email.group(0) if email else None,
            "contact_phone": phone.group(0) if phone else None,
            "notes": "AI service was unavailable; basic details were filled locally.",
        }

    @staticmethod
    def _parse_json(raw: str) -> dict:
        cleaned = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if not match:
                return {
                    "source": None, "destination": None, "date": None, "passengers": None,
                    "seat_class": None, "passenger_name": None, "gender": None, "contact_email": None,
                    "contact_phone": None, "notes": "Could not parse request.",
                }
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                data = {}
        for key in ("source", "destination", "date", "departure_time", "passengers", "seat_class",
                "passenger_name", "gender", "contact_email", "contact_phone", "notes"):
            data.setdefault(key, None)
        return data


class BookingAgent:
    """Agent 2: Booking Agent — searches flights and completes the booking."""

    @staticmethod
    def search(source: str, destination: str, travel_date: str, seat_class: str = "Economy",
               passengers: int = 1, preferred_departure_time: str | None = None):
        """Search live inventory first, with predefined flights as automatic fallback."""
        try:
            return search_live_flights(source, destination, travel_date, seat_class,
                                       passengers, preferred_departure_time)
        except LiveFlightSearchError:
            return search_flights(source, destination, travel_date, seat_class)

    @staticmethod
    def confirm_booking(booking_details: dict, flight: dict) -> dict:
        """
        Finalizes the booking and returns a confirmation record.

        booking_details = {
            "source", "destination", "date", "passengers",
            "seat_class", "passenger_names": [str, ...],
            "contact_email", "contact_phone"
        }
        """
        booking_id = f"BK{uuid.uuid4().hex[:8].upper()}"
        pnr = uuid.uuid4().hex[:6].upper()
        total_price = flight["price_per_passenger"] * booking_details["passengers"]

        return {
            "booking_id": booking_id,
            "pnr": pnr,
            "source": booking_details["source"],
            "destination": booking_details["destination"],
            "date": booking_details["date"],
            "passengers": booking_details["passengers"],
            "passenger_names": booking_details["passenger_names"],
            "seat_class": booking_details["seat_class"],
            "passenger_details": booking_details.get("passenger_details", []),
            "account_email": booking_details["account_email"],
            "contact_email": booking_details["contact_email"],
            "contact_phone": booking_details["contact_phone"],
            "flight_no": flight["flight_no"],
            "airline": flight["airline"],
            "departure": flight["departure"],
            "arrival": flight["arrival"],
            "duration": flight["duration"],
            "price_per_passenger": flight["price_per_passenger"],
            "total_price": total_price,
            "status": "CONFIRMED",
        }
