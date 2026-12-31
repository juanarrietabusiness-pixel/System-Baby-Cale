"""La clienta que no aprobó Yappy a tiempo: mientras la orden puede estar viva no se abre otro pago; después sí, por el
mismo total y desde cualquiera de sus páginas. Y lo que pasa si el aviso del primero llega tarde. Yappy de mentira."""
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.addons.dcasa_pago_yappy.models import yappy_api as api
from odoo.addons.dcasa_pago_yappy.tests.common import CELULAR, YappyFalso, aviso_de, entorno
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from ..models.sale_order import VIDA_DE_UNA_ORDEN_DE_YAPPY
from .common import CompraCase
from .test_compra_http import CompraHttpCase
from .test_compra_navegador import AYUDAS_JS, CompraNavegadorCase, TestCapturasDeLaCompra


class YappyDeLaCompra(CompraCase):

    def setUp(self):
        super().setUp()
        if 'dcasa_yappy_iniciada' not in self.env['payment.transaction']._fields:
            self.skipTest('sin dcasa_pago_yappy (no es dependencia)')
        self.addCleanup(entorno().start().stop)
        self.yappy.write({'state': 'test', 'is_published': True})

    def abrir_yappy(self):
        """Lo que hace el botón de Yappy: nace la transacción y la orden sale para Yappy."""
        tx = self.env['payment.transaction'].sudo().create({
            'provider_id': self.yappy.id,
            'payment_method_id': self.env.ref('dcasa_pago_yappy.payment_method_yappy').id,
            'reference': f'{self.orden.name}-{len(self.orden.sudo().transaction_ids)}', 'operation': 'online_direct',
            'amount': self.orden.amount_total, 'currency_id': self.orden.currency_id.id,
            'partner_id': self.orden.partner_id.id, 'sale_order_ids': [Command.set(self.orden.ids)]})
        with YappyFalso():
            tx._dcasa_yappy_iniciar(CELULAR)
        self.assertEqual(tx.state, 'pending')
        return tx

    def hace(self, tx, delta):
        antes = fields.Datetime.now() - delta
        self.env.flush_all()
        self.env.cr.execute('UPDATE payment_transaction SET create_date = %s, dcasa_yappy_iniciada = %s WHERE id = %s',
                            [antes, antes, tx.id])
        self.env.invalidate_all()

    def vencer(self, tx):
        self.hace(tx, VIDA_DE_UNA_ORDEN_DE_YAPPY + timedelta(seconds=5))

    def llega(self, tx, estado):
        aviso, motivo = api.verificar_aviso(api.credenciales(), aviso_de(tx.dcasa_yappy_orden, estado))
        self.assertIsNotNone(aviso, motivo)
        tx._dcasa_yappy_aplicar_aviso(aviso)
        self.env.invalidate_all()   # el cierre lo hace otra petición: ``amount_paid`` no puede venir del caché
        tx._post_process()
        self.env.invalidate_all()


