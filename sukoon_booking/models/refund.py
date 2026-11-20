from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SukoonRefund(models.Model):
    """Refund (Modification Review sequence): created by payment.requestRefund when an approved change costs less,
    or when a cancellation is approved. The finance officer sends it and marks it Sent."""
    _name = 'sukoon.refund'
    _description = 'Sukoon Refund'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    booking_id = fields.Many2one('sukoon.booking', required=True, readonly=True, ondelete='cascade')
    guest_id = fields.Many2one(related='booking_id.guest_id', store=True)
    currency_id = fields.Many2one(related='booking_id.currency_id', store=True)
    amount = fields.Monetary(required=True, readonly=True)
    reason = fields.Selection([('modification', 'Cheaper modification'), ('cancellation', 'Cancellation')],
                              required=True, readonly=True)
    payment_ref = fields.Char(string='Original payment', readonly=True)
    state = fields.Selection([('requested', 'Requested'), ('sent', 'Sent')], default='requested', tracking=True)
    sent_on = fields.Datetime(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('sukoon.refund') or 'New'
        refunds = super().create(vals_list)
        for r in refunds:
            r.booking_id.message_post(body=_('Refund %(r)s of %(a)s requested for the finance officer.', r=r.name, a=r.amount))
        return refunds

    def action_mark_sent(self):
        """initiateRefund: the finance officer has sent the money back."""
        for rec in self:
            if rec.state != 'requested':
                raise UserError(_('This refund was already sent.'))
            rec.write({'state': 'sent', 'sent_on': fields.Datetime.now()})
            self.env['sukoon.notify'].send(rec.guest_id, _('Refund sent'), _(
                'Your refund of %(a)s for booking %(b)s has been sent.', a=rec.amount, b=rec.booking_id.name),
                record=rec.booking_id)
        return True
