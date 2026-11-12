from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class SukoonAvailability(models.Model):
    """One row = a blocked date range on a property's AvailabilityCalendar.
    date_to is the check-out day and is NOT blocked (same as iCal DTEND)."""
    _name = 'sukoon.availability'
    _description = 'Availability calendar block'
    _order = 'date_from'

    property_id = fields.Many2one('sukoon.property', required=True, ondelete='cascade', index=True)
    date_from = fields.Date(string='From (check-in)', required=True)
    date_to = fields.Date(string='To (check-out)', required=True)
    source = fields.Selection([
        ('reservation', 'Reservation'), ('booking', 'Booking'),
        ('manual', 'Manual block'), ('external', 'External calendar'),
    ], required=True, default='manual')
    res_model = fields.Char(index=True)
    res_id = fields.Integer(index=True)
    external_uid = fields.Char(help='UID of the VEVENT in the external iCal feed.')
    label = fields.Char(compute='_compute_label', store=True)

    @api.depends('source', 'property_id')
    def _compute_label(self):
        for rec in self:
            rec.label = '%s - %s' % (dict(rec._fields['source'].selection).get(rec.source, ''),
                                     rec.property_id.name or '')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to <= rec.date_from:
                raise ValidationError(_('Check-out must be after check-in.'))

    @api.constrains('date_from', 'date_to', 'source', 'property_id')
    def _check_overlap(self):
        """Only our own blocks may never overlap; external calendars can block anything."""
        for rec in self:
            if rec.source == 'external':
                continue
            clash = self.search_count([
                ('id', '!=', rec.id), ('property_id', '=', rec.property_id.id),
                ('source', '!=', 'external'),
                ('date_from', '<', rec.date_to), ('date_to', '>', rec.date_from)])
            if clash:
                raise ValidationError(_('These dates are already blocked for %s.', rec.property_id.name))
