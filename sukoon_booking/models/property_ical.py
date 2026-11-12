import logging

import requests
import vobject
from datetime import date, datetime, timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class SukoonPropertyIcal(models.Model):
    _inherit = 'sukoon.property'

    ical_export_url = fields.Char(string='Export URL (give this to Airbnb / Booking.com)',
                                  compute='_compute_ical_export_url')

    def _compute_ical_export_url(self):
        base = self.env['sukoon.util'].param('web.base.url')
        for rec in self:
            rec.ical_export_url = '%s/sukoon/ical/%s.ics' % (base, rec.ical_token) if rec.ical_token else False

    # -------------------------- export --------------------------------
    def ical_export(self):
        """Our blocked dates as an iCal feed. DTEND is exclusive (= check-out day)."""
        self.ensure_one()
        cal = vobject.iCalendar()
        cal.add('prodid').value = '-//Sukoon by pixelPetals//Availability//EN'
        cal.add('x-wr-calname').value = self.name
        stamp = datetime.utcnow()
        for block in self.availability_ids.filtered(lambda b: b.source != 'external'):
            ev = cal.add('vevent')
            ev.add('uid').value = 'sukoon-%s@pixelpetals' % block.id
            ev.add('dtstamp').value = stamp
            ev.add('dtstart').value = block.date_from
            ev.add('dtend').value = block.date_to
            ev.add('summary').value = 'Reserved'
        return cal.serialize()

    # -------------------------- import --------------------------------
    def sync_external_calendar(self, ics_text=None):
        """Read an external iCal feed and block each date range, excluding the check-out day."""
        self.ensure_one()
        if ics_text is None:
            if not self.ical_import_url:
                raise UserError(_('Set the external calendar URL first.'))
            try:
                resp = requests.get(self.ical_import_url, timeout=15)
                resp.raise_for_status()
            except Exception as exc:
                raise UserError(_('Could not read the external calendar: %s', exc))
            ics_text = resp.text
        Avail = self.env['sukoon.availability'].sudo()
        existing = {b.external_uid: b for b in self.availability_ids if b.source == 'external'}
        seen, created, conflicts = set(), 0, 0
        for cal in vobject.readComponents(ics_text):
            for ev in getattr(cal, 'vevent_list', []):
                start = ev.dtstart.value
                end = ev.dtend.value if hasattr(ev, 'dtend') else None
                start = start.date() if isinstance(start, datetime) else start
                if end is None:
                    end = start + timedelta(days=1)
                end = end.date() if isinstance(end, datetime) else end
                if end <= start:
                    continue
                ev_uid = ev.uid.value if hasattr(ev, 'uid') else '%s-%s' % (start, end)
                seen.add(ev_uid)
                if ev_uid in existing:
                    existing[ev_uid].write({'date_from': start, 'date_to': end})
                    continue
                clash = Avail.search_count([
                    ('property_id', '=', self.id), ('source', '!=', 'external'),
                    ('date_from', '<', end), ('date_to', '>', start)])
                if clash:
                    conflicts += 1
                Avail.create({'property_id': self.id, 'date_from': start, 'date_to': end,
                              'source': 'external', 'external_uid': ev_uid})
                created += 1
        stale = Avail.browse([b.id for key, b in existing.items() if key not in seen])
        removed = len(stale)
        stale.unlink()
        self.last_sync = fields.Datetime.now()
        msg = _('Calendar synchronised: %(c)s new blocks, %(r)s removed.', c=created, r=removed)
        if conflicts:
            msg += ' ' + _('%s external blocks overlap existing bookings - please check.', conflicts)
        self.message_post(body=msg)
        return {'created': created, 'removed': removed, 'conflicts': conflicts}

    def action_sync_now(self):
        for rec in self:
            rec.sync_external_calendar()
        return True

    @api.model
    def _cron_sync_external_calendars(self):
        for prop in self.search([('ical_import_url', '!=', False)]):
            try:
                prop.sync_external_calendar()
            except Exception as exc:
                _logger.warning('iCal sync failed for %s: %s', prop.name, exc)
