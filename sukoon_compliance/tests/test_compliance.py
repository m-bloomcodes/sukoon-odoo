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
        self.today = fields.Date.today()
        self.owner = self.env['res.partner'].create({'name': 'Owner X'})
        self.prop = self.env['sukoon.property'].create({
            'name': 'Test Villa', 'owner_id': self.owner.id, 'state': 'pending_review', 'base_price': 100})
        self.permit = self.prop.permit_ids
        self.doc = base64.b64encode(b'DTCM PERMIT  Permit No: DXB-ABC-12345 issued 2026-01-10 valid until 2027-01-10')

    def _approve(self, days=300):
        self.permit.submit_application('APP-1')
        self.permit.record_decision('approve', 'ok', 'DXB-1', self.today + timedelta(days=days),
                                    document=self.doc, document_name='permit.txt')

    # ---- permit is created automatically ----
    def test_01_new_property_gets_new_permit(self):
        self.assertEqual(len(self.permit), 1)
        self.assertEqual(self.permit.state, 'new')

    def test_02_website_style_create_reuses_new_permit(self):
        """The registration page still creates a permit itself: it must fill the automatic one, not add a second."""
        permit = self.env['sukoon.permit'].create({
            'property_id': self.prop.id, 'document': self.doc, 'document_name': 'permit.txt'})
        self.assertEqual(permit, self.permit)
        self.assertEqual(len(self.prop.permit_ids), 1)

    def test_03_scan_fallback(self):
        self.permit.write({'document': self.doc, 'document_name': 'permit.txt'})
        self.permit.action_scan_document()
        self.assertEqual(self.permit.name, 'DXB-ABC-12345')
        self.assertEqual(str(self.permit.expiry_date), '2027-01-10')

    # ---- submit -> decision ----
    def test_04_cannot_decide_before_submitting(self):
        with self.assertRaises(UserError):
            self.permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300))

    def test_05_approve_then_listing(self):
        with self.assertRaises(UserError):
            self.prop.action_approve()
        self._approve()
        self.assertEqual(self.permit.state, 'approved')
        self.assertTrue(self.prop.has_valid_permit)
        self.prop.action_approve()
        self.assertEqual(self.prop.state, 'active')

    def test_06_approve_needs_document(self):
        self.permit.submit_application('APP-1')
        with self.assertRaises(UserError):
            self.permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300))

    def test_07_reject_needs_reason_then_resubmit(self):
        self.permit.submit_application('APP-1')
        with self.assertRaises(UserError):
            self.permit.record_decision('reject')
        self.permit.record_decision('reject', 'blurry title deed')
        self.assertEqual(self.permit.state, 'rejected')
        self.permit.submit_application('APP-2')
        self.assertEqual(self.permit.state, 'submitted')
        self.assertEqual(self.permit.application_ref, 'APP-2')

    def test_08_decision_wizard_reads_document(self):
        self.permit.submit_application('APP-1')
        wiz = self.env['sukoon.permit.decision'].new({'permit_id': self.permit.id, 'decision': 'approve',
                                                      'document': self.doc, 'document_name': 'permit.txt'})
        wiz._onchange_document()
        self.assertEqual(wiz.permit_number, 'DXB-ABC-12345')
        self.assertEqual(str(wiz.expiry_date), '2027-01-10')

    # ---- revoke ----
    def test_09_revoke_flags_and_deactivates(self):
        self._approve()
        self.prop.action_approve()
        with self.assertRaises(UserError):
            self.permit.action_revoke('')
        self.permit.action_revoke('violation')
        self.assertEqual(self.permit.state, 'revoked')
        self.assertTrue(self.prop.is_flagged)
        self.assertEqual(self.prop.state, 'deactivated')

    def test_10_cannot_revoke_unapproved(self):
        with self.assertRaises(UserError):
            self.permit.action_revoke('violation')

    # ---- inspection rule (unchanged) ----
    def test_11_inspection_blocks_listing(self):
        self._approve()
        self.prop.action_request_inspection()
        with self.assertRaises(UserError):
            self.prop.action_approve()
        self.prop.inspection_ids.action_pass()
        self.prop.action_approve()
        self.assertEqual(self.prop.state, 'active')

    # ---- daily check: expiring soon, reminders, expired ----
    def test_12_expiring_reminders_and_expiry(self):
        self._approve(days=50)
        self.assertEqual(self.permit.state, 'expiring')  # inside the 90-day window
        Permit = self.env['sukoon.permit']
        Permit._cron_permit_reminders()
        self.assertEqual(self.permit.reminders_sent, '90,60')
        self.assertEqual(len(self.permit.activity_ids), 1)
        Permit._cron_permit_reminders()  # same day again: nothing new
        self.assertEqual(self.permit.reminders_sent, '90,60')
        self.permit.expiry_date = self.today - timedelta(days=1)
        Permit._cron_permit_reminders()
        self.assertEqual(self.permit.state, 'expired')
        self.assertTrue(self.prop.is_flagged)
        self.assertFalse(self.permit.activity_ids)

    # ---- renewal ----
    def test_13_renewal_approved(self):
        self._approve(days=20)
        self.env['sukoon.permit']._cron_permit_reminders()
        self.permit.submit_application('REN-1')
        self.assertEqual(self.permit.state, 'renewal')
        self.assertFalse(self.permit.activity_ids)
        self.assertTrue(self.prop.has_valid_permit)  # old permit still valid until expiry
        self.permit.record_decision('approve', None, 'DXB-2', self.today + timedelta(days=365),
                                    document=self.doc, document_name='renewed.pdf')
        self.assertEqual(self.permit.state, 'approved')
        self.assertEqual(self.permit.name, 'DXB-2')
        self.assertFalse(self.permit.reminders_sent)

    def test_14_renewal_rejected_goes_back(self):
        self._approve(days=20)
        self.permit.submit_application('REN-1')
        self.permit.record_decision('reject', 'missing NOC')
        self.assertEqual(self.permit.state, 'expiring')

    def test_15_gemini_scan_mocked(self):
        from unittest.mock import patch, MagicMock
        self.permit.write({'document': self.doc, 'document_name': 'permit.txt'})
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

    # ---- owner notices ----
    def test_16_owner_gets_notices(self):
        Notice = self.env['sukoon.owner.notice']
        self._approve()
        titles = Notice.search([('partner_id', '=', self.owner.id)]).mapped('title')
        self.assertIn('Permit application submitted', titles)
        self.assertIn('Permit approved', titles)
        self.permit.action_revoke('violation')
        last = Notice.search([('partner_id', '=', self.owner.id)], limit=1)
        self.assertEqual(last.title, 'Permit revoked')
        self.assertEqual(last.level, 'danger')
        self.assertFalse(last.is_read)

    # ---- reminder log: failed when the owner has no email, resend works ----
    def test_17_reminder_log_failed_then_resend(self):
        self._approve(days=20)
        self.env['sukoon.permit']._cron_permit_reminders()
        log = self.env['sukoon.permit.reminder'].search([('permit_id', '=', self.permit.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.status, 'failed')  # Owner X has no email
        self.owner.email = 'owner.x@example.com'
        log.action_resend()
        self.assertEqual(log.status, 'sent')
        data = self.env['sukoon.permit.reminder'].get_log_data()
        self.assertEqual(data['counts']['sent'], 1)

    # ---- documents ----
    def test_18_documents_on_permit(self):
        Doc = self.env['sukoon.document']
        pdf = b'%PDF-1.4 test'
        self.assertIn('title deed', self.permit.missing_documents)
        self.assertTrue(Doc.check_upload(b'not a pdf'))
        self.assertFalse(Doc.check_upload(pdf))
        Doc.store('title_deed', pdf, 'deed.pdf', prop=self.prop)
        Doc.store('passport', pdf, 'passport.pdf', partner=self.owner)
        self.permit.invalidate_recordset()
        self.assertFalse(self.permit.missing_documents)
        self.assertEqual(self.permit.document_count, 2)
        # the owner's passport is reused for a second property
        prop2 = self.env['sukoon.property'].create({'name': 'Second', 'owner_id': self.owner.id, 'base_price': 50})
        self.assertIn('passport.pdf', prop2.permit_ids.document_ids.mapped('file_name'))

    # ---- guests never see a property without a valid permit ----
    def test_19_not_bookable_without_valid_permit(self):
        self._approve()
        self.prop.action_approve()
        self.assertTrue(self.prop.is_bookable())
        self.permit.action_revoke('violation')
        self.assertFalse(self.prop.is_bookable())
        with self.assertRaises(UserError):
            self.prop.action_activate()

    def test_20_dashboard_data(self):
        data = self.env['sukoon.permit'].get_dashboard_data()
        row = next(r for r in data['rows'] if r['id'] == self.permit.id)
        self.assertTrue(row['is_new'])
        self.assertEqual(row['step'], 'submit')
        self.assertGreaterEqual(data['counts']['new'], 1)

    # ---- owner edits ----
    def test_21_details_lock_after_submission(self):
        self.assertFalse(self.prop.sukoon_details_locked())
        self.permit.submit_application('APP-1')
        self.assertTrue(self.prop.sukoon_details_locked())
        self.permit.record_decision('reject', 'wrong address')
        self.assertFalse(self.prop.sukoon_details_locked())

    def test_22_owner_upload_highlights_permit(self):
        self.permit._documents_updated()
        self.assertTrue(self.permit.docs_updated)
        row = next(r for r in self.env['sukoon.permit'].get_dashboard_data()['rows'] if r['id'] == self.permit.id)
        self.assertTrue(row['docs_updated'])
        self.permit.submit_application('APP-1')
        self.assertFalse(self.permit.docs_updated)

    def test_23_permit_form_upload_reads_document(self):
        self.permit.write({'document': self.doc, 'document_name': 'permit.txt'})
        result = self.permit._onchange_document_scan()
        self.assertEqual(self.permit.name, 'DXB-ABC-12345')
        self.assertEqual(str(self.permit.expiry_date), '2027-01-10')
        self.assertEqual(result['warning']['title'], 'Document read')

    def test_24_status_follows_expiry_date(self):
        self._approve(days=20)
        self.assertEqual(self.permit.state, 'expiring')
        self.env['sukoon.permit']._cron_permit_reminders()
        self.assertTrue(self.permit.reminders_sent)
        self.permit.expiry_date = self.today + timedelta(days=361)  # new permit uploaded on the form
        self.assertEqual(self.permit.state, 'approved')
        self.assertFalse(self.permit.reminders_sent)
        self.assertFalse(self.permit.activity_ids)
        self.permit.expiry_date = self.today + timedelta(days=30)
        self.assertEqual(self.permit.state, 'expiring')

    # ---- AI reads the owner's documents ----
    def test_25_title_deed_fills_existing_property_fields(self):
        Doc = self.env['sukoon.document']
        self.prop.write({'property_type': 'apartment', 'area': False, 'address': False})
        deed = (b'%PDF-1.4 (DEED NUMBER) Tj (TD-1001) Tj (OWNER) Tj (Owner X) Tj (PROPERTY) Tj (Test Villa) Tj '
                b'(TYPE) Tj (Villa) Tj (AREA) Tj (Arabian Ranches) Tj (ADDRESS) Tj (Saheel Street 12) Tj')
        doc = Doc.store('title_deed', deed, 'deed.pdf', prop=self.prop, offline=True)
        self.assertEqual(self.prop.property_type, 'villa')
        self.assertEqual(self.prop.area, 'Arabian Ranches')
        self.assertEqual(self.prop.address, 'Saheel Street 12')
        self.assertEqual(self.prop.name, 'Test Villa')
        self.assertEqual(doc.ai_value('deed_number'), 'TD-1001')
        self.assertFalse(self.permit.doc_warnings)

    def test_26_document_check_warns(self):
        Doc = self.env['sukoon.document']
        Doc.store('title_deed', b'%PDF-1.4 (OWNER) Tj (Somebody Else) Tj', 'deed.pdf', prop=self.prop, offline=True)
        Doc.store('noc', b'%PDF-1.4 (REFERENCE) Tj (NOC-1) Tj', 'noc.pdf', prop=self.prop, offline=True)
        self.permit.invalidate_recordset()
        self.assertIn('Somebody Else', self.permit.doc_warnings)
        Doc.store('emirates_id', b'%PDF-1.4 (FULL NAME) Tj (Owner X) Tj (ID NUMBER) Tj (784-1) Tj',
                  'id.pdf', partner=self.owner, offline=True)
        self.assertEqual(self.owner.sukoon_document_ids.ai_value('id_number'), '784-1')
