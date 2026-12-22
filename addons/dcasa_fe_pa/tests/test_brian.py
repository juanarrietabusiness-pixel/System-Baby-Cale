from odoo.tests import tagged

from .common import FeComun


@tagged('post_install', '-at_install')
class TestBrianFe(FeComun):
    """Brian solo consulta la factura electrónica (si dcasa_brian está instalado)."""

    def setUp(self):
        super().setUp()
        if 'brian.herramientas' not in self.env:
            self.skipTest('dcasa_brian no está instalado')

    def test_estado_de_solo_lectura(self):
        self._activar('rechazar')
        doc = self._factura().l10n_pa_fe_documento_ids
        doc._procesar()
        Herramientas = self.env['brian.herramientas'].with_user(self.admin)
        spec = Herramientas._todas()['estado_factura_electronica']
        self.assertEqual(spec['nivel'], 'lectura')
        resultado = Herramientas.ejecutar('estado_factura_electronica', {})
        self.assertTrue(resultado['ok'], resultado)
        datos = resultado['datos']
        self.assertTrue(datos['activa'])
        self.assertEqual(datos['por_estado']['rechazado'], 1)
        self.assertEqual(datos['piden_atencion'][0]['factura'], doc.move_id.name)
        self.assertIn('SIM-99', datos['piden_atencion'][0]['error'])
        self.assertEqual(doc.estado, 'rechazado', 'Consultar no cambia nada')


