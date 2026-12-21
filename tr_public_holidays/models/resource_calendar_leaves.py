from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from odoo import fields, models

from ..calendar_tr import HALF_DAY_START


class ResourceCalendarLeaves(models.Model):
    _inherit = 'resource.calendar.leaves'

    tr_holiday_key = fields.Char('Turkish Holiday', readonly=True, copy=False, index='btree_not_null')

    def _tr_timezone(self, company):
        """Timezone the working hours of ``company`` are written in."""
        name = company.tz if 'tz' in company._fields else company.resource_calendar_id.tz
        return ZoneInfo(name or 'Europe/Istanbul')

    def _tr_period(self, company, holiday):
        """Return the naive UTC start and end of ``holiday`` for ``company``."""
        tz = self._tr_timezone(company)
        start = HALF_DAY_START if holiday.half else time.min
        return tuple(
            datetime.combine(holiday.day, moment, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
            for moment in (start, time(23, 59, 59))
        )
