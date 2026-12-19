"""Caleb con los productos «Combo» de Odoo (plan del dueño, 2026-12-17): los ve con sus partes y la etiqueta de cada
talla, los ofrece desde la ficha de una parte y los cotiza con la talla escogida, como los arma Odoo.

Productos y precios INVENTADOS para la prueba (ninguna cifra del negocio): un pañal con tallas RN, S y M (la M
agotada), unas toallitas y un combo de los dos a $30.00. Sin ITBMS, como vende Baby Caleb.
"""
import json

from odoo import Command
from odoo.addons.dcasa_base.disponibilidad import AGOTADO, DISPONIBLE, POCAS
from odoo.tests import tagged

from .test_cotizacion_automatica import CotizarCase

# Los ids que lleva la tarjeta de «Brian de la tienda» (no son cifras para la clienta).
IDS_DE_LA_TARJETA = {'producto_id', 'plantilla_id'}


class CombosCalebCase(CotizarCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'taxes_id': [Command.clear()], 'public_categ_ids': [Command.set(cls.categoria.ids)]}
        talla = cls.env['product.attribute'].create({
            'name': 'Zztalla Caleb', 'create_variant': 'always',
            'value_ids': [Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        cls.panal = Plantilla.create({
            **base, 'name': 'ZZPAÑAL NUBE', 'default_code': 'ZZ-PANAL', 'list_price': 15.0,
            'attribute_line_ids': [Command.create({'attribute_id': talla.id,
                                                   'value_ids': [Command.set(talla.value_ids.ids)]})]})
        tallas = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.rn, cls.s, cls.m = tallas['RN'], tallas['S'], tallas['M']
        cls.rn.dcasa_presentacion = 'Paquete de 40'
        cls.s.dcasa_presentacion = 'Paquete de 36'
        cls.toallitas = Plantilla.create({**base, 'name': 'ZZTOALLITAS NUBE', 'default_code': 'ZZ-TOALL',
                                          'list_price': 20.0})
        cls.toallitas.product_variant_id.dcasa_presentacion = 'Caja de 3 paquetes'
        almacen = cls.env['stock.warehouse'].search([], limit=1)
        cls.ubicacion = almacen.lot_stock_id
        for variante, cantidad in ((cls.rn, 20), (cls.s, 2), (cls.toallitas.product_variant_id, 30)):   # M: agotada
            cls.stock._update_available_quantity(variante, cls.ubicacion, cantidad)
        cls.grupo_panal, cls.grupo_toallitas = cls.env['product.combo'].create([
            {'name': 'Pañal', 'sequence': 1,
             'combo_item_ids': [Command.create({'product_id': v.id}) for v in (cls.rn, cls.s, cls.m)]},
            {'name': 'Toallitas', 'sequence': 2,
             'combo_item_ids': [Command.create({'product_id': cls.toallitas.product_variant_id.id})]}])
        cls.combo = Plantilla.create({
            'name': 'ZZCOMBO NUBE', 'default_code': 'ZZ-CNUBE', 'type': 'combo', 'sale_ok': True, 'is_published': True,
            'list_price': 30.0, 'taxes_id': [Command.clear()], 'public_categ_ids': [Command.set(cls.categoria.ids)],
            'combo_ids': [Command.set((cls.grupo_panal | cls.grupo_toallitas).ids)]})

    def ficha(self, plantilla):
        return self.salida('ver_producto', {'codigo': plantilla.dcasa_codigo_publico})

    def sin_toallitas(self):
        self.stock._update_available_quantity(self.toallitas.product_variant_id, self.ubicacion, -30)


@tagged('post_install', '-at_install')
class TestCalebVeLosCombos(CombosCalebCase):

    def test_ver_producto_del_combo_trae_partes_y_tallas_con_su_etiqueta(self):
        ficha = self.ficha(self.combo)
        self.assertTrue(ficha['es_combo'])
        self.assertEqual(ficha['precio'], 30.0)
        self.assertEqual(ficha['precio_texto'], '$30.00')
        self.assertTrue(ficha['nota_combo'])
        panal, toallitas = ficha['partes']
        self.assertEqual(panal['nombre'], 'Pañal')
        self.assertEqual([(o['opcion'], o['disponibilidad']) for o in panal['opciones']],
                         [('RN', DISPONIBLE), ('S', POCAS), ('M', AGOTADO)])
        self.assertEqual(toallitas['nombre'], 'Toallitas')
        self.assertEqual(toallitas['disponibilidad'], DISPONIBLE)
        self.assertEqual(toallitas['presentacion'], 'Caja de 3 paquetes')
        # Una «variante» por talla: el precio del combo con esa talla y la etiqueta del combo con esa talla.
        self.assertEqual([(v['opcion'], v['precio'], v['disponibilidad']) for v in ficha['variantes']],
                         [('RN', 30.0, DISPONIBLE), ('S', 30.0, POCAS), ('M', 30.0, AGOTADO)])
        self.assertEqual(ficha['variantes'][0]['presentacion'], 'Paquete de 40 + Caja de 3 paquetes')
        self.assertFalse(ficha['precio_varia_por_talla'])

    def test_nunca_el_numero_de_existencias(self):
        """Las únicas cifras de la ficha del combo son precios (y los ids internos de la tarjeta de la tienda): ni las
        20 unidades de la RN, ni las 2 de la S, ni las 30 de las toallitas."""
        numeros = []

        def recorrer(valor, clave=None):
            if isinstance(valor, dict):
                for k, v in valor.items():
                    recorrer(v, k)
            elif isinstance(valor, list):
                for v in valor:
                    recorrer(v, clave)
            elif isinstance(valor, (int, float)) and not isinstance(valor, bool) and clave not in IDS_DE_LA_TARJETA:
                numeros.append((clave, valor))

        recorrer(self.ficha(self.combo))
        self.assertTrue(numeros)
        self.assertEqual({clave for clave, _valor in numeros}, {'precio'}, numeros)
        self.assertNotIn('qty', json.dumps(self.ficha(self.combo)))

    def test_buscar_productos_trae_el_combo_con_sus_partes(self):
        datos = self.salida('buscar_productos', {'consulta': 'combo nube'})
        (combo,) = [p for p in datos['productos'] if p['codigo'] == self.combo.dcasa_codigo_publico]
        self.assertTrue(combo['es_combo'])
        self.assertEqual([p['nombre'] for p in combo['partes']], ['Pañal', 'Toallitas'])
        self.assertEqual([v['opcion'] for v in combo['variantes']], ['RN', 'S', 'M'])

    def test_un_recargo_de_talla_sube_el_precio_de_esa_talla(self):
        self.grupo_panal.combo_item_ids.filtered(lambda i: i.product_id == self.rn).extra_price = 1.5
        ficha = self.ficha(self.combo)
        precios = {v['opcion']: v['precio'] for v in ficha['variantes']}
        self.assertEqual(precios, {'RN': 31.5, 'S': 30.0, 'M': 30.0})
        self.assertTrue(ficha['precio_varia_por_talla'])

    def test_sin_toallitas_el_combo_dice_agotado(self):
        self.sin_toallitas()
        ficha = self.ficha(self.combo)
        self.assertEqual(ficha['disponibilidad'], AGOTADO)
        self.assertTrue(all(v['disponibilidad'] == AGOTADO for v in ficha['variantes']))


@tagged('post_install', '-at_install')
class TestCalebOfreceElCombo(CombosCalebCase):

    def test_la_ficha_de_una_parte_menciona_el_combo(self):
        ficha = self.ficha(self.panal)
        (combo,) = ficha['combos']
        self.assertEqual(combo['codigo'], self.combo.dcasa_codigo_publico)
        self.assertEqual(combo['precio_texto'], '$30.00')
        self.assertEqual(combo['nombre'], self.combo._dcasa_nombre_cliente())
        self.assertEqual(combo['tallas_de_este_producto'], ['RN', 'S'], 'la M agotada no se ofrece')
        self.assertTrue(ficha['nota_combos'])
        (de_las_toallitas,) = self.ficha(self.toallitas)['combos']
        self.assertNotIn('tallas_de_este_producto', de_las_toallitas, 'las toallitas no tienen tallas')

    def test_no_menciona_un_combo_agotado_sin_publicar_o_que_no_se_vende(self):
        self.combo.is_published = False
        self.assertNotIn('combos', self.ficha(self.panal))
        self.combo.is_published = True
        self.combo.sale_ok = False
        self.assertNotIn('combos', self.ficha(self.panal))
        self.combo.sale_ok = True
        self.sin_toallitas()
        self.assertNotIn('combos', self.ficha(self.panal))

    def test_un_producto_sin_combo_no_trae_combos(self):
        self.assertNotIn('combos', self.ficha(self.sofa))


@tagged('post_install', '-at_install')
class TestCalebCotizaElCombo(CombosCalebCase):

    def test_sin_la_talla_no_arma_nada_y_dice_las_tallas_con_su_etiqueta(self):
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico})
        self.assertFalse(datos['creada'])
        self.assertEqual(datos['motivo'], 'falta_la_talla')
        self.assertEqual(datos['parte'], 'Pañal')
        self.assertEqual(datos['opciones'], [{'opcion': 'RN', 'disponibilidad': DISPONIBLE},
                                             {'opcion': 'S', 'disponibilidad': POCAS},
                                             {'opcion': 'M', 'disponibilidad': AGOTADO}])
        self.assertIn('falta la talla', datos['mensaje'])
        self.assertFalse(self.ordenes(), 'ninguna cotización a medias')

    def test_con_la_talla_s_arma_el_combo_como_odoo(self):
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'talla S'})
        self.assertTrue(datos['creada'], datos)
        (orden,) = self.ordenes()
        linea_combo = orden.order_line.filtered(lambda ln: ln.product_id == self.combo.product_variant_id)
        self.assertEqual(linea_combo.price_unit, 0.0, 'la línea del combo va en cero, como en Odoo')
        partes = orden.order_line.filtered(lambda ln: ln.linked_line_id == linea_combo)
        self.assertEqual(partes.product_id, self.s | self.toallitas.product_variant_id)
        self.assertEqual(partes.combo_item_id.combo_id, self.grupo_panal | self.grupo_toallitas)
        self.assertAlmostEqual(orden.amount_untaxed, 30.0, 2, 'el precio del combo, el mismo total que la web')
        (fila,) = datos['cotizacion']['lineas']
        self.assertTrue(fila['es_combo'])
        self.assertEqual(fila['codigo'], self.combo.dcasa_codigo_publico)
        self.assertEqual(fila['precio_unitario_texto'], '$30.00')
        self.assertEqual(fila['subtotal_texto'], '$30.00')
        self.assertEqual(fila['disponibilidad'], POCAS, 'la etiqueta del combo con la talla S')
        self.assertEqual(len(fila['lleva']), 2)
        self.assertIn('(S)', fila['lleva'][0])
        resumen = datos['resumen_para_el_cliente']
        self.assertIn(f'1 × {fila["producto"]}: $30.00 (lleva ', resumen)
        self.assertNotIn('cama', resumen.lower())

    def test_la_misma_talla_reutiliza_otra_talla_actualiza(self):
        codigo = self.combo.dcasa_codigo_publico
        self.assertTrue(self.cotizar({'codigo': codigo, 'opcion': 'S'})['creada'])
        self.assertTrue(self.cotizar({'codigo': codigo, 'opcion': 'S'})['reutilizada'])
        datos = self.cotizar({'codigo': codigo, 'opcion': 'RN'})
        self.assertTrue(datos['actualizada'], datos)
        (orden,) = self.ordenes()
        partes = orden.order_line.filtered('combo_item_id')
        self.assertEqual(partes.product_id, self.rn | self.toallitas.product_variant_id, 'ya no lleva la S')
        self.assertEqual(len(orden.order_line.filtered(lambda ln: ln.product_type == 'combo')), 1)

    def test_combo_y_otro_producto_en_la_misma_cotizacion(self):
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'RN', 'cantidad': 2},
                             {'codigo': 'ZZ-SOFA'})
        self.assertTrue(datos['creada'], datos)
        (combo,) = [fila for fila in datos['cotizacion']['lineas'] if fila.get('es_combo')]
        (sofa,) = [fila for fila in datos['cotizacion']['lineas'] if not fila.get('es_combo')]
        self.assertEqual(combo['cantidad'], 2)
        self.assertEqual(combo['subtotal_texto'], '$60.00')
        self.assertNotIn('es_combo', sofa)

    def test_con_recargo_cobra_lo_mismo_que_dijo_la_ficha(self):
        self.grupo_panal.combo_item_ids.filtered(lambda i: i.product_id == self.rn).extra_price = 1.5
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'RN'})
        (fila,) = datos['cotizacion']['lineas']
        self.assertEqual(fila['subtotal_texto'], '$31.50')
        self.assertAlmostEqual(self.ordenes().amount_untaxed, 31.5, 2)

    def test_una_talla_agotada_no_se_cotiza(self):
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'M'})
        self.assertFalse(datos['creada'])
        self.assertEqual(datos['motivo'], 'talla_agotada')
        self.assertEqual(datos['talla_agotada'], 'M')
        self.assertEqual([o['opcion'] for o in datos['opciones']], ['RN', 'S'], 'solo las que sí hay')
        self.assertIn('agotada', datos['mensaje'])
        self.assertFalse(self.ordenes())

    def test_un_combo_agotado_no_se_cotiza(self):
        self.sin_toallitas()
        datos = self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'S'})
        self.assertFalse(datos['creada'])
        self.assertEqual(datos['motivo'], 'combo_agotado')
        self.assertFalse(self.ordenes())

    def test_la_talla_suelta_sigue_siendo_la_talla_suelta(self):
        """Cotizar el pañal suelto en S no reutiliza la cotización del combo (otra compra)."""
        self.assertTrue(self.cotizar({'codigo': self.combo.dcasa_codigo_publico, 'opcion': 'S'})['creada'])
        datos = self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'S'})
        self.assertTrue(datos['actualizada'], datos)
        (orden,) = self.ordenes()
        self.assertFalse(orden.order_line.filtered('combo_item_id'))
        self.assertEqual(orden.order_line.filtered(lambda ln: not ln._dcasa_es_envio()).product_id, self.s)


