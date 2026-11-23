import logging
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class SukoonPropertyStayTimes(models.Model):
    """Check-in and check-out times, shown on the booking confirmation."""
    _inherit = 'sukoon.property'

    checkin_time = fields.Char(string='Check-in from', default='15:00')
    checkout_time = fields.Char(string='Check-out until', default='11:00')


class SukoonBooking(models.Model):
    _name = 'sukoon.booking'
    _description = 'Sukoon Booking'
    _inherit = ['mail.thread', 'portal.mixin']
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    reservation_id = fields.Many2one('sukoon.reservation', readonly=True)
    property_id = fields.Many2one('sukoon.property', required=True, tracking=True)
    guest_id = fields.Many2one('res.partner', string='Guest', required=True, tracking=True)
    date_from = fields.Date(string='Check-in', required=True, tracking=True)
    date_to = fields.Date(string='Check-out', required=True, tracking=True)
    guests = fields.Integer(default=1)
    currency_id = fields.Many2one(related='property_id.currency_id', store=True)
    total_price = fields.Monetary()
    payment_id = fields.Char(string='Payment reference', readonly=True)
    signed_by = fields.Char(string='Rental agreement signed by', readonly=True)
    signed_on = fields.Datetime(readonly=True)
    # Booking statechart: Confirmed -> (Modification: AwaitingApproval -> AwaitingPayment) -> Confirmed,
    # Confirmed -> CheckedIn (check-in date) -> Completed (check-out date), Confirmed -> Cancelled.
    # A cancellation request waits on its own record (sukoon.cancellation); the booking stays Confirmed meanwhile.
    state = fields.Selection([
        ('confirmed', 'Confirmed'),
        ('modification_requested', 'Modification requested'),
        ('payment_due', 'Payment due'),
        ('checked_in', 'Checked in'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], default='confirmed', tracking=True)
    # modification request
    mod_date_from = fields.Date(string='Requested check-in')
    mod_date_to = fields.Date(string='Requested check-out')
    mod_guests = fields.Integer(string='Requested guests')
    amount_due = fields.Monetary(string='Additional amount due')
    pending_total = fields.Monetary()
    refund_amount = fields.Monetary(string='Refund to send (finance)')
    cancellation_ids = fields.One2many('sukoon.cancellation', 'booking_id')
    cancellation_pending = fields.Boolean(compute='_compute_cancellation_pending',
                                          string='Cancellation awaiting reception')
    refund_ids = fields.One2many('sukoon.refund', 'booking_id', string='Refunds')

    @api.depends('cancellation_ids.state')
    def _compute_cancellation_pending(self):
        for rec in self:
            rec.cancellation_pending = any(c.state == 'pending' for c in rec.cancellation_ids)

    def before_check_in(self):
        """A booking can only be modified or cancelled before its check-in date."""
        self.ensure_one()
        return fields.Date.context_today(self) < self.date_from

    def _request_refund(self, amount, reason):
        """payment.requestRefund: create a Refund for the finance officer to send."""
        for rec in self:
            if amount > 0:
                self.env['sukoon.refund'].sudo().create({
                    'booking_id': rec.id, 'amount': amount, 'reason': reason,
                    'payment_ref': rec.payment_id})

    def _compute_access_url(self):
        super()._compute_access_url()
        for rec in self:
            rec.access_url = '/sukoon/booking/%s' % rec.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('sukoon.booking') or 'New'
        return super().create(vals_list)

    def _notify_receptionists(self, subject, body):
        partners = self.env.ref('sukoon_core.group_receptionist').sudo().all_user_ids.partner_id
        for rec in self:
            self.env['sukoon.notify'].send(partners, subject, body, record=rec)

    # ------------------------------------------------------------------
    # Modify Booking (guest request -> receptionist review -> additional payment)
    # ------------------------------------------------------------------
    def request_modification(self, date_from, date_to, guests):
        self.ensure_one()
        if self.state != 'confirmed':
            raise UserError(_('Only a confirmed booking can be modified.'))
        if not self.before_check_in():
            raise UserError(_('A booking can only be modified before its check-in date.'))
        if self.cancellation_pending:
            raise UserError(_('This booking has a cancellation request waiting for reception.'))
        if not date_from or not date_to or date_to <= date_from:
            raise UserError(_('Check-out must be after check-in.'))
        if date_from < fields.Date.context_today(self):
            raise UserError(_('Check-in cannot be in the past.'))
        prop = self.property_id.sudo()
        if guests < 1 or guests > prop.max_guests:
            raise UserError(_('This property sleeps up to %s guests.', prop.max_guests))
        if not prop.is_available(date_from, date_to, exclude=self):
            raise UserError(_('Those dates are not available. Please pick other dates.'))
        self.write({'state': 'modification_requested', 'mod_date_from': date_from,
                    'mod_date_to': date_to, 'mod_guests': guests})
        self._notify_receptionists(
            _('Modification requested'),
            _('%(ref)s: new dates %(a)s to %(b)s for %(g)s guests.', ref=self.name,
              a=date_from, b=date_to, g=guests))
        return True

    def action_approve_modification(self):
        for rec in self:
            if rec.state != 'modification_requested':
                raise UserError(_('There is no modification request to approve.'))
            prop = rec.property_id.sudo()
            if not prop.is_available(rec.mod_date_from, rec.mod_date_to, exclude=rec):
                raise UserError(_('The requested dates are no longer available.'))
            prop.release_dates(rec)  # release old dates
            nights = (rec.mod_date_to - rec.mod_date_from).days
            new_total = nights * prop.base_price
            diff = new_total - rec.total_price
            rec.write({'date_from': rec.mod_date_from, 'date_to': rec.mod_date_to,
                       'guests': rec.mod_guests})
            prop.block_dates(rec.date_from, rec.date_to, 'booking', rec)  # block new dates
            if diff > 0:
                rec.write({'state': 'payment_due', 'amount_due': diff, 'pending_total': new_total})
                self.env['sukoon.notify'].send(rec.guest_id, _('Payment due'), _(
                    'Your modification was approved. Please pay the extra %s to finish.', diff), record=rec)
            else:
                vals = {'state': 'confirmed', 'total_price': new_total, 'amount_due': 0}
                if diff < 0:
                    vals['refund_amount'] = -diff
                    rec.message_post(body=_('Price went down: refund of %s sent to the finance officer.', -diff))
                rec.write(vals)
                if diff < 0:
                    rec._request_refund(-diff, 'modification')
                self.env['sukoon.notify'].send(rec.guest_id, _('Booking updated'),
                                               _('Your booking dates were updated.'), record=rec)
        return True

    def action_reject_modification(self):
        for rec in self:
            if rec.state != 'modification_requested':
                raise UserError(_('There is no modification request to reject.'))
            rec.write({'state': 'confirmed', 'mod_date_from': False, 'mod_date_to': False, 'mod_guests': 0})
            self.env['sukoon.notify'].send(rec.guest_id, _('Modification rejected'), _(
                'Your modification request was rejected. Your original dates are kept.'), record=rec)
        return True

    def pay_additional(self):
        """Additional Payment after an approved modification costs more."""
        self.ensure_one()
        if self.state != 'payment_due':
            raise UserError(_('No additional payment is due.'))
        pay = self.env['sukoon.payment.service'].charge(
            self.amount_due, self.currency_id.name or 'AED', 'Extra payment %s' % self.name)
        self.message_post(body=_('Additional payment of %(a)s received (%(p)s).', a=self.amount_due, p=pay['id']))
        self.write({'state': 'confirmed', 'total_price': self.pending_total, 'amount_due': 0})
        return True

    # ------------------------------------------------------------------
    # Request Booking Cancellation
    # ------------------------------------------------------------------
    def last_cancellation_date(self):
        self.ensure_one()
        return self.date_from - timedelta(days=self.property_id.cancellation_window)

    def check_cancellation_eligibility(self):
        """checkCancellationEligibility: before check-in and inside the property's cancellation window."""
        self.ensure_one()
        return self.before_check_in() and fields.Date.context_today(self) <= self.last_cancellation_date()

    def request_cancellation(self, reason, accepted_terms):
        self.ensure_one()
        if self.state != 'confirmed':
            raise UserError(_('Only a confirmed booking can be cancelled.'))
        if self.cancellation_pending:
            raise UserError(_('A cancellation request for this booking is already waiting for reception.'))
        if not self.check_cancellation_eligibility():
            raise UserError(_('Booking is not eligible for cancellation'))
        req = self.env['sukoon.cancellation'].sudo().create({
            'booking_id': self.id, 'reason': reason or '', 'state': 'draft'})
        if accepted_terms:
            req.state = 'pending'                 # the booking itself stays Confirmed until reception decides
            self._notify_receptionists(_('Cancellation requested'),
                                       _('%s: the guest requested a cancellation.', self.name))
        else:
            req.state = 'closed'
        return req

    def action_cancel_confirmed(self):
        """Called when the receptionist approves a cancellation: free the dates."""
        for rec in self:
            rec.property_id.sudo().release_dates(rec)
            rec.write({'state': 'cancelled', 'refund_amount': rec.total_price})
            rec._request_refund(rec.total_price, 'cancellation')
            self.env['sukoon.notify'].send(rec.guest_id, _('Cancellation approved'), _(
                'Your booking %s was cancelled and the dates were released.', rec.name), record=rec)
        return True

    # ------------------------------------------------------------------
    # Check-in / check-out dates (statechart: Confirmed -> CheckedIn -> Completed)
    # ------------------------------------------------------------------
    @api.model
    def _cron_update_stay_status(self):
        today = fields.Date.context_today(self)
        arriving = self.search([('state', '=', 'confirmed'), ('date_from', '<=', today), ('date_to', '>', today)])
        arriving.write({'state': 'checked_in'})
        leaving = self.search([('state', 'in', ('confirmed', 'checked_in')), ('date_to', '<=', today)])
        leaving.write({'state': 'completed'})
        return len(arriving) + len(leaving)

    @api.model
    def _sukoon_migrate_states(self):
        """One-off: bookings left in the old "Cancellation requested" state go back to Confirmed
        (their request is still pending on the cancellation record)."""
        self.env.cr.execute("UPDATE sukoon_booking SET state = 'confirmed' WHERE state IS NULL OR state = 'cancellation_requested'")
        return True


class SukoonBookingConfirmation(models.Model):
    """The booking confirmation (PDF): sent with the "booking confirmed" email, printable in the back office
    (Print > Booking confirmation) and downloadable from the guest's booking page."""
    _inherit = 'sukoon.booking'

    def _confirmation_link(self):
        self.ensure_one()
        return self.env['sukoon.reservation']._guest_link('/booking/%s/%s' % (self.id, self.access_token))

    def _confirmation_permit(self):
        """DTCM permit number, when the compliance module (UC2) is installed and the permit is valid."""
        self.ensure_one()
        prop = self.property_id
        if 'permit_ids' not in prop._fields:
            return ''
        permit = prop.permit_ids.filtered(lambda p: p.state in ('approved', 'expiring') and p.name)[:1]
        return permit.name or ''

    def _confirmation_pdf(self):
        """(pdf bytes, file name), or None if the PDF tool (wkhtmltopdf) is not available."""
        self.ensure_one()
        try:
            pdf, _type = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
                'sukoon_booking.action_report_booking_confirmation', self.ids)
        except Exception as e:  # noqa: BLE001 - the email still goes out, just without the PDF
            _logger.warning('Booking confirmation PDF not created for %s: %s', self.name, e)
            return None
        return pdf, 'Sukoon booking confirmation %s.pdf' % self.name
