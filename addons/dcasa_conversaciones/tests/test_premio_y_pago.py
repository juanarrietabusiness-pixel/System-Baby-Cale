"""«Cobrar premio» no baja el total de una venta que se está pagando (2026-12-27; lo avisó una tienda hermana).

Hoy no se puede pedir ningún premio (las cifras de ``puntos.json`` están PENDIENTES): aquí se usan cifras inventadas."""
from odoo import Command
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
