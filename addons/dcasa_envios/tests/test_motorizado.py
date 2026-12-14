"""El envío no es venta y se le paga al motorizado por entrega (el dueño, 2026-12-08).

Lo que se prueba: con la cuenta de los envíos por pagar vacía todo sigue como antes (el envío es venta); con ella
puesta, el envío de la factura va a esa cuenta de pasivo y el estado de resultados no lo cuenta como venta; al validar
la salida queda el envío por pagar y le llega a contabilidad por Telegram con «Permitir»; pagar hace la factura del
proveedor y su pago, como la persona y una sola vez; los ajustes solo los cambian Gerencia y contabilidad (pantalla y
MCP); un error del pago nunca tumba la entrega. Datos inventados (precios de juguete del fixture).
"""
import re
from datetime import date
from itertools import count
from pathlib import Path
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.addons.dcasa_brian.models import telegram as brian_telegram
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from ..models import motorizado as M
from .test_promocion import PromocionComun

_updates = count(9100)
_mensajes = count(910)
HERRAMIENTAS = ('envios_por_pagar', 'pagar_envio_al_motorizado', 'ver_ajustes_del_motorizado',
                'cambiar_ajustes_del_motorizado')


class MotorizadoComun(PromocionComun):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contadora = new_test_user(cls.env, login='cont_motorizado', name='Contadora Motorizado',
                                      groups='base.group_user,account.group_account_user')
        cls.bodega = new_test_user(cls.env, login='bod_motorizado', name='Bodega Motorizado',
                                   groups='base.group_user,stock.group_stock_user')
        cls.caja = new_test_user(cls.env, login='caja_motorizado', name='Caja Motorizado',
                                 groups='base.group_user,dcasa_base.group_caja')
        cls.cuenta = cls.env['account.account'].create({
            'code': 'ZZ2199', 'name': 'Envíos por pagar al motorizado (prueba)', 'account_type': 'liability_current'})
        cls.ingresos = cls.env['account.account'].search([('account_type', '=', 'income')], limit=1)
        cls.motorizado = cls.env['res.partner'].create({'name': 'Motorizado Inventado'})
        cls.diario = cls.env['account.journal'].search(
            [('type', '=', 'cash'), ('company_id', '=', cls.env.company.id)], limit=1)
        cls.cliente.write({'phone': '+507 6000-0000', 'email': 'cliente.envio@example.com'})

    def setUp(self):
        super().setUp()
        self.hoy = date(2026, 12, 1)   # sin la promoción de noviembre: el envío cuesta lo normal
        brian_telegram._mensajes.clear()
        self.Enlace = self.env['brian.telegram.enlace'].sudo()
        self.enviar = MagicMock(side_effect=lambda *a, **k: {'message_id': next(_mensajes)})
        for nombre, simulado in (('_enviar', self.enviar), ('_api', MagicMock(return_value=True))):
            parche = patch.object(type(self.Enlace), nombre, simulado)
            parche.start()
            self.addCleanup(parche.stop)

    # -- armar el caso -----------------------------------------------------------------------------------------

    def poner_ajustes(self, cuenta=True):
        self.env.company._dcasa_motorizado_poner(self.cuenta if cuenta else self.env['account.account'],
                                                 self.motorizado, self.diario)

    def venta_facturada(self, envio='Costa Inventada'):
        """Sofá ($150 + ITBMS) y el envío ($45): confirmada, facturada desde la venta y cobrada."""
        orden = self.orden((self.sofa, 1))
        if envio:
            self.poner(orden, envio)
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create({})._create_payments()
        return orden, factura

    def despachar(self, orden, usuario=None):
        """Bodega valida la salida (como lo hace su panel: toda la cantidad, sin entrega pendiente)."""
        entrega = orden.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing').with_user(
            usuario or self.bodega)
        entrega.action_assign()
        for movimiento in entrega.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        entrega.move_ids.picked = True
        entrega.with_context(skip_backorder=True).button_validate()
        self.assertEqual(entrega.state, 'done')
        return entrega.with_user(self.env.user)

    def por_pagar(self, orden):
        return self.env['dcasa.envio.motorizado'].search([('orden_id', '=', orden.id)])

    def vincular(self, usuario, chat_id):
        return self.Enlace.create({'user_id': usuario.id, 'chat_id': chat_id})

    def avisos_a(self, chat_id):
        return [c for c in self.enviar.call_args_list if str(c.args[0]) == chat_id]

    def pulsar(self, dato, chat_id):
        return self.Enlace._procesar_update({'update_id': next(_updates), 'callback_query': {
            'id': 'cb-motorizado', 'data': dato, 'from': {'id': int(chat_id)},
            'message': {'message_id': 77, 'chat': {'id': int(chat_id), 'type': 'private'},
                        'reply_markup': {'inline_keyboard': []}}}})

    def ventas_del_periodo(self):
        hoy = fields.Date.context_today(self.env.user)
        return self.env['dcasa.reporte.contable'].estado_resultados(str(hoy.replace(day=1)), str(hoy))['secciones']

    def total_de_ventas(self):
        return next(s['total'] for s in self.ventas_del_periodo() if s['clave'] == 'ventas')

    def facturas_del_motorizado(self):
        return self.env['account.move'].search([('move_type', '=', 'in_invoice'),
                                                ('partner_id', '=', self.motorizado.id)])


