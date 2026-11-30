from datetime import timedelta

from markupsafe import escape

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .website import GUEST_SITE


class SukoonReservation(models.Model):
    """A temporary hold: dates are blocked and a deposit is held (not charged)."""
    _name = 'sukoon.reservation'
    _description = 'Sukoon Reservation (temporary hold)'
    _inherit = ['mail.thread', 'portal.mixin']
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    property_id = fields.Many2one('sukoon.property', required=True, tracking=True)
    guest_id = fields.Many2one('res.partner', string='Guest', required=True, tracking=True)
    date_from = fields.Date(string='Check-in', required=True)
    date_to = fields.Date(string='Check-out', required=True)
    nights = fields.Integer(compute='_compute_nights', store=True)
    guests = fields.Integer(default=1)
    currency_id = fields.Many2one(related='property_id.currency_id', store=True)
    total_price = fields.Monetary()
    deposit_amount = fields.Monetary(help='Amount held on the guest card. It is not charged.')
    state = fields.Selection([
        ('held', 'Placed on hold'), ('confirmed', 'Confirmed'),
        ('expired', 'Expired'), ('cancelled', 'Cancelled'),
    ], default='held', tracking=True)
    hold_expiry = fields.Datetime()
    hold_payment_id = fields.Char(string='Deposit hold reference', readonly=True)
    hold_status = fields.Selection([
        ('none', 'None'), ('authorized', 'Held on card'),
        ('released', 'Released'), ('captured', 'Used'),
    ], default='none', tracking=True)
    booking_id = fields.Many2one('sukoon.booking', readonly=True)
    # the card the deposit is held on: only the brand and last 4 digits are kept (the full number never reaches Odoo)
    card_brand = fields.Char(readonly=True)
    card_last4 = fields.Char(string='Card ending', readonly=True)

    @api.depends('date_from', 'date_to')
    def _compute_nights(self):
        for rec in self:
            rec.nights = (rec.date_to - rec.date_from).days if rec.date_from and rec.date_to else 0

    def _compute_access_url(self):
        super()._compute_access_url()
        for rec in self:
            rec.access_url = '/sukoon/reservation/%s' % rec.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('sukoon.reservation') or 'New'
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Make Reservation
    # ------------------------------------------------------------------
    @api.model
    def quote(self, prop, date_from, date_to):
        nights = (date_to - date_from).days
        total = nights * prop.base_price
        percent = int(self.env['sukoon.util'].param('sukoon.deposit_percent') or 20)
        return {'nights': nights, 'total': total, 'deposit': round(total * percent / 100.0, 2)}

    @api.model
    def create_hold(self, prop, guest, date_from, date_to, guests, card=None):
        """Check dates -> hold the deposit (no charge) -> block dates -> save the reservation -> email the guest.
        `card` = {'brand': 'Visa', 'last4': '4242'}: the card the guest entered for the deposit."""
        card = card or {}
        prop = prop.sudo()
        today = fields.Date.context_today(self)
        if not date_from or not date_to or date_to <= date_from:
            raise UserError(_('Check-out must be after check-in.'))
        if date_from < today:
            raise UserError(_('Check-in cannot be in the past.'))
        if not prop.is_bookable():
            raise UserError(_('This property cannot be booked right now.'))
        if guests < 1 or guests > prop.max_guests:
            raise UserError(_('This property sleeps up to %s guests.', prop.max_guests))
        if not prop.is_available(date_from, date_to):
            raise UserError(_('Sorry, the property is unavailable for those dates.'))
        q = self.quote(prop, date_from, date_to)
        hours = int(self.env['sukoon.util'].param('sukoon.hold_hours') or 24)
        try:
            hold = self.env['sukoon.payment.service'].authorize(
                q['deposit'], prop.currency_id.name or 'AED',
                'Deposit hold - %s (%s to %s)' % (prop.name, date_from, date_to))
        except UserError as exc:
            # statechart: AuthorizingDeposit --[deposit declined]--> Cancelled (no dates are blocked)
            declined = self.sudo().create({
                'property_id': prop.id, 'guest_id': guest.id, 'date_from': date_from, 'date_to': date_to,
                'guests': guests, 'total_price': q['total'], 'deposit_amount': q['deposit'], 'state': 'cancelled'})
            declined.message_post(body=_('Deposit declined: %s', exc))
            reason = str(exc.args[0]) if exc.args else ''
            if reason.startswith('Payment service unreachable'):
                raise UserError(_('Payment service unreachable. The deposit could not be placed, '
                                  'so the dates were not held. Please try again later.'))
            raise UserError(_('Payment failed: %s. The deposit could not be placed, so the dates were not held.',
                              reason.split(':', 1)[-1].strip()))
        res = self.sudo().create({
            'property_id': prop.id, 'guest_id': guest.id,
            'date_from': date_from, 'date_to': date_to, 'guests': guests,
            'total_price': q['total'], 'deposit_amount': q['deposit'],
            'hold_payment_id': hold['id'], 'hold_status': 'authorized',
            'hold_expiry': fields.Datetime.now() + timedelta(hours=hours),
            'card_brand': card.get('brand') or False, 'card_last4': card.get('last4') or False,
        })
        prop.block_dates(date_from, date_to, 'reservation', res)
        res._portal_ensure_token()
        res.message_post(body=_('Deposit of %(amt)s held on the guest card (not charged). Dates blocked until %(exp)s.',
                                amt=q['deposit'], exp=res.hold_expiry))
        res._email_guest_hold()
        return res

    # ------------------------------------------------------------------
    # Cancel Reservation / expiry
    # ------------------------------------------------------------------
    def is_before_expiry(self):
        self.ensure_one()
        return bool(self.hold_expiry and self.hold_expiry > fields.Datetime.now())

    def _release_hold(self):
        for rec in self:
            if rec.hold_status == 'authorized':
                self.env['sukoon.payment.service'].release(rec.hold_payment_id)
                rec.hold_status = 'released'
            rec.property_id.sudo().release_dates(rec)

    def action_cancel(self):
        for rec in self:
            if rec.state != 'held':
                raise UserError(_('Only a held reservation can be cancelled.'))
            if not rec.is_before_expiry():
                raise UserError(_('Reservation has expired and cannot be cancelled'))
            rec._release_hold()
            rec.state = 'cancelled'
            rec.message_post(body=_('Reservation cancelled. The deposit hold was released, no funds were charged.'))
        return True

    @api.model
    def _cron_expire_holds(self):
        expired = self.search([('state', '=', 'held'), ('hold_expiry', '<', fields.Datetime.now())])
        for rec in expired:
            rec._release_hold()
            rec.state = 'expired'
            self.env['sukoon.notify'].send(
                rec.guest_id, _('Your reservation has expired'),
                _('Your hold on %(prop)s (%(ref)s) expired and the dates were released.',
                  prop=rec.property_id.name, ref=rec.name), record=rec)
        return len(expired)

    # ------------------------------------------------------------------
    # Confirm Booking (payment + rental agreement)
    # ------------------------------------------------------------------
    def action_confirm(self, signed_by):
        self.ensure_one()
        if self.state != 'held':
            raise UserError(_('This reservation can no longer be confirmed.'))
        if not self.is_before_expiry():
            # statechart: PlacedOnHold --confirmReservation [isBeforeExpiry == false]--> Expired
            self._release_hold()
            self.state = 'expired'
            raise UserError(_('Reservation has expired and cannot be confirmed'))
        if not (signed_by or '').strip():
            raise UserError(_('Please agree to and sign the rental agreement first.'))
        pay = self.env['sukoon.payment.service'].charge(
            self.total_price, self.currency_id.name or 'AED',
            'Booking %s - %s' % (self.name, self.property_id.name))
        self._release_hold()  # the deposit hold is replaced by the real payment
        booking = self.env['sukoon.booking'].sudo().create({
            'reservation_id': self.id, 'property_id': self.property_id.id,
            'guest_id': self.guest_id.id, 'date_from': self.date_from, 'date_to': self.date_to,
            'guests': self.guests, 'total_price': self.total_price,
            'payment_id': pay['id'], 'signed_by': signed_by.strip(),
            'signed_on': fields.Datetime.now(),
        })
        self.property_id.sudo().block_dates(self.date_from, self.date_to, 'booking', booking)
        self.write({'state': 'confirmed', 'booking_id': booking.id})
        booking._portal_ensure_token()
        booking.message_post(body=_('Booking confirmed. Payment %s received, rental agreement signed by %s.',
                                    pay['id'], signed_by))
        self._email_guest_confirmed(booking)
        return booking

    # ------------------------------------------------------------------
    # Emails to the guest (sent straight away, from the company email: Settings > Companies)
    # ------------------------------------------------------------------
    def _guest_link(self, path):
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
        return '%s%s#%s' % (base, GUEST_SITE, path)

    def _dubai_time(self, dt):
        return fields.Datetime.context_timestamp(self.with_context(tz='Asia/Dubai'), dt).strftime('%d %b %Y, %I:%M %p')

    def _send_guest_email(self, subject, rows, intro, button, link, record, attachments=None):
        """Builds a simple branded email and sends it now. If no outgoing mail server is set up, Odoo keeps the
        email as failed (Settings > Technical > Emails) and the booking flow carries on as normal."""
        guest = self.guest_id
        if not guest.email:
            return False
        company = self.env.company
        table = ''.join('<tr><td style="padding:6px 14px 6px 0;color:#93346a">%s</td><td style="padding:6px 0"><b>%s</b></td></tr>'
                        % (escape(k), escape(v)) for k, v in rows)
        body = (
            '<div style="font-family:Arial,sans-serif;color:#3a1530;max-width:560px">'
            '<h2 style="font-family:Georgia,serif;font-weight:normal">%s</h2><p>Hi %s,</p><p>%s</p>'
            '<table style="border-collapse:collapse;margin:14px 0">%s</table>'
            '<p><a href="%s" style="display:inline-block;background:#E4B7B0;color:#3a1530;padding:12px 22px;'
            'text-decoration:none;font-weight:bold;letter-spacing:.1em;text-transform:uppercase;'
            'border-radius:0 18px 0 18px">%s</a></p>'
            '<p style="color:#6d4a5f;font-size:13px">Sukoon · Holiday homes in Dubai · %s</p></div>'
        ) % (escape(subject), escape(guest.name or 'there'), escape(intro), table, escape(link), escape(button),
             escape(company.email or ''))
        mail = self.env['mail.mail'].sudo().create({
            'subject': subject, 'body_html': body, 'email_to': guest.email_formatted,
            'email_from': company.email_formatted, 'reply_to': company.email_formatted,
            'model': record._name, 'res_id': record.id, 'auto_delete': False,
        })
        for data, filename in (attachments or []):            # e.g. the booking confirmation PDF
            att = self.env['ir.attachment'].sudo().create({
                'name': filename, 'raw': data, 'mimetype': 'application/pdf', 'res_model': record._name, 'res_id': record.id})
            mail.attachment_ids = [(4, att.id)]
        mail.send()
        record.message_post(body=_('Email "%(subj)s" sent to %(to)s.', subj=subject, to=guest.email))
        return mail

    def _email_guest_hold(self):
        for rec in self:
            card = ('%s ending %s' % (rec.card_brand or 'Card', rec.card_last4)) if rec.card_last4 else 'your card'
            rec._send_guest_email(
                _('Your dates at %s are held', rec.property_id.name),
                [(_('Reservation'), rec.name), (_('Property'), rec.property_id.name),
                 (_('Dates'), '%s to %s (%s nights)' % (rec.date_from.strftime('%d %b %Y'), rec.date_to.strftime('%d %b %Y'), rec.nights)),
                 (_('Guests'), rec.guests), (_('Total'), '%s %s' % (rec.currency_id.name or 'AED', '{:,.2f}'.format(rec.total_price))),
                 (_('Deposit held'), '%s %s on %s (not charged)' % (rec.currency_id.name or 'AED', '{:,.2f}'.format(rec.deposit_amount), card)),
                 (_('Held until'), '%s (Dubai time)' % rec._dubai_time(rec.hold_expiry))],
                _('A refundable deposit is held on your card. You are not charged until you confirm. '
                  'Sign the rental agreement and pay before the hold ends to confirm your stay.'),
                _('Sign & pay'), rec._guest_link('/reservation/%s/%s' % (rec.id, rec.access_token)), rec)

    def _email_guest_confirmed(self, booking):
        self.ensure_one()
        b = booking
        self._send_guest_email(
            _('Booking %s confirmed', b.name),
            [(_('Booking'), b.name), (_('Property'), b.property_id.name),
             (_('Dates'), '%s to %s' % (b.date_from.strftime('%d %b %Y'), b.date_to.strftime('%d %b %Y'))),
             (_('Guests'), b.guests), (_('Total paid'), '%s %s' % (b.currency_id.name or 'AED', '{:,.2f}'.format(b.total_price))),
             (_('Payment reference'), b.payment_id), (_('Signed by'), b.signed_by)],
            _('Thank you, your stay is confirmed. The deposit hold on your card has been released. '
              'Your booking confirmation is attached.'),
            _('View my booking'), self._guest_link('/booking/%s/%s' % (b.id, b.access_token)), b,
            attachments=[pdf] if (pdf := b._confirmation_pdf()) else None)

