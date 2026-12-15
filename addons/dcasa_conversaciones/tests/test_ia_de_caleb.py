"""La IA de Caleb: Meta (Muse) con Muse Ember, el respaldo con sus propios modelos y precios, elegir de una lista, y lo
mismo por Brian y el MCP (pedido del dueño, 2026-12-14: Meta retira los «contributor»; en vez de Muse Spark, Ember,
también como respaldo).

* Odoo ahora manda los modelos del respaldo (``modelo_rapido_respaldo`` / ``modelo_inteligente_respaldo``): antes el
  Worker usaba siempre los de fábrica del proveedor de respaldo y su precio no se podía cargar.
* Un modelo guardado nunca se cambia solo; uno «contributor» ya no se puede elegir.
* ``ver_ia_de_caleb`` (lectura) y ``cambiar_ia_de_caleb`` (sensible), solo Gerencia.
"""
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from ..models.ajustes import ATAJOS_IA, MODELOS_DE_META, PROVEEDORES_IA, atajo_de, modelo_con_forma
from .common import JuanCase

EMBER = 'muse-ember-1.1'
SPARK = 'muse-spark-1.3'


@tagged('post_install', '-at_install')
class TestIaDeCaleb(JuanCase):

    def test_meta_se_llama_muse_y_su_modelo_de_fabrica_es_ember(self):
        self.assertEqual(dict(PROVEEDORES_IA)['meta'], 'Meta (Muse)')
        seleccion = dict(self.ajustes.fields_get(['proveedor_ia'])['proveedor_ia']['selection'])
        self.assertEqual(seleccion['meta'], 'Meta (Muse)')
        self.assertEqual(self.ajustes.como_json()['modelos_por_defecto']['meta'],
                         {'rapido': EMBER, 'inteligente': EMBER})
        # La lista de modelos de Meta: solo los de modo estándar que publica Meta, ninguno «contributor».
        self.assertIn(EMBER, MODELOS_DE_META)
        self.assertFalse([m for m in MODELOS_DE_META if 'contributor' in m])
        self.assertTrue(all(modelo_con_forma('meta', m) for m in MODELOS_DE_META))

    def test_sin_respaldo_los_modelos_del_respaldo_van_vacios(self):
        datos = self.ajustes.como_json()
        self.assertIsNone(datos['proveedor_respaldo_ia'])
        self.assertEqual((datos['modelo_rapido_respaldo'], datos['modelo_inteligente_respaldo']), ('', ''))
        self.assertEqual((self.ajustes.ia_principal_atajo, self.ajustes.ia_respaldo_atajo), ('anthropic', 'ninguno'))

    def test_respaldo_meta_trae_ember_y_viaja_en_config(self):
        self.ajustes.proveedor_respaldo_ia = 'meta'
        self.assertEqual((self.ajustes.modelo_rapido_respaldo, self.ajustes.modelo_inteligente_respaldo),
                         (EMBER, EMBER))
        datos = self.ajustes.como_json()
        self.assertEqual((datos['proveedor_respaldo_ia'], datos['modelo_rapido_respaldo'],
                          datos['modelo_inteligente_respaldo']), ('meta', EMBER, EMBER))
        self.assertEqual(self.ajustes.ia_respaldo_atajo, 'meta_ember')

    def test_los_modelos_del_respaldo_se_eligen_y_no_se_pisan(self):
        self.ajustes.write({'proveedor_respaldo_ia': 'meta', 'modelo_rapido_respaldo': EMBER,
                            'modelo_inteligente_respaldo': SPARK})
        self.ajustes.write({'presupuesto_ia_mensual_usd': 45, 'proveedor_respaldo_ia': 'meta'})
        self.assertEqual((self.ajustes.modelo_rapido_respaldo, self.ajustes.modelo_inteligente_respaldo),
                         (EMBER, SPARK))
        self.assertEqual(self.ajustes.ia_respaldo_atajo, 'meta_ember_spark')
        # Otro proveedor de respaldo: llegan los suyos. Sin respaldo: se vacían.
        self.ajustes.write({'proveedor_ia': 'meta', 'proveedor_respaldo_ia': 'anthropic'})
        self.assertEqual(self.ajustes.ia_respaldo_atajo, 'anthropic')
        self.assertEqual((self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente), (EMBER, EMBER))
        self.ajustes.proveedor_respaldo_ia = False
        self.assertFalse(self.ajustes.modelo_rapido_respaldo or self.ajustes.modelo_inteligente_respaldo)
        self.assertEqual(self.ajustes.como_json()['modelo_rapido_respaldo'], '')

    def test_un_solo_modelo_con_el_proveedor_nuevo(self):
        """Guardar el proveedor y UN modelo: el otro pasa al de fábrica del proveedor nuevo (no se queda el viejo)."""
        self.ajustes.write({'proveedor_ia': 'meta', 'modelo_inteligente': SPARK})
        self.assertEqual((self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente), (EMBER, SPARK))
        self.ajustes.write({'proveedor_respaldo_ia': 'anthropic', 'modelo_rapido_respaldo': 'claude-prueba-1'})
        self.assertEqual(self.ajustes.modelo_rapido_respaldo, 'claude-prueba-1')
        self.assertTrue(self.ajustes.modelo_inteligente_respaldo.startswith('claude-'))

    def test_en_la_base_de_produccion_el_respaldo_meta_queda_con_ember(self):
        """Al actualizar el módulo, la columna nueva se calcula: el respaldo Meta de producción queda con Ember."""
        self.env.cr.execute("UPDATE dcasa_juan_ajustes SET proveedor_respaldo_ia = 'meta', modelo_rapido_respaldo = "
                            "NULL, modelo_inteligente_respaldo = NULL WHERE id = %s", [self.ajustes.id])
        self.ajustes.invalidate_recordset()
        for nombre in ('modelo_rapido_respaldo', 'modelo_inteligente_respaldo'):
            self.env.add_to_compute(self.ajustes._fields[nombre], self.ajustes)
        self.ajustes.flush_recordset()
        self.assertEqual((self.ajustes.modelo_rapido_respaldo, self.ajustes.modelo_inteligente_respaldo),
                         (EMBER, EMBER))
        # El principal guardado (Anthropic) no se tocó.
        self.assertEqual(self.ajustes.ia_principal_atajo, 'anthropic')

    def test_cada_modelo_con_la_forma_de_su_proveedor(self):
        malos = (
            {'proveedor_ia': 'meta', 'modelo_rapido': 'claude-haiku-4-5', 'modelo_inteligente': EMBER},
            {'proveedor_respaldo_ia': 'meta', 'modelo_rapido_respaldo': 'gpt-algo'},
            {'proveedor_respaldo_ia': 'openai'},          # OpenAI no tiene modelos de fábrica: hay que escribirlos
            {'proveedor_respaldo_ia': 'meta', 'modelo_inteligente_respaldo': ''},
            {'proveedor_respaldo_ia': 'meta', 'modelo_rapido_respaldo': 'Muse Ember'},
        )
        for valores in malos:
            with self.subTest(valores=valores), self.assertRaises(ValidationError):
                self.ajustes.write(valores)
        self.ajustes.write({'proveedor_respaldo_ia': 'openai', 'modelo_rapido_respaldo': 'gpt-prueba',
                            'modelo_inteligente_respaldo': 'gpt-prueba'})
        self.assertEqual(self.ajustes.como_json()['modelo_rapido_respaldo'], 'gpt-prueba')

    def test_el_aviso_contributor_tambien_mira_el_respaldo(self):
        self.ajustes.proveedor_respaldo_ia = 'meta'
        self.ajustes.flush_recordset()
        self.env.cr.execute("UPDATE dcasa_juan_ajustes SET modelo_inteligente_respaldo = 'muse-spark-1.3-contributor' "
                            "WHERE id = %s", [self.ajustes.id])
        self.ajustes.invalidate_recordset()
        self.assertTrue(self.ajustes.aviso_contributor)

    def test_elegir_de_la_lista_en_el_formulario(self):
        formulario = Form(self.ajustes.with_user(self.gerente))
        formulario.ia_respaldo_atajo = 'meta_ember'
        self.assertEqual((formulario.proveedor_respaldo_ia, formulario.modelo_rapido_respaldo,
                          formulario.modelo_inteligente_respaldo), ('meta', EMBER, EMBER))
        formulario.save()
        self.assertEqual((self.ajustes.proveedor_respaldo_ia, self.ajustes.modelo_inteligente_respaldo),
                         ('meta', EMBER))
        # La principal también: Meta con Ember y Spark y el respaldo a Anthropic, en el mismo guardado.
        formulario = Form(self.ajustes.with_user(self.gerente))
        formulario.ia_respaldo_atajo = 'anthropic'
        formulario.ia_principal_atajo = 'meta_ember_spark'
        self.assertEqual((formulario.proveedor_ia, formulario.modelo_rapido, formulario.modelo_inteligente),
                         ('meta', EMBER, SPARK))
        formulario.save()
        self.assertEqual((self.ajustes.proveedor_ia, self.ajustes.modelo_inteligente), ('meta', SPARK))
        self.assertEqual(self.ajustes.proveedor_respaldo_ia, 'anthropic')
        # Escribir un modelo a mano deja la lista en «Otro».
        formulario = Form(self.ajustes.with_user(self.gerente))
        formulario.modelo_inteligente = 'muse-spark-1.2'
        self.assertEqual(formulario.ia_principal_atajo, 'otro')

    def test_elegir_de_la_lista_al_guardar(self):
        self.ajustes.write({'ia_respaldo_atajo': 'meta_spark'})
        self.assertEqual((self.ajustes.proveedor_respaldo_ia, self.ajustes.modelo_rapido_respaldo), ('meta', SPARK))
        self.ajustes.write({'ia_respaldo_atajo': 'ninguno'})
        self.assertFalse(self.ajustes.proveedor_respaldo_ia)
        self.ajustes.write({'ia_principal_atajo': 'otro'})   # «otro» no cambia nada
        self.ajustes.invalidate_recordset(['ia_principal_atajo'])
        self.assertEqual(self.ajustes.ia_principal_atajo, 'anthropic')
        self.assertEqual(self.ajustes.proveedor_ia, 'anthropic')
        self.assertEqual(atajo_de('meta', EMBER, EMBER), 'meta_ember')
        self.assertEqual(atajo_de('meta', EMBER, 'muse-ember-1.0'), 'otro')
        self.assertTrue(all(modelo_con_forma(*valores[:2]) and modelo_con_forma(valores[0], valores[2])
                            for valores in ATAJOS_IA.values()))

    def test_el_precio_del_respaldo_por_modelo(self):
        self.ajustes.write({'proveedor_respaldo_ia': 'meta', 'precio_respaldo_rapido_entrada_usd_mtok': 0.5,
                            'precio_respaldo_rapido_salida_usd_mtok': 2.0,
                            'precio_respaldo_rapido_cache_usd_mtok': 0.05})
        # Cifras de prueba, no las de Meta: los precios los carga la dueña.
        self.assertEqual(self.ajustes.como_json()['precios_ia'], {
            EMBER: {'entrada': 0.5, 'salida': 2.0, 'entrada_cache': 0.05}})
        self.assertEqual(self.ajustes.precios_ia('respaldo')['inteligente'],
                         {'entrada': None, 'salida': None, 'cache': None})
        # Sin respaldo, su precio no cuenta.
        self.ajustes.proveedor_respaldo_ia = False
        self.assertEqual(self.ajustes.como_json()['precios_ia'], {})
        with self.assertRaises(ValidationError):
            self.ajustes.precio_respaldo_inteligente_salida_usd_mtok = -1

    def test_el_precio_es_del_modelo(self):
        """Cambiar un modelo sin cargar su precio deja el precio en 0: el de otro modelo no le sirve."""
        self.ajustes.write({'proveedor_ia': 'meta', 'modelo_rapido': EMBER, 'modelo_inteligente': SPARK,
                            'precio_rapido_entrada_usd_mtok': 0.5, 'precio_rapido_salida_usd_mtok': 2.0,
                            'precio_inteligente_entrada_usd_mtok': 3.0, 'precio_inteligente_salida_usd_mtok': 9.0})
        self.assertEqual(set(self.ajustes.como_json()['precios_ia']), {EMBER, SPARK})
        self.ajustes.modelo_inteligente = EMBER
        self.assertEqual((self.ajustes.precio_inteligente_entrada_usd_mtok,
                          self.ajustes.precio_inteligente_salida_usd_mtok), (0, 0))
        self.assertEqual(self.ajustes.precio_rapido_salida_usd_mtok, 2.0, 'el del modelo que no cambió se queda')
        # Con su precio en el mismo guardado, se queda el nuevo.
        self.ajustes.write({'modelo_inteligente': SPARK, 'precio_inteligente_entrada_usd_mtok': 4.0,
                            'precio_inteligente_salida_usd_mtok': 8.0})
        self.assertEqual(self.ajustes.como_json()['precios_ia'][SPARK], {'entrada': 4.0, 'salida': 8.0})
        # Al cambiar de proveedor (los modelos cambian solos), tampoco se arrastra el precio.
        self.ajustes.proveedor_ia = 'anthropic'
        self.assertEqual(self.ajustes.como_json()['precios_ia'], {})

    def test_el_formulario_muestra_la_lista_y_el_respaldo(self):
        arch = self.env['dcasa.juan.ajustes'].get_view(view_type='form')['arch']
        for campo in ('ia_principal_atajo', 'ia_respaldo_atajo', 'modelo_rapido_respaldo',
                      'modelo_inteligente_respaldo', 'precio_respaldo_rapido_entrada_usd_mtok',
                      'precio_respaldo_inteligente_salida_usd_mtok'):
            self.assertIn(f'name="{campo}"', arch, campo)
        self.assertIn('muse-ember-1.1', arch)


