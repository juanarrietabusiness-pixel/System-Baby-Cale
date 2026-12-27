"""«Facturar en un toque» (pedido del jefe, 2026-12-04, puntos 1.2 a 1.7 y 3.9, con los cambios del dueño del
2026-12-08).

El asistente pasa la conversación con «Comprobante recibido…» y el aviso trae «✅ Pago correcto» y «❌ No llegó» (en
Telegram y en la pantalla). Tocar es la confirmación y solo pueden quienes facturan y cobran. «Pago correcto» confirma,
factura desde la venta productos y envío, publica sin exigir el correo, cobra por Yappy y le manda el comprobante por
el mismo chat. Lo mismo por Brian y el MCP (``validar_pago_y_facturar``, ``pago_no_llego``).

Lo que más importa es lo que NO debe pasar: facturar dos veces, despachar (validar la entrega o bajar las existencias)
al validar el pago, dejar la venta «por facturar» para siempre, que lo haga quien no cobra, que una factura suelta de
la misma clienta se duplique, o que algo del asistente confirme una venta sin «Pago correcto». Datos inventados.
"""
import base64
import re
from datetime import date
from itertools import count
from pathlib import Path
from unittest.mock import MagicMock, patch

from odoo.addons.dcasa_brian.models import telegram as brian_telegram
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from ..models.pago_validacion import puede_validar
from .test_envios_juan import EnviosJuanCase

MOTIVO = 'Comprobante recibido: validar pago y despachar'
CAPTURA = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 64).decode()
_updates = count(7000)
_mensajes_telegram = count(700)


