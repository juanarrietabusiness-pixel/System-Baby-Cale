"""El asistente cobra con el enlace propio de la cotización (decisión del dueño, 2026-12-24), de punta a punta en Odoo.

* Una cotización por pedido: cambiar la talla, el producto o el envío corrige la misma (mismo número y mismo enlace),
  también si ella mandó una foto después de los datos de pago (pasó con S00065 y S00066).
* Primero confirma producto, talla, envío y total; después sale el enlace, con el total exacto.
* Pagada no se toca ni se vuelve a cobrar; otra compra es otra cotización. El enlace vencido se renueva.
* Al entrar el pago el equipo se entera una sola vez: por despachar.

Productos, lugares y precios inventados."""
import base64
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.addons.dcasa_conversaciones.models import adjuntos as A
from odoo.addons.dcasa_conversaciones.models import horario as H
from odoo.addons.dcasa_conversaciones.models.ajustes import RECORDATORIO_PAGO_MINUTOS
from odoo.addons.dcasa_conversaciones.tests.test_combos_caleb import CombosCalebCase
from odoo.addons.dcasa_conversaciones.tests.test_envios_juan import EnviosJuanCase
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models import reglas
from .test_vigencia import enlace_de_siempre

FIJO = 'https://link.yappy.com.pa/stc/PruebaInventada123'
FOTO = b'\xff\xd8\xff\xe0jpeg'


class CobroAsistenteCase(EnviosJuanCase, CombosCalebCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.proveedor = cls.env.ref('payment.payment_provider_transfer').copy({'name': 'Pago de prueba'})
        cls.proveedor.write({'state': 'enabled', 'is_published': True, 'company_id': cls.env.company.id})
        parche = patch.object(reglas, 'MANUALES', ('none',))   # la de prueba hace de pasarela en línea
        parche.start()
        cls.addClassCleanup(parche.stop)
        # Con la que entra el dinero en las pruebas: la de verdad, que tiene su diario.
        cls.yappy = cls.env['payment.provider'].sudo().search([('code', '=', 'yappy')], limit=1)
        cls.villa = cls.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba')])
        cls.stock._update_available_quantity(cls.s, cls.ubicacion, 20)

    def setUp(self):
        super().setUp()
        self.ajustes.write({'enlace_pago_yappy': FIJO, 'enlace_linea_activo': True, 'enlace_linea_asistente': True,
                            'enlace_linea_horas': 8, 'enlace_linea_frenar_agotados': True})
        enlace_de_siempre(self.ajustes)
        self.startPatcher(patch.object(H, 'dentro_de_horario', return_value=True))
        self.startPatcher(patch.object(type(self.env['dcasa.juan.cliente']), 'configurado', return_value=True))

    def dice(self, texto='Sí, todo correcto', **kw):
        """Lo que escribe la clienta en esta misma conversación."""
        return self.registrar(texto, id_externo=self.conv.id_externo, ts=fields.Datetime.now(), **kw)

    def manda_foto(self):
        self.dice(None, adjuntos=A.validar_lista([{
            'tipo': 'imagen', 'nombre': 'foto.jpg', 'mime': 'image/jpeg', 'base64': base64.b64encode(FOTO).decode()}]))

    def pedir_enlace(self, **argumentos):
        return self.salida('enlace_de_pago', argumentos)

    def pedido(self, *lineas, lugar=None):
        """Cotiza, suma el envío y la clienta confirma el resumen. Devuelve la cotización."""
        self.cotizar(*(lineas or ({'codigo': 'ZZ-PANAL', 'opcion': 'S'},)))
        self.sumar(lugar or self.costa)
        self.dice()
        return self.ordenes()[-1]

    def pagar(self, orden, estado='done', monto=None):
        """El pago en línea de esa cotización, como lo deja la pasarela."""
        tx = self.env['payment.transaction'].sudo().create({
            'provider_id': self.yappy.id, 'payment_method_id': self.env.ref('payment.payment_method_unknown').id,
            'reference': f'{orden.name}-{len(orden.sudo().transaction_ids)}', 'currency_id': orden.currency_id.id,
            'amount': orden.amount_total if monto is None else monto, 'partner_id': orden.partner_id.id,
            'operation': 'online_direct', 'sale_order_ids': [Command.set(orden.ids)]})
        if estado == 'done':
            tx._set_done()
            tx._post_process()
        elif estado == 'pending':
            tx._set_pending()
        return tx

    def avisos(self, marca):
        return self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and marca in (m.texto or ''))

    def envio_de(self, orden):
        return sum(orden.order_line.filtered(lambda linea: linea._dcasa_es_envio()).mapped('price_total'))


