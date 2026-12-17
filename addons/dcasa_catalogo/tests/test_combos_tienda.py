"""Los combos en la tienda en línea (plan del dueño del 2026-12-17, puntos 6 a 10; models/combo_web.py), por las rutas
de verdad (la ficha, ``/shop/cart/add``, ``/shop/cart/update``, ``/shop/cart``, ``/combos``, la portada y
``/promociones``), con productos inventados y sin ITBMS, como Baby Caleb: un pañal con tres tallas (RN, S y M; M
agotada), unas toallitas con la promoción «2 por…» y el combo de los dos a un precio fijo, menor que la suma de sus
piezas. Ninguna cifra es del negocio.

Lo que se fija:

a) La ficha del combo dice su disponibilidad real y qué trae; agotado, la tienda no deja agregarlo.
b) La ficha de una parte sugiere el combo («Llévalo en combo: <combo> $<precio>»), solo publicado en este sitio, a la
   venta y no agotado.
c) a g) El carrito de la web pasa las piezas sueltas al combo solo si baja el total (lo que sobra queda suelto, con la
   promoción por pares), lo dice una vez («Lo pasamos a combo», con el ahorro de verdad) y, si falta una parte, la
   sugiere y la agrega de un clic.
h) Nunca en una venta que no es de la web ni en una confirmada.
i) Publicar es el mismo interruptor: sin publicar, el combo no sale en /shop, /combos, el menú, la portada ni las
   sugerencias; publicado, sí. /combos pone los agotados al final.
j) La página que Odoo guarda (la portada, el menú) cambia al publicar o cambiar un combo.
k) Un combo «En la campaña» sale bien en /promociones (sin precio de campaña y sin prometer ITBMS).
"""
import html
import re

from odoo import Command
from odoo.addons.website_dcasa.models.black_weekend import PARAM_ACTIVO
from odoo.tests import HttpCase, tagged

CORREO = 'clienta.combos.tienda@example.com'
PRECIO_COMBO = 34.0          # pañal 15 + toallitas 20 = 35 sueltos
PARTE_PANAL = 14.57          # 15 × 34 / 35 (lo reparte Odoo)
PARTE_TOALLITAS = 19.43      # 20 × 34 / 35


