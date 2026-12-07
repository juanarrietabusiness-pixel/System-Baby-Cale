"""Lo que un agente de IA nunca hace, cerrado en el SERVIDOR (docs/AGENTES_IA.md, pedido del dueño 2026-12-07).

Un agente de gerencia o administración tiene el rol Gerencia, que implica Caja y Vendedora. Aun así:

* nunca confirma un pago ni cobra (``_dcasa_puede_cobrar``, y la política de Brian cierra esas herramientas);
* nunca da descuentos por encima del tope: pasa por el tope aunque sea Gerencia y aunque corra en sudo; no aprueba ni
  rechaza un descuento ni recibe la clave para hacerlo;
* nunca borra ni edita el historial (``motivo_bloqueo``; ver también ``test_agentes_mcp.py``);
* nunca cuenta como Caja ni como persona (``_dcasa_solo_personas``): no tapa el aviso «nadie tiene Caja» ni recibe los
  avisos de un apartado de la tienda en línea;
* todo lo que escribe queda en la bitácora de Brian a su nombre.

«No contactar» está en ``dcasa_conversaciones`` (``test_agentes_ia.py``).
"""
from odoo import Command
from odoo.addons.dcasa_base.models.cobros import exigir_cobro
from odoo.addons.dcasa_brian.models.agentes import MENSAJE_DESCUENTOS, MENSAJE_HISTORIAL, MENSAJE_PAGOS
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

from .test_agentes_mcp import parchar, usuario_de

GERENCIA = 'dcasa_base.group_gerencia'
AGENTE = 'dcasa_brian.group_agente_ia'