@tagged('post_install', '-at_install')
class TestIaDeCalebPorBrian(JuanCase):

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente)

    def proponer_y_confirmar(self, argumentos):
        propuesta = self.brian().ejecutar('cambiar_ia_de_caleb', argumentos)
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        hecho = self.brian().confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        return propuesta, hecho

    def test_solo_gerencia_y_cambiar_es_sensible(self):
        catalogo = {h['name']: h for h in self.brian().catalogo()}
        self.assertEqual(catalogo['ver_ia_de_caleb']['nivel'], 'lectura')
        self.assertEqual(catalogo['cambiar_ia_de_caleb']['nivel'], 'sensible')
        for usuario in (self.vendedora, self.interno, self.juan):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertFalse({'ver_ia_de_caleb', 'cambiar_ia_de_caleb'} & nombres, usuario.login)
            resultado = self.brian(usuario).ejecutar('cambiar_ia_de_caleb', {'papel': 'respaldo',
                                                                             'opcion': 'meta_ember'})
            self.assertFalse(resultado['ok'])
            self.assertFalse(resultado.get('requiere_confirmacion'))
        self.assertFalse(self.ajustes.proveedor_respaldo_ia)

    def test_contrato_para_modelos_pequenos(self):
        todas = self.env['brian.herramientas']._todas()
        for nombre in ('ver_ia_de_caleb', 'cambiar_ia_de_caleb'):
            spec = todas[nombre]
            self.assertLess(len(spec['descripcion']), 260, nombre)
            self.assertLessEqual(len(spec['parametros']), 5, nombre)
            for parametro, esquema in spec['parametros'].items():
                self.assertEqual(esquema['type'], 'string', parametro)
                self.assertTrue(esquema['description'], parametro)

    def test_ver_la_ia(self):
        datos = self.brian().ejecutar('ver_ia_de_caleb', {})['datos']
        self.assertEqual(datos['principal']['proveedor'], 'anthropic')
        self.assertIsNone(datos['respaldo']['proveedor'])
        self.assertIn('meta_ember', datos['opciones'])
        self.assertIn(EMBER, datos['modelos_de_meta'])
        self.ajustes.proveedor_respaldo_ia = 'meta'
        datos = self.brian().ejecutar('ver_ia_de_caleb', {})['datos']
        self.assertEqual(datos['respaldo']['modelos']['rapido'], {
            'modelo': EMBER, 'precio_cargado': False, 'retirado_por_meta': False})
        self.assertTrue([a for a in datos['avisos'] if EMBER in a and 'Sin precio' in a], datos['avisos'])

    def test_poner_ember_de_respaldo_pide_confirmacion_y_queda_en_el_historial(self):
        propuesta = self.brian().ejecutar('cambiar_ia_de_caleb', {'papel': 'respaldo', 'opcion': 'meta_ember'})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn('Ahora: ninguno', propuesta['resumen'])
        self.assertIn(f'Meta (Muse): {EMBER} (rápido) y {EMBER} (inteligente)', propuesta['resumen'])
        self.assertFalse(self.ajustes.proveedor_respaldo_ia, 'sin confirmar, no cambia nada')
        hecho = self.brian().confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        datos = self.ajustes.como_json()
        self.assertEqual((datos['proveedor_respaldo_ia'], datos['modelo_rapido_respaldo'],
                          datos['modelo_inteligente_respaldo']), ('meta', EMBER, EMBER))
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_ia_de_caleb'))
        self.assertTrue(self.ajustes.message_ids.filtered(lambda m: 'el respaldo' in (m.body or '')
                                                          and EMBER in (m.body or '')))
        # Lo mismo otra vez: no cambia nada.
        _propuesta, otra = self.proponer_y_confirmar({'papel': 'respaldo', 'opcion': 'meta_ember'})
        self.assertIs(otra['datos']['cambiado'], False)

    def test_la_principal_con_proveedor_y_modelos(self):
        self.ajustes.write({'precio_rapido_entrada_usd_mtok': 1.0, 'precio_rapido_salida_usd_mtok': 5.0})
        propuesta, _hecho = self.proponer_y_confirmar({'proveedor': 'meta', 'modelo_inteligente': SPARK})
        self.assertIn('queda en 0', propuesta['resumen'], 'avisa que el precio del modelo viejo no le sirve')
        self.assertEqual((self.ajustes.proveedor_ia, self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente),
                         ('meta', EMBER, SPARK), 'sin modelo rápido escrito, el de fábrica de Meta')
        self.assertEqual(self.ajustes.precio_rapido_salida_usd_mtok, 0)
        # Mismo proveedor, solo un modelo: el otro guardado se queda.
        self.proponer_y_confirmar({'modelo_rapido': 'muse-ember-1.0'})
        self.assertEqual((self.ajustes.modelo_rapido, self.ajustes.modelo_inteligente), ('muse-ember-1.0', SPARK))
        # Quitar el respaldo.
        self.ajustes.proveedor_respaldo_ia = 'anthropic'
        self.proponer_y_confirmar({'papel': 'respaldo', 'opcion': 'ninguno'})
        self.assertFalse(self.ajustes.proveedor_respaldo_ia)

    def test_lo_que_no_sirve_no_llega_ni_a_la_tarjeta(self):
        self.ajustes.proveedor_respaldo_ia = 'meta'
        malos = (
            ({'papel': 'principal', 'opcion': 'meta_ember'}, 'distintos'),          # igual que el respaldo
            ({'papel': 'respaldo', 'modelo_rapido': 'muse-spark-1.3-contributor'}, 'contributor'),
            ({'papel': 'respaldo', 'modelo_rapido': 'claude-haiku-4-5'}, 'no es un modelo'),
            ({'opcion': 'muse-wonder'}, 'No conozco'),
            ({'opcion': 'ninguno'}, 'principal no se puede quitar'),
            ({'opcion': 'meta_ember', 'proveedor': 'meta'}, 'no las dos'),
            ({'papel': 'otro'}, 'papel'),
            ({'proveedor': 'google'}, 'anthropic, meta u openai'),
            ({}, 'opción'),
        )
        for argumentos, motivo in malos:
            with self.subTest(argumentos=argumentos):
                resultado = self.brian().ejecutar('cambiar_ia_de_caleb', argumentos)
                self.assertFalse(resultado['ok'], resultado)
                self.assertFalse(resultado.get('requiere_confirmacion'))
                self.assertIn(motivo, resultado['error'])
        self.assertEqual((self.ajustes.proveedor_ia, self.ajustes.modelo_rapido_respaldo), ('anthropic', EMBER))
