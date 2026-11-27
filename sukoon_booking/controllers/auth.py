from odoo.addons.website.controllers.main import Website
from odoo.http import request


class SukoonLogin(Website):
    def _login_redirect(self, uid, redirect=None):
        user = request.env['res.users'].sudo().browse(uid)
        if user._is_internal():
            return super()._login_redirect(uid, redirect='/odoo')
        note = request.session.pop('sk_post_signup_redirect', None)
        # a guest or owner sent to the back office (e.g. by opening localhost:8069/odoo) would land on Odoo's
        # "My account" page instead; send them to the Sukoon Home page (the doors) instead
        back_office = (redirect or '').split('?')[0].rstrip('/') in ('/odoo', '/web') or \
            (redirect or '').startswith(('/odoo/', '/web#', '/web?'))
        if note:
            redirect = note
        elif not redirect or back_office:
            redirect = '/'
        return super()._login_redirect(uid, redirect=redirect)