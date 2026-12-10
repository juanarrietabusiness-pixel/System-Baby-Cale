"""Brian dice las ventas sin el envío y el envío aparte, como el Inicio (el dueño, 2026-12-10: «que estas ventas no se
vean infladas por lo que se paga en deliveries»).

Una silla de $50 + ITBMS y su envío de $4 + ITBMS (todo inventado), facturada hoy y pagada completa: en
``reporte_del_dia``, ``resumen_ventas``, ``ventas_por_dia`` y ``comparar_ventas`` la venta es $50 y el envío $4, aparte.
Lo cobrado sigue siendo todo el dinero que entró y dice cuánto fue envío ($4.28, con su ITBMS)."""
from odoo import Command
from odoo.tests import tagged

from .test_resumen_ventas import ResumenVentasCommon


def pesos(texto):
    """«$1,234.50» → 1234.5 (las cifras de Brian vienen escritas)."""
    return float(str(texto or '$0').replace('$', '').replace(',', ''))


@tagged('post_install', '-at_install')
class TestEnvioAparteEnBrian(ResumenVentasCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.itbms = cls.env['account.tax'].create({
            'name': 'ITBMS envío aparte 7%', 'amount': 7.0, 'amount_type': 'percent', 'type_tax_use': 'sale',
            'company_id': cls.env.company.id})
        cls.silla = cls.env['product.product'].create({
            'name': 'Zzsilla envio aparte', 'list_price': 50.0, 'standard_price': 30.0,
            'taxes_id': [Command.set(cls.itbms.ids)]})
        cls.envio = cls.env['product.product'].create({
            'name': 'Zzenvio aparte', 'type': 'service', 'list_price': 4.0, 'taxes_id': [Command.set(cls.itbms.ids)]})
        cls.hoy = cls.env['dcasa.tablero']._ahora_en_panama().date()

    def brian(self, usuario, herramienta, **argumentos):
        respuesta = self.env['brian.herramientas'].with_user(usuario).ejecutar(herramienta, argumentos)
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def vender_con_envio(self):
        """La silla y su envío, de Ana, facturados hoy (día de Panamá) y pagados completos."""
        orden = self.env['sale.order'].create({
            'partner_id': self.cliente.id, 'user_id': self.ana.id,
            'order_line': [Command.create({'product_id': self.silla.id, 'product_uom_qty': 1}),
                           Command.create({'product_id': self.envio.id, 'product_uom_qty': 1, 'price_unit': 4.0,
                                           'is_delivery': True})]})
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.invoice_date = self.hoy
        factura.action_post()
        self.assertEqual((factura.amount_untaxed, factura.amount_total), (54.0, 57.78))
        return self.pagar(orden)

    def test_reporte_del_dia(self):
        antes = self.brian(self.gerente, 'reporte_del_dia')
        self.vender_con_envio()
        despues = self.brian(self.gerente, 'reporte_del_dia')
        hoy_antes, hoy = antes['ventas_de_hoy'], despues['ventas_de_hoy']
        self.assertAlmostEqual(pesos(hoy['ventas_sin_itbms']) - pesos(hoy_antes['ventas_sin_itbms']), 50.0)
        self.assertAlmostEqual(pesos(hoy['total_con_itbms']) - pesos(hoy_antes['total_con_itbms']), 53.5)
        self.assertAlmostEqual(pesos(hoy['envios_sin_itbms']) - pesos(hoy_antes.get('envios_sin_itbms')), 4.0)
        self.assertIn('motorizado', hoy['nota_envios'])
        # Lo cobrado es todo lo que entró (57.78) y dice cuánto fue envío, con su ITBMS.
        self.assertAlmostEqual(pesos(despues['total_cobrado_con_itbms']) - pesos(antes.get('total_cobrado_con_itbms')),
                               57.78)
        self.assertAlmostEqual(pesos(despues['envios_en_lo_cobrado_con_itbms'])
                               - pesos(antes.get('envios_en_lo_cobrado_con_itbms')), 4.28)
        # La vendedora: su «Vendido hoy», sin el envío y el envío aparte.
        fila = next(f for f in self.brian(self.ana, 'reporte_del_dia')['cifras'] if f['titulo'] == 'Vendido hoy')
        self.assertEqual((fila['valor'], fila['total_con_itbms'], fila['envios_sin_itbms']),
                         ('$50.00', '$53.50', '$4.00'))

    def test_resumen_ventas(self):
        self.vender_con_envio()
        for usuario, argumentos in ((self.gerente, {'vendedora': self.ana.name}), (self.ana, {})):
            with self.subTest(usuario=usuario.login):
                datos = self.brian(usuario, 'resumen_ventas', periodo='hoy', **argumentos)
                self.assertEqual((datos['ventas'], datos['ventas_sin_itbms'], datos['total_con_itbms']),
                                 (1, '$50.00', '$53.50'))
                self.assertEqual((datos['envios_sin_itbms'], datos['ticket_promedio_sin_itbms']), ('$4.00', '$50.00'))
                self.assertIn('motorizado', datos['nota_envios'])
                self.assertEqual(datos['por_vendedor_sin_itbms'], [{'vendedor': self.ana.name, 'total': '$50.00'}])
                self.assertEqual([p['producto'] for p in datos['productos_mas_vendidos']], [self.silla.display_name])
        ganancia = self.brian(self.gerente, 'resumen_ventas', periodo='hoy', vendedora=self.ana.name)
        self.assertEqual(ganancia['ganancia_sin_itbms']['ganancia'], '$20.00', '50 − 30: el envío no es ganancia')

    def test_ventas_por_dia(self):
        self.vender_con_envio()
        dia = self.brian(self.gerente, 'ventas_por_dia', dia='hoy', vendedora=self.ana.name)
        self.assertEqual((dia['ventas_sin_itbms'], dia['total_con_itbms'], dia['envios_sin_itbms']),
                         ('$50.00', '$53.50', '$4.00'))
        (documento,) = dia['documentos']
        self.assertEqual((documento['sin_itbms'], documento['con_itbms'], documento['envio_sin_itbms'],
                          documento['la_clienta_paga_con_itbms']), ('$50.00', '$53.50', '$4.00', '$57.78'))
        self.assertIn('envíos', dia['nota_cobrado'])
        self.assertEqual(dia['envios_en_lo_cobrado_con_itbms'], '$4.28')
        mes = self.brian(self.gerente, 'ventas_por_dia', vendedora=self.ana.name)
        self.assertEqual((mes['total_sin_itbms'], mes['envios_sin_itbms']), ('$50.00', '$4.00'))
        (de_hoy,) = mes['dias']
        self.assertEqual((de_hoy['sin_itbms'], de_hoy['envios_sin_itbms']), ('$50.00', '$4.00'))

    def test_comparar_ventas(self):
        self.vender_con_envio()
        datos = self.brian(self.gerente, 'comparar_ventas', comparacion='ayer', vendedora=self.ana.name)
        filas = {fila['cifra']: fila for fila in datos['filas']}
        self.assertEqual(filas['Ventas (sin ITBMS ni envío)']['a'], '$50.00')
        self.assertEqual((filas['Envíos (del motorizado) (sin ITBMS)']['a'],
                          filas['Envíos (del motorizado) (sin ITBMS)']['b']), ('$4.00', '$0.00'))
        self.assertEqual(filas['Ticket promedio (sin ITBMS)']['a'], '$50.00')
        self.assertEqual(filas['Cobrado (con ITBMS y envíos)']['a'], '$57.78')
