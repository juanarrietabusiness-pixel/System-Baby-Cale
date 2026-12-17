"""Un kit de temporada (producto «Combo» de Odoo) comprado en la tienda en línea y pagado en línea, con «Factura
automática» encendida como en Baby Caleb (``sale.automatic_invoice``): el camino que confirma el pago y manda el
comprobante no se rompe con las líneas del combo (punto e de la prueba de compra de kits).

El pago va con un proveedor de prueba de Odoo (código ``none``, sin red): lo que se prueba es lo que pasa DESPUÉS de
que el pago se confirma, igual para Tilopay y Yappy (``_post_process``: confirmar la venta, facturar, publicar, crear el
cobro y cruzarlo). Luego el correo «al pagar» se encola y se arma con el PDF de la factura, el mismo papel que manda el
comprobante por WhatsApp (``account.move.send._get_default_pdf_report_id``). Aquí no hay wkhtmltopdf: el «PDF» es el
HTML del mismo informe, así la plantilla corre de verdad con el combo. Productos inventados y sin ITBMS.
"""
import os
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from odoo import Command
from odoo.addons.sale.models.payment_transaction import PaymentTransaction as TxDeVenta
from odoo.tests import HttpCase, tagged

from ..models.correo import P_A_CLIENTES, P_AL_PAGAR, P_BIENVENIDA_DESDE, P_REMITENTE
from .common import CLAVE, REMITENTE_DE_PRUEBA, respuesta

CORREO = 'clienta.combo.pagado@example.com'
PRECIO_COMBO = 34.0


