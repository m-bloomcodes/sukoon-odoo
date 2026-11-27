from odoo import models


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _sukoon_make_owner(self):
        """Used by both sign-up and the 'Become an owner' button."""
        group = self.env.ref('sukoon_core.group_owner', raise_if_not_found=False)
        if group:
            group.sudo().write({'user_ids': [(4, u.id) for u in self]})
        return True