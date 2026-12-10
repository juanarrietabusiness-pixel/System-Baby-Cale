"""``enviar_factura_al_cliente`` y el comprobante por WhatsApp (revisión del 2026-12-10).

Una factura SIN pagar que se le manda a la clienta no es su comprobante de pago: no se marca como enviado, y al pagarse
el comprobante sale igual. Si el comprobante ya había salido, se avisa cuándo (sin frenar el envío). Datos inventados.
"""
from odoo import Command, fields
from odoo.tests import tagged

from .test_agentes_conversaciones_mcp import AgentesConversacionesCase


@tagged('post_install', '-at_install')
class TestFacturaAlClienteYComprobante(AgentesConversacionesCase):

    def factura_sin_pagar(self):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.conv.partner_id.id, 'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({'name': 'Cuna', 'quantity': 1, 'price_unit': 100.0,
                                                 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        return factura

    def mandar(self, factura):
        return self.propone_y_confirma('enviar_factura_al_cliente',
                                       {'conversacion': self.conv.id, 'factura': factura.name})[1]

    def test_la_factura_sin_pagar_no_cuenta_como_comprobante(self):
        factura = self.factura_sin_pagar()
        self.assertEqual(factura.payment_state, 'not_paid')
        datos = self.mandar(factura)
        self.assertEqual(datos['factura'], factura.name)
        self.assertEqual(len(self.salientes()), 1, 'sí se le mandó')
        self.assertFalse(factura.dcasa_comprobante_wa, 'pero no es su comprobante: al pagarse, sale igual')
        self.assertNotIn('aviso', datos)

    def test_la_factura_pagada_queda_como_comprobante_enviado(self):
        factura = self.factura_pagada()
        datos = self.mandar(factura)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        self.assertNotIn('aviso', datos, 'era la primera vez')

    def test_si_el_comprobante_ya_habia_salido_lo_avisa_y_lo_manda_igual(self):
        factura = self.factura_pagada()
        factura._dcasa_comprobante_wa_marcar('enviado')
        datos = self.mandar(factura)
        self.assertEqual(len(self.salientes()), 1, 'no se frena')
        self.assertIn(f'Su comprobante de pago de {factura.name} ya había salido por WhatsApp el ', datos['aviso'])
        self.assertIn('este es otro envío', datos['aviso'])
