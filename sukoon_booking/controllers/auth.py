from odoo.addons.website.controllers.main import Website
from odoo.http import request


class SukoonLogin(Website):
    """After signing in or signing up, guests and owners go back to the Sukoon site, not Odoo's "My account" page.
    Staff still go to the back office. A ?redirect= in the link (e.g. from the guest site) always wins.
    A fresh owner sign-up leaves a one-time note so they land on the registration form instead of the home page."""

    def _login_redirect(self, uid, redirect=None):
        if not redirect:
            note = request.session.pop('sk_post_signup_redirect', None)
            if note:
                redirect = note
            elif not request.env['res.users'].sudo().browse(uid)._is_internal():
                redirect = '/'
        return super()._login_redirect(uid, redirect=redirect)