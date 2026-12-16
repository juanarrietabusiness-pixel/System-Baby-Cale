"""``ver_ia_de_brian`` y ``cambiar_ia_de_brian`` (2026-12-16: Meta retiró los modelos «contributor» y Brian se quedó en
uno sin que se pudiera ver ni cambiar por el MCP). Ver: lectura, Gerencia o administradores, nunca la clave. Cambiar:
sensible, solo administradores (como Ajustes › Brian), nunca un «contributor», y al confirmar prueba la conexión."""
from odoo.tests import new_test_user, tagged

from .common import BrianCase

CLAVE = 'clave-de-prueba-abcdef-987654'


@tagged('post_install', '-at_install')
class TestIaDeBrian(BrianCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerencia = new_test_user(cls.env, login='iabrian_gerencia', name='Gerencia IA Brian',
                                     groups='base.group_user,dcasa_base.group_gerencia')
        cls.parametros = cls.env['ir.config_parameter'].sudo()

    def ejecutar(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {}, canal='mcp')

    def confirmar(self, usuario, propuesta):
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        return self.env['brian.herramientas'].with_user(usuario).confirmar(propuesta['accion_id'])

    def catalogo(self, usuario):
        return {h['name'] for h in self.env['brian.herramientas'].with_user(usuario).catalogo()}

    def test_ver_dice_el_modelo_de_donde_sale_y_la_clave_sin_mostrarla(self):
        self.parametros.set_param('dcasa_brian.modelo', 'muse-spark-1.3-contributor')
        self.parametros.set_param('dcasa_brian.api_key', CLAVE)
        respuesta = self.ejecutar(self.gerencia, 'ver_ia_de_brian')
        self.assertTrue(respuesta['ok'], respuesta)
        ia = respuesta['datos']
        self.assertEqual(ia['modelo'], 'muse-spark-1.3-contributor')
        self.assertEqual(ia['modelo_sale_de'], 'Ajustes › Brian')
        self.assertEqual(ia['clave'], 'cargada en Ajustes › Brian')
        self.assertFalse(ia['lista'], 'un «contributor» no está listo: Meta lo retiró')
        self.assertTrue(any('contributor' in aviso for aviso in ia['avisos']))
        self.assertIn('muse-spark-1.3', ia['modelos_de_meta'])
        self.assertNotIn(CLAVE, str(respuesta))
        self.assertNotIn(CLAVE[-4:], str(respuesta), 'ni las últimas letras de la clave')

    def test_ver_es_de_gerencia_y_cambiar_solo_de_administradores(self):
        todas = self.env['brian.herramientas']._todas()
        self.assertEqual(todas['ver_ia_de_brian']['nivel'], 'lectura')
        self.assertEqual(todas['cambiar_ia_de_brian']['nivel'], 'sensible')
        self.assertNotIn('ver_ia_de_brian', self.catalogo(self.usuario))
        self.assertIn('ver_ia_de_brian', self.catalogo(self.gerencia))
        self.assertNotIn('cambiar_ia_de_brian', self.catalogo(self.gerencia))
        self.assertIn('cambiar_ia_de_brian', self.catalogo(self.jefe))
        self.assertFalse(self.ejecutar(self.gerencia, 'cambiar_ia_de_brian', {'modelo': 'muse-spark-1.3'})['ok'])

    def test_cambia_el_modelo_al_confirmar_y_prueba_la_conexion(self):
        self.parametros.set_param('dcasa_brian.modelo', 'muse-spark-1.3-contributor')
        propuesta = self.ejecutar(self.jefe, 'cambiar_ia_de_brian', {'modelo': 'muse-spark-1.3'})
        self.assertEqual(self.parametros.get_param('dcasa_brian.modelo'), 'muse-spark-1.3-contributor',
                         'nada cambia antes del clic')
        tarjeta = propuesta.get('resumen') or str(propuesta)
        self.assertIn('muse-spark-1.3-contributor', tarjeta)
        self.assertIn('Nueva: ', tarjeta)
        self.assertIn('La clave sigue igual', tarjeta)
        resultado = self.confirmar(self.jefe, propuesta)
        self.assertTrue(resultado.get('ok', True), resultado)
        datos = resultado.get('datos', resultado)
        self.assertTrue(datos['cambiado'], datos)
        self.assertTrue(datos['prueba_ok'], 'el proveedor de prueba contesta')
        self.assertEqual(self.parametros.get_param('dcasa_brian.modelo'), 'muse-spark-1.3')

    def test_un_contributor_no_llega_a_la_tarjeta(self):
        respuesta = self.ejecutar(self.jefe, 'cambiar_ia_de_brian', {'modelo': 'muse-spark-1.3-contributor'})
        self.assertFalse(respuesta['ok'])
        self.assertIn('contributor', respuesta['error'])
        self.assertFalse(respuesta.get('requiere_confirmacion'))

    def test_sin_modelo_proveedor_raro_o_direccion_rara_no(self):
        for argumentos, palabra in (({'modelo': ' '}, 'modelo'),
                                    ({'modelo': 'muse spark'}, 'sin espacios'),
                                    ({'modelo': 'muse-spark-1.3', 'proveedor': 'inventado'}, 'proveedor'),
                                    ({'modelo': 'muse-spark-1.3', 'direccion_del_api': 'http://x.com'}, 'https')):
            respuesta = self.ejecutar(self.jefe, 'cambiar_ia_de_brian', argumentos)
            self.assertFalse(respuesta['ok'], argumentos)
            self.assertIn(palabra, respuesta['error'], argumentos)
        self.assertFalse(self.ejecutar(self.jefe, 'cambiar_ia_de_brian',
                                       {'modelo': 'x-1', 'proveedor': 'prueba'})['ok'],
                         'el proveedor de pruebas no se elige por el MCP')

    def test_al_cambiar_de_proveedor_se_borra_la_direccion_y_avisa_si_la_prueba_falla(self):
        self.parametros.set_param('dcasa_brian.base_url', 'https://api.meta.ai/v1')
        propuesta = self.ejecutar(self.jefe, 'cambiar_ia_de_brian',
                                  {'modelo': 'claude-sonnet-5-5', 'proveedor': 'anthropic'})
        self.assertIn('la clave cargada tiene que ser de ese proveedor', propuesta.get('resumen') or str(propuesta))
        datos = self.confirmar(self.jefe, propuesta)
        datos = datos.get('datos', datos)
        self.assertEqual(self.parametros.get_param('dcasa_brian.proveedor'), 'anthropic')
        self.assertFalse(self.parametros.get_param('dcasa_brian.base_url'))
        # Sin clave de Anthropic la prueba no llega a la red: falla y lo dice.
        self.assertFalse(datos['prueba_ok'])
        self.assertIn('la prueba de conexión falló', datos['mensaje'])

    def test_la_misma_ia_no_cambia_nada(self):
        self.parametros.set_param('dcasa_brian.modelo', 'muse-spark-1.3')
        datos = self.confirmar(self.jefe, self.ejecutar(self.jefe, 'cambiar_ia_de_brian', {'modelo': 'muse-spark-1.3'}))
        datos = datos.get('datos', datos)
        self.assertFalse(datos['cambiado'])
