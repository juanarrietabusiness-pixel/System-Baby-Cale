"""Ajustes del enlace único y del aviso de la hora de corte, en «Ajustes de Juan» (solo Gerencia los cambia)."""
import re
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import ValidationError

CORTE_DE_FABRICA = 13.0
# Los sábados se entrega hasta el mediodía (conocimiento «Horario de los envíos»).
CORTE_DEL_SABADO = 12.0
FECHA = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{4})')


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
        help='En hora de Panamá, de lunes a viernes. De fábrica, la 1:00 p. m. (13:00).')
    hora_corte_sabado = fields.Float(
        'Hora de corte de los sábados', default=CORTE_DEL_SABADO, tracking=True,
        help='En hora de Panamá. De fábrica, las 12:00 del mediodía. Los domingos nunca hay envíos.')
    dias_sin_envios = fields.Text(
        'Días sin envíos', default='01/01/2027', tracking=True,
        help='Los feriados en que no se entrega, uno por renglón, con el año: 01/01/2027. En esos días '
             '(y los domingos) el aviso dice qué día sale el pedido.')

    @api.private
    def _dcasa_dias_sin_envios(self):
        """Las fechas escritas en «Días sin envíos». Una que no se entiende lanza ``ValueError``."""
        self.ensure_one()
        fechas = set()
        for renglon in (self.dias_sin_envios or '').splitlines():
            if not renglon.strip():
                continue
            partes = FECHA.fullmatch(renglon.strip())
            if not partes:
                raise ValueError(renglon.strip())
            dia, mes, ano = map(int, partes.groups())
            try:
                fechas.add(date(ano, mes, dia))
            except ValueError:
                raise ValueError(renglon.strip()) from None
        return fechas

    @api.constrains('dias_sin_envios')
    def _check_dias_sin_envios(self):
        for ajustes in self:
            try:
                ajustes._dcasa_dias_sin_envios()
            except ValueError as e:
                raise ValidationError(self.env._(
                    'No entiendo la fecha «%s» en «Días sin envíos». Escribe una por renglón, así: 01/01/2027.',
                    e)) from None

    @api.constrains('hora_corte', 'hora_corte_sabado')
    def _check_hora_corte(self):
        for ajustes in self:
            if not (0 < ajustes.hora_corte < 24 and 0 < ajustes.hora_corte_sabado < 24):
                raise ValidationError(self.env._('La hora de corte tiene que ser una hora del día, como 13:00.'))
