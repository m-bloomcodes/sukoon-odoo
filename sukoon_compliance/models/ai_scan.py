import base64
import json
import logging
import re

import requests

from odoo import _, api, models

_logger = logging.getLogger(__name__)
PROMPT = ('This is a Dubai DTCM holiday home permit. Return ONLY JSON: '
          '{"permit_number": str|null, "issue_date": "YYYY-MM-DD"|null, "expiry_date": "YYYY-MM-DD"|null}')


class SukoonAiScan(models.AbstractModel):
    _name = 'sukoon.ai.scan'
    _description = 'AI permit scanning (Claude vision, with offline fallback)'

    @api.model
    def scan_permit(self, permit):
        """Fill permit number / dates from the uploaded document. Returns dict of extracted values."""
        data = None
        if permit.document:
            data = self._ai(permit)
        if data is None:
            data = self._fallback(permit)
        vals = {k: v for k, v in {
            'name': data.get('permit_number'), 'issue_date': data.get('issue_date'),
            'expiry_date': data.get('expiry_date')}.items() if v}
        permit.sudo().write(dict(vals, ai_summary=json.dumps(data, indent=1)))
        return data

    def _ai(self, permit):
        raw = base64.b64decode(permit.document)
        mime = 'application/pdf' if raw[:4] == b'%PDF' else ('image/png' if raw[:4] == b'\x89PNG' else 'image/jpeg')
        data = self.env['sukoon.ai'].ask_json(PROMPT, base64.b64encode(raw).decode(), mime)
        return data if data and any(data.values()) else None

    def _fallback(self, permit):
        """Offline: regex over the file's text (works for text-based files / filenames)."""
        text = permit.document_name or ''
        if permit.document:
            try:
                text += ' ' + base64.b64decode(permit.document).decode('latin-1')
            except Exception:
                pass
        num = re.search(r'\b([A-Z]{3}-[A-Z]{3}-[A-Z0-9]{4,})\b', text) or re.search(r'permit\s*(?:no\.?|number)?[:#\s]+([A-Z0-9-]{6,})', text, re.I)
        dates = re.findall(r'\b(20\d\d-\d\d-\d\d)\b', text)
        return {'permit_number': num.group(1) if num else None,
                'issue_date': dates[0] if dates else None,
                'expiry_date': dates[1] if len(dates) > 1 else None,
                'note': 'offline fallback (no Claude API key configured)'}
