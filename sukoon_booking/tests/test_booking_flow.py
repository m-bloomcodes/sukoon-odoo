from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'sukoon')
class TestBookingFlow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env['sukoon.property'])
        cls.owner = cls.env['res.partner'].create({'name': 'Test Owner'})
        cls.guest = cls.env['res.partner'].create({'name': 'Test Guest', 'email': 'g@test.com'})
        cls.prop = cls.env['sukoon.property'].create({
            'name': 'Test Villa', 'owner_id': cls.owner.id, 'state': 'active',
            'base_price': 500, 'max_guests': 4, 'cancellation_window': 7})
        cls.Res = cls.env['sukoon.reservation']

    def d(self, n):
        return self.today + timedelta(days=n)

    # --- Make Reservation -------------------------------------------------
    def test_01_hold_blocks_dates(self):
        res = self.Res.create_hold(self.prop, self.guest, self.d(20), self.d(23), 2)
        self.assertEqual(res.state, 'held')
        self.assertEqual(res.total_price, 1500)
        self.assertEqual(res.deposit_amount, 300)  # 20 %
        self.assertEqual(res.hold_status, 'authorized')
        self.assertFalse(self.prop.is_available(self.d(21), self.d(22)))
        self.assertTrue(self.prop.is_available(self.d(23), self.d(25)), 'check-out day is free')
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(22), self.d(24), 2)

    def test_02_validation(self):
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(5), self.d(5), 2)
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(-3), self.d(2), 2)
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(30), self.d(32), 9)
        self.prop.is_flagged = True
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(30), self.d(32), 2)

    # --- Cancel Reservation ----------------------------------------------
    def test_03_cancel_releases_hold_and_dates(self):
        res = self.Res.create_hold(self.prop, self.guest, self.d(40), self.d(42), 2)
        res.action_cancel()
        self.assertEqual(res.state, 'cancelled')
        self.assertEqual(res.hold_status, 'released')
        self.assertTrue(self.prop.is_available(self.d(40), self.d(42)))

    def test_04_expired_reservation_cannot_be_cancelled_and_cron_expires(self):
        res = self.Res.create_hold(self.prop, self.guest, self.d(50), self.d(52), 2)
        res.hold_expiry = fields.Datetime.now() - timedelta(minutes=1)
        with self.assertRaises(UserError):
            res.action_cancel()
        self.Res._cron_expire_holds()
        self.assertEqual(res.state, 'expired')
        self.assertTrue(self.prop.is_available(self.d(50), self.d(52)))

    # --- Confirm Booking ---------------------------------------------------
    def test_05_confirm_needs_signature_then_creates_booking(self):
        res = self.Res.create_hold(self.prop, self.guest, self.d(60), self.d(62), 2)
        with self.assertRaises(UserError):
            res.action_confirm('  ')
        booking = res.action_confirm('Test Guest')
        self.assertEqual(res.state, 'confirmed')
        self.assertEqual(booking.state, 'confirmed')
        self.assertEqual(booking.total_price, 1000)
        self.assertEqual(res.hold_status, 'released')
        blocks = self.prop.availability_ids
        self.assertEqual(blocks.mapped('source'), ['booking'])
        self.assertFalse(self.prop.is_available(self.d(60), self.d(61)))

    def _booking(self, start=70, end=72):
        res = self.Res.create_hold(self.prop, self.guest, self.d(start), self.d(end), 2)
        return res.action_confirm('Test Guest')

    # --- Modify Booking ----------------------------------------------------
    def test_06_modification_costs_more_then_additional_payment(self):
        b = self._booking(70, 72)  # 1000
        b.request_modification(self.d(70), self.d(74), 3)  # 4 nights = 2000
        self.assertEqual(b.state, 'modification_requested')
        self.assertFalse(self.prop.is_available(self.d(70), self.d(72)), 'old dates stay blocked until review')
        b.action_approve_modification()
        self.assertEqual(b.state, 'payment_due')
        self.assertEqual(b.amount_due, 1000)
        b.pay_additional()
        self.assertEqual(b.state, 'confirmed')
        self.assertEqual(b.total_price, 2000)
        self.assertFalse(self.prop.is_available(self.d(73), self.d(74)))

    def test_07_modification_cheaper_refund_and_rejected(self):
        b = self._booking(80, 84)  # 2000
        b.request_modification(self.d(80), self.d(82), 2)
        b.action_approve_modification()
        self.assertEqual(b.state, 'confirmed')
        self.assertEqual(b.refund_amount, 1000)
        self.assertEqual(b.refund_ids.state, 'requested')
        b.refund_ids.action_mark_sent()
        self.assertEqual(b.refund_ids.state, 'sent')
        self.assertTrue(self.prop.is_available(self.d(82), self.d(84)), 'released dates are free again')
        b.request_modification(self.d(90), self.d(92), 2)
        b.action_reject_modification()
        self.assertEqual(b.state, 'confirmed')
        self.assertEqual(b.date_from, self.d(80))

    def test_08_modification_unavailable_dates(self):
        b = self._booking(100, 102)
        self.Res.create_hold(self.prop, self.guest, self.d(103), self.d(106), 2)
        with self.assertRaises(UserError):
            b.request_modification(self.d(102), self.d(105), 2)
        self.assertEqual(b.state, 'confirmed', 'booking stays as it was')

    # --- Cancellation request ------------------------------------------------
    def test_09_cancellation_window_and_approval(self):
        far = self._booking(120, 122)
        req = far.request_cancellation('Plans changed', True)
        self.assertEqual(req.state, 'pending')
        self.assertEqual(far.state, 'confirmed', 'the booking stays Confirmed while the request is pending')
        self.assertTrue(far.cancellation_pending)
        with self.assertRaises(UserError):
            far.request_modification(self.d(124), self.d(126), 2)
        req.action_approve()
        self.assertEqual(far.state, 'cancelled')
        self.assertEqual(far.refund_ids.amount, far.total_price, 'a refund is requested for the finance officer')
        self.assertTrue(self.prop.is_available(self.d(120), self.d(122)))
        near = self.env['sukoon.booking'].create({
            'property_id': self.prop.id, 'guest_id': self.guest.id, 'date_from': self.d(3),
            'date_to': self.d(5), 'total_price': 1000})
        with self.assertRaisesRegex(UserError, 'not eligible'):
            near.request_cancellation('x', True)

    def test_10_cancellation_terms_rejected_closes_request(self):
        b = self._booking(130, 132)
        req = b.request_cancellation('x', False)
        self.assertEqual(req.state, 'closed')
        self.assertEqual(b.state, 'confirmed')

    # --- iCal ----------------------------------------------------------------
    def test_11_ical_export(self):
        self._booking(140, 142)
        ics = self.prop.ical_export()
        self.assertIn('BEGIN:VEVENT', ics)
        d1, d2 = self.d(140).strftime('%Y%m%d'), self.d(142).strftime('%Y%m%d')
        self.assertIn('DTSTART;VALUE=DATE:' + d1, ics)
        self.assertIn('DTEND;VALUE=DATE:' + d2, ics)

    def test_12_ical_import_excludes_checkout_and_syncs(self):
        a, b = self.d(150).strftime('%Y%m%d'), self.d(153).strftime('%Y%m%d')
        ics = ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//x//EN\r\nBEGIN:VEVENT\r\nUID:abc-1\r\n'
               'DTSTAMP:20260101T000000Z\r\nDTSTART;VALUE=DATE:%s\r\nDTEND;VALUE=DATE:%s\r\n'
               'SUMMARY:Airbnb\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n' % (a, b))
        out = self.prop.sync_external_calendar(ics)
        self.assertEqual(out['created'], 1)
        self.assertFalse(self.prop.is_available(self.d(151), self.d(152)))
        self.assertTrue(self.prop.is_available(self.d(153), self.d(155)), 'check-out day is not blocked')
        with self.assertRaises(UserError):
            self.Res.create_hold(self.prop, self.guest, self.d(152), self.d(154), 2)
        # feed no longer has the event -> block removed
        empty = 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//x//EN\r\nEND:VCALENDAR\r\n'
        out = self.prop.sync_external_calendar(empty)
        self.assertEqual(out['removed'], 1)
        self.assertTrue(self.prop.is_available(self.d(151), self.d(152)))

    def test_13_overlapping_own_blocks_forbidden(self):
        self.prop.block_dates(self.d(160), self.d(163), 'manual')
        with self.assertRaises(ValidationError):
            self.prop.block_dates(self.d(162), self.d(165), 'manual')

    # --- Statechart additions ------------------------------------------------
    def test_20_check_in_and_completed_by_date(self):
        b = self.env['sukoon.booking'].create({
            'property_id': self.prop.id, 'guest_id': self.guest.id, 'date_from': self.d(0),
            'date_to': self.d(2), 'total_price': 1000})
        self.env['sukoon.booking']._cron_update_stay_status()
        self.assertEqual(b.state, 'checked_in')
        with self.assertRaises(UserError):
            b.request_cancellation('x', True)
        b.date_to = self.d(0)
        self.env['sukoon.booking']._cron_update_stay_status()
        self.assertEqual(b.state, 'completed')
