"""UN recordatorio de pago (decisión del dueño, 2026-12-02).

Cuando el asistente le da a la clienta el enlace de pago (``enlace_de_pago``, models/herramientas_juan_pago.py), se
guarda lo que se le dio (la cotización, el total tal cual y el enlace) y se programa UN recordatorio a los
``recordatorio_pago_minutos`` de Ajustes de Juan (75 de fábrica, ``RECORDATORIO_PAGO_MINUTOS``). El cron de cada 5
minutos (``_cron_mantenimiento``) lo manda a nombre del asistente con el MISMO total y el MISMO enlace: ninguna cifra se
calcula de nuevo ni la escribe la IA.

Se intenta una sola vez: si en ese momento no toca, no se pasa para después. No sale:

* con el recordatorio apagado, el asistente apagado o el cron atrasado (``ATRASO_MAXIMO``: el sistema estuvo detenido);
* si la atiende una persona, el asistente se la pasó a una vendedora o alguien del equipo le escribió después del
  enlace;
* si mandó un archivo después del enlace (puede ser el comprobante) o está conversando ahora mismo;
* con «No contactar»;
* si la cotización ya no está abierta, ya tuvo su recordatorio (uno por cotización) o cambió su total, o si cambió el
  enlace de Ajustes;
* fuera de la ventana de 24 horas del canal (WhatsApp de la API oficial, Instagram, Messenger) o fuera del horario
  laboral.

Si después del enlace se le dan los datos para transferencia (``datos_de_transferencia``, decisión del dueño
2026-12-04: no puede o no quiere pagar con Yappy), el recordatorio pendiente se cancela en ese momento
(``_recordatorio_pago_cancelar``): su texto habla del enlace de Yappy. La transferencia no programa otro.

Lo que no se manda queda como nota en la conversación, con el motivo. No choca con el seguimiento de las 5 horas: ese
lo redacta la IA sin precios ni enlaces (``promptSeguimiento``) y sigue sus reglas de siempre.
"""
import logging
from datetime import timedelta

from markupsafe import escape

from odoo import api, fields, models
from odoo.addons.dcasa_envios.motor.texto import dinero

from . import horario as H

_logger = logging.getLogger(__name__)

# El cron corre cada 5 minutos: si llega más tarde que esto (el sistema estuvo detenido), ya no se manda.
ATRASO_MAXIMO = timedelta(minutes=30)
# Si escribió hace menos que esto, está conversando con el asistente: no se le interrumpe con un recordatorio.
CONVERSANDO = timedelta(minutes=15)
COTIZACION_ABIERTA = ('draft', 'sent')


class SaleOrderRecordatorioPago(models.Model):
    _inherit = 'sale.order'

    dcasa_recordatorio_pago_el = fields.Datetime(
        'Recordatorio de pago enviado', copy=False, readonly=True,
        help='Cuándo el asistente le recordó el pago de esta cotización (uno por cotización).')


