from odoo import http
from odoo.http import request
from odoo.addons.auth_signup.controllers.main import AuthSignupHome

ALLOWED_ROLES = ('guest', 'owner')


class SukoonSignup(AuthSignupHome):

    def get_auth_signup_qcontext(self):
        qcontext = super().get_auth_signup_qcontext()
        redirect = request.params.get('redirect') or ''
        posted_role = request.params.get('role')
        if posted_role in ALLOWED_ROLES:
            role = posted_role
        elif redirect.startswith('/sukoon/register-property') or redirect.startswith('/sukoon/my-properties'):
            role = 'owner'
        else:
            role = 'guest'
        qcontext['sukoon_role'] = qcontext.get('role') if qcontext.get('role') in ALLOWED_ROLES else role
        return qcontext

    def do_signup(self, qcontext):
        role = qcontext.get('role')
        role = role if role in ALLOWED_ROLES else 'guest'
        super().do_signup(qcontext)
        login = qcontext.get('login')
        if role == 'owner' and login:
            user = request.env['res.users'].sudo().search([('login', '=', login)], limit=1)
            if user and not user._is_internal():
                user._sukoon_make_owner()
                request.session['sk_post_signup_redirect'] = '/sukoon/register-property'

    @http.route('/sukoon/become-owner', type='http', auth='user', website=True, methods=['GET', 'POST'], csrf=True)
    def sukoon_become_owner(self, **post):
        user = request.env.user
        if user.has_group('base.group_portal'):
            user._sukoon_make_owner()
            return request.redirect('/sukoon/register-property')
        return request.redirect('/')