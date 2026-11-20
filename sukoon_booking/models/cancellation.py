from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SukoonCancellation(models.Model):
    _name = 'sukoon.cancellation'
    _description = 'Booking cancellation request'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    booking_id = fields.Many2one('sukoon.booking', required=True, ondelete='cascade')
    guest_id = fields.Many2one(related='booking_id.guest_id', store=True)
    reason = fields.Text()
    state = fields.Selection([
        ('draft', 'Draft'), ('pending', 'Pending Receptionist Approval'),
        ('approved', 'Approved'), ('rejected', 'Rejected'), ('closed', 'Closed'),
    ], default='draft', tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('sukoon.cancellation') or 'New'
        return super().create(vals_list)

    def action_approve(self):
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be approved.'))
            if not rec.booking_id.check_cancellation_eligibility():
                raise UserError(_('This booking is now outside its cancellation window. Please reject the request.'))
            rec.state = 'approved'
            rec.booking_id.action_cancel_confirmed()
        return True

    def action_reject(self):
        for rec in self:
            if rec.state != 'pending':
                raise UserError(_('Only pending requests can be rejected.'))
            rec.state = 'rejected'                 # the booking was never taken out of Confirmed
            self.env['sukoon.notify'].send(rec.guest_id, _('Cancellation rejected'), _(
                'Your cancellation request was rejected. Your booking stays confirmed.'), record=rec.booking_id)
        return True
