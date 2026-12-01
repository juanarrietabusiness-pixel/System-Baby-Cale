"""Con «Factura automática» encendida (Ventas › Ajustes), un pedido pagado con Tilopay queda como en la caja: venta
confirmada, factura publicada y pagada con el cobro de Tilopay, la entrega solo si lleva algo que sale de la bodega, y
UN solo correo al cliente (el de D'CASA «al pagar», no además el de Odoo)."""
import os
from unittest.mock import patch

from odoo import Command
from odoo.addons.sale.models.payment_transaction import PaymentTransaction as TxDeVenta
from odoo.tests import TransactionCase, tagged

from .common import ComunTilopay, SimuladorTilopay


@tagged('post_install', '-at_install')
class TestFacturaAutomatica(ComunTilopay, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('sale.automatic_invoice', 'True')
        cls.servicio = cls.env['product.product'].create({
            'name': 'Consejo de prueba (Tilopay)', 'type': 'service', 'list_price': 1.0,
            'taxes_id': [Command.set(cls.env.company.account_sale_tax_id.ids)]})

    def pagar(self, pedido):
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(orden, pedido.amount_total)
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno'), 'aprobado')
        tx._post_process()
        return tx

    def pedido_de_servicio(self):
        return self.env['sale.order'].create({
            'partner_id': self.cliente.id, 'website_id': self.website.id,
            'order_line': [Command.create({'product_id': self.servicio.id, 'product_uom_qty': 1})]})

    def test_un_mueble_pagado_queda_facturado_pagado_y_con_su_entrega(self):
        pedido = self.pedido()
        tx = self.pagar(pedido)
        self.assertEqual(pedido.state, 'sale', 'ya no es una cotización')
        factura = pedido.invoice_ids
        self.assertEqual(len(factura), 1)
        self.assertEqual(factura.state, 'posted')
        self.assertIn(factura.payment_state, ('paid', 'in_payment'), 'pagada con el cobro de Tilopay')
        self.assertEqual(tx.payment_id.journal_id.code, 'TLP')
        self.assertEqual(len(pedido.picking_ids), 1, 'lo que sale de la bodega lleva su entrega')

    def test_un_servicio_pagado_queda_facturado_y_sin_entrega(self):
        pedido = self.pedido_de_servicio()
        self.pagar(pedido)
        self.assertEqual(pedido.state, 'sale')
        self.assertEqual(pedido.invoice_ids.state, 'posted')
        self.assertIn(pedido.invoice_ids.payment_state, ('paid', 'in_payment'))
        self.assertFalse(pedido.picking_ids, 'un servicio no pasa por la bodega')

    def test_al_cliente_le_llega_un_solo_correo_con_la_factura_pagada(self):
        if 'dcasa.correo.envio' not in self.env:
            self.skipTest('sin el módulo de correo (dcasa_correo)')
        from odoo.addons.dcasa_correo.models.correo import P_A_CLIENTES, P_AL_PAGAR
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param(P_A_CLIENTES, 'True')
        icp.set_param(P_AL_PAGAR, 'True')
        pedido = self.pedido_de_servicio()
        with patch.dict(os.environ, {'RESEND_API_KEY': 're_prueba_123', 'DCASA_ENTORNO': 'produccion'}), \
                patch.object(TxDeVenta, '_send_invoice', autospec=True) as correo_de_odoo:
            self.pagar(pedido)
        correo_de_odoo.assert_not_called()
        envios = self.env['dcasa.correo.envio'].sudo().search([('move_id', 'in', pedido.invoice_ids.ids)])
        self.assertEqual(envios.mapped('tipo'), ['factura'], 'el correo de D\'CASA «al pagar», uno solo')
