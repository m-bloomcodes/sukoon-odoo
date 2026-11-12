from odoo import fields, models


class SukoonPropertyReject(models.TransientModel):
    _name = 'sukoon.property.reject'
    _description = 'Reject a property listing'

    property_id = fields.Many2one('sukoon.property', required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.property_id.action_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
