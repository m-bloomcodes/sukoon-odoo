from odoo import fields, models


class PermitDecision(models.TransientModel):
    _name = 'sukoon.permit.decision'
    _description = 'Record DTCM decision'

    permit_id = fields.Many2one('sukoon.permit', required=True)
    decision = fields.Selection([('approve', 'Approve'), ('reject', 'Reject'), ('revoke', 'Revoke')],
                                required=True, default='approve')
    permit_number = fields.Char()
    expiry_date = fields.Date()
    note = fields.Text()

    def action_confirm(self):
        self.ensure_one()
        self.permit_id.record_decision(self.decision, self.note, self.permit_number, self.expiry_date)
        return {'type': 'ir.actions.act_window_close'}
