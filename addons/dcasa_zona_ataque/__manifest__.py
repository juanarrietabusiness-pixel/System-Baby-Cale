{
    'name': 'Baby Caleb — Zona de Ataque',
    'summary': 'La lista de ventas que se quedaron a medias, en orden, para escribirles y cerrarlas',
    'description': """
* CRM › Zona de Ataque: quien espera respuesta, cotizaciones y carritos sin pagar y clientas interesadas que dejaron de
  contestar, en el orden en que conviene atenderlas.
* Un toque abre el chat con un mensaje listo para revisar. Nada se le manda a la clienta sin que una persona lo envíe.
* «Volver a escribir el…», «No va a comprar» (con su motivo) y «Ya compró». Si compra, sale sola de la lista.
* No compite con el asistente: mientras a él le toca escribirle, la clienta no entra.
* Cuánto se recuperó en el mes: solo las ventas en las que una persona escribió antes.
* La misma lista para Brian y el MCP. Ver docs/ZONA_DE_ATAQUE.md.
""",
    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'author': 'Baby Caleb Panamá',
    'license': 'LGPL-3',
    'depends': ['dcasa_conversaciones', 'dcasa_sofia', 'website_sale', 'sale_crm'],
    'data': [
        'security/ir.model.access.csv',
        'security/za_reglas.xml',
        'data/ir_cron.xml',
        'views/za_views.xml',
        'views/ajustes_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dcasa_zona_ataque/static/src/scss/*.scss',
            'dcasa_zona_ataque/static/src/js/*.js',
            'dcasa_zona_ataque/static/src/xml/*.xml',
        ],
    },
    'post_init_hook': 'al_instalar',
    'installable': True,
}