@tagged('post_install', '-at_install')
class TestComboPagadoEnLinea(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('sale.automatic_invoice', 'True')
        cls.website = cls.env.ref('website.default_website')
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'allow_out_of_stock_order': False, 'taxes_id': [Command.clear()], 'invoice_policy': 'order'}
        talla = cls.env['product.attribute'].create({'name': 'ZZTalla combo pagado', 'create_variant': 'always',
                                                     'value_ids': [Command.create({'name': n}) for n in ('RN', 'S')]})
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL COMBO PAGADO', 'list_price': 15.0,
                                      'attribute_line_ids': [Command.create({
                                          'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        cls.rn = cls.panal.product_variant_ids.filtered(lambda v: v.product_template_attribute_value_ids.name == 'RN')
        cls.toallitas = Plantilla.create({**base, 'name': 'ZZTOALLITAS COMBO PAGADO',
                                          'list_price': 20.0}).product_variant_id
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        for variante in cls.panal.product_variant_ids | cls.toallitas:
            cls.env['stock.quant'].with_context(inventory_mode=True).create({
                'product_id': variante.id, 'location_id': ubicacion.id, 'inventory_quantity': 10})._apply_inventory()
        grupos = cls.env['product.combo'].create([
            {'name': 'Pañal', 'combo_item_ids': [Command.create({'product_id': v.id})
                                                 for v in cls.panal.product_variant_ids]},
            {'name': 'Toallitas', 'combo_item_ids': [Command.create({'product_id': cls.toallitas.id})]}])
        cls.combo = Plantilla.create({
            'name': 'ZZKIT DE TEMPORADA PAGADO', 'type': 'combo', 'sale_ok': True, 'is_published': True,
            'list_price': PRECIO_COMBO, 'taxes_id': [Command.clear()], 'combo_ids': [Command.set(grupos.ids)]})
        cls.item = {item.product_id: item for item in grupos.combo_item_ids}
        cls.usuario = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Clienta Prueba Combo Pagado', 'login': CORREO, 'email': CORREO, 'password': CORREO,
            'group_ids': [Command.set([cls.env.ref('base.group_portal').id])]})
        cls.cliente = cls.usuario.partner_id
        cls.cliente.write({'phone': '+507 6000-0392', 'street': 'Calle de prueba 5', 'city': 'Panamá',
                           'country_id': cls.env.ref('base.pa').id})
        cls.proveedor = cls._proveedor_de_prueba()

    @classmethod
    def _proveedor_de_prueba(cls):
        """Un proveedor de pago de Odoo sin red (código ``none``) con su forma de pago en el diario del banco, como lo
        arman las pruebas de Odoo (``AccountTestInvoicingCommon._create_dummy_payment_method_for_provider``)."""
        metodo = cls.env.ref('payment.payment_method_unknown').with_context(active_test=False)
        proveedor = cls.env['payment.provider'].create({
            'name': 'Proveedor de prueba (combo)', 'code': 'none', 'state': 'test', 'is_published': True,
            'payment_method_ids': [Command.set(metodo.ids)],
            'available_currency_ids': [Command.set(cls.env.company.currency_id.ids)]})
        metodo.active = True  # primero el proveedor encendido; si no, Odoo no deja encender la forma de pago
        Metodo = cls.env.registry['account.payment.method']
        original = Metodo._get_payment_method_information

        def informacion(self, *args, **kwargs):
            return {**original(self, *args, **kwargs), 'none': {'mode': 'electronic', 'type': ('bank',)}}

        banco = cls.env['account.journal'].search(
            [('company_id', '=', cls.env.company.id), ('type', '=', 'bank')], limit=1)
        with patch.object(Metodo, '_get_payment_method_information', informacion):
            cls.env['account.payment.method'].sudo().create({'name': 'Prueba', 'code': 'none',
                                                             'payment_type': 'inbound'})
            proveedor.journal_id = banco
        return proveedor

    def setUp(self):
        super().setUp()
        entorno = patch.dict(os.environ, {'DCASA_ENTORNO': 'produccion', 'DCASA_PIN_PEPPER': 'pimienta-de-prueba',
                                          'RESEND_API_KEY': CLAVE})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.post = MagicMock(side_effect=AssertionError('requests.post no debe llamarse aquí'))
        parche = patch('requests.post', self.post)
        parche.start()
        self.addCleanup(parche.stop)
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param(P_A_CLIENTES, 'True')
        icp.set_param(P_AL_PAGAR, 'True')
        icp.set_param(P_REMITENTE, REMITENTE_DE_PRUEBA)
        icp.set_param(P_BIENVENIDA_DESDE, '2020-01-01 00:00:00')

    def comprar_combo(self, cantidad):
        """Como la clienta en la tienda: el combo con la talla RN y las toallitas, por la ruta de verdad."""
        self.authenticate(CORREO, CORREO)
        pieza = {'quantity': cantidad, 'parent_product_template_id': self.combo.id,
                 'product_custom_attribute_values': [], 'no_variant_attribute_value_ids': []}
        respuesta_carrito = self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': self.combo.id, 'product_id': self.combo.product_variant_id.id,
            'quantity': cantidad, 'linked_products': [
                {**pieza, 'product_id': self.rn.id, 'product_template_id': self.panal.id,
                 'combo_item_id': self.item[self.rn].id},
                {**pieza, 'product_id': self.toallitas.id, 'product_template_id': self.toallitas.product_tmpl_id.id,
                 'combo_item_id': self.item[self.toallitas].id}]})
        self.assertEqual(respuesta_carrito['quantity'], cantidad)
        orden = self.env['sale.order'].search(
            [('partner_id', '=', self.cliente.id), ('website_id', '=', self.website.id), ('state', '=', 'draft')],
            order='id desc', limit=1)
        self.assertAlmostEqual(orden.amount_total, cantidad * PRECIO_COMBO)
        return orden

    def pagar_en_linea(self, orden):
        """El pago confirmado del proveedor y lo que corre después (``_post_process``)."""
        tx = self.env['payment.transaction'].sudo().create({
            'provider_id': self.proveedor.id, 'payment_method_id': self.proveedor.payment_method_ids.id,
            'amount': orden.amount_total, 'currency_id': orden.currency_id.id, 'partner_id': orden.partner_id.id,
            'reference': f'COMBO-WEB-{orden.id}', 'operation': 'online_redirect',
            'sale_order_ids': [Command.set(orden.ids)]})
        tx._set_done()
        with patch.object(TxDeVenta, '_send_invoice', autospec=True) as correo_de_odoo:
            tx._post_process()
        correo_de_odoo.assert_not_called()   # con la clave de Resend manda el de «al pagar», no el de Odoo
        return tx

    @contextmanager
    def pdf_como_html(self):
        """Sin wkhtmltopdf: el «PDF» es el HTML del mismo informe (la plantilla corre igual). Guarda lo que se armó."""
        Informe = type(self.env['ir.actions.report'])
        armados = []

        def html(informe, report_ref, res_ids=None, data=None):
            contenido = informe._render_qweb_html(report_ref, res_ids, data=data)[0]
            armados.append(contenido.decode())
            return b'%PDF-1.4 ' + contenido, 'pdf'

        with patch.object(Informe, '_render_qweb_pdf', html):
            yield armados

    def test_e_pagado_en_linea_se_factura_se_cobra_y_sale_el_comprobante(self):
        orden = self.comprar_combo(2)
        tx = self.pagar_en_linea(orden)
        self.assertEqual(orden.state, 'sale')
        factura = orden.invoice_ids
        self.assertEqual(len(factura), 1)
        self.assertEqual(factura.state, 'posted')
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertTrue(tx.payment_id, 'el cobro del proveedor quedó registrado')
        self.assertAlmostEqual(factura.amount_total, 2 * PRECIO_COMBO)
        productos = factura.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product')
        self.assertEqual(productos.product_id, self.rn | self.toallitas)
        self.assertTrue(all(ln.price_subtotal > 0 for ln in productos), 'ninguna línea negativa ni en cero')
        self.assertEqual(len(factura.invoice_line_ids.filtered(lambda ln: ln.display_type == 'line_section')), 1)
        # La entrega: las piezas, no el combo.
        self.assertEqual(orden.picking_ids.move_ids.product_id, self.rn | self.toallitas)

        # El correo «al pagar» quedó en la cola y se arma con el PDF de la factura (con el combo y sus piezas).
        envios = self.env['dcasa.correo.envio'].sudo().search([('move_id', '=', factura.id)])
        self.assertEqual(envios.mapped('tipo'), ['factura'])
        self.post.side_effect = None
        self.post.return_value = respuesta()
        with self.pdf_como_html() as armados:
            self.env['dcasa.correo.envio'].sudo()._procesar()
        self.assertEqual(envios.estado, 'enviado', envios.motivo)
        (papel,) = armados
        # El comprobante escribe las piezas en tipo título («Zzpañal Combo Pagado (RN)»): se compara sin mayúsculas.
        # Cada pieza con su parte del combo (15 × 34 / 35 = 14.57 y 20 × 34 / 35 = 19.43, por 2) y el total.
        for texto in ('ZZKIT DE TEMPORADA PAGADO x 2', 'ZZPAÑAL COMBO PAGADO (RN)', 'ZZTOALLITAS COMBO PAGADO',
                      '29.14', '38.86', '68.00'):
            self.assertIn(texto.lower(), papel.lower())
        adjuntos = self.env['mail.mail'].sudo().search(
            [('model', '=', 'account.move'), ('res_id', '=', factura.id)]).attachment_ids
        self.assertTrue(adjuntos.filtered(lambda a: a.name.endswith('.pdf')), 'el comprobante va adjunto')
