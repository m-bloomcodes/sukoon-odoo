from odoo.addons.website.controllers.main import Website
from odoo.http import request


class SukoonLogin(Website):
    """After signing in or signing up, guests and owners go back to the Sukoon site, not Odoo's "My account" page.
    Staff still go to the back office. A ?redirect= in the link (e.g. from the guest site) always wins."""

    def _login_redirect(self, uid, redirect=None):
        if not redirect and not request.env['res.users'].sudo().browse(uid)._is_internal():
            redirect = '/'
        return super()._login_redirect(uid, redirect=redirect)