class DcasaConversacionRecordatorioPago(models.Model):
    _inherit = 'dcasa.conversacion'

    pago_enlace_dado_el = fields.Datetime('Enlace de pago dado el', copy=False, readonly=True)
    pago_enlace_orden_id = fields.Many2one('sale.order', 'Cotización del enlace de pago', copy=False, readonly=True,
                                           ondelete='set null', index='btree_not_null')
    pago_enlace_total = fields.Char('Total que se le dio', copy=False, readonly=True)
    pago_enlace_url = fields.Char('Enlace de pago que se le dio', copy=False, readonly=True)
    recordatorio_pago_en = fields.Datetime('Recordatorio de pago programado', copy=False, readonly=True,
                                           index='btree_not_null')

    def _recordatorio_pago_programar(self, orden, total_texto, enlace):
        """Guarda lo que se le dio y, si toca (encendido y sin recordatorio para esa cotización), lo programa."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        cuando = False
        if ajustes.recordatorio_pago_activo and not orden.sudo().dcasa_recordatorio_pago_el:
            cuando = ahora + timedelta(minutes=ajustes.recordatorio_pago_minutos)
        self.sudo().write({'pago_enlace_dado_el': ahora, 'pago_enlace_orden_id': orden.id,
                           'pago_enlace_total': total_texto, 'pago_enlace_url': enlace,
                           'recordatorio_pago_en': cuando})

    def _recordatorio_pago_cancelar(self, motivo):
        """Si tiene un recordatorio programado, ya no sale (queda la nota con el motivo). ``True`` si había uno."""
        self.ensure_one()
        conv = self.sudo()
        if not conv.recordatorio_pago_en:
            return False
        conv.write({'recordatorio_pago_en': False})
        conv.message_post(body=escape(self.env._('Recordatorio de pago no enviado: %(motivo)s.', motivo=motivo)),
                          subtype_xmlid='mail.mt_note')
        return True

    def _pago_enlace_no_sirve(self, ajustes):
        """¿El enlace que se le dio ya no es con el que se cobra? (el propio de su cotización: ``dcasa_enlace_pago``)"""
        self.ensure_one()
        return ajustes._enlace_pago_yappy() != self.sudo().pago_enlace_url

    def _motivo_sin_recordatorio_pago(self, ahora, ajustes):
        """Por qué NO sale el recordatorio ahora (texto corto) o ``None`` si sale."""
        self.ensure_one()
        conv = self.sudo()
        orden = conv.pago_enlace_orden_id
        desde = conv.pago_enlace_dado_el or ahora
        Mensaje = self.env['dcasa.mensaje'].sudo()
        de_aqui = [('conversacion_id', '=', conv.id), ('ts', '>=', desde)]
        # En orden: la primera que falla es el motivo (cada una se mira solo si las de antes pasaron).
        revisiones = (
            (lambda: not ajustes.recordatorio_pago_activo, 'el recordatorio de pago está apagado'),
            (lambda: not ajustes.canal_activo(conv.canal), 'el asistente está apagado'),
            (lambda: conv.recordatorio_pago_en and ahora - conv.recordatorio_pago_en > ATRASO_MAXIMO,
             'se atrasó (el sistema estuvo detenido) y no se manda tarde'),
            (lambda: conv.estado != 'bot', 'la atiende una persona'),
            (lambda: conv.traspaso_sin_atender_desde, 'el asistente se la pasó a una vendedora'),
            (lambda: conv.partner_id.dcasa_no_contactar, 'pidió que no la contacten'),
            (lambda: not orden or orden.state not in COTIZACION_ABIERTA, 'la cotización ya no está abierta'),
            (lambda: orden.dcasa_recordatorio_pago_el, 'ya se le recordó el pago de esta cotización'),
            (lambda: dinero(orden.amount_total) != conv.pago_enlace_total,
             'la cotización cambió: su total ya no es el que se le dio'),
            (lambda: conv._pago_enlace_no_sirve(ajustes), 'el enlace de pago cambió o ya no se puede cobrar con él'),
            (lambda: Mensaje.search_count(de_aqui + [('autor', '=', 'vendedora')], limit=1),
             'alguien del equipo le escribió'),
            (lambda: Mensaje.search_count(de_aqui + [('autor', '=', 'cliente'), ('adjunto_ids', '!=', False)],
                                          limit=1),
             'mandó un archivo (puede ser el comprobante)'),
            (lambda: conv.ultimo_mensaje_cliente and conv.ultimo_mensaje_cliente > ahora - CONVERSANDO,
             'está conversando con el asistente'),
            (lambda: not conv._dcasa_puede_escribir_ya(ajustes, ahora), 'fuera de la ventana de 24 horas del canal'),
            (lambda: not H.dentro_de_horario(ahora, ajustes.horario()),
             'fuera del horario laboral (no se pasa para después)'),
        )
        return next((motivo for falla, motivo in revisiones if falla()), None)

    def _recordatorio_pago_texto(self):
        """Corto, cálido y de usted; el total y el enlace, los mismos que se le dieron."""
        self.ensure_one()
        conv = self.sudo()
        return self.env._(
            '¡Hola! 👼🏻 Le dejo de nuevo los datos de su pedido %(n)s: %(pagar)s Cualquier duda, con gusto le ayudo.',
            n=conv.pago_enlace_orden_id.name,
            pagar=conv.pago_enlace_orden_id._dcasa_como_pagar(conv.pago_enlace_total, conv.pago_enlace_url))

    @api.model
    def _cron_recordatorios_de_pago(self):
        """A quien le toca su recordatorio de pago, se lo manda (o anota por qué no). Devuelve cuántos mandó."""
        if not self.env['dcasa.juan.cliente'].configurado():
            return 0
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        pendientes = self.sudo().search([('recordatorio_pago_en', '!=', False), ('recordatorio_pago_en', '<=', ahora)],
                                        order='recordatorio_pago_en', limit=50)
        enviados = 0
        for conv in pendientes:
            try:
                with self.env.cr.savepoint():
                    enviados += 1 if conv._intentar_recordatorio_pago(ahora, ajustes) else 0
            except Exception:   # noqa: BLE001 — una conversación rara no deja a las demás sin el suyo
                _logger.exception('Juan: falló el recordatorio de pago de la conversación %s', conv.id)
        return enviados

    def _intentar_recordatorio_pago(self, ahora, ajustes):
        """Una sola vez: sale ahora o no sale (y queda la nota con el motivo)."""
        self.ensure_one()
        conv = self.sudo()
        motivo = conv._motivo_sin_recordatorio_pago(ahora, ajustes)
        conv.write({'recordatorio_pago_en': False})
        if motivo:
            conv.message_post(body=escape(self.env._('Recordatorio de pago no enviado: %(motivo)s.', motivo=motivo)),
                              subtype_xmlid='mail.mt_note')
            return False
        texto = conv._recordatorio_pago_texto()
        conv._dcasa_escribir_como_asistente(texto)
        conv.pago_enlace_orden_id.write({'dcasa_recordatorio_pago_el': ahora})
        conv._aviso(self.env._('⏰ El asistente le recordó el pago (%(total)s, cotización %(n)s).',
                               total=conv.pago_enlace_total, n=conv.pago_enlace_orden_id.name))
        return True
