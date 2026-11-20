import json
import logging
import re
import uuid

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

KEYWORDS = {
    'housekeeping': ['dirty', 'clean', 'towel', 'linen', 'trash', 'stain', 'smell', 'sheets', 'dust'],
    'urgent': ['leak', 'flood', 'fire', 'smoke', 'gas', 'spark', 'no power', 'locked out', 'sewage'],
    'high': ['ac ', 'a/c', 'air condition', 'no water', 'broken lock', 'heater', 'fridge', 'door'],
}

BOARD_STATES = ['approved', 'assigned', 'resolved', 'closed']
PRIORITY_RANK = {'urgent': 0, 'high': 1, 'medium': 2, 'low': 3}

class SukoonIssue(models.Model):
    _name = 'sukoon.issue'
    _description = 'Maintenance / housekeeping issue'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'portal.mixin']
    _order = 'id desc'

    name = fields.Char(string='Reference', readonly=True, copy=False, default='New')
    title = fields.Char(required=True, tracking=True)
    description = fields.Text()
    photo = fields.Image(max_width=1280, max_height=1280)
    property_id = fields.Many2one('sukoon.property', required=True, tracking=True)
    owner_id = fields.Many2one(related='property_id.owner_id', store=True)
    reporter_name = fields.Char()
    reporter_email = fields.Char()
    reporter_partner_id = fields.Many2one('res.partner')
    category = fields.Selection([('maintenance', 'Maintenance'), ('housekeeping', 'Housekeeping')],
                                default='maintenance', required=True, tracking=True)
    priority = fields.Selection([('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('urgent', 'Urgent')],
                                default='medium', tracking=True)
    state = fields.Selection([
        ('reported', 'Reported'), ('in_review', 'Under review'), ('dismissed', 'Dismissed'),
        ('awaiting_owner', 'Awaiting owner approval'), ('owner_rejected', 'Cost rejected by owner'),
        ('approved', 'Approved'), ('assigned', 'Assigned'), ('resolved', 'Resolved'), ('closed', 'Closed'),
    ], default='reported', tracking=True)
    estimated_cost = fields.Monetary(currency_field='currency_id', tracking=True)
    approved_budget = fields.Monetary(currency_field='currency_id', readonly=True, tracking=True)
    currency_id = fields.Many2one('res.currency', default=lambda s: s.env.company.currency_id)
    owner_note = fields.Text()
    dismiss_reason = fields.Text()
    is_issue_valid = fields.Selection([('valid', 'Valid'), ('invalid', 'Not valid')],
                                    string='Issue check', tracking=True)
    assignee_id = fields.Many2one('res.users', string='Assigned to', tracking=True,
                                  domain=lambda s: [('group_ids', 'in', s.env.ref('sukoon_core.group_staff').id)])
    resolution_notes = fields.Text()
    owner_token = fields.Char(default=lambda s: uuid.uuid4().hex, copy=False)
    rating = fields.Selection([(str(i), '★' * i) for i in range(1, 6)], string='Guest rating')
    feedback = fields.Text(string='Guest feedback')
    ai_summary = fields.Char(string='AI triage', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('sukoon.issue') or 'New'
        recs = super().create(vals_list)
        for rec in recs:
            rec.triage()
            rec._notify_supervisors()
        return recs

    def _compute_access_url(self):
        super()._compute_access_url()
        for rec in self:
            rec.access_url = '/sukoon/issue/%s' % rec.id

    # ---- AI triage -------------------------------------------------------
    def triage(self):
        """Suggest category + priority from the text (Gemini if configured, keyword rules otherwise)."""
        for rec in self:
            text = ('%s. %s' % (rec.title or '', rec.description or '')).lower() + ' '
            data = rec._triage_ai(text)
            if not data:
                data = {'category': 'maintenance', 'priority': 'medium', 'reason': 'keyword rules'}
                if any(k in text for k in KEYWORDS['housekeeping']):
                    data['category'] = 'housekeeping'; data['priority'] = 'low'
                if any(k in text for k in KEYWORDS['high']):
                    data['priority'] = 'high'
                if any(k in text for k in KEYWORDS['urgent']):
                    data['priority'] = 'urgent'; data['category'] = 'maintenance'
            if data.get('category') in ('maintenance', 'housekeeping') and data.get('priority') in ('low', 'medium', 'high', 'urgent'):
                rec.write({'category': data['category'], 'priority': data['priority'],
                           'ai_summary': '%s / %s – %s' % (data['category'], data['priority'], data.get('reason', ''))})
        return True

    def _triage_ai(self, text):
        prompt = ('Triage this holiday-home issue report. Return ONLY JSON '
                  '{"category":"maintenance|housekeeping","priority":"low|medium|high|urgent","reason":"<8 words"}.\n\n' + text)
        return self.env['sukoon.ai'].ask_json(prompt)

    # ---- notifications ---------------------------------------------------
    def _notify_supervisors(self):
        for rec in self:
            xmlid = 'sukoon_core.group_%s_supervisor' % rec.category
            users = self.env.ref(xmlid).sudo().all_user_ids
            self.env['sukoon.notify'].send(users.partner_id, _('New issue %s', rec.name),
                                           _('%(t)s at %(p)s (%(pr)s)', t=rec.title, p=rec.property_id.name,
                                             pr=rec.priority), record=rec)

    # ---- workflow --------------------------------------------------------
    def _check(self, states):
        for rec in self:
            if rec.state not in states:
                raise UserError(_('Not allowed in state "%s".', dict(self._fields['state'].selection)[rec.state]))

    def action_start_review(self):
        self._check(['reported'])
        self.state = 'in_review'

    def check_issue_valid(self, is_valid):
        """checkIssueValid(): the supervisor records whether the reported issue is real."""
        self._check(['in_review'])
        self.write({'is_issue_valid': 'valid' if is_valid else 'invalid'})

    def action_mark_valid_btn(self):
        self.check_issue_valid(True)

    def action_mark_invalid_btn(self):
        self.check_issue_valid(False)

    def dismiss(self, reason):
        self._check(['reported', 'in_review'])
        if not reason:
            raise UserError(_('A reason is required to dismiss an issue.'))
        self.write({'state': 'dismissed', 'dismiss_reason': reason})
        for rec in self:
            if rec.reporter_partner_id:
                self.env['sukoon.notify'].send(
                    rec.reporter_partner_id,
                    _('Your issue %s was dismissed', rec.name),
                    _('Reason: %s', reason), record=rec)

    def action_dismiss_btn(self):
        """Dismiss button on the issue form: uses the reason typed in the form."""
        self.dismiss(self.dismiss_reason)

    def submit_estimate(self, cost):
        """Approve the issue + cost estimate. Housekeeping needs no owner approval."""
        self._check(['reported', 'in_review', 'owner_rejected'])
        for rec in self:
            if rec.category == 'housekeeping':
                rec.write({'state': 'approved', 'estimated_cost': cost})
                continue
            if not cost or cost <= 0:
                raise UserError(_('A cost estimate is required for maintenance issues.'))
            rec.write({'state': 'awaiting_owner', 'estimated_cost': cost})
            link = '%s/sukoon/issue/%s/owner?token=%s' % (
                self.env['sukoon.util'].param('web.base.url') or '', rec.id, rec.owner_token)
            rec.env['sukoon.notify'].send(rec.owner_id, _('Approval needed: %s', rec.name),
                                          _('Repair at "%(p)s" estimated at %(c)s. Review: %(l)s',
                                            p=rec.property_id.name, c=cost, l=link), record=rec)

    def owner_decide(self, approve, note=None):
        self._check(['awaiting_owner'])
        self.write({'state': 'approved' if approve else 'owner_rejected', 'owner_note': note})
        if approve:
            for rec in self:
                rec.approved_budget = rec.estimated_cost

    def action_assign(self, user=None):
        self._check(['approved'])
        for rec in self:
            user = user or rec.assignee_id
            if not user:
                raise UserError(_('Choose a staff member.'))
            rec.write({'state': 'assigned', 'assignee_id': user.id})
            rec.activity_schedule('mail.mail_activity_data_todo', user_id=user.id, summary=_('Resolve %s', rec.name))
            self.env['sukoon.notify'].send(user.partner_id, _('Task assigned: %s', rec.name), rec.title, record=rec)

    def resolve(self, notes):
        self._check(['assigned'])
        if not notes:
            raise UserError(_('Resolution notes are required.'))
        for rec in self:
            rec.write({'state': 'resolved', 'resolution_notes': notes})
            rec.activity_ids.action_feedback()
            partner = rec.reporter_partner_id
            if partner or rec.reporter_email:
                link = '%s/sukoon/issue/%s?access_token=%s' % (
                    self.env['sukoon.util'].param('web.base.url') or '', rec.id, rec._portal_ensure_token())
                self.env['sukoon.notify'].send(partner, _('Your issue %s was resolved', rec.name),
                                               _('Please rate the fix: %s', link), record=rec) if partner else None

    def submit_feedback(self, rating, comment=None):
        self._check(['resolved'])
        if str(rating) not in ('1', '2', '3', '4', '5'):
            raise UserError(_('Rating must be 1-5.'))
        self.write({'rating': str(rating), 'feedback': comment, 'state': 'closed'})

    # button wrappers (back-office)
    def action_approve_btn(self):
        self.submit_estimate(self.estimated_cost)

    def action_assign_btn(self):
        self.action_assign()

    def action_resolve_btn(self):
        self.resolve(self.resolution_notes)

    def action_owner_approve_btn(self):
        self.owner_decide(True)

    def action_owner_reject_btn(self):
        self.owner_decide(False, self.owner_note or _('Rejected'))

        # ---- taskboard (back-office client action) ---------------------------
    def _is_board_supervisor(self):
        user = self.env.user
        return (self.env.is_admin()
                or user.has_group('sukoon_core.group_maintenance_supervisor')
                or user.has_group('sukoon_core.group_housekeeping_supervisor')
                or user.has_group('sukoon_core.group_manager'))

    @api.model
    def get_taskboard_data(self):
        """Everything the Taskboard page needs, in one call."""
        user = self.env.user
        is_sup = self._is_board_supervisor()
        domain = [('state', 'in', BOARD_STATES)]
        if not is_sup:
            domain.append(('assignee_id', '=', user.id))   # staff only see their own tasks
        labels = dict(self._fields['state'].selection)
        prio_labels = dict(self._fields['priority'].selection)
        rows = []
        for r in self.search(domain):
            rows.append({
                'id': r.id,
                'name': r.name,
                'title': r.title,
                'property': r.property_id.name,
                'category': dict(self._fields['category'].selection).get(r.category),
                'priority': r.priority,
                'priority_label': prio_labels.get(r.priority, ''),
                'priority_rank': PRIORITY_RANK.get(r.priority, 2),
                'assignee': r.assignee_id.name or '',
                'assignee_id': r.assignee_id.id or False,
                'state': r.state,
                'state_label': labels.get(r.state),
                'cost': r.estimated_cost or 0.0,
                'currency': r.currency_id.name or '',
                'reported': r.create_date.strftime('%Y-%m-%d') if r.create_date else '',
                'rating': int(r.rating) if r.rating else 0,
                'can_assign': is_sup and r.state == 'approved',
                'can_resolve': r.state == 'assigned' and (is_sup or r.assignee_id == user),
            })
        counts = {k: 0 for k in BOARD_STATES}
        for row in rows:
            counts[row['state']] += 1
        counts['all'] = len(rows)
        staff = []
        if is_sup:
            group = self.env.ref('sukoon_core.group_staff')
            staff = [{'id': u.id, 'name': u.name}
                     for u in self.env['res.users'].sudo().search([('group_ids', 'in', group.id)])]
        role = 'Maintenance supervisor' if is_sup else 'Maintenance staff'
        return {'rows': rows, 'counts': counts, 'staff': staff, 'user': user.name, 'role': role}

    def taskboard_assign(self, user_id):
        """Board 'Assign' button: only supervisors; reuses the real workflow method."""
        if not self._is_board_supervisor():
            raise UserError(_('Only a supervisor can assign tasks.'))
        staff = self.env['res.users'].browse(user_id).exists()
        if not staff:
            raise UserError(_('Choose a staff member.'))
        self.action_assign(staff)
        return True

    def taskboard_resolve(self, notes):
        """Board 'Resolve' button: supervisors, or the staff member the task is assigned to."""
        if not self._is_board_supervisor():
            for rec in self:
                if rec.assignee_id != self.env.user:
                    raise UserError(_('You can only resolve tasks assigned to you.'))
        self.resolve((notes or '').strip())
        return True