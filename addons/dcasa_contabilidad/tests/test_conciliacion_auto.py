"""«Conciliar solo» (pedido del dueño, 2026-12-14): la conciliación automática de cada hora, con interruptor.

Apagada no hace nada; encendida concilia solo lo inequívoco (un único candidato del mismo monto), deja lo ambiguo y lo
parcial para una persona, cruza los cobros y pagos solo en los diarios marcados, salta los meses cerrados y lo dice, un
movimiento malo no frena la vuelta, volver a correr no hace nada nuevo y solo contabilidad la enciende.
"""
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestConciliarSolo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref('base.main_company')
        cls.contador = new_test_user(cls.env, login='cs_contador', name='Contadora CS',
                                     groups='base.group_user,account.group_account_user')
        cls.vendedora = new_test_user(cls.env, login='cs_vendedora', name='Vendedora CS',
                                      groups='base.group_user,sales_team.group_sale_salesman')
        Diario = cls.env['account.journal']
        cls.banco = Diario.search([('type', '=', 'bank'), ('company_id', '=', cls.company.id)], limit=1)
        cls.efectivo = Diario.search([('type', '=', 'cash'), ('company_id', '=', cls.company.id)], limit=1)
        cls.hoy = fields.Date.context_today(cls.env.user)
        cls.Linea = cls.env['account.bank.statement.line']

    # -- ayudas ---------------------------------------------------------------------------------------------------

    def cliente(self, nombre):
        return self.env['res.partner'].create({'name': nombre})

    def factura(self, cliente, monto, fecha=None):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': cliente.id, 'invoice_date': fecha or self.hoy,
            'date': fecha or self.hoy, 'invoice_line_ids': [Command.create({
                'name': 'Producto de prueba', 'quantity': 1, 'price_unit': monto, 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        return factura

    def movimiento(self, monto, concepto, cliente, fecha=None, diario=None):
        return self.Linea.create({'journal_id': (diario or self.banco).id, 'date': fecha or self.hoy,
                                  'amount': monto, 'payment_ref': concepto, 'partner_id': cliente.id})

    def cobro(self, factura, diario, fecha=None):
        return self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create({
                'payment_date': fecha or self.hoy, 'journal_id': diario.id})._create_payments()

    def encender(self, diarios=None):
        return self.company.with_user(self.contador)._dcasa_conciliar_auto_cambiar(
            activo=True, cruzar_si=diarios or self.env['account.journal'])

    def correr(self):
        self.env['res.company']._dcasa_conciliar_auto_cron()
        return self.company.dcasa_conciliar_auto_resumen or {}

    def cerrar_hasta(self, fecha):
        """Fecha de bloqueo puesta directo en la base: Odoo no deja cerrar un mes con movimientos sin conciliar, y
        aquí se quiere justo eso (un movimiento viejo que quedó de un mes que ya se cerró)."""
        self.env.flush_all()
        self.env.cr.execute('UPDATE res_company SET fiscalyear_lock_date = %s WHERE id = %s', [fecha, self.company.id])
        self.env.invalidate_all()

    def notas(self):
        return self.company.partner_id.message_ids.filtered(lambda m: 'Conciliar solo' in (m.body or ''))

    def motivo(self, resumen, documento):
        return next(f['motivo'] for f in resumen['para_revisar'] if f['documento'] == documento)

    # -- pruebas --------------------------------------------------------------------------------------------------

    def test_el_cron_existe_activo_cada_hora(self):
        cron = self.env.ref('dcasa_contabilidad.cron_conciliar_solo')
        self.assertTrue(cron.active)
        self.assertEqual((cron.interval_number, cron.interval_type), (1, 'hours'))
        self.assertFalse(self.company.dcasa_conciliar_auto, 'nace apagada')
        self.assertFalse(self.efectivo.dcasa_cruzar_solo, 'ningún diario nace marcado')

    def test_apagada_no_hace_nada(self):
        ana = self.cliente('Ana CS apagada')
        factura = self.factura(ana, 120.0)
        linea = self.movimiento(120.0, f'PAGO {factura.name}', ana)
        pago = self.cobro(self.factura(ana, 45.0), self.efectivo)
        self.efectivo.sudo().dcasa_cruzar_solo = True       # marcado, pero con el interruptor apagado
        self.correr()
        self.assertFalse(linea.is_reconciled)
        self.assertFalse(pago.is_matched)
        self.assertFalse(self.company.dcasa_conciliar_auto_ultima, 'ni siquiera corre')

    def test_lo_claro_se_concilia_lo_ambiguo_y_lo_parcial_no_y_otra_vuelta_no_hace_nada(self):
        ana, beto, carla = self.cliente('Ana CS'), self.cliente('Beto CS'), self.cliente('Carla CS')
        clara = self.factura(ana, 123.45)
        linea_clara = self.movimiento(123.45, f'PAGO {clara.name}', ana)
        dudosa_1, dudosa_2 = self.factura(beto, 77.0), self.factura(beto, 77.0)
        linea_ambigua = self.movimiento(77.0, 'TRANSFERENCIA', beto)
        grande = self.factura(carla, 500.0)
        linea_parcial = self.movimiento(200.0, f'ABONO {grande.name}', carla)
        apuntes_antes = {ln: ln.move_id.line_ids.ids for ln in (linea_ambigua, linea_parcial)}
        self.encender()

        resumen = self.correr()
        self.assertTrue(linea_clara.is_reconciled)
        self.assertEqual(clara.payment_state, 'paid')
        self.assertEqual(resumen['conciliados'], 1)
        self.assertEqual(resumen['usuario'], self.contador.name, 'corre con los permisos de quien la encendió')
        for linea in (linea_ambigua, linea_parcial):
            self.assertFalse(linea.is_reconciled)
            self.assertEqual(linea.move_id.line_ids.ids, apuntes_antes[linea], 'lo que queda no se toca')
        self.assertEqual((dudosa_1.amount_residual, dudosa_2.amount_residual, grande.amount_residual),
                         (77.0, 77.0, 500.0))
        self.assertIn('varias', self.motivo(resumen, linea_ambigua.move_id.name))
        self.assertIn('otro monto', self.motivo(resumen, linea_parcial.move_id.name))
        self.assertEqual(resumen['quedan'].get('para_una_persona'), 2)
        notas = self.notas()
        self.assertTrue(notas, 'una nota en la ficha de la empresa')
        self.assertIn('movimientos conciliados: 1', notas[0].body)

        # Otra vuelta: nada nuevo, ni notas, ni movimientos.
        lineas_antes = self.Linea.search_count([])
        otra = self.correr()
        self.assertEqual((otra['conciliados'], otra['cruzados']), (0, 0))
        self.assertEqual(self.Linea.search_count([]), lineas_antes)
        self.assertEqual(self.notas(), notas, 'sin novedad, sin nota')
        self.assertFalse(linea_ambigua.is_reconciled)

    def test_un_movimiento_malo_no_frena_la_vuelta_ni_deja_nada_a_medias(self):
        ana, beto = self.cliente('Ana CS mala'), self.cliente('Beto CS buena')
        mala = self.movimiento(30.0, f'PAGO {self.factura(ana, 30.0).name}', ana)
        buena_factura = self.factura(beto, 40.0)
        buena = self.movimiento(40.0, f'PAGO {buena_factura.name}', beto)
        intruso = self.cliente('No debe quedar')
        clase = type(self.Linea)
        original = clase.dcasa_conciliar_automatico

        def a_medias(registros, *args, **kwargs):
            if registros.id == mala.id:
                registros.partner_id = intruso       # escribe algo… y revienta
                raise UserError('falla de prueba')
            return original(registros, *args, **kwargs)

        self.encender()
        with patch.object(clase, 'dcasa_conciliar_automatico', a_medias):
            resumen = self.correr()
        self.assertTrue(buena.is_reconciled)
        self.assertEqual(buena_factura.payment_state, 'paid')
        self.assertFalse(mala.is_reconciled)
        self.assertEqual(mala.partner_id, ana, 'el savepoint deshizo lo que alcanzó a escribir')
        self.assertEqual(resumen['quedan'].get('errores'), 1)
        self.assertIn('falla de prueba', self.motivo(resumen, mala.move_id.name))

    def test_cruza_solo_en_los_diarios_marcados_y_una_sola_vez(self):
        ana = self.cliente('Ana CS cruza')
        en_efectivo = self.cobro(self.factura(ana, 60.0), self.efectivo)
        en_banco = self.cobro(self.factura(ana, 80.0), self.banco)
        self.encender(self.efectivo)
        self.assertTrue(self.efectivo.dcasa_cruzar_solo)

        resumen = self.correr()
        self.assertTrue(en_efectivo.is_matched)
        self.assertFalse(en_banco.is_matched, 'el banco no está marcado: espera su extracto')
        self.assertEqual(resumen['cruzados'], 1)
        dominio = [('journal_id', '=', self.efectivo.id), ('partner_id', '=', ana.id), ('amount', '=', 60.0)]
        self.assertEqual(self.Linea.search_count(dominio), 1)
        self.assertTrue(self.Linea.search(dominio).is_reconciled)

        self.assertEqual(self.correr()['cruzados'], 0)
        self.assertEqual(self.Linea.search_count(dominio), 1, 'no se duplica el movimiento')

    def test_mes_cerrado_se_salta_y_se_dice(self):
        ana, beto = self.cliente('Ana CS cerrado'), self.cliente('Beto CS cerrado')
        hace_10 = self.hoy - timedelta(days=10)
        factura = self.factura(ana, 50.0, fecha=hace_10)
        linea = self.movimiento(50.0, f'PAGO {factura.name}', ana, fecha=hace_10)
        pago = self.cobro(self.factura(beto, 25.0, fecha=hace_10), self.efectivo, fecha=hace_10)
        self.encender(self.efectivo)
        self.cerrar_hasta(self.hoy - timedelta(days=5))

        resumen = self.correr()
        self.assertFalse(linea.is_reconciled)
        self.assertFalse(pago.is_matched, 'no se le mueve la fecha a un pago de un mes cerrado')
        self.assertEqual(resumen['quedan'].get('mes_cerrado'), 2)
        self.assertIn('mes cerrado', self.motivo(resumen, linea.move_id.name))
        self.assertIn('mes cerrado', self.motivo(resumen, pago.move_id.name))

    def test_un_pago_con_fecha_futura_espera(self):
        ana = self.cliente('Ana CS futura')
        manana = self.hoy + timedelta(days=3)
        pago = self.cobro(self.factura(ana, 33.0, fecha=manana), self.efectivo, fecha=manana)
        self.encender(self.efectivo)
        resumen = self.correr()
        self.assertFalse(pago.is_matched)
        self.assertEqual(resumen['quedan'].get('fecha_futura'), 1)

    def test_solo_contabilidad_la_enciende_y_cada_cambio_queda_en_la_ficha(self):
        Ajustes = self.env['dcasa.conciliacion.auto.ajustes']
        with self.assertRaises(AccessError):
            self.company.with_user(self.vendedora)._dcasa_conciliar_auto_cambiar(activo=True)
        with self.assertRaises(AccessError):
            Ajustes.with_user(self.vendedora).create({'activo': True})
        self.assertFalse(self.company.dcasa_conciliar_auto)

        ajustes = Ajustes.with_user(self.contador).create({'activo': True,
                                                           'diario_ids': [Command.set(self.efectivo.ids)]})
        ajustes.action_guardar()
        self.assertTrue(self.company.dcasa_conciliar_auto)
        self.assertEqual(self.company.dcasa_conciliar_auto_por, self.contador)
        self.assertTrue(self.company.dcasa_conciliar_auto_desde)
        self.assertTrue(self.efectivo.dcasa_cruzar_solo)
        nota = self.notas()[0].body
        self.assertIn('Antes: apagada', nota)
        self.assertIn(f'Ahora: encendida (por {self.contador.name})', nota)
        self.assertIn(self.efectivo.name, nota)

        # Guardar sin cambios no deja otra nota.
        Ajustes.with_user(self.contador).create({}).action_guardar()
        self.assertEqual(len(self.notas()), 1)

        apagar = Ajustes.with_user(self.contador).create({'activo': False, 'diario_ids': [Command.clear()]})
        apagar.action_guardar()
        self.assertFalse(self.company.dcasa_conciliar_auto)
        self.assertFalse(self.company.dcasa_conciliar_auto_por)
        self.assertFalse(self.efectivo.dcasa_cruzar_solo)
        self.assertIn('Ahora: apagada', self.notas()[0].body)

    def test_un_diario_que_no_es_banco_ni_efectivo_no_se_marca(self):
        ventas = self.env['account.journal'].search([('type', '=', 'sale'), ('company_id', '=', self.company.id)],
                                                    limit=1)
        with self.assertRaises(AccessError):
            self.company.with_user(self.contador)._dcasa_conciliar_auto_cambiar(cruzar_si=ventas)

    def test_si_quien_la_encendio_ya_no_lleva_la_contabilidad_no_corre(self):
        ana = self.cliente('Ana CS sin permiso')
        factura = self.factura(ana, 90.0)
        linea = self.movimiento(90.0, f'PAGO {factura.name}', ana)
        self.encender()
        self.contador.group_ids = [Command.unlink(self.env.ref('account.group_account_user').id)]
        self.assertFalse(self.contador.has_group('account.group_account_user'))
        resumen = self.correr()
        self.assertFalse(linea.is_reconciled)
        self.assertIn('ya no lleva la contabilidad', resumen['aviso'])
        notas = self.notas()
        self.correr()
        self.assertEqual(self.notas(), notas, 'el aviso se anota una sola vez, no cada hora')
