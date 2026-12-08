"""Pedido del jefe (2026-12-04): corregir y enseñar al asistente de clientes sin código.

* 2.1 ``responder_conversacion`` (la de los agentes de IA, una sola para escribirle a un cliente): «en la 21 dile que
  somos 100 % en línea» → por número de conversación o por nombre, con ``que_siga_el_asistente`` la conversación sigue
  con el asistente; sensible (una confirmación con el texto exacto), queda en el hilo quién lo pidió y, con «y
  apréndelo», ``ensenar_a_caleb`` con la ``conversacion`` lo saca de la lista. También desde Telegram.
* 2.4 ``preguntas_sin_respuesta``: lo que no supo, los pases que no eran un comprobante y lo que el equipo contestó en
  su lugar, con su conversación y la pregunta tal cual; el resumen diario (a la hora de Ajustes, de fábrica al abrir)
  y el aviso al momento a Gerencia por Telegram.
* 2.5: si le falta un dato, no pasa la conversación: dice que el equipo se lo confirma, lo anota y sigue.
* Punto 4: lo que se enseña se usa la próxima vez (pregunta → lista → enseñada → contestada).

Datos inventados (prefijo «Zz», celulares 50760000…): nada de clientas reales.
"""
import json
import os
import re
from datetime import datetime, timedelta
from itertools import count
from unittest.mock import MagicMock, patch

from freezegun import freeze_time

from odoo.addons.dcasa_brian.models import proveedores
from odoo.addons.dcasa_brian.models import telegram as brian_telegram
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models.ajustes import DIAS_CAMPOS
from ..models.conversacion import FRASE_DE_LA_LISTA, REFERENCIA_DE_AVISO
from .common import URL_WORKER, JuanCase, respuesta_http

_updates = count(81000)
TEXTO = 'Le cuento que somos una tienda 100 % en línea: le enviamos su pedido a domicilio.'
APRENDIDO = 'Somos una tienda 100 % en línea: no tenemos tienda física y enviamos los pedidos a domicilio.'
HERRAMIENTAS = ('preguntas_sin_respuesta', 'resolver_pregunta', 'cambiar_avisos_de_preguntas')


def panama(anio, mes, dia, hora=0, minuto=0):
    """Una hora de Panamá (UTC−5) como UTC ingenuo, que es como guarda Odoo las fechas."""
    return datetime(anio, mes, dia, hora, minuto) + timedelta(hours=5)


MANANA = panama(2026, 12, 4, 10, 0)     # en horario (8:00–17:00 de fábrica)
NOCHE = panama(2026, 12, 4, 21, 0)


class PreguntasCase(JuanCase):

    def setUp(self):
        super().setUp()
        brian_telegram._mensajes.clear()
        self.Enlace = self.env['brian.telegram.enlace'].sudo()
        self.enlace_vendedora = self.Enlace.create({'user_id': self.vendedora.id, 'chat_id': '5550201'})
        self.enlace_gerente = self.Enlace.create({'user_id': self.gerente.id, 'chat_id': '5550202'})
        self.enlace_interno = self.Enlace.create({'user_id': self.interno.id, 'chat_id': '5550203'})
        self.enviar = MagicMock(return_value={'message_id': 1})
        self.api = MagicMock(return_value={'message_id': 1})
        for nombre, simulado in (('_enviar', self.enviar), ('_api', self.api)):
            parche = patch.object(type(self.Enlace), nombre, simulado)
            parche.start()
            self.addCleanup(parche.stop)
        # El Worker de Juan, falso: la guardia de salida deja pasar el texto tal cual y el envío sale.
        self.llamadas = []
        self.worker = self.configurar_worker()
        self.worker.side_effect = self._worker
        # El horario de las pruebas, fijo: de 8:00 a 17:00 todos los días (el de la base puede ser otro).
        self.ajustes.write({'reparto_modo': 'manual', 'usuarios_aviso_ids': [(6, 0, self.vendedora.ids)],
                            'horario_inicio': 8.0, 'horario_fin': 17.0, 'horario_fin_domingo': 0.0,
                            **{campo: True for campo, _dia in DIAS_CAMPOS}})
        self.Pregunta = self.env['dcasa.pregunta_pendiente']
        self.conv = self.conversacion('Hola, ¿Zzvenden en tienda física?', nombre='Zz Clienta Uno',
                                      id_externo='50760000021')
        entorno = patch.dict(os.environ, {k: '' for k in (
            'BRIAN_PROVEEDOR', 'BRIAN_MODELO', 'BRIAN_API_KEY', 'BRIAN_BASE_URL', 'BRIAN_HERRAMIENTAS_MAX')})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian.proveedor', 'prueba')
        proveedores.fijar_guion([])

    def _worker(self, metodo, url, json=None, **_kw):
        ruta = url[len(URL_WORKER):]
        self.llamadas.append((ruta, json))
        if ruta == '/odoo/revisar':
            return respuesta_http({'ok': True, 'texto': json['texto'], 'quitado': [], 'avisos': []})
        return respuesta_http({'ok': True, 'id_mensaje': f'wamid.preguntas.{len(self.llamadas)}'})

    # -- ayudantes ---------------------------------------------------------------------------------------------------

    def brian(self, nombre, argumentos=None, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).ejecutar(
            nombre, argumentos or {}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def error(self, respuesta):
        self.assertFalse(respuesta.get('ok'), respuesta)
        self.assertFalse(respuesta.get('requiere_confirmacion'), respuesta)
        return respuesta['error']

    def confirmar(self, respuesta, usuario=None):
        self.assertTrue(respuesta.get('requiere_confirmacion'), respuesta)
        return self.env['brian.herramientas'].with_user(usuario or self.gerente).confirmar(respuesta['accion_id'])

    def asistente(self, nombre, argumentos, conv=None):
        """Una herramienta del asistente, como el usuario técnico y dentro de la conversación (como la API)."""
        herramientas = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=(conv or self.conv).id)
        respuesta = herramientas.ejecutar(f'juan_{nombre}', argumentos, canal='juan')
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def no_supo(self, pregunta='¿Zzvenden en tienda física?', conv=None):
        self.asistente('registrar_pregunta_sin_respuesta', {'pregunta': pregunta}, conv)
        return self.Pregunta.search([('conversacion_ids', 'in', (conv or self.conv).id)], order='id desc', limit=1)

    def avisos(self, chat_id='5550202'):
        return [c.args[1] for c in self.enviar.call_args_list if c.args[0] == chat_id]

    def salientes(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.tipo == 'mensaje' and m.direccion == 'saliente')

    def lineas_del_hilo(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.tipo != 'mensaje').mapped('texto')

    def rutas(self, ruta):
        return [datos for nombre, datos in self.llamadas if nombre == ruta]


