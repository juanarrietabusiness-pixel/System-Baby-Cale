"""«Pago correcto» y el correo (pedido del jefe, 2026-12-04, 1.3 e y 1.7): opcional y nunca frena.

* Con la ficha con correo y el correo a clientes encendido, la factura sale por correo UNA vez (si el pago ya la encoló,
  no se encola otra).
* Sin correo, la venta se factura y se cobra igual; si la clienta lo da después, se le manda la factura una sola vez.
* Apagado, se dice por qué y no se manda nada.

Sin conversación (validado por Brian o el MCP): el WhatsApp no sale y lo dice. Datos inventados."""
from unittest.mock import patch

from odoo import Command
from odoo.tests import tagged

from .common import PDF, RUTA_PDF, CorreoCase


@tagged('post_install', '-at_install')
class TestPagoCorrectoConCorreo(CorreoCase):

    def validar(self, partner):
        orden = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': self.mueble.id, 'product_uom_qty': 1, 'price_unit': 200.0,
                                           'tax_ids': [Command.clear()]})]})
        validacion = self.env['dcasa.pago.validacion'].sudo().create({'partner_id': partner.id, 'orden_id': orden.id})
        with patch(RUTA_PDF, return_value=PDF):
            resultado = validacion.with_user(self.admin)._resolver('pagado', 'brian')
        return orden, validacion, resultado

    def facturas_por_correo(self, factura):
        return self.envios(move_id=factura.id).filtered(lambda e: e.tipo in ('factura', 'abono'))

    def test_con_correo_y_encendido_sale_una_sola_vez(self):
        self.encender()
        orden, validacion, r = self.validar(self.ana)
        factura = validacion.factura_id
        self.assertEqual(orden.invoice_ids, factura)
        self.assertEqual(validacion.correo, 'enviado')
        self.assertIn('Por correo: también se le manda', r['texto'])
        self.assertIn('No se mandó por WhatsApp: no encontré su conversación', r['texto'])
        self.assertEqual(len(self.facturas_por_correo(factura)), 1, 'el pago ya la encoló: no se encola otra')

    def test_sin_correo_se_factura_igual_y_al_darlo_despues_se_le_manda_una_vez(self):
        self.encender()
        _orden, validacion, r = self.validar(self.sin_correo)
        factura = validacion.factura_id
        self.assertEqual(factura.state, 'posted', 'el correo no frena')
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(validacion.correo, 'falta')
        self.assertIn('su ficha no tiene correo; si lo da después, se le manda solo', r['texto'])
        antes = len(self.facturas_por_correo(factura))
        self.sin_correo.email = 'carla.inventada@example.com'
        self.assertEqual(validacion.correo, 'enviado')
        manuales = self.facturas_por_correo(factura).filtered(lambda e: e.huella.startswith('manual:'))
        self.assertEqual(len(manuales), 1)
        self.sin_correo.email = 'carla.otra@example.com'
        self.assertEqual(len(self.facturas_por_correo(factura)), antes + 1, 'una sola vez')
        self.procesar()
        salieron = self.facturas_por_correo(factura).filtered(lambda e: e.estado == 'enviado')
        self.assertEqual(len(salieron), 1, 'le llega una factura, no dos')

    def test_apagado_dice_por_que_y_no_manda_nada(self):
        _orden, validacion, r = self.validar(self.ana)
        self.assertEqual(validacion.correo, 'apagado')
        self.assertIn('Por correo: no se mandó (Todavía no hay clave de Resend: no sale ningún correo)', r['texto'])
        self.assertFalse(self.facturas_por_correo(validacion.factura_id))
        self.ana.email = 'ana.nueva@example.com'
        self.assertFalse(self.facturas_por_correo(validacion.factura_id), 'apagado, tampoco después')

    def test_un_error_de_quien_llama_al_guardar_el_correo_no_se_traga(self):
        """El correo tardío nunca hace fallar el guardado por lo suyo, pero un precommit pendiente de quien llama que la
        base rechaza (como el seguimiento de una venta) sale tal cual: no se lo traga su ``except``."""
        import psycopg2

        from odoo.tools import mute_logger

        self.encender()
        moneda = self.env.company.currency_id.id
        self.env.flush_all()
        self.env.cr.precommit.run()
        self.env.cr.precommit.add(
            lambda: self.env.cr.execute('UPDATE res_currency SET rounding = 0 WHERE id = %s', [moneda]))
        afuera = self.env.cr.savepoint(flush=False)
        salio = None
        try:
            with mute_logger('odoo.addons.dcasa_correo.models.pago_validacion', 'odoo.sql_db'):
                try:   # sin assertRaises: su savepoint correría el precommit antes de guardar el correo
                    self.sin_correo.email = 'carla.inventada@example.com'
                except psycopg2.Error as error:
                    salio = type(error).__name__
        finally:
            afuera.close(rollback=True)
            self.env.cr.precommit.clear()
            self.env.invalidate_all()
        self.assertEqual(salio, 'CheckViolation')
