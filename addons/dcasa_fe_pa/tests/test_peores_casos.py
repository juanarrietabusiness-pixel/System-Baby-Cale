"""Los peores casos que pidió revisar el dueño (2026-12-22, «auditoría con lupa»): cada documento emitido lo cobra el
PAC, así que nada puede salir dos veces ni con las credenciales equivocadas, y una mala señal no puede dejar una
factura atascada o mal marcada."""
import os
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_fe_pa.models import fe_documento as D
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import FeComun


@tagged('post_install', '-at_install')
class TestPeoresCasos(FeComun):

    def _por_enviar(self):
        """Factura publicada cuyo documento quedó por enviar (el PAC no contestó)."""
        self._activar('caido')
        factura = self._factura()
        doc = factura.l10n_pa_fe_documento_ids
        self.assertEqual(doc.estado, 'por_enviar')
        return factura, doc

    # -- Pruebas en producción con las credenciales de pruebas -----------------------------------------------------

    def test_en_produccion_con_pruebas_solo_van_los_clientes_zz(self):
        self._activar('autorizar')
        zz = self.env['res.partner'].create({'name': 'ZZ Cliente de Prueba', 'country_id': self.env.ref('base.pa').id})
        with patch.dict(os.environ, {'DCASA_ENTORNO': 'produccion'}):
            self.assertTrue(self.company._l10n_pa_fe_solo_clientes_prueba())
            real = self._factura(self.consumidor)
            self.assertFalse(real.l10n_pa_fe_documento_ids, 'Una venta de verdad no va a la DGI de pruebas')
            self.assertFalse(real._dcasa_fe_retenido(), 'Su comprobante no espera nada')
            self.assertTrue(self._factura(zz).l10n_pa_fe_documento_ids)
            self.company.l10n_pa_fe_ambiente = '1'
            self.assertTrue(self._factura(self.consumidor).l10n_pa_fe_documento_ids, 'En producción, todas')
        self.company.l10n_pa_fe_ambiente = '2'
        self.assertTrue(self._factura(self.consumidor).l10n_pa_fe_documento_ids, 'Fuera de producción, todas')

    # -- Cambio de pruebas a producción ------------------------------------------------------------------------------

    def test_lo_de_pruebas_no_sale_con_las_credenciales_de_produccion(self):
        _factura, doc = self._por_enviar()
        self.company.l10n_pa_fe_ambiente = '1'
        self._modo('autorizar')
        intentos = len(doc.intento_ids)
        self.env['dcasa.fe.documento']._cron_procesar()
        self.assertEqual((doc.estado, len(doc.intento_ids)), ('por_enviar', intentos), 'La cola no lo toca')
        self.assertEqual(doc._procesar(), D.OTRO_AMBIENTE)
        with self.assertRaisesRegex(UserError, 'ambiente de PRUEBAS'):
            doc.action_procesar()
        self.assertIn(doc, self.env['dcasa.fe.documento']._resumen()['atencion'])

    def test_una_prueba_rechazada_no_se_regenera_en_produccion(self):
        self._activar('rechazar')
        factura = self._factura()
        doc = factura.l10n_pa_fe_documento_ids
        doc._procesar()
        self.assertEqual(doc.estado, 'rechazado')
        self.company.l10n_pa_fe_ambiente = '1'
        self._modo('autorizar')
        doc.action_reintentar()
        self.assertEqual((doc.estado, doc.ambiente), ('rechazado', '2'))
        self.assertIn('ambiente de PRUEBAS', doc.error)

    # -- Dos a la vez ------------------------------------------------------------------------------------------------

    def test_si_otro_proceso_lo_esta_enviando_no_se_manda_otra_vez(self):
        _factura, doc = self._por_enviar()
        self._modo('autorizar')
        self.assertTrue(doc._tomar_turno(), 'Libre: se toma')
        Documento = type(doc)
        with patch.object(Documento, '_tomar_turno', autospec=True, return_value=False), \
                patch.object(Documento, '_llamar', autospec=True) as llamar:
            self.assertEqual(doc._procesar(), D.OCUPADO)
            with self.assertRaisesRegex(UserError, 'ya se está enviando'):
                doc.action_procesar()
            self.env['dcasa.fe.documento']._cron_procesar()
            llamar.assert_not_called()
        self.assertEqual(doc.estado, 'por_enviar')

    # -- Mala señal --------------------------------------------------------------------------------------------------

    def test_anular_sin_respuesta_avisa_que_pudo_quedar(self):
        self._activar('autorizar')
        doc = self._factura().l10n_pa_fe_documento_ids
        doc._procesar()
        self._modo('caido')
        with self.assertRaisesRegex(UserError, 'Puede que la anulación SÍ haya quedado'):
            doc.sudo()._anular_en_pac('Prueba de anulación sin señal')
        self.assertEqual(doc.estado, 'autorizado')

    def test_lo_atascado_pide_atencion(self):
        _factura, doc = self._por_enviar()
        self.assertNotIn(doc, self.env['dcasa.fe.documento']._resumen()['atencion'])
        hace_dos_horas = fields.Datetime.now() - timedelta(hours=2)
        self.env.cr.execute('UPDATE dcasa_fe_documento SET create_date = %s WHERE id = %s', [hace_dos_horas, doc.id])
        doc.invalidate_recordset(['create_date'])
        self.assertIn(doc, self.env['dcasa.fe.documento']._resumen()['atencion'])

    # -- Nota de crédito de una factura que todavía no se autoriza ----------------------------------------------------

    def test_la_nota_de_credito_espera_a_la_original(self):
        factura, original = self._por_enviar()
        reverso = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=factura.ids).create({
                'move_ids': [(6, 0, factura.ids)], 'reason': 'Devolución de prueba', 'journal_id': self.diario.id})
        nota = self.env['account.move'].browse(reverso.refund_moves()['res_id'])
        nota.action_post()
        doc_nota = nota.l10n_pa_fe_documento_ids
        self.assertEqual(doc_nota.estado, 'rechazado')
        self.assertIn('todavía no está autorizada', doc_nota.error)
        self._modo('autorizar')
        original._procesar()
        self.assertEqual(original.estado, 'autorizado')
        doc_nota.action_reintentar()
        doc_nota._procesar()
        self.assertEqual((doc_nota.estado, doc_nota.tipo_documento, doc_nota.referencia_id),
                         ('autorizado', '04', original))

