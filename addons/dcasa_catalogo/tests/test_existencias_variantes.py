"""Existencias por variante para la lista de Productos (``dcasa_existencias_variantes``, models/product.py).

Pedido de la dueña (2026-12-01): «la lista muestra lo que hay de cada producto, pero no de cada variante: 100 de un
producto con dos variantes pueden ser 99 + 1 y nos estaríamos engañando». El interruptor «Por variante» de la lista
(dcasa_interfaz) abre cada producto en sus variantes con estos números; aquí se prueba que son los correctos, que
suman lo mismo que la columna Stock y que se leen de una vez para toda la página (sin una consulta por producto).
"""
from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestExistenciasPorVariante(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        # Los valores se crean al revés de su orden (King primero): la lista los muestra en el orden de la dueña
        # (la secuencia del atributo), no por nombre, código ni fecha.
        cls.tamano = cls.env['product.attribute'].create({'name': 'Zztamaño var', 'create_variant': 'always'})
        Valor = cls.env['product.attribute.value']
        cls.king = Valor.create({'name': 'Zzking', 'attribute_id': cls.tamano.id, 'sequence': 30})
        cls.queen = Valor.create({'name': 'Zzqueen', 'attribute_id': cls.tamano.id, 'sequence': 20})
        cls.twin = Valor.create({'name': 'Zztwin', 'attribute_id': cls.tamano.id, 'sequence': 10})
        cls.color = cls.env['product.attribute'].create({'name': 'Zzcolor var', 'create_variant': 'always',
                                                         'sequence': 99, 'value_ids': [
                                                             Command.create({'name': 'Zznegro', 'sequence': 1}),
                                                             Command.create({'name': 'Zzgris', 'sequence': 2})]})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True}
        cls.colchon = Plantilla.create({
            **base, 'name': 'ZZCOLCHÓN POR VARIANTE', 'list_price': 100.0,
            'attribute_line_ids': [Command.create({
                'attribute_id': cls.tamano.id, 'value_ids': [Command.set((cls.king | cls.queen | cls.twin).ids)]})]})
        # El precio de la medida: lo de la plantilla más el extra de la medida.
        cls.colchon.attribute_line_ids.product_template_value_ids.filtered(
            lambda v: v.product_attribute_value_id == cls.king).price_extra = 50.0
        cls.v = {v.product_template_attribute_value_ids.name: v for v in cls.colchon.product_variant_ids}
        for nombre, codigo in (('Zztwin', 'ZZV-T'), ('Zzqueen', 'ZZV-Q'), ('Zzking', 'ZZV-K')):
            cls.v[nombre].default_code = codigo
        cls.cama = Plantilla.create({
            **base, 'name': 'ZZCAMA DOS ATRIBUTOS', 'list_price': 300.0,
            'attribute_line_ids': [
                Command.create({'attribute_id': cls.tamano.id, 'value_ids': [Command.set((cls.queen | cls.king).ids)]}),
                Command.create({'attribute_id': cls.color.id, 'value_ids': [Command.set(cls.color.value_ids.ids)]}),
            ]})
        cls.una_sola = Plantilla.create({**base, 'name': 'ZZMESA UNA VARIANTE', 'list_price': 50.0})
        cls.servicio = Plantilla.create({
            'type': 'service', 'name': 'ZZSERVICIO CON VARIANTES', 'list_price': 10.0,
            'attribute_line_ids': [Command.create({
                'attribute_id': cls.tamano.id, 'value_ids': [Command.set((cls.queen | cls.king).ids)]})]})

        cls.ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)],
                                                          limit=1).lot_stock_id
        Quant = cls.env['stock.quant']
        # El caso de la dueña: 100 que son 99 de una medida y 1 de otra (y ninguna de la tercera).
        Quant._update_available_quantity(cls.v['Zzqueen'], cls.ubicacion, 99)
        Quant._update_available_quantity(cls.v['Zzking'], cls.ubicacion, 1)
        Quant._update_available_quantity(cls.una_sola.product_variant_id, cls.ubicacion, 7)
        for indice, variante in enumerate(cls.cama.product_variant_ids, start=1):
            Quant._update_available_quantity(variante, cls.ubicacion, indice)

    def filas(self, plantilla, usuario=None):
        modelo = plantilla.with_user(usuario) if usuario else plantilla
        modelo.invalidate_recordset(['dcasa_existencias_variantes'])
        return modelo.dcasa_existencias_variantes

    # ------------------------------------------------------------------ las cifras

    def test_cien_son_noventa_y_nueve_mas_uno(self):
        self.assertEqual(self.colchon.dcasa_stock, 100, 'la columna Stock suma todas las medidas')
        filas = self.filas(self.colchon)
        self.assertEqual([(f['nombre'], f['stock']) for f in filas],
                         [('Zztwin', 0), ('Zzqueen', 99), ('Zzking', 1)])

    def test_cada_variante_trae_su_codigo_y_su_precio(self):
        filas = {f['nombre']: f for f in self.filas(self.colchon)}
        self.assertEqual(filas['Zzqueen']['codigo'], 'ZZV-Q')
        self.assertEqual(filas['Zzqueen']['id'], self.v['Zzqueen'].id)
        self.assertEqual(filas['Zzqueen']['precio'], 100.0)
        self.assertEqual(filas['Zzking']['precio'], 150.0, 'el precio de la medida, con su extra')

    def test_las_variantes_suman_lo_mismo_que_la_columna_stock(self):
        for plantilla in self.colchon | self.cama:
            with self.subTest(plantilla.name):
                self.assertEqual(sum(f['stock'] for f in self.filas(plantilla)), plantilla.dcasa_stock)

    def test_en_el_orden_de_sus_atributos_y_con_el_nombre_que_las_distingue(self):
        nombres = [f['nombre'] for f in self.filas(self.cama)]
        self.assertEqual(nombres, ['Zzqueen, Zznegro', 'Zzqueen, Zzgris', 'Zzking, Zznegro', 'Zzking, Zzgris'])

    def test_una_variante_archivada_ya_no_sale(self):
        self.v['Zzking'].active = False
        self.colchon.invalidate_recordset(['product_variant_ids', 'product_variant_count'])
        self.assertEqual([f['nombre'] for f in self.filas(self.colchon)], ['Zztwin', 'Zzqueen'])

    def test_sin_variantes_o_sin_inventario_no_hay_nada_que_abrir(self):
        self.assertFalse(self.filas(self.una_sola), 'una sola variante: se ve como siempre')
        self.assertFalse(self.filas(self.servicio), 'no controla inventario: no hay existencias que mostrar')

    # ------------------------------------------------------------------ quién lo ve

    def test_la_vendedora_ve_el_stock_y_quien_ve_inventario_tambien_a_la_mano_y_previsto(self):
        vendedora = new_test_user(self.env, login='vende_variantes',
                                  groups='base.group_user,sales_team.group_sale_salesman')
        self.assertFalse(vendedora.has_group('stock.group_stock_user'))
        filas = {f['nombre']: f for f in self.filas(self.colchon, vendedora)}
        self.assertEqual(filas['Zzqueen']['stock'], 99, 'lo mismo que ya ve en la columna Stock')
        self.assertNotIn('a_la_mano', filas['Zzqueen'], 'esas columnas son del grupo de inventario')
        bodega = new_test_user(self.env, login='bodega_variantes', groups='base.group_user,stock.group_stock_user')
        filas = {f['nombre']: f for f in self.filas(self.colchon, bodega)}
        self.assertEqual((filas['Zzqueen']['a_la_mano'], filas['Zzqueen']['previsto']), (99, 99))

    def test_se_lee_con_el_acceso_normal_de_la_lista(self):
        """La pantalla lo pide con un ``read`` común: no hay un método nuevo que se pueda llamar desde afuera."""
        vendedora = new_test_user(self.env, login='vende_variantes_rpc',
                                  groups='base.group_user,sales_team.group_sale_salesman')
        leidos = (self.colchon | self.una_sola).with_user(vendedora).read(['dcasa_existencias_variantes'])
        por_id = {fila['id']: fila['dcasa_existencias_variantes'] for fila in leidos}
        self.assertEqual(len(por_id[self.colchon.id]), 3)
        self.assertFalse(por_id[self.una_sola.id])

    # ------------------------------------------------------------------ que no ponga lenta la lista

    def test_toda_la_pagina_con_las_mismas_consultas_que_un_solo_producto(self):
        """Sin una consulta por producto: leer 2 productos o 12 cuesta lo mismo."""
        Plantilla = self.env['product.template']
        muchos = Plantilla.create([{
            'type': 'consu', 'is_storable': True, 'name': f'ZZLOTE VARIANTES {i:02d}',
            'attribute_line_ids': [Command.create({
                'attribute_id': self.tamano.id, 'value_ids': [Command.set((self.queen | self.king).ids)]})],
        } for i in range(12)])
        for variante in muchos.product_variant_ids:
            self.env['stock.quant']._update_available_quantity(variante, self.ubicacion, 3)

        def consultas(plantillas):
            self.env.invalidate_all()
            antes = self.env.cr.sql_log_count
            plantillas.read(['dcasa_existencias_variantes'])
            return self.env.cr.sql_log_count - antes

        pocos, todos = consultas(muchos[:2]), consultas(muchos)
        self.assertLessEqual(todos, pocos, f'12 productos: {todos} consultas; 2 productos: {pocos}')
        self.assertTrue(all(len(f) == 2 for f in muchos.mapped('dcasa_existencias_variantes')))
