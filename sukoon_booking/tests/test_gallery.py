import base64
import json

from odoo.tests import HttpCase, tagged
from odoo.tools.misc import file_open


@tagged('post_install', '-at_install', 'sukoon')
class TestGallery(HttpCase):
    """Each property has a photo gallery; the guest site gets it from the API and shows it as a slideshow."""

    def test_01_demo_gallery_matches_amenities(self):
        orchid = self.env.ref('sukoon_core.p_orchid', raise_if_not_found=False)
        if not orchid:
            self.skipTest('demo data not loaded')
        self.assertEqual(orchid.photo_ids[:1]._label(), 'Private pool')
        shown = orchid.photo_ids.mapped('amenity_id')
        self.assertTrue(shown <= orchid.amenity_ids, 'gallery photos only show amenities the property has')

    def test_02_api_and_photo_route(self):
        with file_open('sukoon_booking/static/img/gallery/kitchen_compact.jpg', 'rb') as f:
            img = base64.b64encode(f.read())
        prop = self.env['sukoon.property'].create({
            'name': 'Gallery Villa', 'owner_id': self.env['res.partner'].create({'name': 'G Owner'}).id,
            'state': 'active', 'base_price': 300, 'max_guests': 4})
        photo = self.env['sukoon.property.photo'].create({
            'property_id': prop.id, 'image': img, 'amenity_id': self.env.ref('sukoon_booking.amenity_kitchen').id})
        data = json.loads(self.url_open('/sukoon/api/property/%s' % prop.id).content)['property']
        self.assertEqual(data['gallery'], [{'src': '/sukoon/photo/%s' % photo.id, 'label': 'Kitchen'}],
                         'with no label, the amenity name is shown')
        res = self.url_open('/sukoon/photo/%s' % photo.id)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.headers['Content-Type'].startswith('image/'))
