"""Cada talla con LO SUYO en buscar_productos (incidente del 2026-12-15): Caleb dijo «talla XL, caja de 112 a $50.00»
cuando la XL cuesta $45 ($50 es el de la plantilla, el de RN, S y M), y «talla S… cada paquete trae 60 pañales» cuando
la caja de la S trae 160. La búsqueda le daba el precio del producto y las presentaciones en una lista aparte, sin la
talla: ahora cada talla trae su precio, su disponibilidad, su presentación y su promoción en el mismo objeto, y el
precio del producto con tallas de distinto precio es «desde» el más bajo (nunca «el de todas»).

Producto, tallas, precios y cajas de PRUEBA: nada de aquí es del catálogo real ni de una clienta."""
import json
from unittest.mock import patch

from odoo import Command
from odoo.tests import tagged

from .test_herramientas import HerramientasCase

MODULO = 'odoo.addons.dcasa_conversaciones.models.herramientas_juan'


@tagged('post_install', '-at_install')
class TestPrecioPorTalla(HerramientasCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Las tallas se crean desordenadas: la tienda las ordena por la secuencia del valor (S, M, XL), no por el id.
        talla = cls.env['product.attribute'].create({'name': 'Zztalla de prueba', 'create_variant': 'always'})
        xl, s, m = cls.env['product.attribute.value'].create([
            {'name': 'XL', 'attribute_id': talla.id, 'sequence': 3},
            {'name': 'S', 'attribute_id': talla.id, 'sequence': 1},
            {'name': 'M', 'attribute_id': talla.id, 'sequence': 2}])
        cls.zeta = cls.env['product.template'].create({
            'name': 'ZZPAÑALES ZETA DE PRUEBA', 'default_code': 'ZZ-ZETA', 'type': 'consu', 'is_storable': True,
            'sale_ok': True, 'is_published': True, 'list_price': 12.3, 'taxes_id': [Command.clear()],
            'public_categ_ids': [Command.set(cls.categoria.ids)],
            'attribute_line_ids': [Command.create({'attribute_id': talla.id,
                                                   'value_ids': [Command.set([xl.id, s.id, m.id])]})]})
        cls.zeta.attribute_line_ids.product_template_value_ids.filtered(
            lambda v: v.product_attribute_value_id == xl).price_extra = -1.6
        por_talla = {v.product_template_attribute_value_ids.product_attribute_value_id.name: v
                     for v in cls.zeta.product_variant_ids}
        cls.talla_s, cls.talla_m, cls.talla_xl = por_talla['S'], por_talla['M'], por_talla['XL']
        cls.talla_s.dcasa_presentacion = 'caja de 150 pañales (6 paquetes de 25)'
        cls.talla_m.dcasa_presentacion = 'caja de 140 pañales (7 paquetes de 20)'
        cls.talla_xl.write({'dcasa_presentacion': 'caja de 96 pañales (4 paquetes de 24)', 'dcasa_precio_par': 20.4})
        almacen = cls.env['stock.warehouse'].search([], limit=1)
        cls.stock._update_available_quantity(cls.talla_s, almacen.lot_stock_id, 4321)
        cls.stock._update_available_quantity(cls.talla_xl, almacen.lot_stock_id, 3)

    def ficha(self):
        (ficha,) = self.salida('buscar_productos', {'consulta': 'zzpañales zeta'})['productos']
        return ficha

    def test_cada_talla_trae_su_precio_su_disponibilidad_su_caja_y_su_promocion(self):
        variantes = self.ficha()['variantes']
        self.assertEqual([v['opcion'] for v in variantes], ['S', 'M', 'XL'], 'en el orden de la tienda')
        self.assertEqual([(v['precio'], v['precio_texto']) for v in variantes],
                         [(12.3, '$12.30'), (12.3, '$12.30'), (10.7, '$10.70')])
        self.assertEqual([v['disponibilidad'] for v in variantes], ['disponible', 'agotado', 'pocas'])
        self.assertEqual([v['presentacion'] for v in variantes], [
            'caja de 150 pañales (6 paquetes de 25)', 'caja de 140 pañales (7 paquetes de 20)',
            'caja de 96 pañales (4 paquetes de 24)'])
        # La promoción por pares es de la XL, en su talla (en la búsqueda, sin la nota: la trae ver_producto).
        self.assertEqual(variantes[2]['promocion'],
                         {'texto': '2 cajas por $20.40', 'precio_par': 20.4, 'precio_par_texto': '$20.40'})
        self.assertNotIn('promocion', variantes[0])
        # Ni código por talla (se elige con «opcion») ni nombre largo en la búsqueda.
        self.assertFalse({'codigo', 'nombre'} & set().union(*variantes))

    def test_el_precio_del_producto_es_desde_el_mas_bajo_y_no_hay_lista_de_cajas_sin_talla(self):
        ficha = self.ficha()
        self.assertEqual((ficha['precio'], ficha['precio_texto']), (10.7, 'desde $10.70'))
        self.assertTrue(ficha['precio_varia_por_talla'])
        self.assertNotIn('presentaciones', ficha, 'la caja de cada talla va dentro de su talla, nunca suelta')
        self.assertIn('el precio «desde» del producto no es el de todas las tallas',
                      self.salida('buscar_productos', {'consulta': 'zzpañales zeta'})['nota'])

    def test_nunca_un_numero_de_existencias(self):
        texto = json.dumps(self.salida('buscar_productos', {'consulta': 'zzpañales zeta'}), ensure_ascii=False)
        self.assertNotIn('4321', texto)
        self.assertNotIn('existencias', texto)

    def test_tallas_al_mismo_precio_dan_ese_precio_sin_desde(self):
        (colchon,) = self.salida('buscar_productos', {'consulta': 'ZZ-COL'})['productos']
        self.assertEqual((colchon['precio'], colchon['precio_texto']), (400.0, '$400.00 + ITBMS'))
        self.assertFalse(colchon['precio_varia_por_talla'])
        self.assertEqual(sorted(v['opcion'] for v in colchon['variantes']), ['Zzking', 'Zzqueen'])

    def test_un_producto_de_una_sola_presentacion_queda_como_antes(self):
        (cama,) = self.salida('buscar_productos', {'consulta': 'ZZ-CAMA'})['productos']
        self.assertEqual(cama['precio_texto'], '$349.99 + ITBMS')
        self.assertNotIn('variantes', cama)
        self.assertNotIn('precio_varia_por_talla', cama)

    def test_hasta_max_variantes_en_el_orden_de_la_tienda(self):
        with patch(f'{MODULO}.MAX_VARIANTES', 2):
            self.assertEqual([v['opcion'] for v in self.ficha()['variantes']], ['S', 'M'])

    def test_ver_producto_trae_lo_mismo_con_el_nombre_y_la_nota_de_la_promocion(self):
        ficha = self.salida('ver_producto', {'codigo': self.zeta.dcasa_codigo_publico})
        variantes = ficha['variantes']
        self.assertEqual([v['opcion'] for v in variantes], ['S', 'M', 'XL'])
        self.assertTrue(variantes[2]['nombre'].endswith('(XL)'), 'un Worker de antes saca la talla del nombre')
        self.assertEqual(variantes[2]['presentacion'], 'caja de 96 pañales (4 paquetes de 24)')
        self.assertIn('nota', variantes[2]['promocion'])
        self.assertEqual(ficha['precio_texto'], 'desde $10.70')

    def test_brian_ve_el_precio_de_cada_talla_y_su_caja(self):
        """Lo que ve Caleb lo ve también el equipo por Brian (MCP): el precio de la plantilla no es el de todas."""
        brian = self.env['brian.herramientas']
        fila = brian._b_fila_producto(self.zeta)
        self.assertTrue(fila['precio_varia_por_variante'])
        self.assertEqual(fila['precios_por_variante'], [
            {'variante': 'S', 'precio': '$12.30'}, {'variante': 'M', 'precio': '$12.30'},
            {'variante': 'XL', 'precio': '$10.70'}])
        self.assertNotIn('precio_varia_por_variante', brian._b_fila_producto(self.cama))
        presentaciones = {v['variante']: v.get('presentacion') for v in brian._b_ficha_producto(self.zeta)['variantes']}
        self.assertEqual(presentaciones[self.talla_xl.display_name], 'caja de 96 pañales (4 paquetes de 24)')
