import base64

from odoo import api, models
from odoo.tools import file_open


class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model
    def _sukoon_brand_admin(self):
        """Run on install/upgrade: the main admin account is shown as "Sukoon Admin" with a Sukoon flower
        as its picture (instead of Odoo's demo "Mitchell Admin" / default avatar). Login and password are unchanged."""
        admin = self.env.ref('base.user_admin', raise_if_not_found=False)
        if not admin:
            return
        with file_open('sukoon_core/static/img/admin_avatar.png', 'rb') as f:
            image = base64.b64encode(f.read())
        admin.sudo().write({'name': 'Sukoon Admin', 'image_1920': image})
