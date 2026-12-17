"""Un kit de temporada como producto «Combo» de Odoo, comprado en la tienda en línea por las rutas de verdad
(``/shop/cart/add``, ``/shop/cart/update``, el configurador de combos y la ficha), con productos inventados y sin
ITBMS, como Baby Caleb: un pañal con tres tallas que escoge la clienta (RN, S y M; M agotada) y unas toallitas con la
promoción «2 por…». El combo cuesta un precio fijo, menor que la suma de sus piezas. Ninguna cifra es del negocio.

Lo que se fija (la prueba de compra que pidió el dueño antes de vender kits por la web):

a) El carrito cobra el precio fijo del combo, con cualquier talla: la línea del combo va en 0 y cada pieza lleva su
   parte (Odoo reparte por el precio base de cada grupo); el configurador y la ficha dicen el mismo precio.
b) Ninguna línea en negativo, ni en la venta ni en la factura (y, si está instalada la factura electrónica, la DGI no
   ve ningún problema).
c) Lo que se aparta y se entrega son las piezas (el pañal de la talla escogida y las toallitas), nunca el combo; y no se
   puede comprar más combos que piezas hay: la tienda baja la cantidad o no deja agregar una talla agotada.
d) El código propio no se mete: un kit armable (``dcasa.kit``) con las mismas piezas no se arma en el carrito de la
   web (ni con el combo ni con las piezas sueltas), las toallitas del combo no toman el precio por par aunque vayan de
   a dos, y no se parten ni se juntan con unas toallitas sueltas (que sí van por pares).
"""
from datetime import datetime

from odoo import Command
from odoo.tests import HttpCase, tagged

CORREO = 'clienta.combo.web@example.com'
PRECIO_COMBO = 34.0          # pañal 15 + toallitas 20 = 35 sueltos
PARTE_PANAL = 14.57          # 15 × 34 / 35
PARTE_TOALLITAS = 19.43      # 20 × 34 / 35: más que la mitad del par (17.50), así se ve si el par se metiera


