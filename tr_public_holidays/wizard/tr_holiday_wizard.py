from datetime import datetime, timedelta, timezone

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

from ..calendar_tr import FIRST_YEAR, LAST_YEAR, get_holidays

# Names in the list Odoo 20 loads by itself. Its religious feasts are off by a day in some years.
ODOO_FEASTS = {
    f'{name} (Tentative Date)'
    for name in ('Ramadan Feast', 'Ramadan Feast Holiday', 'Sacrifice Feast', 'Sacrifice Feast Holiday')
}
ODOO_NAMES = ODOO_FEASTS | {
    "New Year's Day", "National Sovereignty and Children's Day", 'Labor and Solidarity Day', 'Victory Day',
    'Commemoration of Atatürk, Youth and Sports Day', 'Democracy and National Unity Day', 'Republic Day',
}


class TrHolidayWizard(models.TransientModel):
    _name = 'tr.holiday.wizard'
    _description = 'Add Turkish Public Holidays'

    @api.model
    def _year_selection(self):
        return [(str(year), str(year)) for year in range(FIRST_YEAR, LAST_YEAR + 1)]

    @api.model
    def _default_year(self, offset=0):
        return str(min(max(fields.Date.context_today(self).year + offset, FIRST_YEAR), LAST_YEAR))

    year_from = fields.Selection('_year_selection', 'From', required=True, default=lambda self: self._default_year())
    year_to = fields.Selection('_year_selection', 'To', required=True, default=lambda self: self._default_year(1))
    company_ids = fields.Many2many(
        'res.company', string='Companies', required=True, domain="[('id', 'in', allowed_company_ids)]",
        default=lambda self: self.env.companies.filtered(lambda c: c.country_code == 'TR') or self.env.company)
    half_days = fields.Boolean(
        'Half days from 13:00', default=True, help='The eve of both religious feasts and 28 October.')
    saturdays = fields.Boolean(
        'Saturday after a Friday holiday',
        help='Law No. 2429 makes the Saturday a holiday when a holiday ends on Friday evening. '
             'Useful if your working hours include Saturday.')
    name_language = fields.Selection(
        [('tr', 'Turkish'), ('en', 'English')], 'Holiday Names', required=True,
        default=lambda self: 'tr' if (self.env.lang or '').startswith('tr') else 'en')
    line_ids = fields.One2many(
        'tr.holiday.wizard.line', 'wizard_id', compute='_compute_line_ids', store=True, readonly=False)
    tentative = fields.Boolean(compute='_compute_summary')
    has_partial = fields.Boolean(compute='_compute_summary')
    selected_count = fields.Integer(compute='_compute_summary')
    affected_count = fields.Integer(compute='_compute_summary')

    def _plan(self):
        """Compare the law with what each company already has.

        :return: list of dicts: ``company``, ``day``, ``state``, ``name``, ``leaves`` (the records
            in the way) and, except for records to remove, ``holiday``
        """
        self.ensure_one()
        years = range(int(self.year_from), int(self.year_to) + 1)
        holidays = [h for year in years for h in get_holidays(year)]
        lawful_days = {h.day for h in holidays}
        wanted = [h for h in holidays if (self.half_days or not h.half) and (self.saturdays or not h.saturday)]
        Leaves = self.env['resource.calendar.leaves']
        plan = []
        for company in self.company_ids._origin if holidays else []:
            tz = Leaves._tr_timezone(company)
            existing = Leaves.search([
                ('company_id', '=', company.id), ('resource_id', '=', False),
                ('date_to', '>=', datetime(years[0], 1, 1) - timedelta(1)),
                ('date_from', '<=', datetime(years[-1], 12, 31) + timedelta(2)),
            ])

            def local_day(leave, field='date_from'):
                return leave[field].replace(tzinfo=timezone.utc).astimezone(tz).date()

            def is_wrong(leave):
                return (leave.tr_holiday_key or leave.name in ODOO_FEASTS) and \
                    local_day(leave).year in years and local_day(leave) not in lawful_days

            def label(leave):  # Odoo names its own records in English only
                if self.name_language != 'tr' or leave.name not in ODOO_FEASTS:
                    return leave.name
                feast = 'Ramazan Bayramı' if leave.name.startswith('Ramadan') else 'Kurban Bayramı'
                return f"{feast} (Odoo'nun kaydı)"

            wrong = existing.filtered(is_wrong)
            kept = existing - wrong
            plan += [
                {'company': company, 'day': local_day(leave), 'state': 'remove', 'name': label(leave), 'leaves': leave}
                for leave in wrong
            ]
            for holiday in wanted:
                date_from, date_to = Leaves._tr_period(company, holiday)
                overlapping = kept.filtered(lambda leave: leave.date_from <= date_to and leave.date_to >= date_from)
                name = holiday.name_tr if self.name_language == 'tr' else holiday.name_en
                if not overlapping:
                    state = 'add'
                elif self._is_covered(company, date_from, date_to, overlapping):
                    from_odoo = len(overlapping) == 1 and overlapping.name != name and \
                        set((overlapping.name or '').split(' / ')) <= ODOO_NAMES
                    state = 'rename' if from_odoo else 'present'
                elif all(local_day(leave) in lawful_days and local_day(leave, 'date_to') in lawful_days
                         for leave in overlapping):
                    state = 'replace'
                else:  # a longer closure of the company: never touched
                    state = 'partial'
                plan.append({
                    'company': company, 'day': holiday.day, 'holiday': holiday, 'state': state,
                    'name': overlapping[:1].name or name if state in ('present', 'partial') else name,
                    'leaves': overlapping,
                })
        return sorted(plan, key=lambda item: (item['company'].id, item['day'], item['state'] != 'remove'))

    def _is_covered(self, company, date_from, date_to, leaves):
        """Whether ``leaves`` free the whole holiday in every working schedule of ``company``."""
        calendars = self.env['resource.calendar'].search([('company_id', 'in', [False, company.id])])
        # Odoo 20 reads the schedule in the timezone of the dates it is given
        tz = self.env['resource.calendar.leaves']._tr_timezone(company)
        start, end = (moment.replace(tzinfo=timezone.utc).astimezone(tz) for moment in (date_from, date_to))
        domain = [('id', 'in', leaves.ids)]
        return not any(calendar.get_work_hours_count(start, end, domain=domain) > 0.02 for calendar in calendars)

    @api.depends('year_from', 'year_to', 'company_ids', 'half_days', 'saturdays', 'name_language')
    def _compute_line_ids(self):
        today = fields.Date.context_today(self)
        for wizard in self:
            commands = [Command.clear()]
            if wizard.year_from and wizard.year_to:
                commands += [Command.create({
                    'company_id': item['company'].id,
                    'day': item['day'],
                    'name': item['name'],
                    'state': item['state'],
                    'half': bool(item.get('holiday') and item['holiday'].half),
                    'tentative': bool(item.get('holiday') and item['holiday'].tentative),
                    'selected': item['state'] in ('add', 'rename', 'remove') and item['day'] >= today,
                }) for item in wizard._plan()]
            wizard.line_ids = commands

    @api.depends('line_ids.selected')
    def _compute_summary(self):
        for wizard in self:
            lines = wizard.line_ids.filtered('selected')
            days = {(line.company_id._origin.id, line.day) for line in lines}
            affected = self.env['hr.leave']
            if days:
                candidates = self.env['hr.leave'].sudo().search([
                    ('employee_company_id', 'in', [company for company, _day in days]),
                    ('state', 'not in', ['refuse', 'cancel']),
                    ('request_date_from', '<=', max(day for _company, day in days)),
                    ('request_date_to', '>=', min(day for _company, day in days)),
                ])
                affected = candidates.filtered(lambda leave: any(
                    company == leave.employee_company_id.id and leave.request_date_from <= day <= leave.request_date_to
                    for company, day in days))
            wizard.selected_count = len(lines)
            wizard.has_partial = any(line.state in ('replace', 'partial') for line in wizard.line_ids)
            wizard.tentative = any(line.tentative for line in wizard.line_ids)
            wizard.affected_count = len(affected)

    def action_apply(self):
        self.ensure_one()
        # The plan is made again: the database may have changed since the dialog was opened.
        chosen = {(line.company_id.id, line.day, line.state): line.name for line in self.line_ids if line.selected}
        full_plan = [item for item in self._plan() if item['state'] in ('add', 'rename', 'replace', 'remove')]
        plan = [item for item in full_plan if (item['company'].id, item['day'], item['state']) in chosen]
        if not plan:
            raise UserError(self.env._('Select at least one holiday.'))
        Leaves = self.env['resource.calendar.leaves']
        to_remove = Leaves
        size = -1
        while size != len(plan):  # a record of several days is replaced for all of its days
            size = len(plan)
            for item in plan:
                if item['state'] in ('replace', 'remove'):
                    to_remove |= item['leaves']
            plan = [item for item in full_plan
                    if item in plan or item['state'] == 'replace' and item['leaves'] & to_remove]
        to_remove.unlink()
        values = []
        for item in plan:
            if item['state'] == 'rename':
                item['leaves'].write({
                    'name': chosen[item['company'].id, item['day'], 'rename'], 'tr_holiday_key': item['holiday'].key})
            elif item['state'] != 'remove':
                date_from, date_to = Leaves._tr_period(item['company'], item['holiday'])
                values.append({
                    'name': chosen.get((item['company'].id, item['day'], item['state'])) or item['name'],
                    'company_id': item['company'].id,
                    'date_from': date_from,
                    'date_to': date_to,
                    'tr_holiday_key': item['holiday'].key,
                    **self._extra_values(item['company']),
                })
        Leaves.create(values)
        action = self.env['ir.actions.act_window']._for_xml_id('hr_holidays.open_view_public_holiday')
        # Odoo opens this list on the current year only: show the years just handled instead
        context = safe_eval(action.get('context') or '{}', {'uid': self.env.uid})
        context.pop('search_default_filter_date', None)
        domain = safe_eval(action.get('domain') or '[]', {'allowed_company_ids': self.env.companies.ids}) + [
            ('date_to', '>=', f'{self.year_from}-01-01'), ('date_from', '<', f'{int(self.year_to) + 1}-01-01')]
        return dict(action, context=context, domain=domain, target='main')

    def _extra_values(self, company):
        """Odoo 20 wants a time type on public holidays; earlier versions have no such type."""
        if 'load.public.holiday.wizard' not in self.env:
            return {}
        entry_type = self.env['hr.work.entry.type'].search([
            ('code', '=', '006.00'), ('country_id', 'in', [False, company.country_id.id]),
        ]).sorted(lambda entry: not entry.country_id)[:1]
        return {
            'work_entry_type_id': entry_type.id,
            'count_as': entry_type.count_as,
            'elligible_for_accrual_rate': entry_type.elligible_for_accrual_rate,
        } if entry_type else {}


class TrHolidayWizardLine(models.TransientModel):
    _name = 'tr.holiday.wizard.line'
    _description = 'Turkish Public Holiday to Add'
    _order = 'company_id, day, id'

    wizard_id = fields.Many2one('tr.holiday.wizard', required=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', 'Company', required=True)
    selected = fields.Boolean('Apply')
    day = fields.Date('Date', required=True)
    weekday = fields.Char('Weekday', compute='_compute_weekday')
    name = fields.Char('Holiday', required=True)
    half = fields.Boolean('Half Day')
    tentative = fields.Boolean('Not Announced')
    state = fields.Selection(
        [('add', 'To add'), ('present', 'Already there'), ('rename', 'Already there, to rename'),
         ('replace', 'Partly covered, can be replaced'),
         ('partial', 'Partly covered, check by hand'), ('remove', 'Wrong date, to remove')],
        'Status', required=True)

    @api.depends('day')
    @api.depends_context('lang')
    def _compute_weekday(self):
        names = dict(self.env['resource.calendar.attendance']._fields['dayofweek']._description_selection(self.env))
        for line in self:
            line.weekday = names.get(str(line.day.weekday())) if line.day else False
