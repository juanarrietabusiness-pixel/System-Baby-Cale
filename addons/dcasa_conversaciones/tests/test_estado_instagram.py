"""Instagram del asistente por Brian y el MCP (2026-12, «Todo lleva MCP»): ``estado_de_instagram`` (lectura) y
``cambiar_canal_instagram`` (sensible). Solo Gerencia y administradores; nunca una llave, aunque el Worker mandara una;
sin el Worker, lo de Odoo sale igual y no se inventa lo demás. Los datos del Worker son de prueba."""
import json
import os
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..models.mensaje import CLAVE_SISTEMA
from .common import SALUD, TOKEN_WORKER, JuanCase
from .test_panel_juan import WorkerFalso

CLIENTE_IG = '1234567890123456'
LLAVE_FALSA = 'IGAAllave-de-prueba-que-nunca-debe-salir-0123456789'
STANDBY = ('desde el 2026-12-10 otra app es la receptora principal de mensajes de Instagram (llegan en «standby»): '
           'el asistente no puede contestarlos; revisa en Meta qué app es la receptora principal de la cuenta')
INSTAGRAM = {
    'activo': True, 'configurado': True, 'conectado': None, 'faltan': [], 'puerta': 'inicio_sesion_instagram',
    'llave': {'vence': '2027-02-08', 'vence_seguro': True, 'dias_restantes': 56, 'renovada': '2026-12-10',
              'renovacion': 'ok'},
    'cuenta': '@bebe.prueba', 'suscripcion': 'ok',
    'standby': {'cantidad': 3, 'ultimo': '2026-12-13'},
    'problemas': [STANDBY],
    # Lo que el Worker no manda nunca: aquí tampoco pasaría.
    'token': LLAVE_FALSA, 'secreto': 'x' * 40,
}


def salud_con(instagram):
    return dict(SALUD, canales=dict(SALUD['canales'], instagram=instagram))


