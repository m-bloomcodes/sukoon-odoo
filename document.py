import base64
import json
import re

from odoo.tools import file_open

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

OWNER_TYPES = ('emirates_id', 'passport')
PROPERTY_TYPES = ('title_deed', 'noc', 'other')
DOC_TYPES = [
    ('emirates_id', 'Emirates ID'),
    ('passport', 'Passport'),
    ('title_deed', 'Title deed'),
    ('noc', 'Building NOC'),
    ('other', 'Other'),
]
ALLOWED = {b'%PDF': 'pdf', b'\x89PNG': 'png', b'\xff\xd8\xff': 'jpg'}
MAX_SIZE = 10 * 1024 * 1024  # 10 MB


def _tokens(text):
    return set(re.findall(r'[a-z0-9]+', (text or '').lower()))


def same_text(a, b, ratio=0.6):
    """True when two names / addresses clearly refer to the same thing (or one is missing)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return True
    if ta <= tb or tb <= ta:
        return True
    return len(ta & tb) / min(len(ta), len(tb)) >= ratio


def file_kind(raw):
    """'pdf' / 'png' / 'jpg' or None when the file is not an accepted type."""
    for magic, kind in ALLOWED.items():
        if raw[:len(magic)] == magic:
            return kind
    return None


class SukoonDocument(models.Model):
    """Owner documents (Emirates ID / passport) live on the owner's account and are reused for every
    property. Property documents (title deed, NOC) live on the property."""
    _name = 'sukoon.document'
    _description = 'Owner / property document'
    _order = 'doc_type, id desc'

    doc_type = fields.Selection(DOC_TYPES, string='Document', required=True)
    partner_id = fields.Many2one('res.partner', string='Owner', ondelete='cascade', index=True)
    property_id = fields.Many2one('sukoon.property', ondelete='cascade', index=True)
    file = fields.Binary(required=True, attachment=True)
    file_name = fields.Char()
    expiry_date = fields.Date(help='For IDs and passports')
    is_expired = fields.Boolean(compute='_compute_is_expired')
    ai_data = fields.Text(string='Read by AI', readonly=True)
    ai_source = fields.Char(string='Read by', readonly=True)
    ai_summary = fields.Char(string='What the AI read', compute='_compute_ai_summary')

    @api.depends('ai_data')
    def _compute_ai_summary(self):
        labels = {'deed_number': 'Deed', 'owner_name': 'Owner', 'plot_number': 'Plot', 'address': 'Address',
                  'reference': 'Ref', 'issued_by': 'By', 'allows_holiday_home': 'Holiday home allowed',
                  'full_name': 'Name', 'id_number': 'ID no.', 'expiry_date': 'Expires'}
        for rec in self:
            try:
                data = json.loads(rec.ai_data or '{}')
            except ValueError:
                data = {}
            parts = ['%s: %s' % (label, ('yes' if data[k] is True else 'no' if data[k] is False else data[k]))
                     for k, label in labels.items() if data.get(k) not in (None, '')]
            rec.ai_summary = ', '.join(parts)

    def _fill_property_from_deed(self, data):
        """Save what the title deed says into the property's existing fields
        (type, area, address; name only when empty)."""
        prop = self.property_id.sudo()
        vals = {}
        if data.get('property_name') and not prop.name:
            vals['name'] = data['property_name']
        if data.get('area'):
            vals['area'] = data['area']
        if data.get('address'):
            vals['address'] = data['address']
        if data.get('property_type'):
            wanted = data['property_type'].strip().lower().replace('-', ' ')
            for key, label in prop._fields['property_type'].selection:
                if wanted in (key.replace('_', ' '), label.lower()):
                    vals['property_type'] = key
                    break
        vals = {k: v for k, v in vals.items() if prop[k] != v}
        if vals:
            prop.write(vals)

    def ai_value(self, key):
        try:
            return json.loads(self.ai_data or '{}').get(key)
        except ValueError:
            return None

    def action_ai_read(self, offline=False):
        """Read the document with AI and save what it found on the property / owner."""
        for rec in self:
            data = self.env['sukoon.ai.scan'].extract_document(rec.doc_type, rec.file, rec.file_name, offline=offline)
            if not data:
                continue
            source = data.pop('source', '')
            rec.sudo().write({'ai_data': json.dumps(data), 'ai_source': source})
            if rec.doc_type == 'title_deed' and rec.property_id:
                rec._fill_property_from_deed(data)
            elif rec.doc_type in OWNER_TYPES and data.get('expiry_date') and not rec.expiry_date:
                try:
                    rec.sudo().expiry_date = fields.Date.to_date(data['expiry_date'])
                except (ValueError, TypeError):
                    pass
        return True

    @api.depends('expiry_date')
    def _compute_is_expired(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.is_expired = bool(rec.expiry_date and rec.expiry_date < today)

    @api.depends('doc_type', 'file_name')
    def _compute_display_name(self):
        labels = dict(DOC_TYPES)
        for rec in self:
            rec.display_name = labels.get(rec.doc_type, '') + (' – %s' % rec.file_name if rec.file_name else '')

    @api.constrains('doc_type', 'partner_id', 'property_id')
    def _check_owner_or_property(self):
        for rec in self:
            if rec.doc_type in OWNER_TYPES and not rec.partner_id:
                raise ValidationError(_('An ID or passport belongs to an owner.'))
            if rec.doc_type in PROPERTY_TYPES and not rec.property_id:
                raise ValidationError(_('A title deed / NOC belongs to a property.'))

    @api.model
    def check_upload(self, raw):
        """Validate an uploaded file (validateDocument). Returns an error message or False."""
        if not raw:
            return _('The file is empty.')
        if len(raw) > MAX_SIZE:
            return _('The file is larger than 10 MB.')
        if not file_kind(raw):
            return _('Only PDF, JPG or PNG files are accepted.')
        return False

    KIND_LABELS = {'title_deed': 'a title deed', 'noc': 'a NOC', 'id': 'an ID or passport',
                   'permit': 'a DTCM permit', 'other': 'another kind of document'}

    @api.model
    def check_kind(self, doc_type, raw):
        """Error message when the file is clearly another document than the one asked for, else False.
        Files the system cannot read are accepted (the admin still checks them)."""
        expected = 'id' if doc_type in OWNER_TYPES else doc_type
        if expected not in ('title_deed', 'noc', 'id', 'permit') or not raw:
            return False
        found = self.env['sukoon.ai.scan'].sudo().detect_kind(base64.b64encode(raw))
        if found and found != expected:
            return _('This file looks like %(found)s, not %(expected)s. Please upload %(expected)s.',
                     found=_(self.KIND_LABELS[found]), expected=_(self.KIND_LABELS[expected]))
        return False

    @api.model
    def store(self, doc_type, raw, filename, partner=None, prop=None, expiry_date=None, offline=False):
        vals = {'doc_type': doc_type, 'file': base64.b64encode(raw), 'file_name': filename,
                'expiry_date': expiry_date or False}
        if doc_type in OWNER_TYPES:
            vals['partner_id'] = partner.id
        else:
            vals['property_id'] = prop.id
        doc = self.sudo().create(vals)
        if doc_type in ('title_deed', 'noc') or doc_type in OWNER_TYPES:
            doc.action_ai_read(offline=offline)  # the AI never blocks an upload: errors fall back to offline
        return doc


DEMO_PROPERTIES = ('p_lily', 'p_orchid', 'p_sakura', 'p_peony', 'p_wisteria', 'p_camellia', 'p_cabin', 'p_magnolia')
DEMO_OWNERS = ('partner_owner_khalid', 'partner_owner_sara')


class SukoonDocumentDemo(models.AbstractModel):
    _name = 'sukoon.document.demo'
    _description = 'Load sample documents for the demo properties'

    @api.model
    def _load(self):
        """Attach the sample PDFs in sukoon_compliance/demo/ to the demo owners and properties.
        Runs on install/upgrade; skips anything that already has a document of that type."""
        Doc = self.env['sukoon.document'].sudo()

        def read(name):
            with file_open('sukoon_compliance/demo/%s.pdf' % name, 'rb') as f:
                return f.read()

        for xmlid in DEMO_OWNERS:
            partner = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if partner and not partner.sukoon_document_ids.filtered(lambda d: d.doc_type in OWNER_TYPES):
                Doc.store('emirates_id', read('id_%s' % xmlid), 'Emirates_ID_SAMPLE - %s.pdf' % partner.name,
                          partner=partner, offline=True)
        for xmlid in DEMO_PROPERTIES:
            prop = self.env.ref('sukoon_core.%s' % xmlid, raise_if_not_found=False)
            if not prop:
                continue
            for doc_type, label in (('title_deed', 'Title_Deed'), ('noc', 'Building_NOC')):
                if not prop.document_ids.filtered(lambda d: d.doc_type == doc_type):
                    Doc.store(doc_type, read('%s_%s' % (doc_type, xmlid)),
                              '%s_SAMPLE - %s.pdf' % (label, prop.name), prop=prop, offline=True)
        for doc in Doc.search([('ai_data', '=', False), ('file_name', 'like', '_SAMPLE')]):
            doc.action_ai_read(offline=True)
        return True


class ResPartner(models.Model):
    _inherit = 'res.partner'

    sukoon_document_ids = fields.One2many('sukoon.document', 'partner_id', string='Owner documents')

    def sukoon_valid_id(self):
        """The owner's newest Emirates ID / passport that has not expired (or empty)."""
        self.ensure_one()
        docs = self.sudo().sukoon_document_ids.filtered(lambda d: d.doc_type in OWNER_TYPES and not d.is_expired)
        return docs.sorted('id', reverse=True)[:1]