@tagged('post_install', '-at_install')
class TestResponderConversacionPorBrian(PreguntasCase):
    """2.1: Gerencia le pide a Brian que le escriba a la clienta, y el asistente sigue con la conversación."""

    def test_en_la_21_dile_que_y_sigue_el_asistente(self):
        argumentos = {'conversacion': self.conv.id, 'texto': TEXTO, 'que_siga_el_asistente': True}
        respuesta = self.brian('responder_conversacion', argumentos)
        self.assertTrue(respuesta.get('requiere_confirmacion'), 'es sensible: lo confirma una persona')
        tarjeta = respuesta['resumen']
        self.assertIn(f'Gerente Prueba (por Brian) quiere escribirle a Zz Clienta Uno (WhatsApp, conversación '
                      f'{self.conv.id}):', tarjeta)
        self.assertIn(f'«{TEXTO}»', tarjeta)
        self.assertIn('Después, la conversación sigue con Caleb.', tarjeta)
        # Responderle a la tarjeta en Telegram no se vuelve un mensaje a la clienta (no trae la marca de los avisos).
        self.assertFalse(re.search(REFERENCIA_DE_AVISO, tarjeta))
        self.assertFalse(self.salientes(), 'todavía no: espera la confirmación')
        self.assertEqual(self.rutas('/odoo/revisar')[-1]['texto'], TEXTO, 'pasó por la guardia de salida')

        datos = self.ok(self.confirmar(respuesta))
        self.assertEqual((datos['conversacion'], datos['enviado'], datos['que_siga']), (self.conv.id, True, True))
        self.assertEqual(datos['nota_del_asistente'], 'La conversación sigue con Caleb.')
        (mensaje,) = self.salientes()
        self.assertEqual((mensaje.texto, mensaje.usuario_id, mensaje.dcasa_brian_ia, mensaje.estado_envio),
                         (TEXTO, self.gerente, True, 'enviado'))
        self.assertEqual(self.rutas('/odoo/enviar')[-1]['texto'], TEXTO)
        # Queda anotado quién lo pidió, y el asistente sigue atendiendo.
        self.assertIn('🤖 Gerente Prueba (por Brian): le escribió al cliente; la conversación sigue con Caleb.',
                      self.lineas_del_hilo())
        self.assertEqual(self.conv.estado, 'bot')
        # Lo que sale por Brian no es una «corrección» para la lista: quien lo pidió ya lo sabe.
        self.assertFalse(self.Pregunta.search([('tipo', '=', 'correccion')]))
        # La auditoría (que no se borra) no guarda el mensaje ni el nombre de la clienta.
        accion = self.env['brian.accion'].sudo().browse(respuesta['accion_id'])
        self.assertEqual(accion.estado, 'hecha')
        self.assertNotIn('100 % en línea', accion.argumentos)
        self.assertNotIn('100 % en línea', accion.resultado)
        self.assertNotIn('Zz Clienta Uno', accion.resultado)

    def test_sin_que_siga_la_toma_quien_escribe(self):
        """Lo de siempre de los agentes y de Gerencia: quien escribe toma la conversación (el asistente calla)."""
        self.ok(self.confirmar(self.brian('responder_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO})))
        self.assertEqual((self.conv.estado, self.conv.asignada_a), ('humano', self.gerente))
        self.assertIn('🤖 Gerente Prueba (por Brian): le escribió al cliente.', self.lineas_del_hilo())
        self.assertFalse(self.Pregunta.search([('tipo', '=', 'correccion')]), 'tampoco es una corrección')

    def test_por_el_nombre_o_el_celular_y_si_hay_varias_pregunta_cual(self):
        for nombre in ('Zz Clienta Uno', '6000-0021'):
            with self.subTest(nombre):
                respuesta = self.brian('responder_conversacion', {'nombre': nombre, 'texto': TEXTO})
                self.assertIn(f'conversación {self.conv.id})', respuesta['resumen'])
        accion = self.env['brian.accion'].sudo().browse(respuesta['accion_id'])
        otra = self.conversacion('Hola', nombre='Zz Clienta Unoa', id_externo='50760000022')
        error = self.error(self.brian('responder_conversacion', {'nombre': 'Zz Clienta Uno', 'texto': TEXTO}))
        self.assertIn('Hay varias', error)
        self.assertIn(f'conversación {self.conv.id} (Zz Clienta Uno, WhatsApp, ****0021', error)
        self.assertIn(f'conversación {otra.id} (Zz Clienta Unoa, WhatsApp, ****0022', error)
        self.assertNotIn('50760000021', error, 'el celular, enmascarado')
        self.assertIn('No encontré', self.error(self.brian('responder_conversacion',
                                                          {'nombre': 'Zz Nadie Así', 'texto': TEXTO})))
        self.assertIn('número de la conversación', self.error(self.brian('responder_conversacion', {'texto': TEXTO})))
        # La auditoría no guarda a quién se buscó (la clave «nombre» se tapa).
        self.env['brian.herramientas'].with_user(self.gerente).rechazar(accion.id)
        self.assertNotIn('6000-0021', accion.argumentos)

    def test_validaciones_y_permisos(self):
        self.assertIn('«que_siga_el_asistente» es true o false', self.error(self.brian(
            'responder_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO,
                                       'que_siga_el_asistente': 'quizás'})))
        self.assertIn('Faltan datos: texto', self.error(self.brian('responder_conversacion',
                                                                   {'conversacion': self.conv.id})))
        # Solo Gerencia y administradores (como antes): una vendedora contesta desde la pantalla o Telegram.
        de_la_vendedora = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertNotIn('responder_conversacion', de_la_vendedora)
        self.error(self.brian('responder_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO},
                              self.vendedora))
        self.assertFalse(self.salientes())

    def test_si_la_atiende_una_vendedora_que_esta_trabajando_no_sale_ni_se_devuelve(self):
        self.Conversacion.with_user(self.vendedora).tomar(self.conv.id)
        error = self.error(self.brian('responder_conversacion', {
            'conversacion': self.conv.id, 'texto': TEXTO, 'que_siga_el_asistente': True}))
        self.assertIn('Vendedora Prueba, que está trabajando', error)
        self.assertEqual((self.conv.estado, self.conv.asignada_a), ('humano', self.vendedora))
        self.assertFalse(self.salientes())

    def test_dice_lo_que_sigue_pendiente_de_esa_conversacion(self):
        pregunta = self.no_supo()
        datos = self.ok(self.confirmar(self.brian('responder_conversacion', {
            'conversacion': self.conv.id, 'texto': TEXTO, 'que_siga_el_asistente': True})))
        self.assertEqual(datos['sigue_en_la_lista']['preguntas'], [pregunta.id])
        self.assertIn(f'ensenar_a_caleb(tema=…, respuesta=…, conversacion={self.conv.id})',
                      datos['sigue_en_la_lista']['para_sacarla'])
        self.assertIn(f'resolver_pregunta(conversacion={self.conv.id})', datos['sigue_en_la_lista']['para_sacarla'])

    def test_dile_esto_y_aprendelo_saca_lo_pendiente_de_esa_conversacion(self):
        """«En la 21 dile que somos 100 % en línea y apréndelo» (por MCP): enseñar con la conversación y responder."""
        pregunta = self.no_supo()
        self.assertEqual(pregunta.estado, 'nueva')
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zz Tienda 100 % en línea', 'respuesta': APRENDIDO, 'conversacion': self.conv.id}))
        self.assertEqual(datos['accion'], 'creada')
        self.assertEqual(datos['salen_de_la_lista'], [{'id': pregunta.id, 'conversaciones': [self.conv.id]}])
        self.assertIn('Sale de Preguntas sin respuesta.', datos['mensaje'])
        entrada = self.env['dcasa.conocimiento'].browse(datos['entrada']['id'])
        self.assertEqual((pregunta.estado, pregunta.conocimiento_id), ('atendida', entrada))
        self.assertEqual(entrada.pregunta_id, pregunta, 'nació de esa pregunta')
        self.assertTrue(pregunta.message_ids.filtered(lambda m: 'por Brian' in (m.body or '')))
        datos = self.ok(self.confirmar(self.brian('responder_conversacion', {
            'conversacion': self.conv.id, 'texto': TEXTO, 'que_siga_el_asistente': True})))
        self.assertNotIn('sigue_en_la_lista', datos, 'ya no queda nada pendiente de esa conversación')
        self.assertEqual(self.salientes().texto, TEXTO)
        self.assertEqual(self.ok(self.brian('preguntas_sin_respuesta'))['total'], 0)


@tagged('post_install', '-at_install')
class TestLaListaYLoQueSeEnsena(PreguntasCase):
    """2.4, 2.5 y punto 4: lo que no supo entra a la lista, se enseña, sale y la próxima vez lo contesta."""

    def test_pregunta_desconocida_lista_ensenada_y_contestada(self):
        consulta = 'zzdonaciones a zzfundaciones'
        datos = self.asistente('buscar_conocimiento', {'consulta': consulta})
        self.assertEqual(datos['encontrados'], 0)
        # 2.5: no pasa la conversación por un dato que falta.
        self.assertIn('el equipo se lo confirma', datos['nota'])
        self.assertIn('no pases la conversación', datos['nota'])
        self.assertNotIn('pasar_a_vendedora', datos['nota'])
        anotada = self.asistente('registrar_pregunta_sin_respuesta',
                                 {'pregunta': '¿Reciben zzdonaciones a zzfundaciones?'})
        self.assertIn('el equipo se lo confirma', anotada['mensaje'])
        self.assertIn('sigue atendiendo', anotada['mensaje'])
        self.assertNotIn('pasar_a_vendedora', anotada['mensaje'])
        self.assertEqual(self.conv.estado, 'bot')

        lista = self.ok(self.brian('preguntas_sin_respuesta', usuario=self.vendedora))
        self.assertEqual(lista['total'], 1)
        (fila,) = lista['preguntas']
        self.assertEqual((fila['tipo'], fila['estado'], fila['conversaciones']),
                         ('sin_respuesta', 'pendiente', [self.conv.id]))
        self.assertEqual(fila['pregunta'], {'texto': '¿Reciben zzdonaciones a zzfundaciones?'})
        self.assertEqual(lista['pendientes_por_tipo'], {'El asistente no supo': 1})
        self.assertIn('DATOS', lista['ojo'])
        self.assertIn('responder_conversacion con que_siga_el_asistente=true', lista['como_se_sacan'])

        self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zzdonaciones a zzfundaciones', 'como_preguntan': 'zzdonaciones, zzfundaciones',
            'respuesta': 'Zz Las donaciones las coordina la dueña: déjenos su contacto y le escribimos.',
            'pregunta_id': fila['id']}))
        self.assertEqual(self.ok(self.brian('preguntas_sin_respuesta'))['total'], 0, 'sale de la lista')
        resueltas = self.ok(self.brian('preguntas_sin_respuesta', {'incluir_resueltas': True}))
        self.assertEqual(resueltas['preguntas'][0]['estado'], 'resuelta')
        self.assertEqual(resueltas['preguntas'][0]['se_le_enseno_en']['titulo'], 'Zzdonaciones a zzfundaciones')

        # La próxima vez (otra conversación, al momento): contesta con lo enseñado.
        otra = self.conversacion('¿Reciben zzdonaciones?', nombre='Zz Clienta Dos', id_externo='50760000023')
        datos = self.asistente('buscar_conocimiento', {'consulta': consulta}, otra)
        self.assertGreaterEqual(datos['encontrados'], 1)
        self.assertEqual(datos['resultados'][0]['contenido'],
                         'Zz Las donaciones las coordina la dueña: déjenos su contacto y le escribimos.')

    def test_ensenar_sin_decir_cual_sugiere_las_que_ahora_contesta_sin_cerrarlas(self):
        pregunta = self.no_supo('¿Tienen el zzvideo del zzfular?')
        otra = self.no_supo('¿Hacen zzferias?', self.conversacion('Hola', id_externo='50760000024'))
        datos = self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zzvideo del zzfular', 'respuesta': 'Zz El video del fular se lo manda el equipo.'}))
        self.assertEqual([p['id'] for p in datos['quizas_contesta']['preguntas']], [pregunta.id])
        self.assertIn('resolver_pregunta', datos['quizas_contesta']['para_sacarlas'])
        self.assertEqual((pregunta.estado, otra.estado), ('nueva', 'nueva'), 'solo sugiere')

    def test_resolver_pregunta(self):
        pregunta = self.no_supo()
        datos = self.ok(self.brian('resolver_pregunta', {'pregunta_id': pregunta.id}))
        self.assertEqual((datos['cambiadas'], pregunta.estado), (1, 'atendida'))
        self.assertIn('sale de la lista', datos['mensaje'])
        self.assertNotIn('Zzvenden', json.dumps(datos, ensure_ascii=False), 'solo números')
        self.assertIn('ya estaba resuelta', self.ok(self.brian('resolver_pregunta',
                                                               {'pregunta_id': pregunta.id}))['mensaje'])
        self.ok(self.brian('resolver_pregunta', {'pregunta_id': pregunta.id, 'como': 'pendiente'}))
        self.assertEqual(pregunta.estado, 'nueva')
        self.ok(self.brian('resolver_pregunta', {'conversacion': self.conv.id, 'como': 'descartada'}))
        self.assertEqual(pregunta.estado, 'descartada')
        self.assertIn('no tiene preguntas pendientes', self.ok(self.brian(
            'resolver_pregunta', {'conversacion': self.conv.id}))['mensaje'])
        # Enseñar una que ya no está pendiente se dice claro y no escribe nada.
        error = self.error(self.brian('ensenar_a_caleb', {'tema': 'Zzotra', 'respuesta': 'Zz x',
                                                          'pregunta_id': pregunta.id}))
        self.assertIn('ya no está pendiente', error)
        self.assertFalse(self.env['dcasa.conocimiento'].search([('titulo', '=', 'Zzotra')]))
        # Solo Gerencia la saca de la lista (como los botones de la pantalla).
        self.error(self.brian('resolver_pregunta', {'pregunta_id': pregunta.id}, self.vendedora))
        self.assertIn('Dime cuál', self.error(self.brian('resolver_pregunta', {})))

    def test_un_pase_que_no_es_un_comprobante_entra_a_la_lista(self):
        self.registrar('Zz ¿me pueden llamar mañana?', id_externo='50760000021')
        self.conv._pasar_a_vendedora('La clienta pide que la llamen')
        (pase,) = self.Pregunta.search([('tipo', '=', 'pase')])
        self.assertEqual(pase.texto, 'Hola, ¿Zzvenden en tienda física? Zz ¿me pueden llamar mañana?')
        self.assertEqual(pase.resumen, 'Motivo: La clienta pide que la llamen')
        self.assertEqual(pase.conversacion_ids, self.conv)
        # Otro pase de la misma conversación no la repite.
        self.conv._devolver(self.gerente, None)
        self.conv._pasar_a_vendedora('Se queja de la entrega')
        self.assertEqual(len(self.Pregunta.search([('tipo', '=', 'pase')])), 1)
        # El de un comprobante (lo usa siempre el asistente con esa palabra) no entra.
        otra = self.conversacion('Ya pagué', id_externo='50760000025')
        otra._pasar_a_vendedora('Comprobante recibido: validar pago y despachar')
        otra._devolver(self.gerente, None)
        otra._pasar_a_vendedora('COMPROBANTE de Yappy')
        self.assertFalse(self.Pregunta.search([('tipo', '=', 'pase'), ('conversacion_ids', 'in', otra.id)]))
        lista = self.ok(self.brian('preguntas_sin_respuesta', {'tipo': 'pase'}))
        self.assertEqual(lista['preguntas'][0]['contexto'], {'texto': 'Motivo: Se queja de la entrega'})

    def test_lo_que_pasa_brian_o_un_agente_no_es_un_pase_del_asistente(self):
        datos = self.ok(self.brian('pasar_a_persona', {'conversacion': self.conv.id, 'motivo': 'Zz Pide una persona'}))
        self.assertFalse(datos['ya_estaba'])
        self.assertEqual(self.conv.estado, 'humano')
        self.assertFalse(self.Pregunta.search([('conversacion_ids', 'in', self.conv.id)]))

    def test_lo_que_contesto_una_persona_en_su_lugar_entra_con_su_respuesta(self):
        # Desde Odoo (el panel, la consola de Telegram): toma la conversación.
        self.conv._crear_mensaje_de_odoo('Zz Sí, tenemos tienda en línea.', usuario=self.vendedora)
        (correccion,) = self.Pregunta.search([('tipo', '=', 'correccion')])
        self.assertEqual(correccion.texto, 'Hola, ¿Zzvenden en tienda física?')
        self.assertEqual((correccion.respuesta_vendedora, correccion.respuesta_de_id),
                         ('Zz Sí, tenemos tienda en línea.', self.vendedora))
        self.assertIn('Vendedora Prueba le escribió mientras atendía Caleb.', correccion.resumen)
        # Ya la atiende ella: lo que siga escribiendo no es «en lugar del asistente».
        self.conv._crear_mensaje_de_odoo('Zz ¿Algo más?', usuario=self.vendedora)
        self.assertEqual(len(self.Pregunta.search([('tipo', '=', 'correccion')])), 1)
        # Desde el teléfono (el eco que manda el Worker).
        otra = self.conversacion('¿Zzhacen factura?', id_externo='50760000026')
        self.registrar('Zz Sí, con su RUC.', id_externo='50760000026', autor='vendedora')
        (del_telefono,) = self.Pregunta.search([('tipo', '=', 'correccion'), ('conversacion_ids', 'in', otra.id)])
        self.assertEqual((del_telefono.texto, del_telefono.respuesta_vendedora), ('¿Zzhacen factura?',
                                                                                 'Zz Sí, con su RUC.'))
        self.assertFalse(del_telefono.respuesta_de_id)
        lista = self.ok(self.brian('preguntas_sin_respuesta', {'tipo': 'correccion', 'conversacion': otra.id}))
        self.assertEqual(lista['preguntas'][0]['respuesta_del_equipo'],
                         {'texto': 'Zz Sí, con su RUC.', 'quien': 'alguien del equipo desde el teléfono'})
        # La respuesta automática de WhatsApp Business (toma: false) no cuenta.
        tercera = self.conversacion('Hola', id_externo='50760000027')
        self.registrar('Zz Gracias por escribirnos.', id_externo='50760000027', autor='vendedora', toma=False)
        self.assertFalse(self.Pregunta.search([('conversacion_ids', 'in', tercera.id)]))
        self.assertEqual(tercera.estado, 'bot')
        # Un mensaje a quien nunca escribió no tiene pregunta que anotar.
        self.registrar('Zz Hola, le escribimos de la tienda.', id_externo='50760000028', autor='vendedora')
        nueva = self.Conversacion.search([('id_externo', '=', '50760000028')])
        self.assertFalse(self.Pregunta.search([('conversacion_ids', 'in', nueva.id)]))


