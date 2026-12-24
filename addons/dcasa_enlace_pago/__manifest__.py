{
    'name': 'Baby Caleb — Enlace de pago en línea',
    'summary': 'Un enlace para que la clienta pague su cotización en línea, que vence y no cobra lo agotado',
    'description': """
* «Enlace de pago» en Conversaciones: la vendedora saca el enlace de la cotización de la clienta del chat, para
  copiarlo o mandárselo. La clienta lo abre sin crear cuenta y paga el total en línea (Yappy o tarjeta).
* El enlace vale unas horas (8 de fábrica, se cambian en Ajustes de Juan). La página del pedido dice cuánto le queda.
* Antes de cobrar una cotización se revisa que quede cada producto; si algo se agotó, no se cobra y se avisa.
* Lo mismo con «Generar un enlace de pago» de Ventas y con Brian (`sacar_enlace_de_pago_en_linea`).
""",
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'author': 'Baby Caleb Panamá',
    'license': 'LGPL-3',
    'depends': ['dcasa_conversaciones', 'dcasa_envios', 'website_dcasa', 'sale_stock'],
    'data': [
        'views/ajustes_views.xml',
        'views/portal_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dcasa_enlace_pago/static/src/js/enlace_pago.js',
            'dcasa_enlace_pago/static/src/xml/enlace_pago.xml',
        ],
        'web.assets_frontend': [
            'dcasa_enlace_pago/static/src/portal/enlace_reloj.js',
        ],
    },
    'installable': True,
}
