from odoo.addons.website.controllers.main import Website
from odoo.http import request


class SukoonLogin(Website):
    def _login_redirect(self, uid, redirect=None):
        user = request.env['res.users'].sudo().browse(uid)
        if user._is_internal():
            redirect = '/odoo'
        elif not redirect:
            note = request.session.pop('sk_post_signup_redirect', None)
            redirect = note or '/'
        return super()._login_redirect(uid, redirect=redirect)