@tagged('post_install', '-at_install')
class TestElEnvioNoEsVenta(MotorizadoComun):

    def test_de_fabrica_los_ajustes_estan_vacios_y_el_envio_se_factura_como_venta(self):
        empresa = self.env.company
        self.assertFalse(empresa.dcasa_envio_cuenta_pasivo_id, 'el número lo escoge la contadora: PENDIENTE')
        self.assertFalse(empresa.dcasa_motorizado_id)
        self.assertFalse(empresa.dcasa_motorizado_diario_id)
        antes = self.total_de_ventas()
        orden, factura = self.venta_facturada()
        envio = factura.invoice_line_ids.filtered(lambda ln: ln.sale_line_ids._dcasa_es_envio())
        self.assertAlmostEqual(sum(envio.mapped('price_subtotal')), 45.0, places=2, msg='el envío va en la factura')
        self.assertEqual(envio.account_id.account_type, 'income', 'sin la cuenta, el envío es venta como siempre')
        self.assertAlmostEqual(self.total_de_ventas() - antes, 195.0, places=2, msg='sofá ($150) y envío ($45)')
        self.despachar(orden)
        self.assertFalse(self.por_pagar(orden), 'sin ajustes no se prepara nada')

    def test_con_la_cuenta_el_envio_va_al_pasivo_y_el_reporte_de_ventas_no_lo_cuenta(self):
        self.poner_ajustes()
        antes = self.total_de_ventas()
        _orden, factura = self.venta_facturada()
        self.assertAlmostEqual(factura.amount_untaxed, 195.0, places=2, msg='la clienta paga productos y envío')
        envio = factura.invoice_line_ids.filtered(lambda ln: ln.sale_line_ids._dcasa_es_envio())
        self.assertEqual(envio.account_id, self.cuenta)
        productos = factura.invoice_line_ids - envio
        self.assertEqual(productos.account_id.account_type, 'income', 'los productos siguen siendo venta')
        self.assertAlmostEqual(self.total_de_ventas() - antes, 150.0, places=2, msg='solo el sofá es venta')
        self.assertAlmostEqual(-sum(factura.line_ids.filtered(lambda ln: ln.account_id == self.cuenta)
                                    .mapped('balance')), 45.0, places=2, msg='se le debe al motorizado')

    def test_la_cuenta_tiene_que_ser_de_pasivo_y_el_diario_de_banco_o_efectivo(self):
        with self.assertRaises(ValidationError):
            self.env.company.dcasa_envio_cuenta_pasivo_id = self.ingresos
        por_pagar = self.env['account.account'].search([('account_type', '=', 'liability_payable')], limit=1)
        with self.assertRaises(ValidationError, msg='«por pagar» es la del saldo de proveedores, no esta'):
            self.env.company.dcasa_envio_cuenta_pasivo_id = por_pagar
        ventas = self.env['account.journal'].search([('type', '=', 'sale')], limit=1)
        with self.assertRaises(ValidationError):
            self.env.company.dcasa_motorizado_diario_id = ventas


