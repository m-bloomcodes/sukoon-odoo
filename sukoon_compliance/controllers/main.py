import base64

from odoo import http
from odoo.http import request


class SukoonRegister(http.Controller):

    @http.route('/sukoon/register-property', type='http', auth='user', website=True)
    def register_form(self, **kw):
        return request.render('sukoon_compliance.register_page', {'error': kw.get('error'), 'msg': kw.get('msg')})

    @http.route('/sukoon/register-property/submit', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def register_submit(self, **post):
        partner = request.env.user.partner_id
        name = (post.get('name') or '').strip()
        if not name or not post.get('permit_doc'):
            return request.redirect('/sukoon/register-property?error=Name+and+permit+document+are+required')
        prop = request.env['sukoon.property'].sudo().create({
            'name': name, 'owner_id': partner.id, 'area': post.get('area'),
            'address': post.get('address'), 'property_type': post.get('property_type') or 'apartment',
            'bedrooms': int(post.get('bedrooms') or 1), 'max_guests': int(post.get('max_guests') or 2),
            'base_price': float(post.get('base_price') or 0), 'description': post.get('description'),
            'latitude': float(post.get('latitude') or 0), 'longitude': float(post.get('longitude') or 0),
            'state': 'pending_review',
        })
        doc = post['permit_doc']
        permit = request.env['sukoon.permit'].sudo().create({
            'property_id': prop.id, 'document': base64.b64encode(doc.read()),
            'document_name': doc.filename,
        })
        permit.action_scan_document()
        prop.action_request_inspection()
        return request.redirect('/sukoon/my-properties?msg=Property+submitted+for+DTCM+and+listing+review')

    @http.route('/sukoon/my-properties', type='http', auth='user', website=True)
    def my_properties(self, **kw):
        props = request.env['sukoon.property'].sudo().search(
            [('owner_id', '=', request.env.user.partner_id.id)])
        return request.render('sukoon_compliance.my_properties_page', {'props': props, 'msg': kw.get('msg')})
