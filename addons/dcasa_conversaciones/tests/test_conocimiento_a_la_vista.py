"""«Siempre a la vista» (2026-12-17): las reglas de venta clave van delante del asistente sin que tenga que buscarlas.

Contrato con el Worker: ``/config`` (``como_json``) lleva ``conocimiento_fijo``, una lista de
``{"id": int, "titulo": str, "contenido": str}`` con las entradas ACTIVAS marcadas, en orden de id, con el contenido que
usa el asistente (``contenido_vigente``) y un tope de letras entre todas; lo que no cabe se queda fuera y se avisa.
Por MCP: ``ver_conocimiento`` lo muestra, ``ensenar_a_caleb`` y ``cambiar_conocimiento`` lo ponen o lo quitan, con los
mismos permisos (solo Gerencia). Los textos son inventados."""
from odoo.tests import tagged

from ..models.conocimiento import MAX_CONOCIMIENTO_FIJO
from ..models.herramientas_juan import MAX_CONOCIMIENTO
from .common import JuanCase


@tagged('post_install', '-at_install')
class TestConocimientoALaVista(JuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Las pruebas parten de cero: nada marcado de antes (los datos de fábrica no marcan ninguna).
        cls.env['dcasa.conocimiento'].search([('siempre_a_la_vista', '=', True)]).siempre_a_la_vista = False

    def brian(self, nombre, argumentos=None, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).ejecutar(
            nombre, argumentos or {}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def entrada(self, titulo='Zzregla', contenido='Texto de prueba', **valores):
        return self.env['dcasa.conocimiento'].create({'titulo': titulo, 'contenido': contenido, **valores})

    def fijo(self):
        return self.ajustes.como_json()['conocimiento_fijo']

    # ------------------------------------------------------------------
    # El campo y el contrato con el Worker
    # ------------------------------------------------------------------

    def test_de_fabrica_ninguna_va_a_la_vista(self):
        self.assertFalse(self.entrada().siempre_a_la_vista)
        self.assertEqual(self.fijo(), [])

    def test_solo_las_activas_marcadas_en_orden_de_id(self):
        segunda = self.entrada('Zzcómo se cobra', '  Se cobra al confirmar.  ', siempre_a_la_vista=True)
        self.entrada('Zzsin marca', 'No va')
        self.entrada('Zzapagada', 'Tampoco va', siempre_a_la_vista=True, activo=False)
        primera = self.entrada('Zz  nunca   se promete', 'Nada de fechas exactas.', siempre_a_la_vista=True)
        self.assertLess(segunda.id, primera.id)
        self.assertEqual(self.fijo(), [
            {'id': segunda.id, 'titulo': 'Zzcómo se cobra', 'contenido': 'Se cobra al confirmar.'},
            {'id': primera.id, 'titulo': 'Zz nunca se promete', 'contenido': 'Nada de fechas exactas.'},
        ])
        # Apagarla la saca aunque siga marcada; quitarle la marca, también.
        segunda.activo = False
        primera.siempre_a_la_vista = False
        self.assertEqual(self.fijo(), [])

    def test_lleva_el_contenido_que_usa_el_asistente(self):
        """Las automáticas se arman con datos vivos: va lo que el asistente usaría (``contenido_vigente``)."""
        tienda = self.env['dcasa.conocimiento'].search([('fuente', '=', 'tienda')], limit=1)
        if not tienda:
            tienda = self.entrada('Zztienda', 'x', fuente='tienda')
        tienda.write({'activo': True, 'siempre_a_la_vista': True})
        fila = next(f for f in self.fijo() if f['id'] == tienda.id)
        self.assertEqual(fila['contenido'], (tienda.contenido_vigente or '').strip()[:MAX_CONOCIMIENTO])

    def test_cada_entrada_se_recorta_como_en_la_busqueda(self):
        larga = self.entrada('Zzlarga', 'a' * (MAX_CONOCIMIENTO + 300), siempre_a_la_vista=True)
        self.assertEqual(self.fijo(), [{'id': larga.id, 'titulo': 'Zzlarga', 'contenido': 'a' * MAX_CONOCIMIENTO}])

    def test_lo_que_no_cabe_se_queda_fuera_y_se_anota(self):
        cabe = MAX_CONOCIMIENTO_FIJO // MAX_CONOCIMIENTO
        entradas = [self.entrada(f'Zz{n:02d}', 'b' * (MAX_CONOCIMIENTO - 10), siempre_a_la_vista=True)
                    for n in range(cabe + 2)]
        corta = self.entrada('Zzcorta', 'Cabe en el hueco.', siempre_a_la_vista=True)
        with self.assertLogs('odoo.addons.dcasa_conversaciones.models.conocimiento', level='WARNING') as registro:
            fijo = self.fijo()
        total = sum(len(f['titulo']) + len(f['contenido']) for f in fijo)
        self.assertLessEqual(total, MAX_CONOCIMIENTO_FIJO)
        ids = [f['id'] for f in fijo]
        self.assertEqual(ids[:cabe], [e.id for e in entradas[:cabe]])
        self.assertNotIn(entradas[-1].id, ids)
        # Una que sí cabe después de una que no, entra: el tope no corta la lista entera.
        self.assertIn(corta.id, ids)
        self.assertIn('no caben', registro.output[0])
        self.assertIn(f'id {entradas[cabe].id}', registro.output[0])
        self.assertIn(f'id {entradas[-1].id}', registro.output[0])

    # ------------------------------------------------------------------
    # Por MCP (Brian)
    # ------------------------------------------------------------------

    def test_ver_conocimiento_lo_muestra(self):
        marcada = self.entrada('Zzmarcada', 'Una regla', siempre_a_la_vista=True)
        self.entrada('Zzotra', 'Otra')
        datos = self.ok(self.brian('ver_conocimiento', {'buscar': 'Zz'}))
        filas = {f['id']: f for f in datos['entradas']}
        self.assertIs(filas[marcada.id]['siempre_a_la_vista'], True)
        self.assertEqual(datos['siempre_a_la_vista_en_total'], 1)
        self.assertNotIn('aviso_a_la_vista', datos)
        una = self.ok(self.brian('ver_conocimiento', {'buscar': str(marcada.id)}))
        self.assertIs(una['entradas'][0]['siempre_a_la_vista'], True)

    def test_ver_conocimiento_avisa_lo_que_no_cabe(self):
        cabe = MAX_CONOCIMIENTO_FIJO // MAX_CONOCIMIENTO
        sobra = [self.entrada(f'Zz{n:02d}', 'c' * (MAX_CONOCIMIENTO - 10), siempre_a_la_vista=True)
                 for n in range(cabe + 1)][-1]
        datos = self.ok(self.brian('ver_conocimiento'))
        self.assertIn(f'id {sobra.id}', datos['aviso_a_la_vista'])
        self.assertIn('siempre_a_la_vista=false', datos['aviso_a_la_vista'])

    def test_ensenar_a_caleb_la_crea_a_la_vista(self):
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zzcómo se cobra', 'respuesta': 'Se cobra al confirmar el pedido.', 'siempre_a_la_vista': True}))
        entrada = self.env['dcasa.conocimiento'].browse(datos['entrada']['id'])
        self.assertTrue(entrada.siempre_a_la_vista)
        self.assertIs(datos['entrada']['siempre_a_la_vista'], True)
        self.assertIn('siempre a la vista', datos['mensaje'])
        self.assertEqual(self.fijo(), [{'id': entrada.id, 'titulo': 'Zzcómo se cobra',
                                        'contenido': 'Se cobra al confirmar el pedido.'}])
        # Sin el parámetro no cambia; con false se lo quita (mismo tema: actualiza, no duplica).
        self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzcómo se cobra', 'respuesta': 'Se cobra al confirmar.'}))
        self.assertTrue(entrada.siempre_a_la_vista)
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zzcómo se cobra', 'respuesta': 'Se cobra al confirmar.', 'siempre_a_la_vista': False}))
        self.assertFalse(entrada.siempre_a_la_vista)
        self.assertIn('le quitó «siempre a la vista»', datos['cambios'])

    def test_ensenar_a_caleb_sin_el_parametro_no_la_marca(self):
        datos = self.ok(self.brian('ensenar_a_caleb', {'tema': 'Zzhorario', 'respuesta': 'De 9 a 5.'}))
        self.assertIs(datos['entrada']['siempre_a_la_vista'], False)
        self.assertNotIn('siempre a la vista', datos['mensaje'])

    def test_cambiar_conocimiento_la_pone_y_la_quita(self):
        entrada = self.entrada('Zzregla clave', 'Nunca se promete una fecha exacta.')
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'siempre_a_la_vista': True}))
        self.assertTrue(entrada.siempre_a_la_vista)
        self.assertEqual(datos['cambios'], ['la puso siempre a la vista'])
        self.assertIn('siempre delante', datos['mensaje'])
        self.assertTrue(entrada.message_ids.filtered(lambda m: 'siempre a la vista' in (m.body or '')))
        self.assertEqual([f['id'] for f in self.fijo()], [entrada.id])
        # Otra vez lo mismo: no escribe nada.
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': 'Zzregla clave', 'siempre_a_la_vista': True}))
        self.assertFalse(datos['cambiado'])
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'siempre_a_la_vista': False}))
        self.assertFalse(entrada.siempre_a_la_vista)
        self.assertIn('la sigue encontrando', datos['mensaje'])
        self.assertEqual(self.fijo(), [])

    def test_cambiar_conocimiento_marcar_una_apagada_avisa(self):
        entrada = self.entrada('Zzapagada', 'Texto', activo=False)
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'siempre_a_la_vista': True}))
        self.assertTrue(entrada.siempre_a_la_vista)
        self.assertIn('está apagada', datos['mensaje'])
        self.assertEqual(self.fijo(), [])

    def test_cambiar_conocimiento_avisa_si_no_cabe(self):
        cabe = MAX_CONOCIMIENTO_FIJO // MAX_CONOCIMIENTO
        for n in range(cabe):
            self.entrada(f'Zz{n:02d}', 'd' * (MAX_CONOCIMIENTO - 10), siempre_a_la_vista=True)
        ultima = self.entrada('Zzúltima', 'e' * (MAX_CONOCIMIENTO - 10))
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(ultima.id), 'siempre_a_la_vista': True}))
        self.assertIn(f'id {ultima.id}', datos['aviso_a_la_vista'])

    def test_se_valida_que_sea_true_o_false(self):
        entrada = self.entrada()
        # «sí»/«no» los convierte Brian en true/false para los modelos pequeños (``registro.coercer``); lo demás, no.
        datos = self.ok(self.brian('cambiar_conocimiento', {'entrada': str(entrada.id), 'siempre_a_la_vista': 'sí'}))
        self.assertTrue(datos['entrada']['siempre_a_la_vista'])
        entrada.siempre_a_la_vista = False
        for nombre, argumentos in (
                ('cambiar_conocimiento', {'entrada': str(entrada.id), 'siempre_a_la_vista': 'quizás'}),
                ('ensenar_a_caleb', {'tema': 'Zzotra', 'respuesta': 'x', 'siempre_a_la_vista': 1})):
            with self.subTest(nombre=nombre):
                respuesta = self.brian(nombre, argumentos)
                self.assertFalse(respuesta.get('ok'), respuesta)
                self.assertIn('siempre_a_la_vista', respuesta['error'])
        self.assertFalse(entrada.siempre_a_la_vista)
        self.assertFalse(self.env['dcasa.conocimiento'].search([('titulo', '=', 'Zzotra')]))

    def test_mismos_permisos_solo_gerencia(self):
        entrada = self.entrada()
        for usuario in (self.vendedora, self.interno, self.juan):
            with self.subTest(usuario=usuario.login):
                respuesta = self.brian('cambiar_conocimiento', {'entrada': str(entrada.id),
                                                                'siempre_a_la_vista': True}, usuario)
                self.assertFalse(respuesta.get('ok'), respuesta)
                respuesta = self.brian('ensenar_a_caleb', {'tema': 'Zzotra', 'respuesta': 'x',
                                                           'siempre_a_la_vista': True}, usuario)
                self.assertFalse(respuesta.get('ok'), respuesta)
        self.assertFalse(entrada.siempre_a_la_vista)

    def test_la_pantalla_lo_muestra(self):
        for vista in ('dcasa_conversaciones.view_dcasa_conocimiento_list',
                      'dcasa_conversaciones.view_dcasa_conocimiento_form'):
            with self.subTest(vista=vista):
                arquitectura = self.env.ref(vista).arch_db
                self.assertIn('siempre_a_la_vista', arquitectura)
        campo = self.env['dcasa.conocimiento']._fields['siempre_a_la_vista']
        self.assertEqual(campo.string, 'Siempre a la vista')
        self.assertTrue(campo.tracking)