@tagged('post_install', '-at_install')
class TestReintentoConYappy(YappyDeLaCompra):

    def test_mientras_la_orden_puede_estar_viva_no_se_abre_otra(self):
        compra = self.compra_lista()
        tx = self.abrir_yappy()
        self.hace(tx, timedelta(minutes=5, seconds=30))   # Yappy la cierra a los 5: el aviso puede venir en camino
        estado = compra._como_lo_ve()
        self.assertEqual((estado['pago_en_camino'], estado['puede_pagar']), (True, False))
        self.assertIn('unos minutos', estado['aviso_de_pago'])
        self.assertIn('en camino', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        self.assertFalse(self.orden._has_to_be_paid() or self.orden._has_to_be_signed())
        with self.assertRaisesRegex(ValidationError, 'en camino'), self.env.cr.savepoint():
            self.abrir_yappy()
        with self.assertRaises(UserError):
            self.sacar()

    def test_pasada_la_vida_de_la_orden_paga_otra_vez_por_el_mismo_total(self):
        compra = self.compra_lista()
        total, casa = self.orden.amount_total, self.orden.partner_shipping_id
        self.vencer(self.abrir_yappy())
        estado = compra._como_lo_ve()
        self.assertEqual((estado['situacion'], estado['pago_en_camino'], estado['puede_pagar'], estado['edita']),
                         ('pago', False, True, False))
        self.assertIn('no pague otra vez', estado['aviso_de_pago'])
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago(total))
        self.assertTrue(self.orden._has_to_be_paid())
        self.assertIn(compra._ruta(), self.sacar(), 'el mismo enlace, también para el equipo')
        r = compra._pagar({'huella': estado['huella']})
        self.assertIn('/my/orders/', r.get('ir') or '', r)
        # El total y la entrega siguen quietos: el aviso del primero todavía puede llegar.
        self.assertTrue(compra._poner_entrega({'version': compra.version, 'opcion': 'mapa'})['cerrado'])
        segunda = self.abrir_yappy()
        self.assertEqual((segunda.amount, self.orden.partner_shipping_id), (total, casa))
        self.assertTrue(compra._como_lo_ve()['pago_en_camino'], 'la nueva también se espera')
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.abrir_yappy()

    def test_si_cancela_o_yappy_la_rechaza_puede_pagar_enseguida(self):
        compra = self.compra_lista()
        for aviso in ('C', 'R', 'X'):
            self.llega(self.abrir_yappy(), aviso)
            estado = compra._como_lo_ve()
            self.assertEqual((estado['situacion'], estado['puede_pagar']), ('abierto', True), aviso)

    def test_el_aviso_del_primero_llega_tarde_con_el_segundo_abierto(self):
        compra = self.compra_lista()
        primera = self.abrir_yappy()
        self.vencer(primera)
        segunda = self.abrir_yappy()
        self.llega(primera, 'E')
        self.assertEqual((primera.state, self.orden.state, segunda.state), ('done', 'sale', 'pending'))
        self.assertEqual(compra._como_lo_ve(), {'situacion': 'pagada'})
        self.assertTrue(self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total), 'ya no se cobra otra vez')
        self.llega(segunda, 'E')   # igual aprobó la segunda en su app
        self.assertEqual((segunda.state, segunda.dcasa_yappy_revision), ('error', True))
        self.assertTrue(self.tareas('ya estaba pagado'), 'alguien le devuelve uno')
        self.assertEqual(self.env['account.payment'].sudo().search_count(
            [('payment_transaction_id', 'in', (primera | segunda).ids)]), 1)

    def test_el_aviso_del_primero_llega_tarde_con_el_segundo_pagado(self):
        self.compra_lista()
        primera = self.abrir_yappy()
        self.vencer(primera)
        segunda = self.abrir_yappy()
        self.llega(segunda, 'E')
        self.llega(primera, 'E')
        self.assertEqual((segunda.state, self.orden.state), ('done', 'sale'))
        self.assertEqual((primera.state, primera.dcasa_yappy_revision), ('error', True))
        self.assertTrue(self.tareas('ya estaba pagado'))
        self.assertEqual(self.env['account.payment'].sudo().search_count(
            [('payment_transaction_id', 'in', (primera | segunda).ids)]), 1)

    def test_si_el_total_cambio_el_aviso_tarde_va_a_una_persona(self):
        self.compra_lista()
        tx = self.abrir_yappy()
        self.vencer(tx)
        self.orden.order_line.filtered(lambda ln: not ln._dcasa_es_envio())[:1].price_unit += 5   # el equipo
        self.llega(tx, 'E')
        self.assertEqual((tx.state, tx.dcasa_yappy_revision, self.orden.state), ('error', True, 'sent'))
        self.assertTrue(self.tareas('no cuadra'))

    # --- El dinero entró y lo mira una persona ------------------------------------------------------------------------

    def en_revision(self):
        """Pagó por Yappy, pero el equipo cambió el total mientras tanto: ni se confirma ni se pierde."""
        compra = self.compra_lista()
        tx = self.abrir_yappy()
        self.orden.order_line.filtered(lambda ln: not ln._dcasa_es_envio())[:1].price_unit += 5
        self.llega(tx, 'E')
        self.assertTrue(tx.dcasa_yappy_revision)
        return compra, tx

    def test_con_un_cobro_en_revision_se_le_avisa_que_no_pague_otra_vez(self):
        compra, _tx = self.en_revision()
        estado = compra._como_lo_ve()
        self.assertIn('Ya nos llegó un pago', estado['aviso_de_pago'])
        self.assertIn('no pague otra vez', estado['aviso_de_pago'])
        self.assertEqual((estado['situacion'], estado['puede_pagar']), ('abierto', True), 'es un aviso, no un freno')

    def test_el_aviso_de_revision_se_quita_al_hacer_la_tarea(self):
        compra, tx = self.en_revision()
        tarea = self.tareas('no cuadra')
        tarea[:1].action_feedback(feedback='Se le devolvió')   # con una que lo resuelva basta
        self.env.invalidate_all()
        self.assertTrue(tx.dcasa_yappy_revision, 'el módulo no la quita nunca')
        self.assertFalse(compra._como_lo_ve()['aviso_de_pago'])
        self.assertNotEqual(self.pedir_enlace()['estado'], 'pago_en_revision')

    def test_hacer_la_tarea_de_sin_aviso_no_quita_el_de_revision(self):
        compra, tx = self.en_revision()
        self.orden.activity_schedule('mail.mail_activity_data_todo', user_id=self.env.uid, note=tx.dcasa_yappy_orden,
                                     summary=f'Yappy: sin aviso de pago ({tx.dcasa_yappy_orden})').action_feedback()
        self.assertTrue(compra._como_lo_ve()['aviso_de_pago'])

    def test_con_un_cobro_en_revision_el_asistente_lo_pasa_a_una_persona(self):
        self.en_revision()
        for herramienta in ('enlace_de_pago', 'pagar_con_tarjeta'):
            r = self.salida(herramienta, {})
            self.assertEqual(r['estado'], 'pago_en_revision', herramienta)
            self.assertIn('pasar_a_vendedora', r['instruccion'])
            self.assertNotIn('/mi-compra/', str(r))
        _nada, r = self.env['brian.herramientas']._j_pago_cotizacion_elegida(
            self.orden, None, herramienta='datos_de_transferencia', que='dato de cuenta')
        self.assertEqual(r['estado'], 'pago_en_revision', 'tampoco los datos de la cuenta')
        self.conv.sudo().write({'pago_enlace_orden_id': self.orden.id, 'pago_enlace_url': self.sacar()})
        self.assertTrue(self.conv._pago_enlace_no_sirve(self.ajustes), 'ni el recordatorio le vuelve a cobrar')

    def test_un_cobro_de_tilopay_en_revision_avisa_igual(self):
        compra = self.compra_lista()
        tilopay = self.env['payment.provider'].sudo().search([('code', '=', 'tilopay')], limit=1)
        if not tilopay:
            self.skipTest('sin dcasa_pago_tilopay (no es dependencia)')
        tx = self.pagar(self.orden, 'draft')
        tx.provider_id = tilopay
        tx._dcasa_tilopay_aplicar_total_distinto('', 'el pedido ahora vale otra cosa')
        self.assertEqual((tx.state, tx.dcasa_tilopay_revision), ('error', True))
        self.assertIn('Ya nos llegó un pago', compra._como_lo_ve()['aviso_de_pago'])
        self.assertEqual(self.pedir_enlace()['estado'], 'pago_en_revision')
        self.tareas('Tilopay: cobro que no cuadra')[:1].action_feedback()
        self.env.invalidate_all()
        self.assertFalse(compra._como_lo_ve()['aviso_de_pago'])

    def test_un_pago_en_camino_de_otra_pasarela_sigue_frenando(self):
        self.compra_lista()
        tx = self.pagar(self.orden, 'pending')   # sin orden de Yappy: no se sabe cuánto vive
        self.env.cr.execute('UPDATE payment_transaction SET create_date = %s WHERE id = %s',
                            [fields.Datetime.now() - timedelta(hours=3), tx.id])
        self.env.invalidate_all()
        self.assertIn('en camino', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))

    def test_el_asistente_le_da_el_mismo_enlace_para_reintentar(self):
        compra = self.compra_lista()
        self.vencer(self.abrir_yappy())
        r = self.pedir_enlace()
        self.assertEqual(r['estado'], 'pago_en_proceso')
        self.assertTrue((r.get('enlace') or '').endswith(compra._ruta()), r)
        self.assertIn('no pague otra vez', r['frase_para_el_cliente'])


