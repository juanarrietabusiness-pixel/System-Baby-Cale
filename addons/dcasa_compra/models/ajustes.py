"""Ajustes del enlace único y del aviso de la hora de corte, en «Ajustes de Juan» (solo Gerencia los cambia)."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

CORTE_DE_FABRICA = 13.0


class DcasaJuanAjustesCompra(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    un_solo_enlace = fields.Boolean(
        'Un solo enlace para completar los datos y pagar', default=True, tracking=True,
        help='Encendido: el enlace de pago de una cotización abre una página donde la clienta completa lo que le falta '
             '(nombre, documento, correo y su casa en el mapa) una sola vez, confirma a dónde va el pedido y paga. A '
             'domicilio no se puede pagar sin la casa confirmada. Apagado: el enlace abre la página del pedido, como '
             'antes, y los enlaces de este tipo que ya se mandaron dejan de abrir.')
    aviso_hora_corte = fields.Boolean(
        'Avisar la hora de corte antes de pagar', default=True, tracking=True,
        help='Antes de pagar por enlace, la clienta lee que si paga después de la hora de corte lo más probable es que '
             'su pedido salga al día siguiente. Solo avisa: nunca impide pagar.')
    hora_corte = fields.Float(
        'Hora de corte de los envíos', default=CORTE_DE_FABRICA, tracking=True,
        help='En hora de Panamá. De fábrica, la 1:00 p. m. (13:00).')

    @api.constrains('hora_corte')
    def _check_hora_corte(self):
        for ajustes in self:
            if not 0 < ajustes.hora_corte < 24:
                raise ValidationError(self.env._('La hora de corte tiene que ser una hora del día, como 13:00.'))