class PagoCase(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.caja = new_test_user(cls.env, login='caja_pago_toque', name='Caja Toque',
                                 groups='base.group_user,dcasa_base.group_caja')

    def setUp(self):
        super().setUp()
        self.hoy = date(2026, 12, 1)   # sin la promoción de noviembre: el envío cuesta lo normal
        brian_telegram._mensajes.clear()
        self.Enlace = self.env['brian.telegram.enlace'].sudo()
        self.enlace_caja = self.Enlace.create({'user_id': self.caja.id, 'chat_id': '5551001'})
        self.enlace_vendedora = self.Enlace.create({'user_id': self.vendedora.id, 'chat_id': '5551002'})
        self.enviar = MagicMock(side_effect=lambda *a, **k: {'message_id': next(_mensajes_telegram)})
        self.api = MagicMock(return_value=True)
        for nombre, simulado in (('_enviar', self.enviar), ('_api', self.api)):
            parche = patch.object(type(self.Enlace), nombre, simulado)
            parche.start()
            self.addCleanup(parche.stop)
        self.ajustes.usuarios_aviso_ids = [(6, 0, (self.vendedora | self.caja).ids)]

    # -- armar el caso -----------------------------------------------------------------------------------------

    def cotizacion(self, envio=True, conv=None):
        """Sofá de $800 + ITBMS ($856) y, si se pide, el envío a Costa Inventada ($45, sin ITBMS)."""
        self.cotizar({'codigo': 'ZZ-SOFA'}, conv=conv)
        if envio:
            self.sumar(self.costa, conv=conv)
        return self.ordenes(conv)[-1]

    def comprobante(self, conv=None, texto='Ya pagué'):
        conv = conv or self.conv
        _c, mensaje, _creado = self.registrar(texto, id_externo=conv.id_externo, adjuntos=[{
            'tipo': 'imagen', 'nombre': 'pago.png', 'mime': 'image/png', 'url': None, 'base64': CAPTURA,
            'sensible': True, 'clase': 'comprobante'}])
        return mensaje

    def traspaso(self, conv=None):
        """La clienta manda la captura y el asistente pasa la conversación por el comprobante."""
        conv = conv or self.conv
        self.comprobante(conv)
        conv._pasar_a_vendedora(MOTIVO)
        return conv._validacion_pendiente()

    def tocar(self, validacion, accion='pagado', usuario=None, conv=None):
        """El botón de la pantalla."""
        return self.Conversacion.with_user(usuario or self.caja).resolver_pago(
            (conv or self.conv).id, validacion.id, accion)

    def pulsar(self, dato, chat_id='5551001', message_id=90, teclado=None):
        return {'update_id': next(_updates), 'callback_query': {
            'id': 'cb-pago', 'data': dato, 'from': {'id': int(chat_id)},
            'message': {'message_id': message_id, 'chat': {'id': int(chat_id), 'type': 'private'},
                        'reply_markup': {'inline_keyboard': teclado or []}}}}

    def avisos_a(self, chat_id):
        return [c for c in self.enviar.call_args_list if str(c.args[0]) == chat_id]

    def facturas(self, orden):
        return orden.invoice_ids.filtered(lambda m: m.move_type == 'out_invoice' and m.state != 'cancel')

    def mensajes_del_bot(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.autor == 'bot' and m.tipo == 'mensaje')


@tagged('post_install', '-at_install')
class TestAvisoConBotones(PagoCase):

    def test_quien_valida_es_quien_factura_y_cobra(self):
        self.assertTrue(puede_validar(self.caja))
        self.assertFalse(puede_validar(self.vendedora), 'vende pero no cobra')
        self.assertFalse(puede_validar(self.gerente), 'Gerencia de ventas sin Facturación no cobra')

    def test_el_aviso_trae_los_botones_solo_para_quien_valida(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        self.assertEqual(validacion.orden_id, orden, 'la única cotización abierta de la clienta')
        (a_caja,) = [c for c in self.avisos_a('5551001') if 'juan:p:' in str(c.kwargs.get('botones'))]
        botones = a_caja.kwargs['botones']
        self.assertEqual([b['callback_data'] for b in botones[0]],
                         [f'juan:p:{validacion.id}', f'juan:n:{validacion.id}'])
        self.assertIn(f'juan:t:{self.conv.id}', str(botones[1:]), '«Atender» sigue ahí')
        self.assertIn(f'{orden.name}: se facturan $901.00 (con el envío de $45.00).', a_caja.args[1])
        for llamada in self.avisos_a('5551002'):
            self.assertNotIn('juan:p:', str(llamada.kwargs.get('botones')), 'la vendedora no cobra: sin botones')
        # La pantalla: el aviso del hilo lleva el comprobante, con los botones para Caja y la nota para la vendedora.
        aviso = validacion.aviso_id
        self.assertEqual(aviso.with_user(self.caja)._como_dict()['validacion_pago'],
                         {'id': validacion.id, 'estado': 'pendiente', 'comprobantes': 1, 'puede': True,
                          'pagar': True, 'resultado': ''})
        self.assertFalse(aviso.with_user(self.vendedora)._como_dict()['validacion_pago']['puede'])
        self.assertEqual(len(validacion._salidas()), 2, 'se anotó dónde salió, para contestar en el mismo aviso')

    def test_si_el_aviso_no_le_llego_a_quien_valida_le_llega_uno_corto_con_los_botones(self):
        self.cotizacion()
        validacion, _nueva = self.env['dcasa.pago.validacion']._abrir(self.conv)
        self.assertEqual(self.conv._avisar_a_quien_valida(validacion), 1)
        (llamada,) = self.avisos_a('5551001')
        self.assertEqual(llamada.kwargs['botones'], validacion._botones())
        self.assertFalse(self.avisos_a('5551002'), 'a quien no cobra, no')
        self.assertEqual(self.conv._avisar_a_quien_valida(validacion), 0, 'una sola vez')

    def test_sin_cotizacion_solo_esta_no_llego_y_brian_pide_la_venta(self):
        validacion = self.traspaso()
        self.assertFalse(validacion.orden_id)
        self.assertEqual(validacion._botones(), [[{'text': '❌ No llegó', 'callback_data': f'juan:n:{validacion.id}'}]])
        self.assertIn('No encontré una cotización abierta', validacion._texto_de_la_venta())
        self.assertFalse(validacion.aviso_id.with_user(self.caja)._como_dict()['validacion_pago']['pagar'])

    def test_una_cotizacion_con_comprobante_por_validar_no_se_cancela_sola(self):
        orden = self.cotizacion(envio=False)
        dominio = [('id', '=', orden.id)] + self.env['sale.order']._dcasa_dominio_vencidas()
        self.traspaso()
        self.assertFalse(self.env['sale.order'].search(dominio), 'la clienta ya pagó: no se cancela sola')


@tagged('post_install', '-at_install')
class TestPagoCorrecto(PagoCase):

    def test_pago_correcto_sin_correo_factura_con_el_envio_cobra_y_manda_el_comprobante(self):
        orden = self.cotizacion()
        orden.partner_id.email = False
        sofa = self.sofa.product_variant_id
        a_mano = sofa.qty_available
        validacion = self.traspaso()
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertEqual(orden.state, 'sale', 'confirmada')
        (factura,) = self.facturas(orden)
        self.assertEqual(factura.state, 'posted', 'publicada aunque la ficha no tiene correo')
        self.assertAlmostEqual(factura.amount_total, 901.0, places=2, msg='productos ($856) y envío ($45)')
        envio_facturado = factura.invoice_line_ids.filtered(lambda ln: ln.sale_line_ids._dcasa_es_envio())
        self.assertAlmostEqual(sum(envio_facturado.mapped('price_total')), 45.0, places=2,
                               msg='el envío, en la factura')
        self.assertTrue(factura.invoice_line_ids.sale_line_ids, 'facturada DESDE la venta (unida a ella)')
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(factura.matched_payment_ids.journal_id.code, 'YAPPY', 'Yappy si no se dice otra forma')
        # Nada queda «por facturar».
        self.assertEqual(orden.invoice_status, 'invoiced')
        envio = orden.order_line.filtered(lambda ln: ln._dcasa_es_envio())
        self.assertEqual((envio.qty_to_invoice, envio.amount_to_invoice), (0.0, 0.0))
        self.assertNotIn('dcasa_no_se_factura', envio._fields, 'la marca «no se factura» ya no existe')
        # «Pago correcto» NO despacha: la entrega queda creada, sin validar, y las existencias a mano no bajan.
        self.assertTrue(orden.picking_ids)
        self.assertEqual(orden.picking_ids.mapped('state'), ['assigned'], 'apartada; la valida Bodega')
        self.assertFalse(orden.picking_ids.move_ids.filtered(lambda m: m.state == 'done'))
        sofa.invalidate_recordset(['qty_available'])
        self.assertEqual(sofa.qty_available, a_mano, 'las existencias a mano no bajan con «Pago correcto»')
        # El comprobante por el mismo chat, a nombre del asistente, de usted.
        (whatsapp,) = self.mensajes_del_bot().filtered(lambda m: m.adjunto_ids)
        self.assertEqual(whatsapp.estado_envio, 'por_enviar')
        self.assertIn(f'comprobante de pago del pedido {orden.name}', whatsapp.texto)
        self.assertIn('Le dejo', whatsapp.texto, 'de usted')
        self.assertEqual(whatsapp.adjunto_ids.mimetype, 'application/pdf')
        # Lo hecho, dicho en el aviso.
        self.assertEqual((validacion.estado, validacion.resuelta_por, validacion.origen, validacion.factura_id),
                         ('pagado', self.caja, 'panel', factura))
        for frase in (f'Venta {orden.name} confirmada', f'Factura {factura.name} por $901.00',
                      'con el envío de $45.00', 'Pago de $901.00 por', 'Comprobante enviado por WhatsApp',
                      'La entrega quedó creada', 'Bodega la valida al despacharla'):
            self.assertIn(frase, r['texto'])
        self.assertNotRegex(r['texto'], r'(?i)stock descontado|sin el env[ií]o|no se factura')
        self.assertIn(validacion.correo, ('no_aplica', 'apagado', 'falta'))
        editados = [c for c in self.api.call_args_list if c.args[0] == 'editMessageText']
        self.assertEqual(len(editados), 2, 'contesta en los dos avisos de Telegram')
        self.assertIn('✅ Pago correcto — lo validó Caja Toque', editados[0].args[1]['text'])
        self.assertNotIn('juan:p:', str(editados[0].args[1]['reply_markup']), 'sin los botones de pago')
        self.assertEqual(validacion.aviso_id.with_user(self.caja)._como_dict()['validacion_pago']['estado'], 'pagado')
        self.assertEqual(self.conv.estado, 'bot', 'nadie la atendía: vuelve al asistente')

    def test_lo_apartado_para_otra_clienta_no_frena_un_pago_que_ya_entro(self):
        """``dcasa_catalogo/models/apartados.py``: sin el pago comprobado no se confirma; con «Pago correcto», sí."""
        orden = self.cotizacion()
        linea = orden.order_line.filtered(lambda ln: ln.product_id.is_storable)[:1]
        if not linea:
            linea = orden.order_line.filtered(lambda ln: ln.product_id.type == 'consu')[:1]
            linea.product_id.is_storable = True
        almacen = orden.warehouse_id
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': linea.product_id.id, 'location_id': almacen.lot_stock_id.id,
            'inventory_quantity': 5})._apply_inventory()
        otra_clienta = self.env['res.partner'].create({
            'name': 'Otra Clienta', 'phone': '6111-2233', 'email': 'otra@example.com'})
        otra = self.env['sale.order'].create({
            'partner_id': otra_clienta.id, 'warehouse_id': almacen.id,
            'order_line': [(0, 0, {'product_id': linea.product_id.id, 'product_uom_qty': 5})]})
        otra.action_confirm()
        with self.assertRaisesRegex(UserError, 'apartada para otros pedidos'):
            orden.action_confirm()
        self.tocar(self.traspaso())
        self.assertEqual(orden.state, 'sale')
        self.assertIn(self.facturas(orden).payment_state, ('paid', 'in_payment'))

    def test_doble_toque_y_doble_pedido_no_facturan_dos_veces(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        self.assertTrue(self.tocar(validacion)['ok'])
        otra_vez = self.tocar(validacion)
        self.assertTrue(otra_vez['repetido'])
        self.assertIn('ya lo resolvió Caja Toque', otra_vez['texto'])
        # Y por Brian, un rato después (sin comprobante esperando): la venta ya está pagada.
        respuesta = self.env['brian.herramientas'].with_user(self.caja).ejecutar(
            'validar_pago_y_facturar', {'venta': orden.name})
        hecho = self.env['brian.herramientas'].with_user(self.caja).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertIn('ya estaba facturada y pagada', hecho['datos']['mensaje'])
        self.assertEqual(len(self.facturas(orden)), 1)
        self.assertEqual(len(self.facturas(orden).matched_payment_ids), 1, 'un solo cobro')
        self.assertEqual(len(self.mensajes_del_bot().filtered(lambda m: m.adjunto_ids)), 1, 'un solo comprobante')

    def test_si_ya_estaba_facturada_solo_cobra_y_lo_dice(self):
        orden = self.cotizacion(envio=False)
        orden.partner_id.email = 'karen.inventada@example.com'
        orden.sudo().action_confirm()
        factura = orden.sudo()._create_invoices()
        factura.sudo().action_post()
        validacion = self.traspaso()
        self.assertEqual(validacion.orden_id, orden, 'la venta facturada y sin cobrar también es «la que pagó»')
        r = self.tocar(validacion)
        self.assertIn(f'ya estaba facturada ({factura.name}): no hice otra factura', r['texto'])
        self.assertEqual(self.facturas(orden), factura)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))

    def test_una_factura_suelta_de_la_misma_clienta_y_monto_frena_todo(self):
        orden = self.cotizacion(envio=False)
        suelta = self.env['account.move'].sudo().create({
            'move_type': 'out_invoice', 'partner_id': orden.partner_id.id,
            'invoice_line_ids': [(0, 0, {'product_id': self.sofa.product_variant_id.id, 'quantity': 1,
                                         'price_unit': 800.0})]})
        validacion = self.traspaso()
        with self.assertRaisesRegex(UserError, 'factura suelta'):
            self.tocar(validacion)
        self.assertEqual(orden.state, 'sent', 'no se confirmó nada')
        self.assertFalse(self.facturas(orden))
        self.assertEqual(suelta.state, 'draft', 'la suelta, intacta (la ordena la limpieza 1.10)')
        self.assertEqual(validacion.estado, 'pendiente')

    def test_una_factura_suelta_de_antes_sin_el_envio_tambien_frena(self):
        """Antes del 2026-12-08 las sueltas se hacían sin el envío: la de $856 frena una cotización de $901."""
        orden = self.cotizacion()
        self.env['account.move'].sudo().create({
            'move_type': 'out_invoice', 'partner_id': orden.partner_id.id,
            'invoice_line_ids': [(0, 0, {'product_id': self.sofa.product_variant_id.id, 'quantity': 1,
                                         'price_unit': 800.0})]})
        validacion = self.traspaso()
        with self.assertRaisesRegex(UserError, 'factura suelta'):
            self.tocar(validacion)
        self.assertEqual(orden.state, 'sent', 'no se confirmó nada')
        self.assertFalse(self.facturas(orden))

    def test_la_factura_cobrada_de_una_compra_de_hace_un_mes_no_frena(self):
        """Quien compra lo mismo cada mes no queda frenada por la factura (suelta, ya cobrada) del mes pasado."""
        orden = self.cotizacion(envio=False)
        orden.partner_id.email = 'karen.inventada@example.com'
        vieja = self.env['account.move'].sudo().create({
            'move_type': 'out_invoice', 'partner_id': orden.partner_id.id,
            'invoice_line_ids': [(0, 0, {'product_id': self.sofa.product_variant_id.id, 'quantity': 1,
                                         'price_unit': 800.0})]})
        vieja.action_post()
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=vieja.ids).create({})._create_payments()
        self.env.cr.execute("UPDATE account_move SET create_date = create_date - interval '30 days' WHERE id = %s",
                            [vieja.id])
        vieja.invalidate_recordset()
        validacion = self.traspaso()
        self.assertTrue(self.tocar(validacion)['ok'])
        self.assertEqual(len(self.facturas(orden)), 1)

    def test_una_vendedora_sin_cobro_no_puede_ni_por_la_pantalla_ni_por_telegram(self):
        self.cotizacion()
        validacion = self.traspaso()
        with self.assertRaises(AccessError):
            self.tocar(validacion, usuario=self.vendedora)
        self.Enlace._procesar_update(self.pulsar(f'juan:p:{validacion.id}', chat_id='5551002'))
        self.assertIn('No se hizo nada', self.avisos_a('5551002')[-1].args[1])
        self.assertEqual(validacion.estado, 'pendiente')
        self.assertFalse(self.facturas(validacion.orden_id))

    def test_desde_telegram_un_toque_factura_y_contesta_en_el_mismo_aviso(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        salida = next(s for s in validacion._salidas() if s['chat'] == '5551001')
        self.enviar.reset_mock()
        self.Enlace._procesar_update(self.pulsar(f'juan:p:{validacion.id}', message_id=salida['id'],
                                                 teclado=salida['botones']))
        self.assertEqual(validacion.estado, 'pagado')
        self.assertEqual(validacion.origen, 'telegram')
        self.assertEqual(len(self.facturas(orden)), 1)
        quitar = [c for c in self.api.call_args_list if c.args[0] == 'editMessageReplyMarkup']
        self.assertNotIn('juan:p:', str(quitar[0].args[1]['reply_markup']), 'los botones se quitan al tocar')
        self.assertFalse(self.avisos_a('5551001'), 'contesta editando el aviso, sin otro mensaje')
        # Doble toque (Telegram tardó en quitar el botón): no repite nada y lo dice.
        self.Enlace._procesar_update(self.pulsar(f'juan:p:{validacion.id}', message_id=salida['id']))
        self.assertIn('no repetí nada', self.avisos_a('5551001')[-1].args[1])
        self.assertEqual(len(self.facturas(orden)), 1)


@tagged('post_install', '-at_install')
class TestNoLlego(PagoCase):

    def test_no_llego_le_escribe_de_usted_y_no_factura(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        antes = len(self.mensajes_del_bot())
        r = self.tocar(validacion, 'no_llego')
        self.assertEqual(r['estado'], 'no_llego')
        nuevo = self.mensajes_del_bot()[antes:] or self.mensajes_del_bot().sorted('id')[-1:]
        texto = self.mensajes_del_bot().sorted('id')[-1].texto
        self.assertTrue(nuevo)
        self.assertIn('todavía no nos aparece el pago', texto)
        self.assertIn('¿Nos ayuda a revisarlo', texto, 'de usted')
        self.assertIn('No se facturó nada', r['texto'])
        self.assertEqual(orden.state, 'sent')
        self.assertFalse(self.facturas(orden))
        self.assertEqual(validacion.estado, 'no_llego')

    def test_desde_telegram(self):
        self.cotizacion()
        validacion = self.traspaso()
        self.Enlace._procesar_update(self.pulsar(f'juan:n:{validacion.id}'))
        self.assertEqual((validacion.estado, validacion.origen), ('no_llego', 'telegram'))


@tagged('post_install', '-at_install')
class TestVariosComprobantes(PagoCase):

    def test_dos_comprobantes_del_mismo_pedido_dan_un_solo_aviso(self):
        self.cotizacion()
        validacion = self.traspaso()
        avisos_antes = self.enviar.call_count
        self.comprobante(texto='Le mando otra captura')
        self.conv._pasar_a_vendedora(MOTIVO)   # el asistente o una vuelta del reparto lo vuelve a pasar
        self.assertEqual(self.env['dcasa.pago.validacion'].search_count([('conversacion_id', '=', self.conv.id)]), 1)
        self.assertEqual(validacion.comprobantes, 2)
        self.assertEqual(self.enviar.call_count, avisos_antes, 'ni un aviso nuevo por Telegram')
        editados = [c for c in self.api.call_args_list if c.args[0] == 'editMessageText']
        self.assertTrue(editados, 'se suma al aviso que espera')
        self.assertIn('Ya mandó 2 comprobantes', editados[-1].args[1]['text'])
        self.assertIn('juan:p:', str(editados[-1].args[1]['reply_markup']), 'los botones siguen')
        self.assertTrue(self.tocar(validacion)['ok'])


@tagged('post_install', '-at_install')
class TestPorBrian(PagoCase):

    def brian(self, nombre, argumentos, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.caja).ejecutar(nombre, argumentos,
                                                                                     canal='mcp')

    def test_las_herramientas_solo_para_quien_cobra(self):
        de_caja = {h['name'] for h in self.env['brian.herramientas'].with_user(self.caja).catalogo()}
        self.assertTrue({'validar_pago_y_facturar', 'pago_no_llego'} <= de_caja)
        de_vendedora = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertFalse({'validar_pago_y_facturar', 'pago_no_llego'} & de_vendedora)
        especificaciones = self.env['brian.herramientas']._todas()
        for nombre in ('validar_pago_y_facturar', 'pago_no_llego'):
            self.assertEqual(especificaciones[nombre]['nivel'], 'sensible')
            self.assertLess(len(especificaciones[nombre]['descripcion']), 260)

    def test_el_pago_de_la_venta_esta_bien_pide_una_confirmacion_y_factura(self):
        orden = self.cotizacion()
        respuesta = self.brian('validar_pago_y_facturar', {'venta': orden.name, 'monto': 856})
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        self.assertFalse(self.facturas(orden), 'nada antes de confirmar')
        self.assertIn('Se facturan $901.00 (con el envío de $45.00)', respuesta['resumen'])
        self.assertIn('⚠️ Dijiste $856.00, pero el total a facturar es $901.00', respuesta['resumen'])
        self.assertIn('La salida de bodega no se toca', respuesta['resumen'])
        hecho = self.env['brian.herramientas'].with_user(self.caja).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(hecho['datos']['venta'], orden.name)
        self.assertEqual(len(self.facturas(orden)), 1)
        self.assertEqual(orden.invoice_status, 'invoiced')

    def test_ya_pago_la_de_la_conversacion_y_confirmar_desde_telegram(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        respuesta = self.brian('validar_pago_y_facturar', {'conversacion': self.conv.id, 'forma_pago': 'YAPPY'})
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        self.Enlace._procesar_update(self.pulsar(f'brian:c:{respuesta["accion_id"]}'))
        self.assertEqual((validacion.estado, validacion.origen), ('pagado', 'brian'))
        self.assertEqual(len(self.facturas(orden)), 1)

    def test_lo_que_no_existe_no_llega_a_la_tarjeta(self):
        for argumentos, error in (({}, 'Dime la venta'), ({'venta': 'S99999'}, 'S99999'),
                                  ({'conversacion': 999999}, 'No existe la conversación'),
                                  ({'venta': 'x', 'monto': -3}, 'mayor que cero')):
            with self.subTest(argumentos=argumentos):
                respuesta = self.brian('validar_pago_y_facturar', argumentos)
                self.assertFalse(respuesta.get('requiere_confirmacion'), respuesta)
                self.assertIn(error, respuesta['error'])

    def test_pago_no_llego_por_brian(self):
        orden = self.cotizacion()
        respuesta = self.brian('pago_no_llego', {'venta': orden.name})
        self.assertIn('todavía no aparece', respuesta['resumen'])
        hecho = self.env['brian.herramientas'].with_user(self.caja).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertIn('todavía no nos aparece el pago', self.mensajes_del_bot().sorted('id')[-1].texto)
        self.assertFalse(self.facturas(orden))

    def test_crear_factura_no_hace_una_suelta_si_hay_cotizacion_abierta(self):
        orden = self.cotizacion(envio=False)
        respuesta = self.brian('crear_factura', {'tipo': 'cliente', 'tercero': orden.partner_id.name,
                                                 'producto': 'ZZ-SOFA'})
        self.assertFalse(respuesta['ok'], respuesta)
        self.assertIn(orden.name, respuesta['error'])
        self.assertIn(f'validar_pago_y_facturar con venta={orden.name}', respuesta['error'])
        self.assertFalse(self.env['account.move'].search([('partner_id', '=', orden.partner_id.id)]))


@tagged('post_install', '-at_install')
class TestSoloPagoCorrectoConfirma(PagoCase):
    """El dueño, 2026-12-08: solo «Pago correcto» confirma las ventas del asistente."""

    MODULO = Path(__file__).resolve().parent.parent

    def test_nada_del_asistente_confirma_una_cotizacion(self):
        """Lo que el Worker del asistente puede llamar (las herramientas ``juan_`` y su controlador) nunca confirma."""
        archivos = sorted(self.MODULO.glob('models/herramientas_juan*.py')) + [
            self.MODULO / 'models' / 'brian_juan.py', self.MODULO / 'controllers' / 'juan.py']
        self.assertGreater(len(archivos), 4)
        for archivo in archivos:
            with self.subTest(archivo=archivo.name):
                self.assertNotRegex(archivo.read_text(encoding='utf-8'), re.compile(r'\b_?action_confirm\('),
                                    'una herramienta del asistente no confirma ventas: lo hace «Pago correcto»')
        del_asistente = {nombre: spec for nombre, spec in self.env['brian.herramientas']._todas().items()
                         if nombre.startswith('juan_')}
        self.assertTrue(del_asistente)
        self.assertFalse([n for n, spec in del_asistente.items() if spec['nivel'] == 'sensible'],
                         'ninguna herramienta del asistente es sensible (el Worker no puede confirmar nada)')
        # Y el camino entero del asistente (cotizar, sumar el envío, pasar el comprobante) deja una cotización.
        orden = self.cotizacion()
        self.traspaso()
        self.assertIn(orden.state, ('draft', 'sent'))
        self.assertEqual(orden.dcasa_origen, 'chatbot')

    def test_confirmar_venta_no_confirma_una_del_asistente_sin_pago_y_propone_validar(self):
        orden = self.cotizacion()
        respuesta = self.env['brian.herramientas'].with_user(self.caja).ejecutar(
            'confirmar_venta', {'venta': orden.name}, canal='mcp')
        self.assertFalse(respuesta.get('requiere_confirmacion'), respuesta)
        self.assertFalse(respuesta['ok'])
        self.assertIn('todavía no tiene pago', respuesta['error'])
        self.assertIn(f'validar_pago_y_facturar con venta={orden.name}', respuesta['error'])
        self.assertIn(orden.state, ('draft', 'sent'), 'sigue siendo cotización')

    def test_una_tarjeta_de_confirmar_se_vuelve_a_revisar_al_confirmarla(self):
        """Si la venta pasó a ser del asistente sin pago mientras la tarjeta esperaba, al confirmarla no pasa."""
        orden = self.cotizacion()
        orden.sudo().dcasa_origen = 'vendedora'
        respuesta = self.env['brian.herramientas'].with_user(self.caja).ejecutar(
            'confirmar_venta', {'venta': orden.name}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        orden.sudo().dcasa_origen = 'chatbot'
        hecho = self.env['brian.herramientas'].with_user(self.caja).confirmar(respuesta['accion_id'])
        self.assertFalse(hecho['ok'], hecho)
        self.assertIn(orden.state, ('draft', 'sent'))

    def test_confirmar_venta_sigue_igual_para_las_de_una_vendedora(self):
        orden = self.cotizacion(envio=False)
        orden.sudo().dcasa_origen = 'vendedora'
        orden.partner_id.email = 'karen.inventada@example.com'   # confirmar a mano sigue pidiendo el correo
        respuesta = self.env['brian.herramientas'].with_user(self.caja).ejecutar(
            'confirmar_venta', {'venta': orden.name}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        hecho = self.env['brian.herramientas'].with_user(self.caja).confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(orden.state, 'sale')
