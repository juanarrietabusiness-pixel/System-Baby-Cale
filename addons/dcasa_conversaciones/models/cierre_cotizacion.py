"""El último aviso antes de cancelar una cotización del asistente y los pedidos para la quincena (pedido del jefe,
2026-12-04, puntos 1.8 y 3.6).

**Último aviso (1.8).** Las cotizaciones del asistente que nadie pagó se cancelan solas a los días de Ajustes de Juan
(``cotizacion_dias_abierta``, 5 de fábrica; ver ``sale_origen.py``). Su último día válido, en horario laboral, el
asistente le manda a la clienta UN mensaje con el total y el enlace de pago de Yappy, de usted y sin presión
(``_cron_dcasa_avisos_de_cierre``, que corre en el mismo cron de cada hora, antes de cancelar). Uno por cotización
(``dcasa_aviso_cierre``). Escribirlo toca la cotización, así que la regla de «tocada hace menos de 12 horas» le da al
menos esas horas antes de cancelarse.

**Quincena (3.6).** Si la clienta dice que paga en una fecha (``anotar_fecha_de_pago``, herramienta de Juan), queda en
``dcasa_fecha_pago_acordada``: ese día, en horario laboral, el asistente le escribe con el total y el enlace (ese
mensaje hace de último aviso) y la cotización no se cancela hasta ``cotizacion_dias_tras_fecha_pago`` días después
(2 de fábrica). Mientras la fecha no llega, tampoco sale el recordatorio de pago (a los minutos de Ajustes).

**Lo que frena el aviso.** Se mira en orden; la primera que falla manda:

* *Retenida* (nunca se cancela sola; lo revisa una persona): la clienta mandó un archivo después de que se le dieron
  los datos de pago de esa cotización (``dcasa_pago_pedido_el``): puede ser el comprobante.
* *Sin aviso* (se cancela como siempre, con el motivo en la nota): no hay conversación, el asistente no está conectado,
  «No contactar», la atiende una persona o se la pasó a una vendedora, alguien del equipo le escribió, no hay enlace de
  pago, el asistente está apagado o fuera de la ventana de 24 horas del canal, tiene una cotización del asistente más
  nueva (la misma compra cambiada) o ya tiene una venta o una factura después de esta cotización.
* *Esperar* (se intenta en la próxima hora): fuera del horario laboral o conversando ahora mismo con el asistente.

Si en ``DIAS_PARA_EL_AVISO`` días desde su día no se pudo, ya no se le escribe (un mensaje viejo confunde más que
ayuda) y se cancela sin aviso. Nada de esto toca las cotizaciones de las vendedoras ni las de la web.
"""
import calendar
import logging
from datetime import datetime, timedelta

from markupsafe import escape

from odoo import api, fields, models
from odoo.addons.dcasa_envios.motor.texto import dinero

from . import horario as H
from .recordatorio_pago import CONVERSANDO
from .sale_origen import PAGOS_EN_CURSO, POR_CORRIDA, hoy_en_panama

_logger = logging.getLogger(__name__)

AVISOS_DE_CIERRE = [
    ('enviado', 'Enviado'),
    ('retenida', 'Retenida: la clienta mandó un archivo (puede ser el comprobante)'),
]
# Un día de margen: si el último día no se pudo (fuera de horario, estaba conversando), se intenta al día siguiente;
# después ya no se le escribe y la cotización se cancela sin aviso.
DIAS_PARA_EL_AVISO = 1
# Una fecha de pago se anota hasta un mes adelante: la próxima quincena o el fin de mes siempre caen antes.
MAX_DIAS_FECHA_DE_PAGO = 31
COTIZACION_ABIERTA = ('draft', 'sent')
DIAS_DE_LA_SEMANA = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')


def fecha_legible(dia):
    """«viernes 15 de enero»: sin depender del idioma del servidor."""
    return f'{DIAS_DE_LA_SEMANA[dia.weekday()]} {dia.day} de {MESES[dia.month - 1]}'


