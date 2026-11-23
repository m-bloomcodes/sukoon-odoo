import base64
import uuid

from odoo.tools.misc import file_open

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SukoonProperty(models.Model):
    _name = 'sukoon.property'
    _description = 'Sukoon Property'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'

    name = fields.Char(required=True, tracking=True)
    owner_id = fields.Many2one('res.partner', string='Property Owner', required=True, tracking=True)
    property_type = fields.Selection([
        ('apartment', 'Apartment'), ('hotel_apartment', 'Hotel apartment'), ('villa', 'Villa'),
        ('townhouse', 'Townhouse'), ('holiday_home', 'Holiday home'), ('cabin', 'Cabin'),
        ('cottage', 'Cottage'), ('guesthouse', 'Guesthouse'), ('beach_house', 'Beach house'),
    ], default='apartment', required=True)
    area = fields.Char(string='Area / Neighbourhood', help='e.g. Dubai Marina')
    address = fields.Char()
    latitude = fields.Float(digits=(10, 6))
    longitude = fields.Float(digits=(10, 6))
    rating = fields.Float(string='Guest rating', digits=(2, 1), help='Average guest rating shown on the website')
    bedrooms = fields.Integer(default=1)
    max_guests = fields.Integer(default=2)
    size_sqm = fields.Integer(string='Size (sqm)')
    description = fields.Text()
    image = fields.Image(max_width=1920, max_height=1920)   # large enough to stay sharp on wide screens
    currency_id = fields.Many2one('res.currency', default=lambda s: s.env.company.currency_id)
    base_price = fields.Monetary(string='Base price / night', currency_field='currency_id')
    cancellation_window = fields.Integer(
        default=7, help='Guests can request a cancellation up to this many days before check-in.')
    state = fields.Selection([
        ('pending_review', 'Pending Review'),
        ('active', 'Active'),
        ('deactivated', 'Deactivated'),
        ('rejected', 'Rejected'),
    ], default='pending_review', required=True, tracking=True)
    rejection_reason = fields.Text(tracking=True)
    is_flagged = fields.Boolean(string='Flagged (non-compliant)', tracking=True,
                                help='Flagged properties cannot be booked.')
    ical_token = fields.Char(string='iCal token', default=lambda s: uuid.uuid4().hex,
                             copy=False, readonly=True)
    ical_import_url = fields.Char(string='External calendar URL (iCal)')
    last_sync = fields.Datetime(readonly=True)
    availability_ids = fields.One2many('sukoon.availability', 'property_id', string='Calendar')
    availability_count = fields.Integer(compute='_compute_availability_count')

    @api.depends('availability_ids')
    def _compute_availability_count(self):
        for rec in self:
            rec.availability_count = len(rec.availability_ids)

    # ------------------------------------------------------------------
    # Status changes (Updating Property Status / Reviewing New Listing)
    # ------------------------------------------------------------------
    def _notify_owner(self, subject, body):
        for rec in self:
            self.env['sukoon.notify'].send(rec.owner_id, subject, body, record=rec)

    def action_approve(self):
        """Approval is directly followed by activation (see reviewNewPropertyListing)."""
        for rec in self:
            if rec.state != 'pending_review':
                raise UserError(_('Only properties pending review can be approved.'))
            rec.write({'state': 'active', 'rejection_reason': False})
            rec._notify_owner(_('Your property was approved'),
                              _('"%s" is now live and bookable.', rec.name))
        return True

    def action_reject(self, reason):
        for rec in self:
            if rec.state != 'pending_review':
                raise UserError(_('Only properties pending review can be rejected.'))
            if not reason:
                raise UserError(_('A rejection reason is required.'))
            rec.write({'state': 'rejected', 'rejection_reason': reason})
            rec._notify_owner(_('Your property was rejected'),
                              _('"%(name)s" was rejected: %(reason)s', name=rec.name, reason=reason))
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reject property'),
            'res_model': 'sukoon.property.reject',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_property_id': self.id},
        }

    def action_activate(self):
        for rec in self:
            if rec.state != 'deactivated':
                raise UserError(_('Only deactivated properties can be reactivated.'))
            rec.state = 'active'
        return True

    def action_deactivate(self):
        for rec in self:
            if rec.state != 'active':
                raise UserError(_('Only active properties can be deactivated.'))
            rec.state = 'deactivated'
            rec._notify_owner(_('Your property was deactivated'),
                              _('"%s" has been deactivated.', rec.name))
        return True

    def action_flag(self):
        self.write({'is_flagged': True})

    def action_unflag(self):
        """Unflagging a Property: only if it is currently flagged."""
        self.filtered('is_flagged').write({'is_flagged': False})

    def action_view_calendar(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Availability calendar'),
            'res_model': 'sukoon.availability',
            'view_mode': 'calendar,list,form',
            'domain': [('property_id', '=', self.id)],
            'context': {'default_property_id': self.id},
        }

    # ------------------------------------------------------------------
    # Availability calendar API (used by all other Sukoon modules)
    # ------------------------------------------------------------------
    def is_bookable(self):
        self.ensure_one()
        return self.state == 'active' and not self.is_flagged

    def is_available(self, date_from, date_to, exclude=None):
        """True when no block overlaps [date_from, date_to). Check-out day is free."""
        self.ensure_one()
        return not self.env['sukoon.availability'].search_count(
            self._overlap_domain(date_from, date_to, exclude))

    def _overlap_domain(self, date_from, date_to, exclude=None):
        domain = [('property_id', '=', self.id),
                  ('date_from', '<', date_to), ('date_to', '>', date_from)]
        if exclude:
            domain += ['!', '&', ('res_model', '=', exclude._name), ('res_id', '=', exclude.id)]
        return domain

    def block_dates(self, date_from, date_to, source, record=None):
        self.ensure_one()
        return self.env['sukoon.availability'].create({
            'property_id': self.id, 'date_from': date_from, 'date_to': date_to,
            'source': source,
            'res_model': record._name if record else False,
            'res_id': record.id if record else 0,
        })

    def release_dates(self, record):
        """Release every block that belongs to the given reservation / booking."""
        self.env['sukoon.availability'].search([
            ('res_model', '=', record._name), ('res_id', '=', record.id)]).unlink()


