"""El prefijo de la cuenta de Tilopay (visto en producción el 2026-11-30): la cuenta guardó la orden «S02065-2c14921b»
como «PFC032337-S02065-2c14921b». Tilopay cobró y el pedido se quedó en «Estamos confirmando tu pago» porque la
consulta solo aceptaba la orden exacta. Aquí: se reconoce la orden con ese prefijo (y nada más que ese prefijo), y si
``consult`` con la nuestra no la encuentra, se busca en los movimientos de la cuenta (``consultTransactions``)."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_pago_tilopay.models import tilopay_api as api
from odoo.tests import BaseCase, TransactionCase, tagged
from odoo.tools import mute_logger

from .common import PREFIJO, ComunTilopay, SimuladorTilopay

ORDEN = 'S02065-2c14921b'


def fila(**cambios):
    base = {'id_tilopay': 6555003, 'orderNumber': f'{PREFIJO}-{ORDEN}', 'amount': '1.07', 'currency': 'USD',
            'code': '1', 'response': 'Transaction is approved', 'auth': '1A4C0E', 'capture': 'Capture',
            'environment': 'Production', 'type': 'Payment'}
    base.update(cambios)
    return base


def evaluar(*filas, monto='1.07'):
    return api.evaluar_consulta({'type': '200', 'message': '', 'response': list(filas)}, ORDEN, Decimal(monto),
                                'USD', 'produccion')


@tagged('post_install', '-at_install')
class TestLaOrdenConElPrefijoDeLaCuenta(BaseCase):

    def test_es_nuestra_orden_igual_o_con_un_prefijo_de_la_cuenta(self):
        for valor in (ORDEN, f' {ORDEN} ', f'{PREFIJO}-{ORDEN}', f'TPYS-{ORDEN}', f'X-{ORDEN}'):
            with self.subTest(valor=valor):
                self.assertTrue(api.es_nuestra_orden(valor, ORDEN))

    def test_nada_mas_que_un_prefijo_de_letras_y_numeros(self):
        for valor in (ORDEN.lower(), f'-{ORDEN}', f'A-{PREFIJO}-{ORDEN}', f'P.F-{ORDEN}', f'P F-{ORDEN}',
                      f'{PREFIJO}_{ORDEN}', f'{PREFIJO}-{ORDEN}-1', f'{PREFIJO}-{ORDEN[1:]}', f'{PREFIJO}{ORDEN}',
                      f'{"P" * 25}-{ORDEN}', '', None, True, 5, ['x']):
            with self.subTest(valor=valor):
                self.assertFalse(api.es_nuestra_orden(valor, ORDEN))
        self.assertFalse(api.es_nuestra_orden(ORDEN, ''), 'sin orden guardada, nada es nuestro')

    def test_la_orden_sin_el_prefijo_solo_sirve_para_buscar(self):
        self.assertEqual(api.orden_sin_prefijo(f'{PREFIJO}-{ORDEN}'), ORDEN)
        self.assertIsNone(api.orden_sin_prefijo('sin-guion-valido!'))
        self.assertIsNone(api.orden_sin_prefijo(None))
        self.assertIsNone(api.orden_sin_prefijo(f'P.F-{ORDEN}'))

    def test_la_fila_con_el_prefijo_paga_con_todo_lo_demas_exacto(self):
        aprobado = evaluar(fila())
        self.assertEqual(aprobado['veredicto'], api.APROBADO)
        self.assertEqual(aprobado['orden'], ORDEN, 'el pago queda con NUESTRA orden')
        self.assertEqual(aprobado['id_tilopay'], '6555003')
        self.assertEqual(evaluar(fila(), monto='2.14')['veredicto'], api.MONTO)
        self.assertEqual(evaluar(fila(currency='CRC'))['veredicto'], api.MONEDA)
        self.assertEqual(evaluar(fila(environment='Test'))['veredicto'], api.ENTORNO)
        self.assertEqual(evaluar(fila(code='4'))['veredicto'], api.RECHAZADO)
        self.assertEqual(evaluar(fila(), fila(orderNumber=ORDEN))['veredicto'], api.AMBIGUO,
                         'dos aprobadas de la misma orden (con y sin prefijo) las revisa una persona')

    def test_en_los_movimientos_solo_cuentan_las_filas_de_esta_orden(self):
        otra = fila(orderNumber=f'{PREFIJO}-S02021-aaaaaaaa', id_tilopay=None, id=1)
        self.assertEqual(evaluar(otra)['veredicto'], api.SIN_REGISTRO)
        movimiento = fila(id_tilopay=None, id=6555003, amount=1.07)
        resultado = evaluar(otra, movimiento, fila(orderNumber=f'A-{PREFIJO}-{ORDEN}'))
        self.assertEqual(resultado['veredicto'], api.APROBADO)
        self.assertEqual(resultado['id_tilopay'], '6555003', 'los movimientos traen «id» en vez de «id_tilopay»')


@tagged('post_install', '-at_install')
class TestUnPagoConPrefijoSeConfirmaSolo(ComunTilopay, TransactionCase):

    def llamadas_a_movimientos(self, tilopay):
        return tilopay.rutas(api.RUTA_MOVIMIENTOS)

    def test_si_consult_la_devuelve_con_prefijo_paga_sin_pedir_movimientos(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tilopay.consult_pone_el_prefijo = True
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno'), 'aprobado')
            self.assertEqual(self.llamadas_a_consulta(tilopay)[0][1]['orderNumber'], orden,
                             'se pregunta con LA orden guardada, sin inventarle prefijo')
            self.assertEqual(self.llamadas_a_movimientos(tilopay), [])
        self.assertEqual(tx.state, 'done')
        tx._post_process()
        self.assertEqual(pedido.state, 'sale')

    def test_si_consult_no_la_encuentra_aparece_en_los_movimientos_y_paga(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno'), 'aprobado')
            self.assertEqual(len(self.llamadas_a_consulta(tilopay)), 1)
            self.assertEqual(len(self.llamadas_a_movimientos(tilopay)), 1)
            cuerpo = self.llamadas_a_movimientos(tilopay)[0][1]
            self.assertEqual(cuerpo['onlyAproved'], 0, 'también los rechazos: un reintento puede venir después')
            desde = fields.Datetime.to_datetime(cuerpo['startDate'])
            self.assertLessEqual(desde, tx.create_date - timedelta(hours=23), 'con margen por la zona horaria')
        self.assertEqual(tx.state, 'done')
        self.assertEqual(tx.provider_reference, '734312')
        tx._post_process()
        self.assertEqual(pedido.state, 'sale', 'pedido confirmado: sale la orden de entrega y el comprobante')
        self.assertTrue(pedido.picking_ids)

    def test_el_cliente_que_vuelve_con_la_orden_prefijada_encuentra_su_pago(self):
        Tx = self.env['payment.transaction']
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay)
        self.assertEqual(Tx._dcasa_tilopay_buscar(f'{PREFIJO}-{orden}'), tx)
        self.assertEqual(Tx._dcasa_tilopay_buscar(orden), tx)
        for ajena in (f'A-{PREFIJO}-{orden}', f'{PREFIJO}-{orden[:-1]}', f'{PREFIJO}-{orden}x', f'P.F-{orden}'):
            with self.subTest(ajena=ajena):
                self.assertFalse(Tx._dcasa_tilopay_buscar(ajena))

    def test_el_navegador_que_dice_cancelado_no_cancela_un_pago_con_prefijo(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno', navegador_cancelo=True), 'aprobado')
        self.assertEqual(tx.state, 'done')

    def test_el_reloj_de_estado_tambien_lo_encuentra_sin_bajar_la_lista_cada_vez(self):
        """El cliente esperando en «Estado del pago» (un Yappy dentro de Tilopay que se aprueba tarde): el reloj
        también mira los movimientos, pero la lista se baja una vez por minuto, no en cada vuelta."""
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            self.assertEqual(tx._dcasa_tilopay_confirmar('estado'), 'sin_registro')
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            for _vuelta in range(5):
                tx.dcasa_tilopay_consulta = fields.Datetime.now() - timedelta(seconds=10)
                self.assertEqual(tx._dcasa_tilopay_confirmar('estado'), 'sin_registro', 'la lista de hace un rato')
            self.assertEqual(len(self.llamadas_a_movimientos(tilopay)), 1, 'una descarga por minuto, no por vuelta')
            api.olvidar_movimientos()                    # pasó el minuto
            tx.dcasa_tilopay_consulta = fields.Datetime.now() - timedelta(seconds=10)
            self.assertEqual(tx._dcasa_tilopay_confirmar('estado'), 'aprobado')
        self.assertEqual(tx.state, 'done')

    def test_una_vuelta_de_la_tarea_baja_la_lista_una_sola_vez(self):
        with SimuladorTilopay() as tilopay:
            pendientes = [self.abrir(tilopay)[0] for _i in range(4)]
            for tx in pendientes:
                self.envejecer(tx, minutes=30)
            self.assertEqual(self.env['payment.transaction']._cron_dcasa_tilopay_reconciliar(), 4)
            self.assertEqual(len(self.llamadas_a_consulta(tilopay)), 4)
            self.assertEqual(len(self.llamadas_a_movimientos(tilopay)), 1)

    def test_si_otra_peticion_esta_bajando_la_lista_se_deja_para_despues(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            api._CANDADO_DESCARGA_MOVIMIENTOS.acquire()
            try:
                self.assertEqual(tx._dcasa_tilopay_confirmar('retorno'), 'saturada')
            finally:
                api._CANDADO_DESCARGA_MOVIMIENTOS.release()
            self.assertFalse(tx.dcasa_tilopay_consulta, 'no cuenta como pregunta: la próxima vuelta pregunta de nuevo')
            self.assertEqual(tx.state, 'draft')
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno'), 'aprobado')
        self.assertEqual(tx.state, 'done')

    def test_un_rechazo_en_la_lista_no_cuenta_el_navegador_y_el_vencimiento_lo_cierran(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.rechazar(f'{PREFIJO}-{orden}', pedido.amount_total)
            self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'sin_registro')
            self.assertEqual(tx.state, 'draft', 'una lista sin comprobar no deja «error» a un cliente que quizá pagó')
            api.olvidar_movimientos()
            tx.dcasa_tilopay_consulta = False
            self.assertEqual(tx._dcasa_tilopay_confirmar('retorno', navegador_cancelo=True), 'sin_registro')
            self.assertEqual(tx.state, 'cancel', 'volvió sin pagar: puede intentarlo de nuevo')

    def test_el_caso_de_produccion_cobrado_y_sin_confirmar_lo_rescata_la_tarea(self):
        """Lo de S02065: retorno a los 14 minutos, «sin_registro» en cada consulta, y la tarea preguntando cada 3 horas.
        Con el arreglo, la siguiente vuelta de la tarea lo confirma."""
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            self.envejecer(tx, hours=5)
            hace = fields.Datetime.now()
            tx.write({'dcasa_tilopay_senal': hace - timedelta(hours=4, minutes=45),
                      'dcasa_tilopay_consulta': hace - timedelta(hours=4),
                      'dcasa_tilopay_veredicto': api.SIN_REGISTRO})
            self.assertEqual(self.env['payment.transaction']._cron_dcasa_tilopay_reconciliar(), 1)
        self.assertEqual(tx.state, 'done')
        tx._post_process()
        self.assertEqual(pedido.state, 'sale')

    def test_otra_orden_u_otro_monto_en_los_movimientos_no_paga(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            otra, orden_otra = self.abrir(tilopay, self.pedido())
            tilopay.aprobar(f'{PREFIJO}-{orden_otra}', otra.amount)
            self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'sin_registro')
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total + 1)
            api.olvidar_movimientos()
            tx.dcasa_tilopay_consulta = False
            with mute_logger('odoo.addons.dcasa_pago_tilopay.models.payment_transaction'):
                self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'monto')
        self.assertNotEqual(tx.state, 'done')
        self.assertNotEqual(pedido.state, 'sale')

    def test_si_los_movimientos_fallan_o_no_existen_queda_lo_que_dijo_consult(self):
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tx, orden = self.abrir(tilopay, pedido)
            tilopay.aprobar(f'{PREFIJO}-{orden}', pedido.amount_total)
            tilopay.sin_movimientos = True
            self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'sin_registro')
            tilopay.sin_movimientos = False
            api.olvidar_movimientos()
            tx.dcasa_tilopay_consulta = False
            error = api.ErrorTilopay('red', 'tiempo agotado')
            with patch.object(api.Cliente, 'consultar_movimientos', side_effect=error):
                self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'sin_registro')
            self.assertEqual(tx.state, 'draft', 'de un error nunca se deduce nada')
            api.olvidar_movimientos()
            tx.dcasa_tilopay_consulta = False
            self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'aprobado')
        self.assertEqual(tx.state, 'done')

    def test_movimientos_con_otra_forma_no_dejan_notas_ni_impiden_que_venza(self):
        """Si ``consultTransactions`` respondiera con otra forma (paginada, por ejemplo), un carrito abandonado sigue
        como «sin_registro»: sin nota de «respuesta inválida» y vence a las 24 horas como siempre."""
        pedido = self.pedido()
        with SimuladorTilopay() as tilopay:
            tilopay.movimientos_con_otra_forma = True
            tx, orden = self.abrir(tilopay, pedido)
            otra, orden_otra = self.abrir(tilopay, self.pedido())
            tilopay.aprobar(f'{PREFIJO}-{orden_otra}', otra.amount)
            notas = len(pedido.message_ids)
            self.assertEqual(tx._dcasa_tilopay_confirmar('aviso'), 'sin_registro')
            self.assertEqual(tx.dcasa_tilopay_veredicto, api.SIN_REGISTRO)
            self.assertEqual(len(pedido.message_ids), notas, 'ninguna nota por un carrito abandonado')
            self.envejecer(tx, hours=25)
            tx.dcasa_tilopay_consulta = fields.Datetime.now() - timedelta(hours=4)
            otra.dcasa_tilopay_revision = True          # que la tarea solo mire la de esta prueba
            self.env['payment.transaction']._cron_dcasa_tilopay_reconciliar()
        self.assertEqual(tx.state, 'cancel', 'vence como cualquier carrito abandonado')
