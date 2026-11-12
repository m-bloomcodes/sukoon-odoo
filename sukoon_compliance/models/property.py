from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SukoonProperty(models.Model):
    _inherit = 'sukoon.property'

    permit_ids = fields.One2many('sukoon.permit', 'property_id')
    inspection_ids = fields.One2many('sukoon.inspection', 'property_id')
    permit_id = fields.Many2one('sukoon.permit', compute='_compute_permit', string='Current permit')
    permit_state = fields.Selection(selection=[('submitted','Submitted'),('approved','Approved'),('rejected','Rejected'),('revoked','Revoked'),('expired','Expired')], compute='_compute_permit', string='Permit status')
    permit_expiry = fields.Date(compute='_compute_permit', string='Permit expiry')

    @api.depends('permit_ids.state', 'permit_ids.expiry_date')
    def _compute_permit(self):
        for rec in self:
            rec.permit_id = rec.permit_ids.sorted('id', reverse=True)[:1]
            rec.permit_state = rec.permit_id.state
            rec.permit_expiry = rec.permit_id.expiry_date

    def action_approve(self):
        """Listing review: needs an approved DTCM permit and a passed inspection."""
        for rec in self:
            if not rec.permit_id or rec.permit_id.state != 'approved':
                raise UserError(_('"%s" has no approved DTCM permit yet.', rec.name))
            if rec.inspection_ids and not any(i.result == 'pass' for i in rec.inspection_ids):
                raise UserError(_('"%s" has no passed inspection.', rec.name))
        return super().action_approve()

    def action_request_inspection(self):
        for rec in self:
            self.env['sukoon.inspection'].create({'property_id': rec.id})
        return True
