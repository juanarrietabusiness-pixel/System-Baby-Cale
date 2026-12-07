"""Lo que un agente de IA nunca hace en las conversaciones (docs/AGENTES_IA.md, pedido del dueño 2026-12-07).

* No le escribe a quien pidió «No contactar», por ningún camino (el freno está en ``dcasa.mensaje.create``). Una nota
  interna sí (no sale al cliente) y una persona del equipo sigue contestando como siempre.
* No es del equipo del panel ni una vendedora: el reparto no le pasa clientes y no recibe los avisos de Gerencia.
"""
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import JuanCase


@tagged('post_install', '-at_install')
class TestAgentesEnConversaciones(JuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.agente = new_test_user(
            cls.env, login='conv_agente', name='Agente de prueba',
            groups='base.group_user,sales_team.group_sale_manager,dcasa_brian.group_agente_ia')
        cls.agente_vendedora = new_test_user(
            cls.env, login='conv_agente_vendedora', name='Agente vendedora de prueba',
            groups='base.group_user,sales_team.group_sale_salesman,dcasa_brian.group_agente_ia')

    def salientes(self, conv):
        return self.Mensaje.sudo().search([('conversacion_id', '=', conv.id), ('direccion', '=', 'saliente')])

    def test_no_le_escribe_a_quien_pidio_no_contactar(self):
        conv = self.conversacion()
        conv.partner_id.dcasa_no_contactar = True
        with self.assertRaisesRegex(UserError, 'No contactar'):
            conv.with_user(self.agente)._crear_mensaje_de_odoo('Hola, ¿sigue interesada?')
        with self.assertRaisesRegex(UserError, 'No contactar'):
            self.Conversacion.with_user(self.agente).enviar_respuesta(conv.id, 'Hola, ¿sigue interesada?')
        self.assertFalse(self.salientes(conv), 'no salió nada')
        # Una nota interna sí: no sale al cliente.
        nota, _creada = self.Mensaje.with_user(self.agente)._crear_si_no_existe({
            'conversacion_id': conv.id, 'id_mensaje': self.Mensaje._id_local(), 'direccion': 'interna',
            'tipo': 'nota', 'autor': 'vendedora', 'texto': 'Pidió que no le escribamos.', 'ts': fields.Datetime.now(),
            'origen': 'odoo', 'usuario_id': self.agente.id})
        self.assertTrue(nota)
        # Una persona del equipo le contesta como siempre (el freno es de los agentes).
        conv._crear_mensaje_de_odoo('Le respondo su consulta.', usuario=self.gerente)
        self.assertEqual(len(self.salientes(conv)), 1)

    def test_a_otro_cliente_si_le_escribe(self):
        conv = self.conversacion(id_externo='50760001111')
        self.assertFalse(conv.partner_id.dcasa_no_contactar)
        mensaje = conv.with_user(self.agente)._crear_mensaje_de_odoo('Hola, le escribo por su consulta.')
        self.assertEqual((mensaje.direccion, mensaje.usuario_id), ('saliente', self.agente))

    def test_no_es_del_equipo_ni_recibe_clientes_ni_avisos(self):
        Reparto = self.env['dcasa.reparto']
        equipo = self.Conversacion._usuarios_del_panel()
        self.assertIn(self.vendedora, equipo)
        self.assertIn(self.gerente, equipo)
        self.assertFalse((self.agente | self.agente_vendedora) & equipo)
        self.assertIn(self.vendedora, Reparto._vendedoras())
        self.assertNotIn(self.agente_vendedora, Reparto._vendedoras())
        self.assertIn(self.gerente, Reparto._gerencia_que_recibe_avisos())
        self.assertNotIn(self.agente, Reparto._gerencia_que_recibe_avisos())
