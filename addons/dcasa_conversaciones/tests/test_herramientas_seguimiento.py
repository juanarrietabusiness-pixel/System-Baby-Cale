"""Brian/MCP: ver, apagar y prender los seguimientos (Ajustes de Juan › Seguimiento; pedido del dueño, 2026-12-17)."""
from odoo.tests import tagged

from .common import JuanCase


@tagged('post_install', '-at_install')
class TestHerramientasSeguimiento(JuanCase):

    def setUp(self):
        super().setUp()
        self.Herramientas = self.env['brian.herramientas']
        self.ajustes = self.env['dcasa.juan.ajustes'].obtener()

    def test_ver_y_cambiar_solo_gerencia(self):
        respuesta = self.Herramientas.with_user(self.gerente).ejecutar('ver_seguimientos', {}, canal='mcp')
        self.assertTrue(respuesta['ok'], respuesta)
        datos = respuesta['datos']
        self.assertEqual((datos['encendidos'], datos['maximo']), (True, self.ajustes.seguimiento_maximo))
        self.assertIn('0 los apaga', datos['reglas'])
        for usuario in (self.vendedora, self.interno):
            self.assertFalse(self.Herramientas.with_user(usuario).ejecutar('ver_seguimientos', {})['ok'])
            self.assertFalse(self.Herramientas.with_user(usuario).ejecutar('cambiar_seguimientos', {'maximo': 0})['ok'])
        self.assertEqual(self.ajustes.seguimiento_maximo, 2, 'quien no es de Gerencia no los apaga')

    def test_apagar_prender_y_ajustar(self):
        cambio = self.Herramientas.with_user(self.gerente).ejecutar('cambiar_seguimientos', {'maximo': 0}, canal='mcp')
        self.assertTrue(cambio['ok'], cambio)
        self.assertEqual(self.ajustes.seguimiento_maximo, 0)
        self.assertFalse(cambio['datos']['encendidos'])
        conv = self.conversacion('Hola, ¿tienen pañales?', id_externo='50761230017')
        self.assertEqual(conv._motivo_sin_seguimiento(), 'el seguimiento está apagado')

        cambio = self.Herramientas.with_user(self.gerente).ejecutar(
            'cambiar_seguimientos', {'maximo': 2, 'primero_horas': 3, 'segundo_dias': 4.5,
                                     'solo_horario_laboral': False, 'atraso_maximo_horas': 12}, canal='mcp')
        self.assertTrue(cambio['ok'], cambio)
        self.assertEqual(
            (self.ajustes.seguimiento_maximo, self.ajustes.seguimiento_primero_horas,
             self.ajustes.seguimiento_segundo_dias, self.ajustes.seguimiento_solo_horario_laboral,
             self.ajustes.seguimiento_atraso_maximo_horas),
            (2, 3.0, 4.5, False, 12))
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'cambiar_seguimientos'),
                                                         ('estado', '=', 'hecha')], limit=1)
        self.assertEqual((accion.nivel, accion.create_uid), ('construccion', self.gerente))

    def test_valores_fuera_de_rango(self):
        ejecutar = self.Herramientas.with_user(self.gerente).ejecutar
        self.assertIn('0 (apagados), 1 o 2', ejecutar('cambiar_seguimientos', {'maximo': 3})['error'])
        self.assertIn('0 (apagados), 1 o 2', ejecutar('cambiar_seguimientos', {'maximo': True})['error'])
        self.assertIn('de 0 a', ejecutar('cambiar_seguimientos', {'primero_horas': -1})['error'])
        self.assertIn('de 0 a 72', ejecutar('cambiar_seguimientos', {'atraso_maximo_horas': 100})['error'])
        self.assertFalse(ejecutar('cambiar_seguimientos', {})['ok'])
        self.assertEqual(self.ajustes.seguimiento_maximo, 2, 'un valor malo no cambia nada')
