import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


PDF = b'%PDF-1.4 sample'
DEED = (b'%PDF-1.4 (OWNER) Tj (Owner X) Tj (TYPE) Tj (Villa) Tj (AREA) Tj (Arabian Ranches) Tj '
        b'(ADDRESS) Tj (Saheel Street 12) Tj')


@tagged('post_install', '-at_install', 'sukoon')
class TestCompliance(TransactionCase):
    """UC2 Register & Approve a Property.
    Tests 01-07: the compliance admin. Tests 08-13: the property owner."""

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

    def test_01_new_property_gets_new_permit(self):
        """Every new property shows up for the compliance admin as a New permit."""
        self.assertEqual(len(self.permit), 1)
        self.assertEqual(self.permit.state, 'new')

    def test_02_submit_approve_go_live(self):
        """Submit to DTCM, record the approval, then the listing can go live."""
        with self.assertRaises(UserError):  # no decision before submitting
            self.permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300))
        with self.assertRaises(UserError):  # cannot go live without a valid permit
            self.prop.action_approve()
        self.permit.submit_application('APP-1')
        self.assertEqual(self.permit.state, 'submitted')
        with self.assertRaises(UserError):  # approval document required
            self.permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300))
        self.permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300),
                                    document=self.doc, document_name='permit.txt')
        self.assertEqual(self.permit.state, 'approved')
        self.prop.action_approve()
        self.assertEqual(self.prop.state, 'active')
        self.assertTrue(self.prop.is_bookable())

    def test_03_reject_resubmit(self):
        """A rejection needs a reason; the admin can then resubmit."""
        self.permit.submit_application('APP-1')
        with self.assertRaises(UserError):
            self.permit.record_decision('reject')
        self.permit.record_decision('reject', 'blurry title deed')
        self.assertEqual(self.permit.state, 'rejected')
        self.permit.submit_application('APP-2')
        self.assertEqual((self.permit.state, self.permit.application_ref), ('submitted', 'APP-2'))

    def test_04_revoke_hides_from_live(self):
        """Revoking a valid permit (reason required) takes the listing offline for guests."""
        with self.assertRaises(UserError):  # only a valid permit can be revoked
            self.permit.action_revoke('violation')
        self._approve()
        self.prop.action_approve()
        with self.assertRaises(UserError):  # reason required
            self.permit.action_revoke('')
        self.permit.action_revoke('violation')
        self.assertEqual(self.permit.state, 'revoked')
        self.assertEqual(self.prop.state, 'deactivated')
        self.assertTrue(self.prop.is_flagged)
        self.assertFalse(self.prop.is_bookable())
        with self.assertRaises(UserError):  # cannot go live again without a new permit
            self.prop.action_activate()

    def test_05_reminders_expiring_soon_and_expired(self):
        """Expiring soon inside 90 days, one reminder per threshold, then Expired and hidden."""
        Permit = self.env['sukoon.permit']
        self._approve(days=50)
        self.prop.action_approve()
        self.assertEqual(self.permit.state, 'expiring')
        Permit._cron_permit_reminders()
        Permit._cron_permit_reminders()  # same day again: nothing new
        self.assertEqual(self.permit.reminders_sent, '90,60')
        self.assertEqual(self.env['sukoon.permit.reminder'].search_count([('permit_id', '=', self.permit.id)]), 1)
        self.permit.expiry_date = self.today - timedelta(days=1)
        Permit._cron_permit_reminders()
        self.assertEqual(self.permit.state, 'expired')
        self.assertTrue(self.prop.is_flagged)
        self.assertFalse(self.prop.is_bookable())

    def test_06_renewal(self):
        """Renewal: listing stays valid until expiry, reminders stop, approval sets the new date."""
        self._approve(days=20)
        self.env['sukoon.permit']._cron_permit_reminders()
        self.permit.submit_application('REN-1')
        self.assertEqual(self.permit.state, 'renewal')
        self.assertFalse(self.permit.activity_ids)
        self.assertTrue(self.prop.has_valid_permit)
        new_expiry = self.today + timedelta(days=365)
        self.permit.record_decision('approve', None, 'DXB-2', new_expiry, document=self.doc, document_name='renewed.pdf')
        self.assertEqual((self.permit.state, self.permit.expiry_date), ('approved', new_expiry))

    def test_07_ai_reads_permit(self):
        """Uploading the permit fills the number and dates (on the permit and in Record DTCM decision)."""
        self.permit.write({'document': self.doc, 'document_name': 'permit.txt'})
        self.assertEqual((self.permit.name, str(self.permit.expiry_date)), ('DXB-ABC-12345', '2027-01-10'))
        self.permit.submit_application('APP-1')
        wiz = self.env['sukoon.permit.decision'].new({'permit_id': self.permit.id, 'decision': 'approve',
                                                      'document': self.doc, 'document_name': 'permit.txt'})
        wiz._onchange_document()
        self.assertEqual((wiz.permit_number, str(wiz.expiry_date)), ('DXB-ABC-12345', '2027-01-10'))

    # ================================ owner side ================================

    def _register(self, name='Rose Villa', deed=PDF, with_id=True):
        """What the registration page does: create the property, then store its documents."""
        prop = self.env['sukoon.property'].create({
            'name': name, 'owner_id': self.owner.id, 'state': 'pending_review', 'base_price': 500})
        self.env['sukoon.document'].store('title_deed', deed, 'deed.pdf', prop=prop, offline=True)
        self.env['sukoon.document'].store('noc', PDF, 'noc.pdf', prop=prop, offline=True)
        if with_id:
            self.env['sukoon.document'].store('emirates_id', PDF, 'id.pdf', partner=self.owner, offline=True)
        return prop

    def test_08_owner_registers_a_property(self):
        """The property waits for review with a New permit and all its documents; the ID is saved once."""
        prop = self._register()
        self.assertEqual(prop.state, 'pending_review')
        self.assertEqual(prop.permit_id.state, 'new')
        self.assertEqual(prop.permit_id.document_count, 3)
        self.assertFalse(prop.permit_id.missing_documents)
        second = self._register(name='Tulip Apartment', with_id=False)  # ID not asked again
        self.assertIn('id.pdf', second.permit_id.document_ids.mapped('file_name'))
        self.assertFalse(second.permit_id.missing_documents)

    def test_09_owner_documents_checked(self):
        """Only PDF / JPG / PNG up to 10 MB; a missing title deed or ID is shown to the admin."""
        self.assertTrue(self.env['sukoon.document'].check_upload(b''))
        self.assertTrue(self.env['sukoon.document'].check_upload(b'just some text'))
        self.assertTrue(self.env['sukoon.document'].check_upload(b'%PDF' + b'0' * (11 * 1024 * 1024)))
        for ok in (PDF, b'\x89PNG image', b'\xff\xd8\xff jpeg'):
            self.assertFalse(self.env['sukoon.document'].check_upload(ok))
        Doc = self.env['sukoon.document']
        noc = b'%PDF-1.4 (No Objection Certificate) Tj'
        deed = b'%PDF-1.4 (Title Deed) Tj (DEED NUMBER) Tj (TD-1) Tj'
        self.assertTrue(Doc.check_kind('title_deed', noc))  # a NOC uploaded as the title deed is refused
        self.assertTrue(Doc.check_kind('title_deed', base64.b64decode(self.doc)))  # a permit too
        self.assertFalse(Doc.check_kind('title_deed', deed))
        self.assertFalse(Doc.check_kind('noc', noc))
        prop = self.env['sukoon.property'].create({'name': 'No docs', 'owner_id': self.owner.id, 'base_price': 1})
        self.assertIn('title deed', prop.permit_id.missing_documents)
        self.assertIn('owner ID', prop.permit_id.missing_documents)

    def test_10_ai_reads_owner_documents(self):
        """The title deed fills the property's type, area and address; a deed in another name is flagged."""
        prop = self.env['sukoon.property'].create({
            'name': 'Rose Villa', 'owner_id': self.owner.id, 'property_type': 'apartment', 'base_price': 1})
        self.env['sukoon.document'].store('title_deed', DEED, 'deed.pdf', prop=prop, offline=True)
        self.assertEqual((prop.property_type, prop.area, prop.address), ('villa', 'Arabian Ranches', 'Saheel Street 12'))
        self.assertFalse(prop.permit_id.doc_warnings)
        self.env['sukoon.document'].store('title_deed', b'%PDF-1.4 (OWNER) Tj (Somebody Else) Tj', 'deed2.pdf', prop=prop, offline=True)
        prop.permit_id.invalidate_recordset()
        self.assertIn('Somebody Else', prop.permit_id.doc_warnings)

    def test_11_owner_gets_notices(self):
        """Every permit change gives the owner an unread notice, which they can delete."""
        prop = self._register()
        permit = prop.permit_id
        Notice = self.env['sukoon.owner.notice']
        permit.submit_application('APP-1')
        permit.record_decision('reject', 'blurry title deed')
        permit.submit_application('APP-2')
        permit.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300),
                               document=base64.b64encode(PDF), document_name='permit.pdf')
        notices = Notice.search([('partner_id', '=', self.owner.id)])
        self.assertIn('Permit rejected', notices.mapped('title'))
        self.assertIn('Permit approved', notices.mapped('title'))
        self.assertTrue(all(not n.is_read for n in notices))
        notices[:1].unlink()
        self.assertEqual(Notice.search_count([('partner_id', '=', self.owner.id)]), len(notices) - 1)

    def test_12_goes_live_with_valid_permit_and_passed_inspection(self):
        prop = self._register()
        prop.action_request_inspection()
        with self.assertRaises(UserError):  # no valid permit yet
            prop.action_approve()
        prop.permit_id.submit_application('APP-1')
        prop.permit_id.record_decision('approve', None, 'DXB-1', self.today + timedelta(days=300),
                                       document=base64.b64encode(PDF), document_name='permit.pdf')
        with self.assertRaises(UserError):  # inspection not passed yet
            prop.action_approve()
        prop.inspection_ids.action_pass()
        prop.action_approve()
        self.assertEqual(prop.state, 'active')
        self.assertTrue(prop.is_bookable())

    def test_13_owner_fixes_a_document_after_rejection(self):
        """After a rejection the owner replaces the NOC, the admin sees it and resubmits with it."""
        prop = self._register()
        permit = prop.permit_id
        permit.submit_application('APP-1')
        self.assertTrue(prop.sukoon_details_locked())  # name / address fixed while DTCM checks it
        permit.record_decision('reject', 'The NOC does not mention holiday home use')
        self.assertFalse(prop.sukoon_details_locked())
        # owner replaces the NOC on the property page
        prop.document_ids.filtered(lambda d: d.doc_type == 'noc').unlink()
        self.env['sukoon.document'].store('noc', PDF, 'noc_updated.pdf', prop=prop, offline=True)
        permit._documents_updated()
        self.assertTrue(permit.docs_updated)
        self.assertIn('noc_updated.pdf', permit.document_ids.mapped('file_name'))
        permit.submit_application('APP-2')
        self.assertEqual(permit.state, 'submitted')
        self.assertFalse(permit.docs_updated)