@tagged('post_install', '-at_install')
class TestCotizacionDePrueba2Tuplas(CombosCalebCase):
    """``_j_crear_cotizacion`` sigue aceptando ``(variante, cantidad)`` (lo usa ``dcasa_ubicacion``)."""

    def test_pares_de_dos(self):
        orden = self.env['brian.herramientas']._j_crear_cotizacion(self.conv, [(self.sofa.product_variant_id, 1)])
        self.assertEqual(orden.order_line.product_id, self.sofa.product_variant_id)


@tagged('post_install', '-at_install')
class TestCalebSugiereElComboDeLaTalla(CombosCalebCase):
    """El combo de la talla junto al precio de la caja (auditoría del 2026-12-19): cada talla que es la PRIMERA parte
    de un combo trae ``combo_sugerido`` con el precio del combo con ella, tal cual Odoo; así el precio del combo no
    vive en el conocimiento."""

    def test_cada_talla_que_arma_el_combo_lo_trae_con_su_precio(self):
        variantes = {v['opcion']: v for v in self.ficha(self.panal)['variantes']}
        self.assertEqual(variantes['RN']['combo_sugerido'], {
            'nombre': self.combo._dcasa_nombre_cliente(), 'codigo': self.combo.dcasa_codigo_publico,
            'precio': 30.0, 'precio_texto': '$30.00'})
        self.assertEqual(variantes['S']['combo_sugerido']['precio'], 30.0)
        self.assertNotIn('combo_sugerido', variantes['M'], 'la M agotada no arma el combo')
        # El combo mismo no se sugiere a sí mismo.
        self.assertTrue(all('combo_sugerido' not in v for v in self.ficha(self.combo)['variantes']))

    def test_con_recargo_el_precio_del_combo_con_esa_talla(self):
        self.grupo_panal.combo_item_ids.filtered(lambda i: i.product_id == self.rn).extra_price = 1.5
        variantes = {v['opcion']: v for v in self.ficha(self.panal)['variantes']}
        self.assertEqual(variantes['RN']['combo_sugerido']['precio_texto'], '$31.50')
        self.assertEqual(variantes['S']['combo_sugerido']['precio_texto'], '$30.00')

    def test_la_segunda_parte_no_lo_trae_y_un_combo_agotado_o_sin_publicar_tampoco(self):
        self.assertNotIn('combo_sugerido', self.ficha(self.toallitas), 'las toallitas son la segunda parte')
        self.combo.is_published = False
        self.assertTrue(all('combo_sugerido' not in v for v in self.ficha(self.panal)['variantes']))
        self.combo.is_published = True
        self.sin_toallitas()
        self.env.invalidate_all()   # las existencias ya leídas en esta misma transacción de prueba
        self.assertTrue(all('combo_sugerido' not in v for v in self.ficha(self.panal)['variantes']))

    def test_la_promo_de_una_sola_presentacion_en_la_ficha_y_en_tallas_de_hoy(self):
        grupo = self.env['product.combo'].create({
            'name': 'Toallitas x2',
            'combo_item_ids': [Command.create({'product_id': self.toallitas.product_variant_id.id})]})
        promo = self.env['product.template'].create({
            'name': 'ZZPROMO TOALLITAS', 'default_code': 'ZZ-PROMO', 'type': 'combo', 'sale_ok': True,
            'is_published': True, 'list_price': 38.0, 'taxes_id': [Command.clear()],
            'public_categ_ids': [Command.set(self.categoria.ids)], 'combo_ids': [Command.set(grupo.ids)]})
        esperado = {'nombre': promo._dcasa_nombre_cliente(), 'codigo': promo.dcasa_codigo_publico,
                    'precio': 38.0, 'precio_texto': '$38.00'}
        self.assertEqual(self.ficha(self.toallitas)['combo_sugerido'], esperado)
        (fila,) = [p for p in self.salida('tallas_de_hoy')['productos']
                   if p['codigo'] == self.toallitas.dcasa_codigo_publico]
        self.assertEqual(fila['combo_sugerido'], esperado)
        self.assertEqual(fila['precio_texto'], '$20.00')
        self.assertNotIn('variantes', fila)
