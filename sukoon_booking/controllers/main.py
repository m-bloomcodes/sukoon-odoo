import json
from urllib.parse import quote

from odoo import fields, http, _
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import consteq


def _q(text):
    return quote(str(text), safe='')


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


class SukoonWebsite(http.Controller):

    # ------------------------------------------------------------------
    # Search Property
    # ------------------------------------------------------------------
    @http.route('/sukoon', type='http', auth='public', website=True)
    def home(self, **kw):
        return request.redirect('/sukoon/search')

    @http.route('/sukoon/search', type='http', auth='public', website=True)
    def search(self, destination='', property_type='', check_in='', check_out='', guests='1', **kw):
        Prop = request.env['sukoon.property'].sudo()
        d1, d2, n = _date(check_in), _date(check_out), _int(guests)
        domain = [('state', '=', 'active'), ('is_flagged', '=', False), ('max_guests', '>=', n)]
        if destination:
            domain += ['|', '|', ('name', 'ilike', destination), ('area', 'ilike', destination),
                       ('address', 'ilike', destination)]
        if property_type:
            domain.append(('property_type', '=', property_type))
        props = Prop.search(domain)
        dates_ok = bool(d1 and d2 and d2 > d1)
        if dates_ok:
            props = props.filtered(lambda p: p.is_available(d1, d2))
        nights = (d2 - d1).days if dates_ok else 0
        markers = [{'id': p.id, 'name': p.name, 'lat': p.latitude, 'lng': p.longitude,
                    'price': '%s %s' % (int(p.base_price), p.currency_id.name)}
                   for p in props if p.latitude and p.longitude]
        return request.render('sukoon_booking.search_page', {
            'props': props, 'destination': destination, 'property_type': property_type,
            'check_in': check_in, 'check_out': check_out, 'guests': n,
            'nights': nights, 'dates_ok': dates_ok,
            'markers_json': json.dumps(markers),
            'types': Prop._fields['property_type'].selection,
            'today': fields.Date.context_today(Prop),
        })

    @http.route('/sukoon/property/<int:prop_id>', type='http', auth='public', website=True)
    def property_page(self, prop_id, check_in='', check_out='', guests='1', error='', **kw):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop or prop.state != 'active':
            raise request.not_found()
        d1, d2 = _date(check_in), _date(check_out)
        quote = free = None
        if d1 and d2 and d2 > d1:
            free = prop.is_available(d1, d2)
            quote = request.env['sukoon.reservation'].sudo().quote(prop, d1, d2)
        return request.render('sukoon_booking.property_page', {
            'prop': prop, 'check_in': check_in, 'check_out': check_out, 'guests': _int(guests),
            'quote': quote, 'free': free, 'error': error,
            'today': fields.Date.context_today(prop),
        })

    # ------------------------------------------------------------------
    # Make Reservation
    # ------------------------------------------------------------------
    @http.route('/sukoon/reserve', type='http', auth='public', website=True, methods=['POST'])
    def reserve(self, property_id, check_in, check_out, guests, name, email, phone='', **kw):
        env = request.env
        prop = env['sukoon.property'].sudo().browse(_int(property_id)).exists()
        if not prop:
            raise request.not_found()
        partner = env['res.partner'].sudo().search([('email', '=ilike', email)], limit=1)
        if not partner:
            partner = env['res.partner'].sudo().create({'name': name, 'email': email, 'phone': phone})
        try:
            res = env['sukoon.reservation'].sudo().create_hold(
                prop, partner, _date(check_in), _date(check_out), _int(guests))
        except UserError as exc:
            return request.redirect('/sukoon/property/%s?check_in=%s&check_out=%s&guests=%s&error=%s' % (
                prop.id, _q(check_in), _q(check_out), _q(guests), _q(exc)))
        return request.redirect('/sukoon/reservation/%s?access_token=%s' % (res.id, res.access_token))

    def _reservation(self, rid, token):
        res = request.env['sukoon.reservation'].sudo().browse(rid).exists()
        if not res or not token or not consteq(res.access_token or '', token):
            raise request.not_found()
        return res

    @http.route('/sukoon/reservation/<int:rid>', type='http', auth='public', website=True)
    def reservation_page(self, rid, access_token=None, msg='', error='', **kw):
        res = self._reservation(rid, access_token)
        return request.render('sukoon_booking.reservation_page', {
            'res': res, 'token': access_token, 'msg': msg, 'error': error,
            'simulated': request.env['sukoon.payment.service'].sudo().is_simulated(),
            'is_live': res.state == 'held' and res.is_before_expiry(),
        })

    @http.route('/sukoon/reservation/<int:rid>/cancel', type='http', auth='public', website=True, methods=['POST'])
    def reservation_cancel(self, rid, access_token=None, **kw):
        res = self._reservation(rid, access_token)
        base = '/sukoon/reservation/%s?access_token=%s' % (rid, access_token)
        try:
            res.action_cancel()
        except UserError as exc:
            return request.redirect(base + '&error=' + _q(exc))
        return request.redirect(base + '&msg=' + _q(_('Booking has been cancelled and your hold has been released')))

    @http.route('/sukoon/reservation/<int:rid>/confirm', type='http', auth='public', website=True, methods=['POST'])
    def reservation_confirm(self, rid, access_token=None, signature='', agree='', **kw):
        res = self._reservation(rid, access_token)
        base = '/sukoon/reservation/%s?access_token=%s' % (rid, access_token)
        if not agree:
            return request.redirect(base + '&error=' + _q(_('Please tick the box to agree to the rental agreement.')))
        try:
            booking = res.action_confirm(signature)
        except UserError as exc:
            return request.redirect(base + '&error=' + _q(exc))
        return request.redirect('/sukoon/booking/%s?access_token=%s&msg=%s' % (
            booking.id, booking.access_token, _q(_('Your booking is confirmed. Payment received.'))))

    # ------------------------------------------------------------------
    # Confirmed booking: modify / cancel / pay
    # ------------------------------------------------------------------
    def _booking(self, bid, token):
        b = request.env['sukoon.booking'].sudo().browse(bid).exists()
        if not b or not token or not consteq(b.access_token or '', token):
            raise request.not_found()
        return b

    @http.route('/sukoon/booking/<int:bid>', type='http', auth='public', website=True)
    def booking_page(self, bid, access_token=None, msg='', error='', **kw):
        b = self._booking(bid, access_token)
        return request.render('sukoon_booking.booking_page', {
            'b': b, 'token': access_token, 'msg': msg, 'error': error,
            'last_cancel': b.last_cancellation_date(),
            'today': fields.Date.context_today(b),
        })

    def _booking_action(self, bid, token, func, ok_msg):
        b = self._booking(bid, token)
        base = '/sukoon/booking/%s?access_token=%s' % (bid, token)
        try:
            func(b)
        except UserError as exc:
            return request.redirect(base + '&error=' + _q(exc))
        return request.redirect(base + '&msg=' + _q(ok_msg))

    @http.route('/sukoon/booking/<int:bid>/modify', type='http', auth='public', website=True, methods=['POST'])
    def booking_modify(self, bid, access_token=None, check_in='', check_out='', guests='1', **kw):
        return self._booking_action(
            bid, access_token,
            lambda b: b.request_modification(_date(check_in), _date(check_out), _int(guests)),
            _('Modification requested. The receptionist will review it.'))

    @http.route('/sukoon/booking/<int:bid>/pay', type='http', auth='public', website=True, methods=['POST'])
    def booking_pay(self, bid, access_token=None, **kw):
        return self._booking_action(bid, access_token, lambda b: b.pay_additional(),
                                    _('Payment received and your booking is updated.'))

    @http.route('/sukoon/booking/<int:bid>/cancel', type='http', auth='public', website=True, methods=['POST'])
    def booking_cancel(self, bid, access_token=None, reason='', accept='', **kw):
        return self._booking_action(
            bid, access_token, lambda b: b.request_cancellation(reason, bool(accept)),
            _('Your cancellation request was submitted.') if accept else _('Request closed.'))

    # ------------------------------------------------------------------
    # iCal feed (Update availability on Airbnb / Booking.com)
    # ------------------------------------------------------------------
    @http.route('/sukoon/ical/<string:token>.ics', type='http', auth='public', csrf=False)
    def ical(self, token, **kw):
        prop = request.env['sukoon.property'].sudo().search([('ical_token', '=', token)], limit=1)
        if not prop:
            raise request.not_found()
        return request.make_response(prop.ical_export(), headers=[
            ('Content-Type', 'text/calendar; charset=utf-8'),
            ('Content-Disposition', 'inline; filename="%s.ics"' % prop.id)])

    @http.route('/sukoon/img/<int:prop_id>', type='http', auth='public')
    def property_image(self, prop_id, **kw):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop or not prop.image:
            raise request.not_found()
        stream = request.env['ir.binary']._get_image_stream_from(prop, 'image', width=1600, height=1200)
        return stream.get_response(max_age=3600)
