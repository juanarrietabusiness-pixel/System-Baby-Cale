"""Las casillas de los mensajes que el asistente manda solo (docs/PLAN_INTERRUPTORES.md; el dueño, 2026-12-11: «No
queremos que se mande solo»; 2026-12-14: «por defecto deben estar activados»).

* «Mandar solo el comprobante de pago por WhatsApp»: encendida de fábrica (también en una base que ya existía). Apagada,
  el mantenimiento no manda nada y «Pago correcto» sí. Al volver a encenderla, lo pagado mientras estuvo apagada no
  sale de golpe.
* ``ver_mensajes_automaticos`` y ``cambiar_mensajes_automaticos`` (Brian y MCP), solo Gerencia, como
  ``cambiar_recordatorio_de_pago``. Datos inventados.
"""
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from ..models.comprobante_whatsapp import CLAVE_DESDE
from .test_comprobante_whatsapp import ComprobanteCase


@tagged('post_install', '-at_install')
class TestComprobanteAutomatico(ComprobanteCase):

    def test_encendida_de_fabrica_tambien_en_una_base_que_ya_existia(self):
        self.assertTrue(self.ajustes.comprobante_automatico)
        campo = self.ajustes._fields['comprobante_automatico']
        self.assertTrue(campo.default(self.ajustes), 'de fábrica, encendida (el dueño, 2026-12-14)')
        self.assertTrue(campo.tracking, 'cada cambio queda en el historial')
        # Una base de antes: al actualizar, la columna nueva nace vacía y Odoo la llena con el valor de fábrica.
        self.env.cr.execute('UPDATE dcasa_juan_ajustes SET comprobante_automatico = NULL')
        self.ajustes.invalidate_recordset(['comprobante_automatico'])
        self.assertFalse(self.ajustes.comprobante_automatico)
        self.env['dcasa.juan.ajustes']._init_column('comprobante_automatico')
        self.ajustes.invalidate_recordset(['comprobante_automatico'])
        self.assertTrue(self.ajustes.comprobante_automatico)

    def test_esta_en_ajustes_de_juan_junto_al_recordatorio(self):
        arch = self.env['dcasa.juan.ajustes'].get_view(
            self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form').id, 'form')['arch']
        self.assertIn('name="comprobante_automatico"', arch)
        self.assertLess(arch.index('name="recordatorio_pago_minutos"'), arch.index('name="comprobante_automatico"'))

    def test_apagada_el_mantenimiento_no_manda_nada(self):
        self.configurar_worker()
        self.desde_ayer()
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.hace_rato(factura)
        self.ajustes.comprobante_automatico = False
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())
        self.assertFalse(factura.dcasa_comprobante_wa, 'no la marca: no se intentó')
        self.assertIn('está apagado en Ajustes de Juan', self.env['brian.herramientas'].sudo()._b_resumen_factura(
            factura)['comprobante_por_whatsapp'], 'Brian y el MCP dicen por qué no salió')

    def test_apagada_pago_correcto_si_lo_manda(self):
        self.ajustes.comprobante_automatico = False
        self.cotizacion(envio=False)
        validacion = self.traspaso()
        self.assertTrue(self.tocar(validacion)['ok'])
        self.assertEqual(validacion.factura_id.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(len(self.comprobantes()), 1, 'lo dispara una persona: sale')

    def test_al_volver_a_encenderla_lo_de_mientras_no_sale_de_golpe(self):
        self.configurar_worker()
        self.desde_ayer()
        Param = self.env['ir.config_parameter'].sudo()
        self.ajustes.comprobante_automatico = False
        vieja = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.hace_rato(vieja, minutos=10)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        antes = fields.Datetime.now()
        self.ajustes.comprobante_automatico = True
        self.assertGreaterEqual(fields.Datetime.from_string(Param.get_param(CLAVE_DESDE)),
                                antes.replace(microsecond=0), 'cuenta desde que se encendió')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0,
                         'la pagada mientras estuvo apagada no sale de golpe')
        self.assertFalse(self.comprobantes())
        # Lo nuevo sí: una factura de después de encenderla.
        Param.set_param(CLAVE_DESDE, fields.Datetime.to_string(fields.Datetime.now() - timedelta(minutes=8)))
        self.cotizar({'codigo': 'ZZ-MESA'}, aparte=True)
        nueva = self.facturar_y_cobrar_a_mano(self.ordenes()[-1])
        self.hace_rato(nueva)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        self.assertEqual(nueva.dcasa_comprobante_wa, 'enviado')
        self.assertFalse(vieja.dcasa_comprobante_wa)

    def test_guardarla_encendida_otra_vez_no_mueve_desde_cuando(self):
        Param = self.env['ir.config_parameter'].sudo()
        self.desde_ayer()
        desde = Param.get_param(CLAVE_DESDE)
        self.ajustes.write({'comprobante_automatico': True, 'recordatorio_pago_minutos': 80})
        self.assertEqual(Param.get_param(CLAVE_DESDE), desde, 'ya estaba encendida: nada cambia')


