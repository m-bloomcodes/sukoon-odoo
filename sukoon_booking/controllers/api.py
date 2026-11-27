"""JSON API used by the custom HTML/CSS/JS guest front end (static/frontend).

Presentation tier  -> static/frontend (plain HTML, CSS, JS)
Application tier   -> this controller + the Odoo models (Python)
Data tier          -> PostgreSQL through the Odoo ORM
"""
import json
from datetime import timedelta

from odoo import _, fields, http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import consteq

CORS = '*'  # lets the front end also run from another origin (e.g. a Dreamweaver live preview)


def _date(value):
    try:
        return fields.Date.to_date(value) if value else False
    except Exception:
        return False


def _int(value, default=1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _body():
    try:
        return json.loads(request.httprequest.get_data(as_text=True) or '{}')
    except ValueError:
        return {}


def _ok(data=None, status=200):
    return request.make_json_response(dict(ok=True, **(data or {})), status=status)


def _err(message, status=400):
    return request.make_json_response({'ok': False, 'error': str(message)}, status=status)


class SukoonApi(http.Controller):

    # ---------------------------------------------------------------- helpers
    def _prop_dict(self, prop, d1=None, d2=None):
        out = {
            'id': prop.id, 'name': prop.name, 'area': prop.area or '', 'address': prop.address or '',
            'type': prop.property_type, 'bedrooms': prop.bedrooms, 'max_guests': prop.max_guests,
            'size_sqm': prop.size_sqm, 'description': prop.description or '',
            'price': prop.base_price, 'currency': prop.currency_id.name,
            'lat': prop.latitude, 'lng': prop.longitude, 'image': '/sukoon/img/%s' % prop.id,
            'cancellation_window': prop.cancellation_window, 'rating': prop.rating,
            'type_label': dict(prop._fields['property_type'].selection).get(prop.property_type, ''),
            'amenities': [{'id': a.id, 'name': a.name} for a in prop.amenity_ids],
            'gallery': [{'src': '/sukoon/photo/%s' % ph.id, 'label': ph._label()} for ph in prop.photo_ids],
        }
        if d1 and d2 and d2 > d1:
            out['available'] = bool(prop.is_available(d1, d2))
            out['quote'] = request.env['sukoon.reservation'].sudo().quote(prop, d1, d2)
        return out

    def _booking_dict(self, b):
        return {
            'id': b.id, 'name': b.name, 'token': b.access_token, 'property': b.property_id.name,
            'property_id': b.property_id.id, 'check_in': str(b.date_from), 'check_out': str(b.date_to),
            'guests': b.guests, 'total': b.total_price, 'currency': b.currency_id.name,
            'state': b.state, 'state_label': dict(b._fields['state'].selection).get(b.state),
            'payment_ref': b.payment_id, 'signed_by': b.signed_by or '',
            'amount_due': b.amount_due, 'refund_amount': b.refund_amount,
            'mod_check_in': str(b.mod_date_from or ''), 'mod_check_out': str(b.mod_date_to or ''),
            'last_cancellation_date': str(b.last_cancellation_date()),
            'cancellation_pending': b.cancellation_pending,
            'can_modify': b.state == 'confirmed' and b.before_check_in() and not b.cancellation_pending,
            'can_cancel': b.state == 'confirmed' and b.check_cancellation_eligibility() and not b.cancellation_pending,
            'cancel_closed': b.state == 'confirmed' and not b.cancellation_pending and not b.check_cancellation_eligibility(),
            'can_pay': b.state == 'payment_due',
        }

    def _reservation_dict(self, r):
        return {
            'id': r.id, 'name': r.name, 'token': r.access_token, 'property': r.property_id.name,
            'property_id': r.property_id.id, 'check_in': str(r.date_from), 'check_out': str(r.date_to),
            'nights': r.nights, 'guests': r.guests, 'total': r.total_price, 'deposit': r.deposit_amount,
            'currency': r.currency_id.name, 'state': r.state,
            'state_label': dict(r._fields['state'].selection).get(r.state),
            'hold_expiry': fields.Datetime.to_string(r.hold_expiry) if r.hold_expiry else '',
            'live': r.state == 'held' and r.is_before_expiry(),
            'card_brand': r.card_brand or '', 'card_last4': r.card_last4 or '',
            'simulated': request.env['sukoon.payment.service'].sudo().is_simulated(),
        }

    def _reservation_trip(self, r):
        """A reservation shaped like a trip, for the My trips list."""
        d = self._reservation_dict(r)
        d['kind'] = 'reservation'
        if not d['live'] and r.state == 'held':
            d['state_label'] = _('Expired')
        elif d['live']:
            d['state_label'] = _('Awaiting payment')
        return d

    def _res(self, rid, token):
        r = request.env['sukoon.reservation'].sudo().browse(rid).exists()
        if not r or not token or not consteq(r.access_token or '', token):
            return None
        return r

    def _bk(self, bid, token):
        b = request.env['sukoon.booking'].sudo().browse(bid).exists()
        if not b or not token or not consteq(b.access_token or '', token):
            return None
        return b

    # -------------------------------------------------------------- endpoints
    @http.route('/sukoon/api/config', type='http', auth='public', methods=['GET'], cors=CORS)
    def config(self, **kw):
        return _ok({'simulated_payments': request.env['sukoon.payment.service'].sudo().is_simulated(),
                    'types': request.env['sukoon.property']._fields['property_type'].selection,
                    'amenities': [[a.id, a.name] for a in request.env['sukoon.amenity'].sudo().search([])],
                    'today': str(fields.Date.context_today(request.env['sukoon.property']))})

    @http.route('/sukoon/api/me', type='http', auth='public', methods=['GET'], cors=CORS)
    def me(self, **kw):
        """Who is looking at the guest site, so it only shows the tabs that are relevant to them."""
        user = request.env.user
        if user._is_public():
            return _ok({'role': 'visitor'})
        staff = user.has_group('base.group_user')
        owner = (not staff) and user.has_group('sukoon_core.group_owner')
        role = 'staff' if staff else ('owner' if owner else 'guest')
        data = {'role': role, 'staff': staff, 'name': (user.name or '').split(' ')[0],
                'full_name': user.name or '', 'email': user.email or '', 'phone': user.partner_id.phone or ''}
        if role == 'guest':
            data['can_become_owner'] = True
        if staff:
            data['workplace_url'] = '/odoo'
        return _ok(data)

    @http.route('/sukoon/api/my_trips', type='http', auth='public', methods=['GET'], cors=CORS)
    def my_trips(self, **kw):
        """A signed-in guest's bookings, so My trips works on any device (visitors keep the on-device list)."""
        user = request.env.user
        if user._is_public():
            return _ok({'trips': []})
        partner = user.partner_id.id
        # reservations that never became a booking: on hold (still to pay), cancelled by the guest, or expired.
        # A declined deposit has no hold reference: the dates were never held, so it is left out.
        reservations = request.env['sukoon.reservation'].sudo().search(
            [('guest_id', '=', partner), ('state', 'in', ('held', 'cancelled', 'expired')),
             ('hold_payment_id', '!=', False)], order='create_date desc', limit=30)
        bookings = request.env['sukoon.booking'].sudo().search([('guest_id', '=', partner)], limit=50)
        return _ok({'trips': [self._reservation_trip(r) for r in reservations] + [self._booking_dict(b) for b in bookings]})

    @http.route('/sukoon/api/home_stats', type='http', auth='public', methods=['GET'], cors=CORS)
    def home_stats(self, **kw):
        """Live numbers for the Home page strip. Counts only, no personal data."""
        env = request.env
        today = fields.Date.context_today(env['sukoon.property'])
        week_end = today + timedelta(days=7)
        out = {
            'homes': env['sukoon.property'].sudo().search_count([('state', '=', 'active'), ('is_flagged', '=', False)]),
            'stays': env['sukoon.booking'].sudo().search_count([
                ('state', '!=', 'cancelled'), ('date_from', '<', week_end), ('date_to', '>', today)]),
        }
        if 'sukoon.issue' in env:          # only when the Maintenance module is installed
            out['issues'] = env['sukoon.issue'].sudo().search_count([
                ('state', 'in', ['reported', 'in_review', 'awaiting_owner', 'approved', 'assigned'])])
        if 'sukoon.permit' in env:         # only when the Compliance module is installed
            out['permits'] = env['sukoon.permit'].sudo().search_count([('state', '=', 'submitted')])
        return _ok(out)

    @http.route('/sukoon/api/properties', type='http', auth='public', methods=['GET'], cors=CORS)
    def properties(self, destination='', property_type='', check_in='', check_out='', guests='1',
                   include_unavailable='', **kw):
        d1, d2, n = _date(check_in), _date(check_out), _int(guests)
        domain = [('state', '=', 'active'), ('is_flagged', '=', False), ('max_guests', '>=', n)]
        if destination:
            domain += ['|', '|', ('name', 'ilike', destination), ('area', 'ilike', destination),
                       ('address', 'ilike', destination)]
        if property_type:
            domain.append(('property_type', '=', property_type))
        props = request.env['sukoon.property'].sudo().search(domain)
        if d1 and d2 and d2 > d1 and not include_unavailable:
            props = props.filtered(lambda p: p.is_available(d1, d2))
        return _ok({'properties': [self._prop_dict(p, d1, d2) for p in props]})

    @http.route('/sukoon/api/property/<int:prop_id>', type='http', auth='public', methods=['GET'], cors=CORS)
    def property_detail(self, prop_id, check_in='', check_out='', **kw):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop or prop.state != 'active':
            return _err(_('Property not found.'), 404)
        data = self._prop_dict(prop, _date(check_in), _date(check_out))
        today = fields.Date.context_today(prop)
        horizon = fields.Date.add(today, days=400)
        blocks = request.env['sukoon.availability'].sudo().search([
            ('property_id', '=', prop.id), ('date_to', '>', today), ('date_from', '<', horizon)])
        booked = set()
        for blk in blocks:
            day = max(blk.date_from, today)
            while day < blk.date_to:
                booked.add(str(day))
                day = fields.Date.add(day, days=1)
        data['booked'] = sorted(booked)
        return _ok({'property': data})

    @http.route('/sukoon/api/reserve', type='http', auth='public', methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def reserve(self, **kw):
        data = _body()
        env = request.env
        prop = env['sukoon.property'].sudo().browse(_int(data.get('property_id'), 0)).exists()
        name, email = (data.get('name') or '').strip(), (data.get('email') or '').strip()
        if not prop:
            return _err(_('Property not found.'), 404)
        if not name or '@' not in email:
            return _err(_('Please enter your name and a valid email.'))
        # the deposit card: the browser checks the full number and sends only its brand and last 4 digits
        last4 = str(data.get('card_last4') or '').strip()
        if not (len(last4) == 4 and last4.isdigit()):
            return _err(_('Please enter your card details so the deposit can be held.'))
        card = {'brand': str(data.get('card_brand') or 'Card')[:20], 'last4': last4}
        user = env.user
        partner = user.partner_id if not user._is_public() else \
            env['res.partner'].sudo().search([('email', '=ilike', email)], limit=1)
        if not partner:
            partner = env['res.partner'].sudo().create({'name': name, 'email': email, 'phone': data.get('phone') or ''})
        try:
            res = env['sukoon.reservation'].sudo().create_hold(
                prop, partner, _date(data.get('check_in')), _date(data.get('check_out')), _int(data.get('guests')), card)
        except UserError as exc:
            return _err(exc)
        return _ok({'reservation': self._reservation_dict(res)}, 201)

    @http.route('/sukoon/api/reservation/<int:rid>', type='http', auth='public', methods=['GET'], cors=CORS)
    def reservation(self, rid, token='', **kw):
        r = self._res(rid, token)
        return _ok({'reservation': self._reservation_dict(r)}) if r else _err(_('Not found.'), 404)

    @http.route('/sukoon/api/reservation/<int:rid>/confirm', type='http', auth='public',
                methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def reservation_confirm(self, rid, **kw):
        data = _body()
        r = self._res(rid, data.get('token'))
        if not r:
            return _err(_('Not found.'), 404)
        if not data.get('agree'):
            return _err(_('Please agree to the rental agreement.'))
        try:
            booking = r.action_confirm(data.get('signature') or '')
        except UserError as exc:
            return _err(exc)
        return _ok({'booking': self._booking_dict(booking)})

    @http.route('/sukoon/api/reservation/<int:rid>/cancel', type='http', auth='public',
                methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def reservation_cancel(self, rid, **kw):
        r = self._res(rid, _body().get('token'))
        if not r:
            return _err(_('Not found.'), 404)
        try:
            r.action_cancel()
        except UserError as exc:
            return _err(exc)
        return _ok({'reservation': self._reservation_dict(r)})

    @http.route('/sukoon/api/booking/<int:bid>', type='http', auth='public', methods=['GET'], cors=CORS)
    def booking(self, bid, token='', **kw):
        b = self._bk(bid, token)
        return _ok({'booking': self._booking_dict(b)}) if b else _err(_('Not found.'), 404)

    @http.route('/sukoon/photo/<int:photo_id>', type='http', auth='public', methods=['GET'])
    def property_photo(self, photo_id, **kw):
        """A gallery photo for the guest site's slideshow."""
        photo = request.env['sukoon.property.photo'].sudo().browse(photo_id).exists()
        if not photo or not photo.image:
            return request.not_found()
        stream = request.env['ir.binary']._get_image_stream_from(photo, 'image', width=1600, height=1200)
        return stream.get_response(max_age=3600)

    @http.route('/sukoon/booking/<int:bid>/confirmation.pdf', type='http', auth='public', methods=['GET'])
    def booking_confirmation_pdf(self, bid, token='', **kw):
        """The booking confirmation as a PDF, for the guest (the secret token in the link proves it is theirs)."""
        b = self._bk(bid, token)
        if not b or b.state == 'cancelled':
            return request.not_found()
        made = b._confirmation_pdf()
        if not made:
            return request.make_response(_('The confirmation PDF is not available right now.'), [('Content-Type', 'text/plain')])
        pdf, filename = made
        return request.make_response(pdf, [('Content-Type', 'application/pdf'), ('Content-Length', len(pdf)),
                                            ('Content-Disposition', 'attachment; filename="%s"' % filename)])

    def _booking_post(self, bid, func):
        data = _body()
        b = self._bk(bid, data.get('token'))
        if not b:
            return _err(_('Not found.'), 404)
        try:
            func(b, data)
        except UserError as exc:
            return _err(exc)
        return _ok({'booking': self._booking_dict(b)})

    @http.route('/sukoon/api/booking/<int:bid>/modify', type='http', auth='public',
                methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def booking_modify(self, bid, **kw):
        return self._booking_post(bid, lambda b, d: b.request_modification(
            _date(d.get('check_in')), _date(d.get('check_out')), _int(d.get('guests'))))

    @http.route('/sukoon/api/booking/<int:bid>/pay', type='http', auth='public',
                methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def booking_pay(self, bid, **kw):
        return self._booking_post(bid, lambda b, d: b.pay_additional())

    @http.route('/sukoon/api/booking/<int:bid>/cancel', type='http', auth='public',
                methods=['POST', 'OPTIONS'], csrf=False, cors=CORS)
    def booking_cancel(self, bid, **kw):
        return self._booking_post(bid, lambda b, d: b.request_cancellation(
            d.get('reason') or '', bool(d.get('accept'))))