@tagged('post_install', '-at_install')
class TestComboEnLaTiendaEnLinea(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref('website.default_website')
        cls.website.show_line_subtotals_tax_selection = 'tax_excluded'
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'allow_out_of_stock_order': False, 'taxes_id': [Command.clear()], 'invoice_policy': 'order'}
        talla = cls.env['product.attribute'].create({
            'name': 'ZZTalla combo web', 'create_variant': 'always',
            'value_ids': [Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL COMBO WEB', 'list_price': 15.0, 'attribute_line_ids': [
            Command.create({'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.rn, cls.s, cls.m = variantes['RN'], variantes['S'], variantes['M']
        cls.toallitas = Plantilla.create({**base, 'name': 'ZZTOALLITAS COMBO WEB',
                                          'list_price': 20.0}).product_variant_id
        cls.toallitas.dcasa_precio_par = 35.0
        cls.ubicacion = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        for variante, cantidad in ((cls.rn, 5), (cls.s, 2), (cls.toallitas, 10)):   # M: agotada
            cls.env['stock.quant'].with_context(inventory_mode=True).create({
                'product_id': variante.id, 'location_id': cls.ubicacion.id,
                'inventory_quantity': cantidad})._apply_inventory()
        grupos = cls.env['product.combo'].create([
            {'name': 'Pañal (escoge la talla)', 'combo_item_ids': [
                Command.create({'product_id': v.id}) for v in (cls.rn, cls.s, cls.m)]},
            {'name': 'Toallitas', 'combo_item_ids': [Command.create({'product_id': cls.toallitas.id})]}])
        cls.combo = Plantilla.create({
            'name': 'ZZKIT DE TEMPORADA COMBO WEB', 'type': 'combo', 'sale_ok': True, 'is_published': True,
            'list_price': PRECIO_COMBO, 'taxes_id': [Command.clear()], 'combo_ids': [Command.set(grupos.ids)]})
        cls.item = {item.product_id: item for item in grupos.combo_item_ids}
        # Un kit armable con las mismas piezas y más barato: en el carrito de la web no se tiene que armar.
        cls.kit = cls.env['dcasa.kit'].create({'name': 'Kit armable de prueba combo web', 'precio_kit': 30.0,
                                               'pieza_ids': [
            Command.create({'product_ids': [Command.set(cls.panal.product_variant_ids.ids)]}),
            Command.create({'product_ids': [Command.set(cls.toallitas.ids)]})]})
        cls.usuario = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Clienta Prueba Combo Web', 'login': CORREO, 'email': CORREO, 'password': CORREO,
            'group_ids': [Command.set([cls.env.ref('base.group_portal').id])]})
        cls.cliente = cls.usuario.partner_id
        cls.cliente.write({'phone': '+507 6000-0391', 'street': 'Calle de prueba 4', 'city': 'Panamá',
                           'country_id': cls.env.ref('base.pa').id})

    def setUp(self):
        super().setUp()
        self.authenticate(CORREO, CORREO)

    # --- Como la tienda ---------------------------------------------------------------------------------------

    def carrito(self):
        orden = self.env['sale.order'].search(
            [('partner_id', '=', self.cliente.id), ('website_id', '=', self.website.id), ('state', '=', 'draft')],
            order='id desc', limit=1)
        orden.invalidate_recordset()
        orden.order_line.invalidate_recordset()
        return orden

    def agregar_combo(self, talla, cantidad=1):
        pieza = {'quantity': cantidad, 'parent_product_template_id': self.combo.id,
                 'product_custom_attribute_values': [], 'no_variant_attribute_value_ids': []}
        return self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': self.combo.id, 'product_id': self.combo.product_variant_id.id,
            'quantity': cantidad, 'linked_products': [
                {**pieza, 'product_id': talla.id, 'product_template_id': self.panal.id,
                 'combo_item_id': self.item[talla].id},
                {**pieza, 'product_id': self.toallitas.id, 'product_template_id': self.toallitas.product_tmpl_id.id,
                 'combo_item_id': self.item[self.toallitas].id}]})

    def agregar(self, variante, cantidad):
        return self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': variante.product_tmpl_id.id, 'product_id': variante.id, 'quantity': cantidad})

    def lineas(self, orden):
        return sorted((ln.product_id.display_name, ln.product_uom_qty, ln.price_unit, bool(ln.combo_item_id))
                      for ln in orden.order_line)

    def combo_de(self, orden):
        return orden.order_line.filtered(lambda ln: ln.product_id == self.combo.product_variant_id)

    # --- a) El precio fijo ------------------------------------------------------------------------------------

    def test_a_el_carrito_cobra_el_precio_fijo_con_cualquier_talla(self):
        for talla in (self.rn, self.s):
            with self.subTest(talla=talla.display_name):
                respuesta = self.agregar_combo(talla)
                self.assertEqual(respuesta['quantity'], 1)
                orden = self.carrito()
                combo = self.combo_de(orden)
                self.assertEqual(combo.price_unit, 0.0, 'la línea del combo va en 0')
                self.assertEqual(self.lineas(orden), sorted([
                    (self.combo.product_variant_id.display_name, 1.0, 0.0, False),
                    (talla.display_name, 1.0, PARTE_PANAL, True),
                    (self.toallitas.display_name, 1.0, PARTE_TOALLITAS, True)]))
                self.assertAlmostEqual(orden.amount_untaxed, PRECIO_COMBO)
                self.assertAlmostEqual(orden.amount_total, PRECIO_COMBO)
                self.assertEqual(combo.linked_line_ids, orden.order_line - combo)
                self.make_jsonrpc_request('/shop/cart/clear', {})

    def test_a_el_configurador_y_la_ficha_dicen_el_mismo_precio(self):
        precio = self.make_jsonrpc_request('/website_sale/combo_configurator/get_price', {
            'product_tmpl_id': self.combo.id, 'quantity': 1, 'date': datetime.now().isoformat()})
        self.assertAlmostEqual(precio, PRECIO_COMBO)
        datos = self.make_jsonrpc_request('/website_sale/combo_configurator/get_data', {
            'product_tmpl_id': self.combo.id, 'quantity': 1, 'date': datetime.now().isoformat()})
        self.assertAlmostEqual(datos['price'], PRECIO_COMBO)
        self.assertEqual([len(grupo['combo_items']) for grupo in datos['combos']], [3, 1], 'las tres tallas')
        ficha = self.url_open(self.combo.website_url)
        self.assertEqual(ficha.status_code, 200)
        self.assertIn('34.00', ficha.text)

    # --- b) Sin líneas negativas ------------------------------------------------------------------------------

    def test_b_ni_la_venta_ni_la_factura_llevan_lineas_negativas(self):
        fe = 'l10n_pa_tasa_itbms' in self.env['account.tax']._fields   # la factura electrónica (dcasa_fe_pa), si está
        if fe:   # la DGI pide un ITBMS en cada pieza: el 0 % exento no cambia ningún monto de esta prueba
            exento = self.env['account.tax'].create({'name': 'ZZITBMS 0 % combo web', 'amount': 0.0,
                                                     'amount_type': 'percent', 'type_tax_use': 'sale'})
            (self.panal | self.toallitas.product_tmpl_id | self.combo).taxes_id = exento
        self.agregar_combo(self.rn, 2)
        orden = self.carrito().sudo()
        self.assertTrue(all(ln.price_unit >= 0 and ln.price_subtotal >= 0 and ln.price_total >= 0
                            for ln in orden.order_line), self.lineas(orden))
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        productos = factura.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product')
        self.assertEqual(productos.product_id, self.rn | self.toallitas, 'el combo es el título; cobran las piezas')
        self.assertTrue(all(ln.price_unit > 0 and ln.price_subtotal > 0 and ln.quantity > 0 for ln in productos))
        # el título del combo en la factura es «<combo> x <cantidad>», sin precio (lo arma Odoo, sale_order_line)
        self.assertEqual(factura.invoice_line_ids.filtered(lambda ln: ln.display_type == 'line_section').name,
                         f'{self.combo.product_variant_id.name} x 2')
        self.assertAlmostEqual(factura.amount_total, 2 * PRECIO_COMBO)
        if fe:   # el armador de líneas de la DGI (lo mismo, con camas, en dcasa_fe_pa/tests/test_combos.py)
            self.assertEqual(factura._l10n_pa_fe_problemas_lineas(), [])
            items = factura._l10n_pa_fe_items('01')
            self.assertEqual(len(items), 2)
            self.assertTrue(all(i['valor_total'] > 0 for i in items))
            self.assertAlmostEqual(sum(i['valor_total'] for i in items), factura.amount_total)

    # --- c) Las piezas se apartan y se entregan; no más combos que piezas ------------------------------------

    def test_c_lo_que_se_aparta_y_se_entrega_son_las_piezas(self):
        self.agregar_combo(self.s, 2)
        orden = self.carrito().sudo()
        orden.action_confirm()
        movimientos = orden.picking_ids.move_ids
        self.assertEqual(sorted((m.product_id.display_name, m.product_uom_qty) for m in movimientos),
                         sorted([(self.s.display_name, 2.0), (self.toallitas.display_name, 2.0)]),
                         'el combo no se mueve: se mueven la talla escogida y las toallitas')
        self.assertTrue(all(m.state == 'assigned' and m.quantity == m.product_uom_qty for m in movimientos),
                        'quedan apartadas')
        orden.picking_ids.button_validate()
        self.assertEqual(self.s.with_context(location=self.ubicacion.id).qty_available, 0)
        self.assertEqual(self.toallitas.with_context(location=self.ubicacion.id).qty_available, 8)

    def test_c_no_se_compran_mas_combos_que_piezas(self):
        datos = self.make_jsonrpc_request('/website_sale/get_combination_info', {
            'product_template_id': self.combo.id, 'product_id': self.combo.product_variant_id.id,
            'combination': [], 'add_qty': 1})
        self.assertEqual(datos['max_combo_quantity'], 5, 'la talla con más existencias (RN: 5)')
        # Talla S (2 en bodega): pedir 3 deja 2, con aviso; subirla en el carrito tampoco pasa de 2.
        respuesta = self.agregar_combo(self.s, 3)
        self.assertEqual(respuesta['quantity'], 2)
        self.assertTrue(respuesta['notification_info']['warning'])
        orden = self.carrito()
        self.assertEqual(set(orden.order_line.mapped('product_uom_qty')), {2.0})
        self.make_jsonrpc_request('/shop/cart/update', {'line_id': self.combo_de(orden).id, 'quantity': 9})
        orden = self.carrito()
        self.assertEqual(set(orden.order_line.mapped('product_uom_qty')), {2.0}, 'el combo y sus piezas, iguales')
        self.assertAlmostEqual(orden.amount_total, 2 * PRECIO_COMBO)
        # Talla M (agotada): no entra nada.
        self.make_jsonrpc_request('/shop/cart/clear', {})
        respuesta = self.agregar_combo(self.m, 1)
        self.assertEqual(respuesta['quantity'], 0)
        self.assertFalse(self.carrito().order_line)

    # --- d) El código propio no se mete ----------------------------------------------------------------------

    def test_d_el_kit_armable_y_el_precio_por_par_no_tocan_el_combo(self):
        self.assertEqual(self.kit.estado, 'vigente')
        self.agregar_combo(self.rn, 2)          # las toallitas del combo van de a dos
        self.agregar(self.toallitas, 2)         # y dos toallitas sueltas: esas sí van por par
        self.agregar(self.s, 1)                 # un pañal suelto: con las toallitas sueltas sería un kit armable
        orden = self.carrito()
        self.assertEqual(self.lineas(orden), sorted([
            (self.combo.product_variant_id.display_name, 2.0, 0.0, False),
            (self.rn.display_name, 2.0, PARTE_PANAL, True),
            (self.toallitas.display_name, 2.0, PARTE_TOALLITAS, True),
            (self.toallitas.display_name, 2.0, 17.5, False),
            (self.s.display_name, 1.0, 15.0, False)]))
        self.assertFalse(orden.order_line.filtered('dcasa_kit_id'), 'en la web no se arman kits')
        self.assertAlmostEqual(orden.amount_total, 2 * PRECIO_COMBO + 35.0 + 15.0)
        # Lo que corre antes de cobrar (la campaña al día y «Actualizar precios») tampoco lo cambia.
        orden.sudo()._dcasa_campana_al_dia_si_hay()
        orden.sudo()._recompute_prices()
        orden = self.carrito()
        self.assertAlmostEqual(orden.amount_total, 2 * PRECIO_COMBO + 35.0 + 15.0)
        self.assertEqual(len(orden.order_line), 5, 'nada se partió ni se juntó')
