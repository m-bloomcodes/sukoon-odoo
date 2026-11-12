from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SukoonPermit(models.Model):
    _name = 'sukoon.permit'
    _description = 'DTCM Holiday Home Permit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date, id'

    property_id = fields.Many2one('sukoon.property', required=True, ondelete='cascade', tracking=True)
    name = fields.Char(string='Permit number', tracking=True)
    issue_date = fields.Date(tracking=True)
    expiry_date = fields.Date(tracking=True)
    document = fields.Binary(string='Permit document', attachment=True)
    document_name = fields.Char()
    state = fields.Selection([
        ('submitted', 'Submitted to DTCM'), ('approved', 'Approved'),
        ('rejected', 'Rejected'), ('revoked', 'Revoked'), ('expired', 'Expired'),
    ], default='submitted', tracking=True)
    decision_note = fields.Text(tracking=True)
    reminder_days = fields.Integer(string='Remind before expiry (days)', default=30)
    last_reminder = fields.Date(readonly=True)
    days_left = fields.Integer(compute='_compute_days_left')
    ai_summary = fields.Text(string='AI scan result', readonly=True)

    @api.depends('expiry_date')
    def _compute_days_left(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.days_left = (rec.expiry_date - today).days if rec.expiry_date else 0

    @api.depends('name', 'property_id.name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s – %s' % (rec.name or _('(no number)'), rec.property_id.name)

    # ---- DTCM decision -------------------------------------------------
    def record_decision(self, decision, note=None, permit_number=None, expiry_date=None):
        """decision in approve / reject / revoke (recordDTCMDecision)."""
        self.ensure_one()
        if decision == 'approve':
            if self.state not in ('submitted', 'expired'):
                raise UserError(_('Only submitted permits can be approved.'))
            number = permit_number or self.name
            expiry = expiry_date or self.expiry_date
            if not number or not expiry:
                raise UserError(_('Permit number and expiry date are required to approve.'))
            self.write({'state': 'approved', 'name': number, 'expiry_date': expiry,
                        'decision_note': note})
            self.property_id.action_unflag()
        elif decision == 'reject':
            if self.state != 'submitted':
                raise UserError(_('Only submitted permits can be rejected.'))
            if not note:
                raise UserError(_('A reason is required when rejecting.'))
            self.write({'state': 'rejected', 'decision_note': note})
        elif decision == 'revoke':
            if self.state != 'approved':
                raise UserError(_('Only approved permits can be revoked.'))
            self.write({'state': 'revoked', 'decision_note': note})
            self.property_id.action_flag()
            if self.property_id.state == 'active':
                self.property_id.action_deactivate()
        else:
            raise UserError(_('Unknown decision.'))
        self.property_id._notify_owner(
            _('DTCM decision: %s', dict(self._fields['state'].selection)[self.state]),
            _('Permit for "%(p)s": %(s)s. %(n)s', p=self.property_id.name,
              s=dict(self._fields['state'].selection)[self.state], n=note or ''))
        return True

    # ---- renewal reminders ---------------------------------------------
    @api.model
    def _cron_permit_reminders(self):
        today = fields.Date.context_today(self)
        notify = self.env['sukoon.notify']
        group = self.env.ref('sukoon_core.group_compliance').sudo()
        admins = group.all_user_ids.partner_id
        for permit in self.search([('state', '=', 'approved'), ('expiry_date', '!=', False)]):
            left = (permit.expiry_date - today).days
            if left < 0:
                permit.write({'state': 'expired'})
                permit.property_id.action_flag()
                notify.send(permit.property_id.owner_id | admins, _('Permit expired'),
                            _('The permit for "%s" has expired. Please renew it.', permit.property_id.name),
                            record=permit)
            elif left <= permit.reminder_days and permit.last_reminder != today:
                permit.last_reminder = today
                notify.send(permit.property_id.owner_id | admins, _('Permit renewal reminder'),
                            _('The permit for "%(p)s" expires in %(d)s days (%(e)s).',
                              p=permit.property_id.name, d=left, e=permit.expiry_date),
                            record=permit)
                permit.activity_schedule('mail.mail_activity_data_todo',
                                         date_deadline=permit.expiry_date - timedelta(days=7),
                                         summary=_('Renew DTCM permit'))
        return True

    def action_scan_document(self):
        for rec in self:
            rec.env['sukoon.ai.scan'].scan_permit(rec)
        return True
