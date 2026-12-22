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
  ayer u hoy (una importación del historial nunca le escribe a nadie). Con al menos ``ESPERA`` desde el ÚLTIMO pago
  (no desde que se creó: una factura de ayer cobrada ahora también le da su rato a la persona que la manda a mano).
  Por el chat de la clienta donde el asistente puede escribirle ya, nunca a quien pidió «No contactar». Si en ese chat
  ya salió, DESPUÉS del pago, el PDF con el número de la factura (por enviar o enviado), no la repite: una copia de la
  factura sin pagar no es su comprobante, uno que no se pudo enviar no le llegó y un texto que solo nombra el número no
  es el documento. «Ayer» y «hoy» son los de Panamá. Si no hay por dónde, lo anota en la factura («No se
  pudo» y por qué) y no lo vuelve a intentar.
* Un error al armarlo o dejarlo (el PDF, la base) se reintenta en las vueltas siguientes, hasta ``MAX_INTENTOS``; el
  motivo de verdad queda en la factura y, al rendirse, queda «No se pudo»: una factura rara nunca tapa a las demás.
* El correo lo sigue mandando ``dcasa_correo`` al pagarse, como siempre.
* Se apaga en Ajustes de Juan, «Mandar solo el comprobante de pago por WhatsApp» (``comprobante_automatico``, encendida
  de fábrica; el dueño, 2026-12-11 y 2026-12-14; ver ``mensajes_automaticos.py``): apagada, el mantenimiento no manda
  nada. «Pago correcto» y Brian lo siguen mandando (los dispara una persona).
