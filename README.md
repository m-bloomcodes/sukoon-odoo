# Sukoon – Odoo 19 Community add-ons (Pixel Petals)

Modules: `sukoon_core` (shared base: properties, availability, roles, settings, demo data),
`sukoon_booking` (UC1 Book a Stay), `sukoon_compliance` (UC2 Register & Approve a Property),
`sukoon_maintenance` (UC3 Report & Resolve an Issue).
Tested on Odoo 19.0 Community and 19.1: 26 automated tests pass on both, and the website pages and the custom front end were tested in a browser on 19.0.

## Install
1. Copy the four folders into Odoo's addons folder for custom modules. On our Windows install this is `C:\Program Files\Odoo 19.0.20260714\server\workshop\Workshop` (already listed in `addons_path` in odoo.conf). On other setups, put them in any folder, e.g. `~/sukoon_addons`, and add it to `addons_path`.
2. Restart Odoo (Windows: `Restart-Service odoo-server-19.0` in an admin PowerShell). Create a database WITHOUT demo data (`localhost:8069/web/database/manager`), then Apps -> Update Apps List.
3. Install, in this order (each pulls in sukoon_core): sukoon_booking, sukoon_compliance, sukoon_maintenance.
   Command line: `odoo-bin -d sukoon -i sukoon_booking,sukoon_compliance,sukoon_maintenance`
4. Run the tests: `odoo-bin -d sukoon -u sukoon_booking,sukoon_compliance,sukoon_maintenance --test-tags sukoon --stop-after-init`
5. If the property QR image fails: `pip install rlPyCairo`.

## IMPORTANT: use a fresh database for the demo
The demo data changed (your 8 Sukoon stays with their photos, prices in AED, company logo). Demo data only loads into a NEW database, so create a new one (e.g. `sukoon`) and install the three modules there.

## Demo logins (password `sukoon` for all)
owner@ / sara@ (property owners, portal), guest@ (portal), manager@, reception@, compliance@,
maintenance@, housekeeping@, staff@ -- all `@sukoon.test`. Back-office login: `localhost:8069/odoo`.

## Optional settings (Sukoon > Configuration > Settings)
- Stripe test secret key (sk_test_...): deposit hold uses a manual-capture PaymentIntent. Empty = built-in simulator.
- Gemini API key + model (default gemini-2.5-flash): AI permit scanning (UC2) and issue triage (UC3). Stored as the system parameter `sukoon.gemini_api_key`, never in the code. Empty = offline fallback. (A Claude key also works if no Gemini key is set.)
- Telegram bot token + chat id: live notifications to a team chat.

## Pages
- **Custom guest front end (HTML/CSS/JS): `/sukoon_booking/static/frontend/index.html`** -- search + map, reserve, confirm, modify, cancel. Edit the files in `sukoon_booking/static/frontend/` with Dreamweaver or VS Code; reload the browser.
- /sukoon/search (map, availability), /sukoon/property/<id>, reservation + booking pages (UC1)
- /sukoon/register-property, /sukoon/my-properties (UC2, owner login)
- /sukoon/report?property=<id>, /sukoon/property/<id>/qr (print the QR) (UC3)
- Back office: Sukoon menu (Properties, DTCM Permits, Inspections, Taskboard, Reservations, Bookings).
- Calendar sync: /sukoon/ical/<token>.ics (export); paste an external .ics URL on the property to import.

## Team workflow
One git branch per pair (booking / compliance / maintenance), keep `sukoon_core` changes small and merge them first.
Each pair's tests live in `<module>/tests/`; add your own test cases there and list them in the test report.

## Architecture (3 tiers)
See ARCHITECTURE.md.
