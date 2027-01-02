"""«Compro otro día» (pedido del dueño, 2026-12-23): se anota el día y ese día se le escribe una sola vez; si no dijo
cuál, a los días de Ajustes de Juan. Y lo que el equipo escribe desde el teléfono cuenta para no molestar."""
from datetime import date
from unittest.mock import patch

from freezegun import freeze_time

from odoo.addons.dcasa_conversaciones.models import horario as H
from odoo.addons.dcasa_conversaciones.models.cierre_cotizacion import proxima_quincena
from odoo.tests import tagged

from .common import respuesta_http
from .test_seguimiento import SeguimientoCase, panama


@tagged('post_install', '-at_install')
class TestOtroDia(SeguimientoCase):
    """El viernes 9 de octubre de 2026 a las 9:00 pregunta; abre de lunes a sábado a las 9:00."""

    def setUp(self):
        super().setUp()
        self.configurar_worker()
        self.conv = self.pregunta_y_bot_contesta()

    def anotar(self, dia=None, hora=10):
        with freeze_time(panama(2026, 10, 9, hora)):
            return self.conv._anotar_otro_dia(dia)

    def cron(self, momento, **respuesta):
        with freeze_time(momento), patch('requests.request', return_value=respuesta_http(respuesta or {
                'ok': True, 'resultado': 'enviado'})) as pedido:
            self.env['dcasa.conversacion']._cron_seguimientos()
        return pedido

    def test_dijo_el_dia_se_le_escribe_ese_dia_una_sola_vez(self):
        self.assertEqual(self.anotar(date(2026, 10, 15)), date(2026, 10, 15))
        self.assertEqual(self.conv.seguimiento_proximo, panama(2026, 10, 15, 9))
        self.assertFalse(self.cron(panama(2026, 10, 9, 15)).called, 'el de las 5 horas ya no sale')
        pedido = self.cron(panama(2026, 10, 15, 9, 5))
        self.assertTrue(pedido.call_args.kwargs['json']['contexto']['otro_dia'])
        with freeze_time(panama(2026, 10, 15, 9, 6)):
            self.conv._seguimiento_hecho(1, 'enviado')
            self.registrar('Buenos días, ¿le preparo su pedido?', autor='bot', ts=panama(2026, 10, 15, 9, 6))
        self.assertFalse(self.conv.escribirle_el)
        self.assertFalse(self.conv.seguimiento_proximo, 'una sola vez')

    def test_mas_adelante_son_los_dias_de_ajustes(self):
        self.assertEqual(self.anotar(), date(2026, 10, 16))
        self.ajustes.seguimiento_mas_adelante_dias = 10
        self.assertEqual(self.anotar(), date(2026, 10, 19))
        self.assertEqual(self.anotar(date(2026, 10, 1)), date(2026, 10, 19), 'un día que ya pasó no sirve')
        self.ajustes.seguimiento_mas_adelante_dias = 0
        self.assertFalse(self.anotar())

    def test_si_ese_dia_no_se_atiende_sale_el_siguiente(self):
        self.anotar(date(2026, 10, 11))   # domingo
        self.assertEqual(self.conv.seguimiento_proximo, panama(2026, 10, 12, 9))

    def test_si_compro_despues_no_se_le_escribe(self):
        self.anotar(date(2026, 10, 15))
        orden = self.env['sale.order'].create({'partner_id': self.conv.partner_id.id})
        orden.write({'state': 'sale', 'date_order': panama(2026, 10, 12)})
        self.assertEqual(self.conv._motivo_sin_seguimiento(panama(2026, 10, 15, 9)), 'ya compró')
        self.assertFalse(self.cron(panama(2026, 10, 15, 9, 5)).called)
        orden.date_order = panama(2026, 9, 1)
        self.assertIsNone(self.conv._motivo_sin_seguimiento(panama(2026, 10, 15, 9)), 'lo que compró antes no cuenta')

    def test_si_su_cotizacion_tiene_fecha_de_pago_ella_le_escribe(self):
        self.anotar(date(2026, 10, 15))
        self.env['sale.order'].create({'partner_id': self.conv.partner_id.id,
                                       'dcasa_fecha_pago_acordada': date(2026, 10, 15)})
        self.assertIn('fecha de pago', self.conv._motivo_sin_seguimiento(panama(2026, 10, 15, 9)))

    def test_con_fecha_de_pago_no_sale_el_seguimiento_de_siempre(self):
        """«Pago el 8» (examen de Caleb, 2027-01): la fecha quedó en su cotización, sin «escribirle el». El seguimiento
        de las 5 horas salía igual; ahora no sale hasta ese día (ese día le escribe la cotización con el total)."""
        a_las_5_horas = panama(2026, 10, 9, 14, 10)
        self.assertIsNone(self.conv._motivo_sin_seguimiento(a_las_5_horas))
        self.env['sale.order'].create({'partner_id': self.conv.partner_id.id,
                                       'dcasa_fecha_pago_acordada': date(2026, 10, 15)})
        with freeze_time(a_las_5_horas):
            self.assertIn('qué día paga', self.conv._motivo_sin_seguimiento(a_las_5_horas))
        self.assertFalse(self.cron(a_las_5_horas).called)
        self.assertFalse(self.conv.seguimiento_proximo)
        with freeze_time(panama(2026, 10, 15, 8)):
            self.assertIn('qué día paga', self.conv._motivo_por_fecha_de_pago(), 'ese día le escribe la cotización')
        with freeze_time(panama(2026, 10, 16, 10)):
            self.assertIsNone(self.conv._motivo_por_fecha_de_pago(), 'pasado el día, las reglas de siempre')

    def test_no_me_escriban_manda_y_escribir_ese_dia_lo_cierra(self):
        self.anotar(date(2026, 10, 15))
        self.registrar('¿Hay de tres plazas?', ts=panama(2026, 10, 12, 10))
        self.assertTrue(self.conv.escribirle_el, 'escribió antes del día: sigue anotado')
        self.registrar('Ya quiero comprar', ts=panama(2026, 10, 15, 8))
        self.assertFalse(self.conv.escribirle_el)
        with freeze_time(panama(2026, 10, 15, 8, 30)):
            self.conv._anotar_otro_dia(date(2026, 10, 20))
        self.registrar('No me escriban más', ts=panama(2026, 10, 16, 8))
        self.assertFalse(self.conv.escribirle_el)
        self.assertTrue(self.conv.partner_id.dcasa_no_contactar)

    def test_el_worker_avisa_que_dijo_otro_dia(self):
        with freeze_time(panama(2026, 10, 9, 14, 10)):
            self.conv.write({'seguimiento_pedido_en': panama(2026, 10, 9, 14, 10), 'seguimiento_numero_pedido': 1})
            self.conv._seguimiento_hecho(1, 'descartado', 'dijo que compra otro día', '2026-10-30')
            self.assertEqual(self.conv.escribirle_el, date(2026, 10, 30))
            self.conv._seguimiento_hecho(1, 'descartado', 'dijo que compra otro día', '2026-10-30')
            self.assertEqual(self.conv.escribirle_el, date(2026, 10, 30), 'el aviso repetido no lo cierra')
        self.assertEqual(self.conv.seguimiento_proximo, panama(2026, 10, 30, 9))

    def test_atrasado_ese_dia_sale_igual_y_al_dia_siguiente_no(self):
        self.anotar(date(2026, 10, 15))
        self.assertTrue(self.cron(panama(2026, 10, 15, 16)).called)
        self.conv.write({'seguimiento_pedido_en': False, 'seguimiento_proximo': panama(2026, 10, 15, 9)})
        self.assertFalse(self.cron(panama(2026, 10, 16, 10)).called)
        self.assertFalse(self.conv.escribirle_el)
        self.assertFalse(self.conv.seguimiento_proximo)

    def test_la_quincena(self):
        for hoy, toca in (((2026, 12, 23), (2026, 12, 30)), ((2026, 12, 30), (2027, 1, 15)),
                          ((2027, 2, 15), (2027, 2, 28)), ((2027, 1, 31), (2027, 2, 15)),
                          ((2027, 1, 3), (2027, 1, 15))):
            self.assertEqual(proxima_quincena(date(*hoy)), date(*toca), hoy)

    def test_los_dias_se_ven_y_se_cambian_por_mcp(self):
        self.anotar(date(2026, 10, 15))
        ejecutar = self.env['brian.herramientas'].with_user(self.gerente).ejecutar
        datos = ejecutar('ver_seguimientos', {}, canal='mcp')['datos']
        self.assertEqual(datos['mas_adelante_dias'], 7)
        self.assertIn({'conversacion': self.conv.id, 'escribirle_el': '2026-10-15'}, datos['con_un_dia_anotado'])
        self.assertTrue(ejecutar('cambiar_dias_de_mas_adelante', {'dias': 10}, canal='mcp')['ok'])
        self.assertEqual(self.ajustes.seguimiento_mas_adelante_dias, 10)
        self.assertIn('de 0 a 60', ejecutar('cambiar_dias_de_mas_adelante', {'dias': 61})['error'])


