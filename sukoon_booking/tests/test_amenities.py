import json

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'sukoon')
class TestAmenities(HttpCase):
    """Properties carry amenities; the guest site gets them from the API to show and filter by."""

    def test_01_demo_properties_have_amenities(self):
        orchid = self.env.ref('sukoon_core.p_orchid', raise_if_not_found=False)
        if not orchid:
            self.skipTest('demo data not loaded')
        self.assertIn('Private pool', orchid.amenity_ids.mapped('name'))
        self.assertIn('Beach access', orchid.amenity_ids.mapped('name'))

    def test_02_api_sends_amenities(self):
        pool = self.env.ref('sukoon_booking.amenity_pool')
        prop = self.env['sukoon.property'].create({
            'name': 'Amenity Villa', 'owner_id': self.env['res.partner'].create({'name': 'A Owner'}).id,
            'state': 'active', 'base_price': 300, 'max_guests': 4, 'amenity_ids': [(6, 0, pool.ids)]})
        cfg = json.loads(self.url_open('/sukoon/api/config').content)
        self.assertIn([pool.id, 'Private pool'], cfg['amenities'], 'the filter list comes from the amenities')
        props = json.loads(self.url_open('/sukoon/api/properties?guests=1').content)['properties']
        mine = next(p for p in props if p['id'] == prop.id)
        self.assertEqual(mine['amenities'], [{'id': pool.id, 'name': 'Private pool'}])
