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
  