@tagged('post_install', '-at_install')
class TestPagarAlMotorizado(MotorizadoComun):

    def test_al_despachar_queda_por_pagar_y_le_llega_a_contabilidad_por_telegram(self):
        self.poner_ajustes()
        self.vincular(self.contadora, '5553001')
        self.vincular(self.caja, '5553002')
        orden, _factura = self.venta_facturada()
        self.assertFalse(self.por_pagar(orden), 'nada antes de despachar')
        entrega = self.despachar(orden)
        registro = self.por_pagar(orden)
        self.assertEqual((registro.estado, registro.entrega_id, registro.monto), ('por_pagar', entrega, 45.0))
        (aviso,) = self.avisos_a('5553001')
        self.assertIn(f'Bodega despachó {entrega.name}', aviso.args[1])
        self.assertIn('Factura del proveedor a Motorizado Inventado por $45.00', aviso.args[1])
        accion = self.env['brian.accion'].search([('herramienta', '=', 'pagar_envio_al_motorizado')])
        self.assertEqual((accion.estado, accion.canal, accion.create_uid), ('por_confirmar', 'sistema',
                                                                            self.contadora))
        self.assertEqual(aviso.kwargs['botones'], self.Enlace._botones(accion.id))
        self.assertFalse(self.avisos_a('5553002'), 'Caja no paga: no le llega')
        self.assertFalse(self.facturas_del_motorizado(), 'nada se paga sin que una persona lo permita')
        # «Permitir» en Telegram.
        self.pulsar(f'brian:c:{accion.id}', '5553001')
        self.assertIn('Listo, hecho', self.avisos_a('5553001')[-1].args[1])
        self.assertEqual((registro.estado, registro.pagado_por), ('pagado', self.contadora))
        factura = registro.factura_id
        self.assertEqual((factura.move_type, factura.state, factura.partner_id), ('in_invoice', 'posted',
                                                                                  self.motorizado))
        self.assertEqual(factura.create_uid, self.contadora, 'la hace la persona, sin sudo')
        self.assertEqual(factura.invoice_line_ids.account_id, self.cuenta)
        self.assertAlmostEqual(factura.amount_total, 45.0, places=2)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(registro.pago_id.journal_id, self.diario)
        cuenta = self.env['account.move.line'].search([('account_id', '=', self.cuenta.id),
                                                       ('parent_state', '=', 'posted')])
        self.assertAlmostEqual(sum(cuenta.mapped('balance')), 0.0, places=2, msg='la cuenta del motorizado, en cero')
        self.assertIn('Envío pagado al motorizado', orden.message_ids[:1].body)

    def test_cada_venta_se_paga_una_sola_vez(self):
        self.poner_ajustes()
        self.vincular(self.contadora, '5553011')
        orden, _factura = self.venta_facturada()
        entrega = self.despachar(orden)
        registro = self.por_pagar(orden)
        tarjeta = self.env['brian.accion'].search([('herramienta', '=', 'pagar_envio_al_motorizado')])
        # Gerencia paga desde la pantalla.
        registro.with_user(self.gerencia).action_pagar()
        self.assertEqual((registro.estado, registro.pagado_por), ('pagado', self.gerencia))
        self.assertEqual(tarjeta.estado, 'rechazada', 'la tarjeta de Telegram de la contadora queda cerrada')
        # Otra vez por la pantalla, por Brian, por la tarjeta vieja y al volver a validar: nada se duplica.
        with self.assertRaisesRegex(UserError, 'ya se le pagó'):
            registro.with_user(self.gerencia).action_pagar()
        otra = self.env['brian.herramientas'].with_user(self.contadora).ejecutar(
            'pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
        self.assertFalse(otra.get('requiere_confirmacion'), otra)
        self.assertIn('ya se le pagó', otra['error'])
        self.pulsar(f'brian:c:{tarjeta.id}', '5553011')
        self.env['dcasa.envio.motorizado']._preparar_de_la_entrega(entrega)
        self.assertEqual(len(self.por_pagar(orden)), 1)
        self.assertEqual(len(self.facturas_del_motorizado()), 1)
        self.assertEqual(len(registro.factura_id.matched_payment_ids), 1, 'un solo pago')
        # Y si dos toques llegan a la vez, el segundo ve la fila ya pagada (la bloquea antes) y no repite.
        self.assertTrue(registro.with_user(self.gerencia)._pagar()['repetido'])

    def test_por_brian_y_el_mcp(self):
        self.poner_ajustes()
        orden, _factura = self.venta_facturada()
        self.despachar(orden)
        Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
        lista = Herramientas.ejecutar('envios_por_pagar')
        self.assertTrue(lista['ok'], lista)
        self.assertEqual(lista['datos']['por_pagar'], 1)
        self.assertEqual(lista['datos']['envios'][0]['venta'], orden.name)
        self.assertEqual(lista['datos']['envios'][0]['monto'], '$45.00')
        respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        self.assertIn('Pago de $45.00 por', respuesta['resumen'])
        self.assertFalse(self.facturas_del_motorizado(), 'nada antes de confirmar')
        hecho = Herramientas.confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.por_pagar(orden).estado, 'pagado')
        todos = Herramientas.ejecutar('envios_por_pagar', {'todos': True})['datos']
        self.assertEqual((todos['por_pagar'], todos['envios'][0]['estado']), (0, 'Pagado'))

    def test_si_falto_prepararlo_al_despachar_brian_lo_prepara_al_pagar(self):
        """Los ajustes se pusieron después de despachar: se paga igual por Brian (la factura ya llevaba el envío)."""
        self.poner_ajustes()
        orden, _factura = self.venta_facturada()
        with patch.object(type(self.env['dcasa.envio.motorizado']), '_preparar_de_la_entrega',
                          return_value=self.env['dcasa.envio.motorizado']):
            self.despachar(orden)
        self.assertFalse(self.por_pagar(orden))
        Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
        respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
        self.assertTrue(Herramientas.confirmar(respuesta['accion_id'])['ok'])
        self.assertEqual(self.por_pagar(orden).estado, 'pagado')

    def test_si_al_confirmar_no_se_puede_preparar_lo_dice_y_no_paga_nada(self):
        """Entre la tarjeta y el «Permitir» algo cambió y ya no se pudo preparar: un error claro, sin pago a medias."""
        self.poner_ajustes()
        orden, _factura = self.venta_facturada()
        Motorizado = type(self.env['dcasa.envio.motorizado'])
        with patch.object(Motorizado, '_preparar_de_la_entrega', return_value=self.env['dcasa.envio.motorizado']):
            self.despachar(orden)
            Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
            respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
            self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
            hecho = Herramientas.confirmar(respuesta['accion_id'])
        self.assertFalse(hecho['ok'], hecho)
        self.assertIn('No pude preparar el envío por pagar', hecho['error'])
        self.assertFalse(self.por_pagar(orden))
        self.assertFalse(self.facturas_del_motorizado())

    def test_lo_que_no_se_puede_pagar_lo_dice_antes_de_la_tarjeta(self):
        Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
        orden, _factura = self.venta_facturada()
        casos = ((orden.name, 'todavía no sale de bodega'), ('S99999', 'No encontré'))
        for entrega, error in casos:
            with self.subTest(entrega=entrega):
                respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': entrega}, canal='mcp')
                self.assertFalse(respuesta.get('requiere_confirmacion'), respuesta)
                self.assertIn(error, respuesta['error'])
        self.despachar(orden)
        respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
        self.assertIn('Faltan los ajustes del motorizado', respuesta['error'])
        # Facturada antes de poner la cuenta: su envío quedó como venta, no hay nada que pagar por aquí.
        self.poner_ajustes()
        respuesta = Herramientas.ejecutar('pagar_envio_al_motorizado', {'entrega': orden.name}, canal='mcp')
        self.assertIn('no llevó envío a la cuenta', respuesta['error'])

    def test_una_venta_sin_envio_no_deja_nada_por_pagar(self):
        self.poner_ajustes()
        orden, _factura = self.venta_facturada(envio=None)
        self.despachar(orden)
        self.assertFalse(self.por_pagar(orden))

    def test_un_error_del_pago_nunca_tumba_la_entrega(self):
        self.poner_ajustes()
        orden, _factura = self.venta_facturada()
        with patch.object(type(self.env['dcasa.envio.motorizado']), '_monto_de_la_venta',
                          side_effect=RuntimeError('falla de prueba')):
            entrega = self.despachar(orden)
        self.assertEqual(entrega.state, 'done')
        self.assertFalse(self.por_pagar(orden))


