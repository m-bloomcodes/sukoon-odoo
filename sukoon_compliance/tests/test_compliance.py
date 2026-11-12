import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'sukoon')
class TestCompliance(TransactionCase):

    def setUp(self):
        super().setUp()
        self.owner = self.env['res.partner'].create({'name': 'Owner X'})
        self.prop = self.env['sukoon.property'].create({
            'name': 'Test Villa', 'owner_id': self.owner.id, 'state': 'pending_review', 'base_price': 100})
        text = b'DTCM PERMIT  Permit No: DXB-ABC-12345 issued 2026-01-10 valid until 2027-01-10'
        self.permit = self.env['sukoon.permit'].create({
            'property_id': self.prop.id, 'document': base64.b64encode(text), 'document_name': 'permit.txt'})

    def test_01_scan_fallback(self):
        self.permit.action_scan_document()
        self.assertEqual(self.permit.name, 'DXB-ABC-12345')
        self.assertEqual(str(self.permit.expiry_date), '2027-01-10')

    def test_02_cannot_approve_without_permit_approval(self):
        with self.assertRaises(UserError):
            self.prop.action_approve()

    def test_03_decision_approve_then_listing(self):
        self.permit.record_decision('approve', 'ok', 'DXB-1', fields.Date.today() + timedelta(days=300))
        self.assertEqual(self.permit.state, 'approved')
        self.prop.action_approve()
        self.assertEqual(self.prop.state, 'active')

    def test_04_decision_reject_needs_reason(self):
        with self.assertRaises(UserError):
            self.permit.record_decision('reject')
        self.permit.record_decision('reject', 'blurry')
        self.assertEqual(self.permit.state, 'rejected')

    def test_05_revoke_flags_and_deactivates(self):
        self.permit.record_decision('approve', None, 'DXB-1', fields.Date.today() + timedelta(days=300))
        self.prop.action_approve()
        self.permit.record_decision('revoke', 'violation')
        self.assertTrue(self.prop.is_flagged)
        self.assertEqual(self.prop.state, 'deactivated')

    def test_06_inspection_blocks_listing(self):
        self.permit.record_decision('approve', None, 'DXB-1', fields.Date.today() + timedelta(days=300))
        self.prop.action_request_inspection()
        with self.assertRaises(UserError):
            self.prop.action_approve()
        self.prop.inspection_ids.action_pass()
        self.prop.action_approve()
        self.assertEqual(self.prop.state, 'active')

    def test_07_reminder_and_expiry_cron(self):
        self.permit.record_decision('approve', None, 'DXB-1', fields.Date.today() + timedelta(days=10))
        self.env['sukoon.permit']._cron_permit_reminders()
        self.assertEqual(self.permit.last_reminder, fields.Date.today())
        self.permit.expiry_date = fields.Date.today() - timedelta(days=1)
        self.env['sukoon.permit']._cron_permit_reminders()
        self.assertEqual(self.permit.state, 'expired')
        self.assertTrue(self.prop.is_flagged)

    def test_08_gemini_scan_mocked(self):
        from unittest.mock import patch, MagicMock
        self.env['sukoon.util'].set_param('sukoon.gemini_api_key', 'test-key')
        resp = MagicMock()
        resp.json.return_value = {'candidates': [{'content': {'parts': [{'text':
            '{"permit_number": "DXB-GEM-55555", "issue_date": "2026-02-01", "expiry_date": "2027-02-01"}'}]}}]}
        with patch('odoo.addons.sukoon_core.models.ai.requests.post', return_value=resp) as post:
            self.permit.action_scan_document()
        self.assertTrue(post.called)
        self.assertIn('generativelanguage.googleapis.com', post.call_args[0][0])
        self.assertEqual(self.permit.name, 'DXB-GEM-55555')
        self.assertEqual(str(self.permit.expiry_date), '2027-02-01')
