"""Kits armables (models/kit.py): varias piezas a un precio especial que pone Gerencia, sin producto nuevo ni líneas
negativas. Con productos inventados y sin ITBMS, como Baby Caleb: pañal (3 tallas, $50.00), toallitas ($20.00, con la
promoción «2 por $35.00») y fular ($46.00). Kit A = pañal (cualquier talla) + toallitas a $65.00; kit B = fular +
toallitas a $60.00. Ninguna cifra es del negocio: las de verdad las pone Gerencia en la base."""
from datetime import timedelta

from odoo import Command
from odoo.addons.dcasa_catalogo.models.kit import hoy_en_panama
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestKits(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'taxes_id': [Command.clear()]}
        talla = cls.env['product.attribute'].create({'name': 'ZZTalla kit', 'value_ids': [
            Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        panal = Plantilla.create({**base, 'name': 'ZZPAÑAL KIT', 'list_price': 50.0, 'attribute_line_ids': [
            Command.create({'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        cls.panales = panal.product_variant_ids
        for variante in cls.panales:
            variante.default_code = 'ZZK-' + variante.product_template_attribute_value_ids.name
        cls.rn, cls.s, cls.m = (cls.panales.filtered(lambda v, n=n: v.default_code == f'ZZK-{n}')
                                for n in ('RN', 'S', 'M'))
        cls.toallitas = Plantilla.create({**base, 'name': 'ZZTOALLITAS KIT', 'default_code': 'ZZK-TOA',
                                          'list_price': 20.0}).product_variant_id
        cls.toallitas.dcasa_precio_par = 35.0
        cls.fular = Plantilla.create({**base, 'name': 'ZZFULAR KIT', 'default_code': 'ZZK-FUL',
                                      'list_price': 46.0}).product_variant_id
        cls.kit_a = cls.env['dcasa.kit'].create({'name': 'Kit Prueba Navidad', 'precio_kit': 65.0, 'pieza_ids': [
            Command.create({'product_ids': [Command.set(cls.panales.ids)]}),
            Command.create({'product_ids': [Command.set(cls.toallitas.ids)]})]})
        cls.kit_b = cls.env['dcasa.kit'].create({'name': 'Kit Prueba Mamá', 'precio_kit': 60.0, 'pieza_ids': [
            Command.create({'product_ids': [Command.set(cls.fular.ids)]}),
            Command.create({'product_ids': [Command.set(cls.toallitas.ids)]})]})
        cls.vendedora = new_test_user(cls.env, login='kit_vendedora', groups='dcasa_base.group_vendedora')
        cls.gerencia = new_test_user(cls.env, login='kit_gerencia', groups='dcasa_base.group_gerencia')
        cls.cliente = cls.env['res.partner'].create({
            'name': 'CLIENTA DE PRUEBA KITS', 'phone': '6000-0391', 'email': 'clienta.kits@example.com'})

    def orden(self, *lineas, usuario=None):
        return self.env['sale.order'].with_user(usuario or self.vendedora).create({
            'partner_id': self.cliente.id,
            'order_line': [Command.create({'product_id': p.id, 'product_uom_qty': c}) for p, c in lineas]})

    def lineas(self, orden):
        return sorted((ln.product_id.default_code, ln.product_uom_qty, ln.price_unit, ln.dcasa_kit_id.name or '')
                      for ln in orden.order_line)

    # --- El dato ----------------------------------------------------------------------------------------------

    def test_reglas_del_kit(self):
        with self.assertRaises(ValidationError):   # no más barato que las piezas: no es kit
            self.kit_a.precio_kit = 70.0
        with self.assertRaises(ValidationError):
            self.kit_a.precio_kit = 0.0
        with self.assertRaises(ValidationError):   # al menos 2 piezas
            self.env['dcasa.kit'].create({'name': 'Uno solo', 'precio_kit': 10.0, 'pieza_ids': [
                Command.create({'product_ids': [Command.set(self.fular.ids)]})]})
        with self.assertRaises(AccessError):       # solo Gerencia
            self.kit_a.with_user(self.vendedora).precio_kit = 60.0
        self.kit_a.with_user(self.gerencia).precio_kit = 64.0
        self.assertEqual(self.kit_a.precio_kit, 64.0)
        self.assertEqual(self.kit_a.precio_normal, 70.0)
        self.assertEqual(self.kit_a._texto_piezas(), 'ZZPAÑAL KIT (RN, S o M) + ZZTOALLITAS KIT')

    # --- La venta ---------------------------------------------------------------------------------------------

    def test_un_kit_suma_exacto_sin_lineas_negativas(self):
        orden = self.orden((self.s, 1), (self.toallitas, 1))
        self.assertEqual(self.lineas(orden), [('ZZK-S', 1.0, 46.43, 'Kit Prueba Navidad'),
                                              ('ZZK-TOA', 1.0, 18.57, 'Kit Prueba Navidad')])
        self.assertAlmostEqual(orden.amount_total, 65.0)
        self.assertFalse(orden.order_line.filtered(lambda ln: ln.price_subtotal < 0))
        self.assertAlmostEqual(orden._dcasa_ahorro_kits(), 5.0)
        # En el papel: cada pieza a su precio normal y debajo «Descuento Kit …».
        papel = orden.order_line.filtered(lambda ln: ln.product_id == self.s)._dcasa_combo_en_papel()
        self.assertEqual(papel, {'precio': 50.0, 'importe': 50.0, 'descuento': 3.57,
                                 'texto': 'Descuento Kit Prueba Navidad'})

    def test_kit_parcial_no_rebaja(self):
        orden = self.orden((self.s, 1), (self.fular, 1))
        self.assertFalse(orden.order_line.dcasa_kit_id)
        self.assertAlmostEqual(orden.amount_total, 96.0)

    def test_varios_kits_y_lo_que_sobra_va_por_pares(self):
        # 2 pañales + 5 toallitas: 2 kits; sobran 3 toallitas = un par + una suelta.
        orden = self.orden((self.rn, 1), (self.m, 1), (self.toallitas, 5))
        self.assertAlmostEqual(orden.amount_total, 2 * 65.0 + 35.0 + 20.0)
        kits = orden.order_line.filtered('dcasa_kit_id')
        self.assertEqual(sum(kits.filtered(lambda ln: ln.product_id == self.toallitas).mapped('product_uom_qty')), 2)
        sueltas = orden.order_line.filtered(lambda ln: ln.product_id == self.toallitas and not ln.dcasa_kit_id)
        self.assertEqual(sorted((ln.product_uom_qty, ln.price_unit) for ln in sueltas), [(1.0, 20.0), (2.0, 17.5)])

    def test_dos_kits_comparten_las_toallitas(self):
        # Pañal + fular + 1 toallita: solo alcanza para un kit; va el que más ahorra (el B: $66 → $60).
        orden = self.orden((self.s, 1), (self.fular, 1), (self.toallitas, 1))
        self.assertEqual(orden.order_line.dcasa_kit_id, self.kit_b)
        self.assertAlmostEqual(orden.amount_total, 50.0 + 60.0)
        # Con otra toallita, van los dos kits.
        orden.order_line.filtered(lambda ln: ln.product_id == self.toallitas and ln.dcasa_kit_id).with_user(
            self.vendedora).product_uom_qty = 2
        self.assertEqual(orden.order_line.dcasa_kit_id, self.kit_a | self.kit_b)
        self.assertAlmostEqual(orden.amount_total, 65.0 + 60.0)

    def test_quitar_una_pieza_devuelve_el_precio_normal(self):
        orden = self.orden((self.s, 1), (self.toallitas, 1))
        orden.order_line.filtered(lambda ln: ln.product_id == self.s).with_user(self.vendedora).unlink()
        self.assertEqual(self.lineas(orden), [('ZZK-TOA', 1.0, 20.0, '')])

    def test_kit_vencido_o_archivado_no_aplica(self):
        self.kit_a.vigente_hasta = hoy_en_panama() - timedelta(days=1)
        orden = self.orden((self.s, 1), (self.toallitas, 1))
        self.assertFalse(orden.order_line.dcasa_kit_id)
        self.assertEqual(self.kit_a.estado, 'vencido')
        self.kit_a.vigente_hasta = hoy_en_panama()   # el último día vale (inclusive)
        orden.order_line[0].with_user(self.vendedora).product_uom_qty = 1   # cualquier cambio vuelve a armar
        self.assertAlmostEqual(orden.amount_total, 65.0)
        self.kit_a.active = False
        orden.order_line[0].with_user(self.vendedora).write({'sequence': 5, 'product_uom_qty': 1})
        self.assertFalse(orden.order_line.dcasa_kit_id)
        self.assertAlmostEqual(orden.amount_total, 70.0)

    def test_el_kit_no_choca_con_el_tope_de_la_vendedora(self):
        self.env['ir.config_parameter'].sudo().set_param('dcasa.descuento_max_vendedora', '0')
        orden = self.orden((self.s, 1), (self.toallitas, 1))
        self.assertAlmostEqual(orden.amount_total, 65.0)
        # Lo que ella rebaje encima sí cuenta.
        with self.assertRaises(ValidationError):
            orden.order_line[0].with_user(self.vendedora).discount = 5

    def test_los_campos_del_sistema_no_se_escriben_desde_afuera(self):
        orden = self.orden((self.fular, 1))
        orden.order_line.with_user(self.vendedora).write({'dcasa_kit_id': self.kit_b.id, 'dcasa_kit_precio': 1.0})
        self.assertFalse(orden.order_line.dcasa_kit_id)
        self.assertEqual(orden.order_line.price_unit, 46.0)

    def test_venta_confirmada_y_factura(self):
        orden = self.orden((self.s, 1), (self.toallitas, 1))
        orden.action_confirm()
        factura = orden._create_invoices()
        self.assertAlmostEqual(factura.amount_total, 65.0)
        linea = factura.invoice_line_ids.filtered(lambda ln: ln.product_id == self.toallitas)
        self.assertEqual(linea.dcasa_kit_id, self.kit_a)
        self.assertEqual(linea._dcasa_combo_en_papel()['texto'], 'Descuento Kit Prueba Navidad')
        # Confirmada, ya no se vuelve a armar aunque el kit venza.
        self.kit_a.active = False
        orden._dcasa_kits_al_dia()
        self.assertAlmostEqual(orden.amount_total, 65.0)
