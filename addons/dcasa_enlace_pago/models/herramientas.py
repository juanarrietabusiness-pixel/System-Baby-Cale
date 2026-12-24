"""El enlace de pago en línea por Brian y el MCP, y el que da el asistente.

* ``sacar_enlace_de_pago_en_linea`` lo saca (para que la persona lo copie y lo mande); mandarlo por el chat se hace en
  Conversaciones.
* ``enlace_de_pago`` y ``pagar_con_tarjeta`` del asistente dan el enlace propio de la cotización (``_j_cobro_en_linea``,
  decisión del dueño, 2026-12-24) si está encendido en Ajustes de Juan y la tienda tiene pasarela; si no, el fijo de
  Yappy de siempre. Pedirlo otra vez arranca otra vez el reloj: el mismo enlace, con sus horas completas."""
import logging

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_conversaciones.models.herramientas_juan_envios import A_VENDEDORA
from odoo.exceptions import UserError

from .reglas import PASARELA_TARJETA
from .sale_order import dia_y_hora

_logger = logging.getLogger(__name__)


class BrianHerramientasEnlacePago(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @herramienta(
        nombre='sacar_enlace_de_pago_en_linea',
        descripcion='Saca el enlace para que el cliente pague el total de su cotización en la página (Yappy o '
                    'tarjeta), sin crear cuenta. Vale unas horas. No se lo manda a nadie: te lo doy para copiarlo.',
        parametros={'cotizacion': {'type': 'string', 'description': 'El número de la cotización, como S00042.'}},
        requeridos=['cotizacion'], nivel='construccion', categoria='ventas',
        grupos=('sales_team.group_sale_salesman',),
        ejemplos=['dame el enlace para que pague la S00042 → cotizacion=S00042'],
    )
    def _h_sacar_enlace_de_pago_en_linea(self, cotizacion):
        numero = str(cotizacion or '').strip().upper()
        orden = self.env['sale.order'].search([('name', '=', numero)], limit=1) if numero else None
        if not orden:
            raise BrianError(f'No encuentro la cotización «{numero[:20]}».')
        Reglas = self.env['dcasa.enlace.pago']
        try:
            enlace = Reglas._url(orden)
        except UserError as error:
            raise BrianError(error.args[0]) from None
        orden.sudo().message_post(body=self.env._('%s sacó el enlace de pago en línea con Brian.', self.env.user.name),
                                  subtype_xmlid='mail.mt_note')
        return {'cotizacion': orden.name, 'enlace': enlace, 'total': round(orden.amount_total, 2),
                'vale_hasta': dia_y_hora(orden.sudo().dcasa_enlace_vence), 'avisos': Reglas._avisos(orden),
                'mensaje_para_la_clienta': Reglas._texto(orden, enlace)}

    # ------------------------------------------------------------------
    # El asistente: el enlace propio de la cotización (2026-12-24)
    # ------------------------------------------------------------------

    @api.model
    def _j_hay_como_cobrar(self):
        if super()._j_hay_como_cobrar():
            return True
        return bool(self.env['dcasa.juan.ajustes'].obtener().enlace_linea_asistente
                    and self.env['dcasa.enlace.pago']._hay_como_cobrar())

    @api.model
    def _j_cobro_en_linea(self, conv, orden):
        """El enlace de ESTA cotización: cobra su total exacto y Odoo la confirma y la factura al entrar el pago. Lo
        agotado no se cobra, y si el enlace no se puede sacar lo resuelve una persona (no se vuelve al enlace fijo)."""
        Reglas = self.env['dcasa.enlace.pago']
        if not Reglas._asistente_en_linea(orden):
            return None
        faltan = Reglas._agotados_que_frenan(orden)
        if faltan:
            nombres = ', '.join(producto.display_name for producto, _pide, _libres in faltan)
            return {'no': {
                'estado': 'agotado', 'cotizacion': orden.name, 'agotado': nombres,
                'instruccion': f'No le cobres todavía: de su pedido {orden.name} ya no alcanza {nombres}. Díselo con '
                               'calidez, ofrécele otra opción que sí haya (buscar_productos) y, cuando escoja, '
                               'corrige la misma cotización con cotizar. No des ningún enlace.'}}
        try:
            with self.env.cr.savepoint():
                enlace = Reglas._enlace_del_asistente(orden)
        except UserError as error:
            _logger.warning('Enlace de pago: el asistente no pudo sacar el de %s: %s', orden.name, error)
            conv._aviso(self.env._('⚠️ El asistente no pudo sacar el enlace de pago de %(n)s: %(porque)s',
                                   n=orden.name, porque=error.args[0] if error.args else ''))
            return {'no': {'estado': 'enlace_no_disponible', 'cotizacion': orden.name,
                           'instruccion': 'El enlace de pago de este pedido no se pudo sacar: no des ningún otro '
                                          'enlace ni datos de pago. ' + A_VENDEDORA}}
        total = self._j_total_texto(orden)
        horas = self.env['dcasa.juan.ajustes'].obtener().enlace_linea_horas
        como = Reglas._como_paga(orden)
        return {
            'modo': 'en_linea', 'enlace': enlace,
            'frase': (f'El total de su pedido ({orden.name}) es {total}, con el envío. Lo puede pagar en línea{como} '
                      f'en este enlace: {enlace} El enlace ya lleva el monto exacto y vale por '
                      f'{horas} {"hora" if horas == 1 else "horas"}.'),
            'instruccion': ('Dale la frase con el enlace tal cual: no lo cambies, no lo acortes y no escribas otro. El '
                            'enlace ya cobra el total exacto y el sistema registra el pago solo: no le pidas escribir '
                            'el monto ni mandar la captura. Si dice que ya pagó, que el enlace venció o que no le '
                            'abre, vuelve a llamar a enlace_de_pago y sigue lo que diga. Solo si no puede pagar en '
                            'línea o pide transferencia, llama a datos_de_transferencia. Nunca digas que está pagado '
                            'si la herramienta no lo dice.'),
            'aviso': self.env._('💳 El asistente le dio el enlace de pago de su cotización %(n)s por %(total)s (vale '
                                'hasta %(vence)s). Si paga, el sistema lo registra y avisa.', n=orden.name,
                                total=total, vence=dia_y_hora(orden.sudo().dcasa_enlace_vence)),
        }

    @api.model
    def _j_falta_para_la_tarjeta(self, conv, orden):
        """La pasarela de tarjeta pide un correo, y el enlace no se lo pregunta a la clienta."""
        Reglas = self.env['dcasa.enlace.pago']
        if not Reglas._asistente_en_linea(orden) or not Reglas._falta_correo_para_tarjeta(orden) \
                or PASARELA_TARJETA not in Reglas._pasarelas(orden).mapped('code'):
            return super()._j_falta_para_la_tarjeta(conv, orden)
        return {'estado': 'falta_correo', 'cotizacion': orden.name,
                'instruccion': 'Para pagar con tarjeta hace falta su correo y no está en su ficha: pídeselo y pásala '
                               'a una vendedora para que lo anote y le mande el enlace. Si prefiere pagar con Yappy, '
                               'llama a enlace_de_pago (ahí no hace falta el correo). ' + A_VENDEDORA}

    @api.model
    def _ag_cobro(self, orden):
        if not self.env['dcasa.enlace.pago']._asistente_en_linea(orden):
            return super()._ag_cobro(orden)
        try:
            enlace = self.env['dcasa.enlace.pago']._enlace_del_asistente(orden)
        except UserError as error:
            raise BrianError(error.args[0]) from None
        return enlace, self.env['dcasa.enlace.pago']._texto(orden, enlace), self.env._(
            'Si paga, el sistema lo registra y avisa.')

    @api.model
    def _j_enlace_del_portal(self, orden):
        if orden.sudo().dcasa_enlace_vence:
            orden._dcasa_marcar_enlace()
        return super()._j_enlace_del_portal(orden)
