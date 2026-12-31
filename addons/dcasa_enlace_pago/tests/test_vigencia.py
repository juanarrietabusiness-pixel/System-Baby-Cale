"""El enlace de pago vence y no cobra lo agotado (de D'CASA, 2026-12-22).

El enlace dura las horas de Ajustes de Juan (8 de fábrica), la página dice cuánto le queda o que venció, y no se abre el
pago de lo que ya no está. Desde Conversaciones se copia o se manda; y por Brian se saca. Datos inventados."""
import json
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from ..models import reglas
from ..models.sale_order import cuanto_falta, dia_y_hora, hora_bonita

AHORA = '2026-12-21 21:00:00'   # 4:00 p. m. en Panamá


def enlace_de_siempre(ajustes):
    """Estas pruebas son del enlace a la página del pedido, que sigue vivo con «Un solo enlace» apagado (y para las
    ventas ya confirmadas). El enlace único, encendido de fábrica, se prueba en ``dcasa_compra``."""
    if 'un_solo_enlace' in ajustes._fields:
        ajustes.un_solo_enlace = False


class EnlaceVigenciaComun:

    @classmethod
    def preparar(cls):
        cls.cliente = cls.env['res.partner'].create({
            'name': 'Mara Vigencia Prueba', 'vat': '8-765-4322', 'email': 'mara.vigencia@example.com',
            'phone': '+507 6555-0102', 'street': 'Calle 3, Barriada Guadalupe', 'street2': 'Casa 9, portón azul',
            'city': 'La Chorrera'})
        cls.panal = cls.env['product.product'].create({
            'name': 'PAÑAL VIGENCIA DE PRUEBA', 'type': 'consu', 'is_storable': True, 'list_price': 89.99,
            'sale_ok': True, 'allow_out_of_stock_order': True})
        cls.bodega = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.orden = cls.env['sale.order'].create({
            'partner_id': cls.cliente.id, 'require_payment': False, 'require_signature': True,
            'order_line': [(0, 0, {'product_id': cls.panal.id, 'product_uom_qty': 1})]})
        cls.ajustes = cls.env['dcasa.juan.ajustes'].obtener()
        cls.ajustes.write({'enlace_linea_activo': True, 'enlace_linea_horas': 8, 'enlace_linea_frenar_agotados': True})
        enlace_de_siempre(cls.ajustes)
        # Una forma de pago que se le ofrezca a la clienta, sin depender de las pasarelas de la base.
        cls.proveedor = cls.env.ref('payment.payment_provider_transfer').copy({'name': 'Pago de prueba'})
        cls.proveedor.write({'state': 'enabled', 'is_published': True, 'company_id': cls.env.company.id})
        parche = patch.object(reglas, 'MANUALES', ('none',))   # la de prueba hace de pasarela en línea
        parche.start()
        cls.addClassCleanup(parche.stop)

    def poner_existencias(self, cantidad):
        Quant = self.env['stock.quant']
        ubicacion = self.bodega.lot_stock_id
        diferencia = cantidad - Quant._get_available_quantity(self.panal, ubicacion)
        if diferencia:
            Quant._update_available_quantity(self.panal, ubicacion, diferencia)
        self.panal.invalidate_recordset(['free_qty', 'qty_available'])

    def sacar_enlace(self):
        return self.env['dcasa.enlace.pago']._url(self.orden)


