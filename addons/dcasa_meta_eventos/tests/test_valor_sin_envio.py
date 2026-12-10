"""El valor que va a Meta no lleva el envío (el dueño, 2026-12-10: el envío es del motorizado, no es venta).

Ni el Purchase de la factura pagada (``custom_data.value`` y la columna «Valor» de la cola) ni los eventos del pedido
que dibuja el checkout (InitiateCheckout, AddPaymentInfo). Envío = líneas de la venta con ``is_delivery`` (módulo
``delivery``); un envío gratis por promoción (la misma línea en negativo) no baja el valor de los productos.
"""
import json

from odoo import Command, fields
from odoo.tests import tagged

from .common import MetaCase


@tagged('post_install', '-at_install')
class TestValorSinEnvio(MetaCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.envio = cls.env['product.product'].create({
            'name': 'ENVÍO META PRUEBA', 'type': 'service', 'list_price': 4.0, 'taxes_id': [Command.clear()]})

    def setUp(self):
        super().setUp()
        if 'is_delivery' not in self.env['sale.order.line']._fields:
            self.skipTest('Sin el módulo «delivery» no hay líneas de envío que restar')

    def pedido(self, lineas, web=False, confirmar=True, **valores):
        """Un pedido con ``(producto, precio, es_envio)``; sin sitio web es una venta de la tienda (WhatsApp)."""
        pedido = self.env['sale.order'].create(dict({
            'partner_id': self.cliente.id, 'website_id': self.website.id if web else False,
            'order_line': [Command.create({'product_id': producto.id, 'product_uom_qty': 1, 'price_unit': precio,
                                           'is_delivery': es_envio, 'tax_ids': [Command.clear()]})
                           for producto, precio, es_envio in lineas]}, **valores))
        if confirmar:
            pedido.action_confirm()
        return pedido

    def compra(self, factura):
        fila = self.fila(factura)
        self.assertEqual(fila.estado, 'pendiente')
        return fila, json.loads(fila.datos)['custom_data']

    # ------------------------------------------------------------------
    # El Purchase de la factura pagada
    # ------------------------------------------------------------------

    def test_venta_de_100_con_envio_de_4_reporta_100(self):
        self.encender()
        self.aceptar()
        factura = self.facturar(self.pedido([(self.mueble, 100.0, False), (self.envio, 4.0, True)]))
        self.assertEqual(factura.amount_untaxed, 104.0, 'La factura cobra el envío')
        self.pagar(factura)
        fila, compra = self.compra(factura)
        self.assertEqual(compra['value'], 100.0, 'El envío es del motorizado: no es venta')
        self.assertEqual(fila.valor, 100.0, 'La cola muestra lo mismo que viaja a Meta')
        self.assertEqual(compra['content_ids'], [str(self.mueble.id)])
        self.assertEqual(compra['currency'], factura.currency_id.name)

    def test_envio_gratis_por_promocion_no_baja_el_valor_de_los_productos(self):
        self.encender()
        self.aceptar()
        casos = {
            'envío y su promoción': [(self.mueble, 100.0, False), (self.envio, 4.0, True), (self.envio, -4.0, True)],
            'solo la promoción': [(self.mueble, 100.0, False), (self.envio, -4.0, True)],
        }
        for caso, lineas in casos.items():
            with self.subTest(caso=caso):
                pedido = self.pedido(lineas)
                self.assertEqual(pedido._dcasa_meta_datos_pagina('AddPaymentInfo')['datos']['value'], 100.0)
                factura = self.facturar(pedido)
                self.pagar(factura)
                fila, compra = self.compra(factura)
                self.assertEqual((compra['value'], fila.valor), (100.0, 100.0))

    def test_factura_de_solo_envio_no_manda_compra(self):
        self.encender()
        self.aceptar()
        factura = self.pedido([(self.mueble, 100.0, False), (self.envio, 4.0, True)])._create_invoices()
        factura.invoice_line_ids.filtered(lambda linea: linea.product_id == self.mueble).unlink()
        factura.action_post()
        self.assertEqual(factura.amount_untaxed, 4.0)
        self.assertEqual(factura._dcasa_meta_valor(), 0.0)
        self.pagar(factura)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertFalse(self.fila(factura), 'Solo el envío: no hay venta que reportar (como una de monto cero)')

    def test_factura_en_otra_moneda_resta_el_envio_en_su_moneda(self):
        """El envío del ayudante compartido viene en la moneda de la compañía: se pasa con la tasa de la factura."""
        compania = self.company.currency_id
        moneda = self.env.ref('base.EUR') if compania != self.env.ref('base.EUR') else self.env.ref('base.USD')
        moneda.active = True
        self.env['res.currency.rate'].search([('currency_id', 'in', (compania | moneda).ids)]).unlink()
        self.env['res.currency.rate'].create({
            'name': '2020-01-01', 'rate': 2.0, 'currency_id': moneda.id, 'company_id': self.company.id})
        tarifa = self.env['product.pricelist'].create({'name': 'Tarifa en otra moneda', 'currency_id': moneda.id})
        pedido = self.pedido([(self.mueble, 100.0, False), (self.envio, 4.0, True)], pricelist_id=tarifa.id)
        factura = pedido._create_invoices()
        factura.invoice_date = fields.Date.today()
        factura.action_post()
        self.assertEqual(factura.currency_id, moneda)
        self.assertEqual((factura.amount_untaxed, factura.amount_untaxed_signed), (104.0, 52.0))
        self.assertEqual(factura._dcasa_meta_valor(), 100.0, 'Sin convertir saldría 102')
        datos = factura._dcasa_meta_custom_data()
        self.assertEqual((datos['value'], datos['currency']), (100.0, moneda.name))

    # ------------------------------------------------------------------
    # Lo que el píxel manda desde el pedido (checkout y confirmación)
    # ------------------------------------------------------------------

    def test_el_evento_del_pedido_tambien_va_sin_envio(self):
        pedido = self.pedido([(self.mueble, 100.0, False), (self.envio, 4.0, True)], web=True, confirmar=False)
        self.assertEqual(pedido.amount_untaxed, 104.0)
        for evento in ('InitiateCheckout', 'AddPaymentInfo'):
            with self.subTest(evento=evento):
                datos = pedido._dcasa_meta_datos_pagina(evento)['datos']
                self.assertEqual(datos['value'], 100.0, 'Igual que el Purchase de la factura')
                self.assertEqual(datos['content_ids'], [str(self.mueble.id)])
