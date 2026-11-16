# Sukoon – 3-tier architecture

| Tier | Technology | Where |
|---|---|---|
| Presentation | HTML / CSS / JavaScript (plain files, editable in any editor) + Odoo views and website pages | `sukoon_booking/static/frontend/` (guest site), `*/views/*.xml` (back office), `*/views/website_templates.xml` |
| Application (business logic) | Python (Odoo) | `*/models/*.py` (rules), `*/controllers/*.py` (routes and the JSON API `/sukoon/api/*`) |
| Data | PostgreSQL via Odoo ORM | every model class is a table, e.g. `sukoon_property`, `sukoon_reservation`, `sukoon_permit`, `sukoon_issue` |

Request flow (Book a Stay): browser (frontend/js/app.js) -> `fetch('/sukoon/api/reserve')` -> `controllers/api.py` -> `models/reservation.py create_hold()` -> PostgreSQL.

External integrations: Stripe (test mode, deposit hold), OpenStreetMap/Leaflet (map), Gemini (permit and document scan, triage), Telegram (notifications), iCal (calendar sync), QR code per property.
Show the database tier in the demo with pgAdmin/DBeaver or `psql` (list the `sukoon_*` tables).

## Where each screen opens

Sukoon has two kinds of screens. The **Sukoon-themed site** is for guests, owners and people reporting issues (plum and cream theme, no Odoo menus). The **Odoo back office** is for staff (Odoo's standard interface with the Sukoon name and logo).

### Opens on the Sukoon-themed site (browser, `localhost:8069/...`)

| Screen | Address | Who | Use case |
|---|---|---|---|
| Custom guest site (search, map, reserve, sign and pay, modify, cancel) | `/sukoon_booking/static/frontend/index.html` | Guest | UC1 |
| Odoo-built stay search and property pages | `/sukoon/search`, `/sukoon/property/<id>` | Guest | UC1 |
| Reservation and booking pages (confirm, modify, extra payment, cancel) | `/sukoon/reservation/<id>`, `/sukoon/booking/<id>` | Guest | UC1 |
| Register a property and upload the title deed, NOC and ID | `/sukoon/register-property` | Property owner (login) | UC2 |
| My properties, permit status and notices | `/sukoon/my-properties` | Property owner (login) | UC2 |
| Edit a property and upload or replace its documents | `/sukoon/my-properties/<id>` | Property owner (login) | UC2 |
| Report an issue (the page the QR code opens) | `/sukoon/report?property=<id>` | Guest or tenant | UC3 |
| Property QR code to print | `/sukoon/property/<id>/qr` | Owner or staff | UC3 |
| Owner approval of a repair cost (link sent by notification) | link with a secure token | Property owner | UC3 |
| Feedback after an issue is resolved | link sent by notification | Guest or tenant | UC3 |
| Calendar feed for Airbnb or Booking.com | `/sukoon/ical/<token>.ics` | External calendars | UC1 |

### Opens in the Odoo back office (`localhost:8069/odoo` → Sukoon app)

| Screen | Menu | Who | Use case |
|---|---|---|---|
| Review a booking modification (Approve or Reject) | Sukoon → Bookings → Bookings | Receptionist | UC1 |
| Cancellation requests | Sukoon → Bookings → Cancellation requests | Receptionist | UC1 |
| Reservations (held, expired) | Sukoon → Bookings → Reservations | Receptionist | UC1 |
| Availability calendar | Sukoon → Availability calendar | Receptionist | UC1 |
| Properties list and form | Sukoon → Properties | Manager, receptionist | UC1, UC2 |
| DTCM permit tracker (Mark as submitted, Record DTCM decision, Resubmit, Renew, Revoke, download documents) | Sukoon → DTCM Permits | Compliance admin | UC2 |
| Renewal reminder log (sent / failed, Resend) | Sukoon → Reminder log | Compliance admin | UC2 |
| Inspections | Sukoon → Inspections | Manager | UC2 |
| Maintenance taskboard (assign, resolve, close) | Sukoon → Taskboard | Maintenance staff | UC3 |
| Settings (Gemini key, Stripe key, Telegram) | Sukoon → Configuration → Settings | Manager | All |

### Simple rule

- **The person is a customer** (guest, owner, someone reporting an issue): they use the Sukoon-themed site and never see Odoo's menus.
- **The person is staff** (receptionist, compliance admin, maintenance, manager): they log in at `/odoo` and use the **Sukoon** app.

## Demo logins

All demo accounts use the password **`sukoon`**. They exist only in a database created without demo data after installing the Sukoon modules. They are test accounts for the demo and the report.

| Role | Name | Login | Where they work |
|---|---|---|---|
| Guest | Layla Ahmed | `guest@sukoon.test` | Guest site and portal |
| Property owner | Khalid Al Mansoori | `owner@sukoon.test` | `/sukoon/register-property`, `/sukoon/my-properties` |
| Property owner | Sara Hassan | `sara@sukoon.test` | `/sukoon/register-property`, `/sukoon/my-properties` |
| Business manager | Business Manager (Demo) | `manager@sukoon.test` | Odoo back office, all Sukoon menus and Settings |
| Receptionist | Receptionist (Demo) | `reception@sukoon.test` | Back office: Bookings, Reservations, Availability calendar |
| Compliance admin | Compliance Admin (Demo) | `compliance@sukoon.test` | Back office: DTCM Permits, Reminder log |
| Maintenance supervisor | Maintenance Supervisor (Demo) | `maintenance@sukoon.test` | Back office: Taskboard |
| Housekeeping supervisor | Housekeeping Supervisor (Demo) | `housekeeping@sukoon.test` | Back office: Taskboard |
| Maintenance / housekeeping staff | Maintenance Staff (Demo) | `staff@sukoon.test` | Back office: Taskboard |

Log in at `localhost:8069/web/login`. Staff roles then open `localhost:8069/odoo` and the **Sukoon** app.

Tip: use a private browser window for a second role, because a normal window shares one login across all tabs.
