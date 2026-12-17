"""Caleb y la caja de respuesta con un producto tipo «Combo» de Odoo cuyas partes tienen una sola opción: Caleb lo
cotiza solo (desde el 2026-12-17, ver ``test_combos_caleb.py`` para los combos con tallas); la caja de respuesta no
arma una cotización en cero. Productos y precios inventados."""
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_cotizacion_automatica import CotizarCase
from .test_panel_catalogo import CatalogoCase


def _combo_publicado(env, cama, colchon):
    impuesto = env['brian.herramientas']._b_itbms_venta()
    grupos = env['product.combo'].create([
        {'name': 'Cama', 'combo_item_ids': [(0, 0, {'product_id': cama.product_variant_id.id})]},
        {'name': 'Colchón', 'combo_item_ids': [(0, 0, {'product_id': colchon.product_variant_id.id})]}])
    return env['product.template'].create({
        'name': 'Zzcombo Cama y Colchón', 'default_code': 'ZZ-COMBO', 'type': 'combo', 'list_price': 700.0,
        'sale_ok': True, 'is_published': True, 'taxes_id': [Command.set(impuesto.ids)],
        'combo_ids': [Command.set(grupos.ids)]})


@tagged('post_install', '-at_install')
class TestJuanConCombos(CotizarCase):

    def test_un_combo_de_partes_sin_opciones_se_cotiza_como_lo_arma_odoo(self):
        """Antes (D'CASA) un combo lo armaba una vendedora. Ahora Caleb lo cotiza: cada parte tiene una sola opción, así
        que no hay nada que preguntar; la línea del combo y una por parte, con el precio del combo repartido."""
        combo = _combo_publicado(self.env, self.cama, self.colchon)
        datos = self.cotizar({'codigo': 'ZZ-COMBO'})
        self.assertTrue(datos['creada'], datos)
        (orden,) = self.ordenes()
        linea_combo = orden.order_line.filtered(lambda ln: ln.product_id.product_tmpl_id == combo)
        partes = orden.order_line.filtered(lambda ln: ln.linked_line_id == linea_combo)
        self.assertEqual(partes.product_id, self.cama.product_variant_id | self.colchon.product_variant_id)
        self.assertTrue(all(partes.mapped('combo_item_id')))
        self.assertAlmostEqual(orden.amount_untaxed, 700.0, 2, 'el precio del combo, no la suma de las piezas')
        (fila,) = datos['cotizacion']['lineas']
        self.assertTrue(fila['es_combo'])
        self.assertEqual(fila['precio_unitario_texto'], '$700.00 + ITBMS')
        self.assertEqual(len(fila['lleva']), 2)
        self.assertNotIn('cama + colchón', datos['resumen_para_el_cliente'])

    def test_los_demas_productos_se_siguen_cotizando(self):
        _combo_publicado(self.env, self.cama, self.colchon)
        self.assertTrue(self.cotizar({'codigo': 'ZZ-SOFA'})['creada'])


@tagged('post_install', '-at_install')
class TestCajaDeRespuestaConCombos(CatalogoCase):

    def test_el_boton_cotizacion_no_deja_cotizar_un_combo_en_cero(self):
        combo = _combo_publicado(self.env, self.cama, self.colchon)
        antes = self.env['sale.order'].search_count([])
        with self.assertRaisesRegex(UserError, 'es un combo'):
            self.panel.crear_cotizacion(self.conv.id, [{'variante_id': combo.product_variant_id.id, 'cantidad': 1}])
        self.assertEqual(self.env['sale.order'].search_count([]), antes)