@tagged('post_install', '-at_install')
@freeze_time(AHORA)
class TestElEnlaceVence(EnlaceVigenciaComun, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preparar()

    def test_las_horas_en_palabras_de_panama(self):
        momento = fields.Datetime.to_datetime('2026-12-22 04:15:00')   # 11:15 p. m. del 21 en Panamá
        self.assertEqual(hora_bonita(momento), '11:15 p. m.')
        self.assertEqual(dia_y_hora(momento), 'hoy a las 11:15 p. m.')
        self.assertEqual(dia_y_hora(fields.Datetime.to_datetime('2026-12-22 14:00:00')), 'mañana a las 9:00 a. m.')
        self.assertEqual(cuanto_falta(8 * 3600 - 60), '7 h 59 min')
        self.assertEqual(cuanto_falta(25 * 60 + 30), '25 min')
        self.assertEqual(cuanto_falta(20), 'menos de 1 min')

    def test_a_un_lugar_vetado_no_se_le_saca_enlace(self):
        """Tampoco una persona, y tampoco el de Yappy: la clienta pagaría un envío que no se hace (2026-12-30)."""
        veto = self.env['dcasa.envio.veto'].create({'name': 'Isla Vigencia Inventada'})
        self.assertTrue(self.sacar_enlace())
        self.cliente.street2 = 'Isla Vigencia Inventada, casa 9'
        Reglas = self.env['dcasa.enlace.pago']
        self.assertIn('va a Isla Vigencia Inventada, a donde no enviamos', Reglas._por_que_no(self.orden))
        with self.assertRaisesRegex(UserError, 'Isla Vigencia Inventada'):
            self.sacar_enlace()
        with patch.object(type(Reglas), '_como_cobra', return_value='yappy'), \
                self.assertRaisesRegex(UserError, 'Isla Vigencia Inventada'):
            Reglas._enlace_y_texto(self.orden)
        veto.action_quitar()
        self.assertTrue(self.sacar_enlace())

    def test_sacar_el_enlace_arranca_el_reloj_de_8_horas(self):
        self.assertFalse(self.orden.dcasa_enlace_vence)
        self.sacar_enlace()
        self.assertEqual(self.orden.dcasa_enlace_vence, fields.Datetime.now() + timedelta(hours=8))
        self.assertTrue(self.orden._has_to_be_paid())
        reloj = self.orden._dcasa_enlace_reloj()
        self.assertFalse(reloj['vencido'])
        self.assertEqual(reloj['falta'], '8 h 0 min')
        self.assertEqual(reloj['vence'], 'mañana a las 12:00 a. m.')

    def test_las_horas_se_cambian_en_ajustes(self):
        self.ajustes.enlace_linea_horas = 3
        self.sacar_enlace()
        self.assertEqual(self.orden.dcasa_enlace_vence, fields.Datetime.now() + timedelta(hours=3))
        for malas in (0, -1, 73):
            with self.subTest(horas=malas), self.assertRaises(ValidationError):
                self.ajustes.enlace_linea_horas = malas

    def test_pasada_la_hora_ya_no_se_paga_y_otro_enlace_da_horas_nuevas(self):
        self.sacar_enlace()
        with freeze_time('2026-12-22 05:00:01'):   # medianoche y un segundo en Panamá: 8 h después
            self.assertTrue(self.orden._dcasa_enlace_vencido())
            self.assertFalse(self.orden._has_to_be_paid(), 'la página ya no ofrece pagar')
            self.assertTrue(self.orden._dcasa_enlace_reloj()['vencido'])
            self.assertIn('Escríbanos y le mandamos uno nuevo', self.orden._dcasa_enlace_puede_abrir_pago())
            self.sacar_enlace()
            self.assertFalse(self.orden._dcasa_enlace_vencido())
            self.assertTrue(self.orden._has_to_be_paid())

    def test_una_venta_sin_enlace_no_vence(self):
        self.orden.write({'require_payment': True, 'require_signature': False, 'prepayment_percent': 1.0})
        with freeze_time('2027-01-05 12:00:00'):
            self.assertFalse(self.orden._dcasa_enlace_vencido())
            self.assertIsNone(self.orden._dcasa_enlace_reloj())
            self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago())

    def test_el_enlace_de_ventas_de_odoo_tambien_arranca_el_reloj(self):
        asistente = self.env['payment.link.wizard'].with_context(
            active_model='sale.order', active_id=self.orden.id).create({})
        self.assertEqual(self.orden.dcasa_enlace_vence, fields.Datetime.now() + timedelta(hours=8))
        self.assertIn('Este enlace vale hasta mañana a las 12:00 a. m.', asistente.dcasa_vence_texto)

    def test_quien_no_puede_sacar_enlaces_no_renueva_el_reloj(self):
        self.sacar_enlace()
        vence = self.orden.dcasa_enlace_vence
        interno = new_test_user(self.env, login='vig_interno', groups='base.group_user')
        with freeze_time(fields.Datetime.now() + timedelta(hours=2)), self.assertRaises(AccessError):
            self.env['payment.link.wizard'].with_user(interno).with_context(
                active_model='sale.order', active_id=self.orden.id).default_get(['res_model', 'res_id'])
        self.assertEqual(self.orden.dcasa_enlace_vence, vence)

    def test_la_marca_no_se_copia(self):
        self.sacar_enlace()
        self.assertFalse(self.orden.copy().dcasa_enlace_vence)