def leer_fecha(valor):
    """``date`` de «AAAA-MM-DD» (o «DD/MM/AAAA»), o ``None`` si no se entiende."""
    texto = ' '.join(str(valor or '').split())[:20]
    for formato in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def proxima_vez(dia, hoy, tope):
    """La clienta dice «el 8 de enero», sin el año, y el asistente a veces pone uno que ya pasó (examen de Caleb,
    2027-01: el 30 de diciembre anotó «2025-01-08» y le contestó que «el 8 de enero ya pasó»). Una fecha de pago que ya
    pasó es la próxima vez que cae ese día y mes, si queda dentro de ``tope`` días; si no, se deja como llegó."""
    if dia >= hoy:
        return dia
    for anio in (hoy.year, hoy.year + 1):
        try:
            otra = dia.replace(year=anio)
        except ValueError:   # 29 de febrero en un año que no lo tiene
            continue
        if hoy < otra <= hoy + timedelta(days=tope):
            return otra
    return dia


def proxima_quincena(hoy):
    """El próximo día de quincena después de ``hoy``: el 15 y el 30 (o el último del mes si no tiene 30)."""
    ultimo = calendar.monthrange(hoy.year, hoy.month)[1]
    for dia in (15, min(30, ultimo)):
        if hoy.day < dia:
            return hoy.replace(day=dia)
    return (hoy.replace(day=1) + timedelta(days=32)).replace(day=15)


