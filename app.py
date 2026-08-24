"""
Interactive Streamlit UI for the flight booking demo, styled
to feel like a real flight-booking app:

  Landing page -> Booking form (real form fields, with an optional
  "smart fill" assistance) -> Flight results
  (cards) -> Review -> Confirmation (boarding-pass style)

Data storage: every CONFIRMED booking is saved to bookings.json (a JSON
file created next to this app, via storage.py). Everything before
confirmation (form inputs, extracted intent, selected flight) lives only
in Streamlit's st.session_state and is not saved anywhere. Use the
"View saved bookings" link on the landing page to see everything stored
in bookings.json.

Run with:
    streamlit run app.py
"""

import re
import streamlit as st
from datetime import date, datetime, timedelta, time
from dotenv import load_dotenv

from data import CITIES, SEAT_CLASSES
from agents import IntentAgent, BookingAgent
import storage

load_dotenv()

st.set_page_config(page_title="Flight Booking Assistant", page_icon="✈️", layout="centered")

intent_agent = IntentAgent()
booking_agent = BookingAgent()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    .hero {
        background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 60%, #db2777 100%);
        border-radius: 18px;
        padding: 48px 40px;
        color: white;
        margin-bottom: 28px;
    }
    .hero h1 { font-size: 2.4rem; margin-bottom: 6px; }
    .hero p { font-size: 1.05rem; opacity: 0.92; margin: 0; }
    .pill {
        display: inline-block;
        background: rgba(255,255,255,0.18);
        border-radius: 999px;
        padding: 4px 14px;
        font-size: 0.85rem;
        margin-right: 8px;
        margin-top: 14px;
    }
    .flight-card {
        border: 1px solid #e5e7eb;
        border-radius: 14px;
        padding: 18px 20px;
        margin-bottom: 12px;
        background: white;
    }
    .flight-card.selected {
        border: 2px solid #4f46e5;
        background: #f5f3ff;
    }
    .boarding-pass {
        border: 2px dashed #4f46e5;
        border-radius: 16px;
        padding: 28px;
        background: #f8f7ff;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def reset():
    for key in list(st.session_state.keys()):
        if (key.startswith("form_") or key.startswith("pax_name_")
                or key.startswith("pax_dob_") or key.startswith("pax_gender_")
                or key.startswith("pax_id_type_") or key.startswith("pax_id_last4_")) or key in (
            "stage", "intent", "flights", "selected_flight", "confirmation", "smart_text",
        ):
            st.session_state.pop(key, None)
    st.session_state.stage = "landing"


if "stage" not in st.session_state:
    reset()


def init_form_defaults():
    defaults = {
        "form_source": CITIES[0],
        "form_destination": CITIES[1],
        "form_date": date.today() + timedelta(days=7),
        "form_departure_time": None,
        "form_passengers": 1,
        "form_seat_class": SEAT_CLASSES[0],
        "form_email": "",
        "form_contact_email": "",
        "form_phone": "",
    }
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def swap_route():
    """Swap before the selectboxes render, which is required by Streamlit."""
    st.session_state.form_source, st.session_state.form_destination = (
        st.session_state.form_destination, st.session_state.form_source,
    )


def go_to_dashboard():
    st.session_state.stage = "my_bookings"
    st.session_state.booking_filter = "all"


def go_to_account():
    st.session_state.stage = "account"


def go_back():
    previous_stages = {
        "account": "landing",
        "browse_flights": "landing",
        "request": "landing",
        "form": "request",
        "booking_mode": "form",
        "select_flight": "form",
        "agent_flight": "booking_mode",
        "review_booking": "select_flight",
        "payment": "review_booking",
        "confirmed": "landing",
        "my_bookings": "landing",
    }
    st.session_state.stage = previous_stages.get(st.session_state.stage, "landing")


def restore_form_from_intent():
    """Restore editable form fields when the user returns from flight selection."""
    intent = st.session_state.get("intent")
    if not intent:
        return
    st.session_state.form_source = intent["source"]
    st.session_state.form_destination = intent["destination"]
    st.session_state.form_date = date.fromisoformat(intent["date"])
    st.session_state.form_passengers = intent["passengers"]
    st.session_state.form_seat_class = intent["seat_class"]
    st.session_state.form_contact_email = intent["contact_email"]
    st.session_state.form_phone = intent["contact_phone"]
    departure_time = intent.get("departure_time")
    st.session_state.form_departure_time = (
        time.fromisoformat(departure_time) if departure_time else None
    )
    for index, detail in enumerate(intent.get("passenger_details", [])):
        st.session_state[f"pax_name_{index}"] = detail["name"]
        st.session_state[f"pax_dob_{index}"] = date.fromisoformat(detail["date_of_birth"])
        st.session_state[f"pax_gender_{index}"] = detail["gender"]
        st.session_state[f"pax_id_type_{index}"] = detail["id_type"]
        st.session_state[f"pax_id_last4_{index}"] = detail["id_last4"]


def go_to_browse_flights():
    st.session_state.stage = "browse_flights"


def sign_out():
    st.session_state.pop("user", None)
    reset()


def start_booking():
    if st.session_state.get("user"):
        init_form_defaults()
        st.session_state.form_email = st.session_state.user["email"]
        st.session_state.form_contact_email = st.session_state.user["email"]
        st.session_state.stage = "request"
    else:
        st.session_state.stage = "account"
        st.session_state.auth_notice = "Please sign in or create an account before booking."


def show_confirmed_bookings():
    st.session_state.stage = "my_bookings"
    st.session_state.booking_filter = "CONFIRMED"


def show_requested_bookings():
    st.session_state.stage = "my_bookings"
    st.session_state.booking_filter = "REQUESTED"


def flight_rating(flight: dict) -> float:
    """Give every result a stable demo rating when live inventory has none."""
    return float(flight.get("rating", 4.0 + (sum(ord(char) for char in flight["flight_no"]) % 10) / 10))


def render_nav():
    left, account_col, menu_col = st.columns([4, 1, 1])
    with left:
        st.markdown("### SkyRoute")
    with account_col:
        if st.session_state.get("user"):
            st.button("👤 Account", key="nav_account", on_click=go_to_account, use_container_width=True)
        else:
            st.button("Sign in", key="nav_account", on_click=go_to_account, use_container_width=True)
    with menu_col:
        with st.popover("☰", use_container_width=True):
            st.caption("Navigation")
            if st.session_state.get("user"):
                st.button("👤 My account", key="menu_account", on_click=go_to_account, use_container_width=True)
            else:
                st.button("Sign in", key="menu_sign_in", on_click=go_to_account, use_container_width=True)
                st.button("Create account", key="menu_create_account", on_click=go_to_account, use_container_width=True)
            st.button("🔎 Browse flights", key="menu_browse_flights", on_click=go_to_browse_flights, use_container_width=True)
            st.button("✈️ New booking", key="menu_new_booking", on_click=start_booking, use_container_width=True)
            st.button("📋 My bookings", key="menu_bookings", on_click=go_to_dashboard, use_container_width=True)
            st.button("✅ Confirmed trips", key="menu_confirmed", on_click=show_confirmed_bookings, use_container_width=True)
            st.button("⌛ Requests to confirm", key="menu_requested", on_click=show_requested_bookings, use_container_width=True)
            if st.session_state.get("user"):
                st.divider()
                st.button("Log out", key="menu_logout", on_click=sign_out, use_container_width=True)
    st.divider()


render_nav()

if st.session_state.stage != "landing":
    st.button("← Back", key="back_page", on_click=go_back)

if st.session_state.stage not in ("landing", "account", "browse_flights") and not st.session_state.get("user"):
    st.session_state.stage = "account"
    st.session_state.auth_notice = "Please sign in or create an account before accessing bookings."
    st.rerun()


# ---------------------------------------------------------------------------
# STAGE: landing
# ---------------------------------------------------------------------------
if st.session_state.stage == "landing":
    if st.session_state.get("flash_message"):
        st.success(st.session_state.pop("flash_message"))
    st.markdown(
        """
        <div class="hero">
            <h1>✈️ Flight Booking Assistant</h1>
            <p>Plan, compare, and reserve your next journey in one place.</p>
            <span class="pill">🏙️ 5 cities</span>
            <span class="pill">💺 Economy & Business</span>
            <span class="pill">✅ Modify anytime before confirming</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("**1. Tell us your trip**")
        st.caption("Fill a quick form, or describe your trip in your own words.")
    with col2:
        st.markdown("**2. Compare flights**")
        st.caption("See real-looking flight cards priced for your seat class.")
    with col3:
        st.markdown("**3. Confirm & get your ticket**")
        st.caption("Review everything, edit anything, then confirm.")

    st.write("")
    lc1, lc2, lc3 = st.columns([1, 2, 1])
    with lc1:
        if st.button("Start booking →", type="primary"):
            start_booking()
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: browse_flights
# ---------------------------------------------------------------------------
elif st.session_state.stage == "browse_flights":
    st.subheader("Browse flights")
    st.caption("Explore available flights first, then start a booking when you find the right one.")
    browse_defaults = {
        "browse_source": CITIES[0],
        "browse_destination": CITIES[1],
        "browse_date": date.today() + timedelta(days=7),
        "browse_seat_class": SEAT_CLASSES[0],
        "browse_time": None,
        "browse_query": "",
        "browse_max_price": 20000,
        "browse_min_rating": 0.0,
    }
    for key, value in browse_defaults.items():
        st.session_state.setdefault(key, value)

    with st.form("browse_filters_form"):
        b1, b2, b3 = st.columns(3)
        with b1:
            st.selectbox("From", CITIES, key="browse_source")
        with b2:
            st.selectbox("To", CITIES, key="browse_destination")
        with b3:
            st.date_input("Departure date", min_value=date.today(), key="browse_date")
        b4, b5, b6 = st.columns(3)
        with b4:
            st.radio("Seat class", SEAT_CLASSES, horizontal=True, key="browse_seat_class")
        with b5:
            st.time_input("Preferred departure time", value=None, key="browse_time")
        with b6:
            st.number_input("Maximum price per passenger", min_value=1000, max_value=100000,
                            step=500, key="browse_max_price")
        b7, b8 = st.columns(2)
        with b7:
            st.slider("Minimum rating", min_value=0.0, max_value=5.0, step=0.1, key="browse_min_rating")
        with b8:
            st.text_input("Search airline, flight number, or time", key="browse_query")
        browse_submitted = st.form_submit_button("Apply filters", type="primary")

    if browse_submitted or "browse_results" not in st.session_state:
        if st.session_state.browse_source == st.session_state.browse_destination:
            st.warning("From and To must be different.")
            st.session_state.browse_results = []
        else:
            with st.spinner("Loading flights..."):
                st.session_state.browse_results = booking_agent.search(
                    st.session_state.browse_source, st.session_state.browse_destination,
                    st.session_state.browse_date.isoformat(), st.session_state.browse_seat_class,
                    preferred_departure_time=(st.session_state.browse_time.strftime("%H:%M")
                                               if st.session_state.browse_time else None),
                )

    results = [
        flight for flight in st.session_state.get("browse_results", [])
        if flight["price_per_passenger"] <= st.session_state.browse_max_price
        and flight_rating(flight) >= st.session_state.browse_min_rating
        and (not st.session_state.browse_query.strip().casefold()
             or st.session_state.browse_query.strip().casefold() in " ".join(
                 str(flight.get(field, "")) for field in ("flight_no", "airline", "departure", "arrival")
             ).casefold())
    ]
    st.markdown(f"##### {len(results)} flight(s) found")
    if not results:
        st.info("No flights match these filters. Adjust the filters and try again.")
    for flight in results:
        with st.container(border=True):
            left, middle = st.columns([3, 2])
            with left:
                st.markdown(f"**{flight['airline']}** · {flight['flight_no']}")
                st.caption(f"{flight['departure']} → {flight['arrival']} · {flight['duration']} · ⭐ {flight_rating(flight):.1f}/5")
            with middle:
                st.markdown(f"**₹{flight['price_per_passenger']}** / passenger")
                st.caption(f"{flight['seats_available']} seats available · {flight['seat_class']}")
            with st.expander("Flight details"):
                st.table({
                    "Detail": ["Flight", "Airline", "Departure", "Arrival", "Duration", "Rating", "Seats", "Cabin", "Price per passenger"],
                    "Value": [flight["flight_no"], flight["airline"], flight["departure"], flight["arrival"],
                              flight["duration"], f"{flight_rating(flight):.1f}/5", flight["seats_available"],
                              flight["seat_class"], f"₹{flight['price_per_passenger']}"],
                })

# ---------------------------------------------------------------------------
# STAGE: account
# ---------------------------------------------------------------------------
elif st.session_state.stage == "account":
    st.subheader("Your SkyRoute account")
    if st.session_state.get("auth_notice"):
        st.info(st.session_state.pop("auth_notice"))
    if st.session_state.get("user"):
        st.success(f"Signed in as {st.session_state.user['name']} ({st.session_state.user['email']})")
        if st.button("Sign out"):
            sign_out()
            st.rerun()
    sign_in, create = st.tabs(["Sign in", "Create account"])
    with sign_in:
        with st.form("sign_in_form"):
            login_email = st.text_input("Email", key="login_email")
            login_password = st.text_input("Password", type="password", key="login_password")
            sign_in_submitted = st.form_submit_button("Sign in to SkyRoute", type="primary")
        if sign_in_submitted:
            user = storage.authenticate_user(login_email, login_password)
            if user:
                st.session_state.user = user
                st.session_state.form_email = user["email"]
                st.session_state.flash_message = f"Welcome back, {user['name']}. Your trips are available in the ☰ menu."
                st.session_state.stage = "landing"
                st.rerun()
            else:
                st.error("Email or password is incorrect.")
    with create:
        with st.form("create_account_form"):
            account_name = st.text_input("Full name", key="account_name")
            account_email = st.text_input("Email address", key="account_email")
            account_password = st.text_input("Create password (8+ characters)", type="password", key="account_password")
            create_submitted = st.form_submit_button("Create secure account", type="primary")
        if create_submitted:
            validation_errors = []
            if not account_name.strip():
                validation_errors.append("Enter your full name.")
            if not EMAIL_RE.fullmatch(account_email.strip()):
                validation_errors.append("Enter a valid email address, for example name@example.com.")
            if len(account_password) < 8:
                validation_errors.append("Your password must contain at least 8 characters.")
            if validation_errors:
                for error in validation_errors:
                    st.error(error)
            else:
                created, message = storage.create_user(account_name, account_email, account_password)
                if created:
                    st.session_state.user = {"name": account_name.strip(), "email": account_email.strip().lower()}
                    st.session_state.form_email = st.session_state.user["email"]
                    st.session_state.flash_message = "Account created successfully. You are now signed in."
                    st.session_state.stage = "landing"
                    st.rerun()
                else:
                    st.error(message)
    if st.button("← Back to home"):
        st.session_state.stage = "landing"
        st.rerun()

# ---------------------------------------------------------------------------
# STAGE: request (Intent Agent primary input)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "request":
    st.subheader("Tell us about your trip")
    st.caption("Describe your flight in your own words. The Intent Agent will extract the booking details for you.")
    with st.form("intent_request_form"):
        request_text = st.text_area(
            "Trip request",
            placeholder=("Example: My name is Rahul Sharma. Book me a Business class flight "
                         "from Delhi to Mumbai on 10 September 2026 at 6 PM for 2 passengers. "
                         "My email is rahul@example.com and phone is 9876543210."),
            height=150,
        )
        request_submitted = st.form_submit_button("Ask Intent Agent to fill details", type="primary")
    if request_submitted:
        if not request_text.strip():
            st.warning("Please describe your trip first.")
        else:
            with st.spinner("Intent Agent is understanding your request..."):
                extracted = intent_agent.extract(request_text.strip())
            st.session_state.smart_text = request_text.strip()
            if extracted.get("source"):
                st.session_state.form_source = extracted["source"]
            if extracted.get("destination"):
                st.session_state.form_destination = extracted["destination"]
            if extracted.get("date"):
                try:
                    st.session_state.form_date = date.fromisoformat(extracted["date"])
                except ValueError:
                    pass
            if extracted.get("departure_time"):
                try:
                    st.session_state.form_departure_time = time.fromisoformat(extracted["departure_time"])
                except ValueError:
                    pass
            if extracted.get("passengers"):
                st.session_state.form_passengers = extracted["passengers"]
            if extracted.get("seat_class"):
                st.session_state.form_seat_class = extracted["seat_class"]
            if extracted.get("passenger_name"):
                st.session_state.pax_name_0 = extracted["passenger_name"]
            if extracted.get("contact_email"):
                st.session_state.form_contact_email = extracted["contact_email"]
            if extracted.get("contact_phone"):
                st.session_state.form_phone = extracted["contact_phone"]
            if extracted.get("unsupported_locations"):
                locations = ", ".join(f'“{location}”' for location in extracted["unsupported_locations"])
                st.session_state.autofill_error = (
                    f"We do not currently offer flights from/to {locations}. "
                    f"Please choose from: {', '.join(CITIES)}."
                )
            st.session_state.quick_fill_applied = True
            st.session_state.stage = "form"
            st.rerun()
    if st.button("Use structured form instead"):
        init_form_defaults()
        st.session_state.stage = "form"
        st.rerun()

# ---------------------------------------------------------------------------
# STAGE: form (review extracted details and complete missing information)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "form":
    init_form_defaults()
    # A booking always belongs to the authenticated account, not an arbitrary email entered in the form.
    st.session_state.form_email = st.session_state.user["email"]
    st.subheader("Book your flight")
    if st.session_state.get("autofill_error"):
        st.error(st.session_state.pop("autofill_error"))

    with st.expander("✨ Quick fill from your trip description"):
        smart_text = st.text_area(
            "e.g. Book a Business class flight from Delhi to Mumbai on 2026-09-10 for 2 "
            "passengers. My name is Rahul Sharma, email rahul@example.com, phone 9876543210.",
            key="smart_text", height=90, label_visibility="collapsed",
        )
        if st.button("Fill trip details"):
            if smart_text.strip():
                try:
                    with st.spinner("Adding your trip details..."):
                        extracted = intent_agent.extract(smart_text)
                except Exception as exc:
                    st.error("Quick fill is temporarily unavailable. You can still complete the form manually.")
                    st.caption(f"Details: {exc}")
                    extracted = {}
                if extracted.get("source"):
                    st.session_state.form_source = extracted["source"]
                if extracted.get("destination"):
                    st.session_state.form_destination = extracted["destination"]
                if extracted.get("date"):
                    try:
                        st.session_state.form_date = date.fromisoformat(extracted["date"])
                    except ValueError:
                        pass
                if extracted.get("departure_time"):
                    try:
                        hour, minute = map(int, extracted["departure_time"].split(":"))
                        st.session_state.form_departure_time = time(hour, minute)
                    except ValueError:
                        pass
                if extracted.get("passengers"):
                    st.session_state.form_passengers = extracted["passengers"]
                if extracted.get("seat_class"):
                    st.session_state.form_seat_class = extracted["seat_class"]
                if extracted.get("passenger_name"):
                    st.session_state.pax_name_0 = extracted["passenger_name"]
                if extracted.get("gender") in ["Female", "Male", "Non-binary", "Prefer not to say"]:
                    st.session_state.pax_gender_0 = extracted["gender"]
                else:
                    st.session_state.pax_gender_0 = "Prefer not to say"
                if extracted.get("contact_email"):
                    st.session_state.form_contact_email = extracted["contact_email"]
                if extracted.get("contact_phone"):
                    st.session_state.form_phone = extracted["contact_phone"]
                st.session_state.quick_fill_applied = bool(
                    extracted.get("source") or extracted.get("destination")
                    or extracted.get("date") or extracted.get("departure_time")
                    or extracted.get("passengers") or extracted.get("seat_class")
                )
                if extracted.get("unsupported_locations"):
                    locations = ", ".join(f'“{location}”' for location in extracted["unsupported_locations"])
                    st.session_state.autofill_error = (
                        f"We do not currently offer flights from/to {locations}. "
                        f"Please choose from: {', '.join(CITIES)}."
                    )
                if extracted.get("notes"):
                    st.info(extracted["notes"])
                st.rerun()
            else:
                st.warning("Type a request first.")

    st.markdown("##### Trip")
    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        st.selectbox("From", CITIES, key="form_source")
    with c2:
        st.selectbox("To", CITIES, key="form_destination")
    with c3:
        st.write("")
        st.write("")
        st.button("⇄ Swap", on_click=swap_route, use_container_width=True)

    c4, c5, c6, c7 = st.columns(4)
    with c4:
        st.date_input("Departure date", min_value=date.today(), key="form_date")
    with c5:
        st.number_input("Passengers", min_value=1, max_value=9, step=1, key="form_passengers")
    with c6:
        st.radio("Seat class", SEAT_CLASSES, key="form_seat_class", horizontal=True)
    with c7:
        st.time_input("Preferred departure time", value=None, key="form_departure_time",
                      help="Optional. Live results nearest this time are shown first.")

    if st.session_state.form_source == st.session_state.form_destination:
        st.warning("Source and destination must be different.")

    st.markdown("##### Passenger details")
    passenger_names = []
    passenger_details = []
    for i in range(int(st.session_state.form_passengers)):
        st.markdown(f"**Passenger {i + 1}**")
        p1, p2, p3 = st.columns(3)
        with p1:
            name = st.text_input("Full name (as on ID)", key=f"pax_name_{i}")
        with p2:
            dob = st.date_input("Date of birth", value=date(1995, 1, 1),
                                min_value=date(1900, 1, 1), max_value=date.today(), key=f"pax_dob_{i}")
        with p3:
            gender = st.selectbox("Gender", ["Select", "Female", "Male", "Non-binary", "Prefer not to say"],
                                  key=f"pax_gender_{i}")
        p4, p5 = st.columns(2)
        with p4:
            id_type = st.selectbox("Government ID", ["Select", "Aadhaar", "Passport", "Driving licence", "Voter ID"],
                                   key=f"pax_id_type_{i}")
        with p5:
            id_last4 = st.text_input("Last 4 digits of ID", max_chars=4, key=f"pax_id_last4_{i}",
                                     help="For privacy, never enter a full Aadhaar or ID number.")
        passenger_names.append(name.strip())
        passenger_details.append({"name": name.strip(), "date_of_birth": dob.isoformat(),
                                  "gender": gender, "id_type": id_type, "id_last4": id_last4.strip()})

    st.caption("For privacy, only the last four ID digits are stored. Airlines may verify the original ID at check-in.")

    st.markdown("##### Contact details")
    c7, c8, c9 = st.columns(3)
    with c7:
        st.text_input("Account email", key="form_email", disabled=True)
    with c8:
        st.text_input("Contact email", key="form_contact_email")
    with c9:
        st.text_input("Phone number", key="form_phone")

    errors = []
    if st.session_state.form_source == st.session_state.form_destination:
        errors.append("Source and destination must be different.")
    if any(not n for n in passenger_names):
        errors.append("Please enter the full name for every passenger.")
    for i, detail in enumerate(passenger_details, start=1):
        if detail["gender"] == "Select":
            errors.append(f"Please choose a gender for passenger {i}.")
        if detail["id_type"] == "Select" or not re.fullmatch(r"\d{4}", detail["id_last4"]):
            errors.append(f"Please provide an ID type and exactly four ID digits for passenger {i}.")
    if not st.session_state.form_contact_email or not EMAIL_RE.match(st.session_state.form_contact_email):
        errors.append("Please enter a valid contact email.")
    if not st.session_state.form_phone or len(re.sub(r"\D", "", st.session_state.form_phone)) < 7:
        errors.append("Please enter a valid contact phone number.")

    c9, c10 = st.columns(2)
    with c9:
        if st.button("Search flights →", type="primary"):
            if errors:
                for e in errors:
                    st.error(e)
            else:
                st.session_state.intent = {
                    "source": st.session_state.form_source,
                    "destination": st.session_state.form_destination,
                    "date": st.session_state.form_date.isoformat(),
                    "departure_time": (st.session_state.form_departure_time.strftime("%H:%M")
                                       if st.session_state.form_departure_time else None),
                    "passengers": int(st.session_state.form_passengers),
                    "seat_class": st.session_state.form_seat_class,
                    "passenger_names": passenger_names,
                    "passenger_details": passenger_details,
                    "account_email": st.session_state.user["email"],
                    "contact_email": st.session_state.form_contact_email.strip(),
                    "contact_phone": st.session_state.form_phone.strip(),
                }
                with st.spinner("Searching available flights..."):
                    st.session_state.flights = booking_agent.search(
                        st.session_state.form_source, st.session_state.form_destination,
                        st.session_state.form_date.isoformat(), st.session_state.form_seat_class,
                        int(st.session_state.form_passengers),
                        (st.session_state.form_departure_time.strftime("%H:%M")
                         if st.session_state.form_departure_time else None),
                    )
                st.session_state.stage = "booking_mode"
                st.rerun()
    with c10:
        if st.button("Cancel"):
            reset()
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: booking_mode (manual or agent selection)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "booking_mode":
    intent = st.session_state.intent
    flights = st.session_state.flights
    st.subheader("How would you like to choose your flight?")
    st.write(
        f"**{intent['source']} → {intent['destination']}** · {intent['date']} · "
        f"{intent['passengers']} passenger(s) · **{intent['seat_class']}**"
    )
    if not flights:
        st.error("No flights found for this route/date/class.")
    else:
        st.info("You have confirmed your trip details. Choose whether you want to select a flight yourself or let the Booking Agent choose the best match.")
        manual_col, automatic_col = st.columns(2)
        with manual_col:
            st.markdown("#### Manual selection")
            st.caption("Browse flights, ratings, prices, and full details.")
            if st.button("Browse flights", type="secondary", use_container_width=True):
                st.session_state.stage = "select_flight"
                st.rerun()
        with automatic_col:
            st.markdown("#### Automatic booking")
            st.caption("The Booking Agent selects the best match for your preferences.")
            if st.button("Let agent choose", type="primary", use_container_width=True):
                st.session_state.selected_flight = flights[0]
                st.session_state.stage = "agent_flight"
                st.rerun()
    if st.button("Edit trip details"):
        st.session_state.stage = "form"
        st.rerun()

# ---------------------------------------------------------------------------
# STAGE: agent_flight (agent-selected flight preview)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "agent_flight":
    intent = st.session_state.intent
    flight = st.session_state.selected_flight
    st.subheader("Booking Agent selected this flight")
    st.caption("Review the same flight features available in manual selection before confirming your booking.")
    with st.container(border=True):
        st.markdown(f"### {flight['airline']} · {flight['flight_no']}")
        st.write(f"⭐ **{flight_rating(flight):.1f}/5**")
        details_left, details_right = st.columns(2)
        with details_left:
            st.write(f"**Departure:** {flight['departure']}")
            st.write(f"**Arrival:** {flight['arrival']}")
            st.write(f"**Duration:** {flight['duration']}")
        with details_right:
            st.write(f"**Cabin:** {flight['seat_class']}")
            st.write(f"**Seats available:** {flight['seats_available']}")
            st.write(f"**Price:** ₹{flight['price_per_passenger']} / passenger")
        with st.expander("View full flight details"):
            st.table({
                "Detail": ["Route", "Date", "Flight", "Airline", "Departure", "Arrival", "Duration", "Rating", "Cabin", "Seats available", "Price per passenger"],
                "Value": [f"{intent['source']} → {intent['destination']}", intent["date"], flight["flight_no"],
                          flight["airline"], flight["departure"], flight["arrival"], flight["duration"],
                          f"{flight_rating(flight):.1f}/5", flight["seat_class"], flight["seats_available"],
                          f"₹{flight['price_per_passenger']}"],
            })
    agent_actions = st.columns(3)
    with agent_actions[0]:
        if st.button("Continue to review", type="primary", use_container_width=True):
            st.session_state.stage = "review_booking"
            st.rerun()
    with agent_actions[1]:
        if st.button("Choose manually", use_container_width=True):
            st.session_state.stage = "select_flight"
            st.rerun()
    with agent_actions[2]:
        if st.button("Change trip details", use_container_width=True):
            restore_form_from_intent()
            st.session_state.stage = "form"
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: select_flight (flight cards)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "select_flight":
    intent = st.session_state.intent
    st.subheader("Choose a flight")
    st.write(
        f"**{intent['source']} → {intent['destination']}** · {intent['date']} · "
        f"{intent['passengers']} passenger(s) · **{intent['seat_class']}**"
    )

    flights = st.session_state.flights
    if not flights:
        st.error("No flights found for this route/date/class.")
    else:
        flight_query = st.text_input(
            "Search flights",
            placeholder="Search by flight number, airline, or departure time",
            key="flight_query",
        ).strip().casefold()
        if flight_query:
            flights = [
                flight for flight in flights
                if flight_query in " ".join(
                    str(flight.get(field, ""))
                    for field in ("flight_no", "airline", "departure", "arrival")
                ).casefold()
            ]
        st.caption(f"Showing {len(flights)} matching flight(s)")
        if not flights:
            st.info("No matching flights. Try a flight number, airline, or time.")
        selected = st.session_state.get("selected_flight")
        for f in flights:
            is_selected = selected is not None and selected["flight_no"] == f["flight_no"]
            with st.container(border=True):
                cc1, cc2, cc3 = st.columns([3, 2, 1.3])
                with cc1:
                    st.markdown(f"**{f['airline']}** · {f['flight_no']} · ⭐ {flight_rating(f):.1f}/5")
                    st.caption(f"{f['departure']} → {f['arrival']}  ·  {f['duration']}")
                with cc2:
                    st.markdown(f"**₹{f['price_per_passenger']}** / passenger")
                    st.caption(f"{f['seats_available']} seats left")
                with cc3:
                    label = "✓ Selected" if is_selected else "Select"
                    if st.button(label, key=f"select_{f['flight_no']}", type="primary" if is_selected else "secondary"):
                        st.session_state.selected_flight = f
                        st.rerun()
                with st.expander("View flight details"):
                    st.write(
                        f"**{f['airline']} {f['flight_no']}** · {f['seat_class']} · "
                        f"⭐ {flight_rating(f):.1f}/5"
                    )
                    st.table({
                        "Detail": ["Departure", "Arrival", "Duration", "Seats available", "Price per passenger"],
                        "Value": [f["departure"], f["arrival"], f["duration"],
                                  f["seats_available"], f"₹{f['price_per_passenger']}"],
                    })

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if st.button("Continue →", type="primary", disabled="selected_flight" not in st.session_state):
            st.session_state.stage = "review_booking"
            st.rerun()
    with c2:
        if st.button("Modify details"):
            restore_form_from_intent()
            st.session_state.stage = "form"
            st.rerun()
    with c3:
        if st.button("Cancel", key="cancel_select"):
            reset()
            st.rerun()
    with c4:
        if st.button("← Selection mode"):
            st.session_state.stage = "booking_mode"
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: review_booking
# ---------------------------------------------------------------------------
elif st.session_state.stage == "review_booking":
    intent = st.session_state.intent
    flight = st.session_state.selected_flight
    total = flight["price_per_passenger"] * intent["passengers"]

    st.subheader("Review your booking")

    st.markdown("**Trip & passengers**")
    st.table({
        "Field": ["From", "To", "Date", "Seat class", "Passengers", "Passenger name(s)",
                  "Contact email", "Contact phone"],
        "Value": [intent["source"], intent["destination"], intent["date"], intent["seat_class"],
                  intent["passengers"], ", ".join(intent["passenger_names"]),
                  intent["contact_email"], intent["contact_phone"]],
    })
    st.markdown("**Traveller identity details**")
    st.table({
        "Passenger": [p["name"] for p in intent["passenger_details"]],
        "Date of birth": [p["date_of_birth"] for p in intent["passenger_details"]],
        "Gender": [p["gender"] for p in intent["passenger_details"]],
        "ID": [f"{p['id_type']} •••• {p['id_last4']}" for p in intent["passenger_details"]],
    })

    st.markdown("**Flight**")
    st.table({
        "Field": ["Flight", "Airline", "Departure", "Arrival", "Duration",
                  "Price / passenger", "Total price"],
        "Value": [flight["flight_no"], flight["airline"], flight["departure"], flight["arrival"],
                  flight["duration"], f"₹{flight['price_per_passenger']}", f"₹{total}"],
    })

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if st.button("Confirm details & book", type="primary"):
            st.session_state.stage = "payment"
            st.rerun()
    with c2:
        if st.button("Change flight"):
            st.session_state.stage = "select_flight"
            st.rerun()
    with c3:
        if st.button("Edit details"):
            restore_form_from_intent()
            st.session_state.stage = "form"
            st.rerun()
    with c4:
        if st.button("Cancel", key="cancel_review"):
            reset()
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: payment (safe demo payment)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "payment":
    intent = st.session_state.intent
    flight = st.session_state.selected_flight
    total = flight["price_per_passenger"] * intent["passengers"]
    st.subheader("Payment")
    st.write(f"**{intent['source']} → {intent['destination']}** · {intent['date']} · {flight['airline']} {flight['flight_no']}")
    st.metric("Total to pay", f"₹{total}")
    st.info("This demo uses simulated payments. Do not enter real card, UPI, or banking credentials.")
    payment_method = st.radio(
        "Payment method", ["UPI (demo)", "Credit/debit card (demo)", "Net banking (demo)"],
        key="payment_method",
    )
    with st.form("payment_form"):
        payment_errors = []
        if payment_method == "UPI (demo)":
            upi_id = st.text_input("Demo UPI ID", placeholder="name@demo")
            if upi_id and not re.fullmatch(r"[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}", upi_id.strip()):
                payment_errors.append("Enter a valid demo UPI ID, for example name@demo.")
            if not upi_id.strip():
                payment_errors.append("Enter a demo UPI ID.")
        elif payment_method == "Credit/debit card (demo)":
            card_number = st.text_input("Demo card number", placeholder="4111 1111 1111 1111")
            card_name = st.text_input("Name on demo card")
            card_expiry = st.text_input("Expiry (MM/YY)", placeholder="12/30")
            card_cvv = st.text_input("CVV", type="password", max_chars=3)
            if not re.fullmatch(r"(?:\d{4}[- ]?){3}\d{4}", card_number.strip()):
                payment_errors.append("Enter a valid 16-digit demo card number.")
            if not card_name.strip():
                payment_errors.append("Enter the name on the demo card.")
            if not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", card_expiry.strip()):
                payment_errors.append("Enter the demo card expiry as MM/YY.")
            if not re.fullmatch(r"\d{3}", card_cvv):
                payment_errors.append("Enter a 3-digit demo CVV.")
        else:
            bank = st.selectbox("Demo bank", ["Demo Bank", "SkyRoute Bank", "Example National Bank"])
            bank_username = st.text_input("Demo banking username")
            if not bank_username.strip():
                payment_errors.append("Enter a demo banking username.")
        payment_submitted = st.form_submit_button("Pay and book", type="primary")
    if payment_submitted:
        if payment_errors:
            for error in payment_errors:
                st.error(error)
        else:
            with st.spinner("Booking Agent is confirming your flight and payment..."):
                confirmation = booking_agent.confirm_booking(intent, flight)
                confirmation["confirmed_by"] = "Booking Agent (Agent 2)"
                confirmation["payment_method"] = payment_method
                confirmation["payment_status"] = "SIMULATED_PAID"
                confirmation["payment_reference"] = f"PAY-{confirmation['booking_id'][2:]}"
                confirmation["payment_paid_at"] = datetime.now().isoformat(timespec="seconds")
                saved_record = storage.save_booking(confirmation)
            st.session_state.confirmation = saved_record
            st.session_state.stage = "confirmed"
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: confirmed (boarding-pass style)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "confirmed":
    conf = st.session_state.confirmation
    st.subheader("✅ Booking confirmed!")
    st.success(f"{conf.get('confirmed_by', 'Booking Agent (Agent 2)')} confirmed your booking successfully.")

    st.markdown(f"### {conf['source']}  ✈️  {conf['destination']}")
    st.write(f"**Booking ID:** {conf['booking_id']}   ·   **PNR:** {conf['pnr']}")
    st.write(f"**Date:** {conf['date']}   ·   **Seat class:** {conf['seat_class']}")
    st.write(f"**Flight:** {conf['flight_no']} ({conf['airline']})   ·   "
             f"{conf['departure']} → {conf['arrival']}")
    st.write(f"**Passengers:** {', '.join(conf['passenger_names'])}")
    st.write("**ID verification:** " + ", ".join(
        f"{p['name']} ({p['id_type']} •••• {p['id_last4']})" for p in conf.get("passenger_details", [])
    ))
    st.write(f"**Contact:** {conf['contact_email']} · {conf['contact_phone']}")
    st.write(f"**Total paid:** ₹{conf['total_price']}   ·   **Status:** {conf['status']}")
    st.write(f"**Payment:** {conf.get('payment_method', 'Demo payment')} · {conf.get('payment_status', 'PAID')}")
    st.write(f"**Confirmed by:** {conf.get('confirmed_by', 'Booking Agent (Agent 2)')}")

    st.markdown("### Payment slip")
    st.table({
        "Payment detail": ["Payment reference", "Booking ID", "Amount", "Method", "Paid at", "Status"],
        "Value": [conf.get("payment_reference", f"PAY-{conf['booking_id'][2:]}"), conf["booking_id"],
                  f"₹{conf['total_price']}", conf.get("payment_method", "Demo payment"),
                  conf.get("payment_paid_at", ""), conf.get("payment_status", "PAID")],
    })

    ticket_text = (
        f"FLIGHT BOOKING CONFIRMATION\n"
        f"============================\n"
        f"Booking ID: {conf['booking_id']}\n"
        f"PNR: {conf['pnr']}\n"
        f"Route: {conf['source']} -> {conf['destination']}\n"
        f"Date: {conf['date']}\n"
        f"Seat class: {conf['seat_class']}\n"
        f"Flight: {conf['flight_no']} ({conf['airline']})\n"
        f"Departure: {conf['departure']}  Arrival: {conf['arrival']}\n"
        f"Passengers: {', '.join(conf['passenger_names'])}\n"
        f"Contact: {conf['contact_email']} / {conf['contact_phone']}\n"
        f"Price per passenger: Rs. {conf['price_per_passenger']}\n"
        f"Total paid: Rs. {conf['total_price']}\n"
        f"Payment: {conf.get('payment_method', 'Demo payment')} / {conf.get('payment_status', 'PAID')}\n"
        f"Confirmed by: {conf.get('confirmed_by', 'Booking Agent (Agent 2)')}\n"
        f"Payment reference: {conf.get('payment_reference', '')}\n"
        f"Paid at: {conf.get('payment_paid_at', '')}\n"
        f"Status: {conf['status']}\n"
    )
    st.download_button(
        "⬇️ Download ticket (.txt)",
        data=ticket_text,
        file_name=f"{conf['booking_id']}_ticket.txt",
        mime="text/plain",
    )
    payment_slip_text = (
        f"PAYMENT SLIP\n"
        f"============\n"
        f"Payment reference: {conf.get('payment_reference', '')}\n"
        f"Booking ID: {conf['booking_id']}\n"
        f"Amount paid: Rs. {conf['total_price']}\n"
        f"Payment method: {conf.get('payment_method', 'Demo payment')}\n"
        f"Paid at: {conf.get('payment_paid_at', '')}\n"
        f"Status: {conf.get('payment_status', 'PAID')}\n"
    )
    st.download_button(
        "Download payment slip (.txt)", data=payment_slip_text,
        file_name=f"{conf['booking_id']}_payment_slip.txt", mime="text/plain",
    )
    st.success(f"Ticket issued and saved to your account. You now have {len(storage.load_bookings_for_account(st.session_state.user['email']))} booking(s).")
    st.caption(
        "This booking is persisted in bookings.json (in the project folder) — it will "
        "still be there after you restart the app. The download button above is just a "
        "convenient copy for yourself."
    )

    bc1, bc2 = st.columns(2)
    with bc1:
        if st.button("Book another flight", type="primary"):
            reset()
            st.rerun()
    with bc2:
        if st.button("📋 View all saved bookings"):
            st.session_state.stage = "my_bookings"
            st.rerun()

# ---------------------------------------------------------------------------
# STAGE: my_bookings (reads bookings.json)
# ---------------------------------------------------------------------------
elif st.session_state.stage == "my_bookings":
    active_filter = st.session_state.get("booking_filter", "all")
    title = {"all": "My bookings", "CONFIRMED": "Confirmed trips", "REQUESTED": "Requests to confirm"}[active_filter]
    st.subheader(f"📋 {title}")
    st.caption(f"Bookings shown here belong only to {st.session_state.user['email']}.")

    bookings = storage.load_bookings_for_account(
        st.session_state.user["email"], None if active_filter == "all" else active_filter
    )
    if not bookings:
        message = "No confirmed trips yet." if active_filter == "CONFIRMED" else (
            "No booking requests are waiting for confirmation." if active_filter == "REQUESTED" else "No bookings saved yet."
        )
        st.info(message)
    else:
        table = {
            "Booking ID": [], "PNR": [], "Route": [], "Date": [], "Class": [],
            "Passengers": [], "Total": [], "Status": [], "Saved at": [],
        }
        for b in reversed(bookings):  # most recent first
            table["Booking ID"].append(b["booking_id"])
            table["PNR"].append(b["pnr"])
            table["Route"].append(f"{b['source']} → {b['destination']}")
            table["Date"].append(b["date"])
            table["Class"].append(b["seat_class"])
            table["Passengers"].append(", ".join(b["passenger_names"]))
            table["Total"].append(f"₹{b['total_price']}")
            table["Status"].append(b.get("status", ""))
            table["Saved at"].append(b.get("saved_at", ""))
        st.dataframe(table, use_container_width=True, hide_index=True)

        confirmed_bookings = [booking for booking in bookings if booking.get("status") == "CONFIRMED"]
        if confirmed_bookings:
            st.markdown("##### Share feedback after your journey")
            st.caption("Your feedback is private to your booking and helps improve the travel experience.")
            for booking in confirmed_bookings:
                route = f"{booking['source']} → {booking['destination']}"
                with st.expander(f"Rate your trip: {route} · {booking['booking_id']}"):
                    feedback = booking.get("feedback")
                    if feedback:
                        st.success(f"Feedback submitted: {feedback['rating']}/5")
                        if feedback.get("comment"):
                            st.write(feedback["comment"])
                    else:
                        with st.form(f"feedback_form_{booking['booking_id']}"):
                            rating = st.slider("Overall rating", min_value=1, max_value=5, value=5,
                                               key=f"feedback_rating_{booking['booking_id']}")
                            comment = st.text_area("Tell us about your journey (optional)",
                                                   key=f"feedback_comment_{booking['booking_id']}")
                            submitted = st.form_submit_button("Submit feedback", type="primary")
                        if submitted:
                            if storage.save_feedback(booking["booking_id"], st.session_state.user["email"], rating, comment):
                                st.success("Thank you for your feedback!")
                                st.rerun()
                            else:
                                st.error("We could not save feedback for this booking. Please try again.")

    if st.button("← Back"):
        st.session_state.stage = "landing" if "confirmation" not in st.session_state else "confirmed"
        st.rerun()
