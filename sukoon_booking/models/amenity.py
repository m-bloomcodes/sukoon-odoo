from odoo import api, fields, models

# Demo amenities per demo property (matches their photos and descriptions). Applied once per version on install or
# upgrade, and only to demo properties that have no amenities yet, so nobody's own choices are overwritten.
DEMO_AMENITIES_VERSION = '1'
DEMO_AMENITIES = {
    'p_lily': ['wifi', 'ac', 'self_checkin', 'kitchen', 'garden', 'parking', 'workspace'],
    'p_orchid': ['wifi', 'ac', 'pool', 'beach', 'kitchen', 'parking', 'balcony', 'washer', 'bbq'],
    'p_sakura': ['wifi', 'ac', 'self_checkin', 'garden', 'parking', 'bbq', 'kitchen'],
    'p_peony': ['wifi', 'ac', 'kitchen', 'balcony', 'washer', 'workspace'],
    'p_wisteria': ['wifi', 'ac', 'self_checkin', 'garden', 'kitchen', 'pets'],
    'p_camellia': ['wifi', 'ac', 'pool', 'parking', 'garden'],
    'p_cabin': ['wifi', 'ac', 'self_checkin', 'bbq', 'parking', 'kitchen', 'pets'],
    'p_magnolia': ['wifi', 'ac', 'kitchen', 'washer', 'parking', 'garden', 'balcony', 'workspace'],
}


class SukoonAmenity(models.Model):
    """Something a property offers (Free Wi-Fi, Private pool, ...). Guests filter stays by them on the guest site."""
    _name = 'sukoon.amenity'
    _description = 'Property amenity'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class SukoonPropertyAmenities(models.Model):
    _inherit = 'sukoon.property'

    amenity_ids = fields.Many2many('sukoon.amenity', string='Amenities')

    @api.model
    def _sukoon_seed_amenities(self):
        util = self.env['sukoon.util']
        if util.param('sukoon.demo_amenities_version') == DEMO_AMENITIES_VERSION:
            return
        for xmlid, codes in DEMO_AMENITIES.items():
            prop = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if not prop or prop.amenity_ids:
                continue
            amenities = self.env['sukoon.amenity']
            for code in codes:
                amenities |= self.env.ref('sukoon_booking.amenity_%s' % code, raise_if_not_found=False) or amenities
            prop.sudo().write({'amenity_ids': [(6, 0, amenities.ids)]})
        util.set_param('sukoon.demo_amenities_version', DEMO_AMENITIES_VERSION)
