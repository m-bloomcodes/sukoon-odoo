from odoo import fields, models


class SukoonProperty(models.Model):
    _inherit = 'sukoon.property'

    issue_ids = fields.One2many('sukoon.issue', 'property_id')
    issue_count = fields.Integer(compute='_compute_issue_count')
    report_url = fields.Char(compute='_compute_report_url', help='Encoded in the property QR code')
    readiness_status = fields.Selection([('ready', 'Ready'), ('not_ready', 'Not ready')],
                                        string='Readiness', default='ready')

    def _compute_issue_count(self):
        for rec in self:
            rec.issue_count = len(rec.issue_ids)

    def _compute_report_url(self):
        base = self.env['sukoon.util'].param('web.base.url') or ''
        for rec in self:
            rec.report_url = '%s/sukoon/report?property=%s' % (base, rec.id)

    def action_view_issues(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Issues', 'res_model': 'sukoon.issue',
                'view_mode': 'list,form', 'domain': [('property_id', '=', self.id)],
                'context': {'default_property_id': self.id}}

    def action_print_qr(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': '/sukoon/property/%s/qr' % self.id, 'target': 'new'}
