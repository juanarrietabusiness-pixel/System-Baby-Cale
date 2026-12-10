"""El comprobante de pago por WhatsApp, también cuando el pago se registra a mano (el dueño, 2026-12-10: «desde el
último despliegue el bot no está enviando facturas»).

Hasta hoy el PDF («Comprobante de pago») solo salía con «✅ Pago correcto». Si una persona facturaba y cobraba por otro
camino (la venta a mano, Brian, la pantalla de Contabilidad), o si el aviso del comprobante seguía pegado a una
cotización que el asistente había cambiado por otra (S00065 → S00066, producción 2026-12-10), la clienta se quedaba sin
su comprobante. Ahora:

* Cada factura de cliente guarda si su comprobante ya salió por WhatsApp (``dcasa_comprobante_wa``). «Pago correcto»
  y ``enviar_factura_al_cliente`` de Brian la marcan al mandarlo.
* El mantenimiento de cada 5 minutos (``_dcasa_cron_comprobantes_por_whatsapp``) manda el de las facturas ya pagadas
  que no lo tienen. Solo las facturas nuevas: creadas desde que esto existe (``CLAVE_DESDE``) y con fecha de factura de
  ayer u hoy (una importación del historial nunca le escribe a nadie). Con al menos ``ESPERA`` de creada: si una
  persona la está mandando a mano, le gana. Por el chat de la clienta donde el asistente puede escribirle ya, nunca a
  quien pidió «No contactar». Si en ese chat ya salió un mensaje con el número de la factura, no la repite. Si no hay
  por dónde, lo anota en la factura («No se pudo» y por qué) y no lo vuelve a intentar.
* El correo lo sigue mandando ``dcasa_correo`` al pagarse, como siempre.
"""
import logging
from datetime import timedelta

from markupsafe import escape

from odoo import api, fields, models

from . import adjuntos as A
from .mensaje import CLAVE_SISTEMA

_logger = logging.getLogger(__name__)

CLAVE_DESDE = 'dcasa_conversaciones.comprobante_wa_desde'
ESPERA = timedelta(minutes=2)
POR_CORRIDA = 20
ESTADOS_WA = [('enviado', 'Enviado'), ('no_se_pudo', 'No se pudo')]


