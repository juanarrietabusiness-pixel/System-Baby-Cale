from odoo import fields, models

# Cómo ve cada persona la lista de Productos (pedido de la dueña, 2026-12-01; js/variantes_en_lista.js).
PRODUCTOS_VARIANTES = [
    ('no', 'Como siempre: el total de cada producto'),
    ('abiertas', 'Por variante, con las variantes abiertas'),
    ('cerradas', 'Por variante, con las variantes cerradas'),
]


class ResUsersSettings(models.Model):
    _inherit = 'res.users.settings'

    # Es de la persona, no de la tienda: la vendedora puede tenerlo apagado y la dueña encendido. Se guarda en sus
    # ajustes de usuario de Odoo (no en el navegador): lo que elige en la computadora vale también en el celular.
    dcasa_productos_variantes = fields.Selection(
        PRODUCTOS_VARIANTES, string='Lista de Productos por variante', default='no', required=True,
        help='El interruptor «Por variante» de la lista de Productos: apagado, cada producto con su total, como '
             'siempre; encendido, los productos con medidas o colores se abren en una fila por variante con lo que '
             'hay de cada una.')