@tagged('post_install', '-at_install')
class TestBrianFeConfiguracion(FeComun):
    """«Todo lleva MCP» (2026-12-22): configurar, enviar y anular la factura electrónica desde Brian/MCP."""

    def setUp(self):
        super().setUp()
        if 'brian.herramientas' not in self.env:
            self.skipTest('dcasa_brian no está instalado')
        self.Herramientas = self.env['brian.herramientas'].with_user(self.admin)

    def _ejecutar(self, nombre, argumentos=None, confirmado=True):
        resultado = self.Herramientas.ejecutar(nombre, argumentos or {}, confirmado=confirmado)
        self.assertTrue(resultado.get('ok'), resultado)
        return resultado['datos']

    def test_niveles(self):
        todas = self.Herramientas._todas()
        niveles = {nombre: todas[nombre]['nivel'] for nombre in (
            'ver_factura_electronica', 'cambiar_factura_electronica', 'poner_ubicacion_dgi',
            'poner_forma_de_pago_dgi', 'enviar_a_la_dgi_ahora', 'anular_factura_electronica')}
        self.assertEqual(niveles, {
            'ver_factura_electronica': 'lectura', 'cambiar_factura_electronica': 'sensible',
            'poner_ubicacion_dgi': 'construccion', 'poner_forma_de_pago_dgi': 'construccion',
            'enviar_a_la_dgi_ahora': 'construccion', 'anular_factura_electronica': 'sensible'})

    def test_encender_pide_confirmacion_de_una_persona(self):
        resultado = self.Herramientas.ejecutar('cambiar_factura_electronica', {'encendida': True})
        self.assertTrue(resultado.get('requiere_confirmacion'), resultado)
        self.assertFalse(self.company.l10n_pa_fe_activo, 'Sin confirmar no cambia nada')

    def test_configurar_de_punta_a_punta(self):
        self.company.partner_id.write({'l10n_pa_cod_ubicacion': False})
        datos = self._ejecutar('ver_factura_electronica')
        self.assertTrue(datos['instalada'])
        self.assertFalse(datos['encendida'])
        self.assertTrue(any('ubicación DGI' in falta for falta in datos['falta']), datos['falta'])
        self.assertNotIn('clave', str(datos).lower().replace('credenciales_factura_facil', ''))

        datos = self._ejecutar('poner_ubicacion_dgi', {'codigo': ' 8-8-8 ', 'direccion': 'Calle de prueba 2'})
        self.assertEqual(datos['emisor']['ubicacion_dgi']['codigo'], '8-8-8')
        self.assertEqual(self.company.street, 'Calle de prueba 2')
        self.assertFalse(any('ubicación DGI' in falta for falta in datos['falta']), datos['falta'])

        datos = self._ejecutar('cambiar_factura_electronica', {
            'encendida': True, 'ambiente': 'pruebas', 'tipo_contribuyente': 'natural',
            'punto_de_facturacion': '002', 'lineas_sin_impuesto_exentas': True})
        self.assertTrue(self.company.l10n_pa_fe_activo)
        self.assertEqual(self.company.l10n_pa_fe_adaptador, 'facturafacil', 'Encender sin PAC deja Factura Fácil')
        self.assertEqual((self.company.l10n_pa_fe_ambiente, self.company.l10n_pa_fe_tipo_ruc), ('2', '1'))
        self.assertTrue(self.company.l10n_pa_fe_sin_impuesto_exento)
        self.assertEqual(self.diario.l10n_pa_fe_punto, '002')
        self.assertEqual((datos['ambiente'], datos['tipo_contribuyente']), ('pruebas', 'natural'))

        self._ejecutar('cambiar_factura_electronica', {'encendida': False})
        self.assertFalse(self.company.l10n_pa_fe_activo)

    def test_errores_en_espanol(self):
        for argumentos, texto in (({}, 'Dime qué cambiar'), ({'punto_de_facturacion': '000'}, '3 dígitos'),
                                  ({'ambiente': 'real'}, 'pruebas')):
            resultado = self.Herramientas.ejecutar('cambiar_factura_electronica', argumentos, confirmado=True)
            self.assertFalse(resultado.get('ok'), argumentos)
            self.assertIn(texto, resultado['error'])
        resultado = self.Herramientas.ejecutar('poner_ubicacion_dgi', {'codigo': '  '})
        self.assertIn('vino vacío', resultado['error'])

    def test_forma_de_pago_dgi(self):
        diario = self.env['account.journal'].search(
            [('type', 'in', ('bank', 'cash')), ('company_id', '=', self.company.id)], limit=1)
        datos = self._ejecutar('poner_forma_de_pago_dgi', {'diario': diario.name, 'forma_de_pago': '08'})
        self.assertEqual(diario.l10n_pa_fe_forma_pago, '08')
        self.assertTrue(datos['forma_dgi'])
        resultado = self.Herramientas.ejecutar('poner_forma_de_pago_dgi', {'diario': diario.name, 'forma_de_pago': '7'})
        self.assertIn('Códigos de la DGI', resultado['error'])

    def test_enviar_ahora_y_anular(self):
        self._activar('pendiente')
        factura = self._factura()
        doc = factura.l10n_pa_fe_documento_ids
        self._modo('autorizar')
        datos = self._ejecutar('enviar_a_la_dgi_ahora', {'factura': factura.name})
        self.assertEqual(doc.estado, 'autorizado')
        self.assertTrue(datos['cufe'])
        self.assertEqual(datos['ambiente'], 'pruebas')

        resultado = self.Herramientas.ejecutar('anular_factura_electronica',
                                               {'factura': factura.name, 'motivo': 'Prueba de integración con el PAC'})
        self.assertTrue(resultado.get('requiere_confirmacion'), resultado)
        self.assertEqual(doc.estado, 'autorizado', 'Sin confirmar no se anula')
        corto = self.Herramientas.ejecutar('anular_factura_electronica',
                                           {'factura': factura.name, 'motivo': 'corto'}, confirmado=True)
        self.assertFalse(corto.get('ok'))
        datos = self._ejecutar('anular_factura_electronica',
                               {'factura': factura.name, 'motivo': 'Prueba de integración con el PAC'})
        self.assertTrue(datos['anulada'])
        self.assertEqual(doc.estado, 'anulado')

    def test_enviar_un_rechazado_dice_que_falta(self):
        self._activar('autorizar')
        factura = self._factura(publicar=False)
        factura.invoice_line_ids.tax_ids = [(5, 0, 0)]
        factura.action_post()
        datos = self._ejecutar('enviar_a_la_dgi_ahora', {'factura': factura.name})
        self.assertFalse(datos['enviado'])
        self.assertTrue(any('impuesto ITBMS' in falta for falta in datos['falta']))
