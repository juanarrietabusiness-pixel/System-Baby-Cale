"""Los peores casos de la auditoría del 2026-12-18: lo que no puede pasar con la factura electrónica encendida.

* Un cobro nunca se frena por la DGI: una factura con datos fiscales incompletos (o que no se puede armar) se publica
  igual y su documento queda «Rechazado», con el motivo y una nota en la factura.
* La cola no pierde lo ya autorizado ni se frena por un documento raro, y no manda una factura de contado sin su pago.
* Las rebajas (premio de Socios, promoción del envío) van como descuento de lo vendido, no como ítem negativo.
* Lo pagado se informa por su diario y lo que falta (un abono), con la forma por defecto.
"""
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_fe_pa.models import fe_documento as D
from odoo.addons.dcasa_fe_pa.models import generador
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import FeComun


@tagged('post_install', '-at_install')
class TestAuditoria(FeComun):

    def _incompleto(self):
        return self.env['res.partner'].create({
            'name': 'Mueblería X', 'vat': '8-NT-2-1', 'l10n_pa_dv': '3', 'country_id': self.env.ref('base.pa').id})

    def _pagar(self, factura, monto=None, diario=None):
        valores = {'payment_date': fields.Date.today(),
                   'journal_id': (diario or self.env['account.journal'].search(
                       [('type', '=', 'cash'), ('company_id', '=', self.company.id)], limit=1)).id}
        if monto is not None:
            valores['amount'] = monto
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create(valores).action_create_payments()

    # ------------------------------------------------------------------
    # Publicar nunca falla por la DGI
    # ------------------------------------------------------------------

    def test_faltan_datos_publica_igual_y_queda_rechazada_sin_gastar_numero(self):
        self._activar()
        factura = self._factura(self._incompleto())
        self.assertEqual(factura.state, 'posted', 'El cobro no se frena')
        doc = factura.l10n_pa_fe_documento_ids
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('no tiene dirección', doc.error)
        self.assertFalse(doc.numero, 'No gasta número DGI mientras no se pueda emitir')
        self.assertTrue(any('RECHAZADA' in (m.body or '') for m in factura.message_ids), 'Queda una nota en la factura')
        self.assertFalse(factura._dcasa_fe_retenido(), 'Rechazada: el comprobante no espera')
        # Se corrigen los datos y se regenera: toma el primer número.
        factura.partner_id.commercial_partner_id.write({'street': 'Calle 2', 'l10n_pa_cod_ubicacion': '8-8-8',
                                                        'l10n_pa_corregimiento': 'Barrio Colón',
                                                        'l10n_pa_distrito': 'La Chorrera',
                                                        'l10n_pa_provincia': 'Panamá Oeste'})
        doc.with_user(self.admin).action_reintentar()
        self.assertEqual((doc.estado, doc.numero), ('por_enviar', '0000000001'))

    def test_regenerar_sin_corregir_dice_que_falta(self):
        self._activar()
        doc = self._factura(self._incompleto()).l10n_pa_fe_documento_ids
        with self.assertRaisesRegex(Exception, 'no tiene dirección'):
            doc.with_user(self.admin).action_reintentar()

    @mute_logger('odoo.addons.dcasa_fe_pa.models.fe_documento')
    def test_si_el_documento_no_se_puede_armar_publica_igual(self):
        self._activar()
        with patch.object(generador, 'generar_xml', side_effect=KeyError('dato raro')):
            factura = self._factura()
        self.assertEqual(factura.state, 'posted')
        doc = factura.l10n_pa_fe_documento_ids
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('dato raro', doc.error)
        self.assertFalse(doc.numero, 'El número se devuelve junto con el armado fallido')
        doc.with_user(self.admin).action_reintentar()
        self.assertEqual((doc.estado, doc.numero), ('por_enviar', '0000000001'))

    def test_un_rechazado_se_emite_con_la_fecha_de_ahora(self):
        self._activar('rechazar')
        doc = self._factura().l10n_pa_fe_documento_ids
        doc._procesar()
        hace_dias = fields.Datetime.now() - timedelta(days=3)
        doc.fecha_emision = hace_dias
        self._modo('autorizar')
        doc.with_user(self.admin).action_reintentar()
        self.assertGreater(doc.fecha_emision, hace_dias + timedelta(days=2))
        self.assertTrue(any('RECHAZADA' in (m.body or '') for m in doc.move_id.message_ids))

    # ------------------------------------------------------------------
    # La cola
    # ------------------------------------------------------------------

    @mute_logger('odoo.addons.dcasa_fe_pa.models.fe_documento')
    def test_un_documento_raro_no_frena_la_cola(self):
        self._activar()
        uno = self._factura().l10n_pa_fe_documento_ids
        dos = self._factura().l10n_pa_fe_documento_ids
        original = type(uno)._procesar

        def procesar(doc):
            if doc == uno:
                raise ZeroDivisionError('bug')
            return original(doc)

        with patch.object(type(uno), '_procesar', autospec=True, side_effect=procesar):
            self.env['dcasa.fe.documento']._cron_procesar()
        self.assertEqual(dos.estado, 'autorizado')
        self.assertEqual((uno.estado, uno.intentos), ('por_enviar', 1), 'Cuenta como falla y se reintenta')
        self.assertIn('ZeroDivisionError', uno.error)

    def test_la_factura_de_contado_espera_su_pago(self):
        self._activar()
        self.env['ir.config_parameter'].sudo().set_param(D.PARAM_GRACIA_SIN_PAGO, str(D.GRACIA_SIN_PAGO_MIN))
        factura = self._factura()
        doc = factura.l10n_pa_fe_documento_ids
        self.env['dcasa.fe.documento']._cron_procesar()
        self.assertEqual(doc.estado, 'por_enviar', 'Recién publicada y sin pago: espera el cobro')
        self._pagar(factura)
        self.env['dcasa.fe.documento']._cron_procesar()
        self.assertEqual(doc.estado, 'autorizado')

    def test_sin_pago_tras_la_espera_sale_igual(self):
        self._activar()
        self.env['ir.config_parameter'].sudo().set_param(D.PARAM_GRACIA_SIN_PAGO, '10')
        doc = self._factura().l10n_pa_fe_documento_ids
        self.env.cr.execute('UPDATE dcasa_fe_documento SET create_date = %s WHERE id = %s',
                            (fields.Datetime.now() - timedelta(minutes=11), doc.id))
        doc.invalidate_recordset(['create_date'])
        self.env['dcasa.fe.documento']._cron_procesar()
        self.assertEqual(doc.estado, 'autorizado')

    # ------------------------------------------------------------------
    # Rebajas y formas de pago
    # ------------------------------------------------------------------

    def test_la_rebaja_va_como_descuento_del_mismo_producto(self):
        self._activar()
        envio = self.env['product.product'].create({'name': 'ENVÍO A DOMICILIO', 'type': 'service'})
        factura = self._factura(precio=100.0, publicar=False)
        factura.write({'invoice_line_ids': [
            (0, 0, {'product_id': envio.id, 'quantity': 1, 'price_unit': 5.0}),
            (0, 0, {'product_id': envio.id, 'name': 'Promoción del envío', 'quantity': 1, 'price_unit': -3.0}),
        ]})
        self.assertFalse(factura._l10n_pa_fe_problemas())
        factura.action_post()
        doc = factura.l10n_pa_fe_documento_ids
        self.assertEqual(doc.estado, 'por_enviar')
        items = factura._l10n_pa_fe_items('02')
        self.assertEqual(len(items), 2, 'La rebaja no es un ítem')
        envio_item = next(i for i in items if i['producto_id'] == envio.id)
        self.assertAlmostEqual(envio_item['precio_item'], 2.0)
        self.assertAlmostEqual(envio_item['descuento_unitario'], 3.0)
        self.assertAlmostEqual(sum(i['valor_total'] for i in items), factura.amount_total)
        self.assertNotIn('<dPrItem>-', doc.payload)

    def test_el_premio_se_reparte_entre_lo_vendido(self):
        self._activar()
        factura = self._factura(precio=10.0, publicar=False)
        factura.write({'invoice_line_ids': [
            (0, 0, {'product_id': self.cama.id, 'quantity': 2, 'price_unit': 7.0}),
            (0, 0, {'product_id': self.cama.id, 'name': 'Premio Socios', 'quantity': 1, 'price_unit': -12.0}),
        ]})
        factura.action_post()
        items = factura._l10n_pa_fe_items('02')
        self.assertEqual(len(items), 2)
        self.assertAlmostEqual(sum(i['precio_item'] for i in items), factura.amount_untaxed)
        self.assertAlmostEqual(sum(i['valor_total'] for i in items), factura.amount_total)
        self.assertTrue(all(i['precio_item'] >= 0 for i in items))

    def test_el_abono_informa_lo_pagado_y_lo_que_falta(self):
        self._activar()
        banco = self.env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', self.company.id)],
                                                   limit=1)
        banco.l10n_pa_fe_forma_pago = '03'
        factura = self._factura()
        self._pagar(factura, monto=50.0, diario=banco)
        formas = factura._l10n_pa_fe_formas_pago(factura.amount_total)
        self.assertEqual(sorted((f['codigo'], round(f['valor'], 2)) for f in formas),
                         [('02', round(factura.amount_total - 50.0, 2)), ('03', 50.0)])