@tagged('post_install', '-at_install')
class TestConfirmaYCobraConSuEnlace(CobroAsistenteCase):

    def test_primero_confirma_y_despues_sale_el_enlace_con_el_total_exacto(self):
        self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'S'})
        self.assertEqual(self.pedir_enlace()['estado'], 'sin_envio', 'sin envío no hay enlace')
        resumen = self.sumar(self.costa)
        self.assertIn('pregunta_para_confirmar', resumen)
        self.assertNotIn('/my/orders/', str(resumen))
        falta = self.pedir_enlace()
        self.assertEqual(falta['estado'], 'falta_confirmar', 'todavía no ha contestado')
        self.assertNotIn('enlace', falta)
        for dato in ('Zzpañal Nube', '(S)', 'Costa Inventada', 'Total: $60'):
            self.assertIn(dato, falta['resumen_para_el_cliente'])
        self.dice()
        datos = self.pedir_enlace()
        (orden,) = self.ordenes()
        self.assertEqual((datos['estado'], datos['modo'], datos['total']), ('listo', 'en_linea', 60.0))
        self.assertIn(f'/my/orders/{orden.id}?access_token={orden.access_token}', datos['enlace'])
        self.assertIn('allow_payment=yes', datos['enlace'])
        self.assertIn(datos['enlace'], datos['frase_para_el_cliente'])
        self.assertIn('vale por 8 horas', datos['frase_para_el_cliente'])
        self.assertNotIn('yappy.com.pa', str(datos))
        self.assertTrue(orden._has_to_be_paid(), 'la página la cobra sin pedir firma')
        self.assertIsNone(orden._dcasa_enlace_puede_abrir_pago(orden.amount_total))
        self.assertTrue(self.avisos('enlace de pago'))

    def test_de_la_s_a_la_rn_es_la_misma_cotizacion_y_el_mismo_enlace(self):
        orden = self.pedido()
        antes = self.pedir_enlace()
        cambio = self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'RN'}, {'codigo': 'ZZ-TOALL'})
        self.assertEqual(self.ordenes(), orden, 'ni una cotización de más')
        self.assertEqual(cambio['cotizacion']['numero'], orden.name)
        self.assertIn(self.rn, orden.order_line.product_id)
        self.assertNotIn(self.s, orden.order_line.product_id)
        self.assertEqual(self.pedir_enlace()['estado'], 'falta_confirmar', 'cambió: hay que confirmar otra vez')
        self.dice('sí')
        despues = self.pedir_enlace()
        self.assertEqual((despues['cotizacion'], despues['enlace']), (orden.name, antes['enlace']))
        self.assertEqual((antes['total'], despues['total']), (60.0, 80.0))

    def test_la_misma_talla_al_mismo_precio_tambien_se_confirma(self):
        self.pedido()
        self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'RN'})
        self.assertEqual(self.pedir_enlace()['estado'], 'falta_confirmar', 'el total es igual, el producto no')

    def test_cambiar_el_envio_corrige_la_misma(self):
        orden = self.pedido()
        self.assertEqual(self.pedir_enlace()['total'], 60.0)
        self.sumar(self.villa)
        self.assertEqual(self.ordenes(), orden)
        self.assertEqual(self.envio_de(orden), 15.0, 'se cambia, no se suma otro')
        self.assertEqual(self.pedir_enlace()['estado'], 'falta_confirmar')
        self.dice('correcto')
        self.assertEqual(self.pedir_enlace()['total'], 30.0)

    def test_una_foto_antes_de_pagar_no_abre_otra_cotizacion(self):
        """S00065 (S) y S00066 (RN): mandó un archivo después de los datos de pago y cambió la talla."""
        orden = self.pedido()
        self.pedir_enlace()
        self.manda_foto()
        self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'RN'})
        self.assertEqual(self.ordenes(), orden)
        self.assertIn(self.rn, orden.order_line.product_id)

    def test_los_combos_cobran_su_precio_mas_el_envio(self):
        """Los precios de los combos de la tienda (los dijo el dueño): $85, $90 y $40, más el envío."""
        for precio in (85.0, 90.0, 40.0):
            with self.subTest(precio=precio):
                self.combo.list_price = precio
                orden = self.pedido({'codigo': 'ZZ-CNUBE', 'opcion': 'RN'}, lugar=self.villa)
                datos = self.pedir_enlace()
                self.assertEqual((datos['estado'], datos['total']), ('listo', precio + 15.0))
                self.assertEqual(orden.amount_total, precio + 15.0)
                orden.sudo()._action_cancel()

    def test_dice_solo_las_formas_que_ella_puede_usar(self):
        orden = self.pedido()
        orden.partner_id.email = False
        with patch.object(reglas, 'PASARELA_YAPPY', 'custom'):
            self.assertIn('en línea con Yappy en este enlace', self.pedir_enlace()['frase_para_el_cliente'])
        with patch.object(reglas, 'PASARELA_TARJETA', 'custom'):
            self.assertNotIn('tarjeta', self.pedir_enlace()['frase_para_el_cliente'], 'sin correo no puede')
            orden.partner_id.email = 'karen.prueba@example.com'
            self.assertIn('con tarjeta', self.pedir_enlace()['frase_para_el_cliente'])

    def test_apagado_en_ajustes_vuelve_el_enlace_fijo(self):
        self.ajustes.enlace_linea_asistente = False
        orden = self.pedido()
        datos = self.pedir_enlace()
        self.assertEqual((datos['modo'], datos['enlace']), ('yappy', FIJO))
        self.assertIn('captura del comprobante', datos['frase_para_el_cliente'])
        self.assertFalse(orden.dcasa_enlace_vence)

    def test_si_el_enlace_no_sale_lo_pasa_a_una_persona(self):
        self.pedido()

        def falla(*_a):
            raise UserError('no se pudo')
        with patch.object(type(self.env['dcasa.enlace.pago']), '_enlace_del_asistente', falla), \
                self.assertLogs('odoo.addons.dcasa_enlace_pago.models.herramientas', 'WARNING'):
            datos = self.pedir_enlace()
        self.assertEqual(datos['estado'], 'enlace_no_disponible')
        self.assertNotIn('http', str(datos))
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertTrue(self.avisos('no pudo sacar el enlace'))

    def test_lo_que_se_agoto_no_se_cobra(self):
        self.pedido()
        libres = self.stock._get_available_quantity(self.s, self.ubicacion)
        self.stock._update_available_quantity(self.s, self.ubicacion, -libres)
        self.s.invalidate_recordset(['free_qty', 'qty_available'])
        datos = self.pedir_enlace()
        self.assertEqual(datos['estado'], 'agotado')
        self.assertNotIn('http', str(datos))

    def test_si_ya_dijo_que_compra_el_total_y_el_enlace_van_juntos(self):
        """Decisión del dueño (2027-01-01): con el pedido entero y la clienta diciendo que compra o preguntando cómo
        pagar (lo lee el Worker y lo avisa con ``quiere_comprar``), no se le pide confirmar el resumen antes de darle
        con qué pagar. Sin el envío sigue sin haber enlace, y sin ese aviso sigue haciendo falta su sí."""
        compra = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=self.conv.id, juan_quiere_comprar=True)

        def pide(nombre, argumentos):
            resultado = compra.ejecutar(f'juan_{nombre}', argumentos, canal='juan')
            self.assertTrue(resultado.get('ok'), resultado)
            return resultado['datos']

        self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'S'})
        self.assertEqual(pide('enlace_de_pago', {})['estado'], 'sin_envio', 'sin el envío no hay enlace')
        self.envio_a(self.costa)
        resumen = pide('agregar_envio', {'lugar_id': self.costa.id})
        self.assertNotIn('pregunta_para_confirmar', resumen)
        self.assertIn('no le pidas otra confirmación', resumen['instruccion'])
        self.assertIn('enlace_de_pago', resumen['instruccion'])
        datos = pide('enlace_de_pago', {})
        (orden,) = self.ordenes()
        self.assertEqual((datos['estado'], datos['total']), ('listo', 60.0))
        self.assertIn(f'/my/orders/{orden.id}', datos['enlace'])
        self.assertEqual(self.pedir_enlace()['estado'], 'falta_confirmar', 'sin el aviso, todavía falta su sí')

    def test_el_aviso_de_que_compra_llega_del_worker_y_solo_si_es_verdadero(self):
        from odoo.addons.dcasa_conversaciones.controllers.juan import JuanAPI
        cuerpo = {'conversacion_id': self.conv.id, 'quiere_comprar': True}
        self.assertEqual(JuanAPI._contexto_de_herramienta(self.env, cuerpo, 'enlace_de_pago'),
                         {'juan_conversacion_id': self.conv.id, 'juan_quiere_comprar': True})
        for otro in ({}, {'quiere_comprar': 'sí'}, {'quiere_comprar': 1}, {'quiere_comprar': False}):
            self.assertEqual(
                JuanAPI._contexto_de_herramienta(self.env, dict(otro, conversacion_id=self.conv.id), 'enlace_de_pago'),
                {'juan_conversacion_id': self.conv.id})