@tagged('post_install', '-at_install')
class TestCombosEnLaWeb(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref('website.default_website')
        cls.website.show_line_subtotals_tax_selection = 'tax_excluded'
        Plantilla = cls.env['product.template']
        # Que los combos de otras pruebas o de los datos no se cuelen en /combos ni en el menú.
        Plantilla.search([('type', '=', 'combo')]).write({'is_published': False})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'allow_out_of_stock_order': False, 'taxes_id': [Command.clear()], 'invoice_policy': 'order'}
        talla = cls.env['product.attribute'].create({
            'name': 'ZZTalla combos tienda', 'create_variant': 'always',
            'value_ids': [Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL COMBOS TIENDA', 'list_price': 15.0,
                                      'attribute_line_ids': [Command.create({
                                          'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.rn, cls.s, cls.m = variantes['RN'], variantes['S'], variantes['M']
        cls.toallitas = Plantilla.create({**base, 'name': 'ZZTOALLITAS COMBOS TIENDA',
                                          'list_price': 20.0}).product_variant_id
        cls.toallitas.dcasa_precio_par = 35.0
        cls.ubicacion = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        for variante, cantidad in ((cls.rn, 40), (cls.s, 2), (cls.toallitas, 40)):   # M: agotada
            cls._poner(variante, cantidad)
        cls.grupos = cls.env['product.combo'].create([
            {'name': 'Pañal', 'combo_item_ids': [Command.create({'product_id': v.id}) for v in (cls.rn, cls.s, cls.m)]},
            {'name': 'Toallitas', 'combo_item_ids': [Command.create({'product_id': cls.toallitas.id})]}])
        cls.combo = Plantilla.create({
            'name': 'ZZCOMBO CIERRE TIENDA', 'type': 'combo', 'sale_ok': True, 'is_published': True,
            'list_price': PRECIO_COMBO, 'taxes_id': [Command.clear()], 'combo_ids': [Command.set(cls.grupos.ids)]})
        cls.item = {item.product_id: item for item in cls.grupos.combo_item_ids}
        # Un kit armable con las mismas piezas: en la web no se arma (el combo tampoco lo llama).
        cls.env['dcasa.kit'].create({'name': 'Kit armable combos tienda', 'precio_kit': 30.0, 'pieza_ids': [
            Command.create({'product_ids': [Command.set(cls.panal.product_variant_ids.ids)]}),
            Command.create({'product_ids': [Command.set(cls.toallitas.ids)]})]})
        cls.usuario = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Clienta Prueba Combos Tienda', 'login': CORREO, 'email': CORREO, 'password': CORREO,
            'group_ids': [Command.set([cls.env.ref('base.group_portal').id])]})
        cls.cliente = cls.usuario.partner_id
        cls.cliente.write({'phone': '+507 6000-0392', 'street': 'Calle de prueba 5', 'city': 'Panamá',
                           'country_id': cls.env.ref('base.pa').id})

    @classmethod
    def _poner(cls, variante, cantidad):
        cls.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': variante.id, 'location_id': cls.ubicacion.id,
            'inventory_quantity': cantidad})._apply_inventory()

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

    def agregar(self, variante, cantidad):
        return self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': variante.product_tmpl_id.id, 'product_id': variante.id, 'quantity': cantidad})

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

    def lineas(self, orden):
        return sorted((ln.product_id.display_name, ln.product_uom_qty, ln.price_unit, bool(ln.combo_item_id))
                      for ln in orden.order_line)

    def combo_de(self, orden):
        return orden.order_line.filtered(lambda ln: ln.product_id == self.combo.product_variant_id)

    def armado(self, talla, cantidad=1):
        """Las líneas de un combo armado con ``talla`` (como en ``lineas``)."""
        return [(self.combo.product_variant_id.display_name, float(cantidad), 0.0, False),
                (talla.display_name, float(cantidad), PARTE_PANAL, True),
                (self.toallitas.display_name, float(cantidad), PARTE_TOALLITAS, True)]

    def ficha(self, plantilla):
        respuesta = self.url_open(plantilla.website_url)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.text

    @staticmethod
    def bloque(texto, clase, largo=2500):
        """El pedazo de la página desde el elemento con ``clase`` (vacío si no está)."""
        inicio = texto.find(f'class="{clase}')
        return re.sub(r'\s+', ' ', html.unescape(texto[inicio:inicio + largo])) if inicio >= 0 else ''

    @staticmethod
    def etiqueta(texto):
        hallada = re.search(r'<p[^>]*class="o_dcasa_disponibilidad"[^>]*>.*?</p>', texto, re.S)
        if not hallada:
            return None
        estado = re.search(r'data-estado="(\w+)"', hallada.group(0))
        palabras = re.search(r'o_dcasa_disponibilidad_texto">([^<]*)<', hallada.group(0))
        return estado and palabras and (estado.group(1), palabras.group(1))

    # --- a) La ficha del combo -------------------------------------------------------------------------------

    def test_a_la_ficha_del_combo_dice_su_disponibilidad_y_que_trae(self):
        texto = self.ficha(self.combo)
        self.assertEqual(self.etiqueta(texto), ('disponible', 'Disponible'))
        datos = self.bloque(texto, 'o_dcasa_ficha_datos')
        self.assertIn('Incluye', datos)
        self.assertIn('Pañal (RN o S)', datos, 'la talla agotada (M) no se ofrece')
        self.assertIn('Toallitas', datos)
        # Sin toallitas el combo está agotado: la ficha lo dice y la tienda no lo deja agregar.
        self._poner(self.toallitas, 0)
        self.assertEqual(self.etiqueta(self.ficha(self.combo)), ('agotado', 'Agotado'))
        info = self.make_jsonrpc_request('/website_sale/get_combination_info', {
            'product_template_id': self.combo.id, 'product_id': self.combo.product_variant_id.id,
            'combination': [], 'add_qty': 1})
        self.assertEqual(info['max_combo_quantity'], 0, 'sin cantidad, la ficha esconde «Agregar»')
        self.assertEqual(info['dcasa_disponibilidad'], 'agotado')
        self.assertEqual(self.agregar_combo(self.rn)['quantity'], 0)
        self.assertFalse(self.carrito().order_line)

    # --- b) La ficha de una parte ----------------------------------------------------------------------------

    def test_b_la_ficha_de_una_parte_sugiere_el_combo(self):
        for parte in (self.panal, self.toallitas.product_tmpl_id):
            with self.subTest(parte=parte.name):
                sugerencia = self.bloque(self.ficha(parte), 'o_wsale_product_details_content_section o_dcasa_combo_')
                self.assertIn('Llévalo en combo:', sugerencia)
                self.assertIn(self.combo._dcasa_nombre_cliente(), sugerencia)
                self.assertIn('34.00', sugerencia)
                self.assertIn('Pañal (RN o S) + Toallitas', sugerencia)
                self.assertIn(f'href="{self.combo.website_url}"', sugerencia)

        def sin_sugerencia(motivo):
            self.assertNotIn('o_dcasa_combo_sugerencias', self.ficha(self.panal), motivo)

        self.combo.is_published = False
        sin_sugerencia('sin publicar')
        self.combo.write({'is_published': True, 'sale_ok': False})
        sin_sugerencia('no se vende')
        otro_sitio = self.env['website'].create({'name': 'ZZOtro sitio combos'})
        self.combo.write({'sale_ok': True, 'website_id': otro_sitio.id})
        sin_sugerencia('es de otro sitio')
        self.combo.website_id = False
        self._poner(self.toallitas, 0)
        sin_sugerencia('agotado')

    # --- c) a g) El carrito ----------------------------------------------------------------------------------

    def test_c_el_carrito_pasa_las_piezas_al_combo_si_baja_el_total(self):
        self.agregar(self.rn, 1)
        self.assertFalse(self.combo_de(self.carrito()), 'con una sola parte no hay combo')
        respuesta = self.agregar(self.toallitas, 1)
        orden = self.carrito()
        combo = self.combo_de(orden)
        self.assertEqual(self.lineas(orden), sorted(self.armado(self.rn)))
        self.assertEqual(combo.linked_line_ids, orden.order_line - combo)
        self.assertEqual(combo.linked_line_ids.combo_item_id, self.item[self.rn] | self.item[self.toallitas])
        self.assertAlmostEqual(orden.amount_total, PRECIO_COMBO)
        self.assertFalse(orden.order_line.filtered('dcasa_kit_id'), 'en la web no se arman kits')
        # El aviso de «agregado» enseña el combo que quedó, con su precio.
        lineas = respuesta['notification_info']['lines']
        self.assertIn(combo.id, [fila['id'] for fila in lineas])
        self.assertAlmostEqual(sum(fila['price_total'] for fila in lineas if fila.get('linked_line_id') == combo.id),
                               PRECIO_COMBO)
        self.assertEqual(respuesta['cart_quantity'], orden.cart_quantity)
        # El carrito lo dice una vez, con el ahorro de verdad (35 sueltos − 34 en combo).
        aviso = self.bloque(self.url_open('/shop/cart').text, 'js_cart_lines o_dcasa_aviso_combo', 600)
        self.assertIn('Lo pasamos a combo:', aviso)
        self.assertIn(self.combo._dcasa_nombre_cliente(), aviso)
        self.assertIn('Te ahorras', aviso)
        self.assertIn('1.00', aviso)
        self.assertNotIn('o_dcasa_aviso_combo', self.url_open('/shop/cart').text, 'se dice una sola vez')

    def test_d_lo_que_sobra_queda_suelto(self):
        self.agregar(self.rn, 2)
        self.agregar(self.toallitas, 1)
        orden = self.carrito()
        self.assertEqual(self.lineas(orden), sorted(self.armado(self.rn) + [(self.rn.display_name, 1.0, 15.0, False)]))
        self.assertAlmostEqual(orden.amount_total, PRECIO_COMBO + 15.0)

    def test_e_con_la_promocion_por_pares_arma_solo_lo_que_conviene(self):
        # 2 pañales (30) y 3 toallitas (un par a 35 y una suelta a 20) = 85. Dos combos y una toallita: 88 (no).
        # Un combo, un pañal y el par de toallitas: 84 (sí).
        self.agregar(self.rn, 2)
        self.agregar(self.toallitas, 3)
        orden = self.carrito()
        self.assertEqual(self.lineas(orden), sorted(self.armado(self.rn) + [
            (self.rn.display_name, 1.0, 15.0, False), (self.toallitas.display_name, 2.0, 17.5, False)]))
        self.assertAlmostEqual(orden.amount_total, PRECIO_COMBO + 15.0 + 35.0)

    def test_f_si_no_baja_el_total_no_se_toca_hasta_que_conviene(self):
        self.agregar(self.toallitas, 2)    # el par: 35
        self.agregar(self.rn, 1)           # 15 → 50; en combo sería 34 + una toallita suelta (20) = 54
        orden = self.carrito()
        self.assertFalse(self.combo_de(orden))
        self.assertEqual(self.lineas(orden), sorted([(self.toallitas.display_name, 2.0, 17.5, False),
                                                     (self.rn.display_name, 1.0, 15.0, False)]))
        pagina = self.url_open('/shop/cart').text
        self.assertNotIn('o_dcasa_aviso_combo', pagina)
        self.assertNotIn('o_dcasa_combo_en_carrito', pagina, 'el combo está completo: no hay nada que sugerir')
        # Con una sola caja de toallitas ya conviene: el carrito lo arma y lo vuelve a pintar con el aviso.
        toallitas = orden.order_line.filtered(lambda ln: ln.product_id == self.toallitas)
        respuesta = self.make_jsonrpc_request('/shop/cart/update', {'line_id': toallitas.id, 'quantity': 1})
        orden = self.carrito()
        self.assertEqual(self.lineas(orden), sorted(self.armado(self.rn)))
        self.assertIn('Lo pasamos a combo:', respuesta['website_sale.cart_lines'])
        self.assertEqual(respuesta['cart_quantity'], orden.cart_quantity)
        self.assertAlmostEqual(respuesta['amount'], PRECIO_COMBO)

    def test_g_si_falta_una_parte_el_carrito_la_sugiere_y_la_agrega(self):
        self.agregar(self.rn, 1)
        sugerencia = self.bloque(self.url_open('/shop/cart').text, 'o_dcasa_combo_en_carrito', 1200)
        self.assertIn('Agrega Toallitas y llévalo en combo por', sugerencia)
        self.assertIn('34.00', sugerencia)
        self.assertIn('action="/dcasa/carrito/agregar"', sugerencia)
        self.assertIn(f'name="product_template_id" value="{self.toallitas.product_tmpl_id.id}"', sugerencia)
        # De un clic: la tienda agrega las toallitas, vuelve al carrito y ahí ya es el combo.
        token = re.search(r'name="csrf_token" value="([^"]+)"', sugerencia).group(1)
        respuesta = self.url_open('/dcasa/carrito/agregar', data={
            'csrf_token': token, 'product_template_id': self.toallitas.product_tmpl_id.id})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('/shop/cart', respuesta.url)
        self.assertIn('Lo pasamos a combo:', respuesta.text)
        self.assertEqual(self.lineas(self.carrito()), sorted(self.armado(self.rn)))
        # Al revés (solo toallitas): el pañal tiene tallas, así que se ofrece su ficha.
        self.make_jsonrpc_request('/shop/cart/clear', {})
        self.agregar(self.toallitas, 1)
        sugerencia = self.bloque(self.url_open('/shop/cart').text, 'o_dcasa_combo_en_carrito', 1200)
        self.assertIn('Agrega Pañal y llévalo en combo por', sugerencia)
        self.assertIn(f'href="{self.panal.website_url}"', sugerencia)
        self.assertIn('Ver Pañal', sugerencia)

    # --- h) Solo la web y sin confirmar ----------------------------------------------------------------------

    def test_h_nunca_en_ventas_que_no_son_de_la_web_ni_confirmadas(self):
        Venta = self.env['sale.order'].sudo()

        def venta(**valores):
            return Venta.create({'partner_id': self.cliente.id, **valores, 'order_line': [
                Command.create({'product_id': self.rn.id, 'product_uom_qty': 1}),
                Command.create({'product_id': self.toallitas.id, 'product_uom_qty': 1})]})

        de_la_tienda = venta()
        self.assertFalse(de_la_tienda._dcasa_combos_web_al_dia())
        self.assertFalse(de_la_tienda.order_line.filtered('combo_item_id'))
        confirmada = venta(website_id=self.website.id)
        confirmada.action_confirm()
        self.assertFalse(confirmada._dcasa_combos_web_al_dia())
        self.assertFalse(confirmada.order_line.filtered('combo_item_id'))
        # El mismo carrito de la web, sin confirmar, sí.
        carrito = venta(website_id=self.website.id)
        self.assertTrue(carrito._dcasa_combos_web_al_dia())
        self.assertAlmostEqual(carrito.amount_total, PRECIO_COMBO)

    # --- i) y j) Publicar, /combos, el menú y la portada -------------------------------------------------------

    def test_i_publicar_es_el_mismo_interruptor(self):
        self.authenticate(None, None)   # un visitante
        self.combo.is_published = False
        tienda = self.url_open('/shop').text
        self.assertNotIn(self.combo.website_url, tienda)
        self.assertNotIn('href="/combos"', tienda, 'sin combos no hay menú «Combos»')
        self.assertEqual(self.url_open('/combos').status_code, 404)
        self.assertNotIn('Llévalo en combo', self.url_open('/').text, 'ni banda en la portada')
        self.assertNotIn('o_dcasa_combo_sugerencias', self.ficha(self.panal))

        self.combo.is_published = True
        tienda = self.url_open('/shop').text
        self.assertIn(self.combo.website_url, tienda)
        self.assertIn('href="/combos"', tienda)
        portada = self.url_open('/').text
        banda = self.bloque(portada, 'o_dcasa_section o_dcasa_rail" aria-label="Llévalo en combo', 6000)
        self.assertIn(self.combo.website_url, banda)
        self.assertIn('href="/combos"', banda)
        self.assertIn('o_dcasa_combo_sugerencias', self.ficha(self.panal))

        # /combos: cada combo en su tarjeta; el agotado, al final y con su etiqueta.
        solo_m = self.env['product.combo'].create({
            'name': 'Pañal M', 'combo_item_ids': [Command.create({'product_id': self.m.id})]})
        agotado = self.env['product.template'].create({
            'name': 'ZZCOMBO AGOTADO TIENDA', 'type': 'combo', 'sale_ok': True, 'is_published': True,
            'list_price': 30.0, 'taxes_id': [Command.clear()], 'website_sequence': 0,
            'combo_ids': [Command.set((solo_m | self.grupos[1]).ids)]})
        respuesta = self.url_open('/combos')
        self.assertEqual(respuesta.status_code, 200)
        pagina = html.unescape(respuesta.text)
        self.assertIn('Pañal (RN o S) + Toallitas', pagina)
        self.assertIn('34.00', pagina)
        self.assertIn(f'aria-label="Ver el combo {self.combo._dcasa_nombre_cliente()}"', pagina)
        self.assertLess(pagina.index(self.combo.website_url), pagina.index(agotado.website_url),
                        'el agotado va al final aunque la tienda lo ponga primero')
        tarjeta = pagina[pagina.index(agotado.website_url):]
        self.assertIn('data-estado="agotado"', tarjeta[:3000])
        # La ficha del pañal sugiere solo el que se puede comprar.
        sugerencias = self.bloque(self.ficha(self.panal), 'o_wsale_product_details_content_section o_dcasa_combo_')
        self.assertNotIn(agotado.website_url, sugerencias)

    def test_j_la_pagina_guardada_cambia_con_los_combos(self):
        firma = self.website._dcasa_combos_firma()
        self.item[self.rn].extra_price = 1.0
        con_extra = self.website._dcasa_combos_firma()
        self.assertNotEqual(firma, con_extra, 'una opción que cambia de precio')
        self.combo.is_published = False
        self.assertNotEqual(con_extra, self.website._dcasa_combos_firma(), 'un combo que se despublica')
        self.combo.is_published = True
        # Con un extra, la tarjeta dice «desde».
        item = self.website._dcasa_combos_web()[0]
        self.assertTrue(item['desde'])
        self.assertAlmostEqual(item['precio'], PRECIO_COMBO, msg='la opción sin extra es la más barata')

    # --- k) La campaña -----------------------------------------------------------------------------------------

    def test_k_un_combo_en_la_campana_sale_en_promociones(self):
        self.env['ir.config_parameter'].sudo().set_param(PARAM_ACTIVO, '1')
        self.combo.dcasa_black_weekend = True
        respuesta = self.url_open('/promociones')
        self.assertEqual(respuesta.status_code, 200)
        pagina = html.unescape(respuesta.text)
        grilla = pagina[pagina.index('o_dcasa_bw_grid'):]
        self.assertIn(self.combo._dcasa_nombre_cliente(), grilla)
        self.assertIn('34.00', grilla)
        self.assertIn('Pañal (RN o S) + Toallitas', grilla)
        self.assertIn(f'href="{self.combo.website_url}"', grilla, 'las tallas se escogen en su ficha')
        self.assertNotIn('o_dcasa_precio_antes', pagina, 'un combo no lleva precio de campaña: nada tachado')
        self.assertNotIn('el 7 % se suma', pagina, 'sin ITBMS no se promete el 7 %')

    def test_l_la_hoja_del_sitio_compila_con_los_estilos_de_combos(self):
        """Un error de SCSS no rompe ninguna página: deja TODO el sitio con la hoja vieja. Que salte aquí."""
        paquete = self.env['ir.qweb']._get_asset_bundle('web.assets_frontend', css=True, js=False)
        hoja = paquete.css().raw.decode()
        self.assertFalse(paquete.css_errors, paquete.css_errors)
        self.assertNotIn('css_error_message', hoja, 'la hoja guardada trae un error de SCSS')
        for clase in ('o_dcasa_combos_grid', 'o_dcasa_combo_sugerencia', 'o_dcasa_aviso_combo'):
            self.assertIn(clase, hoja)
