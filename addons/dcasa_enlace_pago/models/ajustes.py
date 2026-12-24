"""Ajustes del enlace de pago en línea, en la misma pantalla de «Ajustes de Juan»: solo Gerencia los cambia y cada
cambio queda en el historial."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError

HORAS_DE_FABRICA = 8
HORAS_MINIMO = 1
HORAS_MAXIMO = 72


class DcasaJuanAjustesEnlacePago(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    enlace_linea_activo = fields.Boolean(
        'Enlace de pago en Conversaciones', default=True, tracking=True,
        help='Encendido: las vendedoras ven «Enlace de pago» en la caja de respuesta de Conversaciones y le sacan a la '
             'clienta de su chat el enlace para pagar el total de su cotización en línea, sin crear cuenta. Apagado: '
             'el botón no sale. No cambia lo que hace el asistente (eso es «El asistente da el enlace propio»).')
    enlace_linea_asistente = fields.Boolean(
        'El asistente da el enlace propio', default=True, tracking=True,
        help='Encendido: el asistente le da a la clienta el enlace de SU cotización, que cobra el total exacto con '
             'Yappy o tarjeta y lo registra solo (y ese mismo va en el recordatorio de pago y en el último aviso). '
             'Apagado, o si la tienda no tiene una pasarela encendida: da el enlace fijo de Yappy de esta pantalla, y '
             'la clienta escribe el monto y manda la captura.')
    enlace_linea_horas = fields.Integer(
        'Horas que dura el enlace de pago', default=HORAS_DE_FABRICA, tracking=True,
        help='Desde que se saca un enlace de pago, la clienta tiene estas horas para pagar. Después la página le dice '
             'que el enlace venció y que pida uno nuevo. Sacar el enlace otra vez le da las horas completas. De '
             f'{HORAS_MINIMO} a {HORAS_MAXIMO}; de fábrica, {HORAS_DE_FABRICA}.')
    enlace_linea_frenar_agotados = fields.Boolean(
        'No cobrar en línea lo que se agotó', default=True, tracking=True,
        help='Encendido: antes de abrir el pago de una cotización con enlace se revisa que quede cada producto en '
             'bodega. Si algo se agotó, no deja pagar, le dice a la clienta qué fue y le avisa al equipo. Una venta ya '
             'confirmada no se revisa (lo suyo ya está apartado).')

    @api.private
    def _enlace_linea_vence(self):
        """Hasta cuándo vale un enlace que se saca ahora mismo."""
        return fields.Datetime.now() + timedelta(hours=self.enlace_linea_horas or HORAS_DE_FABRICA)

    @api.constrains('enlace_linea_horas')
    def _check_enlace_linea_horas(self):
        for ajustes in self:
            if not HORAS_MINIMO <= ajustes.enlace_linea_horas <= HORAS_MAXIMO:
                raise ValidationError(self.env._(
                    'El enlace de pago tiene que durar entre %(minimo)s y %(maximo)s horas.',
                    minimo=HORAS_MINIMO, maximo=HORAS_MAXIMO))
