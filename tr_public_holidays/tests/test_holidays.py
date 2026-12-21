from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from ..calendar_tr import FIRST_YEAR, LAST_YEAR, get_holidays
from .common import TurkishHolidaysCase

TZ = ZoneInfo('Europe/Istanbul')


@tagged('post_install', '-at_install')
class TestTurkishHolidays(TurkishHolidaysCase):

    def full_day(self, day, name, key=False):
        start = datetime.combine(day, time.min) - timedelta(hours=3)
        return {'name': name, 'company_id': self.company.id, 'tr_holiday_key': key,
                'date_from': start, 'date_to': start + timedelta(hours=24, seconds=-1)}

    def test_calendar_2026_matches_diyanet(self):
        days = {h.day: h for h in get_holidays(2026) if not h.saturday}
        self.assertEqual([d for d, h in days.items() if h.half],
                         [date(2026, 3, 19), date(2026, 5, 26), date(2026, 10, 28)])
        self.assertEqual([d for d, h in days.items() if 'Ramazan' in h.name_tr and not h.half],
                         [date(2026, 3, 20), date(2026, 3, 21), date(2026, 3, 22)])
        self.assertEqual([d for d, h in days.items() if 'Kurban' in h.name_tr and not h.half],
                         [date(2026, 5, 27), date(2026, 5, 28), date(2026, 5, 29), date(2026, 5, 30)])
        self.assertEqual(len(days), 17)

    def test_calendar_is_coherent_every_year(self):
        previous = None
        for year in range(FIRST_YEAR, LAST_YEAR + 1):
            holidays = get_holidays(year)
            self.assertEqual(len({h.day for h in holidays}), len(holidays), year)
            self.assertEqual(len({h.key for h in holidays}), len(holidays), year)
            ramazan = next(h.day for h in holidays if 'Ramazan Bayramı 1. gün' in h.name_tr)
            kurban = next(h.day for h in holidays if 'Kurban Bayramı 1. gün' in h.name_tr)
            self.assertIn((kurban - ramazan).days, (67, 68, 69), year)  # 1 Shawwal to 10 Dhu al-Hijja
            if previous:
                self.assertIn((ramazan - previous).days, (353, 354, 355, 356), year)
            previous = ramazan
        self.assertFalse(get_holidays(LAST_YEAR + 1))

    def test_shared_days_are_merged(self):
        by_day = {h.day: h for h in get_holidays(2027)}
        self.assertEqual(by_day[date(2027, 5, 19)].name_tr,
                         "Atatürk'ü Anma, Gençlik ve Spor Bayramı / Kurban Bayramı 4. gün")
        # 23 April 2029 is also the eve of the Sacrifice Feast: the full day wins
        self.assertFalse({h.day: h for h in get_holidays(2029)}[date(2029, 4, 23)].half)

    def test_every_collision_until_2032(self):
        shared = {h.day.isoformat() for year in range(FIRST_YEAR, LAST_YEAR + 1) for h in get_holidays(year) if '+' in h.key}
        self.assertEqual(shared, {'2027-05-19', '2029-04-23'})

    def test_user_timezone_does_not_shift_the_holidays(self):
        self.manager.sudo().tz = 'America/New_York'
        self.env = self.env(context=dict(self.env.context, tz='America/New_York'))
        self.apply('2027')
        day = self.ours().filtered(lambda leave: leave.tr_holiday_key == '2027:0830')
        self.assertEqual((day.date_from, day.date_to), (datetime(2027, 8, 29, 21), datetime(2027, 8, 30, 20, 59, 59)))

    def test_adds_a_year_for_every_schedule(self):
        self.apply('2027')
        leaves = self.ours()
        self.assertEqual(len(leaves), len([h for h in get_holidays(2027) if not h.saturday]))
        self.assertFalse(leaves.calendar_id)
        eve = leaves.filtered(lambda leave: leave.tr_holiday_key == '2027:1028')
        self.assertEqual((eve.date_from, eve.date_to), (datetime(2027, 10, 28, 10), datetime(2027, 10, 28, 20, 59, 59)))

    def test_applying_twice_adds_nothing(self):
        self.apply('2027')
        count = len(self.ours())
        wizard = self.open('2027').save()
        self.assertEqual(set(wizard.line_ids.mapped('state')), {'present'})
        with self.assertRaises(UserError):
            wizard.action_apply()
        self.assertEqual(len(self.ours()), count)

    def test_half_days_are_optional(self):
        self.apply('2027', half_days=False)
        self.assertFalse(self.ours().filtered(lambda leave: '1028' in leave.tr_holiday_key))

    def test_saturday_rule_and_names(self):
        self.apply('2026', saturdays=True, name_language='tr')
        # Labour Day 2026 is a Friday
        saturday = self.ours().filtered(lambda leave: leave.tr_holiday_key == '2026:sat-0502')
        self.assertEqual(saturday.name, 'Tatili izleyen cumartesi')

    def test_only_selected_lines_are_applied_with_their_name(self):
        wizard = self.open('2032').save()
        wizard.line_ids.write({'selected': False})
        wizard.line_ids.filtered(lambda line: line.day == date(2032, 8, 30)).write(
            {'selected': True, 'name': 'Zafer Bayramı (depo açık)'})
        wizard.action_apply()
        self.assertEqual(self.ours().mapped('name'), ['Zafer Bayramı (depo açık)'])

    def test_record_of_a_single_schedule_is_replaced(self):
        """Holidays kept on one schedule leave the other schedules open."""
        shift = self.env['resource.calendar'].sudo().create({'name': 'Vardiya', 'company_id': self.company.id})
        old = self.Leaves.create({
            'name': 'Ramazan Bayramı', 'company_id': self.company.id, 'calendar_id': self.calendar.id,
            'date_from': datetime(2027, 3, 8, 21), 'date_to': datetime(2027, 3, 11, 20, 59, 59)})
        wizard = self.open('2027').save()
        lines = wizard.line_ids.filtered(lambda line: line.state == 'replace')
        self.assertEqual(lines.mapped('day'), [date(2027, 3, 9), date(2027, 3, 10), date(2027, 3, 11)])
        self.assertFalse(any(lines.mapped('selected')))
        self.assertTrue(wizard.has_partial)
        wizard.line_ids.write({'selected': False})
        lines[1].selected = True  # one day is enough: the old record covers three
        wizard.action_apply()
        self.assertFalse(old.exists())
        self.assertEqual(len(self.ours()), 3)
        for calendar in (self.calendar, shift):
            self.assertFalse(calendar.get_work_hours_count(
                datetime(2027, 3, 9, tzinfo=TZ), datetime(2027, 3, 11, 23, 59, 59, tzinfo=TZ)))

    def test_partly_covered_day(self):
        self.Leaves.create({
            'name': 'Zafer Bayramı', 'company_id': self.company.id,
            'date_from': datetime(2027, 8, 30, 5), 'date_to': datetime(2027, 8, 30, 9)})
        closure = self.Leaves.create({
            'name': 'Yaz tatili', 'company_id': self.company.id, 'calendar_id': self.calendar.id,
            'date_from': datetime(2027, 7, 11, 21), 'date_to': datetime(2027, 7, 23, 21)})
        self.env['resource.calendar'].sudo().create({'name': 'Vardiya', 'company_id': self.company.id})
        states = {line.day: line.state for line in self.open('2027').save().line_ids}
        self.assertEqual(states[date(2027, 8, 30)], 'replace')
        self.assertEqual(states[date(2027, 7, 15)], 'partial')
        self.apply('2027')
        self.assertTrue(closure.exists())

    def test_existing_records_are_respected(self):
        mine = self.Leaves.create({
            'name': 'Bayram', 'company_id': self.company.id,
            'date_from': datetime(2027, 3, 8, 21), 'date_to': datetime(2027, 3, 11, 20, 59, 59)})
        self.apply('2027')
        self.assertEqual(mine.exists().name, 'Bayram')
        self.assertFalse(self.ours().filtered(lambda leave: 'ramazan-1' in (leave.tr_holiday_key or '')))
        self.assertTrue(self.ours().filtered(lambda leave: 'ramazan-0' in (leave.tr_holiday_key or '')))

    def test_wrong_dates_are_replaced(self):
        odoo = self.Leaves.create([
            self.full_day(date(2027, 3, 10), 'Ramadan Feast (Tentative Date)'),
            self.full_day(date(2027, 3, 11), 'Ramadan Feast Holiday (Tentative Date)'),
            self.full_day(date(2027, 3, 12), 'Ramadan Feast Holiday (Tentative Date)')])
        lines = self.open('2027', name_language='tr').save().line_ids
        self.assertEqual(lines.filtered(lambda l: l.day == date(2027, 3, 12)).name, "Ramazan Bayramı (Odoo'nun kaydı)")
        moved = self.Leaves.create(self.full_day(date(2027, 6, 2), 'Eski tarih', '2027:kurban-1'))
        company_day = self.Leaves.create(self.full_day(date(2027, 6, 21), 'Kuruluş yıldönümü'))
        self.apply('2027')
        # 12 March is no holiday; the other two days of Odoo's list are, so they stay
        self.assertEqual((odoo | moved).exists(), odoo[:2])
        self.assertEqual(odoo[:2].mapped('name'), ['Ramadan Feast, day 2', 'Ramadan Feast, day 3'])
        self.assertEqual(company_day.name, 'Kuruluş yıldönümü')
        self.assertEqual(set(self.open('2027').save().line_ids.mapped('state')), {'present'})
        self.assertTrue(company_day.exists())
        march = self.ours().filtered(lambda leave: leave.date_from.month == 3).sorted('date_from')
        self.assertEqual([(leave.date_from + timedelta(hours=3)).day for leave in march], [8, 9, 10, 11])

    def test_past_days_start_unselected(self):
        self.assertFalse(self.open('2025').save().line_ids.filtered('selected'))

    def test_other_company_is_untouched(self):
        other = self.env['res.company'].sudo().create({'name': 'Diğer Ltd.', 'country_id': self.env.ref('base.tr').id})
        self.apply('2027')
        self.assertFalse(self.Leaves.sudo().search([('company_id', '=', other.id)]))

    def test_time_off_loses_the_holidays_and_is_counted(self):
        employee = self.env['hr.employee'].sudo().create({
            'name': 'Deniz', 'company_id': self.company.id, 'resource_calendar_id': self.calendar.id,
            'tz': 'Europe/Istanbul'})
        Leave = self.env['hr.leave'].sudo()
        values = {'name': 'Yıllık izin', 'request_unit': 'day'}
        if 'holiday_status_id' in Leave._fields:
            type_field = 'holiday_status_id'
            Type = self.env['hr.leave.type'].sudo()
            values['company_id'] = self.company.id
        else:
            type_field = 'work_entry_type_id'
            Type = self.env['hr.work.entry.type'].sudo()
            values.update(code='TRTEST', count_as='absence')
        values['requires_allocation'] = 'no' if Type._fields['requires_allocation'].type == 'selection' else False
        leave = Leave.create({
            'employee_id': employee.id, type_field: Type.create(values).id,
            'request_date_from': date(2027, 3, 8), 'request_date_to': date(2027, 3, 12)})
        self.assertEqual(leave.number_of_days, 5)
        form = self.open('2027')
        self.assertEqual(form.affected_count, 1)
        form.save().action_apply()
        # Monday until 13:00 and Friday are left; types in whole days count the half day as one.
        working, friday = (self.calendar.get_work_hours_count(
            datetime(2027, 3, day, 0, tzinfo=TZ), datetime(2027, 3, day, hour, tzinfo=TZ), compute_leaves=False)
            for day, hour in ((8, 13), (12, 23)))
        self.assertAlmostEqual(leave.number_of_hours, working + friday)
        self.assertEqual(leave.number_of_days, 2)

    def test_plain_employee_cannot_use_it(self):
        user = new_test_user(self.env(su=True), 'calisan', 'base.group_user')
        with self.assertRaises(AccessError):
            self.env['tr.holiday.wizard'].with_user(user).create({})
