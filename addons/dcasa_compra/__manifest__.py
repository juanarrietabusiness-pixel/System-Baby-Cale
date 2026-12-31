{
    'name': 'Baby Caleb — Un solo enlace para completar los datos y pagar',
    'summary': 'La clienta completa lo que falta una sola vez, confirma su dirección y paga, con el mismo enlace',
    'description': """
* El enlace de pago abre ``/mi-compra/…``: pide lo que falta (nombre, documento, correo y su casa en el mapa), muestra
  lo guardado tapado, pregunta «¿Este pedido va para esta dirección?» y lleva a pagar el total exacto.
* Lo que falta se llena una sola vez: queda en la ficha de la clienta.
* A domicilio no se paga sin la casa en el mapa confirmada, ni a un lugar a donde no se envía. Lo exige el servidor.
* Antes de pagar se avisa que lo pagado después de la 1:00 p. m. (los sábados, las 12:00) lo más probable es que salga
  el siguiente día de envíos: ni domingos ni los «Días sin envíos» de Ajustes de Juan.
* Lo sacan el asistente, Conversaciones, la Zona de Ataque y Brian. Ver docs/ENLACE_DE_COMPRA.md.
""",
    'version': '19.0.1.1.0',
    'category': 'Sales/Sales',
    'author': 'Baby Caleb Panamá',
    'license': 'LGPL-3',
    'depends': ['dcasa_enlace_pago', 'dcasa_ubicacion', 'dcasa_zona_ataque', 'dcasa_barras', 'dcasa_contactos'],
    'data': [
        'security/ir.model.access.csv',
        'views/ajustes_views.xml',
        'views/compra_pagina.xml',
        'views/portal_templates.xml',
        'views/sale_order_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dcasa_compra/static/src/js/*.js',
            'dcasa_compra/static/src/xml/*.xml',
            'dcasa_compra/static/src/scss/*.scss',
        ],
    },
    'installable': True,
}
