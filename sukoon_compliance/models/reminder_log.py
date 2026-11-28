from odoo import _, api, fields, models


class SukoonPermitReminder(models.Model):
    """One row per renewal reminder that was sent (or failed) – shown on the Reminder log page."""
    _name = 'sukoon.permit.reminder'
    _description = 'Permit renewal reminder log'
    _order = 'sent_on desc, id desc'

    permit_id = fields.Many2one('sukoon.permit', required=True, ondelete='cascade')
    property_id = fields.Many2one(related='permit_id.property_id', store=True)
    owner_id = fields.Many2one(related='permit_id.owner_id', store=True)
    days_before = fields.Integer(string='Reminder (days before expiry)')
    days_left = fields.Integer(string='Days left when sent')
    expiry_date = fields.Date(string='Expiry date when sent')
    channel = fields.Selection([('email', 'Email')], default='email', required=True)
    recipient_ids = fields.Many2many('res.partner', string='Sent to')
    sent_on = fields.Datetime(default=fields.Datetime.now, required=True)
    status = fields.Selection([('sent', 'Sent'), ('failed', 'Failed')], required=True, default='sent')
    error = fields.Char()

    def action_resend(self):
        for rec in self.filtered(lambda r: r.status == 'failed'):
            rec.permit_id._send_reminder(rec.days_before, log=rec)
        return True

    # ---- data for the Reminder log page ----
    @api.model
    def get_log_data(self):
        rows = []
        for rec in self.search([], limit=300):
            permit = rec.permit_id
            left = rec.days_left  # what was true when the reminder was sent
            expiry = rec.expiry_date or permit.expiry_date
            renewed = bool(rec.expiry_date and permit.expiry_date and permit.expiry_date > rec.expiry_date)
            rows.append({
                'id': rec.id,
                'permit_id': permit.id,
                'property': permit.property_id.name or '',
                'owner': permit.owner_id.name or '',
                'permit_no': permit.name or '',
                'due': (_('Expired') if left < 0 else _('Expires today') if left == 0 else
                        _('Expires in %s days', left)),
                'reminder': (_('on %(e)s · %(d)s-day reminder', e=expiry, d=rec.days_before) if expiry
                             else _('%s-day reminder', rec.days_before)),
                'renewed': renewed,
                'new_expiry': fields.Date.to_string(permit.expiry_date) if renewed else '',
                'sent_on': fields.Datetime.to_string(fields.Datetime.context_timestamp(self, rec.sent_on))[:16],
                'recipients': ', '.join(rec.recipient_ids.mapped('name')),
                'channel': dict(self._fields['channel'].selection)[rec.channel],
                'status': rec.status,
                'error': rec.error or '',
            })
        return {
            'user': self.env.user.name,
            'counts': {'all': len(rows),
                       'sent': sum(r['status'] == 'sent' for r in rows),
                       'failed': sum(r['status'] == 'failed' for r in rows)},
            'rows': rows,
        }


class SukoonOwnerNotice(models.Model):
    """Notices the owner sees on his "My properties" board when a permit changes."""
    _name = 'sukoon.owner.notice'
    _description = 'Owner notice'
    _order = 'create_date desc, id desc'

    partner_id = fields.Many2one('res.partner', string='Owner', required=True, ondelete='cascade', index=True)
    property_id = fields.Many2one('sukoon.property', ondelete='cascade')
    permit_id = fields.Many2one('sukoon.permit', ondelete='cascade')
    title = fields.Char(required=True)
    body = fields.Text()
    url = fields.Char(string='Link')
    level = fields.Selection([('success', 'Good news'), ('info', 'Info'), ('warning', 'Action needed'),
                              ('danger', 'Problem')], default='info', required=True)
    is_read = fields.Boolean(default=False)