"""
import logging
from datetime import timedelta

from markupsafe import escape

from odoo import api, fields, models

from . import adjuntos as A
from .mensaje import CLAVE_SISTEMA
from .sale_origen import hoy_en_panama

_logger = logging.getLogger(__name__)

CLAVE_DESDE = 'dcasa_conversaciones.comprobante_wa_desde'
ESPERA = timedelta(minutes=2)
POR_CORRIDA = 20
MAX_INTENTOS = 3
# Los mensajes del chat que se revisan para saber si ya lo tiene (los salientes desde el pago, los más recientes).
MAX_MENSAJES_REVISADOS = 200
# Un mensaje nuestro que salió o está por salir (uno «No se pudo enviar» no le llegó a la clienta).
SALIDOS = ('por_enviar', 'enviado')
ESTADOS_WA = [('enviado', 'Enviado'), ('no_se_pudo', 'No se pudo')]


class AccountMoveComprobanteWa(models.Model):
    _inherit = 'account.move'

    dcasa_comprobante_wa = fields.Selection(ESTADOS_WA, 'Comprobante por WhatsApp', readonly=True, copy=False)
    dcasa_comprobante_wa_el = fields.Datetime('Comprobante por WhatsApp el', readonly=True, copy=False)
    dcasa_comprobante_wa_motivo = fields.Char('Por qué no salió por WhatsApp', readonly=True, copy=False)
    dcasa_comprobante_wa_intentos = fields.Integer('Intentos del comprobante por WhatsApp', readonly=True, copy=False)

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

    def _dcasa_ultimo_pago_el(self):
        """Cuándo entró el último pago de la factura: la conciliación más reciente de su línea por cobrar o el pago
        más reciente unido a ella (Odoo 19 también cobra sin asiento). Nunca antes de que la factura existiera (un
        abono de antes, unido después, cuenta desde que se creó la factura)."""
        self.ensure_one()
        factura = self.sudo()
        por_cobrar = factura.line_ids.filtered(
            lambda linea: linea.account_id.account_type in ('asset_receivable', 'liability_payable'))
        fechas = (por_cobrar.matched_debit_ids | por_cobrar.matched_credit_ids).mapped('create_date')
        fechas += factura.matched_payment_ids.filtered(
            lambda pago: pago.state in ('in_process', 'paid')).mapped('create_date')
        return max([factura.create_date, *fechas])

    def _dcasa_comprobante_ya_en_el_chat(self, conv):
        """¿Ya salió (o está por salir) por ese chat, DESPUÉS del pago, el PDF con el número de esta factura en su
        nombre (a mano, por la pantalla o por Brian)? Una copia de antes del pago era la factura sin pagar, no su
        comprobante; uno «No se pudo enviar» no le llegó; un texto que solo nombra el número no es el documento. Se
        leen los salientes recientes del chat con archivos y se comparan aquí (nunca una búsqueda por nombre en todos
        los adjuntos)."""
        self.ensure_one()
        factura = self.sudo()
        if not factura.name or factura.name == '/':
            return False
        mensajes = self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', conv.id), ('direccion', '=', 'saliente'), ('estado_envio', 'in', SALIDOS),
            ('adjunto_ids', '!=', False), ('create_date', '>=', factura._dcasa_ultimo_pago_el())],
            order='id desc', limit=MAX_MENSAJES_REVISADOS)
        en_archivo = A.nombre_seguro(factura.name).casefold()
        return any(en_archivo in (adjunto.name or '').casefold() and (
            adjunto.mimetype == 'application/pdf' or (adjunto.name or '').casefold().endswith('.pdf'))
            for mensaje in mensajes for adjunto in mensaje.adjunto_ids)

    def _dcasa_mandar_comprobante_por_whatsapp(self, conv, orden=None, reintentar=False):
        """El PDF de la factura («Comprobante de pago») por ese chat, a nombre del asistente. Queda «por enviar» y sale
        al confirmarse la transacción. ``(salió, por qué no)``; nunca deshace lo contable ni lanza. Con
        ``reintentar`` (el mantenimiento), un error al armarlo o dejarlo sí sale, para volver a intentarlo luego."""
        self.ensure_one()
        factura = self
        if not conv:
            return False, self.env._('no encontré su conversación')
        conv = conv.sudo()
        if conv.partner_id.dcasa_no_contactar or factura.sudo().partner_id.commercial_partner_id.dcasa_no_contactar:
            return False, self.env._('pidió que no la contacten')
        if not conv._dcasa_puede_escribir_ya():
            return False, self.env._('el asistente está apagado en ese canal o pasó la ventana de 24 horas')
        if factura._dcasa_fe_retenido():
            # Sin marcar la factura: el mantenimiento de cada 5 minutos lo manda en cuanto la DGI la autorice
            # (dcasa_fe_pa), con su CUFE y su QR.
            return False, self.env._('espera la autorización de la factura electrónica de la DGI; sale sola en unos '
                                     'minutos, con su CUFE y su QR')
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
            if reintentar:
                raise
            _logger.exception('Juan: no se pudo dejar el comprobante %s para WhatsApp', factura.id)
            return False, self.env._('no se pudo armar el PDF')
        factura._dcasa_comprobante_wa_marcar('enviado')
        return True, ''

    def _dcasa_comprobante_automatico(self):
        """Lo que hace el mantenimiento con una factura pagada sin comprobante por WhatsApp. Deja una nota en ella."""
        self.ensure_one()
        factura = self.sudo()
        if factura._dcasa_fe_retenido():
            return False   # espera la autorización de la DGI: se vuelve a mirar en la próxima vuelta, sin marcarla
        orden = factura._dcasa_orden_de_la_factura()
        conv = factura._dcasa_conversacion_para_comprobante(orden)
        if not conv:
            motivo = self.env._('no tiene un chat donde el asistente pueda escribirle ahora')
            factura._dcasa_comprobante_wa_marcar('no_se_pudo', motivo)
            return False
        if factura._dcasa_comprobante_ya_en_el_chat(conv):
            factura._dcasa_comprobante_wa_marcar('enviado', self.env._('ya se lo habían mandado por el chat'))
            return False
        salio, motivo = factura._dcasa_mandar_comprobante_por_whatsapp(conv, orden, reintentar=True)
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

    def _dcasa_comprobante_wa_fallo(self, error):
        """Un error al revisar o mandar el comprobante: se cuenta el intento con el motivo de verdad y, al llegar a
        ``MAX_INTENTOS``, queda «No se pudo» (con una nota en la factura) y no se vuelve a intentar."""
        self.ensure_one()
        factura = self.sudo()
        intentos = factura.dcasa_comprobante_wa_intentos + 1
        motivo = self.env._('falló al armarlo o dejarlo (intento %(n)s de %(max)s): %(error)s', n=intentos,
                            max=MAX_INTENTOS, error=f'{type(error).__name__}: {error}')[:250]
        valores = {'dcasa_comprobante_wa_intentos': intentos, 'dcasa_comprobante_wa_motivo': motivo}
        if intentos >= MAX_INTENTOS:
            valores.update(dcasa_comprobante_wa='no_se_pudo', dcasa_comprobante_wa_el=fields.Datetime.now())
        factura.write(valores)
        if intentos >= MAX_INTENTOS:
            factura.message_post(body=escape(self.env._(
                'El comprobante no salió por WhatsApp: %s. Mándalo desde la pantalla de Conversaciones.', motivo)),
                subtype_xmlid='mail.mt_note')

    @api.model
    def _dcasa_cron_comprobantes_por_whatsapp(self, limite=POR_CORRIDA):
        """Manda el comprobante de las facturas nuevas ya pagadas que no lo tienen. La primera vez solo anota desde
        cuándo (nunca le escribe por facturas de antes). La espera cuenta desde el último pago. Cada una en su
        savepoint: una rara no frena a las demás, y un error se reintenta hasta ``MAX_INTENTOS`` veces."""
        if not self.env['dcasa.juan.ajustes'].obtener().comprobante_automatico:
            # Apagado en Ajustes de Juan: no sale solo. Al volver a encenderlo, cuenta desde ese momento
            # (``CLAVE_DESDE``, en mensajes_automaticos.py): lo pagado mientras estuvo apagado no sale de golpe.
            return 0
        Param = self.env['ir.config_parameter'].sudo()
        ahora = fields.Datetime.now()
        desde = Param.get_param(CLAVE_DESDE)
        if not desde:
            Param.set_param(CLAVE_DESDE, fields.Datetime.to_string(ahora))
            return 0
        ayer = hoy_en_panama() - timedelta(days=1)   # de Panamá, no del usuario que corre el mantenimiento
        # La espera de verdad es desde el último pago (abajo); la de la fecha de creación solo achica la búsqueda. Se
        # traen más de las que se revisan: las recién cobradas (todavía en su espera) no les quitan el turno a otras.
        candidatas = self.sudo().search([
            ('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
            ('payment_state', 'in', ('paid', 'in_payment')), ('dcasa_comprobante_wa', '=', False),
            ('create_date', '>=', desde), ('create_date', '<=', ahora - ESPERA), ('invoice_date', '>=', ayer)],
            order='id', limit=limite * 5)
        # Las que esperan la autorización de la DGI (``_dcasa_fe_retenido``) no les quitan el turno a las demás.
        facturas = candidatas.filtered(
            lambda f: f._dcasa_ultimo_pago_el() <= ahora - ESPERA and not f._dcasa_fe_retenido())[:limite]
        enviados = 0
        for factura in facturas:
            try:
                with self.env.cr.savepoint():
                    enviados += bool(factura._dcasa_comprobante_automatico())
            except Exception as error:   # noqa: BLE001 — una factura rara no frena a las demás
                _logger.exception('Juan: no se pudo revisar el comprobante por WhatsApp de la factura %s.',
                                  factura.id)
                try:
                    with self.env.cr.savepoint():
                        factura._dcasa_comprobante_wa_fallo(error)
                except Exception:   # noqa: BLE001 — anotar el intento tampoco frena a las demás
                    _logger.exception('Juan: no se pudo anotar el intento del comprobante de la factura %s.',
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
            elif factura.sudo().dcasa_comprobante_wa_motivo:
                texto = f'todavía no; se reintenta solo: {factura.sudo().dcasa_comprobante_wa_motivo}'
            elif not self.env['dcasa.juan.ajustes'].obtener().comprobante_automatico:
                texto = ('todavía no: «Mandar solo el comprobante de pago por WhatsApp» está apagado en Ajustes de '
                         'Juan (se manda con enviar_factura_al_cliente)')
            else:
                texto = 'todavía no (sale solo al estar pagada; o se manda con enviar_factura_al_cliente)'
            resumen['comprobante_por_whatsapp'] = texto
        return resumen
