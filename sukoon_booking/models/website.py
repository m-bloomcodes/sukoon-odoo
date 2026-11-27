from odoo import api, models

GUEST_SITE = '/sukoon_booking/static/frontend/index.html?v=20'   # bump ?v= whenever index.html changes


class Website(models.Model):
    _inherit = 'website'

    @api.model
    def _sukoon_setup_menus(self):
        """Builds the Sukoon header menu on every website, showing each tab only to the people it is for.

        The same tabs, in the same order, as the Guest site's header:
        Visitor (not signed in): Home, Stays, My trips, Report an issue (signs in first), Contact us
        Guest (signed in):        Home, Stays, My trips, Report an issue, Contact us
        Property owner:           Home, Stays, My trips, List your property, My properties, Report an issue, Contact us
        Staff:                    Home, Stays, My trips, Report an issue, Contact us (they work in the back office)
        Runs on every install/upgrade; it replaces older copies of these menus, including ones added by hand.
        """
        env = self.env
        public, portal, internal = env.ref('base.group_public'), env.ref('base.group_portal'), env.ref('base.group_user')
        owner = env.ref('sukoon_core.group_owner', raise_if_not_found=False)
        owners = owner or internal
        spec = [
            # name,               url,                         sequence, visible to (empty = everyone)
            ('Stays',              GUEST_SITE,                  20, []),
            ('My trips',           GUEST_SITE + '#/trips',      25, []),
            ('List your property', '/sukoon/register-property', 30, [owners]),   # new owners: the Home page's "I own a property" card
            ('My properties',      '/sukoon/my-properties',     40, [owners]),
            ('Report an issue',    '/sukoon/report',            50, [portal, internal]),
            ('Report an issue',    '/web/login?redirect=/sukoon/report', 50, [public]),   # a report needs a signed-in guest
            ('Contact us',         '/contactus',                60, []),
        ]
        ours = [s[1].split('?')[0].split('#')[0] for s in spec] + ['/sukoon/search']   # compare without ?v=...
        Menu = env['website.menu'].sudo()
        for website in self.sudo().search([]):
            if 'auth_signup_uninvited' in website._fields:
                website.auth_signup_uninvited = 'b2c'          # "Don't have an account? Sign up" on the sign-in page
            top = website.menu_id
            if not top:
                continue
            old = Menu.search([('website_id', '=', website.id), ('id', '!=', top.id)]).filtered(
                lambda m: (m.url or '').split('?')[0].split('#')[0] in ours)
            old.unlink()
            for name, url, seq, groups in spec:
                Menu.create({'name': name, 'url': url, 'parent_id': top.id, 'website_id': website.id,
                             'sequence': seq, 'group_ids': [(6, 0, [g.id for g in groups])]})
        return True
