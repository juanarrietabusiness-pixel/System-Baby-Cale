"""Baby Caleb no cobra ITBMS (``DCASA_COBRA_ITBMS=0``: sus ventas van sin impuesto) y la DGI pide el ITBMS de cada
línea. Con «Líneas sin impuesto como exentas» (lo decide la contadora) cada línea sin impuesto va como ITBMS 0 %
exento; sin marcarlo, el documento queda rechazado como antes (pedido del dueño, 2026-12-22)."""
import os
from unittest.mock import patch

from odoo.tests import tagged

from .common import FeComun
from .test_facturafacil import CREDENCIALES, Respuesta, autorizado


@tagged('post_install', '-at_install')
class TestLineasSinImpuesto(FeComun):

    def _sin_impuesto(self, publicar=True, **valores):
        factura = self._factura(publicar=False, precio=25.0, **valores)
        factura.invoice_line_ids.tax_ids = [(5, 0, 0)]
        self.assertFalse(factura.invoice_line_ids.tax_ids)
        if publicar:
            factura.action_post()
        return factura

    def test_sin_marcar_queda_rechazado_con_el_motivo(self):
        self._activar('autorizar')
        doc = self._sin_impuesto().l10n_pa_fe_documento_ids
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('impuesto ITBMS', doc.error)
        self.assertIn('Líneas sin impuesto como exentas', doc.error)

    def test_marcado_va_como_exento_y_se_autoriza(self):
        self._activar('autorizar', l10n_pa_fe_sin_impuesto_exento=True)
        factura = self._sin_impuesto()
        self.assertEqual(factura._l10n_pa_fe_problemas(), [])
        items = factura._l10n_pa_fe_items(factura.partner_id._l10n_pa_fe_tipo_receptor())
        self.assertEqual((items[0]['tasa'], items[0]['itbms'], items[0]['precio_unitario']), ('00', 0.0, 25.0))
        doc = factura.l10n_pa_fe_documento_ids
        doc._procesar()
        self.assertEqual(doc.estado, 'autorizado')
        self.assertIn('<dTasaITBMS>00</dTasaITBMS>', doc.payload)

    def test_una_linea_con_impuesto_sigue_con_el_suyo(self):
        self._activar('autorizar', l10n_pa_fe_sin_impuesto_exento=True)
        factura = self._factura()
        self.assertEqual(len(factura.invoice_line_ids.tax_ids), 1, 'La de fábrica lleva su ITBMS')
        codigo = factura.invoice_line_ids.tax_ids._l10n_pa_fe_codigo_itbms()
        self.assertEqual(factura.invoice_line_ids._l10n_pa_fe_tasa(), codigo)

    def test_el_json_de_factura_facil_lleva_exento_en_cero(self):
        self.company.write({'l10n_pa_fe_activo': True, 'l10n_pa_fe_adaptador': 'facturafacil',
                            'l10n_pa_fe_sin_impuesto_exento': True})
        enviados = []

        def http(_pac, metodo, url, credenciales, **kwargs):
            enviados.append(kwargs)
            return Respuesta(201, autorizado())

        Pac = type(self.env['dcasa.fe.pac.facturafacil'])
        with patch.dict(os.environ, CREDENCIALES), patch.object(Pac, '_ff_http', autospec=True, side_effect=http):
            doc = self._sin_impuesto().l10n_pa_fe_documento_ids
            doc._procesar()
        item = enviados[0]['json']['document']['items'][0]
        self.assertEqual(item['taxes'], [{'type': '01', 'code': '00', 'amount': '0.00'}])
        self.assertEqual(item['price'], '25.00')
        self.assertEqual(doc.estado, 'autorizado')