@tagged('post_install', '-at_install')
class TestElEquipoCerroDesdeElTelefono(SeguimientoCase):
    """Conversación 180: el equipo contestó desde el teléfono sin tomar la conversación y el seguimiento salió igual."""

    def setUp(self):
        super().setUp()
        self.configurar_worker()

    def del_telefono(self, texto):
        conv = self.pregunta_y_bot_contesta()
        self.assertTrue(conv.seguimiento_proximo)
        conv._registrar_mensaje({
            'canal': conv.canal, 'id_externo': conv.id_externo, 'id_mensaje': f'tel-{len(texto)}',
            'direccion': 'saliente', 'autor': 'vendedora', 'texto': texto, 'ts': panama(2026, 10, 9, 10, 25),
            'adjuntos': [], 'toma': False})
        self.assertEqual(conv.estado, 'bot', 'no toma la conversación')
        with freeze_time(panama(2026, 10, 9, 14, 10)), patch('requests.request', return_value=respuesta_http(
                {'ok': True, 'resultado': 'enviado'})) as pedido:
            self.env['dcasa.conversacion']._cron_seguimientos()
        return pedido.called

    def test_venta_cerrada_no_sale(self):
        self.assertFalse(self.del_telefono('Ya quedó, se lo enviamos mañana'))

    def test_venta_pendiente_si_sale(self):
        self.assertTrue(self.del_telefono('Si paga hoy, se lo enviamos mañana'))

    def test_las_frases(self):
        for texto in ('Ya quedó, se lo enviamos mañana', 'Listo, se los llevamos el sábado', 'Se la entregamos hoy'):
            self.assertTrue(H.avisa_que_se_envia(texto), texto)
        for texto in ('¿Se lo enviamos mañana?', 'Cuando pague se lo mandamos', 'Le escribo mañana',
                      'Se la enviamos mañana la cotización', 'Tenemos envío mañana'):
            self.assertFalse(H.avisa_que_se_envia(texto), texto)
