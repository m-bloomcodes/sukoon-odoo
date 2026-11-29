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
BOARD_STATES = ['reported', 'in_review', 'awaiting_owner', 'owner_rejected', 'approved',
                'assigned', 'working', 'waiting_parts', 'escalated', 'resolved', 'under_review', 'closed']
CLEANING_STEPS = [
    ('cleaning', 'Cleaning'), ('bedding', 'Bedding restocked'), ('supplies', 'Supplies replaced'),
    ('waste', 'Waste removed'), ('readiness', 'Readiness updated'),]
REVIEW_STATES = ['reported', 'in_review', 'owner_rejected', 'escalated']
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
        ('reported', 'Reported'), ('in_review', 'Checking issue'), ('dismissed', 'Dismissed'),
        ('awaiting_owner', 'Awaiting owner approval'), ('owner_rejected', 'Cost rejected by owner'),
        ('approved', 'Approved'), ('assigned', 'Assigned'), ('working', 'Working'),
        ('waiting_parts', 'Waiting for parts'), ('escalated', 'Escalated'),
        ('resolved', 'Completed'), ('under_review', 'Under review'), ('closed', 'Closed'),
    ], default='reported', tracking=True)
    estimated_cost = fields.Monetary(currency_field='currency_id', tracking=True)
    approved_budget = fields.Monetary(currency_field='currency_id', readonly=True, tracking=True)
    currency_id = fields.Many2one('res.currency', related='property_id.currency_id', store=True, readonly=True)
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
    escalation_reason = fields.Text()
    review_note = fields.Text(string='Supervisor check note')
    cleaning_step = fields.Selection(CLEANING_STEPS, string='Last cleaning step done',
                                     copy=False, readonly=True, tracking=True)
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
    def _supervisor_partners(self):
        """Partners of the supervisor group that handles this issue's category."""
        self.ensure_one()
        group = self.env.ref('sukoon_core.group_%s_supervisor' % self.category)
        return group.sudo().all_user_ids.partner_id
    def _post_owner_notice(self, link):
        """Add a 'Repair approval needed' notice to the owner's Notices box (My properties)."""
        self.ensure_one()
        # sukoon_compliance owns this model; skip quietly if it isn't installed
        if 'sukoon.owner.notice' not in self.env or not self.owner_id:
            return
        self.env['sukoon.owner.notice'].sudo().create({
            'partner_id': self.owner_id.id,
            'property_id': self.property_id.id,
            'title': _('Repair approval needed: %s', self.name),
            'body': _('%(t)s at %(p)s. Estimated cost: %(cur)s %(c)s.',
                      t=self.title, p=self.property_id.name, cur=self.currency_id.name or '',
                      c=self.estimated_cost),
            'url': '/sukoon/issue/%s/owner?token=%s' % (self.id, self.owner_token),
            'level': 'warning',   # shows as "Action needed"
        })    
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
        for rec in self:
            if rec.is_issue_valid != 'invalid':
                raise UserError(_('Mark the issue as not valid before dismissing it.'))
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
            if rec.state != 'owner_rejected' and rec.is_issue_valid != 'valid':
                raise UserError(_('Check the issue and mark it valid before approving.'))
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
            rec._post_owner_notice(link)

    def owner_decide(self, approve, note=None):
        self._check(['awaiting_owner'])
        self.write({'state': 'approved' if approve else 'owner_rejected', 'owner_note': note})
        if approve:
            for rec in self:
                rec.approved_budget = rec.estimated_cost
        # notify the supervisor of the owner's decision
        for rec in self:
            if approve:
                subject = _('Owner approved %(cur)s %(cost)s for %(ref)s',
                            cur=rec.currency_id.name or '', cost=rec.estimated_cost, ref=rec.name)
                body = _('%(t)s at %(p)s is ready to be assigned.',
                         t=rec.title, p=rec.property_id.name)
            else:
                subject = _('Owner declined %s', rec.name)
                body = _('%(t)s at %(p)s. Owner note: %(n)s',
                         t=rec.title, p=rec.property_id.name, n=note or _('none'))
            self.env['sukoon.notify'].send(rec._supervisor_partners(), subject, body, record=rec)

    def _staff_is_busy(self, user):
        """Busy = holds another task that is assigned, working or waiting for parts."""
        return bool(self.sudo().search_count([
            ('assignee_id', '=', user.id),
            ('state', 'in', ['assigned', 'working', 'waiting_parts']),
            ('id', 'not in', self.ids)]))

    def action_assign(self, user=None):
        self._check(['approved'])
        for rec in self:
            staff = user or rec.assignee_id
            if not staff:
                raise UserError(_('Choose a staff member.'))
            if rec._staff_is_busy(staff):
                raise UserError(_('%s already has an open task. Choose another staff member.', staff.name))
            rec.write({'state': 'assigned', 'assignee_id': staff.id})
            rec.activity_schedule('mail.mail_activity_data_todo', user_id=staff.id, summary=_('Resolve %s', rec.name))
            self.env['sukoon.notify'].send(staff.partner_id, _('Task assigned: %s', rec.name), rec.title, record=rec)

    def resolve(self, notes):
        self._check(['working'])
        if not notes:
            raise UserError(_('Resolution notes are required.'))
        for rec in self:
            if rec.category == 'housekeeping' and rec.cleaning_step != 'readiness':
                raise UserError(_('Finish all cleaning steps before marking the task completed.'))
            rec.write({'state': 'resolved', 'resolution_notes': notes})
            rec.activity_ids.action_feedback()
            self.env['sukoon.notify'].send(rec._supervisor_partners(), _('%s is completed', rec.name),
                                           _('%(t)s at %(p)s: please check the property is ready.',
                                             t=rec.title, p=rec.property_id.name), record=rec)
            partner = rec.reporter_partner_id
            if partner or rec.reporter_email:
                link = '%s/sukoon/issue/%s?access_token=%s' % (
                    self.env['sukoon.util'].param('web.base.url') or '', rec.id, rec._portal_ensure_token())
                self.env['sukoon.notify'].send(partner, _('Your issue %s was resolved', rec.name),
                                               _('Please rate the fix: %s', link), record=rec) if partner else None

    def submit_feedback(self, rating, comment=None):
        self._check(['resolved', 'under_review', 'closed'])
        if str(rating) not in ('1', '2', '3', '4', '5'):
            raise UserError(_('Rating must be 1-5.'))
        self.write({'rating': str(rating), 'feedback': comment})
        
    # ---- staff progress: assigned -> working <-> waiting_parts (change 7) --
    def start_work(self):
        self._check(['assigned'])
        self.write({'state': 'working'})
        for rec in self:
            if rec.category == 'housekeeping':
                rec.cleaning_step = 'cleaning'

    def wait_for_parts(self):
        self._check(['working'])
        for rec in self:
            if rec.category == 'housekeeping':
                raise UserError(_('Housekeeping tasks have no waiting-for-parts step.'))
        self.write({'state': 'waiting_parts'})

    def parts_arrived(self):
        self._check(['waiting_parts'])
        self.write({'state': 'working'})

    # ---- housekeeping cleaning steps (change 9) ---------------------------
    def advance_cleaning_step(self):
        self._check(['working'])
        order = [key for key, label in CLEANING_STEPS]
        for rec in self:
            if rec.category != 'housekeeping':
                raise UserError(_('Cleaning steps only apply to housekeeping issues.'))
            nxt = order.index(rec.cleaning_step) + 1 if rec.cleaning_step else 0
            if nxt >= len(order):
                raise UserError(_('All cleaning steps are already done.'))
            rec.cleaning_step = order[nxt]

    # ---- escalation (change 6) ---------------------------------------------
    def escalate(self, reason):
        self._check(['assigned', 'working', 'waiting_parts'])
        if not reason:
            raise UserError(_('Please explain why you cannot complete this task.'))
        for rec in self:
            rec.write({'state': 'escalated', 'escalation_reason': reason})
            rec.activity_ids.action_feedback()
            self.env['sukoon.notify'].send(rec._supervisor_partners(), _('Task escalated: %s', rec.name),
                                           _('%(t)s at %(p)s. Reason: %(r)s',
                                             t=rec.title, p=rec.property_id.name, r=reason), record=rec)

    def _require_supervisor(self):
        if not self._is_board_supervisor():
            raise UserError(_('Only a supervisor can do this.'))

    def review_escalation(self):
        """Supervisor reviews an escalated task and sends it back to Approved to be reassigned."""
        self._require_supervisor()
        self._check(['escalated'])
        self.write({'state': 'approved', 'assignee_id': False})

    # ---- supervisor check after completion (change 5) ----------------------
    def property_ready(self):
        self._require_supervisor()
        self._check(['under_review'])
        self.write({'state': 'closed'})
        self.mapped('property_id').sudo().write({'readiness_status': 'ready'})
        
    def property_not_ready(self, note):
        self._require_supervisor()
        self._check(['under_review'])
        if not note:
            raise UserError(_('Tell the staff member what still needs doing.'))
        for rec in self:
            rec.write({'state': 'assigned', 'review_note': note, 'cleaning_step': False})
            rec.activity_schedule('mail.mail_activity_data_todo', user_id=rec.assignee_id.id,
                                  summary=_('Redo %s', rec.name))
            self.env['sukoon.notify'].send(rec.assignee_id.partner_id, _('Not ready: %s', rec.name),
                                           note, record=rec)
        self.mapped('property_id').sudo().write({'readiness_status': 'not_ready'})
        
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
        
    def action_escalate_btn(self):
        self.escalate(self.escalation_reason)

    def action_review_escalation_btn(self):
        self.review_escalation()

    def action_property_ready_btn(self):
        self.property_ready()

    def action_not_ready_btn(self):
        self.property_not_ready(self.review_note)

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
            own = is_sup or r.assignee_id == user            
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
                'can_resolve': r.state == 'working' and own,
                'can_review': is_sup and r.state in REVIEW_STATES,
                'can_start': r.state == 'assigned' and own,
                'can_wait': r.state == 'working' and own and r.category == 'maintenance',                'can_parts': r.state == 'waiting_parts' and own,
                'can_escalate': r.state in ('assigned', 'working', 'waiting_parts') and own,
                'can_check': is_sup and r.state == 'resolved',
                'escalation_reason': r.escalation_reason or '',
                'can_review_work': is_sup and r.state == 'under_review',               
            })
        counts = {k: 0 for k in BOARD_STATES}
        for row in rows:
            counts[row['state']] += 1
        counts['review'] = sum(counts[s] for s in REVIEW_STATES)
        counts['waiting'] = counts['awaiting_owner']
        counts['progress'] = counts['assigned'] + counts['working'] + counts['waiting_parts']
        counts['all'] = len(rows)
        counts['resolved'] += counts['under_review']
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
    
    def taskboard_do(self, action, text=None):
        """One entry point for the board's workflow buttons. Every action calls the real method."""
        sup = self._is_board_supervisor()
        text = (text or '').strip()
        if action in ('start', 'wait', 'parts', 'escalate', 'resolve'):
            for rec in self:
                if not (sup or rec.assignee_id == self.env.user):
                    raise UserError(_('You can only update tasks assigned to you.'))
        if action == 'start':
            self.start_work()
        elif action == 'wait':
            self.wait_for_parts()
        elif action == 'parts':
            self.parts_arrived()
        elif action == 'escalate':
            self.escalate(text)
        elif action == 'resolve':
            self.resolve(text)
        elif action == 'ready':
            self.property_ready()
        elif action == 'not_ready':
            self.property_not_ready(text)
        elif action == 'reassign':
            self.review_escalation()
        elif action == 'review_work': self.review_work()            
        else:
            raise UserError(_('Unknown action.'))
        return True

    def review_work(self):
        """Supervisor opens a completed task to inspect it (Completed -> UnderReview)."""
        self._require_supervisor()
        self._check(['resolved'])
        self.write({'state': 'under_review'})

    def action_review_work_btn(self):
        self.review_work()