@tagged('post_install', '-at_install')
class TestPermisosDelMotorizado(MotorizadoComun):

    def test_solo_gerencia_y_contabilidad(self):
        self.poner_ajustes()
        orden, _factura = self.venta_facturada()
        self.despachar(orden)
        registro = self.por_pagar(orden)
        for usuario in (self.caja, self.vendedora, self.bodega):
            with self.subTest(usuario=usuario.login):
                with self.assertRaises(AccessError):
                    registro.with_user(usuario).read(['monto'])
                with self.assertRaises(AccessError):
                    registro.with_user(usuario).action_pagar()
                with self.assertRaises(AccessError):
                    self.env['dcasa.envio.motorizado.ajustes'].with_user(usuario).create({}).action_guardar()
                catalogo = {h['name'] for h in self.env['brian.herramientas'].with_user(usuario).catalogo()}
                self.assertFalse(set(HERRAMIENTAS) & catalogo)
        self.assertEqual(registro.estado, 'por_pagar')
        for usuario in (self.contadora, self.gerencia):
            catalogo = {h['name'] for h in self.env['brian.herramientas'].with_user(usuario).catalogo()}
            self.assertTrue(set(HERRAMIENTAS) <= catalogo, usuario.login)
            self.assertEqual(registro.with_user(usuario).monto, 45.0)
        with self.assertRaises(AccessError, msg='el registro lo escribe solo el sistema'):
            registro.with_user(self.gerencia).write({'estado': 'pagado'})

    def test_las_herramientas_sensibles_y_cortas(self):
        especificaciones = self.env['brian.herramientas']._todas()
        niveles = {nombre: especificaciones[nombre]['nivel'] for nombre in HERRAMIENTAS}
        self.assertEqual(niveles, {'envios_por_pagar': 'lectura', 'pagar_envio_al_motorizado': 'sensible',
                                   'ver_ajustes_del_motorizado': 'lectura',
                                   'cambiar_ajustes_del_motorizado': 'sensible'})
        for nombre in HERRAMIENTAS:
            self.assertLess(len(especificaciones[nombre]['descripcion']), 260, nombre)
        politica = self.env['brian.politica']
        for nombre in ('pagar_envio_al_motorizado', 'cambiar_ajustes_del_motorizado'):
            self.assertTrue(hasattr(politica, f'_verificar_{nombre}'), nombre)
            self.assertTrue(hasattr(politica, f'_resumir_{nombre}'), nombre)

    def test_sin_sudo_sobre_la_contabilidad(self):
        """La factura y el pago al motorizado los hace la persona: ni un ``sudo()`` sobre asientos ni pagos."""
        carpeta = Path(M.__file__).resolve().parent
        for archivo in ('motorizado.py', 'herramientas_motorizado.py'):
            texto = (carpeta / archivo).read_text(encoding='utf-8')
            self.assertFalse(re.search(r"env\[['\"]account\.(move|move\.line|payment)['\"]\]\s*\.sudo\(\)", texto),
                             archivo)