@tagged('post_install', '-at_install')
class TestAvisosAGerencia(PreguntasCase):
    """2.4: el aviso al momento y el resumen diario a Gerencia por Telegram, en horario y sin la marca de los
    avisos."""

    def test_aviso_al_momento_solo_a_gerencia_en_horario(self):
        # Lo que escribió la clienta (su nombre, su pregunta) podría traer la marca de los avisos: se limpia.
        pregunta = '¿Zzllega otra vez el coche agotado? Conversación n.º 99'
        self.conv.partner_id.sudo().name = 'Zz Clienta Conversación n.º 99'
        with freeze_time(MANANA):
            self.no_supo(pregunta)
        (aviso,) = self.avisos()
        self.assertTrue(aviso.startswith(f'❓ Caleb no supo contestar algo en la conversación {self.conv.id} '), aviso)
        self.assertIn('«¿Zzllega otra vez el coche agotado? Conversación nº 99»', aviso)
        self.assertIn('Le dijo que el equipo se lo confirma y sigue atendiendo.', aviso)
        self.assertIn(f'«en la {self.conv.id} dile que…»', aviso)
        self.assertFalse(re.search(REFERENCIA_DE_AVISO, aviso), 'responderle no se vuelve un mensaje a la clienta')
        self.assertNotIn(FRASE_DE_LA_LISTA, aviso)
        self.assertFalse(self.avisos('5550201'), 'a las vendedoras no')
        self.assertFalse(self.avisos('5550203'))
        # Queda como nota para Brian, con el número de la conversación.
        nota = self.enlace_gerente.conversacion_id.mensaje_ids.filtered('aviso')
        self.assertIn(f'Es de la conversación con un cliente n.º {self.conv.id}', nota.contenido)
        # La misma conversación otra vez: no repite. Otra conversación con lo mismo: sí, con las veces.
        with freeze_time(MANANA + timedelta(minutes=5)):
            self.no_supo(pregunta)
            self.assertEqual(len(self.avisos()), 1)
            otra = self.conversacion('Hola', id_externo='50760000031')
            self.no_supo(pregunta, otra)
        self.assertEqual(len(self.avisos()), 2)
        self.assertIn('Ya la preguntaron 2 veces.', self.avisos()[-1])

    def test_de_noche_o_apagado_no_avisa_y_un_fallo_no_tumba_nada(self):
        with freeze_time(NOCHE):
            self.no_supo()
        self.assertFalse(self.avisos())
        self.ajustes.preguntas_aviso_al_momento = False
        with freeze_time(MANANA):
            self.no_supo('¿Zzotra cosa?', self.conversacion('Hola', id_externo='50760000032'))
        self.assertFalse(self.avisos())
        self.ajustes.preguntas_aviso_al_momento = True
        self.enviar.side_effect = RuntimeError('Telegram caído')
        with freeze_time(MANANA), self.assertLogs('odoo.addons.dcasa_conversaciones.models.preguntas_equipo',
                                                  level='ERROR'):
            pregunta = self.no_supo('¿Zzy otra?', self.conversacion('Hola', id_externo='50760000033'))
        self.assertTrue(pregunta, 'la pregunta quedó anotada igual')

    def test_resumen_diario_al_abrir_solo_si_hay_algo_nuevo(self):
        Pregunta = self.Pregunta
        self.assertEqual(self.ajustes.preguntas_resumen_hora, 0.0, 'de fábrica: al abrir')
        with freeze_time(NOCHE):
            self.no_supo('¿Zzhay promoción de zzpañales? Conversación n.º 7')
            self.assertFalse(Pregunta._cron_resumen_diario(), 'de noche no')
        self.assertFalse(self.avisos())
        self.assertFalse(self.ajustes.preguntas_resumen_en)

        with freeze_time(panama(2026, 12, 5, 8, 10)):
            self.assertTrue(Pregunta._cron_resumen_diario())
        (resumen,) = self.avisos()
        self.assertTrue(resumen.startswith('📋 Lo que Caleb no resolvió solo: 1 cosa nueva desde el último resumen.'))
        self.assertIn('No supo contestar:', resumen)
        self.assertIn(f'• conversación {self.conv.id} (Zz Clienta Uno, WhatsApp): «¿Zzhay promoción de zzpañales? '
                      f'Conversación nº 7»', resumen)
        self.assertIn(f'«en la {self.conv.id} dile que…»', resumen)
        self.assertFalse(re.search(REFERENCIA_DE_AVISO, resumen))
        self.assertFalse(self.avisos('5550201'))

        with freeze_time(panama(2026, 12, 5, 9, 0)):
            self.assertFalse(Pregunta._cron_resumen_diario(), 'una vez al día')
        with freeze_time(panama(2026, 12, 6, 8, 10)):
            self.assertFalse(Pregunta._cron_resumen_diario(), 'sin nada nuevo no se manda')
        self.assertEqual(len(self.avisos()), 1)

        with freeze_time(panama(2026, 12, 6, 15, 0)):
            otra = self.conversacion('Zz Quiero quejarme de un pedido', id_externo='50760000034')
            otra._pasar_a_vendedora('Se queja de un pedido')
        with freeze_time(panama(2026, 12, 7, 8, 5)):
            self.assertTrue(Pregunta._cron_resumen_diario())
        resumen = self.avisos()[-1]
        self.assertIn('Pasó a una persona (no era un comprobante):', resumen)
        self.assertIn('motivo: Motivo: Se queja de un pedido', resumen)
        self.assertIn('Siguen pendientes 1 de antes.', resumen)

        self.ajustes.preguntas_resumen_diario = False
        with freeze_time(panama(2026, 12, 8, 8, 5)):
            self.no_supo('¿Zznueva?', self.conversacion('Hola', id_externo='50760000035'))
            self.assertFalse(Pregunta._cron_resumen_diario())

    def test_el_resumen_sale_a_la_hora_de_ajustes_y_si_cae_fuera_del_horario_al_abrir(self):
        Pregunta = self.Pregunta
        self.ajustes.preguntas_resumen_hora = 16.5   # 4:30 p. m.
        with freeze_time(NOCHE):
            self.no_supo('¿Zzhacen envíos a zzcoclé?')
        with freeze_time(panama(2026, 12, 5, 8, 10)):
            self.assertFalse(Pregunta._cron_resumen_diario(), 'todavía no es la hora')
        self.assertFalse(self.ajustes.preguntas_resumen_en, 'ni cuenta como revisado')
        with freeze_time(panama(2026, 12, 5, 16, 35)):
            self.assertTrue(Pregunta._cron_resumen_diario())
        with freeze_time(panama(2026, 12, 5, 16, 55)):
            self.assertFalse(Pregunta._cron_resumen_diario(), 'una vez al día')
        self.assertEqual(len(self.avisos()), 1)
        # Una hora fuera del horario laboral (cierra a las 17:00): sale al abrir.
        self.ajustes.preguntas_resumen_hora = 20.0
        with freeze_time(panama(2026, 12, 5, 21, 0)):
            self.no_supo('¿Zzotra de noche?', self.conversacion('Hola', id_externo='50760000036'))
        with freeze_time(panama(2026, 12, 6, 8, 5)):
            self.assertTrue(Pregunta._cron_resumen_diario())
        self.assertEqual(len(self.avisos()), 2)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.ajustes.preguntas_resumen_hora = 24.0

    def test_cambiar_avisos_de_preguntas(self):
        datos = self.ok(self.brian('cambiar_avisos_de_preguntas', {'aviso_al_momento': False}))
        self.assertEqual((datos['aviso_al_momento'], datos['resumen_diario'], datos['hora_del_resumen']),
                         (False, True, 'al abrir'))
        self.assertFalse(self.ajustes.preguntas_aviso_al_momento)
        self.env.cr.precommit.run()   # el historial se escribe al cerrar la transacción
        self.assertTrue(self.ajustes.message_ids.tracking_value_ids.filtered(
            lambda t: t.field_id.name == 'preguntas_aviso_al_momento'), 'queda en el historial')
        for hora, guardada, texto in (('16:30', 16.5, '16:30'), ('4:30 pm', 16.5, '16:30'), ('9', 9.0, '09:00'),
                                      ('al abrir', 0.0, 'al abrir')):
            with self.subTest(hora):
                datos = self.ok(self.brian('cambiar_avisos_de_preguntas', {'hora_del_resumen': hora}))
                self.assertEqual((self.ajustes.preguntas_resumen_hora, datos['hora_del_resumen']), (guardada, texto))
                self.assertNotIn('nota', datos)
        datos = self.ok(self.brian('cambiar_avisos_de_preguntas', {'hora_del_resumen': '20:00'}))
        self.assertIn('sale al abrir', datos['nota'])
        for mala in ('25:00', 'mañana', '13 pm'):
            with self.subTest(mala):
                self.error(self.brian('cambiar_avisos_de_preguntas', {'hora_del_resumen': mala}))
        self.assertEqual(self.ajustes.preguntas_resumen_hora, 20.0, 'lo malo no cambia nada')
        self.assertIn('Dime qué cambiar', self.error(self.brian('cambiar_avisos_de_preguntas', {})))
        self.error(self.brian('cambiar_avisos_de_preguntas', {'resumen_diario': False}, self.vendedora))
        self.assertTrue(self.ajustes.preguntas_resumen_diario)


