from odoo.tests import Form, TransactionCase, new_test_user


class TurkishHolidaysCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Örnek A.Ş.', 'country_id': cls.env.ref('base.tr').id})
        cls.calendar = cls.company.resource_calendar_id
        for record in (cls.calendar, cls.company):
            if 'tz' in record._fields:
                record.tz = 'Europe/Istanbul'
        cls.manager = new_test_user(
            cls.env, 'tatil_yoneticisi', 'base.group_user,hr_holidays.group_hr_holidays_manager',
            tz='Europe/Istanbul', company_id=cls.company.id, company_ids=[(6, 0, cls.company.ids)])
        cls.env = cls.env(user=cls.manager, context={'allowed_company_ids': cls.company.ids, 'tz': 'Europe/Istanbul'})
        cls.Leaves = cls.env['resource.calendar.leaves']

    def open(self, year_from, year_to=None, **options):
        form = Form(self.env['tr.holiday.wizard'])
        form.year_from, form.year_to = year_from, year_to or year_from
        for name, value in options.items():
            setattr(form, name, value)
        return form

    def apply(self, *years, **options):
        wizard = self.open(*years, **options).save()
        wizard.line_ids.filtered(lambda line: line.state not in ('present', 'partial')).write({'selected': True})
        wizard.action_apply()

    def ours(self):
        return self.Leaves.search([('company_id', '=', self.company.id), ('resource_id', '=', False)])
