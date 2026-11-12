from odoo import _, fields, models


class SukoonInspection(models.Model):
    _name = 'sukoon.inspection'
    _description = 'Property inspection'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    property_id = fields.Many2one('sukoon.property', required=True, ondelete='cascade')
    date = fields.Date(default=fields.Date.context_today)
    inspector_id = fields.Many2one('res.users', default=lambda s: s.env.user)
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Passed'), ('fail', 'Failed')],
                              default='pending', tracking=True)
    notes = fields.Text()

    def action_pass(self):
        self.write({'result': 'pass'})

    def action_fail(self):
        self.write({'result': 'fail'})