class AccountMoveComprobanteWa(models.Model):
    _inherit = 'account.move'

    dcasa_comprobante_wa = fields.Selection(ESTADOS_WA, 'Comprobante por WhatsApp', readonly=True, copy=False)
    dcasa_comprobante_wa_el = fields.Datetime('Comprobante por WhatsApp el', readonly=True, copy=False)
    dcasa_comprobante_wa_motivo = fields.Char('Por qué no salió por WhatsApp', readonly=True, copy=False)

    def _dcasa_comprobante_wa_marcar(self, estado, motivo=''):
        self.sudo().write({'dcasa_comprobante_wa': estado, 'dcasa_comprobante_wa_el': fields.Datetime.now(),
                           'dcasa_comprobante_wa_motivo': motivo or False})

    def _dcasa_orden_de_la_factura(self):
        self.ensure_one()
        return self.sudo().line_ids.sale_line_ids.order_id[:1]

    def _dcasa_conversacion_para_comprobante(self, orden=None):
        """La conversación por donde el asistente puede escribirle ya a la clienta: la del pedido (la del enlace de
        pago) y, si no, la de su último mensaje. Vacía si ninguna deja."""
        self.ensure_one()
        Conversacion = self.env['dcasa.conversacion'].sudo()
        if not self.env['dcasa.juan.cliente'].configurado():
            return Conversacion
        candidatas = Conversacion
        if orden:
            candidatas |= Conversacion._de_la_venta(orden)
        cliente = self.sudo().partner_id.commercial_partner_id
        if cliente:
            candidatas |= Conversacion.search([('partner_id', 'child_of', cliente.id)],
                                              order='ultimo_mensaje_cliente desc nulls last, id desc', limit=10)
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        for conv in candidatas:
            if conv._dcasa_puede_escribir_ya(ajustes, ahora):
                return conv
        return Conversacion

    def _dcasa_comprobante_ya_en_el_chat(self, conv):
        """¿Ya salió por ese chat un mensaje con el número de esta factura (a mano, por la pantalla o por Brian)?"""
        self.ensure_one()
        factura = self.sudo()
        if not factura.name or factura.name == '/':
            return False
        Mensaje = self.env['dcasa.mensaje'].sudo()
        desde = factura.create_date - timedelta(hours=1)
        base = [('conversacion_id', '=', conv.id), ('direccion', '=', 'saliente'), ('create_date', '>=', desde)]
        if Mensaje.search_count(base + [('texto', 'ilike', factura.name)], limit=1):
            return True
        en_archivo = A.nombre_seguro(factura.name)
        return bool(Mensaje.search_count(base + [('adjunto_ids.name', 'ilike', en_archivo)], limit=1))

    def _dcasa_mandar_comprobante_por_whatsapp(self, conv, orden=None):
        """El PDF de la factura («Comprobante de pago») por ese chat, a nombre del asistente. Queda «por enviar» y sale
        al confirmarse la transacción. ``(salió, por qué no)``; nunca deshace lo contable ni lanza."""
        self.ensure_one()
        factura = self
        if not conv:
            return False, self.env._('no encontré su conversación')
        conv = conv.sudo()
        if conv.partner_id.dcasa_no_contactar or factura.sudo().partner_id.commercial_partner_id.dcasa_no_contactar:
            return False, self.env._('pidió que no la contacten')
        if not conv._dcasa_puede_escribir_ya():
            return False, self.env._('el asistente está apagado en ese canal o pasó la ventana de 24 horas')
        try:
            with self.env.cr.savepoint():
                informe = self.env['account.move.send']._get_default_pdf_report_id(factura)
                pdf, tipo = self.env['ir.actions.report'].with_company(factura.company_id).with_context(
                    force_report_rendering=True)._render_qweb_pdf(informe, [factura.id])
                if tipo != 'pdf' or not pdf:
                    return False, self.env._('no se pudo armar el PDF')
                nombre = factura._get_invoice_report_filename(report=informe)
                if orden:
                    texto = self.env._(
                        '¡Muchas gracias! 👼🏻 Ya validamos su pago. Le dejo aquí su comprobante de pago del pedido '
                        '%(pedido)s. Cualquier duda, con gusto le ayudo.', pedido=orden.name)
                else:
                    texto = self.env._(
                        '¡Muchas gracias! 👼🏻 Ya validamos su pago. Le dejo aquí su comprobante de pago %(factura)s. '
                        'Cualquier duda, con gusto le ayudo.', factura=factura.name)
                mensaje = conv._dcasa_escribir_como_asistente(texto)
                adjunto = self.env['ir.attachment'].sudo().create({
                    'name': A.nombre_seguro(nombre), 'raw': pdf, 'mimetype': 'application/pdf',
                    'res_model': 'dcasa.mensaje', 'res_id': mensaje.id, 'public': False})
                mensaje.with_context(**{CLAVE_SISTEMA: True}).sudo().write({'adjunto_ids': [(4, adjunto.id)]})
        except Exception:   # noqa: BLE001 — el pago ya está registrado: esto se avisa, no lo deshace
            _logger.exception('Juan: no se pudo dejar el comprobante %s para WhatsApp', factura.id)
            return False, self.env._('no se pudo armar el PDF')
        factura._dcasa_comprobante_wa_marcar('enviado')
        return True, ''

    def _dcasa_comprobante_automatico(self):
        """Lo que hace el mantenimiento con una factura pagada sin comprobante por WhatsApp. Deja una nota en ella."""
        self.ensure_one()
        factura = self.sudo()
        orden = factura._dcasa_orden_de_la_factura()
        conv = factura._dcasa_conversacion_para_comprobante(orden)
        if not conv:
            motivo = self.env._('no tiene un chat donde el asistente pueda escribirle ahora')
            factura._dcasa_comprobante_wa_marcar('no_se_pudo', motivo)
            return False
        if factura._dcasa_comprobante_ya_en_el_chat(conv):
            factura._dcasa_comprobante_wa_marcar('enviado', self.env._('ya se lo habían mandado por el chat'))
            return False
        salio, motivo = factura._dcasa_mandar_comprobante_por_whatsapp(conv, orden)
        if not salio:
            factura._dcasa_comprobante_wa_marcar('no_se_pudo', motivo)
            factura.message_post(body=escape(self.env._(
                'El comprobante no salió por WhatsApp: %s. Mándalo desde la pantalla de Conversaciones.', motivo)),
                subtype_xmlid='mail.mt_note')
            return False
        factura.message_post(body=escape(self.env._(
            'Comprobante de pago enviado por WhatsApp (%s) a nombre del asistente: el pago se registró sin «Pago '
            'correcto».', conv._aviso_canal())), subtype_xmlid='mail.mt_note')
        return True

    @api.model
    def _dcasa_cron_comprobantes_por_whatsapp(self, limite=POR_CORRIDA):
        """Manda el comprobante de las facturas nuevas ya pagadas que no lo tienen. La primera vez solo anota desde
        cuándo (nunca le escribe por facturas de antes). Cada una en su savepoint: una rara no frena a las demás."""
        Param = self.env['ir.config_parameter'].sudo()
        ahora = fields.Datetime.now()
        desde = Param.get_param(CLAVE_DESDE)
        if not desde:
            Param.set_param(CLAVE_DESDE, fields.Datetime.to_string(ahora))
            return 0
        ayer = fields.Date.context_today(self) - timedelta(days=1)
        facturas = self.sudo().search([
            ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
            ('payment_state', 'in', ('paid', 'in_payment')), ('dcasa_comprobante_wa', '=', False),
            ('create_date', '>=', desde), ('create_date', '<=', ahora - ESPERA), ('invoice_date', '>=', ayer)],
            order='id', limit=limite)
        enviados = 0
        for factura in facturas:
            try:
                with self.env.cr.savepoint():
                    enviados += bool(factura._dcasa_comprobante_automatico())
            except Exception:   # noqa: BLE001 — una factura rara no frena a las demás
                _logger.exception('Juan: no se pudo revisar el comprobante por WhatsApp de la factura %s.',
                                  factura.id)
        return enviados


class BrianHerramientasComprobanteWa(models.AbstractModel):
    """Por Brian y el MCP (``ver_factura``): si el comprobante le llegó por WhatsApp a la clienta."""
    _inherit = 'brian.herramientas'

    def _b_resumen_factura(self, factura):
        resumen = super()._b_resumen_factura(factura)
        if factura.move_type == 'out_invoice' and factura.state == 'posted':
            estado = factura.sudo().dcasa_comprobante_wa
            if estado == 'enviado':
                texto = 'enviado'
            elif estado == 'no_se_pudo':
                texto = f'no se pudo: {factura.sudo().dcasa_comprobante_wa_motivo or "sin motivo anotado"}'
            else:
                texto = 'todavía no (sale solo al estar pagada; o se manda con enviar_factura_al_cliente)'
            resumen['comprobante_por_whatsapp'] = texto
        return resumen
