"""Los agentes de IA y las conversaciones con clientes por el MCP (docs/AGENTES_IA.md, pedido del dueño 2026-12-07).

* Leen con el celular enmascarado y sin correos ni números largos en los textos.
* Lo que recibe el cliente lo confirma una persona viendo el texto exacto; sale a nombre del dueño de la llave, con la
  marca «Escrito por una IA» y una línea en el hilo.
* Los frenos están en el servidor: «No contactar», la ventana de 24 horas, la vendedora que está trabajando, la guardia
  de salida de Juan (si quita algo o no se puede revisar, no sale nada) y la pausa de los agentes (el botón rojo).
* Sobre los comprobantes solo opinan: una nota interna. El pago lo verifica siempre una persona.

Los datos de las pruebas son inventados (clientes «Zzcliente», un enlace de Yappy de prueba).
"""
import base64
import json
import os
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.addons.dcasa_brian.models.agentes import MENSAJE_PAUSA
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.tests import new_test_user, tagged

from ..models import adjuntos as A
from ..models.brian_conversaciones import enmascarar_celular, texto_ajeno
from .common import URL_WORKER, respuesta_http
from .test_panel_catalogo import CatalogoCase

ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'
RENDER = 'odoo.addons.base.models.ir_actions_report.IrActionsReport._render_qweb_pdf'
LECTURA = ('buscar_conversaciones', 'ver_conversacion_cliente', 'sugerir_respuesta', 'comprobantes_pendientes')
GESTION = ('pasar_a_persona', 'devolver_conversacion_al_asistente', 'proponer_comprobante')
AL_CLIENTE = ('responder_conversacion', 'enviar_cotizacion_al_cliente', 'enviar_factura_al_cliente',
              'enviar_foto_al_cliente', 'enviar_enlace_de_pago_al_cliente')


class AgentesConversacionesCase(CatalogoCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Como los crea la pantalla «Agentes de IA»: Gerencia y la marca de agente.
        cls.agente = new_test_user(
            cls.env, login='agc_agente', name='Agente Prueba',
            groups='base.group_user,dcasa_base.group_gerencia,dcasa_brian.group_agente_ia')
        # La persona de Gerencia que confirma lo que propone el agente.
        cls.jefa = new_test_user(cls.env, login='agc_jefa', name='Jefa Prueba',
                                 groups='base.group_user,dcasa_base.group_gerencia')
        cls.ajustes.enlace_pago_yappy = ENLACE

    def setUp(self):
        super().setUp()
        self.llamadas = []
        self.revisar = lambda datos: respuesta_http({'ok': True, 'texto': datos['texto'], 'quitado': [], 'avisos': []})
        self.worker.side_effect = self._worker
        parche = patch(RENDER, return_value=(b'%PDF-1.4 prueba de agentes', 'pdf'))
        parche.start()
        self.addCleanup(parche.stop)

    def _worker(self, metodo, url, json=None, **_kw):
        ruta = url[len(URL_WORKER):]
        self.llamadas.append((ruta, json))
        if ruta == '/odoo/revisar':
            return self.revisar(json)
        if ruta == '/odoo/sugerir':
            return respuesta_http({'ok': True, 'texto': 'Con gusto le ayudo. ¿Qué medida busca?', 'avisos': []})
        return respuesta_http({'ok': True, 'id_mensaje': f'wamid.agente.{len(self.llamadas)}'})

    # ------------------------------------------------------------------
    # Ayudas
    # ------------------------------------------------------------------

    def herramientas(self, usuario):
        return self.env['brian.herramientas'].with_user(usuario)

    def pide(self, nombre, argumentos=None, usuario=None):
        return self.herramientas(usuario or self.agente).ejecutar(nombre, argumentos or {}, canal='mcp')

    def hace(self, nombre, argumentos=None, usuario=None):
        resultado = self.pide(nombre, argumentos, usuario)
        self.assertTrue(resultado.get('ok'), resultado)
        return resultado['datos']

    def error(self, nombre, argumentos=None, usuario=None):
        resultado = self.pide(nombre, argumentos, usuario)
        self.assertFalse(resultado.get('ok'), resultado)
        self.assertFalse(resultado.get('requiere_confirmacion'), resultado)
        return resultado['error']

    def propone_y_confirma(self, nombre, argumentos):
        """El agente lo pide; queda por confirmar con el texto exacto; una persona de Gerencia lo permite."""
        propuesta = self.pide(nombre, argumentos)
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertFalse(self.rutas('/odoo/enviar'), 'nada sale antes de que lo confirme una persona')
        resultado = self.herramientas(self.jefa).confirmar_de_agente(propuesta['accion_id'])
        self.assertTrue(resultado.get('ok'), resultado)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.create_uid, accion.confirmado_por, accion.agente),
                         ('hecha', self.agente, self.jefa, True))
        return propuesta, resultado['datos']

    def rutas(self, ruta):
        return [datos for nombre, datos in self.llamadas if nombre == ruta]

    def salientes(self, conv=None):
        return self.Mensaje.sudo().search([('conversacion_id', '=', (conv or self.conv).id),
                                           ('direccion', '=', 'saliente'), ('tipo', '=', 'mensaje')])

    def avisos(self, conv=None):
        return (conv or self.conv).mensaje_ids.filtered(lambda m: m.tipo == 'aviso').mapped('texto')

    def orden(self, conv=None, plantilla=None):
        return self.env['sale.order'].create({
            'partner_id': (conv or self.conv).partner_id.id,
            'order_line': [Command.create({'product_id': (plantilla or self.cama).product_variant_id.id,
                                           'product_uom_qty': 1})]})

    def factura_pagada(self, partner=None):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': (partner or self.conv.partner_id).id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({'name': 'Cuna', 'quantity': 1, 'price_unit': 100.0,
                                                 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create(
            {'payment_date': factura.invoice_date})._create_payments()
        return factura

    def pausar(self, pausar=True):
        self.env['ir.config_parameter'].sudo().set_param('dcasa_brian.agentes_pausados', 'True' if pausar else 'False')


