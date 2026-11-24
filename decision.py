import base64

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PermitSubmit(models.TransientModel):
    """Mark as submitted / Resubmit / Renew: the admin applied on the DTCM portal."""
    _name = 'sukoon.permit.submit'
    _description = 'Submit permit application to DTCM'

    permit_id = fields.Many2one('sukoon.permit', required=True)
    permit_state = fields.Selection(related='permit_id.state')
    application_ref = fields.Char(string='DTCM application no.', required=True)
    submitted_date = fields.Date(string='Submitted on', required=True, default=fields.Date.context_today)

    def action_confirm(self):
        self.ensure_one()
        self.permit_id.submit_application(self.application_ref, self.submitted_date)
        return {'type': 'ir.actions.act_window_close'}


class PermitDecision(models.TransientModel):
    """recordDTCMDecision: approve (upload approval, AI reads it) or reject (reason)."""
    _name = 'sukoon.permit.decision'
    _description = 'Record DTCM decision'

    permit_id = fields.Many2one('sukoon.permit', required=True)
    permit_state = fields.Selection(related='permit_id.state')
    decision = fields.Selection([('approve', 'Approved'), ('reject', 'Rejected')],
                                string='DTCM decision', required=True, default='approve')
    document = fields.Binary(string='DTCM approval document')
    document_name = fields.Char()
    permit_number = fields.Char()
    issue_date = fields.Date()
    expiry_date = fields.Date()
    ai_note = fields.Char(string='AI scan', readonly=True)
    note = fields.Text()

    @api.onchange('document')
    def _onchange_document(self):
        """As soon as the approval is uploaded, the AI fills in number and dates for the admin to check."""
        if not self.document:
            self.ai_note = False
            return
        wrong = self.env['sukoon.document'].check_kind('permit', base64.b64decode(self.document))
        if wrong:
            self.ai_note = wrong
            return
        data = self.env['sukoon.ai.scan'].extract(self.document, self.document_name) or {}
        found = []
        if data.get('permit_number'):
            self.permit_number = data['permit_number']
            found.append(_('permit number'))
        for key in ('issue_date', 'expiry_date'):
            if data.get(key):
                try:
                    self[key] = fields.Date.to_date(data[key])
                    found.append(self._fields[key].string.lower())
                except (ValueError, TypeError):
                    pass
        self.ai_note = (_('Filled in: %s. Please check before confirming.', ', '.join(found)) if found
                        else _('Could not read the document. Please enter the details by hand.'))

    def action_confirm(self):
        self.ensure_one()
        if self.decision == 'approve' and self.document:
            wrong = self.env['sukoon.document'].check_kind('permit', base64.b64decode(self.document))
            if wrong:
                raise UserError(wrong)
        self.permit_id.record_decision(
            self.decision, self.note, self.permit_number, self.expiry_date,
            issue_date=self.issue_date, document=self.document, document_name=self.document_name)
        return {'type': 'ir.actions.act_window_close'}


class PermitRevoke(models.TransientModel):
    _name = 'sukoon.permit.revoke'
    _description = 'Revoke DTCM permit'

    permit_id = fields.Many2one('sukoon.permit', required=True)
    reason = fields.Text(required=True)
    revoke_date = fields.Date(string='Revoked on', required=True, default=fields.Date.context_today)
    document = fields.Binary(string='DTCM notice (optional)')
    document_name = fields.Char()

    def action_confirm(self):
        self.ensure_one()
        self.permit_id.action_revoke(self.reason, self.revoke_date, self.document, self.document_name)
        return {'type': 'ir.actions.act_window_close'}