@tagged('post_install', '-at_install')
class TestMensajesAutomaticosPorBrian(ComprobanteCase):

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.gerente)

    def mensajes(self, datos):
        return {m['mensaje']: m for m in datos['mensajes']}

    def test_ver_dice_cuales_salen_solos_y_si_estan_encendidos(self):
        self.ajustes.recordatorio_pago_activo = False
        respuesta = self.brian().ejecutar('ver_mensajes_automaticos', {}, canal='mcp')
        self.assertTrue(respuesta['ok'], respuesta)
        mensajes = self.mensajes(respuesta['datos'])
        self.assertTrue({'comprobante', 'recordatorio_pago', 'recompra'} <= set(mensajes), mensajes)
        comprobante = mensajes['comprobante']
        self.assertEqual((comprobante['encendido'], comprobante['casilla']),
                         (True, 'Mandar solo el comprobante de pago por WhatsApp'))
        self.assertIn('«Pago correcto»', comprobante['si_esta_apagado'])
        self.assertIs(mensajes['recordatorio_pago']['encendido'], False)
        self.assertIn(str(self.ajustes.recordatorio_pago_minutos), mensajes['recordatorio_pago']['cuando_sale'])
        self.assertIn('seguimientos', respuesta['datos']['otros'])
        self.assertIn('cambiar_mensajes_automaticos', respuesta['datos']['como_cambiarlo'])
        self.assertFalse(self.mensajes_del_bot(), 'ver no escribe nada')

    def test_cambiar_prende_y_apaga_y_queda_auditado(self):
        hecho = self.brian().ejecutar('cambiar_mensajes_automaticos', {'mensaje': 'comprobante', 'activo': False},
                                      canal='mcp')
        self.assertTrue(hecho['ok'], hecho)
        self.assertFalse(self.ajustes.comprobante_automatico)
        self.assertTrue(hecho['datos']['cambiado'])
        self.assertIn('quedó apagado', hecho['datos']['resultado'])
        self.assertIs(self.mensajes(hecho['datos'])['comprobante']['encendido'], False)
        otra_vez = self.brian().ejecutar('cambiar_mensajes_automaticos', {'mensaje': 'comprobante', 'activo': 'false'})
        self.assertTrue(otra_vez['ok'], otra_vez)
        self.assertFalse(otra_vez['datos']['cambiado'])
        self.assertIn('ya estaba apagado', otra_vez['datos']['resultado'])
        self.assertTrue(self.brian().ejecutar('cambiar_mensajes_automaticos',
                                              {'mensaje': 'recordatorio_pago', 'activo': False})['ok'])
        self.assertFalse(self.ajustes.recordatorio_pago_activo)
        self.assertTrue(self.brian().ejecutar('cambiar_mensajes_automaticos',
                                              {'mensaje': 'comprobante', 'activo': True})['ok'])
        self.assertTrue(self.ajustes.comprobante_automatico)
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'cambiar_mensajes_automaticos'),
                                                         ('estado', '=', 'hecha')], order='id desc', limit=1)
        self.assertEqual((accion.nivel, accion.create_uid), ('construccion', self.gerente))
        self.env.cr.precommit.run()   # el historial se escribe al cerrar la transacción
        historial = ' '.join(self.ajustes.message_ids.tracking_value_ids.mapped('field_id.field_description'))
        self.assertIn('Mandar solo el comprobante de pago por WhatsApp', historial, 'queda en el historial')

    def test_lo_que_no_entiende_no_cambia_nada(self):
        for malo in ({'mensaje': 'todos', 'activo': False}, {'mensaje': 'comprobante', 'activo': 'tal vez'},
                     {'mensaje': 'comprobante'}, {'activo': False}, {}):
            with self.subTest(argumentos=malo):
                self.assertFalse(self.brian().ejecutar('cambiar_mensajes_automaticos', malo)['ok'])
        self.assertTrue(self.ajustes.comprobante_automatico)

    def test_solo_gerencia(self):
        catalogo = {h['name']: h for h in self.brian().catalogo()}
        self.assertEqual(catalogo['ver_mensajes_automaticos']['nivel'], 'lectura')
        self.assertEqual(catalogo['cambiar_mensajes_automaticos']['nivel'], 'construccion')
        for usuario in (self.vendedora, self.interno, self.juan):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertFalse({'ver_mensajes_automaticos', 'cambiar_mensajes_automaticos'} & nombres, usuario.login)
            self.assertFalse(self.brian(usuario).ejecutar('ver_mensajes_automaticos', {})['ok'])
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_mensajes_automaticos',
                                                          {'mensaje': 'comprobante', 'activo': False})['ok'])
        self.assertTrue(self.ajustes.comprobante_automatico)
