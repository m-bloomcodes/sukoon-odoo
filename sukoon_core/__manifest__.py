{
    'name': 'Sukoon Core',
    'version': '1.0.0',
    'summary': 'Sukoon by pixelPetals - shared base: properties, availability calendar, roles, settings',
    'author': 'Pixel Petals',
    'category': 'Services',
    'depends': ['base', 'mail', 'portal', 'website', 'auth_signup'],
    'data': [
        'security/sukoon_security.xml',
        'security/ir.model.access.csv',
        'wizard/property_reject_views.xml',
        'views/property_views.xml',
        'views/availability_views.xml',
        'views/settings_views.xml',
        'views/website_theme.xml',
        'views/website_header.xml',
        'views/signup_views.xml',
        'views/menus.xml',
        'data/company.xml',
        'data/sukoon_seed.xml',
        'data/owner_group_sync.xml',
        'data/admin_brand.xml',
        'data/demo_photos.xml',
    ],
    'assets': {
        # Brand Identity Guide in the back office (fonts, petal-cut buttons, cards, pills), only inside the Sukoon app
        'web.assets_backend': [
            'sukoon_core/static/src/brand/brand.css',
            'sukoon_core/static/src/brand/backend.scss',
            'sukoon_core/static/src/brand/app_class.js',
        ],
        # the Odoo website pages get the Guest site's header, fonts, buttons and footer
        'web.assets_frontend': [
            'sukoon_core/static/src/brand/brand.css',
            'sukoon_core/static/src/brand/website.css',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}