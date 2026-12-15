"""«Pago correcto» y «Pagar solo al motorizado» (el dueño, 2026-12-14).

Si Bodega despachó antes de que se validara el pago (al despachar aún no había factura con el envío), «Pago correcto»
le paga solo el envío al motorizado al terminar de facturar y cobrar, con el interruptor encendido: se paga con lo que
pase de segundo. Apagado, nada cambia. Un fallo al pagarle nunca deshace «Pago correcto». Datos inventados.
"""
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .test_pago_validacion import PagoCase


@tagged('post_install', '-at_install')
class TestPagoCorrectoPagaAlMotorizado(PagoCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contadora = new_test_user(cls.env, login='cont_pago_moto', name='Contadora Pago Moto',
                                      groups='base.group_user,account.group_account_user')
        cls.bodega = new_test_user(cls.env, login='bod_pago_moto', name='Bodega Pago Moto',
                                   groups='base.group_user,stock.group_stock_user')
        cls.cuenta = cls.env['account.account'].create({
            'code': 'ZZ2198', 'name': 'Envíos por pagar al motorizado (prueba)', 'account_type': 'liability_current'})
        cls.motorizado = cls.env['res.partner'].create({'name': 'Motorizado Pago Inventado'})
        cls.diario = cls.env['account.journal'].search(
            [('type', '=', 'cash'), ('company_id', '=', cls.env.company.id)], limit=1)

    def poner_ajustes(self, pagar_solo=True):
        asistente = self.env['dcasa.envio.motorizado.ajustes'].with_user(self.contadora).create({
            'cuenta_id': self.cuenta.id, 'motorizado_id': self.motorizado.id, 'diario_id': self.diario.id,
            'pagar_solo': pagar_solo})
        asistente.action_guardar()

    def despachar_antes_del_pago(self):
        """La cotización con envío, el comprobante por validar, y Bodega despacha antes de «Pago correcto»."""
        orden = self.cotizacion()
        validacion = self.traspaso()
        self.assertEqual(validacion.orden_id, orden)
        orden.action_confirm()
        entrega = orden.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing').with_user(self.bodega)
        entrega.action_assign()
        for movimiento in entrega.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        entrega.move_ids.picked = True
        entrega.with_context(skip_backorder=True).button_validate()
        self.assertEqual(entrega.state, 'done')
        return orden, validacion

    def por_pagar(self, orden):
        return self.env['dcasa.envio.motorizado'].search([('orden_id', '=', orden.id)])

    def test_encendido_pago_correcto_le_paga_al_motorizado_si_ya_salio(self):
        self.poner_ajustes()
        orden, validacion = self.despachar_antes_del_pago()
        self.assertFalse(self.por_pagar(orden), 'al despachar no había factura: nada que pagar todavía')
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        registro = self.por_pagar(orden)
        self.assertEqual((registro.estado, registro.automatico, registro.pagado_por), ('pagado', True,
                                                                                       self.contadora))
        self.assertAlmostEqual(registro.monto, 45.0, places=2)
        self.assertEqual(registro.factura_id.create_uid, self.contadora, 'a nombre de quien lo encendió')
        self.assertIn('se le pagó solo al motorizado', r['texto'])
        accion = self.env['brian.accion'].search([('herramienta', '=', 'pagar_envio_al_motorizado')])
        self.assertEqual((accion.estado, accion.canal, accion.create_uid), ('hecha', 'sistema', self.contadora))
        # Si vuelve a correr (un aviso repetido), no paga otra vez.
        self.assertEqual(validacion._pagar_solo_al_motorizado(orden), [])
        self.assertEqual(len(self.env['account.move'].search([('move_type', '=', 'in_invoice'),
                                                               ('partner_id', '=', self.motorizado.id)])), 1)

    def test_apagado_pago_correcto_no_le_paga_al_motorizado(self):
        self.poner_ajustes(pagar_solo=False)
        orden, validacion = self.despachar_antes_del_pago()
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertFalse(self.por_pagar(orden), 'apagado, como siempre: se paga con Brian o el botón')
        self.assertNotIn('motorizado', r['texto'])

    def test_si_no_se_le_puede_pagar_pago_correcto_sigue_y_llega_la_tarjeta(self):
        self.poner_ajustes()
        self.Enlace.create({'user_id': self.contadora.id, 'chat_id': '5551077'})
        orden, validacion = self.despachar_antes_del_pago()
        Motorizado = type(self.env['dcasa.envio.motorizado'])
        with patch.object(Motorizado, '_pagar', side_effect=UserError('El periodo está cerrado (prueba).')):
            r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertEqual(validacion.estado, 'pagado', 'la factura y el cobro de la clienta se quedan')
        registro = self.por_pagar(orden)
        self.assertEqual(registro.estado, 'por_pagar')
        self.assertIn('No se le pudo pagar solo el envío al motorizado', r['texto'])
        self.assertTrue([c for c in self.avisos_a('5551077') if 'Falta pagarle el envío' in c.args[1]],
                        'la tarjeta de siempre')
