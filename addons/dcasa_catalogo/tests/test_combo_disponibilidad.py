"""La disponibilidad real de un producto «Combo» de Odoo (pedido del dueño, 2026-12-17): antes un combo decía siempre
«disponible» porque no tiene existencias propias. Ahora dice lo de sus partes: la peor de sus partes, y cada parte la
mejor de sus opciones (las tallas). Productos inventados, ninguna cifra del negocio."""
from odoo import Command
from odoo.addons.dcasa_base.disponibilidad import AGOTADO, DISPONIBLE, POCAS
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestComboDisponibilidad(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plantilla = cls.env['product.template']
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'taxes_id': [Command.clear()]}
        talla = cls.env['product.attribute'].create({
            'name': 'ZZTalla combo disp', 'create_variant': 'always',
            'value_ids': [Command.create({'name': n}) for n in ('RN', 'S', 'M')]})
        cls.panal = Plantilla.create({**base, 'name': 'ZZPAÑAL COMBO DISP', 'list_price': 15.0, 'attribute_line_ids': [
            Command.create({'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        variantes = {v.product_template_attribute_value_ids.name: v for v in cls.panal.product_variant_ids}
        cls.rn, cls.s, cls.m = variantes['RN'], variantes['S'], variantes['M']
        cls.wipes = Plantilla.create({**base, 'name': 'ZZWIPES COMBO DISP', 'list_price': 20.0}).product_variant_id
        cls.ubicacion = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        cls.poner(cls.rn, 20)
        cls.poner(cls.s, 2)      # pocas (umbral 5)
        cls.poner(cls.wipes, 30)  # M: agotada
        grupos = cls.env['product.combo'].create([
            {'name': 'Pañal', 'sequence': 1, 'combo_item_ids': [
                Command.create({'product_id': v.id}) for v in (cls.m, cls.s, cls.rn)]},
            {'name': 'Wipes', 'sequence': 2, 'combo_item_ids': [Command.create({'product_id': cls.wipes.id})]}])
        cls.combo = Plantilla.create({
            'name': 'ZZCOMBO DISP', 'type': 'combo', 'sale_ok': True, 'list_price': 30.0,
            'taxes_id': [Command.clear()], 'combo_ids': [Command.set(grupos.ids)]})

    @classmethod
    def poner(cls, variante, cantidad):
        cls.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': variante.id, 'location_id': cls.ubicacion.id,
            'inventory_quantity': cantidad})._apply_inventory()

    def test_partes_con_sus_tallas_en_el_orden_de_la_tienda(self):
        partes = self.combo._dcasa_partes_del_combo()
        self.assertEqual([p['nombre'] for p in partes], ['Pañal', 'Wipes'])
        self.assertEqual([(o['talla'], o['disponibilidad']) for o in partes[0]['opciones']],
                         [('RN', DISPONIBLE), ('S', POCAS), ('M', AGOTADO)])
        self.assertEqual(partes[0]['disponibilidad'], DISPONIBLE, 'la parte dice la mejor de sus tallas')
        self.assertEqual(partes[1]['opciones'][0]['variante'], self.wipes)
        self.assertEqual(self.panal._dcasa_partes_del_combo(), [], 'un producto normal no tiene partes')

    def test_el_combo_dice_la_peor_de_sus_partes(self):
        self.assertEqual(self.combo._dcasa_disponibilidad(), DISPONIBLE)
        self.assertEqual(self.combo._dcasa_disponibilidad_ficha(),
                         {'estado': DISPONIBLE, 'texto': 'Disponible'})
        self.poner(self.wipes, 0)
        self.assertEqual(self.combo._dcasa_disponibilidad(), AGOTADO, 'sin wipes no hay combo')
        self.assertEqual(self.combo._dcasa_disponibilidad_ficha()['texto'], 'Agotado')

    def test_con_la_talla_escogida(self):
        self.assertEqual(self.combo._dcasa_disponibilidad_combo(self.s), POCAS)
        self.assertEqual(self.combo._dcasa_disponibilidad_combo(self.m), AGOTADO)
        self.assertEqual(self.combo._dcasa_disponibilidad_combo(self.rn | self.wipes), DISPONIBLE)

    def test_una_talla_archivada_o_que_no_se_vende_cuenta_como_agotada(self):
        self.rn.active = False
        self.assertEqual(self.combo._dcasa_disponibilidad_combo(self.rn), AGOTADO)
        self.assertEqual(self.combo._dcasa_partes_del_combo()[0]['disponibilidad'], POCAS, 'queda la S')
        self.wipes.product_tmpl_id.sale_ok = False
        self.assertEqual(self.combo._dcasa_disponibilidad(), AGOTADO)

    def test_que_combos_llevan_una_talla(self):
        self.assertEqual(self.s._dcasa_combos_que_lo_llevan(), self.combo)
        self.assertEqual(self.wipes._dcasa_combos_que_lo_llevan(), self.combo)
        otro = self.env['product.template'].create({'type': 'consu', 'name': 'ZZSUELTO'}).product_variant_id
        self.assertFalse(otro._dcasa_combos_que_lo_llevan())
        self.combo.active = False
        self.assertFalse(self.s.with_context(active_test=False)._dcasa_combos_que_lo_llevan(),
                         'un combo archivado no se sugiere, ni sin el filtro de archivados')
        self.combo.write({'active': True, 'sale_ok': False})
        self.assertFalse(self.s._dcasa_combos_que_lo_llevan(), 'un combo que no se vende no se sugiere')
