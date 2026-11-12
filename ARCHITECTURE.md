# Sukoon – 3-tier architecture

| Tier | Technology | Where |
|---|---|---|
| Presentation | HTML / CSS / JavaScript (Dreamweaver-editable) + Odoo views and website pages | `sukoon_booking/static/frontend/` (guest site), `*/views/*.xml` (back office), `*/views/website_templates.xml` |
| Application (business logic) | Python (Odoo) | `*/models/*.py` (rules), `*/controllers/*.py` (routes and the JSON API `/sukoon/api/*`) |
| Data | PostgreSQL via Odoo ORM | every model class is a table, e.g. `sukoon_property`, `sukoon_reservation`, `sukoon_permit`, `sukoon_issue` |

Request flow (Book a Stay): browser (frontend/js/app.js) -> `fetch('/sukoon/api/reserve')` -> `controllers/api.py` -> `models/reservation.py create_hold()` -> PostgreSQL.

External integrations: Stripe (test mode, deposit hold), OpenStreetMap/Leaflet (map), Gemini (permit scan, triage), Telegram (notifications), iCal (calendar sync), QR code per property.
Show the database tier in the demo with pgAdmin/DBeaver or `psql` (list the `sukoon_*` tables).