@tagged('post_install', '-at_install')
class TestAjustesDelMotorizado(MotorizadoComun):

    def test_la_pantalla_guarda_y_deja_quien_lo_cambio(self):
        asistente = self.env['dcasa.envio.motorizado.ajustes'].with_user(self.contadora).create({
            'cuenta_id': self.cuenta.id, 'motorizado_id': self.motorizado.id, 'diario_id': self.diario.id})
        asistente.action_guardar()
        empresa = self.env.company
        self.assertEqual((empresa.dcasa_envio_cuenta_pasivo_id, empresa.dcasa_motorizado_id,
                          empresa.dcasa_motorizado_diario_id), (self.cuenta, self.motorizado, self.diario))
        self.assertIn('Ajustes del motorizado cambiados por Contadora Motorizado',
                      empresa.partner_id.message_ids[0].body)
        de_nuevo = self.env['dcasa.envio.motorizado.ajustes'].with_user(self.gerencia).create({})
        self.assertEqual(de_nuevo.cuenta_id, self.cuenta, 'la pantalla abre con lo guardado')
        de_nuevo.write({'cuenta_id': False})
        de_nuevo.action_guardar()
        self.assertFalse(empresa.dcasa_envio_cuenta_pasivo_id, 'vacía: el envío vuelve a ser venta')

    def test_por_el_mcp_cambiarlos_es_sensible(self):
        Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
        respuesta = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {
            'cuenta': 'ZZ2199', 'motorizado': 'Motorizado Inventado', 'diario': self.diario.code}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        self.assertIn('Ahora: cuenta: ZZ2199', respuesta['resumen'])
        self.assertFalse(self.env.company.dcasa_envio_cuenta_pasivo_id, 'nada antes de confirmar')
        self.assertTrue(Herramientas.confirmar(respuesta['accion_id'])['ok'])
        self.assertEqual(self.env.company.dcasa_envio_cuenta_pasivo_id, self.cuenta)
        vistos = Herramientas.ejecutar('ver_ajustes_del_motorizado')['datos']
        self.assertIn('ZZ2199', vistos['cuenta'])
        self.assertIn('no es venta', vistos['envio_en_la_factura'])
        mala = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {'cuenta': self.ingresos.code}, canal='mcp')
        self.assertIn('no es una cuenta de pasivo', mala['error'])
        vaciar = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {'vaciar': True}, canal='mcp')
        self.assertIn('vuelve a facturarse como venta', vaciar['resumen'])
        self.assertTrue(Herramientas.confirmar(vaciar['accion_id'])['ok'])
        self.assertFalse(self.env.company.dcasa_envio_cuenta_pasivo_id)
        self.assertIn('vacía', Herramientas.ejecutar('ver_ajustes_del_motorizado')['datos']['cuenta'])

    def test_una_linea_que_no_es_envio_nunca_va_a_la_cuenta(self):
        """Sanidad del override: con la cuenta puesta, los productos siguen yendo a ventas."""
        self.poner_ajustes()
        orden = self.orden((self.sofa, 1), (self.mesa, 2))
        orden.action_confirm()
        valores = [linea._prepare_invoice_line() for linea in orden.order_line]
        self.assertFalse([v for v in valores if v.get('account_id') == self.cuenta.id])


@tagged('post_install', '-at_install')
class TestProductosYEnviosAparte(MotorizadoComun):
    """El Inicio, Brian (``reporte_del_dia``, también por el MCP) y Telegram no inflan las ventas con el envío: lo
    vendido es el sofá y el envío va aparte (el dueño, 2026-12-10: «que estas ventas no se vean infladas por lo que se
    paga en deliveries»). Con la cuenta de los envíos puesta o sin ella, el Inicio sigue cuadrando con Contabilidad."""

    def tarjeta(self, dia):
        return self.env['dcasa.tablero'].with_user(self.gerencia).ventas_del_periodo('rango', str(dia), str(dia))

    def vender(self, con_cuenta):
        if con_cuenta:
            self.poner_ajustes()
        dia = fields.Date.context_today(self.env.user)
        antes = self.tarjeta(dia)
        _orden, factura = self.venta_facturada()
        self.assertEqual(factura.date, dia)
        return antes, self.tarjeta(dia)

    def assertSeparado(self, antes, despues):
        def cuanto(clave):
            return round(despues['actual'][clave] - antes['actual'][clave], 2)
        self.assertEqual((cuanto('sin_itbms'), cuanto('envios')), (150.0, 45.0),
                         'lo vendido es el sofá; el envío, aparte')
        self.assertNotIn('productos', despues['actual'], 'ya no hay dos cifras de ventas: la venta es sin el envío')

        def diferencia(tarjeta):
            return (tarjeta['cuadre'] or {}).get('diferencia', 0.0)
        self.assertEqual(diferencia(despues), diferencia(antes), 'el envío no abre una diferencia con Contabilidad')

    def test_sin_la_cuenta_el_inicio_ya_separa_el_envio(self):
        self.assertSeparado(*self.vender(con_cuenta=False))

    def test_con_la_cuenta_separa_y_sigue_cuadrando_con_contabilidad(self):
        antes, despues = self.vender(con_cuenta=True)
        self.assertSeparado(antes, despues)
        # Con la cuenta puesta, Contabilidad ya no lo cuenta como venta: no hay nada que avisar.
        self.assertEqual(despues['envios_en_contabilidad'] or 0.0, antes['envios_en_contabilidad'] or 0.0)

    def test_sin_la_cuenta_dice_que_contabilidad_aun_lo_suma(self):
        antes, despues = self.vender(con_cuenta=False)
        self.assertEqual(round((despues['envios_en_contabilidad'] or 0.0) - (antes['envios_en_contabilidad'] or 0.0),
                               2), 45.0, 'Contabilidad aún cuenta el envío como venta: el Inicio lo dice aparte')

    def test_brian_y_el_mcp_dicen_productos_y_envios(self):
        self.poner_ajustes()
        self.venta_facturada()
        respuesta = self.env['brian.herramientas'].with_user(self.gerencia).ejecutar('reporte_del_dia')
        self.assertTrue(respuesta['ok'], respuesta)
        hoy = respuesta['datos']['ventas_de_hoy']
        self.assertIn('45.00', hoy['envios_sin_itbms'])
        self.assertNotIn('productos_sin_itbms', hoy, 'las ventas ya son sin el envío: no hace falta otra cifra')
        self.assertIn('motorizado', hoy['nota_envios'])

    def test_una_venta_sin_envio_no_suma_envios(self):
        dia = fields.Date.context_today(self.env.user)
        antes = self.tarjeta(dia)
        self.venta_facturada(envio=None)
        despues = self.tarjeta(dia)
        self.assertEqual(round(despues['actual']['envios'] - antes['actual']['envios'], 2), 0.0)
        self.assertEqual(round(despues['actual']['sin_itbms'] - antes['actual']['sin_itbms'], 2), 150.0)


