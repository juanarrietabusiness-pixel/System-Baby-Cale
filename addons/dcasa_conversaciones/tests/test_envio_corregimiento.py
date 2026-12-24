"""El precio por el corregimiento (pedido del dueño, 2026-12-23): como mucho, una pregunta.

Los lugares y los precios son los del fixture de prueba y otros inventados: ninguno es de la dueña ni de una clienta."""
import json

from odoo.tests import tagged

from .test_envios_juan import EnviosJuanCase


@tagged('post_install', '-at_install')
class TestEnvioPorElCorregimiento(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Lugar = cls.env['dcasa.envio.lugar'].with_user(cls.gerencia)
        cls.ejemplo = cls.Lugar.search([('name', '=', 'Juan Ejemplo'), ('tipo', '=', 'corregimiento')])
        # Edificios de ese corregimiento que se parecen a lo que escribe la clienta, con otros precios.
        cls.edificios = cls.Lugar.create([
            {'name': nombre, 'tipo': 'edificio', 'corr': 'Juan Ejemplo', 'dist': 'Panamá', 'prov': 'Panamá', 'km': km}
            for nombre, km in (('Zafiro Towers', 55.0), ('Rubí Towers', 70.0), ('Ópalo Towers', 85.0))])

    def assertPrecioDelCorregimiento(self, datos):
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', self.ejemplo.id), datos)
        self.assertIn('no le pidas otra referencia', datos['instruccion'])

    def test_su_edificio_no_esta_en_la_tabla_y_dijo_su_corregimiento(self):
        for texto in ('PH Los Cometas Towers, Juan Ejemplo', 'edificio Cometas en Juan Ejemplo',
                      'Cometas, corregimiento de Juan Ejemplo, Panamá'):
            with self.subTest(texto=texto):
                self.conv.sudo().envio_eleccion = False
                self.assertPrecioDelCorregimiento(self.una(lugar=texto))
        # Queda como el lugar confirmado: agregar_envio lo reconoce.
        self.assertTrue(self.env['brian.herramientas']._j_envio_cotizado_en_la_conversacion(self.conv, self.ejemplo.id))

    def test_pegado_a_otra_palabra_puede_ser_el_nombre_de_una_barriada_y_se_pregunta(self):
        datos = self.una(lugar='Colinas Juan Ejemplo')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.ejemplo.id))
        self.assertNotIn('$', json.dumps(datos, ensure_ascii=False))
        self.assertEqual(self.una(lugar_id=self.ejemplo.id, lugar_confirmado=True)['estado'], 'precio')

    def test_si_su_edificio_si_esta_en_la_tabla_es_ese(self):
        datos = self.una(lugar='Zafiro Towers, Juan Ejemplo')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.edificios[0].id))

    def test_solo_el_corregimiento_se_confirma_una_vez_y_despues_de_otra_busqueda_no_se_pregunta(self):
        self.assertEqual(self.una(lugar='Juan Ejemplo')['estado'], 'confirmar_lugar')
        self.conv.sudo().envio_eleccion = False
        self.assertEqual(self.una(lugar='towers')['estado'], 'varios')
        self.assertPrecioDelCorregimiento(self.una(lugar='Juan Ejemplo'))

    def test_no_es_ninguno_pero_ya_habia_dicho_su_corregimiento(self):
        self.Lugar.create({'name': 'Zafiro Towers Norte', 'tipo': 'edificio', 'corr': 'Juan Ejemplo',
                           'dist': 'Panamá', 'prov': 'Panamá', 'km': 60.0})
        self.assertEqual(self.una(lugar='Zafiro, Juan Ejemplo')['estado'], 'varios')
        self.assertPrecioDelCorregimiento(self.una(no_es_ninguno=True))
        # Y si tampoco: su ubicación, sin dar vueltas.
        self.assertEqual(self.una(no_es_ninguno=True)['estado'], 'pedir_ubicacion')

    def test_el_mismo_nombre_en_otra_provincia_sin_precio_no_estorba(self):
        self.Lugar.create({'name': 'Juan Ejemplo', 'tipo': 'corregimiento', 'corr': 'Juan Ejemplo',
                           'dist': 'Distrito Lejano', 'prov': 'Provincia Lejana', 'km': 400.0})
        datos = self.una(lugar='Juan Ejemplo')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.ejemplo.id))

    def test_dos_corregimientos_con_precio_y_el_mismo_nombre_no_se_adivina(self):
        self.Lugar.create({'name': 'Juan Ejemplo', 'tipo': 'corregimiento', 'corr': 'Juan Ejemplo',
                           'dist': 'San Miguelito', 'prov': 'Panamá', 'km': 90.0})
        self.assertNotEqual(self.una(lugar='PH Cometas, Juan Ejemplo')['estado'], 'precio')

    def test_todos_los_parecidos_en_el_mismo_corregimiento_y_al_mismo_precio_no_se_listan(self):
        self.Lugar.create([
            {'name': f'Lomas Doradas {n}', 'tipo': 'barrio', 'corr': 'Juan Ejemplo', 'dist': 'Panamá', 'prov': 'Panamá',
             'km': 40.0, 'peaje': True} for n in ('Norte', 'Sur', 'Este')])
        datos = self.una(lugar='Lomas Doradas')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.ejemplo.id))
        self.conv.sudo().envio_eleccion = False
        self.assertPrecioDelCorregimiento(self.una(lugar='Lomas Doradas, Juan Ejemplo'))
