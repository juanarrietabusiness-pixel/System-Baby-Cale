"""Juan y los kits armables (dcasa_catalogo, ``models/kit.py``): ``kits_vigentes`` y la ficha de ``ver_producto`` los
dicen (piezas, opciones, disponibilidad como etiqueta, precio ya escrito y hasta cuándo), y ``cotizar`` con todas las
piezas cobra el kit solo, con «Descuento Kit …» en el resumen. Juan no calcula nada."""
from odoo import Command
from odoo.tests import tagged

from .test_cotizacion_automatica import CotizarCase


@tagged('post_install', '-at_install')
class TestKitsJuan(CotizarCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        talla = cls.env['product.attribute'].create({'name': 'Zztalla kit', 'value_ids': [
            Command.create({'name': n}) for n in ('RN', 'S')]})
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'taxes_id': [Command.clear()]}
        cls.panal = cls.env['product.template'].create({
            **base, 'name': 'ZZPAÑAL KIT JUAN', 'list_price': 50.0, 'attribute_line_ids': [
                Command.create({'attribute_id': talla.id, 'value_ids': [Command.set(talla.value_ids.ids)]})]})
        cls.toallitas = cls.env['product.template'].create({**base, 'name': 'ZZTOALLITAS KIT JUAN',
                                                            'default_code': 'ZZ-TOAK', 'list_price': 20.0})
        almacen = cls.env['stock.warehouse'].search([], limit=1)
        for variante in cls.panal.product_variant_ids | cls.toallitas.product_variant_id:
            cls.stock._update_available_quantity(variante, almacen.lot_stock_id, 9)
        cls.kit = cls.env['dcasa.kit'].create({'name': 'Kit Zz Navidad', 'precio_kit': 65.0, 'pieza_ids': [
            Command.create({'product_ids': [Command.set(cls.panal.product_variant_ids.ids)]}),
            Command.create({'product_ids': [Command.set(cls.toallitas.product_variant_id.ids)]})]})

    def test_kits_vigentes_y_la_ficha(self):
        datos = self.salida('kits_vigentes')
        (kit,) = datos['kits']
        self.assertEqual((kit['nombre'], kit['precio_texto'], kit['todo_disponible']),
                         ('Kit Zz Navidad', '$65.00', True))
        panal, toallitas = kit['piezas']
        self.assertEqual(panal['codigo'], self.panal.dcasa_codigo_publico)
        self.assertEqual([o['disponibilidad'] for o in panal['opciones']], ['disponible', 'disponible'])
        self.assertEqual(toallitas['disponibilidad'], 'disponible')
        self.assertIn('cotizar', datos['nota'])
        ficha = self.salida('ver_producto', {'codigo': self.toallitas.dcasa_codigo_publico})
        self.assertEqual([k['nombre'] for k in ficha['kits']], ['Kit Zz Navidad'])
        # Una pieza sin publicar: el kit no se ofrece.
        self.toallitas.is_published = False
        self.assertEqual(self.salida('kits_vigentes')['kits'], [])

    def test_cotizar_las_piezas_cobra_el_kit(self):
        datos = self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'S'},
                             {'codigo': self.toallitas.dcasa_codigo_publico})
        self.assertIn('cotizacion', datos, datos)
        self.assertAlmostEqual(datos['cotizacion']['total'], 65.0)
        filas = datos['cotizacion']['lineas']
        self.assertTrue(all(fila['kit'] == 'Kit Zz Navidad' for fila in filas))
        self.assertEqual(sorted(fila['precio_unitario_texto'] for fila in filas), ['$20.00', '$50.00'])
        self.assertIn('Descuento Kit Zz Navidad: −$', datos['resumen_para_el_cliente'])
        self.assertIn('Total sin el envío: $65.00', datos['resumen_para_el_cliente'])
        # La misma cotización pedida otra vez se reutiliza (las líneas del kit cuentan como sus productos).
        otra = self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'S'},
                            {'codigo': self.toallitas.dcasa_codigo_publico})
        self.assertTrue(otra['reutilizada'])
