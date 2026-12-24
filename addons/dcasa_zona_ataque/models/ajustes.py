"""Ajustes de la Zona de Ataque, en «Ajustes de Juan»: solo Gerencia los cambia y queda en el historial."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

LIMITES = {'za_horas': (1, 168), 'za_dias_atras': (3, 90), 'za_dias_entre': (1, 30)}


class DcasaJuanAjustesZona(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    za_activa = fields.Boolean(
        'Zona de Ataque encendida', default=True, tracking=True,
        help='Encendida: cada media hora entran a CRM › Zona de Ataque las ventas que se quedaron a medias. No le '
             'escribe a nadie. Apagada: no entra nadie nuevo; lo que ya estaba se puede terminar.')
    za_horas = fields.Integer(
        'Horas sin moverse para entrar', default=24, tracking=True,
        help='Una cotización, un carrito o una clienta interesada entra cuando lleva estas horas sin moverse. De 1 a '
             '168; de fábrica, 24.')
    za_dias_atras = fields.Integer(
        'Hasta cuántos días atrás', default=30, tracking=True,
        help='Lo que lleva más de estos días sin moverse ya no entra. De 3 a 90; de fábrica, 30.')
    za_dias_entre = fields.Integer(
        'Días de espera después de escribirle', default=2, tracking=True,
        help='Después de escribirle, la clienta pasa a «espera su respuesta» estos días antes de volver a salir '
             'arriba. De 1 a 30; de fábrica, 2.')

    @api.constrains(*LIMITES)
    def _check_zona(self):
        for ajustes in self:
            for campo, (minimo, maximo) in LIMITES.items():
                if not minimo <= ajustes[campo] <= maximo:
                    raise ValidationError(self.env._(
                        '«%(campo)s» va de %(minimo)s a %(maximo)s.', campo=self._fields[campo].string,
                        minimo=minimo, maximo=maximo))
