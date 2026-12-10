"""El botón «📊 Ventas de hoy» de Telegram dice las ventas sin el envío y el envío aparte (el dueño, 2026-12-10: «que
estas ventas no se vean infladas por lo que se paga en deliveries»).

Una silla de $50 + ITBMS y su envío de $4 + ITBMS (todo inventado), facturada hoy y pagada completa: Gerencia lee
«Vendido: … $50.00», el envío del motorizado aparte ($4.00) y que lo cobrado incluye $4.28 de envíos; la vendedora, su
«Vendido hoy» de $50.00 con el envío aparte."""
from odoo import Command
from odoo.tests import tagged

from .test_pago_validacion import PagoCase
from .test_telegram_menu import ETIQUETA, _updates


@tagged('post_install', '-at_install')
class TestTelegramVentasSinEnvio(PagoCase):

    def setUp(self):
        super().setUp()
        self.Enlace.create({'user_id': self.gerencia.id, 'chat_id': '5551003'})

    def escribir(self, texto, chat_id):
        """Un toque en un botón del menú (su texto) desde un chat vinculado; lo que se le contestó a ese chat."""
        self.enviar.reset_mock()
        self.Enlace._procesar_update({'update_id': next(_updates), 'message': {
            'message_id': next(_updates), 'chat': {'id': int(chat_id), 'type': 'private'},
            'from': {'id': int(chat_id)}, 'text': texto}})
        return [c.args[1] for c in self.enviar.call_args_list if str(c.args[0]) == chat_id]

    def vender_con_envio(self):
        itbms = self.env['account.tax'].create({
            'name': 'ITBMS toque envío 7%', 'amount': 7.0, 'amount_type': 'percent', 'type_tax_use': 'sale',
            'company_id': self.env.company.id})
        silla = self.env['product.product'].create({
            'name': 'ZZ SILLA TOQUE ENVIO', 'list_price': 50.0, 'standard_price': 30.0,
            'taxes_id': [Command.set(itbms.ids)]})
        envio = self.env['product.product'].create({
            'name': 'ZZ ENVIO TOQUE', 'type': 'service', 'list_price': 4.0, 'taxes_id': [Command.set(itbms.ids)]})
        clienta = self.env['res.partner'].create({'name': 'Clienta toque envío'})
        orden = self.env['sale.order'].create({
            'partner_id': clienta.id, 'user_id': self.vendedora.id,
            'order_line': [Command.create({'product_id': silla.id, 'product_uom_qty': 1}),
                           Command.create({'product_id': envio.id, 'product_uom_qty': 1, 'price_unit': 4.0,
                                           'is_delivery': True})]})
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.invoice_date = self.env['dcasa.tablero']._ahora_en_panama().date()
        factura.action_post()
        self.assertEqual((factura.amount_untaxed, factura.amount_total), (54.0, 57.78))
        banco = self.env['account.journal'].create({'name': 'Banco toque envío', 'type': 'bank', 'code': 'BTEN'})
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=factura.ids).create({
            'payment_date': factura.invoice_date, 'journal_id': banco.id})._create_payments()
        return factura

    def test_ventas_de_hoy_sin_el_envio_y_el_envio_aparte(self):
        self.vender_con_envio()
        (gerencia,) = self.escribir(ETIQUETA['ventas'], chat_id='5551003')
        self.assertIn('Vendido: 1 venta · $50.00 sin ITBMS ($53.50 con ITBMS)', gerencia)
        self.assertIn('Envíos (del motorizado): $4.00 sin ITBMS, aparte (no es venta)', gerencia)
        self.assertIn('(total $57.78, incluye $4.28 de envíos)', gerencia)
        (vendedora,) = self.escribir(ETIQUETA['ventas'], chat_id='5551002')
        self.assertIn('• Vendido hoy: $50.00', vendedora)
        self.assertIn('· envío aparte $4.00', vendedora)