@tagged('post_install', '-at_install')
class TestLoQueUnAgenteNuncaHace(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        parchar(cls)
        cls.env['ir.config_parameter'].sudo().set_param('dcasa.descuento_max_vendedora', '10')
        cls.agente = usuario_de(cls.env, 'nunca_agente', f'{GERENCIA},{AGENTE}')
        cls.gerente = usuario_de(cls.env, 'nunca_gerente', GERENCIA)
        cls.cama = cls.env['product.product'].create({'name': 'Cuna de prueba', 'list_price': 200.0})
        cls.cliente = cls.env['res.partner'].create({'name': 'Cliente de prueba (agentes)'})

    def orden(self, usuario):
        return self.env['sale.order'].with_user(usuario).create({
            'partner_id': self.cliente.id, 'order_line': [Command.create({'product_id': self.cama.id})]})

    # --- Pagos -----------------------------------------------------------------------------------------------

    def test_nunca_cobra_ni_confirma_un_pago(self):
        self.assertTrue(self.gerente._dcasa_puede_cobrar(), 'control: Gerencia (persona) sí cobra')
        self.assertFalse(self.agente._dcasa_puede_cobrar())
        exigir_cobro(self.env(user=self.gerente))
        with self.assertRaises(AccessError):
            exigir_cobro(self.env(user=self.agente))
        Agentes = self.env['brian.agentes']
        for nombre in ('registrar_pago', 'conciliar_movimiento', 'confirmar_pago', 'validar_comprobante'):
            self.assertEqual(Agentes.motivo_bloqueo({'nombre': nombre, 'nivel': 'sensible'}), MENSAJE_PAGOS, nombre)
        resultado = self.env['brian.herramientas'].with_user(self.agente).ejecutar('registrar_pago', {}, canal='mcp')
        self.assertFalse(resultado['ok'])

    # --- Descuentos ------------------------------------------------------------------------------------------

    def test_pasa_por_el_tope_aunque_sea_gerencia_y_corra_en_sudo(self):
        Linea = self.env['sale.order.line']
        self.assertTrue(Linea.with_user(self.gerente)._dcasa_sin_tope(), 'control: Gerencia (persona) no tiene tope')
        self.assertFalse(Linea.with_user(self.agente)._dcasa_sin_tope())
        self.assertFalse(Linea.with_user(self.agente).sudo()._dcasa_sin_tope())
        orden = self.orden(self.agente)
        orden.order_line.with_user(self.agente).write({'discount': 5.0})     # dentro del tope: sí
        with self.assertRaises(ValidationError):
            orden.order_line.with_user(self.agente).write({'discount': 50.0})
        with self.assertRaises(ValidationError):
            orden.order_line.with_user(self.agente).sudo().write({'discount': 50.0})
        self.assertEqual(orden.order_line.discount, 5.0, 'lo rechazado no se queda')
        orden.order_line.with_user(self.gerente).write({'discount': 50.0})   # una persona de Gerencia sí puede

    def test_un_descuento_mayor_lo_decide_una_persona(self):
        Autorizacion = self.env['dcasa.descuento.autorizacion']
        aprobadores = Autorizacion._aprobadores()
        self.assertIn(self.gerente, aprobadores)
        self.assertNotIn(self.agente, aprobadores, 'a un agente no se le manda la clave de un descuento')
        Autorizacion.with_user(self.gerente)._dcasa_exigir_gerencia()
        with self.assertRaises(AccessError):
            Autorizacion.with_user(self.agente).action_aprobar()
        with self.assertRaises(AccessError):
            Autorizacion.with_user(self.agente).sudo().action_rechazar()
        Agentes = self.env['brian.agentes']
        for nombre in ('decidir_descuento', 'aplicar_descuento_con_clave', 'autorizar_descuento', 'dar_un_descuento'):
            self.assertEqual(Agentes.motivo_bloqueo({'nombre': nombre, 'nivel': 'sensible'}), MENSAJE_DESCUENTOS,
                             nombre)
        # Pedirlo a Gerencia sí: es lo que hace una vendedora con tope.
        self.assertEqual(Agentes.motivo_bloqueo({'nombre': 'pedir_descuento_a_gerencia', 'nivel': 'construccion'}),
                         '')
        for nombre in ('decidir_descuento', 'aplicar_descuento_con_clave'):
            self.assertFalse(
                self.env['brian.herramientas'].with_user(self.agente).ejecutar(nombre, {}, canal='mcp')['ok'], nombre)

    # --- Historial -------------------------------------------------------------------------------------------

    def test_nunca_borra_ni_edita_el_historial(self):
        Agentes = self.env['brian.agentes']
        for nombre in ('eliminar_mensaje', 'borrar_historial', 'editar_factura', 'anular_movimiento'):
            self.assertEqual(Agentes.motivo_bloqueo({'nombre': nombre, 'nivel': 'construccion'}), MENSAJE_HISTORIAL,
                             nombre)
        for modelo in ('brian.accion', 'brian.agente.ia.evento', 'account.move', 'dcasa.movimiento'):
            self.assertEqual(Agentes.motivo_bloqueo({'nombre': 'ordenar_cosas', 'nivel': 'construccion'},
                                                    {'modelo': modelo}), MENSAJE_HISTORIAL, modelo)
        # Y por el ORM su propio libro tampoco: lo escribe solo el sistema.
        with self.assertRaises(AccessError):
            self.env['brian.agente.ia.evento'].with_user(self.agente).create({'tipo': 'creado', 'detalle': 'falso'})

    # --- No es Caja ni una persona ---------------------------------------------------------------------------

    def test_no_cuenta_como_caja_ni_como_persona(self):
        Usuarios = self.env['res.users']
        self.assertEqual((self.agente | self.gerente)._dcasa_solo_personas(), self.gerente)
        # Sin nadie de Caja (fuera de Gerencia), un agente con Caja no tapa el aviso: sigue diciendo que no hay nadie.
        caja = self.env.ref('dcasa_base.group_caja')
        gerencia = self.env.ref(GERENCIA)
        Usuarios.sudo().search([('share', '=', False), ('all_group_ids', 'in', caja.ids)]).filtered(
            lambda u: gerencia not in u.all_group_ids).write({'active': False})
        agente_de_caja = usuario_de(self.env, 'nunca_agente_caja', f'dcasa_base.group_caja,{AGENTE}')
        self.assertFalse(agente_de_caja._dcasa_puede_cobrar())
        with self.assertLogs('odoo.addons.dcasa_base.models.res_users', 'WARNING'):
            self.assertTrue(Usuarios._dcasa_avisar_si_nadie_tiene_caja())
        # El aviso de un apartado sin vendedora va a personas: con nadie en Caja, a Gerencia, pero no a los agentes.
        atienden = self.env['sale.order']._dcasa_atienden_lo_sin_vendedora()
        self.assertIn(self.gerente, atienden)
        self.assertFalse((self.agente | agente_de_caja) & atienden)
        persona_de_caja = usuario_de(self.env, 'nunca_persona_caja', 'dcasa_base.group_caja')
        self.assertFalse(Usuarios._dcasa_avisar_si_nadie_tiene_caja())
        self.assertEqual(self.env['sale.order']._dcasa_atienden_lo_sin_vendedora(), persona_de_caja)

    # --- La bitácora -----------------------------------------------------------------------------------------

    def test_lo_que_escribe_queda_en_la_bitacora_a_su_nombre(self):
        resultado = self.env['brian.herramientas'].with_user(self.agente).ejecutar(
            'prueba_ag_construir', {'nombre': 'Contacto del agente'}, canal='mcp')
        self.assertTrue(resultado['ok'], resultado)
        accion = self.env['brian.accion'].search([('herramienta', '=', 'prueba_ag_construir')],
                                                 order='id desc', limit=1)
        self.assertEqual((accion.usuario_id, accion.agente, accion.canal, accion.estado),
                         (self.agente, True, 'mcp', 'hecha'))
        contacto = self.env['res.partner'].browse(resultado['datos']['id'])
        self.assertEqual(contacto.create_uid, self.agente)
