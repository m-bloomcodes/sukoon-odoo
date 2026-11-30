from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .permit import PERMIT_STATES


class SukoonProperty(models.Model):
    _inherit = 'sukoon.property'

    permit_ids = fields.One2many('sukoon.permit', 'property_id')
    inspection_ids = fields.One2many('sukoon.inspection', 'property_id')
    document_ids = fields.One2many('sukoon.document', 'property_id', string='Property documents')

    permit_id = fields.Many2one('sukoon.permit', compute='_compute_permit', string='Current permit')
    permit_state = fields.Selection(selection=PERMIT_STATES, compute='_compute_permit', string='Permit status')
    permit_expiry = fields.Date(compute='_compute_permit', string='Permit expiry')
    has_valid_permit = fields.Boolean(compute='_compute_permit', string='Has valid permit',
                                      help='True when the DTCM permit is Approved or Expiring soon.')

    @api.depends('permit_ids.state', 'permit_ids.expiry_date')
    def _compute_permit(self):
        for rec in self:
            rec.permit_id = rec.permit_ids.sorted('id', reverse=True)[:1]
            rec.permit_state = rec.permit_id.state
            rec.permit_expiry = rec.permit_id.expiry_date
            rec.has_valid_permit = rec.permit_id.is_valid

    @api.model_create_multi
    def create(self, vals_list):
        """Every new property gets a "New" permit straight away, so it shows on the
        compliance admin's DTCM Permits board without anyone creating it by hand."""
        props = super().create(vals_list)
        missing = props.filtered(lambda p: not p.permit_ids)
        if missing:
            self.env['sukoon.permit'].sudo().create([{'property_id': p.id} for p in missing])
        return props

    def action_approve(self):
        """Listing review: the Business Manager can only activate a property with a valid DTCM permit."""
        for rec in self:
            if not rec.has_valid_permit:
                raise UserError(_('"%s" has no valid DTCM permit yet.', rec.name))
        return super().action_approve()

    def action_reject(self, reason):
        """Listing review: when the Business Manager rejects a listing, the owner also gets a
        notice on their "My properties" board (not only an email)."""
        res = super().action_reject(reason)
        for rec in self:
            self.env['sukoon.owner.notice'].sudo().create({
                'partner_id': rec.owner_id.id,
                'property_id': rec.id,
                'permit_id': rec.permit_id.id or False,
                'title': _('Listing rejected'),
                'body': _('"%(name)s" was rejected: %(reason)s', name=rec.name, reason=reason),
                'level': 'danger',
            })
        return res

    def sukoon_details_locked(self):
        """Name / address / area / type are what DTCM issues the permit for: the owner can only
        change them while the permit is New or Rejected."""
        self.ensure_one()
        return bool(self.permit_id) and self.permit_id.state not in ('new', 'rejected')

    # ---- guests only see / book properties with a valid permit ----
    # A listing can only go live with a valid permit (action_approve / action_activate), and every
    # way a permit stops being valid (expired, revoked, renewal past expiry) flags the property,
    # which hides it from the guest search and blocks bookings.
    def action_activate(self):
        for rec in self:
            if not rec.has_valid_permit:
                raise UserError(_('"%s" cannot go live again without a valid DTCM permit.', rec.name))
        return super().action_activate()

    def action_request_inspection(self):
        for rec in self:
            self.env['sukoon.inspection'].create({'property_id': rec.id})
        return True