@tagged('post_install', '-at_install')
class TestDespuesDePagar(CobroAsistenteCase):

    def pagada(self):
        orden = self.pedido()
        self.pedir_enlace()
        self.pagar(orden)
        self.assertEqual(orden.state, 'sale', 'el pago completo confirma la venta')
        return orden

    def test_pagada_no_se_vuelve_a_cobrar(self):
        orden = self.pagada()
        datos = self.pedir_enlace()
        self.assertEqual((datos['estado'], datos['cotizacion']), ('ya_pago', orden.name))
        self.assertNotIn('http', str(datos))
        self.assertIn('ya nos llegó', datos['frase_para_el_cliente'])
        self.assertIn('ya está pagado', orden._dcasa_enlace_puede_abrir_pago())

    def test_con_una_parte_pagada_en_caja_el_enlace_no_cobra_el_total(self):
        orden = self.pedido()
        self.pedir_enlace()
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        self.assertIsNone(orden._dcasa_enlace_ya_cobrada(), 'facturada y sin pagos: todavía se debe')
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=factura.ids).create({'amount': 1.0})._create_payments()
        self.assertEqual(factura.payment_state, 'partial')
        self.assertIn('ya tiene un pago registrado', orden._dcasa_enlace_puede_abrir_pago())

    def test_con_un_anticipo_ya_pagado_el_enlace_no_cobra_el_total(self):
        orden = self.pedido()
        self.pedir_enlace()
        orden.action_confirm()
        self.env['sale.advance.payment.inv'].sudo().with_context(
            active_model='sale.order', active_ids=orden.ids).create(
                {'advance_payment_method': 'fixed', 'fixed_amount': 10})._create_invoices(orden)
        anticipo = orden.invoice_ids
        anticipo.action_post()
        self.assertIsNone(orden._dcasa_enlace_ya_cobrada(), 'el anticipo todavía se debe')
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=anticipo.ids).create({})._create_payments()
        self.assertIn(anticipo.payment_state, ('paid', 'in_payment'))
        self.assertEqual(orden.invoice_status, 'to invoice')
        self.assertIn('ya tiene un pago registrado', orden._dcasa_enlace_puede_abrir_pago() or '')

    def test_un_cambio_despues_de_pagar_lo_hace_una_persona(self):
        orden = self.pagada()
        total = orden.amount_total
        datos = self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'RN'})
        self.assertFalse(datos['creada'])
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertEqual(self.ordenes(), orden)
        self.assertEqual(orden.amount_total, total)
        self.assertIn(self.s, orden.order_line.product_id)

    def test_otra_compra_despues_de_pagar_lleva_su_cotizacion_y_su_enlace(self):
        primera = self.pagada()
        datos = self.cotizar({'codigo': 'ZZ-TOALL'}, aparte=True)
        self.assertTrue(datos['creada'])
        self.sumar(self.costa)
        self.dice()
        enlace = self.pedir_enlace()
        segunda = self.ordenes() - primera
        self.assertEqual(len(segunda), 1)
        self.assertEqual((enlace['estado'], enlace['cotizacion'], enlace['total']),
                         ('listo', segunda.name, segunda.amount_total))
        self.assertIn(f'/my/orders/{segunda.id}?', enlace['enlace'])

    def test_con_el_pago_a_medias_no_se_toca_ni_se_da_otro_enlace(self):
        orden = self.pedido()
        self.pedir_enlace()
        self.pagar(orden, estado='pending')
        self.assertEqual(self.pedir_enlace()['estado'], 'pago_en_proceso')
        self.assertFalse(self.cotizar({'codigo': 'ZZ-PANAL', 'opcion': 'RN'})['creada'])
        self.assertEqual(self.ordenes(), orden)
        self.assertIn(self.s, orden.order_line.product_id)

    def test_con_un_comprobante_por_validar_no_se_cobra_otra_vez(self):
        orden = self.pedido()
        self.pedir_enlace()
        self.env['dcasa.pago.validacion'].sudo().create({
            'conversacion_id': self.conv.id, 'partner_id': orden.partner_id.id, 'orden_id': orden.id})
        self.assertEqual(self.pedir_enlace()['estado'], 'comprobante_por_validar')
        self.assertIn('estamos revisando', orden._dcasa_enlace_puede_abrir_pago())

    def test_una_pagina_abierta_con_el_total_viejo_no_cobra(self):
        orden = self.pedido()
        self.pedir_enlace()
        self.cotizar({'codigo': 'ZZ-TOALL'})
        self.assertIn('cambió después de abrir esta página', orden._dcasa_enlace_puede_abrir_pago(60.0))
        self.assertIsNone(orden._dcasa_enlace_puede_abrir_pago(orden.amount_total))
        orden.sudo()._action_cancel()
        self.assertIn('se canceló', orden._dcasa_enlace_puede_abrir_pago(orden.amount_total))