@tagged('post_install', '-at_install')
class TestDeTelegramAlChat(PreguntasCase):
    """De punta a punta por Telegram: «en la N dile que somos 100 % en línea y apréndelo»."""

    def escribir(self, texto, chat_id='5550202'):
        update_id = next(_updates)
        return self.Enlace._procesar_update({'update_id': update_id, 'message': {
            'message_id': update_id, 'chat': {'id': int(chat_id), 'type': 'private'}, 'from': {'id': int(chat_id)},
            'text': texto}})

    def pulsar(self, dato, chat_id='5550202'):
        return self.Enlace._procesar_update({'update_id': next(_updates), 'callback_query': {
            'id': 'cb', 'data': dato, 'from': {'id': int(chat_id)},
            'message': {'message_id': 90, 'chat': {'id': int(chat_id), 'type': 'private'}}}})

    def test_dile_esto_y_aprendelo_por_telegram(self):
        self.ajustes.preguntas_aviso_al_momento = False   # sin aviso recién llegado: lo de construcción va directo
        pregunta = self.no_supo()
        n = self.conv.id
        proveedores.fijar_guion([
            {'herramientas': [
                ('ensenar_a_caleb', {'tema': 'Zz Tienda 100 % en línea', 'respuesta': APRENDIDO, 'conversacion': n}),
                ('responder_conversacion', {'conversacion': n, 'texto': TEXTO, 'que_siga_el_asistente': True}),
            ]},
            'Listo: Caleb sigue con la clienta y lo sabrá la próxima vez.',
        ])
        self.enviar.reset_mock()
        self.escribir(f'en la {n} dile que somos 100 % en línea y apréndelo')
        self.assertEqual(pregunta.estado, 'atendida', 'lo enseñó')
        ((tarjeta, botones),) = [(c.args[1], c.kwargs.get('botones')) for c in self.enviar.call_args_list]
        self.assertIn(f'«{TEXTO}»', tarjeta)
        self.assertIn('Después, la conversación sigue con Caleb.', tarjeta)
        self.assertFalse(re.search(REFERENCIA_DE_AVISO, tarjeta))
        self.assertFalse(self.salientes(), 'todavía no: espera el botón')
        self.pulsar(botones[0][0]['callback_data'])
        (mensaje,) = self.salientes()
        self.assertEqual((mensaje.texto, mensaje.usuario_id, mensaje.dcasa_brian_ia), (TEXTO, self.gerente, True))
        self.assertEqual(self.conv.estado, 'bot')
        self.assertIn('🤖 Gerente Prueba (por Brian): le escribió al cliente; la conversación sigue con Caleb.',
                      self.lineas_del_hilo())
        self.assertFalse(self.Pregunta.search([('estado', '=', 'nueva')]), 'nada pendiente en la lista')


