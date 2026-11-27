{
    'name': 'Sukoon Maintenance (Use Case 3: Report & Resolve an Issue)',
    'version': '1.1.0',
    'summary': 'QR-code issue reporting, AI triage, owner cost approval, assignment, resolution and feedback',
    'author': 'Pixel Petals',
    'category': 'Services',
    'depends': ['sukoon_core', 'website', 'portal'],
    'data': [
        'security/ir.model.access.csv',
        'data/sequences.xml',
        'views/issue_views.xml',
        'views/property_views.xml',
        'views/taskboard_action.xml',
        'views/menus.xml',
        'views/website_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sukoon_maintenance/static/src/taskboard/taskboard.scss',
            'sukoon_maintenance/static/src/taskboard/taskboard.js',
            'sukoon_maintenance/static/src/taskboard/taskboard.xml',
            'sukoon_maintenance/static/src/taskboard/issue_form.scss',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}