@tagged('post_install', '-at_install')
class TestEnlaceVencidoYRecordatorio(CobroAsistenteCase):

    def test_vencido_da_el_mismo_con_ocho_horas_mas(self):
        orden = self.pedido()
        primero = self.pedir_enlace()
        ahora = fields.Datetime.now()
        with freeze_time(ahora + timedelta(hours=9)):
            self.assertTrue(orden._dcasa_enlace_vencido())
            self.assertIn('venció', orden._dcasa_enlace_puede_abrir_pago(orden.amount_total))
            segundo = self.pedir_enlace()
            self.assertEqual((segundo['estado'], segundo['cotizacion'], segundo['enlace']),
                             ('listo', orden.name, primero['enlace']))
            self.assertFalse(orden._dcasa_enlace_vencido())
            self.assertEqual(orden.dcasa_enlace_vence, fields.Datetime.now() + timedelta(hours=8))
            self.assertIsNone(orden._dcasa_enlace_puede_abrir_pago(orden.amount_total))
        self.assertEqual(self.ordenes(), orden)

    def test_en_su_ultimo_dia_el_enlace_vale_sus_horas(self):
        orden = self.pedido()
        hoy = reglas.en_panama(fields.Datetime.now()).date()
        orden.sudo().validity_date = hoy
        self.pedir_enlace()
        self.assertGreaterEqual(orden.validity_date, reglas.en_panama(orden.dcasa_enlace_vence).date())

    def recordar(self):
        conv, atras = self.conv.sudo(), timedelta(minutes=RECORDATORIO_PAGO_MINUTOS + 5)
        conv.write({'pago_enlace_dado_el': conv.pago_enlace_dado_el - atras,
                    'recordatorio_pago_en': conv.recordatorio_pago_en - atras,
                    'ultimo_mensaje_cliente': fields.Datetime.now() - timedelta(hours=1)})
        return self.env['dcasa.conversacion']._cron_recordatorios_de_pago()

    def recordatorios(self):
        return self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot' and m.origen == 'odoo'
                                              and '/my/orders/' in (m.texto or ''))

    def test_el_recordatorio_lleva_el_enlace_propio_con_sus_horas(self):
        orden = self.pedido()
        enlace = self.pedir_enlace()['enlace']
        orden.sudo().dcasa_enlace_vence = fields.Datetime.now() - timedelta(minutes=1)
        self.assertEqual(self.recordar(), 1)
        (mensaje,) = self.recordatorios()
        for dato in (enlace, orden.name, '$60', 'vale por 8 horas'):
            self.assertIn(dato, mensaje.texto)
        self.assertNotIn('captura', mensaje.texto)
        self.assertFalse(orden._dcasa_enlace_vencido())

    def test_si_ya_pago_no_se_le_recuerda(self):
        orden = self.pedido()
        self.pedir_enlace()
        self.pagar(orden)
        self.assertEqual(self.recordar() if self.conv.recordatorio_pago_en else 0, 0)
        self.assertFalse(self.recordatorios())