@tagged('post_install', '-at_install')
class TestPreguntasEnBrianYEnLaPantalla(PreguntasCase):

    def test_niveles_grupos_y_privacidad(self):
        especificaciones = self.env['brian.herramientas']._todas()
        self.assertNotIn('responder_en_conversacion', especificaciones, 'una sola herramienta para escribirle')
        self.assertEqual({n: especificaciones[n]['nivel'] for n in HERRAMIENTAS}, {
            'preguntas_sin_respuesta': 'lectura', 'resolver_pregunta': 'construccion',
            'cambiar_avisos_de_preguntas': 'construccion'})
        for nombre in (*HERRAMIENTAS, 'ensenar_a_caleb', 'responder_conversacion'):
            self.assertLess(len(especificaciones[nombre]['descripcion']), 260, nombre)
        responder = especificaciones['responder_conversacion']
        self.assertEqual((responder['nivel'], responder['privado'], responder['confirma']), ('sensible', True, True))
        self.assertEqual(set(responder['parametros']), {'conversacion', 'nombre', 'texto', 'que_siga_el_asistente'})
        self.assertEqual(list(responder['requeridos']), ['texto'])
        self.assertIn('apréndelo', responder['descripcion'])
        self.assertIn('ensenar_a_caleb', responder['descripcion'])
        self.assertTrue(any('que_siga_el_asistente=true' in e for e in responder['ejemplos']))
        self.assertTrue(especificaciones['preguntas_sin_respuesta']['texto_externo'])
        self.assertTrue(especificaciones['preguntas_sin_respuesta']['privado'])
        de_la_vendedora = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertEqual(set(HERRAMIENTAS) & de_la_vendedora, {'preguntas_sin_respuesta'})
        del_gerente = {h['name'] for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        self.assertLessEqual({*HERRAMIENTAS, 'responder_conversacion', 'ensenar_a_caleb'}, del_gerente)
        del_interno = {h['name'] for h in self.env['brian.herramientas'].with_user(self.interno).catalogo()}
        self.assertFalse(set(HERRAMIENTAS) & del_interno)

    def test_la_auditoria_de_la_lista_no_guarda_lo_que_escribio_la_clienta(self):
        self.no_supo('¿Zzsecreto de la clienta?')
        self.ok(self.brian('preguntas_sin_respuesta'))
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'preguntas_sin_respuesta')],
                                                        order='id desc', limit=1)
        self.assertNotIn('Zzsecreto', accion.resultado)

    def test_la_pantalla_y_los_ajustes(self):
        lista = self.env['dcasa.pregunta_pendiente'].get_view(view_type='list')['arch']
        self.assertIn('name="tipo"', lista)
        busqueda = self.env['dcasa.pregunta_pendiente'].get_view(view_type='search')['arch']
        for filtro in ('tipo_sin_respuesta', 'tipo_pase', 'tipo_correccion', 'agrupar_tipo'):
            self.assertIn(filtro, busqueda)
        ajustes = self.env['dcasa.juan.ajustes'].get_view(view_type='form')['arch']
        for campo in ('preguntas_aviso_al_momento', 'preguntas_resumen_diario', 'preguntas_resumen_hora',
                      'preguntas_resumen_en'):
            self.assertIn(campo, ajustes)
        self.assertTrue(self.ajustes.preguntas_aviso_al_momento and self.ajustes.preguntas_resumen_diario,
                        'vienen encendidos')
        self.assertIn('al abrir', self.ajustes._fields['preguntas_resumen_hora'].help, 'el de fábrica, explicado')
        cron = self.env.ref('dcasa_conversaciones.ir_cron_resumen_preguntas')
        self.assertEqual(cron.code, 'model._cron_resumen_diario()')
