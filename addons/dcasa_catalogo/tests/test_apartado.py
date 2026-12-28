"""Lo apartado para una clienta no se le vende a otra (``models/apartados.py``)."""
from odoo.addons.dcasa_catalogo.models.apartados import CLAVE_YA_PAGADA, YA_PAGADA
from odoo.addons.dcasa_socios.tests.common import SociosCommon
from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestLoApartadoNoSeVende(SociosCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.almacen = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.panal = cls.con_existencias('PAÑAL DE PRUEBA TALLA M', 10)
        cls.vendedora = new_test_user(cls.env, login='apartado_vendedora', groups='sales_team.group_sale_salesman')

    @classmethod
    def con_existencias(cls, nombre, cantidad):
        producto = cls.env['product.product'].create({
            'name': nombre, 'type': 'consu', 'is_storable': True, 'list_price': 20.0})
        if cantidad:
            cls.env['stock.quant'].with_context(inventory_mode=True).create({
                'product_id': producto.id, 'location_id': cls.almacen.lot_stock_id.id,
                'inventory_quantity': cantidad})._apply_inventory()
        return producto

    def pedido(self, *cantidades, producto=None, usuario=None, unidad=None):
        valores = {'product_id': (producto or self.panal).id}
        if unidad:
            valores['product_uom_id'] = unidad.id
        return self.env['sale.order'].with_user(usuario or self.env.user).create({
            'partner_id': self.cliente.id,
            'order_line': [(0, 0, {**valores, 'product_uom_qty': cantidad}) for cantidad in cantidades]})

    def test_solo_se_vende_lo_libre(self):
        self.pedido(7).action_confirm()
        de_mas = self.pedido(4)
        with self.assertRaisesRegex(UserError, r'lleva: 4. Libres: 3. Apartadas para otros: 7'):
            de_mas.action_confirm()
        self.assertEqual(de_mas.state, 'draft')
        self.pedido(3).action_confirm()
        with self.assertRaisesRegex(UserError, 'Libres: 0'):
            self.pedido(1).action_confirm()

    def test_la_vendedora_tambien_queda_frenada_y_puede_confirmar_lo_libre(self):
        self.pedido(7).action_confirm()
        with self.assertRaisesRegex(UserError, 'ya está apartada para otros pedidos'):
            self.pedido(4, usuario=self.vendedora).action_confirm()
        libre = self.pedido(3, usuario=self.vendedora)
        libre.action_confirm()
        self.assertEqual(libre.state, 'sale')

    def test_sin_nada_apartado_todo_sigue_igual(self):
        agotado = self.con_existencias('SIN EXISTENCIAS', 0)
        for orden in (self.pedido(12), self.pedido(2, producto=agotado), self.pedido(1, producto=self.producto)):
            orden.action_confirm()
            self.assertEqual(orden.state, 'sale')

    def test_suma_las_lineas_y_los_pedidos_que_se_confirman_juntos(self):
        self.pedido(6).action_confirm()
        with self.assertRaisesRegex(UserError, 'lleva: 5'):
            self.pedido(2, 3).action_confirm()
        with self.assertRaisesRegex(UserError, 'lleva: 5'):
            (self.pedido(2) | self.pedido(3)).action_confirm()
        self.pedido(2, 2).action_confirm()

    def test_cuenta_en_la_unidad_del_producto(self):
        self.pedido(1).action_confirm()
        with self.assertRaisesRegex(UserError, 'lleva: 12. Libres: 9'):
            self.pedido(1, unidad=self.env.ref('uom.product_uom_dozen')).action_confirm()

    def test_al_cancelar_vuelve_a_quedar_libre(self):
        primera = self.pedido(10)
        primera.action_confirm()
        primera._action_cancel()
        segunda = self.pedido(10)
        segunda.action_confirm()
        self.assertEqual(segunda.state, 'sale')

    def test_lo_de_otro_almacen_no_estorba(self):
        self.pedido(10).action_confirm()
        otro = self.env['stock.warehouse'].create({'name': 'Otro', 'code': 'OTR', 'company_id': self.company.id})
        orden = self.pedido(2)
        orden.warehouse_id = otro
        orden.action_confirm()
        self.assertEqual(orden.state, 'sale')

    def test_un_pago_nunca_se_frena(self):
        self.pedido(10).action_confirm()
        pagada = self.pedido(1)
        with self.assertRaises(UserError):
            # Lo que llega por RPC es un ``True``, no la marca del servidor.
            pagada.with_context(**{CLAVE_YA_PAGADA: True}).action_confirm()
        pagada.with_context(**{CLAVE_YA_PAGADA: YA_PAGADA}).action_confirm()
        self.assertEqual(pagada.state, 'sale')
        en_linea = self.pedido(1, usuario=self.vendedora)
        proveedor = self.env['payment.provider'].search([], limit=1)
        pago = self.env['payment.transaction'].create({
            'provider_id': proveedor.id, 'payment_method_id': self.env['payment.method'].search([], limit=1).id,
            'reference': 'PRUEBA-APARTADO', 'amount': en_linea.amount_total, 'currency_id': en_linea.currency_id.id,
            'partner_id': self.cliente.id, 'sale_order_ids': [(6, 0, en_linea.ids)], 'state': 'cancel'})
        with self.assertRaises(UserError):
            en_linea.action_confirm()
        pago.state = 'done'
        en_linea.action_confirm()
        self.assertEqual(en_linea.state, 'sale')

    def test_la_pagada_que_se_confirma_junto_con_otra_cuenta_como_apartada(self):
        self.pedido(8).action_confirm()
        pagada, sin_pagar = self.pedido(2), self.pedido(2)
        self.env['payment.transaction'].create({
            'provider_id': self.env['payment.provider'].search([], limit=1).id,
            'payment_method_id': self.env['payment.method'].search([], limit=1).id,
            'reference': 'PRUEBA-JUNTAS', 'amount': pagada.amount_total, 'currency_id': pagada.currency_id.id,
            'partner_id': self.cliente.id, 'sale_order_ids': [(6, 0, pagada.ids)], 'state': 'done'})
        with self.assertRaisesRegex(UserError, 'lleva: 2. Libres: 0. Apartadas para otros: 10'):
            (pagada | sin_pagar).action_confirm()
        pagada.action_confirm()
        self.assertEqual((pagada.state, sin_pagar.state), ('sale', 'draft'))

    def test_a_la_clienta_no_se_le_dice_el_numero(self):
        self.pedido(7).action_confirm()
        clienta = new_test_user(self.env, login='apartado_portal', groups='base.group_portal')
        orden = self.pedido(4)
        with self.assertRaises(UserError) as error:
            orden.with_user(clienta)._dcasa_exigir_libre()
        self.assertIn('WhatsApp', str(error.exception))
        self.assertNotRegex(str(error.exception), r'\b[347]\b')

    def test_al_cotizar_avisa_sin_bloquear(self):
        self.pedido(7).action_confirm()
        orden = self.pedido(4)
        aviso = orden.order_line._onchange_dcasa_apartado()['warning']
        self.assertEqual(aviso['type'], 'notification')
        self.assertIn('Libres: 3', aviso['message'])
        orden.order_line.product_uom_qty = 3
        self.assertFalse(orden.order_line._onchange_dcasa_apartado())
        with self.assertLogs('odoo.tests.form.onchange', 'WARNING'), Form(self.env['sale.order']) as form:
            form.partner_id = self.cliente
            with form.order_line.new() as linea:
                linea.product_id = self.panal
                linea.product_uom_qty = 4
        self.assertEqual(form.record.order_line.product_uom_qty, 4)

    def test_al_subir_la_cantidad_de_una_venta_confirmada_avisa(self):
        mia = self.pedido(3)
        mia.action_confirm()
        with Form(mia) as form, form.order_line.edit(0) as linea:
            linea.product_uom_qty = 6      # sin nada de otros: no avisa
        self.pedido(3).action_confirm()    # quedan 1 libre, 6 míos y 3 de otra
        linea = mia.order_line.new(origin=mia.order_line)
        linea.product_uom_qty = 7
        self.assertFalse(linea._onchange_dcasa_apartado(), 'lo que se agrega está libre')
        linea.product_uom_qty = 8
        aviso = linea._onchange_dcasa_apartado()['warning']['message']
        self.assertIn('lleva: 8. Libres: 1. Apartadas para otros: 3', aviso)
        self.assertIn('ya está confirmada', aviso)
