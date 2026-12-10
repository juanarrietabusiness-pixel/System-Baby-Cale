"""La comisión de vendedores sin el envío (el dueño, 2026-12-10): el envío es del motorizado, no es venta.

La venta neta de la comisión, lo vendido en 90 días que sube de escalón, la venta de la tienda del freno global y las
notas de crédito se miden sin las líneas de envío (``account.move._dcasa_sin_envio_firmado``, de ``dcasa_base``). Solo
hacia adelante: lo ya acreditado no se recalcula."""
from unittest.mock import patch

from odoo import Command
from odoo.tests import tagged

from .test_vendedores import VendedoresCommon


@tagged('post_install', '-at_install')
class TestComisionSinEnvio(VendedoresCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.envio = cls.env['product.product'].create({
            'name': 'ENVÍO A DOMICILIO', 'type': 'service', 'invoice_policy': 'order', 'list_price': 4.0,
            'taxes_id': [(6, 0, cls.itbms.ids)]})

    def setUp(self):
        super().setUp()
        if 'is_delivery' not in self.env['sale.order.line']._fields:
            self.skipTest('Sin el módulo delivery no hay líneas de envío que restar.')

    def venta_con_envio(self, vendedor, producto=100.0, envio=4.0):
        """Venta de ``producto`` más ``envio`` (línea con ``is_delivery``), facturada y pagada."""
        orden = self.env['sale.order'].create({
            'partner_id': self.cliente.id, 'dcasa_vendedor_id': vendedor.id,
            'order_line': [
                Command.create({'product_id': self.producto.id, 'product_uom_qty': 1, 'price_unit': producto}),
                Command.create({'product_id': self.envio.id, 'product_uom_qty': 1, 'price_unit': envio,
                                'is_delivery': True}),
            ]})
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        self.pagar(factura)
        self.assertEqual(factura.payment_state, 'paid')
        return factura

    def directa(self, factura):
        return factura.dcasa_vend_comision_ids.filtered(lambda c: c.tipo == 'directa')

    def linea(self, move, producto):
        return move.invoice_line_ids.filtered(lambda linea: linea.product_id == producto)

    # --- La comisión ---------------------------------------------------------------------------------------

    def test_la_comision_sale_de_la_venta_sin_el_envio(self):
        factura = self.venta_con_envio(self.ana)
        self.assertEqual(factura.amount_untaxed_signed, 104.0, 'La factura sí cobra el envío')
        comision = self.directa(factura)
        self.assertEqual((comision.neto_centavos, comision.puntos, comision.resultado), (10000, 400, 'pagada'))
        self.assertEqual(self.ana.dcasa_vend_saldo, 400, '4 puntos por $1 de los $100 del producto, no de $104')

    def test_lo_vendido_en_90_dias_para_el_escalon_no_cuenta_el_envio(self):
        # El escalón empieza en $104: con el envío la primera venta lo alcanzaría; sin él se queda en $100.
        self.reglas['vendedores']['comision']['escalones'] = [
            {'desdeVentasNetasCentavos': 10400, 'puntosPorDolarNeto': 5}]
        self.assertEqual(self.directa(self.venta_con_envio(self.ana)).puntos, 400)
        reglas = self.env['dcasa.vend.reglas']._vigentes()
        self.assertEqual(self.env['dcasa.vend.comision']._ventas_netas_recientes(self.ana, reglas), 10000)
        self.assertEqual(self.directa(self.venta_con_envio(self.ana)).puntos, 400, 'Sigue en el escalón base')
        self.assertEqual(self.env['dcasa.vend.comision']._ventas_netas_recientes(self.ana, reglas), 20000)
        self.assertEqual(self.directa(self.venta_con_envio(self.ana)).puntos, 500, 'Con $200 vendidos ya sube')

    def test_una_comision_de_antes_con_el_envio_dentro_no_sube_el_escalon_y_no_se_toca(self):
        self.reglas['vendedores']['comision']['escalones'] = [
            {'desdeVentasNetasCentavos': 10400, 'puntosPorDolarNeto': 5}]
        # Así se calculaba antes del 2026-12-10: la venta con el envío dentro.
        antes = patch.object(type(self.env['account.move']), '_dcasa_sin_envio_firmado',
                             lambda moves: {move.id: move.amount_untaxed_signed for move in moves})
        with antes:
            vieja = self.directa(self.venta_con_envio(self.ana))
        self.assertEqual((vieja.neto_centavos, vieja.puntos), (10400, 416))
        reglas = self.env['dcasa.vend.reglas']._vigentes()
        self.assertEqual(self.env['dcasa.vend.comision']._ventas_netas_recientes(self.ana, reglas), 10000)
        self.assertEqual(self.directa(self.venta_con_envio(self.ana)).puntos, 400)
        # Solo hacia adelante: la comisión vieja y su asiento siguen como se pagaron.
        self.assertEqual((vieja.neto_centavos, vieja.puntos, vieja.estado), (10400, 416, 'activa'))
        self.assertEqual(self.ana.dcasa_vend_saldo, 816)

    def test_el_freno_global_mira_la_venta_de_la_tienda_sin_el_envio(self):
        Comision = self.env['dcasa.vend.comision']
        _emitido, ventas = Comision._datos_del_freno_global()
        self.venta_con_envio(self.ana)
        _emitido, ventas_despues = Comision._datos_del_freno_global()
        self.assertEqual(ventas_despues - ventas, 10000)

    # --- Las notas de crédito ------------------------------------------------------------------------------

    def test_una_nota_que_solo_devuelve_el_envio_no_quita_nada(self):
        factura = self.venta_con_envio(self.ana)
        nota = factura._reverse_moves([{'ref': 'Devuelve el envío'}])
        nota.write({'invoice_line_ids': [Command.delete(self.linea(nota, self.producto).id)]})
        nota.action_post()
        self.assertEqual(nota.amount_untaxed_signed, -4.0)
        self.assertEqual(self.directa(factura).estado, 'activa')
        self.assertEqual(self.ana.dcasa_vend_saldo, 400)
        self.assertFalse(self.env['dcasa.vend.movimiento'].search([
            ('partner_id', '=', self.ana.id), ('tipo', 'in', ('ajuste', 'reverso'))]))

    def test_una_nota_con_producto_y_envio_descuenta_solo_por_el_producto(self):
        factura = self.venta_con_envio(self.ana)                  # 400 puntos por $100
        nota = factura._reverse_moves([{'ref': 'Devolución parcial'}])
        self.linea(nota, self.producto).price_unit = 50.0         # devuelve $50 del producto y los $4 del envío
        nota.action_post()
        self.assertEqual(self.directa(factura).estado, 'activa')
        ajuste = self.env['dcasa.vend.movimiento'].search([('partner_id', '=', self.ana.id), ('tipo', '=', 'ajuste')])
        self.assertEqual(ajuste.puntos, -200, 'La mitad de lo vendido, no 54/104')
        self.assertEqual(self.ana.dcasa_vend_saldo, 200)

    def test_devolver_todo_el_producto_anula_aunque_el_envio_no_se_devuelva(self):
        factura = self.venta_con_envio(self.ana)
        nota = factura._reverse_moves([{'ref': 'Devuelve la cama'}])
        nota.write({'invoice_line_ids': [Command.delete(self.linea(nota, self.envio).id)]})
        nota.action_post()
        self.assertEqual(self.directa(factura).estado, 'anulada')
        self.assertEqual(self.ana.dcasa_vend_saldo, 0)

    def test_la_devolucion_total_con_envio_anula_la_comision(self):
        factura = self.venta_con_envio(self.ana)
        factura._reverse_moves([{'ref': 'Devolución'}], cancel=True)
        self.assertEqual(self.directa(factura).estado, 'anulada')
        self.assertEqual(self.ana.dcasa_vend_saldo, 0)


@tagged('post_install', '-at_install')
class TestDevolucionesQueSeSuman(VendedoresCommon):
    """Varias notas de crédito parciales de la misma factura nunca quitan más de lo que la comisión dio."""

    def test_dos_devoluciones_parciales_que_juntas_devuelven_todo_anulan_y_no_dejan_saldo_negativo(self):
        factura = self.factura(vendedor=self.ana)                 # 400 puntos por $100
        comision = factura.dcasa_vend_comision_ids
        for _ in range(2):
            nota = factura._reverse_moves([{'ref': 'Devolución parcial'}])
            nota.invoice_line_ids.price_unit = 60.0               # $60 y otra vez $60: $120 de $100
            nota.action_post()
        self.assertEqual(comision.estado, 'anulada')
        self.assertEqual(self.ana.dcasa_vend_saldo, 0)
        asientos = self.env['dcasa.vend.movimiento'].search([('comision_id', '=', comision.id)])
        self.assertEqual(sum(asientos.mapped('puntos')), 0)

    def test_si_ya_no_le_queda_nada_una_devolucion_parcial_no_quita_mas(self):
        factura = self.factura(vendedor=self.ana)
        comision = factura.dcasa_vend_comision_ids
        nota = factura._reverse_moves([{'ref': 'Devolución parcial'}])
        nota.invoice_line_ids.price_unit = 75.0
        nota.action_post()                                        # -300: le quedan 100
        self.assertEqual(self.ana.dcasa_vend_saldo, 100)
        comision._devolucion_parcial(nota, 7500, 10000, 'prueba')  # la misma nota otra vez: solo puede quitar 100
        self.assertEqual(self.ana.dcasa_vend_saldo, 0)
        comision._devolucion_parcial(nota, 7500, 10000, 'prueba')
        self.assertEqual(self.ana.dcasa_vend_saldo, 0, 'Nunca por debajo de lo que la comisión dio')
