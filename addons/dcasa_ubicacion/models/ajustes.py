"""La casilla del mensaje del mapa al confirmar la venta, en Ajustes de Juan (docs/PLAN_INTERRUPTORES.md).

El dueño, 2026-12-11: «No queremos que se mande solo» (el enlace del mapa le llegó a la clienta al darle «Pago
correcto», aunque la vendedora ya sabía dónde era). El 2026-12-14: «por defecto deben estar activados», así que viene
encendida y lo de hoy sigue igual hasta que Gerencia la apague. Apagada, al confirmar no se le escribe a la clienta:
queda el pendiente «📍 Pedirle la ubicación de entrega» para la vendedora (``avisos.py``). El botón «📲 Pedir ubicación
por WhatsApp», «🚚 Sale hoy» y ``pedir_ubicacion_al_cliente`` de Brian no cambian: los dispara una persona.
"""
from odoo import fields, models


class JuanAjustesUbicacion(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    ubicacion_automatica = fields.Boolean(
        'Pedir la ubicación sola al confirmar', default=True, tracking=True,
        help='Al confirmar una venta a domicilio sin la casa marcada en el mapa, el asistente le escribe a la clienta '
             'para que la marque (una vez por venta; no si alguien del equipo le escribió en la última media hora). '
             'Apagado: no le escribe; a la vendedora le queda el pendiente «📍 Pedirle la ubicación de entrega» y en '
             'la venta, el botón «📲 Pedir ubicación por WhatsApp».')

    def _mensajes_automaticos(self):
        return [
            {'clave': 'mapa', 'campo': 'ubicacion_automatica', 'nombre': 'Pedirle su ubicación al confirmar la venta',
             'cuando': 'Al confirmar una venta a domicilio sin su casa marcada en el mapa, le escribe «¡Gracias por su '
                       'compra! Para que el motorizado llegue directo a su casa, márquela aquí: …». Una vez por venta; '
                       'no si alguien del equipo le escribió en la última media hora.',
             'apagado': 'No le escribe: a la vendedora le queda el pendiente «📍 Pedirle la ubicación de entrega» y el '
                        'botón «📲 Pedir ubicación por WhatsApp» en la venta (o pedir_ubicacion_al_cliente).'},
            *super()._mensajes_automaticos(),
        ]
