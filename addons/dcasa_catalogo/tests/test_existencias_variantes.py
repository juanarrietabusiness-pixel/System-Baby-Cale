"""Existencias por variante para la lista de Productos (``dcasa_existencias_variantes``, models/product.py).

Pedido del dueño (2026-12-01): la lista de Productos dice lo que hay de cada producto, pero no de cada variante, y 100
pueden ser 99 de una talla y 1 de otra. El interruptor «Por variante» de la lista (dcasa_interfaz) abre cada producto
en sus variantes con estos números; aquí se prueba que son los correctos, que suman lo mismo que la columna Stock y que
se leen de una vez para toda la página (sin una consulta por producto).
"""
from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestExistenciasPorVariante(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        # Los valores se crean al revés de su orden (la G primero): la lista los muestra en el orden de la tienda
        # (la secuencia del atributo), no por nombre, código ni fecha.
        cls.talla = cls.env['product.attribute'].create({'name': 'Zztalla var', 'create_variant': 'always'})
        Valor = cls.env['product.attribute.value']
        cls.grande = Valor.create({'name': 'Zzg', 'attribute_id': cls.talla.id, 'sequence': 30})
        cls.mediana = Valor.create({'name': 'Zzm', 'attribute_id': cls.talla.id, 'sequence': 20})
        cls.recien = Valor.create({'name': 'Zzrn', 'attribute_id': cls.talla.id, 'sequence': 10})
        cls.color = cls.env['product.attribute'].create({'name': 'Zzcolor var', 'create_variant': 'always',
                                                         'sequence': 99, 'value_ids': [
                                                             Command.create({'name': 'Zzrosado', 'sequence': 1}),
                                                             Command.create({'name': 'Zzceleste', 'sequence': 2})]})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True}
        cls.panal = Plantilla.create({
            **base, 'name': 'ZZPAÑAL POR VARIANTE', 'list_price': 100.0,
            'attribute_line_ids': [Command.create({
                'attribute_id': cls.talla.id,
                'value_ids': [Command.set((cls.grande | cls.mediana | cls.recien).ids)]})]})
        # El precio de la talla: lo de la plantilla más el extra de la talla.
        cls.panal.attribute_line_ids.product_template_value_ids.filtered(
            lambda v: v.product_attribute_value_id == cls.grande).price_extra = 50.0
        cls.v = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        for nombre, codigo in (('Zzrn', 'ZZV-RN'), ('Zzm', 'ZZV-M'), ('Zzg', 'ZZV-G')):
            cls.v[nombre].default_code = codigo
        cls.fular = Plantilla.create({
            **base, 'name': 'ZZFULAR DOS ATRIBUTOS', 'list_price': 300.0,
            'attribute_line_ids': [
                Command.create({'attribute_id': cls.talla.id,
                                'value_ids': [Command.set((cls.mediana | cls.grande).ids)]}),
                Command.create({'attribute_id': cls.color.id, 'value_ids': [Command.set(cls.color.value_ids.ids)]}),
            ]})
        cls.una_sola = Plantilla.create({**base, 'name': 'ZZTOALLITAS UNA VARIANTE', 'list_price': 50.0})
        cls.servicio = Plantilla.create({
            'type': 'service', 'name': 'ZZSERVICIO CON VARIANTES', 'list_price': 10.0,
            'attribute_line_ids': [Command.create({
                'attribute_id': cls.talla.id, 'value_ids': [Command.set((cls.mediana | cls.grande).ids)]})]})

        cls.ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)],
                                                          limit=1).lot_stock_id
        Quant = cls.env['stock.quant']
        # El caso del pedido: 100 que son 99 de una talla y 1 de otra (y ninguna de la tercera).
        Quant._update_available_quantity(cls.v['Zzm'], cls.ubicacion, 99)
        Quant._update_available_quantity(cls.v['Zzg'], cls.ubicacion, 1)
        Quant._update_available_quantity(cls.una_sola.product_variant_id, cls.ubicacion, 7)
        for indice, variante in enumerate(cls.fular.product_variant_ids, start=1):
            Quant._update_available_quantity(variante, cls.ubicacion, indice)

    def filas(self, plantilla, usuario=None):
        modelo = plantilla.with_user(usuario) if usuario else plantilla
        modelo.invalidate_recordset(['dcasa_existencias_variantes'])
        return modelo.dcasa_existencias_variantes

    # ------------------------------------------------------------------ las cifras

    def test_cien_son_noventa_y_nueve_mas_uno(self):
        self.assertEqual(self.panal.dcasa_stock, 100, 'la columna Stock suma todas las tallas')
        filas = self.filas(self.panal)
        self.assertEqual([(f['nombre'], f['stock']) for f in filas],
                         [('Zzrn', 0), ('Zzm', 99), ('Zzg', 1)])

    def test_cada_variante_trae_su_codigo_y_su_precio(self):
        filas = {f['nombre']: f for f in self.filas(self.panal)}
        self.assertEqual(filas['Zzm']['codigo'], 'ZZV-M')
        self.assertEqual(filas['Zzm']['id'], self.v['Zzm'].id)
        self.assertEqual(filas['Zzm']['precio'], 100.0)
        self.assertEqual(filas['Zzg']['precio'], 150.0, 'el precio de la talla, con su extra')

    def test_las_variantes_suman_lo_mismo_que_la_columna_stock(self):
        for plantilla in self.panal | self.fular:
            with self.subTest(plantilla.name):
                self.assertEqual(sum(f['stock'] for f in self.filas(plantilla)), plantilla.dcasa_stock)

    def test_en_el_orden_de_sus_atributos_y_con_el_nombre_que_las_distingue(self):
        nombres = [f['nombre'] for f in self.filas(self.fular)]
        self.assertEqual(nombres, ['Zzm, Zzrosado', 'Zzm, Zzceleste', 'Zzg, Zzrosado', 'Zzg, Zzceleste'])

    def test_una_variante_archivada_ya_no_sale(self):
        self.v['Zzg'].active = False
        self.panal.invalidate_recordset(['product_variant_ids', 'product_variant_count'])
        self.assertEqual([f['nombre'] for f in self.filas(self.panal)], ['Zzrn', 'Zzm'])

    def test_sin_variantes_o_sin_inventario_no_hay_nada_que_abrir(self):
        self.assertFalse(self.filas(self.una_sola), 'una sola variante: se ve como siempre')
        self.assertFalse(self.filas(self.servicio), 'no controla inventario: no hay existencias que mostrar')

    # ------------------------------------------------------------------ quién lo ve

    def test_la_vendedora_ve_el_stock_y_quien_ve_inventario_tambien_a_la_mano_y_previsto(self):
        vendedora = new_test_user(self.env, login='vende_variantes',
                                  groups='base.group_user,sales_team.group_sale_salesman')
        self.assertFalse(vendedora.has_group('stock.group_stock_user'))
        filas = {f['nombre']: f for f in self.filas(self.panal, vendedora)}
        self.assertEqual(filas['Zzm']['stock'], 99, 'lo mismo que ya ve en la columna Stock')
        self.assertNotIn('a_la_mano', filas['Zzm'], 'esas columnas son del grupo de inventario')
        bodega = new_test_user(self.env, login='bodega_variantes', groups='base.group_user,stock.group_stock_user')
        filas = {f['nombre']: f for f in self.filas(self.panal, bodega)}
        self.assertEqual((filas['Zzm']['a_la_mano'], filas['Zzm']['previsto']), (99, 99))

    def test_se_lee_con_el_acceso_normal_de_la_lista(self):
        """La pantalla lo pide con un ``read`` común: no hay un método nuevo que se pueda llamar desde afuera."""
        vendedora = new_test_user(self.env, login='vende_variantes_rpc',
                                  groups='base.group_user,sales_team.group_sale_salesman')
        leidos = (self.panal | self.una_sola).with_user(vendedora).read(['dcasa_existencias_variantes'])
        por_id = {fila['id']: fila['dcasa_existencias_variantes'] for fila in leidos}
        self.assertEqual(len(por_id[self.panal.id]), 3)
        self.assertFalse(por_id[self.una_sola.id])

    # ------------------------------------------------------------------ que no ponga lenta la lista

    def test_toda_la_pagina_con_las_mismas_consultas_que_un_solo_producto(self):
        """Sin una consulta por producto: leer 2 productos o 12 cuesta lo mismo."""
        Plantilla = self.env['product.template']
        muchos = Plantilla.create([{
            'type': 'consu', 'is_storable': True, 'name': f'ZZLOTE VARIANTES {i:02d}',
            'attribute_line_ids': [Command.create({
                'attribute_id': self.talla.id, 'value_ids': [Command.set((self.mediana | self.grande).ids)]})],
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
