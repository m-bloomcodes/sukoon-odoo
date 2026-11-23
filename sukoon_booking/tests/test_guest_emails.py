from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'sukoon')
class TestGuestEmails(TransactionCase):
    """Reserve -> the deposit card is kept as brand + last 4 only, and the guest gets an email straight away.
    Confirm -> the guest gets a booking confirmation email."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env['sukoon.property'])
        owner = cls.env['res.partner'].create({'name': 'Mail Owner'})
        cls.guest = cls.env['res.partner'].create({'name': 'Layla Ahmed', 'email': 'layla.test@example.com'})
        cls.prop = cls.env['sukoon.property'].create({
            'name': 'Mail Villa', 'owner_id': owner.id, 'state': 'active',
            'base_price': 400, 'max_guests': 4, 'cancellation_window': 7})

    def d(self, n):
        return self.today + timedelta(days=n)

    def _mails(self, subject_part):
        return self.env['mail.mail'].sudo().search(
            [('email_to', 'ilike', 'layla.test@example.com'), ('subject', 'ilike', subject_part)])

    def test_01_hold_keeps_only_last4_and_emails_guest(self):
        res = self.env['sukoon.reservation'].create_hold(
            self.prop, self.guest, self.d(20), self.d(22), 2, {'brand': 'Visa', 'last4': '4242'})
        self.assertEqual((res.card_brand, res.card_last4), ('Visa', '4242'))
        mail = self._mails('are held')
        self.assertEqual(len(mail), 1, 'the guest gets one "dates held" email')
        self.assertIn('Visa ending 4242', mail.body_html)
        self.assertIn('/reservation/%s/%s' % (res.id, res.access_token), mail.body_html, 'the email links to Sign & pay')

    def test_02_confirm_emails_guest(self):
        res = self.env['sukoon.reservation'].create_hold(
            self.prop, self.guest, self.d(30), self.d(33), 2, {'brand': 'Visa', 'last4': '4242'})
        booking = res.action_confirm('Layla Ahmed')
        mail = self._mails('%s confirmed' % booking.name)
        self.assertEqual(len(mail), 1, 'the guest gets one confirmation email')
        self.assertIn('/booking/%s/%s' % (booking.id, booking.access_token), mail.body_html)
