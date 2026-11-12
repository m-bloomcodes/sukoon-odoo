import json
import logging
import re

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)


class SukoonAi(models.AbstractModel):
    """One place for every LLM call. Gemini is the default provider (key stored in
    Settings -> Sukoon -> system parameter `sukoon.gemini_api_key`, never in the code).
    If only a Claude key is set it is used instead. No key -> returns None and callers use an offline fallback."""
    _name = 'sukoon.ai'
    _description = 'Sukoon AI helper'

    @api.model
    def is_configured(self):
        util = self.env['sukoon.util']
        return bool(util.param('sukoon.gemini_api_key') or util.param('sukoon.anthropic_api_key'))

    @api.model
    def ask_json(self, prompt, file_b64=None, mime=None):
        """Send a prompt (+ optional document/image, base64) and return the parsed JSON dict, or None."""
        util = self.env['sukoon.util']
        try:
            if util.param('sukoon.gemini_api_key'):
                text = self._gemini(prompt, file_b64, mime, util)
            elif util.param('sukoon.anthropic_api_key'):
                text = self._claude(prompt, file_b64, mime, util)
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

    def _claude(self, prompt, file_b64, mime, util):
        content = []
        if file_b64:
            is_pdf = (mime or '') == 'application/pdf'
            content.append({'type': 'document' if is_pdf else 'image',
                            'source': {'type': 'base64', 'media_type': mime, 'data': file_b64}})
        content.append({'type': 'text', 'text': prompt})
        r = requests.post('https://api.anthropic.com/v1/messages', timeout=60, headers={
            'x-api-key': util.param('sukoon.anthropic_api_key'), 'anthropic-version': '2023-06-01',
            'content-type': 'application/json'},
            json={'model': util.param('sukoon.ai_model') or 'claude-sonnet-5-5', 'max_tokens': 300,
                  'messages': [{'role': 'user', 'content': content}]})
        r.raise_for_status()
        return r.json()['content'][0]['text']
