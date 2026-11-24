import base64
import json
import logging
import re

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)
PROMPT = ('This is a Dubai DTCM holiday home permit. Return ONLY JSON: '
          '{"permit_number": str|null, "issue_date": "YYYY-MM-DD"|null, "expiry_date": "YYYY-MM-DD"|null}')

# What the AI reads from the owner's documents
DOC_PROMPTS = {
    'title_deed': ('This is a Dubai property title deed. Return ONLY JSON: {"deed_number": str|null, '
                   '"owner_name": str|null, "property_name": str|null, "property_type": str|null, '
                   '"area": str|null, "address": str|null, "plot_number": str|null}'),
    'noc': ('This is a No Objection Certificate from a building developer / community management about using a '
            'unit as a holiday home. Return ONLY JSON: {"reference": str|null, "issued_by": str|null, '
            '"owner_name": str|null, "address": str|null, "allows_holiday_home": true|false|null}'),
    'id': ('This is an identity document (Emirates ID or passport). Return ONLY JSON: {"full_name": str|null, '
           '"id_number": str|null, "nationality": str|null, "expiry_date": "YYYY-MM-DD"|null}'),
}
# Labels in simple text PDFs -> JSON keys (offline reader)
DOC_LABELS = {
    'DEED NUMBER': 'deed_number', 'OWNER': 'owner_name', 'PROPERTY': 'property_name', 'TYPE': 'property_type',
    'AREA': 'area', 'ADDRESS': 'address', 'PLOT NUMBER': 'plot_number', 'REFERENCE': 'reference',
    'ISSUED BY': 'issued_by', 'FULL NAME': 'full_name', 'ID NUMBER': 'id_number', 'NATIONALITY': 'nationality',
    'EXPIRY DATE': 'expiry_date',
}


class SukoonAiScan(models.AbstractModel):
    _name = 'sukoon.ai.scan'
    _description = 'AI permit scanning (Gemini, with offline fallback)'

    @api.model
    def scan_permit(self, permit):
        """Fill permit number / dates from the uploaded document. Returns dict of extracted values."""
        data = self.extract(permit.document, permit.document_name)
        vals = {k: v for k, v in {
            'name': data.get('permit_number'), 'issue_date': data.get('issue_date'),
            'expiry_date': data.get('expiry_date')}.items() if v}
        permit.sudo().write(dict(vals, ai_summary=json.dumps(data, indent=1)))
        return data

    @api.model
    def extract(self, document_b64, filename=None):
        """Read permit number / issue date / expiry date from a base64 file (used by the decision form)."""
        data = None
        if document_b64:
            data = self._ai(document_b64)
        if data is None:
            data = self._fallback(document_b64, filename)
        return data

    # ---- what kind of document is this? ----
    KIND_SIGNS = [  # (kind, words that only appear on that document), checked in this order
        ('title_deed', ('TITLE DEED', 'DEED NUMBER')),
        ('noc', ('NO OBJECTION',)),
        ('id', ('IDENTITY', 'ID NUMBER', 'PASSPORT NO', 'EMIRATES ID')),
        ('permit', ('HOLIDAY HOME PERMIT', 'PERMIT NUMBER', 'PERMIT NO')),
    ]
    KIND_PROMPT = ('What kind of document is this? Return ONLY JSON: {"document_kind": '
                   '"title_deed"|"noc"|"id"|"permit"|"other"}. title_deed = property title deed, '
                   'noc = no objection certificate, id = Emirates ID or passport, '
                   'permit = holiday home permit / permit approval.')

    @api.model
    def detect_kind(self, document_b64):
        """'title_deed' / 'noc' / 'id' / 'permit' / 'other', or None when it cannot tell."""
        if not document_b64:
            return None
        try:
            raw = base64.b64decode(document_b64)
            text = raw.decode('latin-1').upper()
        except Exception:
            return None
        for kind, signs in self.KIND_SIGNS:
            if any(sign in text for sign in signs):
                return kind
        mime = 'application/pdf' if raw[:4] == b'%PDF' else ('image/png' if raw[:4] == b'\x89PNG' else 'image/jpeg')
        data = self.env['sukoon.ai'].ask_json(self.KIND_PROMPT, base64.b64encode(raw).decode(), mime) or {}
        kind = data.get('document_kind')
        return kind if kind in ('title_deed', 'noc', 'id', 'permit', 'other') else None

    # ---- owner documents (title deed / NOC / ID) ----
    @api.model
    def extract_document(self, doc_type, document_b64, filename=None, offline=False):
        """Read an owner document. Returns a dict (keys from DOC_PROMPTS) plus 'source'."""
        kind = 'id' if doc_type in ('emirates_id', 'passport') else doc_type
        if kind not in DOC_PROMPTS or not document_b64:
            return {}
        data = None
        if not offline:
            raw = base64.b64decode(document_b64)
            mime = 'application/pdf' if raw[:4] == b'%PDF' else ('image/png' if raw[:4] == b'\x89PNG' else 'image/jpeg')
            data = self.env['sukoon.ai'].ask_json(DOC_PROMPTS[kind], base64.b64encode(raw).decode(), mime)
            if data and any(v not in (None, '') for v in data.values()):
                data['source'] = 'Gemini AI'
            else:
                data = None
        if data is None:
            data = self._fallback_labels(document_b64)
            if kind == 'noc' and data:
                text = base64.b64decode(document_b64).decode('latin-1').lower()
                data['allows_holiday_home'] = True if 'holiday home' in text and 'no objection' in text else None
            data['source'] = 'offline reader'
        return data

    def _fallback_labels(self, document_b64):
        """Offline: read LABEL / value pairs from a simple text PDF."""
        try:
            text = base64.b64decode(document_b64).decode('latin-1')
        except Exception:
            return {}
        parts = [p.replace('\\(', '(').replace('\\)', ')') for p in re.findall(r'\(((?:[^()\\]|\\.)*)\)\s*Tj', text)]
        out = {}
        for label, value in zip(parts, parts[1:]):
            key = DOC_LABELS.get(label.strip().upper())
            if key and key not in out and value.strip().upper() not in DOC_LABELS:
                out[key] = value.strip()
        return out

    def _ai(self, document_b64):
        raw = base64.b64decode(document_b64)
        mime = 'application/pdf' if raw[:4] == b'%PDF' else ('image/png' if raw[:4] == b'\x89PNG' else 'image/jpeg')
        data = self.env['sukoon.ai'].ask_json(PROMPT, base64.b64encode(raw).decode(), mime)
        return data if data and any(data.values()) else None

    def _fallback(self, document_b64, filename=None):
        """Offline: regex over the file's text (works for text-based files / filenames)."""
        text = filename or ''
        if document_b64:
            try:
                text += ' ' + base64.b64decode(document_b64).decode('latin-1')
            except Exception:
                pass
        num = re.search(r'\b([A-Z]{3}-[A-Z]{3}-[A-Z0-9]{4,})\b', text) or re.search(r'permit\s*(?:no\.?|number)?[:#\s]+([A-Z0-9-]{6,})', text, re.I)
        dates = re.findall(r'\b(20\d\d-\d\d-\d\d)\b', text)
        return {'permit_number': num.group(1) if num else None,
                'issue_date': dates[0] if dates else None,
                'expiry_date': dates[1] if len(dates) > 1 else None,
                'note': 'offline fallback (no Gemini API key configured)'}
