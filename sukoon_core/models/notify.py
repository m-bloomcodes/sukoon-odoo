import logging

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)


class SukoonNotify(models.AbstractModel):
    """One place for all notifications: Odoo chatter/email + optional Telegram message."""
    _name = 'sukoon.notify'
    _description = 'Sukoon notifications'

    @api.model
    def send(self, partners, subject, body, record=None):
        partners = partners.exists() if partners else self.env['res.partner']
        if record is not None and record.exists():
            record.message_post(subject=subject, body=body, partner_ids=partners.ids,
                                message_type='notification', subtype_xmlid='mail.mt_note')
        elif partners:
            self.env['mail.mail'].sudo().create({
                'subject': subject, 'body_html': '<p>%s</p>' % body,
                'recipient_ids': [(6, 0, partners.ids)],
            }).send()
        self._telegram('%s\n%s' % (subject, body))
        return True

    @api.model
    def _telegram(self, text):
        util = self.env['sukoon.util']
        token = util.param('sukoon.telegram_token')
        chat_id = util.param('sukoon.telegram_chat_id')
        if not (token and chat_id):
            return False
        try:
            requests.post('https://api.telegram.org/bot%s/sendMessage' % token,
                          json={'chat_id': chat_id, 'text': text}, timeout=5)
            return True
        except Exception as exc:  # never break a business flow because of Telegram
            _logger.warning('Telegram notification failed: %s', exc)
            return False