class SaleOrderCierre(models.Model):
    _inherit = 'sale.order'

    dcasa_fecha_pago_acordada = fields.Date(
        'Fecha de pago acordada', copy=False, tracking=True,
        help='El día en que la clienta dijo que paga (la quincena, fin de mes…). Ese día, en horario laboral, el '
             'asistente le escribe con el total y el enlace de pago, y la cotización no se cancela sola hasta los días '
             'de Ajustes de Juan después de esta fecha. Vacía: se cancela a sus días de siempre.')
    dcasa_aviso_cierre = fields.Selection(
        AVISOS_DE_CIERRE, 'Último aviso antes de cancelar', copy=False, readonly=True,
        help='Si el asistente ya le mandó a la clienta el último mensaje con el total y el enlace (uno por '
             'cotización), o si la cotización quedó retenida porque la clienta mandó un archivo que puede ser el '
             'comprobante: esa no se cancela sola, la revisa una persona.')
    dcasa_aviso_cierre_el = fields.Datetime('Último aviso enviado el', copy=False, readonly=True)
    dcasa_pago_pedido_el = fields.Datetime(
        'Datos de pago dados el', copy=False, readonly=True,
        help='La primera vez que el asistente le dio a la clienta el total de esta cotización con el enlace de Yappy o '
             'los datos para transferencia. Un archivo que ella mande después puede ser el comprobante.')

    # ------------------------------------------------------------------
    # La fecha «válida hasta»
    # ------------------------------------------------------------------

    def _dcasa_vence_el(self, ajustes):
        """La «válida hasta» que le toca hoy: hoy (Panamá) + los días de Ajustes y, con fecha de pago acordada, al
        menos esa fecha + los días de espera. ``False`` con los días en 0 (no se cancela sola)."""
        self.ensure_one()
        dias = ajustes.cotizacion_dias_abierta
        if not dias:
            return False
        vence = hoy_en_panama() + timedelta(days=dias)
        if self.dcasa_fecha_pago_acordada:
            vence = max(vence, self.dcasa_fecha_pago_acordada
                        + timedelta(days=ajustes.cotizacion_dias_tras_fecha_pago))
        return vence

    def _dcasa_alargar_vencimiento(self):
        """Le da sus días otra vez (la clienta cambió el pedido o anotó una fecha), sin acortar nunca una fecha que ya
        estaba más lejos (si una vendedora la movió, manda la suya)."""
        ajustes = self.env['dcasa.juan.ajustes'].sudo().obtener()
        for orden in self.filtered(lambda o: o.state in COTIZACION_ABIERTA):
            vence = orden._dcasa_vence_el(ajustes)
            if vence and (not orden.validity_date or orden.validity_date < vence):
                orden.sudo().write({'validity_date': vence})

    def action_draft(self):
        """Reabierta: puede volver a tener su último aviso; una fecha de pago que ya pasó no la retiene."""
        resultado = super().action_draft()
        hoy = hoy_en_panama()
        for orden in self.sudo():
            cambios = {'dcasa_aviso_cierre': False, 'dcasa_aviso_cierre_el': False}
            if orden.dcasa_fecha_pago_acordada and orden.dcasa_fecha_pago_acordada < hoy:
                cambios['dcasa_fecha_pago_acordada'] = False
            orden.write(cambios)
        return resultado

    def _dcasa_marcar_datos_de_pago(self, cuando=None):
        """Anota la primera vez que se le dieron los datos de pago de esta cotización (enlace o transferencia)."""
        for orden in self.sudo().filtered(lambda o: not o.dcasa_pago_pedido_el):
            orden.write({'dcasa_pago_pedido_el': cuando or fields.Datetime.now()})

    # ------------------------------------------------------------------
    # La conversación de la cotización y lo que frena el aviso
    # ------------------------------------------------------------------

    def _dcasa_conversacion_de_la_cotizacion(self):
        """La conversación donde se armó (o se cobró) esta cotización, o vacía."""
        self.ensure_one()
        Conversacion = self.env['dcasa.conversacion'].sudo()
        conv = Conversacion.search([('pago_enlace_orden_id', '=', self.id)], order='id desc', limit=1)
        if not conv and self.opportunity_id:
            conv = Conversacion.search([('oportunidad_id', '=', self.opportunity_id.id)], order='id desc', limit=1)
        if not conv and self.partner_id and self.origin:
            for candidata in Conversacion.search([('partner_id', '=', self.partner_id.id)], order='id desc',
                                                  limit=20):
                if self.origin == self.env._('Conversación %s', candidata.name or candidata.id_externo):
                    return candidata
        return conv

    def _dcasa_quizas_pagada(self, conv):
        """¿La clienta mandó un archivo después de recibir los datos de pago de ESTA cotización? Puede ser el
        comprobante: entonces no se le escribe ni se cancela sola (lo revisa una persona)."""
        self.ensure_one()
        if not conv or not self.dcasa_pago_pedido_el:
            return False
        return bool(self.env['dcasa.mensaje'].sudo().search_count([
            ('conversacion_id', '=', conv.id), ('autor', '=', 'cliente'), ('adjunto_ids', '!=', False),
            ('ts', '>=', self.dcasa_pago_pedido_el)], limit=1))

    def _dcasa_retener(self, conv):
        """La deja retenida (no se cancela sola) y le avisa al equipo en el hilo y en la cotización."""
        self.ensure_one()
        if self.dcasa_aviso_cierre == 'retenida':
            return
        self.sudo().write({'dcasa_aviso_cierre': 'retenida'})
        texto = self.env._('La cotización %(n)s (%(total)s) ya venció o está por vencer, pero la clienta mandó un '
                           'archivo después de recibir los datos de pago: puede ser el comprobante. No se cancela '
                           'sola: revísela y confírmela o cancélela.', n=self.name, total=dinero(self.amount_total))
        self.sudo().message_post(body=escape(texto), subtype_xmlid='mail.mt_note')
        if conv:
            conv._aviso('🧾 ' + texto)

    def _dcasa_dia_del_aviso(self):
        """El día en que le toca el último aviso: la fecha de pago acordada o, si no hay, su último día válido."""
        self.ensure_one()
        return self.dcasa_fecha_pago_acordada or self.validity_date

    def _dcasa_aviso_de_cierre_motivo(self, conv, ahora, ajustes, sumar_envio=False):
        """``(None, None)`` si el aviso puede salir ahora; si no, ``('esperar', motivo)`` (se intenta en la próxima
        hora) o ``('sin_aviso', motivo)`` (no sale: la cotización se cancela como siempre, con el motivo). Con
        ``sumar_envio``, si todo lo demás deja escribirle, antes se le pone el envío que ya se eligió en el chat."""
        self.ensure_one()
        orden = self.sudo()
        Mensaje = self.env['dcasa.mensaje'].sudo()
        desde = orden.create_date
        revisiones = (
            (lambda: not conv, 'sin_aviso', 'no encontré su conversación'),
            (lambda: orden._dcasa_validacion_pendiente(conv), 'esperar', 'tiene un comprobante por validar'),
            (lambda: not self.env['dcasa.juan.cliente'].configurado(), 'sin_aviso', 'el asistente no está conectado'),
            (lambda: conv.partner_id.dcasa_no_contactar, 'sin_aviso', 'pidió que no la contacten'),
            (lambda: not ajustes.canal_activo(conv.canal), 'sin_aviso', 'el asistente está apagado'),
            (lambda: conv.estado != 'bot', 'sin_aviso', 'la atiende una persona'),
            (lambda: conv.traspaso_sin_atender_desde, 'sin_aviso', 'el asistente se la pasó a una vendedora'),
            (lambda: not orden._dcasa_se_puede_cobrar(ajustes), 'sin_aviso', 'no hay con qué cobrarle en línea'),
            (lambda: Mensaje.search_count([('conversacion_id', '=', conv.id), ('autor', '=', 'vendedora'),
                                           ('direccion', '=', 'saliente'), ('ts', '>=', desde)], limit=1),
             'sin_aviso', 'alguien del equipo le escribió'),
            (lambda: orden._dcasa_hay_una_mas_nueva(conv), 'sin_aviso',
             'tiene una cotización del asistente más nueva'),
            (orden._dcasa_ya_compro_despues, 'sin_aviso',
             'ya tiene una venta o una factura después de esta cotización'),
            (lambda: not orden._dcasa_lleva_envio(conv, sumar_envio), 'sin_aviso',
             'su cotización no lleva el envío y el total es siempre productos más envío'),
            (orden._dcasa_lugar_vetado, 'sin_aviso', 'va a un lugar a donde no enviamos'),
            (lambda: not conv._dcasa_puede_escribir_ya(ajustes, ahora), 'sin_aviso',
             'fuera de la ventana de 24 horas del canal'),
            (lambda: conv.ultimo_mensaje_cliente and conv.ultimo_mensaje_cliente > ahora - CONVERSANDO, 'esperar',
             'está conversando con el asistente'),
            (lambda: not H.dentro_de_horario(ahora, ajustes.horario()), 'esperar', 'fuera del horario laboral'),
        )
        return next(((accion, motivo) for falla, accion, motivo in revisiones if falla()), (None, None))

    def _dcasa_lleva_envio(self, conv, sumar=False):
        """¿Lleva el envío? Con ``sumar``, antes se le pone el que ya se eligió en su conversación, si no lleva ninguno
        (2026-12-08: el total es siempre productos más envío)."""
        self.ensure_one()
        orden = self.sudo()
        if sumar and conv and not orden._dcasa_envio_lineas():
            self.env['brian.herramientas'].sudo()._j_asegurar_envio(conv, orden)
        return bool(orden._dcasa_envio_lineas())

    def _dcasa_validacion_pendiente(self, conv):
        """¿Hay un comprobante esperando validación de esta cotización, o de su conversación sin cotización? La clienta
        quizás ya pagó: no se le escribe ni se cancela sola (1.8) hasta que una persona lo resuelva."""
        self.ensure_one()
        mia = [('orden_id', '=', self.id)]
        if conv:
            mia = ['|'] + mia + ['&', ('conversacion_id', '=', conv.id), ('orden_id', '=', False)]
        return bool(self.env['dcasa.pago.validacion'].sudo().search_count([('estado', '=', 'pendiente')] + mia,
                                                                         limit=1))

    def _dcasa_hay_una_mas_nueva(self, conv):
        """Otra cotización abierta del asistente en la misma conversación, más nueva: la compra cambió y esta quedó
        atrás (S00022 y S00025 eran el mismo pedido). A esta no se le escribe."""
        self.ensure_one()
        return bool(self.sudo().search_count([
            ('id', '>', self.id), ('partner_id', '=', self.partner_id.id), ('state', 'in', COTIZACION_ABIERTA),
            ('create_uid', '=', self.create_uid.id), ('origin', '=', self.origin)], limit=1))

    def _dcasa_ya_compro_despues(self):
        """¿La clienta ya tiene una venta confirmada o una factura de cliente después de esta cotización? Puede ser la
        misma compra hecha por otro lado: no se le pide pagar otra vez."""
        self.ensure_one()
        socio = self.partner_id.commercial_partner_id
        if self.sudo().search_count([('id', '!=', self.id), ('partner_id', 'child_of', socio.id),
                                     ('state', '=', 'sale'), ('date_order', '>=', self.create_date)], limit=1):
            return True
        return bool(self.env['account.move'].sudo().search_count([
            ('move_type', 'in', ('out_invoice', 'out_refund')), ('partner_id', 'child_of', socio.id),
            ('state', '!=', 'cancel'), ('create_date', '>=', self.create_date)], limit=1))

    # ------------------------------------------------------------------
    # El último aviso
    # ------------------------------------------------------------------

    def _dcasa_se_puede_cobrar(self, ajustes):
        """¿Hay un enlace con que cobrarle ESTA cotización? Aquí, el fijo de Yappy de Ajustes de Juan."""
        return bool(ajustes._enlace_pago_yappy())

    def _dcasa_enlace_para_el_aviso(self, ajustes):
        return ajustes._enlace_pago_yappy()

    def _dcasa_como_pagar(self, total, enlace):
        """«el total es $X y lo puede pagar en…», para el último aviso y el recordatorio."""
        return self.env._('el total es %(total)s y lo puede pagar con Yappy en este enlace: %(enlace)s. Al terminar, '
                          'envíenos por aquí la captura del comprobante.', total=total, enlace=enlace)

    def _dcasa_texto_del_aviso_de_cierre(self, total, enlace):
        """Corto, cálido, de usted y sin presión; el total y el enlace salen de Odoo."""
        self.ensure_one()
        pagar = self._dcasa_como_pagar(total, enlace)
        if self.dcasa_fecha_pago_acordada:
            return self.env._('¡Hola! 👼🏻 Como quedamos, le escribo por su pedido %(n)s: %(pagar)s Cualquier duda, '
                              'con gusto le ayudo.', n=self.name, pagar=pagar)
        return self.env._('¡Hola! 👼🏻 Le escribo por su pedido %(n)s, por si todavía lo desea: %(pagar)s Si ya no lo '
                          'necesita, no se preocupe.', n=self.name, pagar=pagar)

    def _dcasa_falta_antes_de_cobrar(self, conv):
        """¿Falta algo antes de darle con qué pagar? (``dcasa_ubicacion``: su casa en el mapa). Aquí, nada."""
        self.ensure_one()
        return False

    def _dcasa_aviso_de_cierre_sin_enlace(self, conv, ahora):
        """El último aviso cuando todavía no se le puede dar con qué pagar: el total y la pregunta. Si dice que sí, el
        asistente le pide lo que falta y después le da el enlace."""
        self.ensure_one()
        total = dinero(self.amount_total)
        saludo = (self.env._('Como quedamos, le escribo por su pedido %(n)s.', n=self.name)
                  if self.dcasa_fecha_pago_acordada else
                  self.env._('Le escribo por su pedido %(n)s, por si todavía lo desea.', n=self.name))
        conv._dcasa_escribir_como_asistente(self.env._(
            '¡Hola! 👼🏻 %(saludo)s El total es %(total)s. ¿Se lo dejamos listo? Me dice y le paso el enlace para '
            'marcar su casa en el mapa; enseguida, el de pago.', saludo=saludo, total=total))
        self.write({'dcasa_aviso_cierre': 'enviado', 'dcasa_aviso_cierre_el': ahora})
        texto = self.env._('📩 El asistente le escribió por su cotización %(n)s (%(total)s), sin el enlace de pago: '
                           'primero falta su casa en el mapa.', n=self.name, total=total)
        conv._aviso(texto)
        self.message_post(body=escape(texto), subtype_xmlid='mail.mt_note')
        return True

    def _dcasa_intentar_aviso_de_cierre(self, ahora, ajustes):
        """Manda el último aviso si toca. Devuelve ``True`` si salió."""
        self.ensure_one()
        orden = self.sudo()
        conv = orden._dcasa_conversacion_de_la_cotizacion()
        if orden._dcasa_quizas_pagada(conv):
            orden._dcasa_retener(conv)
            return False
        # El total es siempre productos más envío (2026-12-08): si ya se sabe a dónde va, se suma antes del aviso.
        accion, _motivo = orden._dcasa_aviso_de_cierre_motivo(conv, ahora, ajustes, sumar_envio=True)
        if accion:
            return False      # esperar: en la próxima hora; sin aviso: lo dice la nota al cancelarla
        if orden._dcasa_falta_antes_de_cobrar(conv):
            return orden._dcasa_aviso_de_cierre_sin_enlace(conv, ahora)
        total, enlace = dinero(orden.amount_total), orden._dcasa_enlace_para_el_aviso(ajustes)
        conv._dcasa_escribir_como_asistente(orden._dcasa_texto_del_aviso_de_cierre(total, enlace))
        # Lo que se le dio, como el enlace de pago (para lo que siga en el chat), sin otro recordatorio encima.
        conv.sudo().write({'pago_enlace_dado_el': ahora, 'pago_enlace_orden_id': orden.id, 'pago_enlace_total': total,
                           'pago_enlace_url': enlace, 'recordatorio_pago_en': False})
        orden.write({'dcasa_aviso_cierre': 'enviado', 'dcasa_aviso_cierre_el': ahora})
        orden._dcasa_marcar_datos_de_pago(ahora)
        if orden.dcasa_fecha_pago_acordada:
            texto = self.env._('📅 Como quedó acordado, el asistente le escribió por su pedido %(n)s con el total '
                               '(%(total)s) y el enlace de pago.', n=orden.name, total=total)
        else:
            texto = self.env._('📩 El asistente le mandó el último aviso de la cotización %(n)s (%(total)s, con el '
                               'enlace de pago) antes de que se cancele sola.', n=orden.name, total=total)
        conv._aviso(texto)
        orden.message_post(body=escape(texto), subtype_xmlid='mail.mt_note')
        return True

    @api.model
    def _dcasa_dominio_avisos_de_cierre(self, ajustes, hoy):
        """Las cotizaciones del asistente, abiertas, a las que les toca hoy su último aviso (o les tocó ayer)."""
        desde = hoy - timedelta(days=DIAS_PARA_EL_AVISO)
        quincena = ['&', '&', ('dcasa_fecha_pago_acordada', '!=', False), ('dcasa_fecha_pago_acordada', '<=', hoy),
                    ('dcasa_fecha_pago_acordada', '>=', desde)]
        normal = ['&', '&', '&', ('dcasa_fecha_pago_acordada', '=', False), ('validity_date', '!=', False),
                  ('validity_date', '<=', hoy), ('validity_date', '>=', desde)]
        cuando = ['|'] + quincena + normal if ajustes.cotizacion_dias_abierta else quincena
        return [
            ('dcasa_origen', '=', 'chatbot'), ('state', 'in', COTIZACION_ABIERTA), ('locked', '=', False),
            ('dcasa_aviso_cierre', '=', False),
            ('transaction_ids', 'not any', [('state', 'in', PAGOS_EN_CURSO)]),
            ('dcasa_validacion_pago_ids', 'not any', [('estado', '=', 'pendiente')]),
            ('order_line', 'not any', [('invoice_lines.move_id.state', '!=', 'cancel')]),
        ] + cuando

    @api.model
    def _cron_dcasa_avisos_de_cierre(self):
        """El último aviso (o el mensaje del día acordado) a quien le toca. Devuelve cuántos salieron."""
        if not self.env['dcasa.juan.cliente'].configurado():
            return 0
        ajustes = self.env['dcasa.juan.ajustes'].sudo().obtener()
        ahora, hoy = fields.Datetime.now(), hoy_en_panama()
        ordenes = self.sudo().search(self._dcasa_dominio_avisos_de_cierre(ajustes, hoy), order='id', limit=POR_CORRIDA)
        enviados = 0
        for orden in ordenes:
            try:
                with self.env.cr.savepoint():
                    enviados += 1 if orden._dcasa_intentar_aviso_de_cierre(ahora, ajustes) else 0
            except Exception:   # noqa: BLE001 — una cotización rara no deja a las demás sin su aviso
                _logger.exception('Juan: falló el último aviso de la cotización %s', orden.name)
        return enviados

    def _dcasa_cierre_puede_cancelar(self, ahora, ajustes, hoy):
        """Antes de cancelarla sola: ``None`` si todavía no (le toca o le tocará su último aviso, o quedó retenida);
        si sí, el texto que va en la nota de la cancelación (vacío si no hace falta decir nada)."""
        self.ensure_one()
        orden = self.sudo()
        if orden.dcasa_origen != 'chatbot':
            return ''
        conv = orden._dcasa_conversacion_de_la_cotizacion()
        if orden.dcasa_aviso_cierre == 'retenida' or orden._dcasa_quizas_pagada(conv):
            orden._dcasa_retener(conv)
            return None
        if orden._dcasa_validacion_pendiente(conv):
            return None     # un comprobante por validar: quizás ya pagó (1.8); lo resuelve una persona
        if orden.dcasa_aviso_cierre == 'enviado':
            return self.env._('Antes se le mandó a la clienta el último aviso con el total y el enlace.')
        accion, motivo = orden._dcasa_aviso_de_cierre_motivo(conv, ahora, ajustes)
        dia = orden._dcasa_dia_del_aviso()
        tarde = not dia or dia < hoy - timedelta(days=DIAS_PARA_EL_AVISO)
        if accion == 'sin_aviso':
            return self.env._('Sin último aviso a la clienta: %s.', motivo)
        if tarde:
            return self.env._('Sin último aviso a la clienta: no se pudo a tiempo%s.',
                              f' ({motivo})' if motivo else '')
        return None


class DcasaConversacionCierre(models.Model):
    _inherit = 'dcasa.conversacion'

    def _recordatorio_pago_programar(self, orden, total_texto, enlace):
        """Además: la cotización recuerda cuándo recibió los datos de pago y, si tiene una fecha de pago acordada que
        todavía no llega, no se programa el recordatorio de pago (a los minutos de Ajustes) (ese día se le escribe)."""
        super()._recordatorio_pago_programar(orden, total_texto, enlace)
        orden._dcasa_marcar_datos_de_pago()
        acordada = orden.sudo().dcasa_fecha_pago_acordada
        if acordada and acordada > hoy_en_panama() and self.sudo().recordatorio_pago_en:
            self.sudo().write({'recordatorio_pago_en': False})

    def _motivo_sin_recordatorio_pago(self, ahora, ajustes):
        motivo = super()._motivo_sin_recordatorio_pago(ahora, ajustes)
        acordada = self.sudo().pago_enlace_orden_id.dcasa_fecha_pago_acordada
        if not motivo and acordada and acordada > hoy_en_panama():
            return self.env._('pagará el %s (fecha acordada): ese día se le escribe', acordada.strftime('%d/%m/%Y'))
        return motivo