@tagged('post_install', '-at_install')
class TestAvisoDePagado(CobroAsistenteCase):

    def pagar_pedido(self):
        orden = self.pedido()
        orden.sudo().user_id = self.vendedora
        self.pedir_enlace()
        return orden, self.pagar(orden)

    def tareas(self, orden):
        return self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'sale.order'), ('res_id', '=', orden.id), ('summary', 'ilike', 'Pag')])

    def test_avisa_una_sola_vez_para_despachar(self):
        orden, tx = self.pagar_pedido()
        aviso = self.avisos('Pagado en línea')
        self.assertEqual(len(aviso), 1)
        for dato in (orden.name, '$60', self.yappy.name, 'Por despachar'):
            self.assertIn(dato, aviso.texto)
        tarea = self.tareas(orden)
        self.assertEqual((len(tarea), tarea.user_id), (1, self.vendedora))
        tx._post_process()
        self.assertEqual(len(self.avisos('Pagado en línea')), 1, 'el mismo pago no avisa dos veces')
        self.assertEqual(len(self.tareas(orden)), 1)

    def test_un_segundo_pago_se_avisa_para_devolverlo(self):
        orden, _tx = self.pagar_pedido()
        self.pagar(orden)
        self.assertEqual(len(self.avisos('Entró OTRO pago')), 1)

    def test_el_telegram_sale_con_el_mantenimiento_y_de_noche_espera(self):
        orden, _tx = self.pagar_pedido()
        self.ajustes.reparto_nadie_de_noche = True
        with patch.object(type(self.conv), '_avisar_por_telegram', return_value=True) as telegram:
            with patch.object(H, 'dentro_de_horario', return_value=False):
                self.assertEqual(self.env['sale.order']._dcasa_mandar_avisos_de_pago(), 0)
            telegram.assert_not_called()
            self.assertEqual(self.env['sale.order']._dcasa_mandar_avisos_de_pago(), 1)
            self.assertIn(orden.name, telegram.call_args.args[0])
            self.assertEqual(self.env['sale.order']._dcasa_mandar_avisos_de_pago(), 0, 'una sola vez')

    def test_si_el_aviso_falla_el_pago_queda_igual(self):
        orden = self.pedido()
        self.pedir_enlace()

        def falla(*_a):
            raise ValueError('aviso roto')
        with patch.object(type(orden), '_dcasa_avisar_pagado', falla), \
                self.assertLogs('odoo.addons.dcasa_enlace_pago.models.aviso_pagado', 'ERROR'):
            tx = self.pagar(orden)
        self.assertEqual((tx.state, orden.state), ('done', 'sale'))