@tagged('post_install', '-at_install')
class TestReintentoPorHttp(YappyDeLaCompra, CompraHttpCase):

    def test_la_pagina_del_pedido_espera_y_despues_deja_pagar(self):
        compra = self.registro
        self.sus_datos(compra)
        self.marcar(compra)
        tx = self.abrir_yappy()
        self.env.flush_all()
        html = self.url_open(self.url_del_pedido() + '&showPaymentModal=true').text
        self.assertIn('en camino', html)
        self.assertNotIn('o_payment_form', html)
        self.vencer(tx)
        html = self.url_open(self.url_del_pedido() + '&showPaymentModal=true').text
        self.assertIn('no pague otra vez', html)
        self.assertIn('o_payment_form', html)
        r = self.url_open(f'/my/orders/{self.orden.id}/transaction', data=json.dumps({'params': {
            'access_token': self.orden._portal_ensure_token(), 'provider_id': self.yappy.id,
            'payment_method_id': self.env.ref('dcasa_pago_yappy.payment_method_yappy').id, 'token_id': None,
            'amount': self.orden.amount_total, 'flow': 'direct', 'tokenization_requested': False,
            'landing_route': '/x', 'is_validation': False}}), headers={'Content-Type': 'application/json'}).json()
        self.assertNotIn('error', r)
        self.env.invalidate_all()
        self.assertEqual(self.orden.transaction_ids.mapped('amount'), [self.orden.amount_total] * 2)


    def test_la_pagina_del_pedido_avisa_del_cobro_en_revision(self):
        self.sus_datos(self.registro)
        self.marcar(self.registro)
        tx = self.abrir_yappy()
        self.orden.order_line.filtered(lambda ln: not ln._dcasa_es_envio())[:1].price_unit += 5
        self.llega(tx, 'E')
        self.env.flush_all()
        html = self.url_open(self.url_del_pedido() + '&showPaymentModal=true').text
        self.assertIn('Ya nos llegó un pago', html)
        self.assertIn('Ya nos llegó un pago', html.split('o_payment_form')[0].rsplit('sign-dialog', 1)[-1],
                      'también dentro de la ventana de pagar')