@tagged('post_install', '-at_install')
class TestEstadoDeInstagram(JuanCase):

    def setUp(self):
        super().setUp()
        self.worker = WorkerFalso({('GET', '/odoo/salud'): salud_con(dict(INSTAGRAM))})
        self.configurar_worker()
        parche = patch('requests.request', side_effect=self.worker)
        parche.start()
        self.addCleanup(parche.stop)
        self.admin = new_test_user(self.env, login='juan_admin_instagram', groups='base.group_user,base.group_system')
        self.ajustes.nombre_asistente = 'Caleb'

    def brian(self, usuario, nombre='estado_de_instagram', argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {})

    def estado(self, usuario=None):
        respuesta = self.brian(usuario or self.gerente)
        self.assertTrue(respuesta['ok'], respuesta)
        return respuesta['datos']

    def test_las_dos_herramientas_sus_niveles_y_permisos(self):
        Brian = self.env['brian.herramientas']
        de_gerencia = {h['name']: h for h in Brian.with_user(self.gerente).catalogo()}
        self.assertEqual(de_gerencia['estado_de_instagram']['nivel'], 'lectura')
        self.assertEqual(de_gerencia['cambiar_canal_instagram']['nivel'], 'sensible', 'enciende un canal')
        de_admin = {h['name'] for h in Brian.with_user(self.admin).catalogo()}
        self.assertTrue({'estado_de_instagram', 'cambiar_canal_instagram'} <= de_admin)
        de_vendedora = {h['name'] for h in Brian.with_user(self.vendedora).catalogo()}
        self.assertFalse({'estado_de_instagram', 'cambiar_canal_instagram'} & de_vendedora)
        for nombre, argumentos in (('estado_de_instagram', {}), ('cambiar_canal_instagram', {'encendido': True})):
            with self.subTest(nombre):
                self.assertLess(len(Brian._todas()[nombre]['descripcion']), 260, 'corta, para los modelos pequeños')
                self.assertTrue(Brian._todas()[nombre]['ejemplos'])
                self.assertIn('no tienes permiso', self.brian(self.vendedora, nombre, argumentos)['error'])
        with self.assertRaises(AccessError):
            self.env['dcasa.juan.panel'].with_user(self.vendedora)._estado_instagram()

    def test_dice_todo_lo_que_el_worker_sabe_sin_una_sola_llave(self):
        datos = self.estado()
        self.assertFalse(datos['encendido_en_odoo'])
        self.assertEqual(datos['puerta'], 'inicio de sesión de Instagram (la app de Instagram, graph.instagram.com)')
        self.assertEqual(datos['le_faltan_en_el_worker'], [])
        self.assertEqual(datos['cuenta'], '@bebe.prueba')
        self.assertEqual(datos['llave'], {'vence': '08/02/2027', 'dias_que_quedan': 56, 'renovada_el': '10/12/2026',
                                          'renovacion': 'la última renovación salió bien'})
        self.assertIn('suscrita', datos['suscripcion'])
        self.assertEqual(datos['problemas'], [STANDBY])
        self.assertEqual(datos['estado'], 'hay problemas: mira «problemas»')
        self.assertEqual(datos['standby'], {
            'que_pasa': 'otra app es la receptora principal de 3 mensajes; Caleb no puede contestarlos',
            'ultimo': '13/12/2026'})
        self.assertEqual(datos['abrir']['titulo'], 'Conexiones')
        enviado = json.dumps(datos, ensure_ascii=False)
        for prohibido in (LLAVE_FALSA, 'IGAA', 'x' * 40, TOKEN_WORKER, 'token', 'secreto'):
            self.assertNotIn(prohibido, enviado)
        self.assertEqual(self.worker.llamadas[-1][:2], ('GET', '/odoo/salud'))

    def test_una_llave_metida_en_una_frase_se_tapa(self):
        self.worker.rutas[('GET', '/odoo/salud')] = salud_con(dict(
            INSTAGRAM, problemas=[f'Meta rechaza la llave {LLAVE_FALSA} desde ayer'], cuenta='no es una cuenta'))
        datos = self.estado()
        self.assertEqual(datos['problemas'], ['Meta rechaza la llave *** desde ayer'])
        self.assertIn('todavía no se sabe', datos['cuenta'])

    def test_lo_que_falta_y_la_llave_sin_renovar(self):
        self.worker.rutas[('GET', '/odoo/salud')] = salud_con({
            'activo': False, 'configurado': False, 'faltan': ['INSTAGRAM_APP_SECRET'],
            'puerta': 'inicio_sesion_instagram',
            'llave': {'vence': '2027-01-13', 'vence_seguro': False, 'dias_restantes': 30, 'renovada': None,
                      'renovacion': 'pendiente'}})
        datos = self.estado()
        self.assertEqual(datos['le_faltan_en_el_worker'], ['INSTAGRAM_APP_SECRET'])
        self.assertIn('INSTAGRAM_APP_SECRET', datos['estado'])
        self.assertEqual(datos['llave']['vence'], '13/01/2027 (a más tardar)')
        self.assertEqual(datos['llave']['renovada_el'], 'todavía no')
        self.assertNotIn('standby', datos)

    def test_por_la_pagina_de_facebook_y_un_worker_viejo(self):
        # Un Worker de antes de este cambio no manda nada de Instagram: no se inventa.
        self.worker.rutas[('GET', '/odoo/salud')] = dict(SALUD)
        datos = self.estado()
        self.assertEqual(datos['puerta'], 'sin dato')
        self.assertIn('sin dato', datos['llave'])
        self.assertEqual(datos['suscripcion'], 'sin dato todavía')
        self.worker.rutas[('GET', '/odoo/salud')] = salud_con({'activo': True, 'configurado': True, 'faltan': [],
                                                               'puerta': 'pagina_facebook'})
        datos = self.estado()
        self.assertEqual(datos['puerta'], 'la página de Facebook (graph.facebook.com)')
        self.assertIn('no se guardan en Odoo', datos['estado'])
        self.ajustes.canal_instagram = True
        self.assertEqual(self.estado()['estado'], 'en orden')

    def test_lo_de_odoo_el_ultimo_recibido_enviado_y_por_que_no_salio(self):
        self.assertEqual(self.estado()['en_odoo'], {'ultimo_mensaje_recibido': 'ninguno todavía',
                                                   'ultimo_mensaje_enviado': 'ninguno todavía',
                                                   'ultimo_por_que_no_salio': 'ninguno'})
        self.registrar('Hola, ¿tienen cunas?', canal='instagram', id_externo=CLIENTE_IG,
                       ts=datetime(2026, 12, 13, 15, 0))
        self.registrar('¡Hola! Sí, tenemos.', canal='instagram', id_externo=CLIENTE_IG, autor='bot',
                       ts=datetime(2026, 12, 13, 15, 1))
        _conv, fallido, _creado = self.registrar('Te paso la foto', canal='instagram', id_externo=CLIENTE_IG,
                                                 autor='bot', ts=datetime(2026, 12, 13, 15, 5))
        fallido.with_context(**{CLAVE_SISTEMA: True}).sudo().write({
            'estado_envio': 'fallido', 'ultimo_intento': datetime(2026, 12, 13, 15, 6),
            'error_envio': 'meta send 400: Meta: no es el dueño del hilo (2534037) (código 10)'})
        # Uno de otro canal no cuenta.
        self.registrar('Hola por WhatsApp', ts=datetime(2026, 12, 13, 18, 0))
        en_odoo = self.estado()['en_odoo']
        self.assertEqual(en_odoo['ultimo_mensaje_recibido'], '13/12/2026 10:00', 'hora de Panamá')
        self.assertEqual(en_odoo['ultimo_mensaje_enviado'], '13/12/2026 10:01')
        self.assertEqual(en_odoo['ultimo_por_que_no_salio'], {
            'cuando': '13/12/2026 10:06', 'se_reintenta': False,
            'motivo': 'meta send 400: Meta: no es el dueño del hilo (2534037) (código 10)'})
        self.assertNotIn('cunas', json.dumps(en_odoo, ensure_ascii=False), 'ni el texto de la clienta')

    def test_sin_worker_lo_de_odoo_sale_igual_y_lo_demas_no_se_inventa(self):
        self.worker.rutas[('GET', '/odoo/salud')] = ({'ok': False, 'error': 'caído'}, 503)
        datos = self.estado()
        self.assertIn('Sin eso no se sabe la llave', datos['sin_datos_del_worker'])
        self.assertNotIn('llave', datos)
        self.assertIn('en_odoo', datos)
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            datos = self.estado()
        self.assertIn('Falta conectar el bot', datos['sin_datos_del_worker'])

    def test_con_el_asistente_apagado_lo_dice(self):
        self.ajustes.bot_activo_global = False
        self.assertIn('Caleb está apagado', self.estado(self.admin)['ojo_asistente_apagado'])

    def test_encender_pide_confirmacion_avisa_lo_que_falta_y_queda_en_el_historial(self):
        self.worker.rutas[('GET', '/odoo/salud')] = salud_con(dict(INSTAGRAM, configurado=False,
                                                                   faltan=['INSTAGRAM_APP_SECRET']))
        propuesta = self.brian(self.gerente, 'cambiar_canal_instagram', {'encendido': True})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn('Instagram: apagado → encendido', propuesta['resumen'])
        self.assertIn('Ojo: Al Worker le faltan INSTAGRAM_APP_SECRET', propuesta['resumen'])
        self.assertFalse(self.ajustes.canal_instagram, 'sin confirmar, no cambia nada')
        hecho = self.env['brian.herramientas'].with_user(self.gerente).confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertTrue(self.ajustes.canal_instagram)
        self.assertEqual((hecho['datos']['cambiado'], hecho['datos']['instagram']), (True, 'encendido'))
        self.assertIn('INSTAGRAM_APP_SECRET', hecho['datos']['ojo'])
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_canal_instagram'))
        self.env.cr.precommit.run()   # el historial se escribe al cerrar la transacción
        cambio = self.ajustes.message_ids.filtered(
            lambda m: m.tracking_value_ids.filtered(lambda t: t.field_id.name == 'canal_instagram'))
        self.assertTrue(cambio, 'queda en el historial de Ajustes de Juan')
        self.assertEqual(cambio[:1].author_id, self.gerente.partner_id, 'con quién lo cambió')

    def test_encender_con_todo_listo_no_avisa_y_apagar_tambien_pide_confirmacion(self):
        propuesta = self.brian(self.admin, 'cambiar_canal_instagram', {'encendido': True})
        self.assertNotIn('Ojo', propuesta['resumen'])
        hecho = self.env['brian.herramientas'].with_user(self.admin).confirmar(propuesta['accion_id'])
        self.assertNotIn('ojo', hecho['datos'])
        self.assertTrue(self.ajustes.canal_instagram)
        # Pedir lo que ya está no cambia nada (ni deja otra línea en el historial).
        otra = self.brian(self.admin, 'cambiar_canal_instagram', {'encendido': True})
        self.assertEqual(self.env['brian.herramientas'].with_user(self.admin).confirmar(otra['accion_id'])['datos'],
                         {'cambiado': False, 'instagram': 'ya estaba encendido'})
        apagar = self.brian(self.gerente, 'cambiar_canal_instagram', {'encendido': False})
        self.assertTrue(apagar.get('requiere_confirmacion'))
        self.assertIn('encendido → apagado', apagar['resumen'])
        self.assertIn('no se guardan en Odoo', apagar['resumen'], 'apagado, el Worker descarta lo que llega')
        self.env['brian.herramientas'].with_user(self.gerente).confirmar(apagar['accion_id'])
        self.assertFalse(self.ajustes.canal_instagram)

    def test_un_encendido_que_no_es_si_o_no_no_llega_a_la_tarjeta(self):
        # «sí»/«no» en texto sí valen (el registro los convierte); esto no.
        for malo in ({'encendido': 'tal vez'}, {'encendido': 1}, {}):
            with self.subTest(argumentos=malo):
                respuesta = self.brian(self.gerente, 'cambiar_canal_instagram', malo)
                self.assertFalse(respuesta['ok'], respuesta)
                self.assertFalse(respuesta.get('requiere_confirmacion'))
        self.assertFalse(self.ajustes.canal_instagram)
        self.assertFalse(self.brian(self.vendedora, 'cambiar_canal_instagram', {'encendido': True})['ok'])
        self.assertFalse(self.ajustes.canal_instagram)
