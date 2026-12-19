"""Cuánto calla el asistente cuando una persona atiende (pedido del dueño, 2026-12-19: «Caleb pelea con Yuli»).

Dos casos aparte: una persona escribe (o toma la conversación) y el asistente mismo la pasa. Cada uno: unos minutos, el
resto del día o hasta que lo devuelvan. Se cambia en Ajustes de Juan y por Brian/MCP.
"""
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models import horario as H
from .common import JuanCase


@tagged('post_install', '-at_install')
class TestPausaDelAsistente(JuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes = self.env['dcasa.juan.ajustes'].obtener()
        self.Herramientas = self.env['brian.herramientas']

    def test_medianoche_siguiente_en_panama(self):
        # 3:00 p. m. en Panamá (UTC-5) = 20:00 UTC → la medianoche local es las 05:00 UTC del día siguiente.
        self.assertEqual(H.medianoche_siguiente(datetime(2026, 12, 19, 20, 0)), datetime(2026, 12, 20, 5, 0))
        # 11:30 p. m. local del 19 (04:30 UTC del 20) → la medianoche de esa misma noche (05:00 UTC del 20).
        self.assertEqual(H.medianoche_siguiente(datetime(2026, 12, 20, 4, 30)), datetime(2026, 12, 20, 5, 0))
        # Justo a la medianoche local: la de mañana.
        self.assertEqual(H.medianoche_siguiente(datetime(2026, 12, 20, 5, 0)), datetime(2026, 12, 21, 5, 0))

    def test_de_fabrica_igual_que_antes(self):
        self.assertEqual(self.ajustes.pausa_de('atender'), ('minutos', 120))
        self.assertEqual(self.ajustes.pausa_de('pasar'), ('minutos', 120), '«igual»: lo mismo que al atender')
        ahora = datetime(2026, 12, 19, 15, 0)
        self.assertEqual(self.ajustes.fin_de_pausa('atender', ahora), ahora + timedelta(minutes=120))
        self.ajustes.pausa_por_defecto_minutos = 0
        self.assertEqual(self.ajustes.pausa_de('atender')[0], 'hasta_devolver', '0 minutos = hasta que la devuelvan')
        self.assertFalse(self.ajustes.fin_de_pausa('atender', ahora))

    def test_hasta_que_lo_devuelvan_cuando_escribe_una_persona(self):
        self.ajustes.pausa_al_atender_modo = 'hasta_devolver'
        conv = self.conversacion()
        self.registrar('Hola, soy Yuli, ya le ayudo', autor='vendedora')
        self.assertEqual(conv.estado, 'humano')
        self.assertFalse(conv.pausada_hasta, 'sin fecha: hasta que la devuelvan')
        conv._normalizar_pausa()
        self.assertEqual(conv.estado, 'humano', 'el mantenimiento no la devuelve sola')
        self.assertFalse(conv._estado_para_worker()['bot_activo'])
        self.assertIsNone(conv._estado_para_worker()['pausada_hasta'])

    def test_el_resto_del_dia(self):
        self.ajustes.pausa_al_atender_modo = 'resto_del_dia'
        conv = self.conversacion()
        ahora = datetime(2026, 12, 19, 20, 0)   # 3:00 p. m. en Panamá
        with patch.object(fields.Datetime, 'now', return_value=ahora):
            self.registrar('Ya le paso el total', autor='vendedora')
        self.assertEqual(conv.pausada_hasta, datetime(2026, 12, 20, 5, 0))

    def test_al_pasar_aparte_de_al_atender(self):
        self.ajustes.write({'pausa_por_defecto_minutos': 15, 'pausa_al_pasar_modo': 'hasta_devolver'})
        conv = self.conversacion('Ya pagué, le mando el comprobante')
        conv._pasar_a_vendedora('Comprobante recibido: validar pago y despachar')
        self.assertEqual(conv.estado, 'humano')
        self.assertFalse(conv.pausada_hasta, 'al pasar un comprobante: hasta que la devuelvan')
        # Cuando una persona escribe después, se queda «hasta que la devuelvan» (no se acorta a 15 minutos).
        self.registrar('Recibido, ya lo validamos', autor='vendedora')
        self.assertFalse(conv.pausada_hasta)
        # Y al revés: una persona que toma una conversación del asistente calla 15 minutos.
        otra = self.conversacion('Hola', id_externo='50761230099')
        antes = fields.Datetime.now()
        self.registrar('Le atiendo yo', autor='vendedora', id_externo='50761230099')
        self.assertLessEqual(otra.pausada_hasta, fields.Datetime.now() + timedelta(minutes=15))
        self.assertGreaterEqual(otra.pausada_hasta, antes + timedelta(minutes=15) - timedelta(seconds=1))

    def test_config_del_worker(self):
        self.ajustes.write({'pausa_al_atender_modo': 'resto_del_dia', 'pausa_al_pasar_modo': 'minutos',
                            'pausa_al_pasar_minutos': 240})
        config = self.ajustes.como_json()
        self.assertEqual(config['pausa_al_atender'], {'modo': 'resto_del_dia', 'minutos': 0})
        self.assertEqual(config['pausa_al_pasar'], {'modo': 'minutos', 'minutos': 240})

    def test_minutos_fuera_de_rango(self):
        with self.assertRaises(ValidationError):
            self.ajustes.write({'pausa_al_pasar_minutos': -1})

    def test_mcp_ver_y_cambiar_solo_gerencia(self):
        ver = self.Herramientas.with_user(self.gerente).ejecutar('ver_pausa_del_asistente', {}, canal='mcp')
        self.assertTrue(ver['ok'], ver)
        self.assertEqual(ver['datos']['al_atender'], {'modo': 'minutos', 'minutos': 120, 'texto': '2 horas'})
        self.assertTrue(ver['datos']['al_pasar']['igual_que_al_atender'])
        for usuario in (self.vendedora, self.interno):
            self.assertFalse(self.Herramientas.with_user(usuario).ejecutar('ver_pausa_del_asistente', {})['ok'])
            self.assertFalse(self.Herramientas.with_user(usuario).ejecutar(
                'cambiar_pausa_del_asistente', {'al_atender': 'hasta_devolver'})['ok'])
        self.assertEqual(self.ajustes.pausa_al_atender_modo, 'minutos', 'quien no es de Gerencia no la cambia')

        cambio = self.Herramientas.with_user(self.gerente).ejecutar(
            'cambiar_pausa_del_asistente', {'al_atender': 'hasta_devolver', 'al_pasar': 'minutos',
                                            'al_pasar_minutos': 360}, canal='mcp')
        self.assertTrue(cambio['ok'], cambio)
        self.assertEqual((self.ajustes.pausa_al_atender_modo, self.ajustes.pausa_al_pasar_modo,
                          self.ajustes.pausa_al_pasar_minutos), ('hasta_devolver', 'minutos', 360))
        self.assertEqual(cambio['datos']['al_atender']['texto'], 'hasta que lo devuelvan')
        self.assertEqual(cambio['datos']['al_pasar']['texto'], '6 horas')
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'cambiar_pausa_del_asistente'),
                                                         ('estado', '=', 'hecha')], limit=1)
        self.assertEqual((accion.nivel, accion.create_uid), ('construccion', self.gerente))

    def test_mcp_valores_malos_no_cambian_nada(self):
        ejecutar = self.Herramientas.with_user(self.gerente).ejecutar
        self.assertIn('uno de', ejecutar('cambiar_pausa_del_asistente', {'al_atender': 'siempre'})['error'])
        self.assertIn('di cuántos', ejecutar('cambiar_pausa_del_asistente', {'al_atender': 'minutos'})['error'])
        self.assertIn('solo van con', ejecutar('cambiar_pausa_del_asistente',
                                               {'al_atender': 'hasta_devolver', 'al_atender_minutos': 5})['error'])
        self.assertIn('de 1 a', ejecutar('cambiar_pausa_del_asistente',
                                         {'al_atender': 'minutos', 'al_atender_minutos': 0})['error'])
        self.assertIn('pon también', ejecutar('cambiar_pausa_del_asistente', {'al_pasar_minutos': 30})['error'])
        self.assertFalse(ejecutar('cambiar_pausa_del_asistente', {})['ok'])
        self.assertEqual((self.ajustes.pausa_al_atender_modo, self.ajustes.pausa_por_defecto_minutos),
                         ('minutos', 120), 'un valor malo no cambia nada')
