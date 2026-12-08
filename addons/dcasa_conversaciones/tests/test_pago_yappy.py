"""Cerrar la venta por el chat con Yappy (decisión del dueño, 2026-12-02: el 95 % de las clientas paga con Yappy y casi
todas las ventas se cierran por WhatsApp).

* Ajustes de Juan › «Enlace de pago (Yappy comercial)»: solo ``https://link.yappy.com.pa/…``; llega al Worker en
  ``GET /config`` (``enlace_pago_yappy``).
* ``enlace_de_pago`` (Juan): el enlace y el TOTAL de la cotización abierta de la conversación, calculado por Odoo:
  siempre productos más envío (2026-12-08; sin el envío, ningún total). Sin cotización, que la arme; sin enlace, a una
  vendedora.
* ``ver_enlace_de_pago`` y ``cambiar_enlace_de_pago`` (Brian y MCP, solo Gerencia): cambiarlo pide confirmación y queda
  en la auditoría y en el historial.

* UN recordatorio de pago (decisión del dueño, 2026-12-02) a los ``RECORDATORIO_PAGO_MINUTOS`` de darle el enlace, con
  el mismo total y el mismo enlace; una vez por cotización y solo si nada lo frena (``recordatorio_pago.py``).

El enlace de las pruebas es inventado: el de la tienda lo pone Gerencia en producción."""
import base64
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import new_test_user, tagged

from ..models import adjuntos as A
from ..models import horario as H
from ..models.ajustes import RECORDATORIO_PAGO_MINUTOS
from .test_envios_juan import EnviosJuanCase

ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'
OTRO = 'https://link.yappy.com.pa/stc/OtroInventado456'


@tagged('post_install', '-at_install')
class TestEnlaceEnAjustes(EnviosJuanCase):

    def test_solo_acepta_un_enlace_de_cobro_de_yappy(self):
        for malo in ('http://link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa', 'https://link.yappy.com.pa/',
                     'https://link.yappy.com.pa.estafa.com/stc/x', 'https://yappy.com.pa/stc/x',
                     'https://otro@link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa:8443/stc/x',
                     'https://link.yappy.com.pa/stc/x y', 'link.yappy.com.pa/stc/x', 'https://evil.com/link.yappy.com.pa'):
            with self.subTest(enlace=malo), self.assertRaises(ValidationError):
                self.ajustes.enlace_pago_yappy = malo
        self.ajustes.enlace_pago_yappy = ENLACE
        self.assertEqual(self.ajustes._enlace_pago_yappy(), ENLACE)
        self.ajustes.enlace_pago_yappy = False
        self.assertEqual(self.ajustes._enlace_pago_yappy(), '')

    def test_llega_al_worker_y_esta_en_el_formulario(self):
        self.ajustes.enlace_pago_yappy = False
        self.assertEqual(self.ajustes.como_json()['enlace_pago_yappy'], '', 'de fábrica, vacío: cobra una vendedora')
        self.ajustes.enlace_pago_yappy = f'  {ENLACE} '
        self.assertEqual(self.ajustes.como_json()['enlace_pago_yappy'], ENLACE)
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        self.assertIn('name="enlace_pago_yappy"', vista.arch)
        self.assertTrue(self.ajustes._fields['enlace_pago_yappy'].tracking, 'cada cambio queda en el historial')


