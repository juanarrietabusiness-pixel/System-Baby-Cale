"""«Cobrar premio» no baja el total de una venta que se está pagando (2026-12-27; lo avisó una tienda hermana).

Hoy no se puede pedir ningún premio (las cifras de ``puntos.json`` están PENDIENTES): aquí se usan cifras inventadas."""
from datetime import timedelta

from odoo import Command, fields
from odoo.addons.dcasa_socios.tests.common import SociosCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestPremioConUnPagoEnMarcha(SociosCommon):

    def setUp(self):
        super().setUp()
        self.env['dcasa.movimiento']._asentar(self.padrino, 'ajuste', 1500, 'test', motivo='Saldo de prueba')
        self.canje = self.env['dcasa.canje']._pedir(self.padrino, self.premios[10])
        self.orden = self.env['sale.order'].create({
            'partner_id': self.padrino.id,
            'order_line': [Command.create({'product_id': self.producto.id, 'product_uom_qty': 1, 'price_unit': 100})]})
        self.total = self.orden.amount_total

    def cobrar_premio(self):
        self.env['dcasa.cobrar.premio.wizard'].create(
            {'order_id': self.orden.id, 'codigo': self.canje.codigo}).action_confirmar()

    def pago(self, estado):
        return self.env['payment.transaction'].sudo().create({
            'provider_id': self.env.ref('payment.payment_provider_transfer').id,
            'payment_method_id': self.env.ref('payment.payment_method_unknown').id,
            'reference': f'{self.orden.name}-premio', 'currency_id': self.orden.currency_id.id,
            'amount': self.total, 'partner_id': self.padrino.id, 'operation': 'online_direct', 'state': estado,
            'sale_order_ids': [Command.set(self.orden.ids)]})

    def no_se_puede(self, razon):
        with self.assertRaisesRegex(UserError, razon):
            self.cobrar_premio()
        self.assertEqual(self.orden.amount_total, self.total)
        self.assertEqual(self.canje.estado, 'solicitado', 'el código sigue valiendo')

    def test_con_un_pago_en_linea_abierto(self):
        self.pago('pending')
        self.no_se_puede('pago en línea')

    def test_con_el_pago_ya_hecho(self):
        self.pago('done')
        self.no_se_puede('ya está pagada')

    def test_con_un_comprobante_por_validar(self):
        conversacion = self.env['dcasa.conversacion'].sudo().create({
            'canal': 'whatsapp_qr', 'id_externo': '50760000001', 'partner_id': self.padrino.id})
        self.env['dcasa.pago.validacion'].sudo().create({
            'conversacion_id': conversacion.id, 'partner_id': self.padrino.id, 'orden_id': self.orden.id})
        self.no_se_puede('comprobante')

    def test_con_el_pago_cancelado_o_sin_pago_se_cobra_como_siempre(self):
        self.pago('cancel')
        self.cobrar_premio()
        self.assertAlmostEqual(self.orden.amount_total, self.total - 10.0)

    def test_el_codigo_no_vence_mientras_se_paga(self):
        self.cobrar_premio()
        self.total = self.orden.amount_total
        pago = self.pago('pending')
        self.canje.sudo().expira_en = fields.Datetime.now() - timedelta(hours=1)
        self.env['dcasa.canje']._cron_programa()
        self.assertEqual(self.canje.estado, 'solicitado')
        self.assertEqual(self.orden.amount_total, self.total)
        for cancelar in (self.canje.action_cancelar, self.canje._cancelar_por_socio):
            with self.assertRaisesRegex(UserError, 'pago en línea'):
                cancelar()
        pago.state = 'cancel'
        self.env['dcasa.canje']._cron_programa()
        self.assertEqual(self.canje.estado, 'vencido', 'si el pago se cae, vence en la pasada siguiente')

    def test_pagada_con_el_plazo_vencido_se_confirma_y_se_entrega(self):
        self.cobrar_premio()
        self.pago('done')
        self.canje.sudo().expira_en = fields.Datetime.now() - timedelta(hours=1)
        self.env['dcasa.canje']._cron_programa()
        self.orden.action_confirm()
        self.assertEqual(self.canje.estado, 'entregado')

    def test_cancelar_el_pedido_devuelve_los_puntos_aunque_haya_un_pago(self):
        self.cobrar_premio()
        self.pago('pending')
        self.orden._action_cancel()
        self.assertEqual(self.canje.estado, 'cancelado')
        self.assertEqual(self.padrino.dcasa_saldo, 1500)

    def test_no_se_abre_un_cobro_con_el_premio_ya_vencido(self):
        self.cobrar_premio()
        self.canje._cerrar('vencido', 'Venció', 'sistema')
        with self.assertRaisesRegex(UserError, 'ya no vale'):
            self.pago('draft')

    def test_el_carrito_no_cambia_ni_reserva_puntos_mientras_se_paga(self):
        self.orden.website_id = self.env['website'].search([], limit=1)
        self.pago('pending')
        saldo = self.padrino.dcasa_saldo
        with self.assertRaisesRegex(UserError, 'pago en línea'):
            self.orden._dcasa_usar_puntos_web(premio=self.premios[10])
        self.assertEqual(self.padrino.dcasa_saldo, saldo)
        self.assertEqual(self.orden.amount_total, self.total)

    def test_mirar_el_carrito_no_quita_el_premio_que_se_esta_pagando(self):
        self.cobrar_premio()
        self.orden.website_id = self.env['website'].search([], limit=1)
        self.total = self.orden.amount_total
        self.pago('pending')
        self.canje.sudo().estado = 'vencido'
        self.assertIsNone(self.orden._dcasa_limpiar_premios_web())
        self.assertEqual(self.orden.amount_total, self.total)

    def test_en_el_mostrador_no_se_quita_la_linea_mientras_se_paga(self):
        self.cobrar_premio()
        self.total = self.orden.amount_total
        pago = self.pago('pending')
        linea = self.orden._dcasa_lineas_premio()
        with self.assertRaisesRegex(UserError, 'pago en línea'):
            linea.unlink()
        with self.assertRaisesRegex(UserError, 'pago en línea'):
            self.orden.write({'order_line': [Command.delete(linea.id)]})
        self.assertEqual(self.orden.amount_total, self.total)
        pago.state = 'cancel'
        linea.unlink()
        self.assertEqual(self.canje.estado, 'solicitado', 'el código vale para otra venta')

    def test_un_premio_ya_vencido_se_puede_quitar_aunque_haya_un_pago(self):
        self.cobrar_premio()
        self.pago('done')
        self.canje.sudo().estado = 'vencido'
        self.orden._dcasa_lineas_premio().unlink()
        self.assertEqual(self.orden.amount_total, self.total)
