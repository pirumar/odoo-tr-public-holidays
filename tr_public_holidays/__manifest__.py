{
    'name': 'Türkiye Public Holidays',
    'version': '18.0.1.0.1',
    'summary': 'Turkish national and religious holidays with half days, for every working schedule',
    'author': 'Abdullah Kara',
    'website': 'https://github.com/pirumar/odoo-tr-public-holidays',
    'support': 'info@muglateknoloji.com',
    'license': 'LGPL-3',
    'category': 'Human Resources/Time Off',
    'images': ['static/description/main_screenshot.png'],
    'depends': ['hr_holidays'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/tr_holiday_wizard_views.xml',
    ],
    'installable': True,
}
