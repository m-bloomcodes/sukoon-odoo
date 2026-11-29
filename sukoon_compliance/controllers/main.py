import base64
import io
import logging
import re
import zipfile
from urllib.parse import quote_plus

from odoo import fields, http
from odoo.http import request

from ..models.document import file_kind

_logger = logging.getLogger(__name__)
ID_LABELS = {'emirates_id': 'Emirates ID', 'passport': 'Passport'}
MAX_GALLERY = 6  # extra listing photos on the registration form


def _read(upload):
    """(bytes, filename) of an uploaded file, or (None, None) when nothing was chosen."""
    if not upload or not getattr(upload, 'filename', None):
        return None, None
    return upload.read(), upload.filename


class SukoonRegister(http.Controller):

    def _sukoon_require_owner(self):
        """Blocks owner-only pages for anyone not in the Property Owner group. Server-side, so the URL itself is protected,
        not just the links to it."""
        user = request.env.user
        if not user.has_group('sukoon_core.group_owner'):
            if user.has_group('base.group_user'):
                return request.redirect('/odoo')
            return request.redirect('/')
        return None

    # ---------------------------------------------------------------- register
    @http.route('/sukoon/register-property', type='http', auth='user', website=True)
    def register_form(self, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        partner = request.env.user.partner_id
        return request.render('sukoon_compliance.register_page', {
            'error': kw.get('error'), 'msg': kw.get('msg'),
            'id_on_file': partner.sukoon_valid_id(), 'id_labels': ID_LABELS,
            'property_types': request.env['sukoon.property']._fields['property_type'].selection,
        })

    @http.route('/sukoon/register-property/submit', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def register_submit(self, **post):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        partner = request.env.user.partner_id
        Doc = request.env['sukoon.document']
        back = lambda m: request.redirect('/sukoon/register-property?error=' + quote_plus(m))

        name = (post.get('name') or '').strip()
        if not name:
            return back('Please enter the property name.')

        # documents: validate everything before creating anything
        deed, deed_name = _read(post.get('title_deed'))
        if not deed:
            return back('Please upload the title deed.')
        noc, noc_name = _read(post.get('noc'))
        photo, photo_name = _read(post.get('image'))
        if not photo:
            return back('Please upload a photo of the property.')
        if file_kind(photo) not in ('png', 'jpg') or len(photo) > 10 * 1024 * 1024:
            return back('The property photo must be a JPG or PNG under 10 MB.')
        # optional extra photos for the listing's slideshow (several files in one input)
        gallery = [f.read() for f in request.httprequest.files.getlist('gallery') if f and f.filename]
        if len(gallery) > MAX_GALLERY:
            return back('Please choose up to %s extra photos.' % MAX_GALLERY)
        for raw in gallery:
            if file_kind(raw) not in ('png', 'jpg') or len(raw) > 10 * 1024 * 1024:
                return back('Each extra photo must be a JPG or PNG under 10 MB.')
        id_raw, id_name = _read(post.get('id_file'))
        id_type = post.get('id_type') if post.get('id_type') in ID_LABELS else 'emirates_id'
        if not id_raw and not partner.sukoon_valid_id():
            return back('Please upload your Emirates ID or passport.')
        for raw, label in ((deed, 'Title deed'), (noc, 'NOC'), (id_raw, ID_LABELS[id_type])):
            if raw:
                err = Doc.check_upload(raw)
                if err:
                    return back('%s: %s' % (label, err))

        try:
            prop = self._create_registration(partner, post, deed, deed_name, noc, noc_name, id_raw, id_name, id_type, photo,
                                             gallery=gallery)
        except Exception as exc:  # show the reason on the page instead of a blank "500" error
            request.env.cr.rollback()
            _logger.exception('Sukoon: property registration failed')
            return back('Registration failed: %s: %s' % (type(exc).__name__, exc))
        # Telegram alert for the compliance team (does nothing if Telegram is not set up, never stops the registration)
        request.env['sukoon.notify'].sudo()._telegram(
            'New property registered\n%s registered "%s". Its DTCM permit is waiting on the DTCM Permits board.'
            % (partner.name, prop.name))
        return request.redirect('/sukoon/my-properties?msg=' + quote_plus(
            'Property registered. Our compliance team will apply for the DTCM permit.'))

    def _create_registration(self, partner, post, deed, deed_name, noc, noc_name, id_raw, id_name, id_type, photo=None,
                             gallery=None):
        Doc = request.env['sukoon.document']
        prop = request.env['sukoon.property'].sudo().create({
            'name': (post.get('name') or '').strip(), 'owner_id': partner.id, 'area': post.get('area'),
            'address': post.get('address'), 'property_type': post.get('property_type') or 'apartment',
            'bedrooms': int(post.get('bedrooms') or 1), 'max_guests': int(post.get('max_guests') or 2),
            'base_price': float(post.get('base_price') or 0), 'description': post.get('description'),
            'latitude': float(post.get('latitude') or 0), 'longitude': float(post.get('longitude') or 0),
            'state': 'pending_review',
            'image': base64.b64encode(photo) if photo else False,
        })  # creating the property also creates its "New" DTCM permit for the compliance admin
        # the slideshow photos live in sukoon_booking (sukoon.property.photo); it labels each one with the AI
        if gallery and 'sukoon.property.photo' in request.env:
            request.env['sukoon.property.photo'].sudo().create([
                {'property_id': prop.id, 'image': base64.b64encode(raw), 'sequence': i}
                for i, raw in enumerate(gallery, start=1)])
        Doc.store('title_deed', deed, deed_name, prop=prop)
        if noc:
            Doc.store('noc', noc, noc_name, prop=prop)
        if id_raw:
            Doc.store(id_type, id_raw, id_name, partner=partner,
                      expiry_date=post.get('id_expiry') or False)
        return prop

    @http.route('/sukoon/read-title-deed', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def read_title_deed(self, **post):
        """Called by the registration form as soon as a title deed is chosen: returns what the AI read."""
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        raw, filename = _read(post.get('file'))
        if not raw or request.env['sukoon.document'].check_upload(raw):
            return request.make_json_response({})
        data = request.env['sukoon.ai.scan'].sudo().extract_document(
            'title_deed', base64.b64encode(raw), filename) or {}
        out = {k: data.get(k) for k in ('area', 'address') if data.get(k)}
        if data.get('property_name'):
            out['name'] = data['property_name']
        if data.get('property_type'):
            wanted = data['property_type'].strip().lower().replace('-', ' ')
            for key, label in request.env['sukoon.property']._fields['property_type'].selection:
                if wanted in (key.replace('_', ' '), label.lower()):
                    out['property_type'] = key
                    break
        return request.make_json_response(out)

    # ---------------------------------------------------------------- owner board
    @http.route('/sukoon/my-properties', type='http', auth='user', website=True)
    def my_properties(self, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        partner = request.env.user.partner_id
        props = request.env['sukoon.property'].sudo().search([('owner_id', '=', partner.id)])
        notices = request.env['sukoon.owner.notice'].sudo().search([('partner_id', '=', partner.id)], limit=20)
        return request.render('sukoon_compliance.my_properties_page', {
            'props': props, 'msg': kw.get('msg'), 'error': kw.get('error'),
            'notices': notices, 'unread': len(notices.filtered(lambda n: not n.is_read)),
            'listing_labels': dict(request.env['sukoon.property']._fields['state'].selection),
        })

    @http.route('/sukoon/notices/read', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def notices_read(self, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        request.env['sukoon.owner.notice'].sudo().search([
            ('partner_id', '=', request.env.user.partner_id.id), ('is_read', '=', False)]).write({'is_read': True})
        return request.redirect('/sukoon/my-properties')

    @http.route('/sukoon/notices/<int:notice_id>/delete', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def notice_delete(self, notice_id, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        request.env['sukoon.owner.notice'].sudo().search([
            ('id', '=', notice_id), ('partner_id', '=', request.env.user.partner_id.id)]).unlink()
        return request.redirect('/sukoon/my-properties')

    @http.route('/sukoon/notices/clear', type='http', auth='user', website=True, methods=['POST'], csrf=True)
    def notices_clear(self, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        request.env['sukoon.owner.notice'].sudo().search([
            ('partner_id', '=', request.env.user.partner_id.id)]).unlink()
        return request.redirect('/sukoon/my-properties')

    # ---------------------------------------------------------------- owner: one property
    def _my_property(self, prop_id):
        prop = request.env['sukoon.property'].sudo().browse(prop_id).exists()
        if not prop or prop.owner_id != request.env.user.partner_id:
            return None
        return prop

    @http.route('/sukoon/my-properties/<int:prop_id>', type='http', auth='user', website=True)
    def my_property(self, prop_id, **kw):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        prop = self._my_property(prop_id)
        if not prop:
            return request.not_found()
        docs = prop.document_ids
        return request.render('sukoon_compliance.my_property_page', {
            'p': prop, 'msg': kw.get('msg'), 'error': kw.get('error'),
            'locked': prop.sukoon_details_locked(),
            'deed': docs.filtered(lambda d: d.doc_type == 'title_deed')[:1],
            'noc': docs.filtered(lambda d: d.doc_type == 'noc')[:1],
            'others': docs.filtered(lambda d: d.doc_type == 'other'),
            'property_types': request.env['sukoon.property']._fields['property_type'].selection,
            'listing_labels': dict(request.env['sukoon.property']._fields['state'].selection),
        })

    @http.route('/sukoon/my-properties/<int:prop_id>/save', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def my_property_save(self, prop_id, **post):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        prop = self._my_property(prop_id)
        if not prop:
            return request.not_found()
        url = '/sukoon/my-properties/%s' % prop.id
        try:
            vals = {
                'description': post.get('description') or False,
                'base_price': float(post.get('base_price') or 0),
                'max_guests': max(1, int(post.get('max_guests') or 1)),
                'bedrooms': max(0, int(post.get('bedrooms') or 0)),
            }
        except ValueError:
            return request.redirect(url + '?error=' + quote_plus('Please enter numbers for price, guests and bedrooms.'))
        raw, _name = _read(post.get('image'))
        if raw:
            if file_kind(raw) not in ('png', 'jpg') or len(raw) > 10 * 1024 * 1024:
                return request.redirect(url + '?error=' + quote_plus('The photo must be a JPG or PNG under 10 MB.'))
            vals['image'] = base64.b64encode(raw)
        if not prop.sukoon_details_locked():  # name / address only while the permit is New or Rejected
            name = (post.get('name') or '').strip()
            if not name:
                return request.redirect(url + '?error=' + quote_plus('The property name cannot be empty.'))
            types = dict(prop._fields['property_type'].selection)
            vals.update({'name': name, 'address': post.get('address') or False, 'area': post.get('area') or False})
            if post.get('property_type') in types:
                vals['property_type'] = post['property_type']
        prop.write(vals)
        return request.redirect(url + '?msg=' + quote_plus('Changes saved.'))

    @http.route('/sukoon/my-properties/<int:prop_id>/document', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def my_property_document(self, prop_id, **post):
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        prop = self._my_property(prop_id)
        if not prop:
            return request.not_found()
        url = '/sukoon/my-properties/%s' % prop.id
        doc_type = post.get('doc_type')
        if doc_type not in ('title_deed', 'noc', 'other'):
            return request.redirect(url + '?error=' + quote_plus('Unknown document type.'))
        raw, filename = _read(post.get('file'))
        Doc = request.env['sukoon.document']
        err = Doc.check_upload(raw) if raw else 'Please choose a file.'
        if err:
            return request.redirect(url + '?error=' + quote_plus(err))
        if doc_type in ('title_deed', 'noc'):  # replace the old one
            prop.document_ids.filtered(lambda d: d.doc_type == doc_type).unlink()
        Doc.store(doc_type, raw, filename, prop=prop)
        prop.permit_id.sudo()._documents_updated()
        return request.redirect(url + '?msg=' + quote_plus('Document uploaded. Our compliance team has been notified.'))

    @http.route('/sukoon/my-properties/<int:prop_id>/id', type='http', auth='user', website=True,
                methods=['POST'], csrf=True)
    def my_property_id(self, prop_id, **post):
        """Upload / replace the owner's Emirates ID or passport (saved on the account)."""
        guard = self._sukoon_require_owner()
        if guard:
            return guard
        prop = self._my_property(prop_id)
        if not prop:
            return request.not_found()
        url = '/sukoon/my-properties/%s' % prop.id
        partner = request.env.user.partner_id
        raw, filename = _read(post.get('file'))
        id_type = post.get('id_type') if post.get('id_type') in ID_LABELS else 'emirates_id'
        err = request.env['sukoon.document'].check_upload(raw) if raw else 'Please choose a file.'
        if err:
            return request.redirect(url + '?error=' + quote_plus(err))
        partner.sudo().sukoon_document_ids.filtered(lambda d: d.doc_type in ID_LABELS).unlink()  # keep only the newest
        request.env['sukoon.document'].store(id_type, raw, filename, partner=partner)
        props = request.env['sukoon.property'].sudo().search([('owner_id', '=', partner.id)])
        props.permit_id._documents_updated()
        return request.redirect(url + '?msg=' + quote_plus('%s saved on your account.' % ID_LABELS[id_type]))

    # ---------------------------------------------------------------- admin: download all as zip
    @http.route('/sukoon/permit/<int:permit_id>/documents.zip', type='http', auth='user')
    def permit_documents_zip(self, permit_id, **kw):
        user = request.env.user
        permit = request.env['sukoon.permit'].sudo().browse(permit_id).exists()
        if not permit:
            return request.not_found()
        is_compliance = user.has_group('sukoon_core.group_compliance')
        is_property_owner = permit.property_id.owner_id == user.partner_id
        if not (is_compliance or is_property_owner):
            return request.not_found()
        buf = io.BytesIO()
        labels = dict(request.env['sukoon.document']._fields['doc_type'].selection)
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            used = set()
            for doc in permit.sudo().document_ids:
                raw = base64.b64decode(doc.file or b'')
                ext = file_kind(raw) or (doc.file_name or 'file.bin').rsplit('.', 1)[-1]
                base = '%s - %s' % (labels.get(doc.doc_type), doc.file_name or doc.id)
                base = re.sub(r'[\\/:*?"<>|]+', '_', base.rsplit('.', 1)[0])
                fname, n = '%s.%s' % (base, ext), 2
                while fname in used:
                    fname, n = '%s (%s).%s' % (base, n, ext), n + 1
                used.add(fname)
                zf.writestr(fname, raw)
        permit.sudo().docs_updated = False  # the admin has the latest documents now
        safe = re.sub(r'[^A-Za-z0-9_-]+', '_', permit.property_id.name or 'property')
        return request.make_response(buf.getvalue(), headers=[
            ('Content-Type', 'application/zip'),
            ('Content-Disposition', 'attachment; filename="%s_documents_%s.zip"' % (safe, fields.Date.today())),
        ])