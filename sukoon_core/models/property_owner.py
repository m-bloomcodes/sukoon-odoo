from odoo import api, models


class SukoonPropertyOwner(models.Model):
    """Keeps the "Sukoon: Property Owner" group in step with who owns properties."""
    _inherit = 'sukoon.property'

    def _sukoon_add_owner_users(self):
        group = self.env.ref('sukoon_core.group_owner', raise_if_not_found=False)
        users = self.sudo().mapped('owner_id.user_ids')
        if group and users:
            group.sudo().write({'user_ids': [(4, u.id) for u in users]})

    @api.model
    def _sukoon_sync_owner_group(self):
        """Run on every install/upgrade: adds all current owners to the group."""
        self.sudo().search([('owner_id', '!=', False)])._sukoon_add_owner_users()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._sukoon_add_owner_users()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'owner_id' in vals:
            self._sukoon_add_owner_users()
        return res
