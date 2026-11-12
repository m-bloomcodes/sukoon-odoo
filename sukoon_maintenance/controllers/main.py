import base64

from odoo import http
from odoo.http import request
from odoo.tools import consteq


def _q(s):
    from urllib.parse import quote_plus
    return quote_plus(s or '')


class SukoonIssueController(http.Controller):

    @http.route('/sukoon/report', type='http', auth='public', website=True)
    def report_form(self, property=None, **kw):
        props = request.env['sukoon.property'].sudo().search([('state', '=', 'active')])
        sel = int(property) if property and str(property).isdigit() else False
        user = request.env.user
        return request.render('sukoon_maintenance.report_page', {
            'props': props, 'selected': sel, 'error': kw.get('error'),
            'name': user.name if not user._is_public() else '', 'email': user.email if not user._is_public() else ''})

    @http.route('/sukoon/report/submit', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def report_submit(self, **post):
        pid = int(post.get('property_id') or 0)
        title = (post.get('title') or '').strip()
        if not pid or not title:
            return request.redirect('/sukoon/report?error=Property+and+title+are+required')
        user = request.env.user
        vals = {'property_id': pid, 'title': title, 'description': post.get('description'),
                'reporter_name': post.get('name'), 'reporter_email': post.get('email')}
        if not user._is_public():
            vals['reporter_partner_id'] = user.partner_id.id
        photo = post.get('photo')
        if photo and getattr(photo, 'filename', None):
            vals['photo'] = base64.b64encode(photo.read())
        issue = request.env['sukoon.issue'].sudo().create(vals)
        token = issue._portal_ensure_token()
        return request.redirect('/sukoon/issue/%s?access_token=%s&msg=%s' % (
            issue.id, token, _q('Thanks! Your issue was reported.')))

    def _issue(self, issue_id, token, field='access_token'):
        issue = request.env['sukoon.issue'].sudo().browse(issue_id).exists()
        if not issue or not token or not consteq(issue[field] or '', token):
            return None
        return issue

    @http.route('/sukoon/issue/<int:issue_id>', type='http', auth='public', website=True)
    def issue_status(self, issue_id, access_token=None, msg=None, **kw):
        issue = self._issue(issue_id, access_token)
        if not issue:
            return request.not_found()
        return request.render('sukoon_maintenance.issue_page', {'issue': issue, 'token': access_token, 'msg': msg})

    @http.route('/sukoon/issue/<int:issue_id>/feedback', type='http', auth='public', website=True,
                methods=['POST'], csrf=True)
    def issue_feedback(self, issue_id, access_token=None, rating=None, comment=None, **kw):
        issue = self._issue(issue_id, access_token)
        if not issue:
            return request.not_found()
        issue.submit_feedback(rating, comment)
        return request.redirect('/sukoon/issue/%s?access_token=%s&msg=%s' % (issue.id, access_token, _q('Thank you for your feedback!')))

    @http.route('/sukoon/issue/<int:issue_id>/owner', type='http', auth='public', website=True)
    def owner_page(self, issue_id, token=None, **kw):
        issue = self._issue(issue_id, token, 'owner_token')
        if not issue:
            return request.not_found()
        return request.render('sukoon_maintenance.owner_page', {'issue': issue, 'token': token})

    @http.route('/sukoon/issue/<int:issue_id>/owner/decide', type='http', auth='public', website=True,
                methods=['POST'], csrf=True)
    def owner_decide(self, issue_id, token=None, decision=None, note=None, **kw):
        issue = self._issue(issue_id, token, 'owner_token')
        if not issue:
            return request.not_found()
        if issue.state == 'awaiting_owner':
            issue.owner_decide(decision == 'approve', note)
        return request.redirect('/sukoon/issue/%s/owner?token=%s' % (issue.id, token))

    @http.route('/sukoon/property/<int:prop_id>/qr', type='http', auth='public', website=True)
    def property_qr(self, prop_id, **kw):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop:
            return request.not_found()
        return request.render('sukoon_maintenance.qr_page', {'prop': prop})

    @http.route('/sukoon/property/<int:prop_id>/qr.png', type='http', auth='public')
    def property_qr_png(self, prop_id, **kw):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop:
            return request.not_found()
        png = request.env['ir.actions.report'].sudo().barcode('QR', prop.report_url, width=360, height=360)
        return request.make_response(png, headers=[('Content-Type', 'image/png')])
