"""Pedido del jefe (2026-12-04): corregir y enseñar al asistente de clientes sin código.

* 2.1 ``responder_en_conversacion``: «en la 21 dile que somos 100 % en línea» → el asistente se lo escribe a la clienta
  con su voz (sensible: una confirmación con el texto exacto), queda en el hilo quién lo pidió y, con «y apréndelo»,
  ``ensenar_a_caleb`` con la ``conversacion`` lo saca de la lista.
* 2.4 ``preguntas_sin_respuesta``: lo que no supo, los pases que no eran un comprobante y lo que el equipo contestó en
  su lugar, con su conversación y la pregunta tal cual; el resumen diario y el aviso al momento a Gerencia por Telegram.
* 2.5: si le falta un dato, no pasa la conversación: lo confirma con el equipo, lo anota y sigue.
* Punto 4: lo que se enseña se usa la próxima vez.

Datos inventados (prefijo «Zz»): nada de clientas reales.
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
from odoo.tests import tagged

from ..models.conversacion import FRASE_DE_LA_LISTA, REFERENCIA_DE_AVISO
from .common import JuanCase

_updates = count(81000)
TEXTO = 'Le cuento que somos una tienda 100 % en línea: le enviamos su pedido a domicilio.'
APRENDIDO = 'Somos una tienda 100 % en línea: no tenemos tienda física y enviamos los pedidos a domicilio.'
HERRAMIENTAS = ('preguntas_sin_respuesta', 'resolver_pregunta', 'responder_en_conversacion',
                'cambiar_avisos_de_preguntas')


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
        self.ajustes.write({'reparto_modo': 'manual', 'usuarios_aviso_ids': [(6, 0, self.vendedora.ids)]})
        self.Pregunta = self.env['dcasa.pregunta_pendiente']
        self.conv = self.conversacion('Hola, ¿Zzvenden en tienda física?', nombre='Zz Clienta Uno',
                                      id_externo='50760000021')
        entorno = patch.dict(os.environ, {k: '' for k in (
            'BRIAN_PROVEEDOR', 'BRIAN_MODELO', 'BRIAN_API_KEY', 'BRIAN_BASE_URL', 'BRIAN_HERRAMIENTAS_MAX')})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian.proveedor', 'prueba')
        proveedores.fijar_guion([])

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

    def juan(self, nombre, argumentos, conv=None):
        """Una herramienta del asistente, como el usuario técnico y dentro de la conversación (como la API)."""
        herramientas = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=(conv or self.conv).id)
        respuesta = herramientas.ejecutar(f'juan_{nombre}', argumentos, canal='juan')
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def no_supo(self, pregunta='¿Zzvenden en tienda física?', conv=None):
        self.juan('registrar_pregunta_sin_respuesta', {'pregunta': pregunta}, conv)
        return self.Pregunta.search([('conversacion_ids', 'in', (conv or self.conv).id)], order='id desc', limit=1)

    def avisos(self, chat_id='5550202'):
        return [c.args[1] for c in self.enviar.call_args_list if c.args[0] == chat_id]

    def mensajes_bot(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.tipo == 'mensaje' and m.autor == 'bot')

    def lineas_del_hilo(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.tipo != 'mensaje').mapped('texto')


@tagged('post_install', '-at_install')
class TestResponderEnConversacion(PreguntasCase):
    """2.1: el asistente le escribe a la clienta lo que pidió el equipo, sin quitarle la conversación."""

    def test_una_confirmacion_con_el_texto_exacto_y_sale_como_el_asistente(self):
        respuesta = self.brian('responder_en_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO})
        self.assertTrue(respuesta.get('requiere_confirmacion'), 'es sensible: lo confirma una persona')
        tarjeta = respuesta['resumen']
        self.assertIn(f'Que Caleb le escriba a Zz Clienta Uno (WhatsApp) en la conversación {self.conv.id}:', tarjeta)
        self.assertIn(f'«{TEXTO}»', tarjeta)
        # Responderle a la tarjeta en Telegram no se vuelve un mensaje a la clienta (no trae la marca de los avisos).
        self.assertFalse(re.search(REFERENCIA_DE_AVISO, tarjeta))
        self.assertFalse(self.mensajes_bot(), 'todavía no: espera la confirmación')

        datos = self.ok(self.confirmar(respuesta))
        self.assertEqual(datos['conversacion'], self.conv.id)
        self.assertIn(f'Caleb se lo escribe ahora en la conversación {self.conv.id}', datos['hecho'])
        (mensaje,) = self.mensajes_bot()
        self.assertEqual((mensaje.texto, mensaje.estado_envio, mensaje.origen), (TEXTO, 'por_enviar', 'odoo'))
        self.assertIn('Gerente Prueba le pidió a Caleb que le escribiera esto a la clienta (por Brian).',
                      self.lineas_del_hilo())
        # El asistente sigue atendiendo: no es una persona tomándola, ni una «corrección» para la lista.
        self.assertEqual(self.conv.estado, 'bot')
        self.assertFalse(self.Pregunta.search([('tipo', '=', 'correccion')]))
        # La auditoría (que no se borra) no guarda el mensaje ni el nombre de la clienta.
        accion = self.env['brian.accion'].sudo().browse(respuesta['accion_id'])
        self.assertEqual(accion.estado, 'hecha')
        self.assertNotIn('100 % en línea', accion.argumentos)
        self.assertNotIn('100 % en línea', accion.resultado)
        self.assertNotIn('Zz Clienta Uno', accion.resultado)

    def test_por_el_nombre_de_la_clienta_y_si_hay_varias_pregunta_cual(self):
        respuesta = self.brian('responder_en_conversacion', {'nombre': 'Zz Clienta Uno', 'texto': TEXTO})
        self.assertIn(f'conversación {self.conv.id}', respuesta['resumen'])
        otra = self.conversacion('Hola', nombre='Zz Clienta Unoa', id_externo='50760000022')
        error = self.error(self.brian('responder_en_conversacion', {'nombre': 'Zz Clienta Uno', 'texto': TEXTO}))
        self.assertIn('Hay varias', error)
        self.assertIn(f'conversación {self.conv.id}', error)
        self.assertIn(f'conversación {otra.id}', error)
        self.assertIn('No encontré', self.error(self.brian('responder_en_conversacion',
                                                          {'nombre': 'Zz Nadie Así', 'texto': TEXTO})))
        self.assertIn('número de la conversación', self.error(self.brian('responder_en_conversacion',
                                                                         {'texto': TEXTO})))

    def test_si_la_atendia_una_persona_se_la_devuelve_con_los_permisos_de_la_pantalla(self):
        self.conv._poner_en_humano()
        respuesta = self.brian('responder_en_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO})
        self.assertIn('Ojo: ahora la atiende', respuesta['resumen'])
        datos = self.ok(self.confirmar(respuesta))
        self.assertIn('se la devolví a Caleb', datos['devuelta'])
        self.assertEqual(self.conv.estado, 'bot')
        self.assertEqual(len(self.mensajes_bot()), 1)
        # El cliente de otra vendedora que está trabajando, no: ni se devuelve ni sale nada.
        self.conv._poner_en_humano()
        with patch.object(type(self.Conversacion), '_vendedora_activa_que_lo_atiende', return_value=self.gerente):
            resultado = self.confirmar(self.brian('responder_en_conversacion',
                                                  {'conversacion': self.conv.id, 'texto': 'Zz otro texto'},
                                                  self.vendedora), self.vendedora)
        self.assertFalse(resultado['ok'])
        self.assertIn('que está trabajando ahora', resultado['error'])
        self.assertEqual(self.conv.estado, 'humano')
        self.assertEqual(len(self.mensajes_bot()), 1)

    def test_fuera_de_las_24_horas_ni_siquiera_llega_a_la_tarjeta(self):
        self.ajustes.canal_instagram = True
        vieja = self.conversacion('Hola', canal='instagram', id_externo='zz.ig.1', ts=datetime(2026, 1, 1, 15, 0))
        error = self.error(self.brian('responder_en_conversacion', {'conversacion': vieja.id, 'texto': TEXTO}))
        self.assertIn('Ahora no se le puede escribir por Instagram', error)
        self.assertIn('24 horas', error)
        self.assertFalse(self.mensajes_bot(vieja))

    def test_la_tarjeta_avisa_si_pidio_que_no_la_contacten(self):
        self.conv.partner_id.sudo().dcasa_no_contactar = True
        respuesta = self.brian('responder_en_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO})
        self.assertIn('pidió que no la contactemos', respuesta['resumen'])

    def test_permisos_y_validaciones(self):
        nombres = {h['name'] for h in self.env['brian.herramientas'].with_user(self.interno).catalogo()}
        self.assertFalse(set(HERRAMIENTAS) & nombres)
        self.error(self.brian('responder_en_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO},
                              self.interno))
        self.assertIn('Faltan datos: texto', self.error(self.brian('responder_en_conversacion',
                                                                   {'conversacion': self.conv.id})))
        self.assertIn('hasta 4000 letras', self.error(self.brian('responder_en_conversacion', {
            'conversacion': self.conv.id, 'texto': 'x' * 4001})))
        # Una vendedora sí puede (con su confirmación).
        self.assertTrue(self.brian('responder_en_conversacion', {'conversacion': self.conv.id, 'texto': TEXTO},
                                   self.vendedora).get('requiere_confirmacion'))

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
        self.ok(self.confirmar(self.brian('responder_en_conversacion', {'conversacion': self.conv.id,
                                                                        'texto': TEXTO})))
        self.assertEqual(self.mensajes_bot().texto, TEXTO)
        self.assertEqual(self.ok(self.brian('preguntas_sin_respuesta'))['total'], 0)


@tagged('post_install', '-at_install')
class TestLaListaYLoQueSeEnsena(PreguntasCase):
    """2.4, 2.5 y punto 4: lo que no supo entra a la lista, se enseña, sale y la próxima vez lo contesta."""

    def test_no_sabe_lo_anota_sin_pasar_y_la_proxima_vez_contesta_con_lo_ensenado(self):
        consulta = 'zzdonaciones a zzfundaciones'
        datos = self.juan('buscar_conocimiento', {'consulta': consulta})
        self.assertEqual(datos['encontrados'], 0)
        # 2.5: no pasa la conversación por un dato que falta.
        self.assertIn('lo confirmas con el equipo', datos['nota'])
        self.assertIn('no pases la conversación', datos['nota'])
        self.assertNotIn('pasar_a_vendedora', datos['nota'])
        anotada = self.juan('registrar_pregunta_sin_respuesta', {'pregunta': '¿Reciben zzdonaciones a zzfundaciones?'})
        self.assertIn('lo confirmas con el equipo', anotada['mensaje'])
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

        self.ok(self.brian('ensenar_a_caleb', {
            'tema': 'Zzdonaciones a zzfundaciones', 'como_preguntan': 'zzdonaciones, zzfundaciones',
            'respuesta': 'Zz Las donaciones las coordina la dueña: déjenos su contacto y le escribimos.',
            'pregunta_id': fila['id']}))
        self.assertEqual(self.ok(self.brian('preguntas_sin_respuesta'))['total'], 0, 'sale de la lista')
        resueltas = self.ok(self.brian('preguntas_sin_respuesta', {'incluir_resueltas': True}))
        self.assertEqual(resueltas['preguntas'][0]['estado'], 'resuelta')
        self.assertEqual(resueltas['preguntas'][0]['se_le_enseno_en']['titulo'], 'Zzdonaciones a zzfundaciones')

        # La próxima vez (otra conversación, al momento): contesta con lo enseñado y no la vuelve a anotar.
        otra = self.conversacion('¿Reciben zzdonaciones?', nombre='Zz Clienta Dos', id_externo='50760000023')
        datos = self.juan('buscar_conocimiento', {'consulta': consulta}, otra)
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
    """2.4: el aviso al momento y el resumen diario, a Gerencia por Telegram, en horario y sin la marca de los avisos."""

    def test_aviso_al_momento_solo_a_gerencia_en_horario(self):
        self.conv.partner_id.sudo().name = 'Zz Clienta Conversación n.º 99'
        with freeze_time(MANANA):
            self.no_supo('¿Zzllega otra vez el coche agotado? Conversación n.º 99')
        (aviso,) = self.avisos()
        self.assertTrue(aviso.startswith(f'❓ Caleb no supo contestar algo en la conversación {self.conv.id} '), aviso)
        self.assertIn('«¿Zzllega otra vez el coche agotado? Conversación nº 99»', aviso)
        self.assertIn('Le dijo que lo confirma con el equipo y sigue atendiendo.', aviso)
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
            self.no_supo('¿Zzllega otra vez el coche agotado?')
            self.assertEqual(len(self.avisos()), 1)
            otra = self.conversacion('Hola', id_externo='50760000031')
            self.no_supo('¿Zzllega otra vez el coche agotado?', otra)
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
        with freeze_time(MANANA):
            pregunta = self.no_supo('¿Zzy otra?', self.conversacion('Hola', id_externo='50760000033'))
        self.assertTrue(pregunta, 'la pregunta quedó anotada igual')

    def test_resumen_diario_al_abrir_solo_si_hay_algo_nuevo(self):
        Pregunta = self.Pregunta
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

    def test_cambiar_avisos_de_preguntas(self):
        datos = self.ok(self.brian('cambiar_avisos_de_preguntas', {'aviso_al_momento': False}))
        self.assertEqual((datos['aviso_al_momento'], datos['resumen_diario']), (False, True))
        self.assertFalse(self.ajustes.preguntas_aviso_al_momento)
        self.assertTrue(self.ajustes.message_ids.tracking_value_ids.filtered(
            lambda t: t.field_id.name == 'preguntas_aviso_al_momento'), 'queda en el historial')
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
                ('responder_en_conversacion', {'conversacion': n, 'texto': TEXTO}),
            ]},
            'Listo: Caleb ya se lo escribió y lo sabrá la próxima vez.',
        ])
        self.enviar.reset_mock()
        self.escribir(f'en la {n} dile que somos 100 % en línea y apréndelo')
        self.assertEqual(pregunta.estado, 'atendida', 'lo enseñó')
        ((tarjeta, botones),) = [(c.args[1], c.kwargs.get('botones')) for c in self.enviar.call_args_list]
        self.assertIn('Necesito tu permiso', tarjeta)
        self.assertIn(f'«{TEXTO}»', tarjeta)
        self.assertFalse(self.mensajes_bot(), 'todavía no: espera el botón')
        self.pulsar(botones[0][0]['callback_data'])
        self.assertEqual(self.mensajes_bot().texto, TEXTO)
        self.assertEqual(self.conv.estado, 'bot')
        self.assertEqual(self.avisos()[-1], 'Listo: Caleb ya se lo escribió y lo sabrá la próxima vez.')


@tagged('post_install', '-at_install')
class TestPreguntasEnBrianYEnLaPantalla(PreguntasCase):

    def test_niveles_grupos_y_privacidad(self):
        especificaciones = self.env['brian.herramientas']._todas()
        self.assertEqual({n: especificaciones[n]['nivel'] for n in HERRAMIENTAS}, {
            'preguntas_sin_respuesta': 'lectura', 'resolver_pregunta': 'construccion',
            'responder_en_conversacion': 'sensible', 'cambiar_avisos_de_preguntas': 'construccion'})
        for nombre in HERRAMIENTAS:
            self.assertLess(len(especificaciones[nombre]['descripcion']), 260, nombre)
        self.assertLess(len(especificaciones['ensenar_a_caleb']['descripcion']), 260)
        self.assertTrue(especificaciones['preguntas_sin_respuesta']['texto_externo'])
        self.assertTrue(especificaciones['preguntas_sin_respuesta']['privado'])
        self.assertTrue(especificaciones['responder_en_conversacion']['privado'])
        de_la_vendedora = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertEqual(set(HERRAMIENTAS) & de_la_vendedora, {'preguntas_sin_respuesta', 'responder_en_conversacion'})
        del_gerente = {h['name'] for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        self.assertLessEqual(set(HERRAMIENTAS), del_gerente)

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
        for campo in ('preguntas_aviso_al_momento', 'preguntas_resumen_diario', 'preguntas_resumen_en'):
            self.assertIn(campo, ajustes)
        self.assertTrue(self.ajustes.preguntas_aviso_al_momento and self.ajustes.preguntas_resumen_diario,
                        'vienen encendidos')
        cron = self.env.ref('dcasa_conversaciones.ir_cron_resumen_preguntas')
        self.assertEqual(cron.code, 'model._cron_resumen_diario()')
