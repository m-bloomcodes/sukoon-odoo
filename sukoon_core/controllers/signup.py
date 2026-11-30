from odoo import http
from odoo.http import request
from odoo.addons.auth_signup.controllers.main import AuthSignupHome

ALLOWED_ROLES = ('guest', 'owner')

# A new account lands on the Home page with the doors, so the person picks "I'm a guest" or "I own a property".
# Exception: someone who signed up in the middle of booking or reporting goes straight back there, so they don't lose their place.
KEEP_REDIRECT = ('#/property', '#/reservation', '#/booking',
                 '/sukoon/property', '/sukoon/reservation', '/sukoon/booking', '/sukoon/report')
DOORS_PAGE = '/'


def _sukoon_role():
    role = request.params.get('role')
    return role if role in ALLOWED_ROLES else 'guest'


class SukoonSignup(AuthSignupHome):

    def get_auth_signup_qcontext(self):
        qcontext = super().get_auth_signup_qcontext()
        redirect = request.params.get('redirect') or ''
        if request.params.get('role') in ALLOWED_ROLES:
            default_role = request.params.get('role')
        elif redirect.startswith('/sukoon/register-property') or redirect.startswith('/sukoon/my-properties'):
            default_role = 'owner'
        else:
            default_role = 'guest'
        qcontext['sukoon_role'] = default_role
        return qcontext
      
    def do_signup(self, qcontext, do_login=True):
        role = _sukoon_role()
        super().do_signup(qcontext, do_login=do_login)
        login = qcontext.get('login')
        if role == 'owner' and login:
            user = request.env['res.users'].sudo().search([('login', '=', login)], limit=1)
            if user and not user._is_internal():
                user._sukoon_make_owner()
        # guests and owners: go to the doors page after signing up (auth.py reads this note once)
        # (only for a real sign-up, not a password reset)
        redirect = request.params.get('redirect') or ''
        if do_login and not any(part in redirect for part in KEEP_REDIRECT):
            request.session['sk_post_signup_redirect'] = DOORS_PAGE
          
    @http.route('/sukoon/become-owner', type='http', auth='user', website=True, methods=['GET', 'POST'], csrf=True)
    def sukoon_become_owner(self, **post):
        user = request.env.user
        if user.has_group('base.group_portal'):
            user._sukoon_make_owner()
            return request.redirect('/sukoon/register-property')
        return request.redirect('/')
