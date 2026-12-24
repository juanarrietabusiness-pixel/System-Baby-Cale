"""«Compro otro día»: el asistente anota el día y le escribe ese día, una sola vez (pedido del dueño, 2026-12-23).

* Si la clienta nombra el día («el viernes», «la quincena», «el 30»), se anota ese. Si dice «luego» o «más adelante» sin
  decir cuál, son los días de Ajustes de Juan (``seguimiento_mas_adelante_dias``) desde su último mensaje.
* Quién lo anota: el asistente en la conversación (``anotar_fecha_de_pago``, sin cotización) o el Worker cuando iba a
  redactar un seguimiento y la conversación muestra que dijo otro día (``/seguimiento/hecho`` con ``otro_dia``).
* Con un día anotado no salen los seguimientos de siempre. El de ese día pasa por las mismas revisiones (no contactar,
  la atiende una persona, el horario) y no sale si compró o pagó después de decirlo, ni si su cotización ya tiene fecha
  de pago (ese día le escribe ``cierre_cotizacion.py``). Si escribe ese día o después, ya no hace falta.
"""
from datetime import datetime, timedelta

from markupsafe import escape

from odoo import fields, models

from . import horario as H
from .cierre_cotizacion import COTIZACION_ABIERTA, fecha_legible, leer_fecha
from .crm_lead import FACTURA_PAGADA

MAX_DIAS_OTRO_DIA = 60


class DcasaConversacionOtroDia(models.Model):
    _inherit = 'dcasa.conversacion'

    escribirle_el = fields.Date(
        'Escribirle el', readonly=True, tracking=True, index='btree_not_null',
        help='La clienta dijo que compra otro día: ese día el asistente le escribe una sola vez, si no compró antes.')
    escribirle_desde = fields.Datetime(readonly=True, help='Cuándo lo dijo: lo que compró antes no cuenta.')

    def _anotar_otro_dia(self, dia=None):
        """Anota el día, una fecha o «AAAA-MM-DD» (o, sin uno que sirva, los días de Ajustes desde su último mensaje) y
        devuelve cuál quedó; ``False`` si no se anota (en Ajustes, 0 días)."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        horario, ahora = ajustes.horario(), fields.Datetime.now()
        hoy = H.a_local(ahora, horario).date()
        dia = leer_fecha(dia) if isinstance(dia, str) else dia
        if not dia or not hoy < dia <= hoy + timedelta(days=MAX_DIAS_OTRO_DIA):
            if ajustes.seguimiento_mas_adelante_dias <= 0:
                return False
            dijo = H.a_local(self.ultimo_mensaje_cliente or ahora, horario).date()
            dia = max(dijo + timedelta(days=ajustes.seguimiento_mas_adelante_dias), hoy + timedelta(days=1))
        self.sudo().write({
            'escribirle_el': dia, 'escribirle_desde': self.ultimo_mensaje_cliente or ahora,
            'seguimientos_enviados': 0, 'ultimo_seguimiento_en': False, 'seguimiento_proximo': False,
            'seguimiento_pedido_en': False, 'seguimiento_numero_pedido': 0, 'seguimiento_reintentos': 0})
        self.sudo().message_post(body=escape(self.env._(
            '📅 La clienta compra otro día: el asistente le escribe el %s, una sola vez, si no compra antes.',
            fecha_legible(dia))), subtype_xmlid='mail.mt_note')
        self._programar_seguimiento()
        return dia

    def _hora_del_otro_dia(self, horario, solo_horario_laboral=True):
        """El día anotado, a la hora en que abre el equipo (UTC ingenuo); si ese día no se atiende, el siguiente."""
        self.ensure_one()
        zona = H.cargar_zona(horario.zona)
        apertura = H.a_utc(datetime.combine(self.escribirle_el, horario.inicio, tzinfo=zona))
        return H.siguiente_horario_laboral(apertura, horario) if solo_horario_laboral else apertura

    def _llego_el_otro_dia(self, momento, horario):
        self.ensure_one()
        return bool(self.escribirle_el) and H.a_local(momento, horario).date() >= self.escribirle_el

    def _motivo_del_otro_dia(self):
        """Por qué ya no se le escribe el día anotado: compró o pagó después de decirlo, o su cotización lo hace."""
        self.ensure_one()
        desde = self.escribirle_desde or self.create_date
        cliente = self.partner_id.sudo().commercial_partner_id
        if cliente:
            Orden, de_ella = self.env['sale.order'].sudo(), ('partner_id', 'child_of', cliente.id)
            if Orden.search_count([de_ella, ('state', '=', 'sale'), ('date_order', '>=', desde)], limit=1) or \
                    self.env['account.move'].sudo().search_count([
                        de_ella, ('move_type', '=', 'out_invoice'), ('payment_state', 'in', FACTURA_PAGADA),
                        ('create_date', '>=', desde)], limit=1):
                return 'ya compró'
            if Orden.search_count([de_ella, ('state', 'in', COTIZACION_ABIERTA),
                                   ('dcasa_fecha_pago_acordada', '!=', False)], limit=1):
                return 'su cotización ya tiene fecha de pago: ese día se le escribe con el total'
        if self.env['dcasa.pago.validacion'].sudo().search_count(
                [('conversacion_id', '=', self.id), ('estado', '!=', 'no_llego'), ('create_date', '>=', desde)],
                limit=1):
            return 'ya mandó el pago'
        return 'el equipo ya cerró su pedido' if self._equipo_cerro_el_pedido(desde) else None
