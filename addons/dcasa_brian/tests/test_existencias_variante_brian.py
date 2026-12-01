"""Brian y las existencias por variante (pedido del dueño, 2026-12-01): ``ver_existencias_por_variante``.

Lo mismo que la lista de Productos con el interruptor «Por variante» (dcasa_interfaz): cuánto hay de cada talla o
color, con las cifras de ``product.template._dcasa_existencias_por_variante`` (dcasa_catalogo), también por MCP.
"""
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


class DatosConTallas:
    """Un pañal con tres tallas (99 + 1 + 0 = 100), unas toallitas de una sola variante y un servicio con tallas."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        talla = cls.env['product.attribute'].create({'name': 'Brianzeta talla', 'create_variant': 'always'})
        Valor = cls.env['product.attribute.value']
        # Creadas al revés de su orden: Brian las dice en el orden de la tienda (la secuencia), no por código.
        grande = Valor.create({'name': 'G', 'attribute_id': talla.id, 'sequence': 30})
        mediana = Valor.create({'name': 'M', 'attribute_id': talla.id, 'sequence': 20})
        recien = Valor.create({'name': 'RN', 'attribute_id': talla.id, 'sequence': 10})
        cls.categoria = cls.env['product.category'].create({'name': 'Brianzeta Pañales'})
        cls.otra_categoria = cls.env['product.category'].create({'name': 'Brianzeta Otros'})
        cls.panal = cls.env['product.template'].create({
            'name': 'BRIANZETA PAÑAL POR TALLA', 'type': 'consu', 'is_storable': True, 'list_price': 20.0,
            'categ_id': cls.categoria.id,
            'attribute_line_ids': [Command.create({
                'attribute_id': talla.id, 'value_ids': [Command.set((grande | mediana | recien).ids)]})]})
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        for nombre, codigo in (('RN', 'BRZ-PAN-RN'), ('M', 'BRZ-PAN-M'), ('G', 'BRZ-PAN-G')):
            variantes[nombre].default_code = codigo
        cls.toallitas = cls.env['product.template'].create({
            'name': 'BRIANZETA TOALLITAS UNA VARIANTE', 'type': 'consu', 'is_storable': True, 'list_price': 5.0,
            'default_code': 'BRZ-TOA-1', 'categ_id': cls.otra_categoria.id})
        cls.servicio = cls.env['product.template'].create({
            'name': 'BRIANZETA ENVOLTURA CON TALLAS', 'type': 'service', 'list_price': 3.0,
            'attribute_line_ids': [Command.create({
                'attribute_id': talla.id, 'value_ids': [Command.set((mediana | grande).ids)]})]})
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        Quant = cls.env['stock.quant']
        Quant._update_available_quantity(variantes['M'], ubicacion, 99)
        Quant._update_available_quantity(variantes['G'], ubicacion, 1)
        Quant._update_available_quantity(cls.toallitas.product_variant_id, ubicacion, 7)


@tagged('post_install', '-at_install')
class TestExistenciasPorVarianteBrian(DatosConTallas, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendedora = new_test_user(cls.env, login='brian_var_vendedora', groups='dcasa_base.group_vendedora')

    def datos(self, argumentos):
        respuesta = self.env['brian.herramientas'].with_user(self.vendedora).ejecutar(
            'ver_existencias_por_variante', argumentos)
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def test_es_de_lectura_y_la_ve_la_vendedora(self):
        especificacion = self.env['brian.herramientas']._todas()['ver_existencias_por_variante']
        self.assertEqual((especificacion['nivel'], especificacion['categoria']), ('lectura', 'catalogo'))
        nombres = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertIn('ver_existencias_por_variante', nombres)

    def test_cien_son_noventa_y_nueve_mas_uno(self):
        datos = self.datos({'producto': 'Brianzeta pañal'})
        self.assertEqual(datos['encontrados'], 1)
        panal = datos['productos'][0]
        self.assertEqual(panal['producto'], 'BRIANZETA PAÑAL POR TALLA')
        self.assertEqual(panal['existencias_total'], 100)
        self.assertEqual(self.panal.dcasa_stock, 100, 'lo mismo que la columna Stock de la lista')
        self.assertEqual(panal['variantes'], [
            {'variante': 'RN', 'codigo': 'BRZ-PAN-RN', 'existencias': 0},
            {'variante': 'M', 'codigo': 'BRZ-PAN-M', 'existencias': 99},
            {'variante': 'G', 'codigo': 'BRZ-PAN-G', 'existencias': 1},
        ], 'en el orden de las tallas de la tienda, con lo que hay de cada una')
        self.assertEqual(panal['sin_existencias'], ['RN'])

    def test_por_el_codigo_de_una_talla_dice_el_producto_entero(self):
        datos = self.datos({'producto': 'BRZ-PAN-G'})
        self.assertEqual([v['variante'] for v in datos['productos'][0]['variantes']], ['RN', 'M', 'G'])

    def test_una_sola_variante_o_sin_inventario_lo_dice(self):
        toallitas = self.datos({'producto': 'BRZ-TOA-1'})['productos'][0]
        self.assertEqual(toallitas['existencias'], 7)
        self.assertNotIn('variantes', toallitas)
        self.assertIn('una sola variante', toallitas['nota'])
        servicio = self.datos({'producto': 'Brianzeta envoltura'})['productos'][0]
        self.assertNotIn('variantes', servicio)
        self.assertIn('No controla inventario', servicio['nota'])

    def test_sin_producto_trae_solo_los_que_tienen_variantes(self):
        datos = self.datos({'categoria': 'Brianzeta Pañales'})
        self.assertEqual([p['producto'] for p in datos['productos']], ['BRIANZETA PAÑAL POR TALLA'])
        self.assertEqual(datos['productos'][0]['existencias_total'], 100)
        self.assertFalse(self.datos({'categoria': 'Brianzeta Otros'})['productos'],
                         'las toallitas tienen una sola variante: no hay nada que abrir')
        todos = self.datos({'limite': 20})['productos']
        nombres = [p['producto'] for p in todos]
        self.assertIn('BRIANZETA PAÑAL POR TALLA', nombres)
        self.assertNotIn('BRIANZETA ENVOLTURA CON TALLAS', nombres, 'sin inventario no entra')
        self.assertNotIn('BRIANZETA TOALLITAS UNA VARIANTE', nombres)


@tagged('post_install', '-at_install')
class TestExistenciasPorVarianteMCP(DatosConTallas, HttpCase):
    """Por MCP, con la clave de API de la persona: la misma herramienta y las mismas cifras."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usuario = new_test_user(cls.env, login='brian_var_mcp', groups='dcasa_base.group_vendedora')
        cls.clave = cls.env['res.users.apikeys'].with_user(cls.usuario).sudo()._generate(
            'brian', 'Cliente MCP de variantes', fields.Datetime.now() + timedelta(days=1))

    def rpc(self, metodo, params):
        respuesta = self.url_open('/brian/mcp', data=json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': metodo, 'params': params}), headers={
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
            'Authorization': f'Bearer {self.clave}'})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['result']

    def test_por_mcp(self):
        herramientas = {h['name']: h for h in self.rpc('tools/list', {})['tools']}
        herramienta = herramientas['ver_existencias_por_variante']
        self.assertTrue(herramienta['annotations']['readOnlyHint'])
        self.assertFalse(herramienta['annotations']['destructiveHint'])
        resultado = self.rpc('tools/call', {'name': 'ver_existencias_por_variante',
                                            'arguments': {'producto': 'BRZ-PAN-M'}})
        self.assertFalse(resultado['isError'], resultado)
        panal = resultado['structuredContent']['productos'][0]
        self.assertEqual([(v['variante'], v['existencias']) for v in panal['variantes']],
                         [('RN', 0), ('M', 99), ('G', 1)])