@tagged('post_install', '-at_install')
class TestEnlaceDePago(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.enlace_pago_yappy = ENLACE

    def pagar(self, conv=None, **argumentos):
        return self.salida('enlace_de_pago', argumentos, conv=conv)

    def test_sin_enlace_configurado_cobra_una_vendedora(self):
        self.ajustes.enlace_pago_yappy = False
        self.cotizar({'codigo': 'ZZ-SOFA'})
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'sin_enlace')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('enlace', datos)
        self.assertNotIn('$', json.dumps(datos))

    def test_sin_cotizacion_que_confirme_y_la_arme(self):
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'sin_cotizacion')
        for palabra in ('talla', 'cantidad', 'a dónde se le entrega', 'cotizar', 'el envío va siempre'):
            self.assertIn(palabra, datos['instruccion'])
        self.assertNotIn('enlace', datos)
        self.assertNotIn('pasar_a_vendedora', datos['instruccion'], 'no es motivo para pasar la conversación')

    def test_da_el_enlace_y_el_total_que_calcula_odoo(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        # Sin el envío no hay total (decisión del dueño, 2026-12-08: siempre productos más envío).
        sin_envio = self.pagar()
        self.assertEqual(sin_envio['estado'], 'sin_envio')
        self.assertNotIn('enlace', sin_envio)
        self.assertNotIn('$', json.dumps(sin_envio))
        self.assertIn('cotizar_envio', sin_envio['instruccion'])
        self.assertFalse(self.conv.recordatorio_pago_en, 'sin enlace, sin recordatorio')
        self.sumar(self.costa)
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'listo')
        self.assertEqual(datos['enlace'], ENLACE)
        self.assertEqual(datos['cotizacion'], orden.name)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        self.assertIn(datos['total_texto'], datos['frase_para_el_cliente'])
        self.assertIn(ENLACE, datos['frase_para_el_cliente'])
        self.assertIn('captura del comprobante', datos['instruccion'])
        self.assertIn('ponga ese monto exacto en Yappy', datos['instruccion'])
        self.assertIn('nunca le digas que está pagado', datos['instruccion'])
        self.assertIs(datos['envio_incluido'], True)
        self.assertNotIn('no lleva el envío', datos['instruccion'])
        aviso = self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and 'enlace de pago' in (m.texto or ''))
        self.assertTrue(aviso, 'el equipo ve en el hilo que se le dio el enlace')
        self.assertNotIn('precio', json.dumps(list(datos)), 'ninguna clave dice «precio» (el Worker pondría + ITBMS)')

    def test_con_el_envio_sumado_el_total_lo_incluye(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        sin_envio = orden.amount_total
        self.sumar(self.costa)
        datos = self.pagar()
        self.assertIs(datos['envio_incluido'], True)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        self.assertNotIn('no lleva el envío', datos['instruccion'])
        self.assertTrue(orden.order_line.filtered('is_delivery'))
        self.assertGreaterEqual(datos['total'], round(sin_envio, 2))

    def test_con_dos_cotizaciones_pregunta_cual(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.cotizacion_de_una_vendedora('ZZ-MESA')
        primera, segunda = self.ordenes()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'cual_cotizacion')
        self.assertEqual({c['numero'] for c in datos['cotizaciones']}, {primera.name, segunda.name})
        self.assertNotIn('enlace', datos)
        self.envio(lugar_id=self.costa.id)      # el envío que se le dio se suma solo a la que elige
        elegida = self.pagar(cotizacion=primera.name.lower())
        self.assertEqual((elegida['estado'], elegida['cotizacion']), ('listo', primera.name))
        self.assertTrue(primera.order_line.filtered('dcasa_envio_lugar_id'))
        self.assertFalse(segunda.order_line.filtered('is_delivery'), 'a la otra no se le toca')
        self.assertIn(primera.name, elegida['resumen_para_el_cliente'], 'con el envío recién sumado, el resumen')
        self.assertEqual(elegida['total'], round(primera.amount_total, 2))
        self.assertEqual(self.pagar(cotizacion='S99999')['estado'], 'cotizacion_no_encontrada')

    def test_una_compra_ya_confirmada_la_cobra_una_vendedora(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        orden.sudo().action_confirm()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'ya_confirmada')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('enlace', datos)

    def test_la_fecha_de_entrega_solo_con_la_condicion_del_mismo_dia(self):
        """Decisión del dueño (2026-12-02): el día de llegada lo confirma el equipo; lo único que se dice es la
        condición del mismo día que trae la base de conocimiento. Ninguna hora escrita en el código."""
        instruccion = self.envio(lugar='Costa Inventada')['instruccion']
        self.assertIn('buscar_conocimiento', instruccion)
        self.assertIn('sale hoy', instruccion)
        self.assertIn('se los confirma el equipo', instruccion)
        self.assertNotRegex(instruccion, r'\d{1,2}:\d{2}|p\. m\.|mediod', 'ninguna hora a mano')

    def test_juan_la_tiene_y_no_es_sensible(self):
        catalogo = {t['name']: t for t in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        self.assertNotEqual(catalogo['juan_enlace_de_pago']['nivel'], 'sensible')
        self.assertNotIn('ver_enlace_de_pago', catalogo)
        self.assertNotIn('cambiar_enlace_de_pago', catalogo)


@tagged('post_install', '-at_install')
class TestEnlaceDePagoPorBrian(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.duena = new_test_user(cls.env, login='ger_pago_yappy', name='Gerencia Pago',
                                  groups='base.group_user,sales_team.group_sale_manager')

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.duena)

    def test_solo_gerencia_lo_ve_y_lo_cambia(self):
        for usuario in (self.vendedora, self.interno):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertFalse({'ver_enlace_de_pago', 'cambiar_enlace_de_pago'} & nombres, usuario.login)
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_enlace_de_pago', {'enlace': OTRO})['ok'])
        catalogo = {h['name']: h for h in self.brian().catalogo()}
        self.assertEqual(catalogo['ver_enlace_de_pago']['nivel'], 'lectura')
        self.assertEqual(catalogo['cambiar_enlace_de_pago']['nivel'], 'sensible')

    def test_ver_el_enlace(self):
        self.ajustes.enlace_pago_yappy = False
        self.assertIs(self.brian().ejecutar('ver_enlace_de_pago', {})['datos']['configurado'], False)
        self.ajustes.enlace_pago_yappy = ENLACE
        datos = self.brian().ejecutar('ver_enlace_de_pago', {})['datos']
        self.assertEqual((datos['enlace'], datos['configurado']), (ENLACE, True))

    def test_cambiarlo_pide_confirmacion_y_queda_auditado(self):
        self.ajustes.enlace_pago_yappy = ENLACE
        propuesta = self.brian().ejecutar('cambiar_enlace_de_pago', {'enlace': OTRO})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn(ENLACE, propuesta['resumen'], 'la tarjeta muestra el de ahora…')
        self.assertIn(OTRO, propuesta['resumen'], '…y el nuevo')
        self.assertEqual(self.ajustes._enlace_pago_yappy(), ENLACE, 'sin confirmar, no cambia nada')
        hecho = self.brian().confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.ajustes._enlace_pago_yappy(), OTRO)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_enlace_de_pago'))
        self.assertIn(OTRO, accion.argumentos)
        self.assertTrue(self.ajustes.message_ids.filtered(lambda m: 'enlace de pago' in (m.body or '')))
        quitar = self.brian().ejecutar('cambiar_enlace_de_pago', {'quitar': True})
        self.assertTrue(self.brian().confirmar(quitar['accion_id'])['ok'])
        self.assertEqual(self.ajustes._enlace_pago_yappy(), '')

    def test_un_enlace_que_no_es_de_yappy_no_llega_ni_a_la_tarjeta(self):
        for malo in ('https://estafa.example/pagar', 'http://link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa.x.com/a'):
            with self.subTest(enlace=malo):
                resultado = self.brian().ejecutar('cambiar_enlace_de_pago', {'enlace': malo})
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'))
                self.assertIn('link.yappy.com.pa', resultado['error'])


@tagged('post_install', '-at_install')
class TestRecordatorioDePago(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.enlace_pago_yappy = ENLACE
        # Las pruebas corren a cualquier hora: el horario laboral se fija aquí (la de fuera de horario lo apaga).
        self.abierto = self.startPatcher(patch.object(H, 'dentro_de_horario', return_value=True))

    def dar_enlace(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.costa)          # el total es siempre productos más envío
        datos = self.salida('enlace_de_pago', {})
        self.assertEqual(datos['estado'], 'listo')
        return datos

    def vencer(self, minutos=RECORDATORIO_PAGO_MINUTOS + 1):
        """Como si hubieran pasado ``minutos`` desde que se le dio el enlace."""
        conv, atras = self.conv.sudo(), timedelta(minutes=minutos)
        conv.write({'pago_enlace_dado_el': conv.pago_enlace_dado_el - atras,
                    'recordatorio_pago_en': conv.recordatorio_pago_en - atras})

    def cron(self):
        with patch.object(type(self.env['dcasa.juan.cliente']), 'configurado', return_value=True):
            return self.Conversacion._cron_recordatorios_de_pago()

    def recordatorios(self):
        return self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot' and m.origen == 'odoo'
                                              and ENLACE in (m.texto or ''))

    def no_sale(self, motivo):
        self.assertEqual(self.cron(), 0)
        self.assertFalse(self.recordatorios())
        self.assertFalse(self.conv.recordatorio_pago_en, 'se intenta una sola vez: no queda para después')
        notas = self.conv.message_ids.filtered(lambda m: 'Recordatorio de pago no enviado' in (m.body or ''))
        self.assertIn(motivo, ' '.join(notas.mapped('body')))

    def escribe(self, autor='cliente', texto='ok', **extra):
        return self.registrar(texto, autor=autor, id_externo=self.conv.id_externo, ts=fields.Datetime.now(), **extra)

    def test_sale_una_vez_con_el_mismo_total_y_el_mismo_enlace(self):
        datos = self.dar_enlace()
        (orden,) = self.ordenes()
        conv = self.conv
        esperado = fields.Datetime.now() + timedelta(minutes=RECORDATORIO_PAGO_MINUTOS)
        self.assertLess(abs((conv.recordatorio_pago_en - esperado).total_seconds()), 120)
        self.assertEqual((conv.pago_enlace_orden_id, conv.pago_enlace_total, conv.pago_enlace_url),
                         (orden, datos['total_texto'], ENLACE))
        self.assertEqual(self.cron(), 0, 'todavía no toca')
        self.vencer()
        self.assertEqual(self.cron(), 1)
        (recordatorio,) = self.recordatorios()
        texto = recordatorio.texto
        for dato in (datos['total_texto'], ENLACE, orden.name, 'captura del comprobante'):
            self.assertIn(dato, texto)
        self.assertEqual(recordatorio.estado_envio, 'por_enviar', 'sale con el cron de los envíos, como el asistente')
        self.assertNotRegex(texto.lower(), r'últim|urgente|corr[ae]|apúr|remate|antes de que|se agota|hoy mismo')
        self.assertNotRegex(texto.lower(), r'\b(tú|tienes|puedes|paga|envíanos|tu)\b', 'de usted, siempre')
        self.assertTrue(orden.dcasa_recordatorio_pago_el)
        self.assertFalse(conv.recordatorio_pago_en)
        self.assertTrue(conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and '⏰' in (m.texto or '')))
        self.assertEqual(conv.estado, 'bot', 'el asistente sigue atendiendo')
        self.assertEqual(self.cron(), 0, 'una sola vez')
        # Otra vez el enlace de la MISMA cotización: no hay un segundo recordatorio.
        self.salida('enlace_de_pago', {})
        self.assertFalse(conv.recordatorio_pago_en)

    def test_se_apaga_y_los_minutos_se_cambian_en_ajustes(self):
        self.assertEqual((self.ajustes.recordatorio_pago_activo, self.ajustes.recordatorio_pago_minutos),
                         (True, RECORDATORIO_PAGO_MINUTOS), 'de fábrica: encendido, a los 75 minutos')
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        for campo in ('recordatorio_pago_activo', 'recordatorio_pago_minutos'):
            self.assertIn(f'name="{campo}"', vista.arch)
        for malo in (0, 10, 241, 600):
            with self.subTest(minutos=malo), self.assertRaises(ValidationError):
                self.ajustes.recordatorio_pago_minutos = malo
        self.ajustes.recordatorio_pago_minutos = 90
        self.dar_enlace()
        esperado = fields.Datetime.now() + timedelta(minutes=90)
        self.assertLess(abs((self.conv.recordatorio_pago_en - esperado).total_seconds()), 120)
        self.ajustes.recordatorio_pago_activo = False
        self.vencer(91)
        self.no_sale('apagado')

    def test_apagado_no_se_programa(self):
        self.ajustes.recordatorio_pago_activo = False
        self.dar_enlace()
        self.assertFalse(self.conv.recordatorio_pago_en)
        self.assertEqual(self.conv.pago_enlace_url, ENLACE, 'lo que se le dio queda igual')

    def test_no_sale_si_la_atiende_una_persona_o_se_la_paso(self):
        self.dar_enlace()
        self.salida('pasar_a_vendedora', {'motivo': 'Comprobante recibido: validar pago y despachar'})
        self.vencer()
        self.no_sale('la atiende una persona')

    def test_no_sale_si_alguien_del_equipo_le_escribio(self):
        """Un mensaje del teléfono que no toma la conversación (``toma: False``) también cuenta: alguien está ahí."""
        self.dar_enlace()
        self.escribe(autor='vendedora', texto='¿Pudo pagar?', toma=False)
        self.assertEqual(self.conv.estado, 'bot')
        self.vencer()
        self.no_sale('alguien del equipo le escribió')

    def test_no_sale_si_mando_un_archivo(self):
        self.dar_enlace()
        captura = A.validar_lista([{'tipo': 'imagen', 'nombre': 'yappy.jpg', 'mime': 'image/jpeg',
                                    'base64': base64.b64encode(b'\xff\xd8\xff\xe0jpeg').decode()}])
        self.escribe(texto=None, adjuntos=captura)
        self.vencer()
        self.no_sale('mandó un archivo')

    def test_no_sale_si_esta_conversando(self):
        self.dar_enlace()
        self.vencer()
        self.escribe(texto='ya casi, estoy abriendo Yappy')
        self.no_sale('está conversando')

    def test_no_sale_con_no_contactar(self):
        self.dar_enlace()
        self.conv.partner_id.sudo().dcasa_no_contactar = True
        self.vencer()
        self.no_sale('pidió que no la contacten')

    def test_no_sale_si_la_cotizacion_cambio_o_ya_no_esta_abierta(self):
        self.dar_enlace()
        (orden,) = self.ordenes()
        orden.sudo().order_line.filtered(lambda linea: not linea.display_type)[:1].product_uom_qty = 3
        self.vencer()
        self.no_sale('la cotización cambió')
        orden.sudo().order_line.filtered(lambda linea: not linea.display_type)[:1].product_uom_qty = 1
        self.salida('enlace_de_pago', {})
        orden.sudo().action_confirm()
        self.vencer()
        self.no_sale('ya no está abierta')

    def test_no_sale_si_cambio_el_enlace(self):
        self.dar_enlace()
        self.ajustes.enlace_pago_yappy = OTRO
        self.vencer()
        self.no_sale('el enlace de pago cambió')

    def test_fuera_de_horario_no_sale_ni_queda_para_despues(self):
        self.dar_enlace()
        self.vencer()
        self.abierto.return_value = False
        self.no_sale('fuera del horario laboral')
        self.abierto.return_value = True
        self.assertEqual(self.cron(), 0)

    def test_fuera_de_la_ventana_de_24_horas_no_sale(self):
        self.ajustes.canal_whatsapp_cloud = True
        self.dar_enlace()
        self.conv.sudo().write({'canal': 'whatsapp_cloud',
                                'ultimo_mensaje_cliente': fields.Datetime.now() - timedelta(days=2)})
        self.vencer()
        self.no_sale('ventana de 24 horas')

    def test_atrasado_no_sale_tarde(self):
        self.dar_enlace()
        self.vencer(RECORDATORIO_PAGO_MINUTOS + 45)
        self.no_sale('se atrasó')

    def test_el_cron_de_cada_5_minutos_lo_manda(self):
        Conversacion = type(self.env['dcasa.conversacion'])
        with patch.object(Conversacion, '_cron_recordatorios_de_pago', return_value=0) as llamado:
            self.Conversacion._cron_mantenimiento()
        llamado.assert_called_once()


