"""Deposit hold + payment, using Stripe in TEST mode.

* Authorize  = hold money on the card WITHOUT charging it (capture_method=manual)
* Release    = cancel the hold (nothing is charged)
* Charge     = normal one-step payment

If no Stripe key is configured (Settings > Sukoon) a built-in simulator is used, so
the demo never breaks. The simulator behaves the same way and returns fake ids.
"""
import logging
import uuid

import requests

from odoo import api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
STRIPE = 'https://api.stripe.com/v1'
TEST_CARD = 'pm_card_visa'  # Stripe's test payment method (card 4242 4242 4242 4242)


class SukoonPaymentService(models.AbstractModel):
    _name = 'sukoon.payment.service'
    _description = 'Sukoon payment service (Stripe test mode / simulator)'

    @api.model
    def _key(self):
        return (self.env['sukoon.util'].param('sukoon.stripe_secret_key') or '').strip()

    @api.model
    def is_simulated(self):
        return not self._key()

    @api.model
    def _call(self, path, data):
        try:
            resp = requests.post(STRIPE + path, data=data, auth=(self._key(), ''), timeout=20)
            payload = resp.json()
        except Exception as exc:
            raise UserError('Payment service unreachable: %s' % exc)
        if resp.status_code >= 400:
            raise UserError('Payment failed: %s' % payload.get('error', {}).get('message', resp.text))
        return payload

    @api.model
    def authorize(self, amount, currency, description=''):
        """Hold `amount` on the card. Returns the PaymentIntent id."""
        if self.is_simulated():
            return {'id': 'sim_hold_%s' % uuid.uuid4().hex[:12], 'status': 'requires_capture', 'simulated': True}
        res = self._call('/payment_intents', {
            'amount': int(round(amount * 100)), 'currency': currency.lower(),
            'payment_method': TEST_CARD,
            'automatic_payment_methods[enabled]': 'true', 'automatic_payment_methods[allow_redirects]': 'never',   # Stripe no longer accepts payment_method_types
            'capture_method': 'manual', 'confirm': 'true', 'description': description,
        })
        return {'id': res['id'], 'status': res['status'], 'simulated': False}

    @api.model
    def release(self, payment_id):
        """Release a hold: no funds are charged."""
        if not payment_id:
            return True
        if payment_id.startswith('sim_'):
            return True
        self._call('/payment_intents/%s/cancel' % payment_id, {})
        return True

    @api.model
    def charge(self, amount, currency, description=''):
        """Take a normal payment now."""
        if self.is_simulated():
            return {'id': 'sim_pay_%s' % uuid.uuid4().hex[:12], 'status': 'succeeded', 'simulated': True}
        res = self._call('/payment_intents', {
            'amount': int(round(amount * 100)), 'currency': currency.lower(),
            'payment_method': TEST_CARD,
            'automatic_payment_methods[enabled]': 'true', 'automatic_payment_methods[allow_redirects]': 'never',   # Stripe no longer accepts payment_method_types
            'confirm': 'true', 'description': description,
        })
        return {'id': res['id'], 'status': res['status'], 'simulated': False}
