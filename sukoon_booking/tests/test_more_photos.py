import re

from odoo.tests import HttpCase, tagged
from odoo.tools.misc import file_open


def _img(name):
    with file_open('sukoon_booking/static/img/gallery/%s.jpg' % name, 'rb') as f:
        return f.read()


@tagged('post_install', '-at_install', 'sukoon')
class TestMorePhotos(HttpCase):
    """The registration form's "More photos" become the property's slideshow photos."""

    def test_owner_registers_with_extra_photos(self):
        if 'sukoon.document' not in self.env:
            self.skipTest('sukoon_compliance not installed')
        owner = self.env.ref('sukoon_core.user_owner_sara', raise_if_not_found=False)
        if not owner or not owner.has_group('sukoon_core.group_owner'):
            self.skipTest('demo owner not available')
        self.authenticate('sara@sukoon.test', 'sukoon')
        page = self.url_open('/sukoon/register-property').text
        self.assertIn('name="gallery"', page)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        with file_open('sukoon_compliance/demo/title_deed_p_peony.pdf', 'rb') as f:
            deed = f.read()
        files = [('title_deed', ('deed.pdf', deed, 'application/pdf')),
                 ('id_file', ('id.pdf', deed, 'application/pdf')),
                 ('image', ('main.jpg', _img('bedroom_suite'), 'image/jpeg')),
                 ('gallery', ('a.jpg', _img('kitchen_compact'), 'image/jpeg')),
                 ('gallery', ('b.jpg', _img('pool_sunset'), 'image/jpeg'))]
        res = self.url_open('/sukoon/register-property/submit', data={
            'csrf_token': token, 'name': 'Gallery Test Home', 'property_type': 'villa', 'bedrooms': 2,
            'max_guests': 4, 'base_price': 500, 'id_type': 'emirates_id'}, files=files)
        self.assertEqual(res.status_code, 200)
        prop = self.env['sukoon.property'].search([('name', '=', 'Gallery Test Home')])
        self.assertTrue(prop, res.url)
        self.assertEqual(len(prop.photo_ids), 2, 'both extra photos are in the slideshow')
        self.assertTrue(prop.image, 'the main photo is saved too')

    def test_too_many_extra_photos_is_refused(self):
        if 'sukoon.document' not in self.env:
            self.skipTest('sukoon_compliance not installed')
        self.authenticate('sara@sukoon.test', 'sukoon')
        page = self.url_open('/sukoon/register-property').text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        with file_open('sukoon_compliance/demo/title_deed_p_peony.pdf', 'rb') as f:
            deed = f.read()
        files = [('title_deed', ('deed.pdf', deed, 'application/pdf')),
                 ('id_file', ('id.pdf', deed, 'application/pdf')),
                 ('image', ('main.jpg', _img('bedroom_suite'), 'image/jpeg'))] + \
                [('gallery', ('%s.jpg' % i, _img('kitchen_compact'), 'image/jpeg')) for i in range(7)]
        res = self.url_open('/sukoon/register-property/submit', data={
            'csrf_token': token, 'name': 'Too Many Photos', 'property_type': 'villa'}, files=files)
        self.assertIn('up to 6', res.text)
        self.assertFalse(self.env['sukoon.property'].search([('name', '=', 'Too Many Photos')]))
