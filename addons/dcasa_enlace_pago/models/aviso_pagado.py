"""«Pagado en línea: por despachar» (decisión del dueño, 2026-12-24).

Con el enlace propio ya no llega una captura: el pago entra, Odoo confirma la venta y la factura, y nadie se enteraría.
Al cerrarse un pago en línea de una venta queda, una vez por venta: el aviso en su conversación, la nota en la venta y
una tarea para quien la atiende. El Telegram lo manda el mantenimiento de cada 5 minutos (de noche, con «De noche nadie
recibe clientes», sale al abrir): así un Telegram lento nunca toca el cierre del pago.

El aviso es un extra: si falla, el pago, la venta y la factura quedan igual. Si a la misma venta le entra OTRO pago,
también se avisa, para devolverlo."""
import logging

from markupsafe import Markup

from odoo import api, fields, models
from odoo.addons.dcasa_conversaciones.models import horario as H
from odoo.addons.dcasa_conversaciones.models.avisos_texto import armar
from odoo.addons.dcasa_envios.motor.texto import dinero

_logger = logging.getLogger(__name__)

POR_CORRIDA = 20


class PaymentTransactionAvisoPagado(models.Model):
    _inherit = 'payment.transaction'

    def _post_process(self):
        resultado = super()._post_process()
        for tx in self.filtered(lambda t: t.state == 'done' and t.operation != 'validation' and t.sale_order_ids):
            try:
                with self.env.cr.savepoint():
                    for orden in tx.sudo().sale_order_ids:
                        orden._dcasa_avisar_pagado(tx.sudo())
            except Exception:   # noqa: BLE001 — el aviso nunca cambia un pago que ya entró
                _logger.exception('Enlace de pago: no se pudo avisar del pago %s', tx.reference)
        return resultado


class SaleOrderAvisoPagado(models.Model):
    _inherit = 'sale.order'

    dcasa_pago_avisado_tx_ids = fields.Many2many(
        'payment.transaction', 'dcasa_pago_avisado_tx_rel', 'orden_id', 'tx_id', 'Pagos en línea avisados',
        copy=False, readonly=True, groups='base.group_system')
    dcasa_pago_telegram = fields.Text(
        'Aviso de pago por mandar', copy=False, readonly=True, groups='base.group_system',
        help='El aviso «pagado, por despachar» que el mantenimiento manda por Telegram. Vacío: ya salió.')

    @api.private
    def _dcasa_avisar_pagado(self, tx):
        """La nota, la tarea y el aviso en la conversación de que entró este pago. Una vez por pago."""
        self.ensure_one()
        orden = self.sudo()
        if tx in orden.dcasa_pago_avisado_tx_ids:
            return
        otro = orden.dcasa_pago_avisado_tx_ids | orden.transaction_ids.filtered(
            lambda t: t != tx and t.state == 'done' and t.operation != 'refund')
        orden.write({'dcasa_pago_avisado_tx_ids': [(4, tx.id)]})
        facturas = orden.invoice_ids.filtered(lambda f: f.move_type == 'out_invoice' and f.state == 'posted')
        datos = {'cliente': orden.partner_id.display_name or '-', 'monto': dinero(tx.amount), 'n': orden.name,
                 'como': tx.provider_id.name}
        if otro:
            texto = self.env._('⚠️ Entró OTRO pago en línea de %(cliente)s: %(monto)s por %(como)s del pedido %(n)s, '
                               'que ya estaba pagado. Revísalo y devuélvelo si se cobró dos veces.', **datos)
            resumen = self.env._('Pagó dos veces: revisar')
        else:
            texto = armar(
                self.env._('✅ Pagado en línea: %(cliente)s pagó %(monto)s con %(como)s por el pedido %(n)s.', **datos),
                self.env._('Factura %s.', ', '.join(facturas.mapped('name'))) if facturas else self.env._(
                    '⚠️ No quedó facturado: revísalo en Ventas.'),
                self.env._('📦 Por despachar. Si quiere cambiar algo, se resuelve antes de que salga.'))
            resumen = self.env._('Pagado: preparar el despacho')
        orden.message_post(body=Markup('<br/>').join(texto.split('\n')), subtype_xmlid='mail.mt_note')
        conv = self.env['dcasa.conversacion']._de_la_venta(orden)
        personas = orden._dcasa_pagado_a_quien(conv)
        if personas:
            orden.activity_schedule('mail.mail_activity_data_todo', user_id=personas[0].id, summary=resumen,
                                    note=texto)
        if conv:
            conv._notificar_panel('mensaje', conv._aviso(texto))
        orden.dcasa_pago_telegram = armar(orden.dcasa_pago_telegram or '', texto)

    @api.private
    def _dcasa_pagado_a_quien(self, conv):
        """Quien atiende la venta o su conversación; si nadie, la lista de avisos de Ajustes de Juan o Gerencia."""
        self.ensure_one()
        personas = (self.sudo().user_id | conv.asignada_a)._dcasa_que_atienden()
        return personas or self.env['dcasa.juan.ajustes'].obtener().usuarios_aviso_ids._dcasa_que_atienden() \
            or self._dcasa_enlace_quien_atiende()._dcasa_que_atienden()

    @api.private
    @api.model
    def _dcasa_mandar_avisos_de_pago(self):
        """Los avisos de pago que esperan, por Telegram, a quien recibe los de Conversaciones. Devuelve cuántos."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if ajustes.reparto_nadie_de_noche and not H.dentro_de_horario(fields.Datetime.now(), ajustes.horario()):
            return 0
        salieron = 0
        for orden in self.sudo().search([('dcasa_pago_telegram', '!=', False)], order='id', limit=POR_CORRIDA):
            texto = orden.dcasa_pago_telegram
            orden.dcasa_pago_telegram = False
            conv = self.env['dcasa.conversacion']._de_la_venta(orden)
            salieron += bool(conv._avisar_por_telegram(texto))
        return salieron


class ResUsersQueAtienden(models.Model):
    _inherit = 'res.users'

    @api.private
    def _dcasa_que_atienden(self):
        """Personas activas del equipo (ni el sistema, ni el asistente, ni un agente de IA)."""
        return self.sudo().filtered(lambda u: u.active and not u.share and not u._is_superuser()
                                    and not u._brian_es_agente())


class DcasaConversacionAvisoPagado(models.Model):
    _inherit = 'dcasa.conversacion'

    @api.model
    def _cron_mantenimiento(self):
        resultado = super()._cron_mantenimiento()
        try:
            with self.env.cr.savepoint():
                self.env['sale.order']._dcasa_mandar_avisos_de_pago()
        except Exception:   # noqa: BLE001 — los avisos de pago nunca frenan el mantenimiento
            _logger.exception('Enlace de pago: fallaron los avisos de pago; el mantenimiento sigue.')
        return resultado
