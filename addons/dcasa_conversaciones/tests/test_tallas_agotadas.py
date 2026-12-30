"""Caleb no ofrece ni cotiza una talla agotada (el dueño, 2026-12-17; herramientas_juan_tallas.py).

Productos, tallas y cajas INVENTADOS (los de ``CombosCalebCase``: un pañal con RN, S y M, la M agotada, unas toallitas
y un combo de los dos). Ninguna cifra del negocio ni dato de una clienta.
"""
import json

from odoo.addons.dcasa_base.disponibilidad import AGOTADO, DISPONIBLE, POCAS
from odoo.tests import tagged

from .test_combos_caleb import CombosCalebCase


@tagged('post_install', '-at_install')
class TestTallasDeHoy(CombosCalebCase):

    def tallas(self):
        return self.salida('tallas_de_hoy')

    def fila(self, datos, plantilla):
        (fila,) = [p for p in datos['productos'] if p['codigo'] == plantilla.dcasa_codigo_publico]
        return fila

    def test_cada_talla_con_su_precio_su_caja_y_su_etiqueta(self):
        panal = self.fila(self.tallas(), self.panal)
        self.assertEqual([(v['opcion'], v['precio_texto'], v['disponibilidad']) for v in panal['variantes']],
                         [('RN', '$15.00', DISPONIBLE), ('S', '$15.00', POCAS), ('M', '$15.00', AGOTADO)])
        self.assertEqual([v.get('presentacion') for v in panal['variantes']], ['Paquete de 40', 'Paquete de 36', None])

    def test_la_lista_corta_de_agotadas_y_la_nota(self):
        datos = self.tallas()
        nombre = self.fila(datos, self.panal)['nombre']
        self.assertIn(f'{nombre} talla M', datos['agotadas'])
        self.assertNotIn(f'{nombre} talla S', datos['agotadas'], 'quedan pocas no es agotado')
        self.assertIn('no se ofrece', datos['nota'])
        self.assertIn('rango de peso', datos['nota'])

    def test_el_combo_con_tallas_tambien_y_lo_de_una_sola_presentacion_no(self):
        datos = self.tallas()
        combo = self.fila(datos, self.combo)
        self.assertEqual([(v['opcion'], v['disponibilidad']) for v in combo['variantes']],
                         [('RN', DISPONIBLE), ('S', POCAS), ('M', AGOTADO)])
        codigos = {p['codigo'] for p in datos['productos']}
        self.assertNotIn(self.toallitas.dcasa_codigo_publico, codigos)
        self.assertNotIn(self.mesa.dcasa_codigo_publico, codigos)

    def test_uno_de_una_sola_presentacion_sale_solo_si_esta_agotado(self):
        """El fular vendido que se ofreció en el saludo (2026-12-30): sale para que no se ofrezca, sin precio."""
        codigo = self.toallitas.dcasa_codigo_publico

        def agotados():
            return {p['codigo']: p for p in self.tallas()['agotados']}
        self.assertNotIn(codigo, agotados())
        self.sin_toallitas()
        self.env.invalidate_all()
        self.assertEqual(agotados()[codigo], {'nombre': self.toallitas._dcasa_nombre_cliente(),
                                                     'codigo': codigo, 'disponibilidad': AGOTADO})
        self.assertIn(self.toallitas._dcasa_nombre_cliente(), self.tallas()['agotadas'])
        # Uno que se vende sin existencias no cuenta como agotado.
        self.toallitas.allow_out_of_stock_order = True
        self.assertNotIn(codigo, agotados())

    def test_lo_que_no_esta_publicado_no_sale(self):
        self.panal.is_published = False
        codigos = {p['codigo'] for p in self.tallas()['productos']}
        self.assertNotIn(self.panal.dcasa_codigo_publico, codigos)

    def test_nunca_un_numero_de_existencias(self):
        texto = json.dumps(self.tallas(), ensure_ascii=False)
        self.assertNotIn('existencias', texto)
        self.assertNotIn('"20"', texto)
        self.assertNotIn('cantidad', texto)

    def test_la_ve_caleb_y_no_es_sensible(self):
        (h,) = [h for h in self.env['brian.herramientas'].with_user(self.juan).catalogo()
                if h['name'] == 'juan_tallas_de_hoy']
        self.assertEqual(h['nivel'], 'lectura')   # el largo de su descripción lo cuida dcasa_brian (TestHerramientas)


@tagged('post_install', '-at_install')
class TestCotizarTallaAgotada(CombosCalebCase):

    def test_una_talla_agotada_no_se_cotiza_y_dice_cuales_hay(self):
        datos = self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'M'})
        self.assertFalse(datos['creada'])
        self.assertEqual(datos['motivo'], 'talla_agotada')
        self.assertEqual(datos['talla_agotada'], 'M')
        self.assertEqual(datos['tallas_que_hay'], [
            {'opcion': 'RN', 'precio_texto': '$15.00', 'disponibilidad': DISPONIBLE, 'presentacion': 'Paquete de 40'},
            {'opcion': 'S', 'precio_texto': '$15.00', 'disponibilidad': POCAS, 'presentacion': 'Paquete de 36'}])
        self.assertIn('agotada', datos['mensaje'])
        self.assertIn('peso', datos['mensaje'])
        self.assertFalse(self.ordenes())

    def test_en_una_cotizacion_de_varias_lineas_tampoco(self):
        datos = self.cotizar({'codigo': self.toallitas.dcasa_codigo_publico},
                             {'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'M'})
        self.assertFalse(datos['creada'])
        self.assertEqual(datos['motivo'], 'talla_agotada')
        self.assertFalse(self.ordenes())

    def test_la_talla_que_hay_si_se_cotiza(self):
        self.assertTrue(self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'S'})['creada'])

    def test_si_el_producto_se_vende_sin_existencias_se_cotiza_como_antes(self):
        self.panal.allow_out_of_stock_order = True
        self.assertTrue(self.cotizar({'codigo': self.panal.dcasa_codigo_publico, 'opcion': 'M'})['creada'])

    def test_un_producto_de_una_sola_presentacion_sigue_como_antes(self):
        """ZZ-MESA no tiene existencias y se cotiza (la vendedora decide; las pruebas de siempre lo usan)."""
        self.assertTrue(self.cotizar({'codigo': 'ZZ-MESA'})['creada'])
