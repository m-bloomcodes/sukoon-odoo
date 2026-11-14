import json
import logging
import re

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)


class SukoonAi(models.AbstractModel):
    """One place for every LLM call. Gemini is the default provider (key stored in
    Settings -> Sukoon -> system parameter `sukoon.gemini_api_key`, never in the code).
    No key -> returns None and callers use an offline fallback."""
    _name = 'sukoon.ai'
    _description = 'Sukoon AI helper'

    @api.model
    def is_configured(self):
        util = self.env['sukoon.util']
        return bool(util.param('sukoon.gemini_api_key'))

    @api.model
    def ask_json(self, prompt, file_b64=None, mime=None):
        """Send a prompt (+ optional document/image, base64) and return the parsed JSON dict, or None."""
        util = self.env['sukoon.util']
        try:
            if util.param('sukoon.gemini_api_key'):
                text = self._gemini(prompt, file_b64, mime, util)
            else:
                return None
            return json.loads(re.search(r'\{.*\}', text, re.S).group(0))
        except Exception as exc:  # AI must never break a business flow
            _logger.warning('AI call failed, caller will use its offline fallback: %s', exc)
            return None

    def _gemini(self, prompt, file_b64, mime, util):
        model = util.param('sukoon.gemini_model') or 'gemini-2.5-flash'
        parts = []
        if file_b64:
            parts.append({'inline_data': {'mime_type': mime or 'application/pdf', 'data': file_b64}})
        parts.append({'text': prompt})
        r = requests.post(
            'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent' % model,
            headers={'x-goog-api-key': util.param('sukoon.gemini_api_key'), 'Content-Type': 'application/json'},
            json={'contents': [{'parts': parts}], 'generationConfig': {'responseMimeType': 'application/json'}},
            timeout=60)
        r.raise_for_status()
        return r.json()['candidates'][0]['content']['parts'][0]['text']
