{
    'name': 'Sukoon Maintenance (Use Case 3: Report & Resolve an Issue)',
    'version': '1.0.0',
    'summary': 'QR-code issue reporting, AI triage, owner cost approval, assignment, resolution and feedback',
    'author': 'Pixel Petals',
    'category': 'Services',
    'depends': ['sukoon_core', 'website', 'portal'],
    'data': [
        'security/ir.model.access.csv',
        'data/sequences.xml',
        'views/issue_views.xml',
        'views/property_views.xml',
        'views/menus.xml',
        'views/website_templates.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
