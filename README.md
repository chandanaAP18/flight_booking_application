# SkyRoute Flight Booking

An interactive Streamlit app, styled like a real booking flow — landing page,
proper form fields, flight cards, and a boarding-pass style confirmation —
with an optional smart-fill feature that can extract trip details from a
plain-language request. Flight search and booking confirmation are handled
in the background, so customers see a familiar travel-booking experience.

## Flow

```
Landing page → User request → Intent Agent → User reviews/edits/cancels
             → Choose manual or automatic booking
             → Booking Agent shows/selects flights → User confirms
             → Payment (simulated) → Booking Confirmation
```

- The **natural-language request is the primary input**. The Intent Agent
  extracts route, date, time, passenger, class, name, and contact details,
  then opens the editable form to complete or correct anything missing.
- A structured form remains available through **Use structured form instead**
  for users who prefer manual entry.
- Flight results can be filtered by flight number, airline, or time. Each
  result includes a rating and expandable schedule, cabin, availability, and
  price details.
- After the trip details are reviewed, users can browse and select a flight
  manually, or let the Booking Agent select the best matching flight.
- The **Browse flights** page is also available from the navigation menu for
  exploring flights independently. It supports route, date, class, time,
  price, rating, airline, and flight-number filters.
- The **"✨ smart fill" box is optional** — type a sentence like *"Business
  class Delhi to Mumbai on 2026-09-10 for 2, I'm Rahul Sharma,
  rahul@example.com, 9876543210"* and smart fill pre-fills the form
  above. You can still edit anything afterward.
- The user confirms the final trip details once. The Booking Agent then
  confirms the selected flight after the simulated payment step and saves the
  booking automatically.
- Modify/cancel is available before the final review. Nothing is saved until
- the user clicks "Pay and book". This demo never collects real payment
  credentials.

## Where the data is stored

**Confirmed bookings are persisted to `bookings.json`** — a plain JSON file
created automatically (next to `app.py`) the first time you confirm a
booking. This is handled by `storage.py`:

- `storage.save_booking(confirmation)` appends the booking (plus a
  `saved_at` timestamp) to `bookings.json`.
- `storage.load_bookings()` reads all saved bookings back.
- It's a real file on disk — it survives closing the browser tab **and**
  restarting the Streamlit app. Open `bookings.json` in any text editor to
  see it, or use the **"📋 View saved bookings"** link on the landing page
  (or after confirming a booking) to see them in the app as a table.

**Everything before confirmation** — form inputs, extracted intent, the
flight you're currently looking at — lives only in Streamlit's
`st.session_state` (in-memory, cleared on refresh) until you actually
confirm. Only confirmed bookings get written to disk.

The flights themselves are still not real inventory — `data.py` generates
them deterministically from the route/date/seat-class (same query always
returns the same mock flights), so there's no real airline behind them, but
the *bookings you make* against those flights are genuinely saved.

If this were a multi-user production app you'd swap the JSON file for a
real database (e.g. SQLite) — `save_booking()` / `load_bookings()` are the
only two functions the rest of the app calls, so that's a contained change
inside `storage.py` alone.

## Bookable cities & seat classes

## Live flight search and fallback

`BookingAgent` calls the Amadeus Flight Offers API first. Configure its
credentials in `.env` (never in source code):

```
AMADEUS_CLIENT_ID=your_amadeus_client_id
AMADEUS_CLIENT_SECRET=your_amadeus_client_secret
# Optional, for production credentials:
# AMADEUS_BASE_URL=https://api.amadeus.com
```

If the credentials are absent, the API/network is unavailable, or no usable
offers are returned, it automatically keeps the existing `data.py`
predefined-flight results. The app only records its own confirmation and PNR;
it never purchases a ticket through the API.

- Cities: Delhi, Mumbai, Bengaluru, Chennai, Kolkata (`data.py`)
- Seat classes: Economy, Business — Business is priced at 2.5x Economy

## Project structure

```
flight-booking-agents/
├── data.py           # 5 predefined cities, seat classes, mock flight search
├── agents.py         # smart-fill, flight search, and booking services
├── storage.py        # JSON-file persistence for confirmed bookings
├── app.py             # Streamlit UI — landing, form, cards, confirmation
├── requirements.txt
├── .env.example
├── bookings.json      # created automatically after your first confirmed booking
└── README.md
```

## Setup

1. **Unzip and enter the folder**
   ```bash
   cd flight-booking-agents
   ```

2. **Create a virtual environment (recommended)**
   ```bash
   python3 -m venv venv
   source venv/bin/activate      # Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Add your Grok (xAI) API key**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and paste your key:
   ```
   GROK_API_KEY=xai-...
   ```
   Get a key at https://console.x.ai/

## Run

```bash
streamlit run app.py
```

Opens at `http://localhost:8501`. Click **"Start booking"** on the landing
page, fill (or AI-autofill) the form, pick a flight card, review, and
confirm.

## Configuration

Change the model via an environment variable if needed:
```bash
export GROK_MODEL=grok-4-fast
```

## Notes

- Passenger names and contact details are validated (non-empty names,
  valid-looking email, phone with at least 7 digits) before flights are
  searched.
- To add more cities, seat classes, or change flight/pricing logic, edit
  `data.py` only — the app UI does not need to change.
