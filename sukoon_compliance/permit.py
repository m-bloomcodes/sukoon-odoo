import json
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

PERMIT_STATES = [
    ('new', 'New'),
    ('submitted', 'Submitted to DTCM'),
    ('approved', 'Approved'),
    ('expiring', 'Expiring soon'),
    ('expired', 'Expired'),
    ('renewal', 'Renewal submitted'),
    ('rejected', 'Rejected'),
    ('revoked', 'Revoked'),
]
VALID_STATES = ('approved', 'expiring')
DEFAULT_REMINDERS = '90,60,30,7'
RENEW_ACTIVITY = 'Renew DTCM permit'
NEXT_STEP = {'new': ('submit', 'Mark as submitted'), 'submitted': ('decision', 'Record decision'),
             'renewal': ('decision', 'Record decision'), 'rejected': ('submit', 'Resubmit'),
             'expiring': ('submit', 'Renew'), 'expired': ('submit', 'Renew')}
STATE_PRIORITY = {'new': 0, 'expired': 1, 'expiring': 2, 'rejected': 3, 'submitted': 4, 'renewal': 4,
                  'approved': 5, 'revoked': 6}


class SukoonPermit(models.Model):
    _name = 'sukoon.permit'
    _description = 'DTCM Holiday Home Permit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date, id'

    # ---- property & owner (shown on the permit page, no need to open the property) ----
    property_id = fields.Many2one('sukoon.property', required=True, ondelete='cascade', tracking=True)
    owner_id = fields.Many2one(related='property_id.owner_id', string='Owner')
    owner_email = fields.Char(related='property_id.owner_id.email', string='Owner email')
    owner_phone = fields.Char(related='property_id.owner_id.phone', string='Owner phone')
    property_type = fields.Selection(related='property_id.property_type')
    property_area = fields.Char(related='property_id.area', string='Area')
    property_address = fields.Char(related='property_id.address', string='Address')

    # ---- documents the admin downloads to apply (property + owner) ----
    document_ids = fields.Many2many('sukoon.document', compute='_compute_documents', string='Documents')
    document_count = fields.Integer(compute='_compute_documents')
    missing_documents = fields.Char(compute='_compute_documents')
    state_label = fields.Char(compute='_compute_state_label')
    doc_warnings = fields.Text(string='Document check', compute='_compute_doc_warnings')
    docs_updated = fields.Boolean(string='Documents updated', copy=False,
                                  help='The owner uploaded a document the admin has not downloaded yet.')

    # ---- application ----
    application_ref = fields.Char(string='DTCM application no.', tracking=True)
    submitted_date = fields.Date(string='Submitted on', tracking=True)

    # ---- permit ----
    name = fields.Char(string='Permit number', tracking=True)
    issue_date = fields.Date(tracking=True)
    expiry_date = fields.Date(tracking=True)
    document = fields.Binary(string='Permit document', attachment=True)
    document_name = fields.Char()
    state = fields.Selection(PERMIT_STATES, default='new', required=True, tracking=True,
                             group_expand='_expand_states')
    decision_note = fields.Text(string='Note', tracking=True)
    days_left = fields.Integer(compute='_compute_days_left')
    is_valid = fields.Boolean(compute='_compute_is_valid', string='Valid permit')
    ai_summary = fields.Text(string='AI scan result', readonly=True)

    # ---- revocation ----
    revoke_reason = fields.Text(tracking=True)
    revoke_date = fields.Date(tracking=True)
    revoke_document = fields.Binary(string='Revocation notice', attachment=True)
    revoke_document_name = fields.Char()

    # ---- reminders (configureRenewalReminders) ----
    reminder_schedule = fields.Char(string='Remind before expiry (days)', default=DEFAULT_REMINDERS,
                                    help='Comma separated, e.g. 90,60,30,7. "Expiring soon" starts at the largest value.')
    reminders_sent = fields.Char(readonly=True, copy=False)

    # ------------------------------------------------------------------
    @api.model
    def _expand_states(self, states, domain):
        """Show every status as a column on the board, even empty ones."""
        return [key for key, _label in PERMIT_STATES]

    @api.depends('property_id.document_ids', 'property_id.owner_id.sukoon_document_ids')
    def _compute_documents(self):
        for rec in self:
            prop = rec.property_id.sudo()
            docs = prop.document_ids | prop.owner_id.sukoon_document_ids
            rec.document_ids = docs
            rec.document_count = len(docs)
            missing = []
            if 'title_deed' not in docs.mapped('doc_type'):
                missing.append(_('title deed'))
            if not prop.owner_id or not prop.owner_id.sukoon_valid_id():
                missing.append(_('owner ID / passport'))
            rec.missing_documents = ', '.join(missing)

    @api.depends('property_id.document_ids.ai_data', 'property_id.owner_id.sukoon_document_ids.ai_data',
                 'property_id.owner_id.name')
    def _compute_doc_warnings(self):
        """Compare what the AI read in the documents with the owner's account."""
        from .document import same_text
        for rec in self:
            prop = rec.property_id.sudo()
            owner = prop.owner_id.name or ''
            warn = []
            for doc in prop.document_ids | prop.owner_id.sukoon_document_ids:
                label = dict(doc._fields['doc_type'].selection).get(doc.doc_type)
                name = doc.ai_value('owner_name') or doc.ai_value('full_name')
                if name and not same_text(name, owner):
                    warn.append(_('%(d)s is in the name of "%(n)s", but the owner is "%(o)s".', d=label, n=name, o=owner))
                if doc.doc_type == 'noc' and doc.ai_value('allows_holiday_home') is False:
                    warn.append(_('The NOC does not allow holiday home use.'))
            rec.doc_warnings = '\n'.join(warn)

    @api.depends('state')
    def _compute_state_label(self):
        labels = dict(PERMIT_STATES)
        for rec in self:
            rec.state_label = labels.get(rec.state, '')

    @api.depends('expiry_date')
    def _compute_days_left(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.days_left = (rec.expiry_date - today).days if rec.expiry_date else 0

    @api.depends('state', 'expiry_date')
    def _compute_is_valid(self):
        """Valid = Approved / Expiring soon, or a renewal is pending and the old permit has not expired yet."""
        today = fields.Date.context_today(self)
        for rec in self:
            rec.is_valid = rec.state in VALID_STATES or (
                rec.state == 'renewal' and bool(rec.expiry_date) and rec.expiry_date >= today)

    @api.depends('name', 'property_id.name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s – %s' % (rec.property_id.name, rec.name or _('no permit number yet'))

    @api.constrains('reminder_schedule')
    def _check_reminder_schedule(self):
        for rec in self:
            try:
                rec._reminder_days()
            except ValueError:
                raise ValidationError(_('Reminder days must be numbers separated by commas, e.g. 90,60,30,7.'))

    def _reminder_days(self):
        self.ensure_one()
        days = [int(x) for x in (self.reminder_schedule or DEFAULT_REMINDERS).split(',') if x.strip()]
        return sorted({d for d in days if d > 0}, reverse=True) or [30]

    # ---- one permit per property, created automatically -------------------------
    @api.model_create_multi
    def create(self, vals_list):
        """If the property already has its automatic "New" permit that is still empty,
        fill that one in instead of creating a second permit (e.g. from the website registration)."""
        reused = self.browse()
        to_create = []
        for vals in vals_list:
            empty = self.browse()
            if vals.get('property_id'):
                empty = self.search([('property_id', '=', vals['property_id']), ('state', '=', 'new'),
                                     ('name', '=', False)]).filtered(lambda p: not p.document)[:1]
            if empty:
                empty.write({k: v for k, v in vals.items() if k != 'property_id'})
                reused |= empty
            else:
                to_create.append(vals)
        return reused | super().create(to_create) if to_create else reused

    @api.model
    def _create_missing_permits(self):
        """Run on install/upgrade for properties that existed before permits were tracked:
        - already live (demo data): an Approved demo permit, so the guest website keeps working;
        - not live yet: a New permit for the compliance admin."""
        today = fields.Date.context_today(self)
        Prop = self.env['sukoon.property']
        for prop in Prop.search([('state', '=', 'active')]):
            permit = prop.permit_ids.sorted('id', reverse=True)[:1]
            if permit and (permit.state != 'new' or permit.name or permit.document):
                continue  # a real permit already exists
            vals = {'state': 'approved', 'name': 'DXB-HHP-%05d' % (20000 + prop.id), 'issue_date': today,
                    'expiry_date': today + timedelta(days=365)}
            if permit:
                permit.sudo().write(vals)
            else:
                self.sudo().create(dict(vals, property_id=prop.id))
        props = Prop.search([('permit_ids', '=', False)])
        if props:
            self.sudo().create([{'property_id': p.id} for p in props])
        self._spread_demo_permits()
        return True

    # Demo start state ("the system starts today"): days until expiry, or None = New application.
    DEMO_STATE = {'p_lily': 300, 'p_sakura': 190, 'p_magnolia': 400,   # Approved
                  'p_orchid': 21, 'p_wisteria': 55,                     # Expiring soon
                  'p_peony': None, 'p_camellia': None, 'p_cabin': None}  # New, waiting for the admin
    DEMO_RESET_KEY = 'sukoon_compliance.demo_reset_v3'

    @api.model
    def _spread_demo_permits(self):
        """Run once: reset the demo properties to a clean start with no history –
        3 approved, 2 expiring soon (each with its reminder + owner notice), 3 new."""
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_param(self.DEMO_RESET_KEY):
            return True
        props = self.env['sukoon.property']
        for xmlid in self.DEMO_STATE:
            props |= self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False) or props
        if not props:
            ICP.set_param(self.DEMO_RESET_KEY, '1')
            return True
        today = fields.Date.context_today(self)
        owners = props.owner_id
        # clean slate: no old permits, reminders, notices or to-dos for the demo
        old = self.sudo().with_context(active_test=False).search([('property_id', 'in', props.ids)])
        old.activity_ids.unlink()
        old.unlink()
        self.env['sukoon.owner.notice'].sudo().search([('partner_id', 'in', owners.ids)]).unlink()
        for n, (xmlid, days) in enumerate(self.DEMO_STATE.items(), 1):
            prop = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if not prop:
                continue
            prop = prop.sudo()
            if days is None:
                prop.write({'state': 'pending_review', 'is_flagged': False})
                self.sudo().create({'property_id': prop.id})
                continue
            expiry = today + timedelta(days=days)
            self.sudo().with_context(sukoon_no_sync=True).create({
                'property_id': prop.id, 'state': 'approved', 'name': 'DXB-HHP-%s' % (10400 + n),
                'issue_date': expiry - timedelta(days=364), 'expiry_date': expiry,
                'application_ref': 'APP-2025-%04d' % n,
                'submitted_date': expiry - timedelta(days=380)})
            prop.write({'state': 'active', 'is_flagged': False})
        ICP.set_param(self.DEMO_RESET_KEY, '1')
        # today's daily check: the two expiring permits get their reminder + owner notice
        self.sudo()._cron_permit_reminders()
        return True

    def write(self, vals):
        """Saving a new permit document reads it (server side), in case the form did not
        already fill in the number and dates."""
        old_expiry = {rec.id: rec.expiry_date for rec in self} if 'expiry_date' in vals else {}
        res = super().write(vals)
        if vals.get('document') and not self.env.context.get('sukoon_no_scan'):
            for rec in self:
                if not (vals.get('name') and vals.get('expiry_date')):
                    rec.with_context(sukoon_no_scan=True).action_scan_document()
        if 'expiry_date' in vals and not self.env.context.get('sukoon_no_sync'):
            for rec in self:
                rec._expiry_changed(old_expiry.get(rec.id))
        return res

    def _expiry_changed(self, old_expiry):
        """The expiry date was edited: update Approved / Expiring soon straight away and
        restart the reminders when the permit now lasts longer."""
        if self.state not in VALID_STATES or not self.expiry_date:
            return
        if old_expiry and self.expiry_date > old_expiry:
            self.with_context(sukoon_no_sync=True).write({'reminders_sent': False})
            self._cancel_reminders()
        self.with_context(sukoon_no_sync=True)._update_expiry_state()

    @api.model
    def _fix_menus(self):
        """Run on upgrade: the compliance admin only sees DTCM Permits and Reminder log.
        Sets the menu groups directly, so it works even if the maintenance module was not upgraded."""
        ref = lambda x: self.env.ref(x, raise_if_not_found=False)
        manager = ref('sukoon_core.group_manager')
        others = [ref(x) for x in ('sukoon_core.group_receptionist', 'sukoon_core.group_maintenance_supervisor',
                                   'sukoon_core.group_housekeeping_supervisor', 'sukoon_core.group_staff')]
        rules = {
            'sukoon_maintenance.menu_issues': others[1:] + [manager],   # Taskboard
            'sukoon_core.menu_sukoon_properties': others + [manager],   # Properties
        }
        for xmlid, groups in rules.items():
            menu = ref(xmlid)
            groups = [g for g in groups if g]
            if not menu or not groups:
                continue
            field = 'group_ids' if 'group_ids' in menu._fields else 'groups_id'
            menu.sudo().write({field: [(6, 0, [g.id for g in groups])]})
        return True

    @api.model
    def _sync_expiry_states(self):
        """Run on upgrade: fix permits whose status does not match their expiry date,
        and give older reminder-log rows the expiry date they had when they were sent."""
        self.search([('decision_note', 'like', 'Demo permit:')]).write({'decision_note': False})
        for log in self.env['sukoon.permit.reminder'].search([('expiry_date', '=', False)]):
            log.expiry_date = fields.Date.to_date(log.sent_on) + timedelta(days=log.days_left)
        for rec in self.search([('state', 'in', VALID_STATES), ('expiry_date', '!=', False)]):
            rec.with_context(sukoon_no_sync=True)._update_expiry_state()
        return True

    # ---- helpers ----------------------------------------------------------------
    def _label(self):
        return dict(PERMIT_STATES)[self.state]

    def _partners(self, xmlid):
        return self.env.ref(xmlid).sudo().all_user_ids.partner_id

    def _notify(self, subject, body, managers=False):
        """Owner + compliance admins (and Business Managers when asked)."""
        partners = self.property_id.owner_id | self._partners('sukoon_core.group_compliance')
        if managers:
            partners |= self._partners('sukoon_core.group_manager')
        self.env['sukoon.notify'].send(partners, subject, body, record=self)

    def _owner_notice(self, title, body, level='info'):
        """A notice on the owner's "My properties" board."""
        self.env['sukoon.owner.notice'].sudo().create({
            'partner_id': self.property_id.owner_id.id, 'property_id': self.property_id.id,
            'permit_id': self.id, 'title': title, 'body': body, 'level': level})

    def _tell_owner(self, title, body, level='info'):
        """Notice on the owner's board + email/chatter."""
        self._owner_notice(title, body, level)
        self.property_id._notify_owner(title, body)

    def _send_reminder(self, days_before, log=None):
        """Send one renewal reminder and write it to the Reminder log (sent / failed)."""
        self.ensure_one()
        left = self.days_left
        title = _('Permit renewal reminder')
        body = _('The permit for "%(p)s" expires in %(d)s days (%(e)s).',
                 p=self.property_id.name, d=left, e=self.expiry_date)
        partners = self.property_id.owner_id | self._partners('sukoon_core.group_compliance')
        error = False
        if not self.property_id.owner_id.email:
            error = _('Owner has no email address')
        try:
            self.env['sukoon.notify'].send(partners, title, body, record=self)
        except Exception as exc:  # a reminder must never break the daily check
            error = str(exc)[:200]
        if not log:
            self._owner_notice(title, body, 'warning')
        vals = {'permit_id': self.id, 'days_before': days_before, 'days_left': left, 'expiry_date': self.expiry_date,
                'recipient_ids': [(6, 0, partners.ids)], 'sent_on': fields.Datetime.now(),
                'status': 'failed' if error else 'sent', 'error': error}
        if log:
            log.write(vals)
            return log
        return self.env['sukoon.permit.reminder'].sudo().create(vals)

    def _documents_updated(self):
        """The owner uploaded or replaced a document: highlight it for the compliance admin."""
        for rec in self.filtered(lambda p: p.state not in ('revoked',)):
            rec.docs_updated = True
            self.env['sukoon.notify'].send(
                rec._partners('sukoon_core.group_compliance'), _('Documents updated'),
                _('The owner of "%s" uploaded a new document.', rec.property_id.name), record=rec)

    def _cancel_reminders(self):
        """cancelRenewalReminders: no more reminders/to-dos for this permit."""
        self.activity_ids.filtered(lambda a: a.summary == RENEW_ACTIVITY).unlink()

    def _flag_property(self, why):
        """flagNonCompliantProperty: flag it and tell the Business Manager."""
        prop = self.property_id
        if not prop.is_flagged:
            prop.action_flag()
            self.env['sukoon.notify'].send(
                self._partners('sukoon_core.group_manager'), _('Property flagged'),
                _('"%(p)s" was flagged as non-compliant (%(w)s). It cannot be booked until it has a valid permit. '
                  'Please decide whether to deactivate the listing.', p=prop.name, w=why), record=self)

    # ---- markSubmitted / resubmit / markRenewed --------------------------------
    def submit_application(self, application_ref, submitted_date=None):
        """New / Rejected -> Submitted to DTCM.  Expiring soon / Expired -> Renewal submitted."""
        self.ensure_one()
        if not application_ref:
            raise UserError(_('Enter the DTCM application number.'))
        if self.state in ('new', 'rejected'):
            new_state = 'submitted'
        elif self.state in ('expiring', 'expired', 'approved'):
            new_state = 'renewal'
        else:
            raise UserError(_('A permit that is "%s" cannot be submitted.', self._label()))
        self.write({'state': new_state, 'application_ref': application_ref, 'docs_updated': False,
                    'submitted_date': submitted_date or fields.Date.context_today(self)})
        if new_state == 'renewal':
            self._cancel_reminders()
        self._tell_owner(
            _('Permit application submitted'),
            _('We submitted the DTCM %(k)s for "%(p)s" (application no. %(r)s). We will let you know the decision.',
              k=_('renewal') if new_state == 'renewal' else _('permit application'),
              p=self.property_id.name, r=application_ref), 'info')
        return True

    # ---- recordDTCMDecision -------------------------------------------------------
    def record_decision(self, decision, note=None, permit_number=None, expiry_date=None,
                        issue_date=None, document=None, document_name=None):
        """decision: approve / reject.  ('revoke' is kept for old callers -> action_revoke)."""
        self.ensure_one()
        if decision == 'revoke':
            return self.action_revoke(note)
        if self.state not in ('submitted', 'renewal'):
            raise UserError(_('Record the DTCM decision only after the application is submitted.'))
        was_renewal = self.state == 'renewal'

        if decision == 'approve':
            vals = {'name': permit_number or self.name, 'expiry_date': expiry_date or self.expiry_date,
                    'issue_date': issue_date or self.issue_date}
            if document:
                vals.update(document=document, document_name=document_name)
            if not (document or self.document):
                raise UserError(_('Upload the DTCM approval document.'))
            if not vals['name'] or not vals['expiry_date']:
                raise UserError(_('Permit number and expiry date are required to approve.'))
            if fields.Date.to_date(vals['expiry_date']) < fields.Date.context_today(self):
                raise UserError(_('The expiry date is in the past.'))
            vals.update(state='approved', reminders_sent=False)
            if note:
                vals['decision_note'] = note
            self.write(vals)
            self._cancel_reminders()
            self.property_id.action_unflag()
            self._update_expiry_state()
            subject = _('Permit renewed') if was_renewal else _('Permit approved')
            level = 'success'
            body = _('DTCM approved the permit for "%(p)s". Permit no. %(n)s, valid until %(e)s.',
                     p=self.property_id.name, n=self.name, e=self.expiry_date)
        elif decision == 'reject':
            if not note:
                raise UserError(_('A reason is required when rejecting.'))
            if was_renewal:
                # the old permit is still what counts: back to expiring soon / expired
                today = fields.Date.context_today(self)
                still_valid = self.expiry_date and self.expiry_date >= today
                self.write({'state': 'expiring' if still_valid else 'expired', 'decision_note': note})
                if not still_valid:
                    self._flag_property(_('renewal rejected'))
                subject = _('Permit renewal rejected')
                level = 'warning' if still_valid else 'danger'
            else:
                self.write({'state': 'rejected', 'decision_note': note})
                subject = _('Permit rejected')
                level = 'danger'
            body = _('DTCM rejected the application for "%(p)s". Reason: %(n)s',
                     p=self.property_id.name, n=note)
        else:
            raise UserError(_('Unknown decision.'))
        self._tell_owner(subject, body, level)
        # sent after "Permit approved", so the Business Manager's message comes second
        if decision == 'approve' and self.property_id.state == 'pending_review':
            self.env['sukoon.notify'].send(
                self._partners('sukoon_core.group_manager'), _('Listing ready for review'),
                _('The DTCM permit for "%s" was approved. Please review the listing and approve it '
                  'so it goes live.', self.property_id.name), record=self.property_id)
        return True

    # ---- revoke ------------------------------------------------------------------
    def action_revoke(self, reason, revoke_date=None, document=None, document_name=None):
        self.ensure_one()
        if self.state not in VALID_STATES:
            raise UserError(_('Only a valid permit (Approved / Expiring soon) can be revoked.'))
        if not reason:
            raise UserError(_('A reason is required to revoke a permit.'))
        vals = {'state': 'revoked', 'revoke_reason': reason,
                'revoke_date': revoke_date or fields.Date.context_today(self)}
        if document:
            vals.update(revoke_document=document, revoke_document_name=document_name)
        self.write(vals)
        self._cancel_reminders()
        self._flag_property(_('permit revoked'))
        if self.property_id.state == 'active':
            self.property_id.action_deactivate()
        self._tell_owner(
            _('Permit revoked'),
            _('The DTCM permit for "%(p)s" was revoked. Reason: %(r)s. The listing is offline until a new permit is approved.',
              p=self.property_id.name, r=reason), 'danger')
        return True

    # ---- trackPermitStatus (daily) -------------------------------------------------
    def _update_expiry_state(self):
        """Approved <-> Expiring soon depending on days left. Returns days left."""
        self.ensure_one()
        left = self.days_left
        if self.state == 'approved' and left <= self._reminder_days()[0]:
            self.state = 'expiring'
        elif self.state == 'expiring' and left > self._reminder_days()[0]:
            self.state = 'approved'
        return left

    @api.model
    def _cron_permit_reminders(self):
        today = fields.Date.context_today(self)
        for permit in self.search([('state', 'in', ('approved', 'expiring', 'renewal')),
                                   ('expiry_date', '!=', False)]):
            left = (permit.expiry_date - today).days
            if left < 0:
                if permit.state in VALID_STATES:
                    permit.write({'state': 'expired'})
                    permit._cancel_reminders()
                    msg = _('The permit for "%s" has expired. The listing is hidden from guests until it is renewed.',
                            permit.property_id.name)
                    permit._notify(_('Permit expired'), msg, managers=True)
                    permit._owner_notice(_('Permit expired'), msg, 'danger')
                permit._flag_property(_('permit expired'))
                continue
            if permit.state == 'renewal':
                continue  # renewal already submitted: no more reminders
            permit._update_expiry_state()
            sent = {int(x) for x in (permit.reminders_sent or '').split(',') if x}
            due = [d for d in permit._reminder_days() if left <= d and d not in sent]
            if not due:
                continue
            permit.reminders_sent = ','.join(str(d) for d in sorted(sent | set(due), reverse=True))
            permit._send_reminder(min(due))
            if not permit.activity_ids.filtered(lambda a: a.summary == RENEW_ACTIVITY):
                permit.activity_schedule('mail.mail_activity_data_todo',
                                         date_deadline=max(today, permit.expiry_date - timedelta(days=7)),
                                         summary=RENEW_ACTIVITY)
        return True

    @api.onchange('document')
    def _onchange_document_scan(self):
        """Uploading the permit document on the form fills in number and dates straight away."""
        if not self.document:
            return
        data = self.env['sukoon.ai.scan'].extract(self.document, self.document_name) or {}
        if data.get('permit_number'):
            self.name = data['permit_number']
        for key in ('issue_date', 'expiry_date'):
            if data.get(key):
                try:
                    self[key] = fields.Date.to_date(data[key])
                except (ValueError, TypeError):
                    pass
        self.ai_summary = json.dumps(data, indent=1)
        found = [k for k in ('permit_number', 'issue_date', 'expiry_date') if data.get(k)]
        return {'warning': {
            'title': _('Document read') if found else _('Could not read the document'),
            'message': (_('Filled in: %s. Please check the values, then save.',
                          ', '.join(k.replace('_', ' ') for k in found)) if found else
                        _('Nothing was found. Please enter the details by hand.')),
            'type': 'notification',
        }}

    def action_download_documents(self):
        """Download all property + owner documents as one zip."""
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': '/sukoon/permit/%s/documents.zip' % self.id, 'target': 'self'}

    def action_scan_document(self):
        for rec in self:
            rec.env['sukoon.ai.scan'].scan_permit(rec)
        return True

    # ---- data for the DTCM Permits page ---------------------------------------
    @api.model
    def get_dashboard_data(self):
        labels = dict(PERMIT_STATES)
        failed = set(self.env['sukoon.permit.reminder'].search([('status', '=', 'failed')]).permit_id.ids)
        rows = []
        for rec in self.search([]):
            step, step_label = NEXT_STEP.get(rec.state, (False, ''))
            rows.append({
                'id': rec.id,
                'property': rec.property_id.name or '',
                'area': rec.property_area or '',
                'owner': rec.owner_id.name or '',
                'permit_no': rec.name or '',
                'application_ref': rec.application_ref or '',
                'expiry': fields.Date.to_string(rec.expiry_date) if rec.expiry_date else '',
                'days_left': rec.days_left if rec.expiry_date else None,
                'state': rec.state,
                'state_label': labels[rec.state],
                'note': rec.decision_note or '',
                'step': step,
                'step_label': step_label,
                'can_revoke': rec.state in VALID_STATES,
                'is_new': rec.state == 'new',
                'failed_reminder': rec.id in failed,
                'doc_count': rec.document_count,
                'missing_docs': rec.missing_documents or '',
                'docs_updated': rec.docs_updated,
                'doc_warnings': rec.doc_warnings or '',
                'priority': -1 if rec.docs_updated else STATE_PRIORITY.get(rec.state, 9),
            })
        count = lambda *states: sum(r['state'] in states for r in rows)
        return {
            'user': self.env.user.name,
            'counts': {'all': len(rows), 'new': count('new'), 'pending': count('submitted', 'renewal'),
                       'valid': count('approved'), 'expiring': count('expiring'), 'expired': count('expired'),
                       'problem': count('rejected', 'revoked')},
            'failed_reminders': len(failed),
            'docs_updated': sum(r['docs_updated'] for r in rows),
            'rows': rows,
        }
