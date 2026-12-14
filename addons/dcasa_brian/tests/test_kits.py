"""Brian y los kits armables (dcasa_catalogo, ``models/kit.py``): Gerencia los crea y los cambia por MCP (como
``poner_precio_por_par``), la vendedora los ve y los arma en una cotización; el precio del kit sale solo."""
from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestBrianKits(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'taxes_id': [Command.clear()]}
        talla = cls.env['product.attribute'].create({'name': 'BRZ talla kit', 'value_ids': [
            Command.create({'name': n}) for n in ('RN', 'S')]})
        panal = Plantilla.create({**base, 'name': 'BRIANZETA PAÑAL KIT', 'list_price': 50.0, 'attribute_line_ids': [
            Command.create({'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        for variante in panal.product_variant_ids:
            variante.default_code = 'BRK-' + variante.product_template_attribute_value_ids.name
        cls.toallitas = Plantilla.create({**base, 'name': 'BRIANZETA TOALLITAS KIT', 'default_code': 'BRK-TOA',
                                          'list_price': 20.0}).product_variant_id
        cls.vendedora = new_test_user(cls.env, login='brian_kit_vendedora', groups='dcasa_base.group_vendedora')
        cls.gerencia = new_test_user(cls.env, login='brian_kit_gerencia', groups='dcasa_base.group_gerencia')
        cls.cliente = cls.env['res.partner'].create({'name': 'BRIANZETA CLIENTA KIT', 'phone': '6123-4591'})

    def ejecutar(self, usuario, nombre, argumentos):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos)

    def test_crear_cambiar_ver_y_armar(self):
        crear = {'nombre': 'Kit Brianzeta', 'precio': 65, 'piezas': 'BRK-RN / BRK-S + BRK-TOA', 'hasta': '2099-12-24'}
        self.assertFalse(self.ejecutar(self.vendedora, 'crear_kit', crear)['ok'], 'la vendedora no crea kits')
        malo = self.ejecutar(self.gerencia, 'crear_kit', {**crear, 'precio': 75})
        self.assertFalse(malo['ok'])
        self.assertIn('menor que sus piezas', malo['error'])
        respuesta = self.ejecutar(self.gerencia, 'crear_kit', crear)
        self.assertTrue(respuesta['ok'], respuesta)
        kit = self.env['dcasa.kit'].search([('name', '=', 'Kit Brianzeta')])
        self.assertEqual((kit.precio_kit, str(kit.vigente_hasta), len(kit.pieza_ids)), (65.0, '2099-12-24', 2))
        self.assertEqual(respuesta['datos']['piezas'][0]['pieza'], 'BRIANZETA PAÑAL KIT (RN o S)')
        cambio = self.ejecutar(self.gerencia, 'cambiar_kit', {'kit': 'Kit Brianzeta', 'precio': 64})
        self.assertTrue(cambio['ok'], cambio)
        self.assertIn('$65.00 → $64.00', cambio['datos']['mensaje'])
        self.assertFalse(self.ejecutar(self.vendedora, 'cambiar_kit', {'kit': 'Kit Brianzeta', 'precio': 1})['ok'])
        vistos = self.ejecutar(self.vendedora, 'ver_kits', {})
        self.assertTrue(vistos['ok'], vistos)
        self.assertEqual([k['kit'] for k in vistos['datos']['kits']], ['Kit Brianzeta'])
        # Armar: la talla se pregunta si falta.
        sin_talla = self.ejecutar(self.vendedora, 'armar_kit', {'kit': 'Kit Brianzeta', 'cliente': '6123-4591'})
        self.assertFalse(sin_talla['ok'])
        self.assertIn('varias opciones', sin_talla['error'])
        armado = self.ejecutar(self.vendedora, 'armar_kit', {'kit': 'Kit Brianzeta', 'cliente': '6123-4591',
                                                             'opciones': 'S', 'cantidad': 2})
        self.assertTrue(armado['ok'], armado)
        self.assertEqual(armado['datos']['total'], '$128.00')
        self.assertEqual(armado['datos']['el_cliente_ahorra_sin_itbms'], '$12.00')
        self.assertTrue(all(fila.get('kit') == 'Kit Brianzeta' for fila in armado['datos']['lineas']))
        # Apagado: ya no sale en ver_kits ni se arma.
        self.assertTrue(self.ejecutar(self.gerencia, 'cambiar_kit', {'kit': 'Kit Brianzeta', 'activo': False})['ok'])
        self.assertEqual(self.ejecutar(self.vendedora, 'ver_kits', {})['datos']['kits'], [])
        self.assertFalse(self.ejecutar(self.vendedora, 'armar_kit', {'kit': 'Kit Brianzeta', 'opciones': 'S',
                                                                    'cliente': '6123-4591'})['ok'])
