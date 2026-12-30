"""Quién saca el enlace único: el asistente por su chat, Conversaciones, Brian y la Zona de Ataque. Todos dan el mismo.
Los datos bancarios siguen pidiendo la casa antes. Datos inventados."""
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_conversaciones.tests.common import respuesta_http
from odoo.addons.dcasa_conversaciones.tests.test_cierre_envio import TARJETA
from odoo.addons.dcasa_conversaciones.tests.test_pago_transferencia import DATOS
from odoo.addons.dcasa_ubicacion.tests.common import CERCA
from odoo.addons.dcasa_zona_ataque.models.reglas import COTIZACION
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import VETADO, CompraCase


@tagged('post_install', '-at_install')
class TestElAsistente(CompraCase):

    def setUp(self):
        super().setUp()
        self.startPatcher(patch(TARJETA, return_value=True))
        self.ajustes.datos_transferencia = DATOS

    def test_manda_un_solo_enlace_sin_el_del_mapa(self):
        for herramienta in ('enlace_de_pago', 'pagar_con_tarjeta'):
            datos = self.salida(herramienta, {})
            self.assertIn(datos['estado'], ('listo', 'ok'), datos)
            self.assertIn('/mi-compra/', datos['enlace'])
            self.assertNotIn('/u/', self.crudo(datos))
            self.assertIn(datos['enlace'], datos['frase_para_el_cliente'])
        self.assertIn('una sola vez', datos['frase_para_el_cliente'])
        self.assertFalse(self.orden._has_to_be_paid(), 'pero sin su casa no se paga')

    def test_no_recibe_ningun_dato_de_la_clienta(self):
        self.llenar()
        datos = self.crudo(self.salida('enlace_de_pago', {}))
        for privado in ('8-765-1234', 'rosa.prueba', 'portón'):
            self.assertNotIn(privado, datos)
        self.assertNotIn('una sola vez', datos, 'a quien ya tiene todo no se le habla de llenar datos')

    def test_los_datos_bancarios_siguen_pidiendo_la_casa(self):
        datos = self.salida('datos_de_transferencia', {})
        self.assertEqual(datos['estado'], 'falta_ubicacion', datos)
        self.assertIn('/u/', datos['frase_para_el_cliente'])

    def test_a_un_lugar_vetado_no_da_con_que_pagar(self):
        with patch(VETADO, return_value='Isla Inventada'):
            for herramienta in ('enlace_de_pago', 'pagar_con_tarjeta'):
                datos = self.salida(herramienta, {})
                self.assertEqual(datos['estado'], 'lugar_sin_envio')
                self.assertNotIn('/mi-compra/', self.crudo(datos))
                self.assertIn('Isla Inventada', datos['instruccion'])

    def test_apagado_vuelve_a_pedir_la_casa_antes(self):
        self.ajustes.un_solo_enlace = False
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'falta_ubicacion')

    def test_la_casa_que_mando_por_el_chat_ya_esta_en_el_enlace(self):
        self.cliente._dcasa_poner_ubicacion(*CERCA, 'whatsapp', confirmada=True)
        self.salida('enlace_de_pago', {})
        self.assertNotIn('casa', self.orden._dcasa_compra_faltan())
        self.assertIn('confirmar', self.orden._dcasa_compra_faltan(), 'y aun así la confirma')

    def test_el_recordatorio_y_el_ultimo_aviso_llevan_el_mismo(self):
        enlace = self.sacar()
        self.assertIn(enlace, self.orden._dcasa_como_pagar('$60.00', enlace))
        self.assertIn('confirma su dirección', self.orden._dcasa_como_pagar('$60.00', enlace))


@tagged('post_install', '-at_install')
class TestElEquipo(CompraCase):

    def setUp(self):
        super().setUp()
        self.worker = self.configurar_worker()
        self.worker.side_effect = lambda *a, **k: respuesta_http({'ok': True, 'id_mensaje': 'wamid.compra.1'})
        self.orden.user_id = self.vendedora
        self.conv.sudo().asignada_a = self.vendedora
        self.Caso = self.env['dcasa.za.caso']
        Casos = self.Caso.sudo()
        self.caso = Casos.search([('partner_id', '=', self.cliente.id)], limit=1) \
            or Casos.create({'partner_id': self.cliente.id, 'motivo': COTIZACION, 'desde': fields.Datetime.now()})
        self.caso.write({'orden_id': self.orden.id, 'conversacion_id': self.conv.id, 'estado': 'abierto',
                         'persona_id': self.vendedora.id})

    def test_conversaciones_lo_copia_y_lo_manda(self):
        Panel = self.env['dcasa.conversacion'].with_user(self.vendedora)
        fila = next(f for f in Panel.ordenes_para_enlace(self.conv.id)['ordenes'] if f['id'] == self.orden.id)
        self.assertTrue(fila['unico'])
        self.assertIn('su casa en el mapa', fila['completa'])
        self.assertNotIn('correo', ' '.join(fila['avisos']), 'lo pide la página')
        r = Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)
        self.assertIn('/mi-compra/', r['enlace'])
        self.assertIn('una sola vez', r['texto'])
        self.assertTrue(Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)['ya_estaba'])

    def test_brian_da_el_mismo(self):
        r = self.env['brian.herramientas'].with_user(self.vendedora)._h_sacar_enlace_de_pago_en_linea(self.orden.name)
        self.assertEqual(r['enlace'], self.sacar())

    def test_la_zona_lo_copia_y_lo_manda_por_el_chat(self):
        Zona = self.Caso.with_user(self.vendedora)
        self.assertTrue(Zona.panel()['enlace_pago'])
        r = Zona.enlace_para_pagar(self.caso.id)
        self.assertEqual((r['enlace'], r['enviado']), (self.sacar(), False))
        r = Zona.enlace_para_pagar(self.caso.id, enviar=True)
        self.assertTrue(self.conv.mensaje_ids.filtered(lambda m: r['enlace'] in (m.texto or '')))
        self.assertTrue(Zona.enlace_para_pagar(self.caso.id, enviar=True)['ya_estaba'])

    def test_la_zona_sin_chat_solo_lo_copia(self):
        self.caso.conversacion_id = False
        Zona = self.Caso.with_user(self.vendedora)
        self.assertIn('/mi-compra/', Zona.enlace_para_pagar(self.caso.id)['texto'])
        with self.assertRaisesRegex(UserError, 'no tiene un chat'):
            Zona.enlace_para_pagar(self.caso.id, enviar=True)
        self.caso.orden_id = False
        with self.assertRaisesRegex(UserError, 'cotización por pagar'):
            Zona.enlace_para_pagar(self.caso.id)

    def test_la_zona_respeta_el_interruptor_del_enlace(self):
        self.ajustes.enlace_linea_activo = False
        Zona = self.Caso.with_user(self.vendedora)
        self.assertFalse(Zona.panel()['enlace_pago'])
        with self.assertRaises(AccessError):
            Zona.enlace_para_pagar(self.caso.id)
        self.caso.conversacion_id = False
        with self.assertRaises(AccessError):
            Zona.enlace_para_pagar(self.caso.id)
