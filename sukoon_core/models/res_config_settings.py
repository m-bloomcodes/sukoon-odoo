from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sukoon_stripe_secret_key = fields.Char(
        string='Stripe secret key (test)', config_parameter='sukoon.stripe_secret_key',
        help='sk_test_... Leave empty to use the built-in payment simulator.')
    sukoon_hold_hours = fields.Integer(
        string='Reservation hold (hours)', config_parameter='sukoon.hold_hours', default=24)
    sukoon_deposit_percent = fields.Integer(
        string='Deposit hold (% of total)', config_parameter='sukoon.deposit_percent', default=20)
    sukoon_gemini_key = fields.Char(
        string='Gemini API key', config_parameter='sukoon.gemini_api_key',
        help='Used for AI permit scanning and issue triage. Leave empty to use the offline fallback.')
    sukoon_gemini_model = fields.Char(
        string='Gemini model', config_parameter='sukoon.gemini_model', default='gemini-2.5-flash')
    sukoon_anthropic_key = fields.Char(
        string='Claude API key (optional alternative)', config_parameter='sukoon.anthropic_api_key',
        help='Used for AI permit scanning and issue triage. Leave empty to use the offline fallback.')
    sukoon_ai_model = fields.Char(
        string='Claude model', config_parameter='sukoon.ai_model', default='claude-sonnet-5-5')
    sukoon_telegram_token = fields.Char(
        string='Telegram bot token', config_parameter='sukoon.telegram_token')
    sukoon_telegram_chat_id = fields.Char(
        string='Telegram chat ID', config_parameter='sukoon.telegram_chat_id')
