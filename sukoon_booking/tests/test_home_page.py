from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'sukoon')
class TestHomePage(HttpCase):
    """The Home page (/sukoon/welcome): the arched doors, who sees which door, the heading font and the
    owner door's fade-in on the next page."""

    def _home(self):
        res = self.url_open('/sukoon/welcome')
        self.assertEqual(res.status_code, 200)
        return res.text

    def test_01_visitor_sees_both_doors(self):
        html = self._home()
        self.assertIn('Welcome to Sukoon', html)
        self.assertIn('Who are you today?', html)
        self.assertIn('sk-door sk-door-guest', html)
        self.assertIn('sk-door sk-door-owner', html)
        self.assertIn('href="/sukoon/register-property"', html)
        self.assertIn('data-walk="1"', html, 'the guest door still plays the walk')
        self.assertIn('class="sk-platform"', html)
        self.assertIn('sk-hall', html, 'the owner door has its hallway behind it')
        self.assertNotIn('class="hang', html, 'the old hanging cards are gone')
        # the walk video the guest door opens onto is still on the page
        self.assertIn('hero_reveal.mp4', html)

    def test_02_guest_sees_only_the_guest_door(self):
        new_test_user(self.env, login='sk_home_guest', groups='base.group_portal', password='sk_home_guest')
        self.authenticate('sk_home_guest', 'sk_home_guest')
        html = self._home()
        self.assertIn('sk-door sk-door-guest', html)
        self.assertNotIn('sk-door sk-door-owner', html)

    def test_03_owner_sees_the_owner_door(self):
        new_test_user(self.env, login='sk_home_owner', groups='base.group_portal,sukoon_core.group_owner',
                      password='sk_home_owner')
        self.authenticate('sk_home_owner', 'sk_home_owner')
        html = self._home()
        self.assertIn('sk-door sk-door-owner', html)

    def test_04_headings_use_cherry_swash(self):
        css = self.url_open('/sukoon_core/static/src/brand/brand.css').text
        self.assertIn('cherry-swash-latin-700-normal.woff2', css)
        self.assertNotIn('Wishful.otf', css)
        font = self.url_open('/sukoon_core/static/fonts/cherry-swash-latin-700-normal.woff2')
        self.assertEqual(font.status_code, 200)

    def test_05_owner_page_fades_in_from_cream(self):
        # the sign-in page carries the small fade-in hook the owner door hands over to
        res = self.url_open('/web/login')
        self.assertEqual(res.status_code, 200)
        self.assertIn("sessionStorage.getItem('sk_door_in')", res.text)
        self.assertIn('sk-door-in', res.text)
