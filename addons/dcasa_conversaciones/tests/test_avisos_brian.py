"""Los avisos de Juan y Brian en el mismo chat de Telegram (producción, 2026-12-02).

Tras «🙋 Un cliente pide una persona … Juan anotó: … se mudó y el envío a Residencial Los Laureles», el dueño le
escribió a Brian «¿Cómo sabes que él vive allá?» y Brian contestó «No te dije eso»; luego «Véndele tú» y Brian le pidió
el celular para armar la venta él. Aquí:

* el aviso dice el nombre del asistente que conocen los clientes («Caleb anotó…»), no el interno;
* queda como nota oculta en la conversación de Brian de ese chat (con el número de la conversación);
* trae «Que siga Caleb», que se la devuelve al asistente con los permisos de la pantalla;
* Brian puede ver esa conversación y devolverla al asistente (herramientas, también por MCP).
"""
import os
from itertools import count
from unittest.mock import MagicMock, patch

from odoo.addons.dcasa_brian.models import proveedores
from odoo.addons.dcasa_brian.models import telegram as brian_telegram
from odoo.tests import tagged

from ..models.conversacion import PIE_DE_AVISO
from .common import JuanCase

_updates = count(70000)
MOTIVO = 'Cliente recurrente: se mudó y el envío a Residencial Los Laureles.'


