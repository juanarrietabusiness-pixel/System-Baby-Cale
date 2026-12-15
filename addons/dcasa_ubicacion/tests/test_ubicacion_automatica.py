"""«Pedir la ubicación sola al confirmar» en Ajustes de Juan (docs/PLAN_INTERRUPTORES.md; el dueño, 2026-12-11: «No
queremos que se mande solo»; 2026-12-14: «por defecto deben estar activados»).

Encendida (de fábrica, también en una base que ya existía): igual que siempre. Apagada: al confirmar no se le escribe a
la clienta y queda el pendiente para la vendedora. Lo que dispara una persona (el botón, Brian) sigue igual. Por Brian
y el MCP se ve y se cambia con las herramientas de los mensajes automáticos. Datos inventados."""
from odoo.tests import tagged

from .test_avisos import AvisosCase


@tagged('post_install', '-at_install')
class TestUbicacionAutomatica(AvisosCase):

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente)

    def test_encendida_de_fabrica_tambien_en_una_base_que_ya_existia(self):
        self.assertTrue(self.ajustes.ubicacion_automatica)
        campo = self.ajustes._fields['ubicacion_automatica']
        self.assertTrue(campo.default(self.ajustes), 'de fábrica, encendida (el dueño, 2026-12-14)')
        self.assertTrue(campo.tracking, 'cada cambio queda en el historial')
        self.env.cr.execute('UPDATE dcasa_juan_ajustes SET ubicacion_automatica = NULL')
        self.ajustes.invalidate_recordset(['ubicacion_automatica'])
        self.assertFalse(self.ajustes.ubicacion_automatica)
        self.env['dcasa.juan.ajustes']._init_column('ubicacion_automatica')
        self.ajustes.invalidate_recordset(['ubicacion_automatica'])
        self.assertTrue(self.ajustes.ubicacion_automatica)

    def test_esta_en_ajustes_de_juan_junto_al_comprobante(self):
        arch = self.env['dcasa.juan.ajustes'].get_view(
            self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form').id, 'form')['arch']
        self.assertIn('name="ubicacion_automatica"', arch)
        self.assertLess(arch.index('name="comprobante_automatico"'), arch.index('name="ubicacion_automatica"'))

    def test_encendida_le_escribe_como_siempre(self):
        conv = self.conversacion(id_externo='50761238001')
        self.configurar_worker()
        orden = self.venta(conv.partner_id)
        orden.action_confirm()
        (mensaje,) = self.del_bot(conv)
        self.assertTrue(mensaje.texto.startswith('🛍️ ¡Gracias por su compra!'))
        self.assertFalse(self.pendientes(orden))

    def test_apagada_no_le_escribe_y_queda_el_pendiente(self):
        self.ajustes.ubicacion_automatica = False
        conv = self.conversacion(id_externo='50761238002')
        self.configurar_worker()
        orden = self.venta(conv.partner_id)
        orden.action_confirm()
        self.assertEqual(orden.state, 'sale', 'la venta se confirma igual')
        self.assertFalse(self.del_bot(conv), 'no le escribe sola')
        self.assertFalse(self.Enlace.search([('orden_id', '=', orden.id)]), 'ni arma un enlace')
        self.assertTrue(orden.dcasa_ubic_pedida_el, 'una vez por venta')
        pendiente = self.pendientes(orden)
        self.assertEqual(len(pendiente), 1)
        self.assertEqual((pendiente.user_id, pendiente.summary),
                         (self.vendedora_avisos, '📍 Pedirle la ubicación de entrega'))
        self.assertIn('Pedir la ubicación sola al confirmar', str(pendiente.note))
        self.assertIn('Pedir ubicación por WhatsApp', str(pendiente.note))
        orden.invalidate_recordset(['dcasa_falta_punto'])
        self.assertTrue(orden.dcasa_falta_punto, 'el botón «📲 Pedir ubicación por WhatsApp» sigue en la venta')
        # Una sola vez por venta, aunque se vuelva a intentar.
        orden._dcasa_pedir_ubicacion_al_confirmar()
        self.assertEqual(len(self.pendientes(orden)), 1)
        # Lo que dispara una persona sigue igual: el botón abre WhatsApp y Brian se lo escribe por el chat.
        accion = orden.with_user(self.vendedora_avisos).action_dcasa_pedir_ubicacion_whatsapp()
        self.assertTrue(accion['url'].startswith('https://api.whatsapp.com/send?phone=50761238002&text='))
        self.assertEqual(orden._dcasa_pedir_ubicacion()['como'], 'chat')
        self.assertEqual(len(self.del_bot(conv)), 1)

    def test_apagada_no_toca_lo_que_no_va_a_domicilio(self):
        self.ajustes.ubicacion_automatica = False
        orden = self.venta(self.clienta, con_envio=False)
        orden.action_confirm()
        self.assertFalse(orden.dcasa_ubic_pedida_el)
        self.assertFalse(self.pendientes(orden))

    def test_se_ve_y_se_cambia_por_brian_y_mcp(self):
        respuesta = self.brian().ejecutar('ver_mensajes_automaticos', {}, canal='mcp')
        self.assertTrue(respuesta['ok'], respuesta)
        mensajes = respuesta['datos']['mensajes']
        self.assertEqual(mensajes[0]['mensaje'], 'mapa', 'el del mapa va primero')
        self.assertEqual((mensajes[0]['casilla'], mensajes[0]['encendido']),
                         ('Pedir la ubicación sola al confirmar', True))
        self.assertIn('Pedirle la ubicación de entrega', mensajes[0]['si_esta_apagado'])
        hecho = self.brian().ejecutar('cambiar_mensajes_automaticos', {'mensaje': 'mapa', 'activo': False},
                                      canal='mcp')
        self.assertTrue(hecho['ok'], hecho)
        self.assertFalse(self.ajustes.ubicacion_automatica)
        self.assertIn('quedó apagado', hecho['datos']['resultado'])
        for usuario in (self.vendedora_avisos, self.interno):
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_mensajes_automaticos',
                                                          {'mensaje': 'mapa', 'activo': True})['ok'])
        self.assertFalse(self.ajustes.ubicacion_automatica)
        self.assertTrue(self.brian().ejecutar('cambiar_mensajes_automaticos', {'mensaje': 'mapa', 'activo': True})[
            'ok'])
        self.assertTrue(self.ajustes.ubicacion_automatica)
