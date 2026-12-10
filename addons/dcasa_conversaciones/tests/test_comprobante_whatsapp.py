"""El comprobante de pago por WhatsApp también cuando el pago no pasó por «✅ Pago correcto» (el dueño, 2026-12-10:
«desde el último despliegue el bot no está enviando facturas»).

Producción, 2026-12-10: la clienta pagó la cotización S00065, el asistente la cambió por S00066 (otra talla) y el aviso
del comprobante se quedó pegado a la cancelada. El equipo facturó y cobró a mano y la clienta nunca recibió su
comprobante. Lo que NO debe pasar: que se quede sin comprobante, que le llegue dos veces, o que le llegue el de una
factura vieja o importada. Datos inventados.
"""
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from ..models.comprobante_whatsapp import CLAVE_DESDE
from .test_pago_validacion import PagoCase


@tagged('post_install', '-at_install')
class TestComprobantePorWhatsapp(PagoCase):

    def setUp(self):
        super().setUp()
        self.Factura = self.env['account.move']

    # -- armar el caso -----------------------------------------------------------------------------------------

    def facturar_y_cobrar_a_mano(self, orden):
        """Lo que hace una persona sin «Pago correcto»: confirma, factura, publica y registra el pago."""
        orden = orden.sudo()
        if orden.state in ('draft', 'sent'):
            orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        diario = self.env['account.journal'].sudo().search([('type', 'in', ('bank', 'cash'))], limit=1)
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=factura.ids).create({'journal_id': diario.id})._create_payments()
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        return factura

    def hace_rato(self, factura, minutos=5):
        """La factura se creó hace unos minutos (el mantenimiento le da 2 a la persona que la manda a mano)."""
        self.env.cr.execute("UPDATE account_move SET create_date = create_date - make_interval(mins => %s) "
                            "WHERE id = %s", [minutos, factura.id])
        factura.invalidate_recordset(['create_date'])

    def desde_ayer(self):
        self.env['ir.config_parameter'].sudo().set_param(
            CLAVE_DESDE, fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=1)))

    def comprobantes(self, conv=None):
        return self.mensajes_del_bot(conv).filtered(
            lambda m: m.adjunto_ids and 'comprobante de pago' in (m.texto or ''))

    # -- «Pago correcto» ----------------------------------------------------------------------------------------

    def test_la_cotizacion_cancelada_y_reemplazada_se_valida_en_la_nueva(self):
        vieja = self.cotizacion(envio=False)
        validacion = self.traspaso()
        self.assertEqual(validacion.orden_id, vieja)
        vieja.sudo()._action_cancel()
        self.cotizar({'codigo': 'ZZ-MESA'})             # el asistente arma la que la reemplaza
        nueva = self.ordenes()[-1]
        self.assertNotEqual(nueva, vieja)
        self.assertIn(nueva.state, ('draft', 'sent'))
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertIn(f'{vieja.name} se había cancelado: validé la que la reemplazó, {nueva.name}', r['texto'])
        self.assertEqual(validacion.orden_id, nueva)
        self.assertEqual(nueva.state, 'sale')
        self.assertEqual(vieja.state, 'cancel', 'la cancelada no revive')
        (factura,) = self.facturas(nueva)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(len(self.comprobantes()), 1)

    def test_si_ya_la_cobraron_a_mano_pago_correcto_le_manda_el_comprobante(self):
        orden = self.cotizacion(envio=False)
        validacion = self.traspaso()
        factura = self.facturar_y_cobrar_a_mano(orden)
        self.assertFalse(self.comprobantes(), 'a mano no salía nada')
        r = self.tocar(validacion)
        self.assertTrue(r['repetido'])
        self.assertIn('no repetí nada', r['texto'])
        self.assertIn('Le mandé su comprobante por WhatsApp', r['texto'])
        self.assertEqual(len(self.facturas(orden)), 1, 'no hizo otra factura')
        self.assertEqual(len(self.facturas(orden).matched_payment_ids), 1, 'ni otro cobro')
        self.assertEqual(len(self.comprobantes()), 1)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_pago_correcto_marca_la_factura_y_el_mantenimiento_no_la_repite(self):
        self.configurar_worker()
        self.desde_ayer()
        self.cotizacion(envio=False)
        validacion = self.traspaso()
        self.assertTrue(self.tocar(validacion)['ok'])
        self.hace_rato(validacion.factura_id)
        self.assertEqual(validacion.factura_id.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertEqual(len(self.comprobantes()), 1, 'un solo comprobante')

    # -- El mantenimiento ---------------------------------------------------------------------------------------

    def test_el_mantenimiento_manda_el_comprobante_de_una_factura_cobrada_a_mano(self):
        self.configurar_worker()
        self.desde_ayer()
        orden = self.cotizacion(envio=False)
        factura = self.facturar_y_cobrar_a_mano(orden)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'le da 2 minutos a la persona')
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        (mensaje,) = self.comprobantes()
        self.assertIn(f'comprobante de pago del pedido {orden.name}', mensaje.texto)
        self.assertEqual(mensaje.adjunto_ids.mimetype, 'application/pdf')
        self.assertEqual(mensaje.estado_envio, 'por_enviar')
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        # También por Brian y el MCP.
        self.assertEqual(self.env['brian.herramientas'].sudo()._b_resumen_factura(factura)['comprobante_por_whatsapp'],
                         'enviado')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'una sola vez')
        self.assertEqual(len(self.comprobantes()), 1)

    def test_la_primera_vuelta_solo_anota_desde_cuando(self):
        self.configurar_worker()
        Param = self.env['ir.config_parameter'].sudo()
        Param.set_param(CLAVE_DESDE, False)
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertTrue(Param.get_param(CLAVE_DESDE), 'anotó desde cuándo')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0,
                         'una factura de antes de esto nunca le escribe a nadie')
        self.assertFalse(self.comprobantes())

    def test_una_factura_de_fecha_vieja_no_le_escribe_a_nadie(self):
        # Una importación del historial crea facturas hoy, pero con su fecha de entonces.
        self.configurar_worker()
        self.desde_ayer()
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        # Publicada, Odoo no deja cambiarle la fecha: se pone directo, como la dejaría la importación.
        self.env.cr.execute('UPDATE account_move SET invoice_date = %s WHERE id = %s',
                            [fields.Date.context_today(factura) - timedelta(days=30), factura.id])
        factura.invalidate_recordset(['invoice_date'])
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())

    def test_si_ya_se_lo_mandaron_por_el_chat_no_lo_repite(self):
        self.configurar_worker()
        self.desde_ayer()
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.conv._dcasa_escribir_como_asistente(f'Le envío el documento de su compra: Comprobante de pago '
                                                 f'{factura.name}.')
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_a_quien_pidio_no_contactar_no_se_le_escribe(self):
        self.configurar_worker()
        self.desde_ayer()
        orden = self.cotizacion(envio=False)
        factura = self.facturar_y_cobrar_a_mano(orden)
        orden.partner_id.sudo().dcasa_no_contactar = True
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())
        self.assertEqual(factura.dcasa_comprobante_wa, 'no_se_pudo')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'no lo vuelve a intentar')
        self.assertTrue(self.env['brian.herramientas'].sudo()._b_resumen_factura(factura)[
            'comprobante_por_whatsapp'].startswith('no se pudo: '), 'Brian y el MCP dicen por qué')