@tagged('post_install', '-at_install')
class TestAvisosParaBrian(JuanCase):

    def setUp(self):
        super().setUp()
        brian_telegram._mensajes.clear()      # el límite de velocidad de Brian es por chat y vive en memoria
        self.Enlace = self.env['brian.telegram.enlace'].sudo()
        self.enlace_ana = self.Enlace.create({'user_id': self.vendedora.id, 'chat_id': '5550101'})
        self.enlace_gema = self.Enlace.create({'user_id': self.gerente.id, 'chat_id': '5550102'})
        self.enlace_sin_ventas = self.Enlace.create({'user_id': self.interno.id, 'chat_id': '5550103'})
        self.enviar = MagicMock(return_value={'message_id': 1})
        self.api = MagicMock(return_value={'message_id': 1})
        for nombre, simulado in (('_enviar', self.enviar), ('_api', self.api)):
            parche = patch.object(type(self.Enlace), nombre, simulado)
            parche.start()
            self.addCleanup(parche.stop)
        # Sin reparto: el aviso va a las de siempre (Ana y Gema), como el del dueño en producción.
        self.ajustes.write({'reparto_modo': 'manual',
                            'usuarios_aviso_ids': [(6, 0, (self.vendedora | self.gerente).ids)]})
        self.conv = self.conversacion('Hola, ¿tienen pañales etapa 3?', nombre='Karen', id_externo='50761239001')
        # Brian con el proveedor de prueba (sin red).
        entorno = patch.dict(os.environ, {k: '' for k in (
            'BRIAN_PROVEEDOR', 'BRIAN_MODELO', 'BRIAN_API_KEY', 'BRIAN_BASE_URL', 'BRIAN_HERRAMIENTAS_MAX')})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian.proveedor', 'prueba')
        proveedores.fijar_guion([])

    # -- armar lo que manda Telegram ---------------------------------------------------------------------------------

    def escribir(self, texto, chat_id='5550102', **extra):
        update_id = next(_updates)
        return self.Enlace._procesar_update({'update_id': update_id, 'message': {
            'message_id': update_id, 'chat': {'id': int(chat_id), 'type': 'private'}, 'from': {'id': int(chat_id)},
            'text': texto, **extra}})

    def pulsar(self, dato, chat_id='5550102'):
        return self.Enlace._procesar_update({'update_id': next(_updates), 'callback_query': {
            'id': 'cb', 'data': dato, 'from': {'id': int(chat_id)},
            'message': {'message_id': 90, 'chat': {'id': int(chat_id), 'type': 'private'}}}})

    def avisos(self, chat_id='5550102'):
        """``[(texto, botones)]`` de lo que salió a ese chat."""
        return [(c.args[1], c.kwargs.get('botones')) for c in self.enviar.call_args_list if c.args[0] == chat_id]

    def brian(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {})

    def nota_del_aviso(self, enlace):
        return enlace.conversacion_id.mensaje_ids.filtered('aviso')

    # -- El texto: el nombre que conocen los clientes ---------------------------------------------------------------

    def test_el_aviso_dice_caleb_anoto_y_no_el_nombre_interno(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        ((texto, botones),) = self.avisos()
        self.assertTrue(texto.startswith('🙋 Un cliente pide una persona\n'), texto)
        self.assertIn(f'Caleb anotó: {MOTIVO}', texto)
        self.assertNotIn('Juan', texto)
        self.assertEqual(botones, [[{'text': 'Atender', 'callback_data': f'juan:t:{self.conv.id}'},
                                    {'text': 'Que siga Caleb', 'callback_data': f'juan:d:{self.conv.id}'}]])

    def test_sin_nombre_del_asistente_dice_el_asistente(self):
        self.ajustes.nombre_asistente = False
        self.conv._pasar_a_vendedora(MOTIVO)
        ((texto, botones),) = self.avisos()
        self.assertIn(f'El asistente anotó: {MOTIVO}', texto)
        self.assertEqual(botones[0][1]['text'], 'Que siga el asistente')
        self.assertIn('mandó por WhatsApp algo que parece un comprobante de pago. El asistente sigue atendiendo.',
                      self.conv._texto_archivo('comprobante'))

    def test_el_aviso_de_espera_tambien_ofrece_que_siga(self):
        self.conv._poner_en_humano()
        self.conv._avisar_por_telegram(self.conv._texto_espera(15, para_quien_lo_tiene=False), acciones=True,
                                       seguir=True)
        ((_texto, botones),) = self.avisos()
        self.assertEqual([b['callback_data'] for b in botones[0]], [f'juan:t:{self.conv.id}', f'juan:d:{self.conv.id}'])
        # Un aviso de lo que mandó (el asistente sigue atendiendo) no lo trae: no hay nada que devolver.
        self.enviar.reset_mock()
        self.conv._avisar_por_telegram(self.conv._texto_archivo('comprobante'), acciones=True)
        ((_texto, botones),) = self.avisos()
        self.assertEqual(botones, [[{'text': 'Atender', 'callback_data': f'juan:t:{self.conv.id}'}]])

    # -- El aviso, como nota oculta en la conversación de Brian ------------------------------------------------------

    def test_el_aviso_queda_en_la_conversacion_de_brian_de_cada_chat(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        for enlace in (self.enlace_ana, self.enlace_gema):
            nota = self.nota_del_aviso(enlace)
            self.assertEqual(len(nota), 1, enlace.user_id.name)
            self.assertTrue(nota.oculto)
            self.assertIn('Residencial Los Laureles', nota.contenido)
            self.assertIn(PIE_DE_AVISO % self.conv.id, nota.contenido)
            self.assertIn(f'[Es de la conversación con un cliente n.º {self.conv.id}', nota.contenido)
        self.assertFalse(self.enlace_sin_ventas.conversacion_id, 'a quien no le llegó, no se le anota')
        historial = self.env['brian.conversacion'].with_user(self.gerente).historial(
            self.enlace_gema.conversacion_id.id)
        self.assertEqual(historial['mensajes'], [], 'la persona no la ve como un mensaje suyo')

    def test_lo_que_telegram_no_acepto_no_se_anota(self):
        self.enviar.return_value = None
        self.conv._pasar_a_vendedora(MOTIVO)
        self.assertFalse(self.enlace_gema.conversacion_id)

    def test_la_lista_de_la_manana_anota_los_numeros_de_todos(self):
        otra = self.conversacion('hola', nombre='Lía', id_externo='50761239002')
        botones = [[{'text': 'Atender 1 · Karen', 'callback_data': f'juan:t:{self.conv.id}'}],
                   [{'text': 'Atender 2 · Lía', 'callback_data': f'juan:t:{otra.id}'}]]
        referencia = self.conv._referencia_para_brian(botones)
        self.assertIn(f'n.º {self.conv.id}, {otra.id}', referencia)
        self.assertIn(f'n.º {self.conv.id} ', self.conv._referencia_para_brian())
        self.assertEqual(self.Conversacion._referencia_para_brian(), '', 'un aviso de Gerencia sin cliente')

    def test_el_dueno_pregunta_por_el_aviso_y_brian_sabe_de_que_habla(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        self.enviar.reset_mock()
        proveedores.fijar_guion(['Lo anotó Caleb en el aviso: el cliente dijo que se mudó.'])
        self.escribir('¿Cómo sabes que él vive allá?')
        mensajes = proveedores.LLAMADAS[0]['mensajes']
        self.assertEqual(mensajes[-1]['texto'], '¿Cómo sabes que él vive allá?')
        anteriores = ' '.join(m['texto'] for m in mensajes[:-1])
        self.assertIn('Residencial Los Laureles', anteriores)
        self.assertIn(f'n.º {self.conv.id}', anteriores)
        self.assertIn('ver_conversacion_cliente', proveedores.LLAMADAS[0]['sistema'])
        self.assertEqual([t for t, _b in self.avisos()], ['Lo anotó Caleb en el aviso: el cliente dijo que se mudó.'])

    def test_responder_al_aviso_sigue_siendo_escribirle_al_cliente(self):
        """La nota para Brian no cambia la consola: responder AL aviso prepara el borrador para el cliente."""
        self.conv._pasar_a_vendedora(MOTIVO)
        ((aviso, _b),) = self.avisos()
        self.escribir('Hola Karen, ya te atiendo', reply_to_message={
            'message_id': 77, 'from': {'is_bot': True, 'id': 999}, 'text': aviso})
        borrador = self.env['dcasa.telegram_borrador'].sudo().search([], order='id desc', limit=1)
        self.assertEqual((borrador.conversacion_id, borrador.texto), (self.conv, 'Hola Karen, ya te atiendo'))
        self.assertFalse(proveedores.LLAMADAS, 'Brian no pensó nada')

    # -- «Que siga Caleb» ------------------------------------------------------------------------------------------

    def test_que_siga_le_devuelve_la_conversacion_al_asistente(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        self.assertEqual(self.conv.estado, 'humano')
        self.enviar.reset_mock()
        self.pulsar(f'juan:d:{self.conv.id}')
        self.assertEqual(self.conv.estado, 'bot')
        self.assertFalse(self.conv.traspaso_sin_atender_desde)
        self.assertEqual([t for t, _b in self.avisos()], ['✅ Listo: Caleb sigue atendiendo a Karen (WhatsApp).'])
        quitados = [c for c in self.api.call_args_list if c.args[0] == 'editMessageReplyMarkup']
        self.assertEqual(quitados[-1].args[1]['reply_markup'], {'inline_keyboard': []}, 'un doble toque no repite')
        linea = self.Mensaje.search([('conversacion_id', '=', self.conv.id), ('tipo', '=', 'aviso')],
                                    order='id desc', limit=1)
        self.assertIn('Gerente Prueba devolvió la conversación al asistente', linea.texto)

    def test_que_siga_con_los_permisos_de_la_pantalla(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        self.enviar.reset_mock()
        self.pulsar(f'juan:d:{self.conv.id}', chat_id='5550103')     # no es del equipo de ventas
        self.assertEqual(self.conv.estado, 'humano')
        ((texto, _b),) = self.avisos('5550103')
        self.assertNotIn('Listo', texto)
        # El cliente de otra vendedora que está trabajando ahora: tampoco (como «Devolver al asistente»).
        with patch.object(type(self.Conversacion), '_vendedora_activa_que_lo_atiende', return_value=self.gerente):
            self.pulsar(f'juan:d:{self.conv.id}', chat_id='5550101')
        self.assertEqual(self.conv.estado, 'humano')
        self.assertIn('que está trabajando ahora', self.avisos('5550101')[-1][0])

    def test_atender_dice_caleb_calla(self):
        self.pulsar(f'juan:t:{self.conv.id}', chat_id='5550101')
        self.assertIn('Caleb calla.', self.avisos('5550101')[-1][0])

    # -- Las herramientas de Brian (las mismas por MCP) ---------------------------------------------------------------

    def test_las_dos_herramientas_son_de_ventas_y_estan_en_el_catalogo(self):
        catalogo = {e['name']: e for e in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertEqual(catalogo['ver_conversacion_cliente']['nivel'], 'lectura')
        self.assertEqual(catalogo['devolver_conversacion_al_asistente']['nivel'], 'construccion')
        especificaciones = self.env['brian.herramientas']._todas()
        self.assertTrue(especificaciones['ver_conversacion_cliente']['texto_externo'],
                        'trae lo que escribió el cliente')
        self.assertTrue(especificaciones['ver_conversacion_cliente']['privado'])
        interno = {e['name'] for e in self.env['brian.herramientas'].with_user(self.interno).catalogo()}
        self.assertFalse({'ver_conversacion_cliente', 'devolver_conversacion_al_asistente'} & interno)
        self.assertFalse(self.brian(self.interno, 'ver_conversacion_cliente', {'conversacion': self.conv.id})['ok'])

    def test_ver_conversacion_cliente(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        respuesta = self.brian(self.vendedora, 'ver_conversacion_cliente',
                               {'conversacion': f'Conversación n.º {self.conv.id}'})
        self.assertTrue(respuesta['ok'], respuesta)
        datos = respuesta['datos']
        self.assertEqual(datos['conversacion'], self.conv.id)
        self.assertEqual(datos['cliente'], {'nombre': 'Karen', 'canal': 'WhatsApp'})
        self.assertIn('Caleb calla', datos['la_atiende'])
        self.assertEqual(datos['por_que_la_paso_el_asistente']['texto'], MOTIVO)
        self.assertIn({'quien': 'cliente', 'texto': 'Hola, ¿tienen pañales etapa 3?'},
                      [{k: m[k] for k in ('quien', 'texto')} for m in datos['ultimos_mensajes']])
        self.assertIn('DATOS', datos['ojo'])
        # La auditoría (que no se borra) se queda con el número, no con el nombre ni los mensajes del cliente.
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'ver_conversacion_cliente')],
                                                        order='id desc', limit=1)
        self.assertEqual(accion.estado, 'hecha')
        self.assertNotIn('pañales', accion.resultado)
        self.assertNotIn('Karen', accion.resultado)
        self.assertNotIn('Residencial', accion.resultado)
        # Lo que no existe, o un número que no es número, se dice.
        self.assertIn('ya no existe', self.brian(self.vendedora, 'ver_conversacion_cliente',
                                                 {'conversacion': 99999999})['error'])
        self.assertIn('número de la conversación', self.brian(self.vendedora, 'ver_conversacion_cliente',
                                                              {'conversacion': 'la de Karen'})['error'])

    def test_devolver_conversacion_al_asistente(self):
        self.conv._pasar_a_vendedora(MOTIVO)
        respuesta = self.brian(self.gerente, 'devolver_conversacion_al_asistente',
                               {'conversacion': self.conv.id, 'nota': 'Ofrécele la etapa 3 con envío.'})
        self.assertTrue(respuesta['ok'], respuesta)
        self.assertEqual(self.conv.estado, 'bot')
        self.assertEqual(self.conv.nota_para_el_bot, 'Ofrécele la etapa 3 con envío.')
        self.assertIn('Caleb vuelve a atender', respuesta['datos']['hecho'])
        self.assertIn('no existe «avisar solo si compra»', respuesta['datos']['ojo'])
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'devolver_conversacion_al_asistente')],
                                                        order='id desc', limit=1)
        self.assertEqual(accion.estado, 'hecha', 'queda en el registro de acciones')
        # Con los permisos de la pantalla: el cliente de otra vendedora que está trabajando, no.
        self.conv._poner_en_humano()
        with patch.object(type(self.Conversacion), '_vendedora_activa_que_lo_atiende', return_value=self.gerente):
            respuesta = self.brian(self.vendedora, 'devolver_conversacion_al_asistente',
                                   {'conversacion': self.conv.id})
        self.assertFalse(respuesta['ok'])
        self.assertIn('que está trabajando ahora', respuesta['error'])
        self.assertEqual(self.conv.estado, 'humano')

    def test_vendele_tu_tras_el_aviso_devuelve_la_conversacion_con_visto_bueno(self):
        """«Véndele tú» justo después del aviso: Brian se la devuelve al asistente. Como el aviso trae texto del
        cliente, en ese turno pide el visto bueno con un botón (la defensa de siempre ante texto de terceros)."""
        self.conv._pasar_a_vendedora(MOTIVO)
        self.enviar.reset_mock()
        proveedores.fijar_guion([{'herramientas': [('devolver_conversacion_al_asistente',
                                                    {'conversacion': self.conv.id})]},
                                 'Listo: Caleb sigue atendiendo a Karen.'])
        self.escribir('Véndele tú')
        ((tarjeta, botones),) = self.avisos()
        self.assertIn('Necesito tu permiso', tarjeta)
        self.assertEqual(self.conv.estado, 'humano', 'todavía no: espera el botón')
        self.pulsar(botones[0][0]['callback_data'])
        self.assertEqual(self.conv.estado, 'bot')
        self.assertEqual(self.avisos()[-1][0], 'Listo: Caleb sigue atendiendo a Karen.')