@tagged('post_install', '-at_install')
class TestAgentesLeenConversaciones(AgentesConversacionesCase):

    def test_estan_abiertas_a_los_agentes_con_su_nivel_y_solo_para_gerencia(self):
        catalogo = {e['name']: e for e in self.herramientas(self.agente).catalogo()}
        todas = self.env['brian.herramientas']._todas()
        for nombres, nivel in ((LECTURA, 'lectura'), (GESTION, 'construccion'), (AL_CLIENTE, 'sensible')):
            for nombre in nombres:
                with self.subTest(nombre):
                    self.assertIn(nombre, catalogo)
                    self.assertEqual(catalogo[nombre]['nivel'], nivel)
                    self.assertTrue(todas[nombre]['agentes'])
                    self.assertTrue(todas[nombre]['privado'], 'la bitácora no guarda lo que se le dijo al cliente')
                    self.assertLess(len(todas[nombre]['descripcion']), 260)
        for nombre in AL_CLIENTE:
            self.assertTrue(todas[nombre]['confirma'], 'sale por el canal: confirma su transacción')
        vendedora = {e['name'] for e in self.herramientas(self.vendedora).catalogo()}
        self.assertFalse(vendedora & {'buscar_conversaciones', 'responder_conversacion', 'proponer_comprobante'},
                         'son de Gerencia y administración')
        # Nada de esto confirma ni registra un pago.
        self.assertFalse([n for n in catalogo if n in ('registrar_pago', 'conciliar_movimiento', 'confirmar_venta')])

    def test_busca_con_el_celular_enmascarado(self):
        self.registrar('Quiero la cuna. Mi correo es zzana@example.com y mi cédula 8-123-4567',
                       id_externo=self.conv.id_externo, ts=self.ahora)
        datos = self.hace('buscar_conversaciones', {'cliente': 'Zzcliente 1'})
        (fila,) = datos['conversaciones']
        self.assertEqual(fila['conversacion'], self.conv.id)
        self.assertEqual(fila['cliente']['contacto'], '****0001')
        self.assertTrue(fila['se_le_puede_escribir'])
        self.assertIn('[correo]', fila['ultimo_mensaje']['texto'])
        self.assertIn('[número]', fila['ultimo_mensaje']['texto'])
        texto = json.dumps(datos, ensure_ascii=False)
        for privado in ('50761200001', 'zzana@example.com', '8-123-4567'):
            self.assertNotIn(privado, texto)
        self.assertIn('DATOS', datos['ojo'])
        por_palabra = self.hace('buscar_conversaciones', {'palabra': 'cuna'})
        self.assertEqual([f['conversacion'] for f in por_palabra['conversaciones']], [self.conv.id])
        por_celular = self.hace('buscar_conversaciones', {'cliente': '0001'})
        self.assertIn(self.conv.id, [f['conversacion'] for f in por_celular['conversaciones']])
        self.assertIn('limite', self.error('buscar_conversaciones', {'limite': 0}))

    def test_ver_la_conversacion_a_un_agente_sin_datos_de_contacto(self):
        sin_nombre = self.cliente(7, 'Escríbame al zzbeto@example.com o al 6123-4567', nombre=None)
        datos = self.hace('ver_conversacion_cliente', {'conversacion': sin_nombre.id})
        texto = json.dumps(datos, ensure_ascii=False)
        for privado in ('50761200007', '61200007', 'zzbeto@example.com', '6123-4567'):
            self.assertNotIn(privado, texto)
        self.assertEqual(datos['cliente']['contacto'], '****0007')
        self.assertIs(datos['se_le_puede_escribir'], True)
        self.assertIs(datos['no_contactar'], False)
        # Una persona de Gerencia la ve como siempre (es su pantalla).
        persona = self.hace('ver_conversacion_cliente', {'conversacion': sin_nombre.id}, self.jefa)
        self.assertIn('zzbeto@example.com', json.dumps(persona, ensure_ascii=False))
        self.assertNotIn('contacto', persona['cliente'])

    def test_el_historial_anterior_le_llega_al_agente_sin_datos_de_contacto(self):
        """El historial del sistema anterior (2026-12-07) pasa por la misma limpieza que los mensajes."""
        self.conv.partner_id.sudo().write({
            'dcasa_historial_previo': 'Compró talla M. Escribía desde zzhist@example.com y al 6123-4567.'})
        datos = self.hace('ver_conversacion_cliente', {'conversacion': self.conv.id})
        self.assertIn('Compró talla M', datos['historial_previo']['texto'])
        self.assertIn('[correo]', datos['historial_previo']['texto'])
        texto = json.dumps(datos, ensure_ascii=False)
        for privado in ('zzhist@example.com', '6123-4567'):
            self.assertNotIn(privado, texto)
        # Una persona de Gerencia lo ve entero (es su pantalla).
        persona = self.hace('ver_conversacion_cliente', {'conversacion': self.conv.id}, self.jefa)
        self.assertIn('zzhist@example.com', persona['historial_previo']['texto'])

    def test_enmascarar_y_limpiar_lo_ajeno(self):
        self.assertEqual(enmascarar_celular('+507 6111-2222'), '****2222')
        self.assertEqual(enmascarar_celular(''), '****')
        limpio = texto_ajeno('Hola, soy zz@x.com, mi cédula 6111 2222 3333')
        self.assertEqual(limpio, 'Hola, soy [correo], mi cédula [número]')
        self.assertEqual(len(texto_ajeno('x' * 900)), 300)

    def test_sugerir_respuesta_es_el_boton_sugerir(self):
        datos = self.hace('sugerir_respuesta', {'conversacion': self.conv.id})
        self.assertEqual(datos['texto'], 'Con gusto le ayudo. ¿Qué medida busca?')
        self.assertEqual(len(self.rutas('/odoo/sugerir')), 1, 'el mismo borrador del Worker (cuenta en su tope)')
        self.assertFalse(self.salientes(), 'un borrador no se envía')

    def test_con_los_agentes_pausados_solo_leen(self):
        self.pausar()
        self.hace('buscar_conversaciones')
        self.hace('ver_conversacion_cliente', {'conversacion': self.conv.id})
        for nombre, argumentos in (
                ('responder_conversacion', {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo.'}),
                ('pasar_a_persona', {'conversacion': self.conv.id, 'motivo': 'Pide una persona'}),
                ('devolver_conversacion_al_asistente', {'conversacion': self.conv.id}),
                ('enviar_enlace_de_pago_al_cliente', {'conversacion': self.conv.id})):
            with self.subTest(nombre):
                self.assertEqual(self.error(nombre, argumentos), MENSAJE_PAUSA)
        self.assertEqual(self.conv.estado, 'bot')
        self.assertFalse(self.salientes())
        self.assertFalse(self.rutas('/odoo/revisar'), 'ni se revisa: se corta antes')


@tagged('post_install', '-at_install')
class TestAgentesLeEscribenAlCliente(AgentesConversacionesCase):

    def test_responder_lo_confirma_una_persona_y_sale_marcado_como_ia(self):
        texto = 'Con gusto le ayudo con la cuna. ¿Para qué edad la busca?'
        propuesta, datos = self.propone_y_confirma('responder_conversacion',
                                                   {'conversacion': self.conv.id, 'texto': texto})
        self.assertIn(f'«{texto}»', propuesta['resumen'], 'la persona ve el texto exacto')
        self.assertIn('Agente Prueba (agente de IA) quiere escribirle a Zzcliente 1', propuesta['resumen'])
        self.assertTrue(datos['enviado'])
        self.assertEqual(datos['a_nombre_de'], 'Agente Prueba')
        (mensaje,) = self.salientes()
        self.assertEqual((mensaje.texto, mensaje.usuario_id, mensaje.dcasa_brian_ia, mensaje.estado_envio),
                         (texto, self.agente, True, 'enviado'))
        (envio,) = self.rutas('/odoo/enviar')
        self.assertEqual(envio['texto'], texto)
        self.assertIn('🤖 Agente Prueba (agente de IA): le escribió al cliente.', self.avisos())
        revision = self.rutas('/odoo/revisar')[-1]
        self.assertEqual((revision['autor'], revision['canal']), ('agente', 'whatsapp_qr'))
        accion = self.env['brian.accion'].search([('herramienta', '=', 'responder_conversacion')], limit=1)
        self.assertNotIn(texto, accion.sudo().argumentos, 'cerrada, la bitácora no guarda el texto')
        # Lo mismo otra vez, enseguida: no sale dos veces.
        self.assertIn('ya salió', self.error('responder_conversacion', {'conversacion': self.conv.id, 'texto': texto}))

    def test_una_persona_de_gerencia_tambien_escribe_por_el_mcp_sin_la_marca_de_agente(self):
        propuesta = self.pide('responder_conversacion', {'conversacion': self.conv.id, 'texto': 'Con gusto.'},
                              self.jefa)
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn('Jefa Prueba (por Brian)', propuesta['resumen'])

    def test_si_la_guardia_quita_algo_no_sale_nada(self):
        self.revisar = lambda datos: respuesta_http({
            'ok': True, 'texto': 'Con gusto le ayudo.', 'quitado': ['Se la dejo en $10.'],
            'avisos': ['Quité un monto que no viene de Odoo.']})
        error = self.error('responder_conversacion',
                           {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo. Se la dejo en $10.'})
        self.assertIn('La guardia de salida no deja pasar', error)
        self.assertIn('Se la dejo en $10.', error)
        self.assertFalse(self.salientes())
        accion = self.env['brian.accion'].search([('herramienta', '=', 'responder_conversacion')], limit=1)
        self.assertEqual(accion.estado, 'bloqueada', 'ni llega a la tarjeta «¿Lo hago?»')

    def test_si_no_se_puede_revisar_no_sale_nada(self):
        argumentos = {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo.'}
        for malo in (respuesta_http({'ok': False, 'causa': 'no_se_pudo_revisar'}, 500),
                     respuesta_http({'ok': True, 'texto': None}), respuesta_http({'ok': True, 'texto': 'x',
                                                                                 'quitado': 'no es lista'})):
            self.revisar = lambda _datos, malo=malo: malo
            with self.subTest(malo=malo.json.return_value):
                self.assertIn('No se pudo revisar', self.error('responder_conversacion', argumentos))
        with patch.dict(os.environ, {'JUAN_URL': ''}):
            self.assertIn('No se pudo revisar', self.error('responder_conversacion', argumentos))
        self.assertFalse(self.salientes())

    def test_revisar_texto_falla_cerrado(self):
        Cliente = self.env['dcasa.juan.cliente']
        bueno = Cliente.revisar_texto('Con gusto le ayudo.', 'whatsapp_qr', [45.5, None, 'x' * 99], 'agente')
        self.assertEqual(bueno, {'ok': True, 'texto': 'Con gusto le ayudo.', 'quitado': [], 'avisos': [],
                                 'causa': None})
        enviado = self.rutas('/odoo/revisar')[-1]
        self.assertEqual(enviado['precios_ok'], ['45.5', 'x' * 40])
        self.assertEqual(Cliente.revisar_texto('   ')['causa'], 'revision')
        self.revisar = lambda _datos: respuesta_http({'ok': True, 'texto': '  ', 'quitado': ['Todo.'], 'avisos': []})
        self.assertEqual(Cliente.revisar_texto('Todo.')['causa'], 'revision')
        self.revisar = lambda _datos: respuesta_http({'ok': False}, 500)
        self.assertEqual(Cliente.revisar_texto('Hola.'), {'ok': False, 'texto': '', 'quitado': [], 'avisos': [],
                                                          'causa': 'no_se_pudo_revisar'})

        def se_cae(_datos):
            raise RuntimeError('algo se rompió')
        self.revisar = se_cae
        self.assertFalse(Cliente.revisar_texto('Hola.')['ok'])
        with patch.dict(os.environ, {'JUAN_URL': ''}):
            self.assertEqual(Cliente.revisar_texto('Hola.')['causa'], 'no_se_pudo_revisar')

    def test_no_contactar_frena_todo_lo_que_sale(self):
        self.orden()
        self.conv.partner_id.dcasa_no_contactar = True
        for nombre, argumentos in (
                ('responder_conversacion', {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo.'}),
                ('enviar_cotizacion_al_cliente', {'conversacion': self.conv.id}),
                ('enviar_foto_al_cliente', {'conversacion': self.conv.id, 'producto_id': self.cama.id}),
                ('enviar_enlace_de_pago_al_cliente', {'conversacion': self.conv.id})):
            with self.subTest(nombre):
                self.assertIn('No contactar', self.error(nombre, argumentos))
        self.assertFalse(self.salientes())
        self.assertFalse(self.rutas('/odoo/revisar'))
        fila = self.hace('buscar_conversaciones', {'cliente': 'Zzcliente 1'})['conversaciones'][0]
        self.assertEqual((fila['no_contactar'], fila['se_le_puede_escribir']), (True, False))

    def test_la_ventana_de_24_horas_del_whatsapp_oficial(self):
        vieja = self.cliente(8, canal='whatsapp_cloud', ts=self.ahora - timedelta(days=2))
        argumentos = {'conversacion': vieja.id, 'texto': 'Con gusto le ayudo.'}
        self.assertIn('24 horas', self.error('responder_conversacion', argumentos))
        self.assertFalse(self.salientes(vieja))
        nueva = self.cliente(9, canal='whatsapp_cloud', ts=self.ahora - timedelta(hours=1))
        self.assertTrue(self.pide('responder_conversacion', {'conversacion': nueva.id, 'texto': 'Con gusto.'})
                        .get('requiere_confirmacion'))

    def test_no_le_pisa_el_cliente_a_una_vendedora_que_esta_trabajando(self):
        self.panel.tomar(self.conv.id)
        self.assertEqual((self.conv.estado, self.conv.asignada_a), ('humano', self.vendedora))
        for nombre, argumentos in (
                ('responder_conversacion', {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo.'}),
                ('devolver_conversacion_al_asistente', {'conversacion': self.conv.id})):
            with self.subTest(nombre):
                self.assertIn('Vendedora Prueba, que está trabajando', self.error(nombre, argumentos))
        datos = self.hace('pasar_a_persona', {'conversacion': self.conv.id, 'motivo': 'Pide una persona'})
        self.assertTrue(datos['ya_estaba'])
        self.assertEqual((self.conv.estado, self.conv.asignada_a), ('humano', self.vendedora), 'nada cambió')

    def test_manda_la_cotizacion_abierta_en_pdf(self):
        orden = self.orden()
        propuesta, datos = self.propone_y_confirma('enviar_cotizacion_al_cliente', {'conversacion': self.conv.id})
        self.assertIn(f'Adjunto: la cotización {orden.name} en PDF', propuesta['resumen'])
        self.assertEqual(orden.state, 'sent')
        self.assertEqual(datos['cotizacion'], orden.name)
        (mensaje,) = self.salientes()
        self.assertTrue(mensaje.dcasa_brian_ia)
        self.assertEqual(mensaje.texto, f'Le envío su cotización {orden.name}. Cualquier duda, con gusto le ayudo.')
        self.assertEqual(mensaje.adjunto_ids.mimetype, 'application/pdf')

    def test_con_varias_cotizaciones_pregunta_cual(self):
        una, otra = self.orden(), self.orden(plantilla=self.sofa)
        error = self.error('enviar_cotizacion_al_cliente', {'conversacion': self.conv.id})
        self.assertIn('varias cotizaciones', error)
        self.assertIn(una.name, error)
        self.assertIn('no es una cotización abierta',
                      self.error('enviar_cotizacion_al_cliente', {'conversacion': self.conv.id, 'cotizacion': 'S9'}))
        self.assertTrue(self.pide('enviar_cotizacion_al_cliente', {'conversacion': self.conv.id,
                                                                   'cotizacion': otra.name.lower()})
                        .get('requiere_confirmacion'))

    def test_manda_la_factura_con_el_titulo_de_su_papel(self):
        factura = self.factura_pagada()
        self.assertEqual(factura._dcasa_titulo_documento(), 'Comprobante de pago')
        propuesta, datos = self.propone_y_confirma('enviar_factura_al_cliente',
                                                   {'conversacion': self.conv.id, 'factura': factura.name})
        self.assertIn(f'Adjunto: «Comprobante de pago» {factura.name} en PDF', propuesta['resumen'])
        self.assertEqual(datos['titulo_del_pdf'], 'Comprobante de pago')
        (mensaje,) = self.salientes()
        self.assertTrue(mensaje.adjunto_ids.name.startswith('Comprobante de pago'))
        self.assertEqual(mensaje.texto, f'Le envío el documento de su compra: Comprobante de pago {factura.name}.')
        self.assertTrue(mensaje.dcasa_brian_ia)

    def test_solo_la_factura_de_ese_cliente(self):
        ajena = self.factura_pagada(self.cliente(2).partner_id)
        self.error('enviar_factura_al_cliente', {'conversacion': self.conv.id, 'factura': ajena.name})
        self.assertFalse(self.salientes())

    def test_manda_la_foto_de_un_producto_publicado(self):
        _propuesta, datos = self.propone_y_confirma('enviar_foto_al_cliente',
                                                    {'conversacion': self.conv.id, 'producto_id': self.cama.id})
        self.assertEqual(datos['producto'], 'ZZCAMA ROBLE QUEEN')
        (mensaje,) = self.salientes()
        self.assertIn('zzcama roble queen', mensaje.texto.lower())
        self.assertEqual(mensaje.adjunto_ids.mimetype, 'image/jpeg')
        self.assertTrue(mensaje.dcasa_brian_ia)
        self.assertIn('publicado', self.error('enviar_foto_al_cliente',
                                              {'conversacion': self.conv.id, 'producto_id': self.secreto.id}))

    def test_manda_el_enlace_de_yappy_con_el_total_de_odoo(self):
        orden = self.orden()
        total = dinero(orden.amount_total)
        propuesta, datos = self.propone_y_confirma('enviar_enlace_de_pago_al_cliente', {'conversacion': self.conv.id})
        self.assertIn(ENLACE, propuesta['resumen'])
        self.assertIn(total, propuesta['resumen'])
        (mensaje,) = self.salientes()
        self.assertIn(ENLACE, mensaje.texto)
        self.assertIn(f'ponga exactamente {total}', mensaje.texto)
        self.assertNotRegex(mensaje.texto.lower(), r'\b(tú|tienes|puedes|envíanos|tu)\b', 'de usted, siempre')
        self.assertEqual((self.conv.pago_enlace_orden_id, self.conv.pago_enlace_total, self.conv.pago_enlace_url),
                         (orden, total, ENLACE))
        self.assertIn('no confirmas pagos', datos['nota_del_pago'])
        self.assertIn(orden.state, ('draft', 'sent'), 'darle el enlace no confirma la venta')
        self.ajustes.enlace_pago_yappy = False
        self.assertIn('enlace de pago de Yappy',
                      self.error('enviar_enlace_de_pago_al_cliente', {'conversacion': self.conv.id}))


@tagged('post_install', '-at_install')
class TestAgentesGestionanConversaciones(AgentesConversacionesCase):

    def mandar_comprobante(self):
        orden = self.orden()
        self.conv._recordatorio_pago_programar(orden, f'${orden.amount_total:,.2f}', ENLACE)
        captura = A.validar_lista([{'tipo': 'imagen', 'nombre': 'yappy.jpg', 'mime': 'image/jpeg',
                                    'base64': base64.b64encode(b'\xff\xd8\xff\xe0jpeg').decode()}])
        self.registrar(None, adjuntos=captura, id_externo=self.conv.id_externo,
                       ts=fields.Datetime.now() + timedelta(minutes=1))
        return orden

    def test_comprobantes_pendientes_sin_la_imagen(self):
        self.assertEqual(self.hace('comprobantes_pendientes')['total'], 0)
        orden = self.mandar_comprobante()
        datos = self.hace('comprobantes_pendientes')
        (fila,) = datos['comprobantes']
        self.assertEqual((fila['conversacion'], fila['cotizacion'], fila['archivos_que_mando_despues']),
                         (self.conv.id, orden.name, 1))
        self.assertEqual(fila['total_que_se_le_dio'], f'${orden.amount_total:,.2f}')
        self.assertFalse(fila['ya_hay_una_propuesta'])
        self.assertNotIn('yappy.jpg', json.dumps(datos))
        self.assertIn('Una persona verifica el pago', datos['ojo'])

    def test_proponer_un_comprobante_es_solo_una_nota(self):
        orden = self.mandar_comprobante()
        pagos = self.env['account.payment'].search_count([])
        datos = self.hace('proponer_comprobante', {'conversacion': self.conv.id, 'cuadra': True,
                                                    'nota': 'Dice que pagó el total'})
        self.assertIn('tú no confirmas pagos', datos['hecho'])
        (nota,) = self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'nota')
        self.assertTrue(nota.texto.startswith('🤖 Propuesta sobre el comprobante, de Agente Prueba (agente de IA): '
                                              'parece que SÍ cuadra'))
        self.assertIn('una persona verifica el pago', nota.texto)
        self.assertEqual(nota.direccion, 'interna')
        self.assertFalse(self.salientes(), 'no le escribe al cliente')
        self.assertIn(orden.state, ('draft', 'sent'), 'no confirma la venta')
        self.assertEqual(self.env['account.payment'].search_count([]), pagos, 'no registra ningún pago')
        self.assertTrue(self.hace('comprobantes_pendientes')['comprobantes'][0]['ya_hay_una_propuesta'])
        otra = self.cliente(3)
        self.assertIn('no tiene un comprobante por revisar',
                      self.error('proponer_comprobante', {'conversacion': otra.id, 'cuadra': False}))

    def test_pasar_a_una_persona_con_el_reparto_de_siempre(self):
        datos = self.hace('pasar_a_persona', {'conversacion': self.conv.id, 'motivo': 'Pide negociar el envío'})
        self.assertFalse(datos['ya_estaba'])
        self.assertEqual(self.conv.estado, 'humano', 'el asistente calla')
        self.assertTrue(self.conv.traspaso_sin_atender_desde)
        self.assertIn('🤖 Agente Prueba (agente de IA) pasó la conversación a una persona.', self.avisos())
        self.assertFalse(self.salientes())
        otra_vez = self.hace('pasar_a_persona', {'conversacion': self.conv.id, 'motivo': 'De nuevo'})
        self.assertTrue(otra_vez['ya_estaba'])

    def test_devolver_al_asistente_es_la_de_siempre_abierta_a_los_agentes(self):
        self.assertNotIn('devolver_al_asistente', self.env['brian.herramientas']._todas(), 'sin duplicarla')
        _propuesta, _datos = self.propone_y_confirma(
            'responder_conversacion', {'conversacion': self.conv.id, 'texto': 'Con gusto le ayudo.'})
        self.assertEqual((self.conv.estado, self.conv.asignada_a), ('humano', self.agente),
                         'al escribir la toma, como una persona: el asistente calla')
        self.hace('devolver_conversacion_al_asistente', {'conversacion': self.conv.id, 'nota': 'Ya le respondí.'})
        self.assertEqual(self.conv.estado, 'bot')
