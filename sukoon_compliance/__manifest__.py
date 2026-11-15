{
    'name': 'Sukoon Compliance (Use Case 2: Register & Approve a Property)',
    'version': '1.2.0',
    'summary': 'Property registration, DTCM permits, owner documents, renewal reminders, AI permit scanning',
    'author': 'Pixel Petals',
    'category': 'Services',
    'depends': ['sukoon_core', 'website'],
    'data': [
        'security/ir.model.access.csv',
        'security/compliance_rules.xml',
        'data/cron.xml',
        'wizard/decision_views.xml',
        'views/permit_views.xml',
        'views/property_views.xml',
        'views/menus.xml',
        'views/website_templates.xml',
        'data/permit_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sukoon_compliance/static/src/dashboard/dashboard.scss',
            'sukoon_compliance/static/src/dashboard/dashboard.js',
            'sukoon_compliance/static/src/dashboard/dashboard.xml',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
