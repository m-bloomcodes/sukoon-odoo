from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'sukoon')
class TestIssue(TransactionCase):

    def setUp(self):
        super().setUp()
        owner = self.env['res.partner'].create({'name': 'Own', 'email': 'o@x.com'})
        self.prop = self.env['sukoon.property'].create({'name': 'P', 'owner_id': owner.id, 'state': 'active'})
        self.guest = self.env['res.partner'].create({'name': 'Guest', 'email': 'g@x.com'})
        self.staff = self.env['res.users'].create({
            'name': 'Fixer', 'login': 'fixer@t.com',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id, self.env.ref('sukoon_core.group_staff').id])]})

    def _issue(self, **kw):
        vals = {'property_id': self.prop.id, 'title': 'AC not cooling', 'description': 'warm',
                'reporter_partner_id': self.guest.id}
        vals.update(kw)
        return self.env['sukoon.issue'].create(vals)

    def test_01_triage_keywords(self):
        self.assertEqual(self._issue(title='Water leak in bathroom').priority, 'urgent')
        i = self._issue(title='Dirty towels', description='')
        self.assertEqual(i.category, 'housekeeping')

    def test_02_full_maintenance_flow(self):
        i = self._issue()
        self.assertTrue(i.name.startswith('ISS-'))
        i.action_start_review()
        i.check_issue_valid(True)
        with self.assertRaises(UserError):
            i.submit_estimate(0)
        i.submit_estimate(450)
        self.assertEqual(i.state, 'awaiting_owner')
        i.owner_decide(False, 'too much')
        self.assertEqual(i.state, 'owner_rejected')
        i.submit_estimate(300)
        i.owner_decide(True)
        self.assertEqual(i.state, 'approved')
        i.action_assign(self.staff)
        self.assertEqual(i.state, 'assigned')
        i.start_work()
        self.assertEqual(i.state, 'working')
        with self.assertRaises(UserError):
            i.resolve('')
        i.resolve('Recharged gas')
        self.assertEqual(i.state, 'resolved')
        i.submit_feedback(5, 'great')
        self.assertEqual(i.rating, '5')
        i.review_work()
        self.assertEqual(i.state, 'under_review')
        i.property_ready()
        self.assertEqual(i.state, 'closed')
        self.assertEqual(self.prop.readiness_status, 'ready')

    def test_03_housekeeping_skips_owner(self):
        i = self._issue(title='Dirty sheets')
        i.action_start_review()
        i.check_issue_valid(True)
        i.submit_estimate(0)
        self.assertEqual(i.state, 'approved')

    def test_04_dismiss_and_guards(self):
        i = self._issue()
        i.action_start_review()
        with self.assertRaises(UserError):
            i.dismiss('')
        with self.assertRaises(UserError):
            i.dismiss('duplicate')
        i.check_issue_valid(False)
        i.dismiss('duplicate')
        self.assertEqual(i.state, 'dismissed')
        with self.assertRaises(UserError):
            i.action_assign(self.staff)

    def test_05_gemini_triage_mocked(self):
        from unittest.mock import patch, MagicMock
        self.env['sukoon.util'].set_param('sukoon.gemini_api_key', 'test-key')
        resp = MagicMock()
        resp.json.return_value = {'candidates': [{'content': {'parts': [{'text':
            '{"category": "maintenance", "priority": "urgent", "reason": "water damage risk"}'}]}}]}
        with patch('odoo.addons.sukoon_core.models.ai.requests.post', return_value=resp):
            i = self._issue(title='Strange noise', description='from the wall')
        self.assertEqual(i.priority, 'urgent')
        self.assertIn('water damage', i.ai_summary)
