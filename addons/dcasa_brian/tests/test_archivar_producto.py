"""``archivar_producto`` (2026-12-15, pedido del dueño: los «KIT …» que se crearon como productos sueltos cuando
los kits se arman en la venta). Sensible: la tarjeta dice lo que lo lleva antes del clic; solo Gerencia y los
administradores; nunca con existencias, si es pieza de un kit o si lo usa el sistema."""
from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestArchivarProducto(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerencia = new_test_user(cls.env, login='archprod_gerencia', name='Gerencia ArchProd',
                                     groups='base.group_user,dcasa_base.group_gerencia')
        cls.vendedora = new_test_user(cls.env, login='archprod_vendedora', name='Vendedora ArchProd',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True}
        cls.suelto = Plantilla.create({**base, 'name': 'ARCHZETA KIT SUELTO', 'list_price': 60.0})
        cls.pieza = Plantilla.create({**base, 'name': 'ARCHZETA TOALLITAS', 'default_code': 'ARZ-TOA',
                                      'list_price': 20.0})
        cls.otra = Plantilla.create({**base, 'name': 'ARCHZETA FULAR', 'default_code': 'ARZ-FUL', 'list_price': 46.0})
        cls.cliente = cls.env['res.partner'].create({'name': 'ARCHZETA CLIENTA', 'phone': '6123-4592'})

    def ejecutar(self, usuario, argumentos):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar('archivar_producto', argumentos, canal='mcp')

    def confirmar(self, usuario, propuesta):
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        return self.env['brian.herramientas'].with_user(usuario).confirmar(propuesta['accion_id'])

    def test_es_sensible_y_solo_de_gerencia(self):
        self.assertEqual(self.env['brian.herramientas']._todas()['archivar_producto']['nivel'], 'sensible')
        vendedora = {e['name'] for e in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertNotIn('archivar_producto', vendedora)
        self.assertFalse(self.ejecutar(self.vendedora, {'producto': 'ARCHZETA KIT SUELTO', 'motivo': 'x'})['ok'])
        self.assertTrue(self.suelto.active)

    def test_archiva_al_confirmar_y_deja_el_motivo(self):
        cotizacion = self.env['sale.order'].create({'partner_id': self.cliente.id, 'order_line': [
            Command.create({'product_id': self.suelto.product_variant_id.id, 'product_uom_qty': 1})]})
        argumentos = {'producto': 'ARCHZETA KIT SUELTO', 'motivo': 'Repetido: ya es un kit'}
        propuesta = self.ejecutar(self.gerencia, argumentos)
        self.assertTrue(self.suelto.active, 'nada cambia antes del clic')
        tarjeta = propuesta.get('resumen') or propuesta.get('mensaje') or str(propuesta)
        self.assertIn(cotizacion.name, tarjeta, 'la tarjeta dice qué cotización lo lleva')
        resultado = self.confirmar(self.gerencia, propuesta)
        self.assertTrue(resultado.get('ok', True), resultado)
        self.assertFalse(self.suelto.active)
        self.assertFalse(self.suelto.with_context(active_test=False).product_variant_ids.filtered('active'))
        self.assertIn('Repetido: ya es un kit', self.suelto.message_ids[:1].body)
        self.assertEqual(cotizacion.state, 'draft', 'la cotización sigue igual')

    def test_sin_motivo_no(self):
        respuesta = self.ejecutar(self.gerencia, {'producto': 'ARCHZETA KIT SUELTO', 'motivo': '  '})
        self.assertFalse(respuesta['ok'])
        self.assertIn('motivo', respuesta['error'])

    def test_con_existencias_no(self):
        bodega = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.env['stock.quant']._update_available_quantity(self.otra.product_variant_id, bodega.lot_stock_id, 3)
        respuesta = self.ejecutar(self.gerencia, {'producto': 'ARZ-FUL', 'motivo': 'ya no se vende'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('existencias', respuesta['error'])
        self.assertTrue(self.otra.active)

    def test_pieza_de_un_kit_no(self):
        self.env['dcasa.kit'].create({'name': 'Kit Archzeta', 'precio_kit': 60.0, 'pieza_ids': [
            Command.create({'product_ids': [Command.set(self.pieza.product_variant_ids.ids)], 'cantidad': 1}),
            Command.create({'product_ids': [Command.set(self.otra.product_variant_ids.ids)], 'cantidad': 1})]})
        respuesta = self.ejecutar(self.gerencia, {'producto': 'ARZ-TOA', 'motivo': 'x'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('Kit Archzeta', respuesta['error'])
        self.assertTrue(self.pieza.active)

    def test_el_que_usa_el_sistema_no(self):
        premio = self.env.ref('dcasa_socios.product_premio_canje')
        respuesta = self.ejecutar(self.gerencia, {'producto': premio.default_code, 'motivo': 'x'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('lo usa el sistema', respuesta['error'])
        self.assertTrue(premio.active)

    def test_opcion_de_un_combo_no_y_el_combo_si(self):
        """Combos de Odoo (2026-12-17): una opción de un combo a la venta no se archiva; el combo sí."""
        grupo = self.env['product.combo'].create({'name': 'Toallitas', 'combo_item_ids': [
            Command.create({'product_id': self.pieza.product_variant_id.id})]})
        combo = self.env['product.template'].create({'name': 'ARCHZETA COMBO', 'type': 'combo', 'list_price': 18.0,
                                                     'sale_ok': True, 'combo_ids': [Command.set(grupo.ids)]})
        respuesta = self.ejecutar(self.gerencia, {'producto': 'ARZ-TOA', 'motivo': 'x'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('es opción del combo ARCHZETA COMBO', respuesta['error'])
        self.assertTrue(self.pieza.active)
        resultado = self.confirmar(self.gerencia, self.ejecutar(self.gerencia, {'producto': 'ARCHZETA COMBO',
                                                                               'motivo': 'fin de temporada'}))
        self.assertTrue(resultado.get('ok', True), resultado)
        self.assertFalse(combo.active)
        self.assertEqual(combo.combo_ids, grupo, 'sus opciones se quedan como estaban')
        respuesta = self.ejecutar(self.gerencia, {'producto': 'ARZ-TOA', 'motivo': 'x'})
        self.assertTrue(respuesta.get('requiere_confirmacion'), respuesta)   # con el combo archivado, ya se puede
