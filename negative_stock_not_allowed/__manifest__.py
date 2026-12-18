{
    'name': 'Block Negative Stock',
    'version': '19.0.1.0.0',
    'category': 'Supply Chain/Inventory',
    'summary': 'Choose the locations where the quantity on hand can never go below zero',
    'author': 'Sukses',
    'license': 'LGPL-3',
    'depends': ['stock'],
    'data': [
        'views/stock_quant_views.xml',
        'views/stock_location_views.xml',
    ],
    'images': ['images/main_screenshot.png'],
    'installable': True,
    'application': False,
}