@tagged('post_install', '-at_install')
class TestReintentoEnElNavegador(YappyDeLaCompra, CompraNavegadorCase):

    def test_la_pagina_se_pone_al_dia_sola(self):
        self.sus_datos(self.registro)
        self.marcar(self.registro)
        self.hace(self.abrir_yappy(), VIDA_DE_UNA_ORDEN_DE_YAPPY - timedelta(seconds=8))
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => /en camino/.test(texto("#o_no_paga")), "que está en camino");
    if (visto("#o_pagar")) { throw new Error("todavía no se paga otra vez"); }
    for (let i = 0; i < 4 && !visto("#o_pagar"); i++) { await esperar(() => visto("#o_pagar"), "").catch(() => {}); }
    const pagar = visto("#o_pagar");
    if (!pagar || pagar.disabled) { throw new Error("no le dio el botón sola"); }
    if (!/no pague otra vez/.test(texto("#o_no_paga"))) { throw new Error(texto("#o_no_paga")); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None, timeout=60)


@tagged('post_install', '-at_install')
class TestCapturasDelReintento(YappyDeLaCompra, TestCapturasDeLaCompra):

    def test_1_los_avisos(self):
        self.sus_datos(self.registro)
        self.marcar(self.registro)
        tx = self.abrir_yappy()

        def las_dos(nombre):
            self.fotos(self.ruta, [['ver', '#o_no_paga'], ['foto', f'{nombre}_compra']])
            self.fotos(self.url_del_pedido(), [['ver', 'body'], ['foto', f'{nombre}_pedido', 'pantalla']])

        def la_ventana(nombre):
            self.fotos(self.url_del_pedido(), [
                ['tocar', 'a[data-bs-target="#modalaccept"]:visible'], ['ver', '#sign-dialog .o_dcasa_reintento'],
                ['foto', f'{nombre}_ventana', 'pantalla']])
        las_dos('1_en_camino')
        self.vencer(tx)
        las_dos('2_reintentar')
        la_ventana('2_reintentar')
        self.orden.order_line.filtered(lambda ln: not ln._dcasa_es_envio())[:1].price_unit += 5
        self.llega(tx, 'E')
        las_dos('3_en_revision')
        la_ventana('3_en_revision')
