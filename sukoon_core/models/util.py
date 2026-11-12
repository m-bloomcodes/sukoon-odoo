from odoo import api, models


class SukoonUtil(models.AbstractModel):
    _name = 'sukoon.util'
    _description = 'Sukoon helpers'

    @api.model
    def param(self, key, default=''):
        """System parameter reader that works on Odoo 19.0 (get_param) and 19.1 (get_str)."""
        icp = self.env['ir.config_parameter'].sudo()
        if hasattr(icp, 'get_param'):
            value = icp.get_param(key, default)
        else:
            value = icp.get_str(key, default)
        return value or default

    @api.model
    def set_param(self, key, value):
        """Writer that works on Odoo 19.0 (set_param) and 19.1 (set_str)."""
        icp = self.env['ir.config_parameter'].sudo()
        return icp.set_param(key, value) if hasattr(icp, 'set_param') else icp.set_str(key, value)
