"""Odoo 20 only: give Odoo's own "Load Public Holidays" the right dates and half days for Türkiye."""
from datetime import datetime, timezone

from odoo import models

from ..calendar_tr import FIRST_YEAR, LAST_YEAR, get_holidays


class ResourceCalendarLeaves(models.Model):
    _inherit = 'resource.calendar.leaves'

    def _prepare_public_holidays_data(self, start_date, end_date):
        result = super()._prepare_public_holidays_data(start_date, end_date)
        if start_date.year < FIRST_YEAR or end_date.year > LAST_YEAR:
            return result
        holidays = [h for year in range(start_date.year, end_date.year + 1) for h in get_holidays(year)
                    if start_date <= h.day <= end_date and not h.saturday]
        turkish = (self.env.lang or '').startswith('tr')
        for company in self.env.companies.filtered(lambda c: c.country_code == 'TR'):
            existing = self.env['resource.calendar.leaves'].search([
                ('company_id', '=', company.id), ('resource_id', '=', False),
                ('date_from', '<=', datetime(end_date.year + 1, 1, 1)),
                ('date_to', '>=', datetime(start_date.year - 1, 12, 31)),
            ])
            values = []
            for holiday in holidays:
                date_from, date_to = self._tr_period(company, holiday)
                if any(leave.date_from <= date_to and leave.date_to >= date_from for leave in existing):
                    continue
                values.append({
                    'name': holiday.name_tr if turkish else holiday.name_en,
                    'date_from': date_from,
                    'date_to': date_to,
                    'company_id': company.id,
                    'tr_holiday_key': holiday.key,
                })
            result['prepared_public_holidays'].pop(company.id, None)
            result['companies_without_public_holidays'] -= company
            result['companies_with_all_existing_holidays'] -= company
            if values:
                result['prepared_public_holidays'][company.id] = values
            elif holidays:
                result['companies_with_all_existing_holidays'] |= company
        return result


class LoadPublicHolidayWizard(models.TransientModel):
    _inherit = 'load.public.holiday.wizard'

    def _get_create_values_by_company(self):
        """Odoo's dialog only keeps the day of each line: put the 13:00 start of half days back."""
        result = super()._get_create_values_by_company()
        leaves = self.env['resource.calendar.leaves']
        by_day = {h.day: h for h in get_holidays(self.year) if not h.saturday}
        for company in self.env['res.company'].browse(list(result)).filtered(lambda c: c.country_code == 'TR'):
            tz = leaves._tr_timezone(company)
            for values in result[company.id]:
                holiday = by_day.get(values['date_from'].replace(tzinfo=timezone.utc).astimezone(tz).date())
                if holiday:
                    values['tr_holiday_key'] = holiday.key
                    values['date_from'], values['date_to'] = leaves._tr_period(company, holiday)
        return result
