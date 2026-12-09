"""Telegram con botones (Lote B, el dueño, 2026-12-09): el menú fijo de abajo del chat (``telegram_menu.py``).

Lo que importa: que cada botón conteste sin pasar por la IA y como la persona (los botones de pago solo a quien cobra),
que «Pago correcto» desde el menú sea el mismo de siempre (y el mensaje quede anotado en el aviso), que lo escrito a
mano siga yendo a Brian y que el menú le llegue solo una vez a cada chat. Datos inventados.
"""
import os
from datetime import timedelta
from itertools import count
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged

from ..models.conversacion import PIE_DE_AVISO
from ..models.telegram_menu import BOTONES, CLAVE_COMANDOS, MENU_VERSION
from .test_pago_validacion import PagoCase

_updates = count(9100)
ETIQUETA = dict(BOTONES)


@tagged('post_install', '-at_install')
class TestTelegramMenu(PagoCase):

    def setUp(self):
        super().setUp()
        self.enlace_gerencia = self.Enlace.create({'user_id': self.gerencia.id, 'chat_id': '5551003'})

    def escribir(self, texto, chat_id='5551001', **extra):
        """Un mensaje de texto de un chat vinculado (un toque en un botón del menú es eso: su texto)."""
        self.enviar.reset_mock()
        self.Enlace._procesar_update({'update_id': next(_updates), 'message': {
            'message_id': next(_updates), 'chat': {'id': int(chat_id), 'type': 'private'},
            'from': {'id': int(chat_id)}, 'text': texto, **extra}})
        return [c for c in self.enviar.call_args_list if str(c.args[0]) == chat_id]

    # -- reconocer el botón -------------------------------------------------------------------------------------

    def test_que_mensaje_es_un_boton(self):
        clave = self.Enlace._clave_del_menu
        self.assertEqual(clave('💰 Pagos por revisar', {}), 'pagos')
        self.assertEqual(clave('pagos por revisar', {}), 'pagos', 'sin el emoji también')
        self.assertEqual(clave('/despachar@BrianBot', {}), 'despachar')
        self.assertEqual(clave('Menú', {}), 'menu')
        self.assertIsNone(clave('¿cómo van las ventas de hoy?', {}), 'lo escrito a mano va a Brian')
        self.assertIsNone(clave('💰 Pagos por revisar', {'reply_to_message': {'text': 'x'}}),
                          'responder a un aviso es escribirle a la clienta, no un botón')
        self.assertIsNone(clave('/nuevo', {}), '/nuevo lo atiende Brian')

    def test_lo_escrito_a_mano_sigue_yendo_a_brian(self):
        with patch.object(type(self.Enlace), '_menu') as menu, \
                patch.object(type(self.Enlace), '_responder', return_value=True), \
                patch.object(type(self.env['brian.conversacion']), 'enviar', return_value={'ok': True}) as brian:
            self.escribir('¿Cuántos pañales M quedan?')
        menu.assert_not_called()
        brian.assert_called_once()

    # -- el menú ------------------------------------------------------------------------------------------------

    def test_menu_y_ayuda_dejan_el_teclado_abajo(self):
        (llamada,) = self.escribir('/menu')
        teclado = llamada.kwargs['teclado']
        self.assertEqual([b['text'] for fila in teclado for b in fila], [e for _c, e in BOTONES])
        self.assertEqual(self.enlace_caja.menu_version, MENU_VERSION)
        (ayuda,) = self.escribir(ETIQUETA['ayuda'])
        self.assertIn('Pagos por revisar', ayuda.args[1])
        self.assertIn('Que siga', ayuda.args[1])
        self.assertTrue(ayuda.kwargs['teclado'])
        # /ayuda (de Brian) también lo deja.
        (de_brian,) = self.escribir('/ayuda')
        self.assertTrue(de_brian.kwargs['teclado'])
        self.assertIn('Pagos por revisar', de_brian.args[1])

    def test_el_menu_le_llega_solo_una_vez_a_cada_chat(self):
        self.assertEqual(self.Enlace._menu_repartir(), 0, 'sin el token del bot no hace nada')
        with patch.dict(os.environ, {'TELEGRAM_BOT_TOKEN': '123:TOKEN-PRUEBA'}):
            self.enviar.reset_mock()
            self.assertGreaterEqual(self.Enlace._menu_repartir(), 3)
            chats = {str(c.args[0]) for c in self.enviar.call_args_list if c.kwargs.get('teclado')}
            self.assertLessEqual({'5551001', '5551002', '5551003'}, chats)
            comandos = [c for c in self.api.call_args_list if c.args[0] == 'setMyCommands']
            self.assertEqual(len(comandos), 1)
            self.assertIn({'command': 'pagos', 'description': 'Pagos por revisar'}, comandos[0].args[1]['commands'])
            self.assertEqual(self.env['ir.config_parameter'].sudo().get_param(CLAVE_COMANDOS), str(MENU_VERSION))
            self.enviar.reset_mock()
            self.assertEqual(self.Enlace._menu_repartir(), 0, 'una vez por versión')
            self.assertFalse(self.enviar.called)

    def test_vincularse_deja_el_menu(self):
        codigo = self.Enlace.with_user(self.gerencia).generar_codigo()
        self.enlace_gerencia.unlink()
        (llamada,) = self.escribir(f'/vincular {codigo}', chat_id='5551009')
        self.assertIn('quedó vinculado', llamada.args[1])
        self.assertTrue(llamada.kwargs['teclado'])
        self.assertEqual(self.Enlace.search([('chat_id', '=', '5551009')]).menu_version, MENU_VERSION)

    # -- 💰 Pagos por revisar -------------------------------------------------------------------------------------

    def test_pagos_por_revisar_con_los_botones_y_pago_correcto_desde_ahi(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        antes = len(validacion._salidas())
        encabezado, pago = self.escribir(ETIQUETA['pagos'])
        self.assertIn('Pagos por revisar: 1', encabezado.args[1])
        self.assertIn(f'{orden.name}: se facturan $901.00 (con el envío de $45.00).', pago.args[1])
        self.assertIn(PIE_DE_AVISO % self.conv.id, pago.args[1], 'responder al mensaje le escribe a la clienta')
        self.assertEqual(pago.kwargs['botones'], validacion._botones())
        salidas = validacion._salidas()
        self.assertEqual(len(salidas), antes + 1, 'el mensaje del menú queda como una salida más del aviso')
        # «✅ Pago correcto» en ese mensaje: lo mismo de siempre, y contesta editándolo.
        self.enviar.reset_mock()
        self.Enlace._procesar_update(self.pulsar(f'juan:p:{validacion.id}', message_id=salidas[-1]['id'],
                                                 teclado=salidas[-1]['botones']))
        self.assertEqual((validacion.estado, validacion.origen), ('pagado', 'telegram'))
        self.assertEqual(len(self.facturas(orden)), 1)
        (_vacio,) = self.escribir(ETIQUETA['pagos'])
        self.assertIn('No hay pagos por revisar', _vacio.args[1])

    def test_la_vendedora_ve_los_pagos_sin_botones(self):
        self.cotizacion()
        self.traspaso()
        encabezado, pago = self.escribir(ETIQUETA['pagos'], chat_id='5551002')
        self.assertIn('no le salen los botones', encabezado.args[1])
        self.assertIsNone(pago.kwargs['botones'])

    # -- 💬 Clientas esperando ------------------------------------------------------------------------------------

    def test_clientas_esperando_con_atender_y_que_siga(self):
        self.conv.sudo().write({'estado': 'humano', 'ultimo_mensaje_autor': 'cliente',
                                'ultimo_mensaje_cliente': fields.Datetime.now() - timedelta(minutes=20)})
        encabezado, clienta = self.escribir(ETIQUETA['clientas'], chat_id='5551002')
        self.assertIn('Clientas esperando: 1', encabezado.args[1])
        self.assertIn('20 minutos', clienta.args[1])
        self.assertIn(PIE_DE_AVISO % self.conv.id, clienta.args[1])
        (fila,) = clienta.kwargs['botones']
        self.assertEqual([b['callback_data'] for b in fila], [f'juan:t:{self.conv.id}', f'juan:d:{self.conv.id}'])
        self.assertTrue(fila[1]['text'].startswith('Que siga '))
        # Ya contestada (la vendedora escribió último), no sale.
        self.conv.sudo().ultimo_mensaje_autor = 'vendedora'
        (ninguna,) = self.escribir(ETIQUETA['clientas'], chat_id='5551002')
        self.assertIn('Ninguna clienta está esperando', ninguna.args[1])

    # -- 📦 📊 📋 -------------------------------------------------------------------------------------------------

    def test_ventas_pendientes_y_despachar_contestan_como_la_persona(self):
        (ventas,) = self.escribir(ETIQUETA['ventas'], chat_id='5551003')
        self.assertTrue(ventas.args[1].startswith('📊 Ventas de hoy'))
        (pendientes,) = self.escribir(ETIQUETA['pendientes'], chat_id='5551003')
        self.assertTrue(pendientes.args[1].startswith('📋 Pendientes de hoy'))
        self.assertIn('Pagos por revisar: 0', pendientes.args[1])
        (despachar,) = self.escribir(ETIQUETA['despachar'], chat_id='5551003')
        self.assertTrue(despachar.args[1].startswith(('📦 Por despachar', '✅ No hay entregas')), despachar.args[1])
        acciones = self.env['brian.accion'].sudo().search([('create_uid', '=', self.gerencia.id),
                                                           ('canal', '=', 'telegram')])
        self.assertLessEqual({'reporte_del_dia', 'pendientes_de_hoy', 'entregas_por_despachar'},
                             set(acciones.mapped('herramienta')), 'por las herramientas de Brian, con su registro')

    def test_un_boton_que_falla_no_tumba_el_chat(self):
        with patch.object(type(self.Enlace), '_menu_ventas', side_effect=RuntimeError('se cayó')), \
                self.assertLogs('odoo.addons.dcasa_conversaciones.models.telegram_menu', level='ERROR') as registro:
            (llamada,) = self.escribir(ETIQUETA['ventas'], chat_id='5551003')
        self.assertIn('falló el botón «ventas»', registro.output[0], 'queda en el registro para revisarlo')
        self.assertIn('No pude traer eso ahora', llamada.args[1])
