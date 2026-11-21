from odoo import models


class SukoonAvailability(models.Model):
    """Show each calendar block by its label (e.g. "Booking - Magnolia Holiday Home")
    instead of the technical "sukoon.availability,3" on the Availability calendar."""
    _inherit = 'sukoon.availability'
    _rec_name = 'label'
