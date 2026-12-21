from datetime import date, timedelta

from odoo.tests import tagged

from ..calendar_tr import get_holidays
from .common import TurkishHolidaysCase


@tagged('post_install', '-at_install')
class TestOdooLoader(TurkishHolidaysCase):
    """Odoo 20's own dialog must give the same days."""

    def test_native_dialog(self):
        wizard = self.env['load.public.holiday.wizard'].create({'year': 2027})
        days = wizard.line_ids.mapped('start_date')
        self.assertIn(date(2027, 3, 9), days)
        self.assertNotIn(date(2027, 3, 12), days)
        wizard.action_add_public_holidays()
        eve = self.ours().filtered(lambda leave: leave.tr_holiday_key == '2027:ramazan-0')
        self.assertEqual((eve.date_from + timedelta(hours=3)).hour, 13)
        self.assertEqual(len(self.ours()), len([h for h in get_holidays(2027) if not h.saturday]))

    def test_other_countries_keep_odoo_list(self):
        self.company.sudo().country_id = self.env.ref('base.de')
        data = self.Leaves._prepare_public_holidays_data(date(2027, 1, 1), date(2027, 12, 31))
        names = [values['name'] for values in data['prepared_public_holidays'].get(self.company.id, [])]
        self.assertFalse([name for name in names if 'Feast' in name or 'Bayram' in name])