@tagged('post_install', '-at_install')
class TestRecordatorioDePagoPorBrian(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.duena = new_test_user(cls.env, login='ger_recordatorio_pago', name='Gerencia Recordatorio',
                                  groups='base.group_user,sales_team.group_sale_manager')

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.duena)

    def test_se_ve_y_se_cambia_por_brian_y_mcp(self):
        recordatorio = self.brian().ejecutar('ver_enlace_de_pago', {})['datos']['recordatorio']
        self.assertEqual((recordatorio['activo'], recordatorio['minutos']), (True, RECORDATORIO_PAGO_MINUTOS))
        hecho = self.brian().ejecutar('cambiar_recordatorio_de_pago', {'activo': False})
        self.assertTrue(hecho['ok'], hecho)
        self.assertFalse(self.ajustes.recordatorio_pago_activo)
        hecho = self.brian().ejecutar('cambiar_recordatorio_de_pago', {'activo': True, 'minutos': 90})
        self.assertEqual((hecho['datos']['recordatorio']['activo'], hecho['datos']['recordatorio']['minutos']),
                         (True, 90))
        self.assertEqual(self.ajustes.recordatorio_pago_minutos, 90)
        accion = self.env['brian.accion'].search([('herramienta', '=', 'cambiar_recordatorio_de_pago')],
                                                 order='id desc', limit=1)
        self.assertEqual(accion.estado, 'hecha', 'queda en la auditoría de Brian')
        for malo in ({'minutos': 5}, {'minutos': 'mucho'}, {}):
            with self.subTest(argumentos=malo):
                self.assertFalse(self.brian().ejecutar('cambiar_recordatorio_de_pago', malo)['ok'])
        self.assertEqual(self.ajustes.recordatorio_pago_minutos, 90)

    def test_solo_gerencia(self):
        for usuario in (self.vendedora, self.interno, self.juan):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertNotIn('cambiar_recordatorio_de_pago', nombres, usuario.login)
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_recordatorio_de_pago', {'activo': False})['ok'])
        self.assertTrue(self.ajustes.recordatorio_pago_activo)
