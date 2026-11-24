import base64

from odoo import api, fields, models
from odoo.tools.misc import file_open

# Demo photo galleries (sukoon_booking/static/img/gallery), matched to each demo property's amenities.
# (file, label shown on the photo, amenity code or None). Applied once per version, only to demo properties that
# have no gallery photos yet, so photos added in the back office are never replaced.
DEMO_GALLERY_VERSION = '1'
DEMO_GALLERY = {
    'p_lily': [('bedroom_suite', 'Bedroom', None), ('kitchen_compact', 'Kitchen', 'kitchen'),
               ('garden_hammock', 'Garden', 'garden')],
    'p_orchid': [('pool_sunset', 'Private pool', 'pool'), ('beach_terrace', 'Beach terrace', 'beach'),
                 ('bedroom_pool_view', 'Bedroom', None), ('kitchen_dining', 'Kitchen', 'kitchen'),
                 ('bbq_grill', 'BBQ grill', 'bbq'), ('wash_area', 'Wash area', 'washer')],
    'p_sakura': [('bedroom_blush', 'Bedroom', None), ('kitchen_modern', 'Kitchen', 'kitchen'),
                 ('garden_roses', 'Garden', 'garden'), ('bbq_grill', 'BBQ grill', 'bbq')],
    'p_peony': [('living_room', 'Living room', 'workspace'), ('kitchen_classic', 'Kitchen', 'kitchen'),
                ('wash_area', 'Wash area', 'washer')],
    'p_wisteria': [('bedroom_classic', 'Bedroom', None), ('garden_roses', 'Garden', 'garden'),
                   ('kitchen_compact', 'Kitchen', 'kitchen')],
    'p_camellia': [('pool_evening', 'Private pool', 'pool'), ('terrace_infinity_pool', 'Pool terrace', 'pool'),
                   ('garden_hammock', 'Garden', 'garden')],
    'p_cabin': [('bedroom_timber', 'Bedroom', None), ('bbq_grill', 'BBQ grill', 'bbq'),
                ('kitchen_modern', 'Kitchen', 'kitchen')],
    'p_magnolia': [('bedroom_balcony', 'Bedroom and balcony', 'balcony'), ('kitchen_grand', 'Kitchen', 'kitchen'),
                   ('wash_area', 'Wash area', 'washer')],
}


class SukoonPropertyPhoto(models.Model):
    """One photo in a property's gallery (bedroom, kitchen, pool, ...). The guest site shows them as a slideshow
    after the main photo, each with its label."""
    _name = 'sukoon.property.photo'
    _description = 'Property photo'
    _order = 'sequence, id'

    property_id = fields.Many2one('sukoon.property', required=True, ondelete='cascade', index=True)
    image = fields.Image(required=True, max_width=1920, max_height=1920)
    caption = fields.Char(string='Label', help='Shown on the photo, e.g. "Bedroom". Empty: the amenity name is used.')
    amenity_id = fields.Many2one('sukoon.amenity', string='Shows amenity')
    sequence = fields.Integer(default=10)

    def _label(self):
        self.ensure_one()
        return self.caption or self.amenity_id.name or ''


class SukoonPropertyGallery(models.Model):
    _inherit = 'sukoon.property'

    photo_ids = fields.One2many('sukoon.property.photo', 'property_id', string='Photos')

    @api.model
    def _sukoon_seed_gallery(self):
        util = self.env['sukoon.util']
        if util.param('sukoon.demo_gallery_version') == DEMO_GALLERY_VERSION:
            return
        Photo = self.env['sukoon.property.photo'].sudo()
        for xmlid, photos in DEMO_GALLERY.items():
            prop = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if not prop or prop.photo_ids:
                continue
            for seq, (name, label, amenity) in enumerate(photos, start=1):
                with file_open('sukoon_booking/static/img/gallery/%s.jpg' % name, 'rb') as f:
                    image = base64.b64encode(f.read())
                amen = self.env.ref('sukoon_booking.amenity_%s' % amenity, raise_if_not_found=False) if amenity else False
                Photo.create({'property_id': prop.id, 'image': image, 'caption': label, 'sequence': seq,
                              'amenity_id': amen.id if amen else False})
        util.set_param('sukoon.demo_gallery_version', DEMO_GALLERY_VERSION)