# ----------------------------------------------------------------------
# Demo photos: the seed data loads only once, so databases that already exist get new photos (and matching
# descriptions) from here. Bump DEMO_PHOTOS_VERSION whenever the files in static/img change.
# ----------------------------------------------------------------------
DEMO_PHOTOS_VERSION = '5'
DEMO_PHOTOS = {
    # xml id: (photo in sukoon_core/static/img, description that matches it)
    'p_lily': ('lily.jpg', 'Quiet suites behind a garden of white lilies, with breakfast on the terrace.'),
    'p_orchid': ('orchid.jpg', 'A white-sand cove with turquoise water and villas on stilts over the sea.'),
    'p_sakura': ('sakura.jpg', 'A lodge under blossoming cherry trees, with a stone path and a quiet flower garden.'),
    'p_peony': ('peony.jpg', 'A classic townhouse with a wrought-iron balcony behind a blossoming pink tree.'),
    'p_wisteria': ('wisteria.jpg', 'A cottage wrapped in lilac wisteria, with shuttered windows and a quiet garden for two.'),
    'p_camellia': ('camellia.jpg', 'A white guesthouse with an infinity pool among palm trees.'),
    'p_cabin': ('cabin.jpg', 'A timber cabin with glowing windows, string lights and a fire pit under the pines at dusk.'),
    'p_magnolia': ('magnolia.jpg', 'A bright two-storey holiday home with wide balconies over a sunflower garden, perfect for families.'),
}


class SukoonPropertyDemoPhotos(models.Model):
    _inherit = 'sukoon.property'

    @api.model
    def _sukoon_refresh_demo_photos(self):
        """Run on install/upgrade: put the current demo photos on the 8 demo properties, once per version."""
        util = self.env['sukoon.util']
        if util.param('sukoon.demo_photos_version') == DEMO_PHOTOS_VERSION:
            return
        for xmlid, (photo, description) in DEMO_PHOTOS.items():
            prop = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if not prop:
                continue
            with file_open('sukoon_core/static/img/%s' % photo, 'rb') as f:
                vals = {'image': base64.b64encode(f.read())}
            if description:
                vals['description'] = description
            prop.sudo().write(vals)
        util.set_param('sukoon.demo_photos_version', DEMO_PHOTOS_VERSION)