@tagged('post_install', '-at_install')
class TestPagarSolo(MotorizadoComun):
    """«Pagar solo al motorizado» (el dueño, 2026-12-14: «que se haga solo cuando se valide, que se pueda apagar»).

    Apagado (de fábrica) todo sigue igual: llegan las tarjetas. Encendido, al validar la entrega se paga sin tarjetas,
    como quien lo encendió, con su acción en la bitácora de Brian. Si algo falla, llegan las tarjetas y queda la nota
    del porqué, y la entrega sale igual. Una sola vez por venta. Solo lo encienden Gerencia y contabilidad."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contadora2 = new_test_user(cls.env, login='cont2_motorizado', name='Otra Contadora',
                                       groups='base.group_user,account.group_account_user')

    def encender(self, usuario=None):
        asistente = self.env['dcasa.envio.motorizado.ajustes'].with_user(usuario or self.contadora).create({
            'cuenta_id': self.cuenta.id, 'motorizado_id': self.motorizado.id, 'diario_id': self.diario.id,
            'pagar_solo': True})
        asistente.action_guardar()
        return asistente

    def acciones(self):
        return self.env['brian.accion'].search([('herramienta', '=', M.HERRAMIENTA)])

    def notas(self, registro):
        return ' '.join(registro.message_ids.mapped('body'))

    def test_apagado_de_fabrica_sigue_pidiendo_permiso(self):
        empresa = self.env.company
        self.assertFalse(empresa.dcasa_motorizado_auto, 'apagado de fábrica: lo enciende el dueño')
        self.assertFalse(empresa.dcasa_motorizado_auto_por)
        self.poner_ajustes()
        self.vincular(self.contadora, '5554001')
        orden, _factura = self.venta_facturada()
        self.despachar(orden)
        registro = self.por_pagar(orden)
        self.assertEqual((registro.estado, registro.automatico), ('por_pagar', False))
        self.assertEqual(len(self.avisos_a('5554001')), 1, 'la tarjeta de siempre')
        self.assertEqual(self.acciones().estado, 'por_confirmar')
        self.assertFalse(self.facturas_del_motorizado())
        self.assertEqual(self.env['dcasa.envio.motorizado']._pagar_solo_tras_el_cobro(orden), '',
                         'apagado, «Pago correcto» tampoco paga')
        self.assertEqual(registro.estado, 'por_pagar')

    def test_encendido_paga_al_validar_sin_tarjetas(self):
        self.encender()
        empresa = self.env.company
        self.assertEqual((empresa.dcasa_motorizado_auto, empresa.dcasa_motorizado_auto_por),
                         (True, self.contadora))
        self.assertTrue(empresa.dcasa_motorizado_auto_desde)
        self.assertIn('«Pagar solo al motorizado» encendido por Contadora Motorizado', self.notas(empresa.partner_id))
        self.vincular(self.contadora, '5554011')
        self.vincular(self.contadora2, '5554012')
        orden, _factura = self.venta_facturada()
        entrega = self.despachar(orden)
        self.assertEqual(entrega.state, 'done')
        registro = self.por_pagar(orden)
        self.assertEqual((registro.estado, registro.automatico, registro.pagado_por), ('pagado', True,
                                                                                       self.contadora))
        self.assertFalse(self.avisos_a('5554011') + self.avisos_a('5554012'), 'sin tarjetas de Telegram')
        factura = registro.factura_id
        self.assertEqual((factura.move_type, factura.state, factura.partner_id), ('in_invoice', 'posted',
                                                                                  self.motorizado))
        self.assertEqual(factura.create_uid, self.contadora, 'a nombre de quien lo encendió, sin sudo')
        self.assertEqual(factura.invoice_line_ids.account_id, self.cuenta)
        self.assertAlmostEqual(factura.amount_total, 45.0, places=2)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(registro.pago_id.journal_id, self.diario)
        cuenta = self.env['account.move.line'].search([('account_id', '=', self.cuenta.id),
                                                       ('parent_state', '=', 'posted')])
        self.assertAlmostEqual(sum(cuenta.mapped('balance')), 0.0, places=2, msg='la cuenta del motorizado, en cero')
        (accion,) = self.acciones()
        self.assertEqual((accion.estado, accion.canal, accion.create_uid), ('hecha', 'sistema', self.contadora))
        for documento in (orden, entrega):
            self.assertIn('automático, autorizado por Contadora Motorizado', self.notas(documento), documento)
        listado = self.env['brian.herramientas'].with_user(self.contadora).ejecutar('envios_por_pagar')['datos']
        self.assertEqual(listado['por_pagar'], 0)

    def test_si_quien_lo_encendio_ya_no_puede_pagar_llegan_las_tarjetas(self):
        self.encender()
        self.contadora.write({'group_ids': [(3, self.env.ref('account.group_account_user').id)]})
        self.assertFalse(M.puede_pagar(self.contadora))
        self.vincular(self.contadora2, '5554021')
        orden, _factura = self.venta_facturada()
        entrega = self.despachar(orden)
        self.assertEqual(entrega.state, 'done', 'la entrega sale igual')
        registro = self.por_pagar(orden)
        self.assertEqual(registro.estado, 'por_pagar')
        self.assertFalse(self.facturas_del_motorizado())
        self.assertEqual(len(self.avisos_a('5554021')), 1, 'la tarjeta de siempre a quien sí puede pagar')
        for documento in (orden, entrega):
            self.assertIn('No se le pudo pagar solo el envío al motorizado', self.notas(documento))
            self.assertIn('ya no es de Gerencia ni de contabilidad', self.notas(documento))
        aviso = self.env['brian.herramientas'].with_user(self.contadora2).ejecutar(
            'ver_ajustes_del_motorizado')['datos']
        self.assertIn('No se está pagando solo', aviso['pagar_solo_aviso'])
        # Y la persona lo paga como siempre.
        tarjeta = self.acciones().filtered(lambda a: a.create_uid == self.contadora2)
        self.pulsar(f'brian:c:{tarjeta.id}', '5554021')
        self.assertEqual((registro.estado, registro.automatico), ('pagado', False))

    def test_si_la_contabilidad_falla_llegan_las_tarjetas_y_queda_el_porque(self):
        """Un periodo cerrado, un diario que no sirve…: el error de la contabilidad se dice y no queda nada a medias."""
        self.encender()
        self.vincular(self.contadora, '5554031')
        orden, _factura = self.venta_facturada()
        with patch.object(type(self.env['dcasa.envio.motorizado']), '_pagar',
                          side_effect=UserError('El periodo está cerrado (prueba).')):
            entrega = self.despachar(orden)
        self.assertEqual(entrega.state, 'done')
        registro = self.por_pagar(orden)
        self.assertEqual(registro.estado, 'por_pagar')
        self.assertFalse(self.facturas_del_motorizado())
        self.assertIn('El periodo está cerrado (prueba)', self.notas(orden))
        self.assertEqual(len(self.avisos_a('5554031')), 1, 'llega la tarjeta de siempre')
        estados = sorted(self.acciones().mapped('estado'))
        self.assertEqual(estados, ['error', 'por_confirmar'], 'el intento queda en la bitácora con su error')

    def test_un_error_inesperado_tampoco_tumba_la_entrega(self):
        self.encender()
        orden, _factura = self.venta_facturada()
        with patch.object(type(self.env['brian.herramientas']), 'ejecutar', side_effect=RuntimeError('falla')):
            entrega = self.despachar(orden)
        self.assertEqual(entrega.state, 'done')
        self.assertEqual(self.por_pagar(orden).estado, 'por_pagar')
        self.assertIn('error inesperado', self.notas(orden))

    def test_dos_veces_paga_una_sola(self):
        self.encender()
        orden, _factura = self.venta_facturada()
        entrega = self.despachar(orden)
        registro = self.por_pagar(orden)
        self.assertEqual(registro.estado, 'pagado')
        Motorizado = self.env['dcasa.envio.motorizado']
        Motorizado._preparar_de_la_entrega(entrega)
        self.assertEqual(Motorizado._pagar_solo_tras_el_cobro(orden), '', '«Pago correcto» después: ya está pagado')
        pagado, por_que = registro._pagar_solo()
        self.assertFalse(pagado)
        self.assertIn('ya se le pagó', por_que)
        self.assertTrue(registro.with_user(self.contadora).with_context(**{M.CLAVE_AUTO: True})._pagar()['repetido'])
        self.assertEqual(len(self.por_pagar(orden)), 1)
        self.assertEqual(len(self.facturas_del_motorizado()), 1)
        self.assertEqual(len(registro.factura_id.matched_payment_ids), 1, 'un solo pago')

    def test_si_salio_antes_de_facturar_lo_paga_el_cobro(self):
        """Bodega despachó antes de que existiera la factura: al despachar no hay nada que pagar; al cobrar, sí."""
        self.encender()
        orden = self.orden((self.sofa, 1))
        self.poner(orden, 'Costa Inventada')
        orden.action_confirm()
        self.despachar(orden)
        self.assertFalse(self.por_pagar(orden), 'sin factura, nada que pagar todavía')
        factura = orden._create_invoices()
        factura.action_post()
        linea = self.env['dcasa.envio.motorizado']._pagar_solo_tras_el_cobro(orden)
        self.assertIn('se le pagó solo al motorizado', linea)
        registro = self.por_pagar(orden)
        self.assertEqual((registro.estado, registro.automatico, registro.monto), ('pagado', True, 45.0))

    def test_solo_gerencia_y_contabilidad_lo_encienden_y_cada_cambio_queda_anotado(self):
        empresa = self.env.company
        for usuario in (self.caja, self.vendedora, self.bodega):
            with self.subTest(usuario=usuario.login):
                with self.assertRaises(AccessError):
                    self.env['dcasa.envio.motorizado.ajustes'].with_user(usuario).create(
                        {'pagar_solo': True}).action_guardar()
                with self.assertRaises(AccessError):
                    empresa.with_user(usuario)._dcasa_motorizado_poner_auto(True)
        self.assertFalse(empresa.dcasa_motorizado_auto)
        self.encender(self.gerencia)
        self.assertEqual(empresa.dcasa_motorizado_auto_por, self.gerencia)
        de_nuevo = self.env['dcasa.envio.motorizado.ajustes'].with_user(self.contadora).create({})
        self.assertTrue(de_nuevo.pagar_solo, 'la pantalla abre con lo guardado')
        self.assertIn('autorizado por Gerencia Envíos', de_nuevo.pagar_solo_estado)
        de_nuevo.action_guardar()
        self.assertEqual(empresa.dcasa_motorizado_auto_por, self.gerencia, 'guardar sin cambiarlo no lo pasa a otro')
        de_nuevo.write({'pagar_solo': False})
        de_nuevo.action_guardar()
        self.assertEqual((empresa.dcasa_motorizado_auto, empresa.dcasa_motorizado_auto_por,
                          empresa.dcasa_motorizado_auto_desde), (False, self.env['res.users'], False))
        notas = self.notas(empresa.partner_id)
        self.assertIn('«Pagar solo al motorizado» encendido por Gerencia Envíos', notas)
        self.assertIn('«Pagar solo al motorizado» apagado por Contadora Motorizado', notas)

    def test_por_el_mcp_se_ve_y_se_cambia_y_es_sensible(self):
        Herramientas = self.env['brian.herramientas'].with_user(self.contadora)
        vistos = Herramientas.ejecutar('ver_ajustes_del_motorizado')['datos']
        self.assertFalse(vistos['pagar_solo'])
        self.assertIn('apagado', vistos['pagar_solo_estado'])
        respuesta = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {'pagar_solo': True}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        self.assertIn('ahora: encendido a nombre de Contadora Motorizado', respuesta['resumen'])
        self.assertNotIn('• Ahora: cuenta', respuesta['resumen'], 'solo cambia el interruptor')
        self.assertFalse(self.env.company.dcasa_motorizado_auto, 'nada antes de confirmar')
        hecho = Herramientas.confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.env.company.dcasa_motorizado_auto_por, self.contadora)
        vistos = Herramientas.ejecutar('ver_ajustes_del_motorizado')['datos']
        self.assertEqual((vistos['pagar_solo'], vistos['pagar_solo_autorizado_por']), (True, 'Contadora Motorizado'))
        self.assertTrue(vistos['pagar_solo_desde'])
        self.assertNotIn('pagar_solo_aviso', vistos)
        apagar = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {'pagar_solo': False}, canal='mcp')
        self.assertIn('se vuelve a pedir permiso', apagar['resumen'])
        self.assertTrue(Herramientas.confirmar(apagar['accion_id'])['ok'])
        self.assertFalse(self.env.company.dcasa_motorizado_auto)
        nada = Herramientas.ejecutar('cambiar_ajustes_del_motorizado', {}, canal='mcp')
        self.assertIn('pagar_solo', nada['error'])
        spec = self.env['brian.herramientas']._todas()['cambiar_ajustes_del_motorizado']
        self.assertIn('pagar_solo', spec['parametros'])