@tagged('post_install', '-at_install')
@freeze_time(AHORA)
class TestNoSeCobraLoAgotado(EnlaceVigenciaComun, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preparar()

    def setUp(self):
        super().setUp()
        # El aviso de «se agotó» va con su propia conexión (el intento de pago se deshace, el aviso no): en la prueba,
        # esa conexión es la de la prueba.
        self.registry_enter_test_mode()
        self.vendedora = self.env['res.users'].create({
            'name': 'Vera Vendedora Vigencia', 'login': 'vera.vigencia@example.com',
            'group_ids': [(6, 0, [self.env.ref('sales_team.group_sale_salesman').id])]})
        self.orden.user_id = self.vendedora
        self.sacar_enlace()

    def actividades(self):
        return self.env['mail.activity'].search([('res_model', '=', 'sale.order'), ('res_id', '=', self.orden.id)])

    def test_con_existencias_se_abre_el_pago(self):
        self.poner_existencias(2)
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago())
        self.assertFalse(self.actividades())

    def test_si_se_vendio_la_ultima_no_se_cobra_y_se_avisa_a_quien_atiende(self):
        self.poner_existencias(0)
        mensaje = self.orden._dcasa_enlace_puede_abrir_pago()
        self.assertIn('PAÑAL VIGENCIA DE PRUEBA se agotó', mensaje)
        self.assertIn('Nuestro equipo ya está avisado', mensaje)
        self.orden.invalidate_recordset()
        actividad = self.actividades()
        self.assertEqual(len(actividad), 1)
        self.assertEqual(actividad.user_id, self.vendedora)
        self.assertIn('quiso pagar', self.orden.message_ids[0].body)
        # Reintentar no llena a la vendedora de avisos: uno cada rato.
        self.assertTrue(self.orden._dcasa_enlace_puede_abrir_pago())
        self.assertEqual(len(self.actividades()), 1)

    def test_dos_lineas_del_mismo_producto_se_suman(self):
        self.orden.write({'order_line': [(0, 0, {'product_id': self.panal.id, 'product_uom_qty': 1})]})
        self.poner_existencias(1)
        self.assertTrue(self.orden._dcasa_enlace_puede_abrir_pago(), 'pide 2 y queda 1')
        self.poner_existencias(2)
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago())

    def test_se_apaga_en_ajustes(self):
        self.poner_existencias(0)
        self.env['dcasa.juan.ajustes'].obtener().enlace_linea_frenar_agotados = False
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago())

    def test_sin_enlace_no_se_revisa(self):
        self.poner_existencias(0)
        self.orden.dcasa_enlace_vence = False
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago())

    def test_una_venta_confirmada_no_se_revisa(self):
        self.poner_existencias(1)
        self.orden.action_confirm()
        self.poner_existencias(0)
        self.assertEqual(self.orden._dcasa_enlace_agotados(), [])


@tagged('post_install', '-at_install')
class TestLaPaginaDelEnlace(EnlaceVigenciaComun, HttpCase):
    """Lo que ve el cliente sin sesión al abrir el enlace."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preparar()

    def ruta(self):
        enlace = self.sacar_enlace()
        return enlace[len(self.orden.get_base_url()):]

    def pagar(self):
        """Lo que hace el botón «Pagar» al abrir el pago (``/my/orders/<id>/transaction``)."""
        proveedor = self.env['payment.provider'].sudo().search([('code', '=', 'none')], limit=1)
        respuesta = self.url_open(
            f'/my/orders/{self.orden.id}/transaction',
            data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'id': 1, 'params': {
                'access_token': self.orden.access_token, 'provider_id': proveedor.id, 'payment_method_id': 0,
                'token_id': None, 'amount': self.orden.amount_total, 'flow': 'redirect',
                'tokenization_requested': False, 'landing_route': self.orden.get_portal_url()}}),
            headers={'Content-Type': 'application/json'})
        return respuesta.json()

    def test_dentro_del_tiempo_dice_cuanto_le_queda(self):
        self.poner_existencias(3)
        html = self.url_open(self.ruta()).text
        self.assertIn('o_dcasa_enlace_reloj', html)
        self.assertIn('para pagar con este', html)
        self.assertIn('pedirnos uno nuevo', html)
        self.assertIn('o_sale_portal_paynow', html)

    def test_vencido_dice_que_pida_otro_y_no_deja_pagar(self):
        self.poner_existencias(3)
        ruta = self.ruta()
        self.orden.dcasa_enlace_vence = fields.Datetime.now() - timedelta(minutes=1)
        html = self.url_open(ruta).text
        self.assertIn('Este enlace de pago venció', html)
        self.assertIn('Escríbanos y le mandamos uno nuevo', html)
        self.assertNotIn('o_sale_portal_paynow', html)
        error = self.pagar().get('error', {})
        self.assertIn('Este enlace de pago venció', json.dumps(error, ensure_ascii=False))

    def test_vencida_una_venta_confirmada_tampoco_ofrece_pagar(self):
        self.poner_existencias(3)
        self.orden.action_confirm()
        ruta = self.ruta()
        self.assertIn('payment_amount=', ruta)
        self.assertIn('o_sale_portal_paynow', self.url_open(ruta).text)
        self.orden.dcasa_enlace_vence = fields.Datetime.now() - timedelta(minutes=1)
        self.assertNotIn('o_sale_portal_paynow', self.url_open(ruta).text)

    def test_agotado_no_abre_el_pago(self):
        self.ruta()
        self.poner_existencias(0)
        error = self.pagar().get('error', {})
        self.assertIn('se agotó', json.dumps(error, ensure_ascii=False))
