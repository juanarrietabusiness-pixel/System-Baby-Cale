"""Revisión de la pasarela de envíos (2026-12-01): cada prueba fija un hallazgo arreglado.

* Hallazgo 1: sumar el envío (``_dcasa_envio_poner``: Juan y Andrés) con la casa ya marcada en el mapa y la promoción de
  envío vigente fallaba con «El registro no existe» (la línea del envío y la de la promoción se marcaban dos veces).
* Hallazgo 2: «Marcar mi casa» del link de pago rehacía el envío y quitaba, sin nota, la promoción que ya se le había
  prometido (el total subía de 267,50 a 282,50 con la misma casa y el mismo precio).
* Hallazgo 5: con el lugar guardado archivado (o sin lugar: el punto se marcó antes de cargar la tabla) el envío quedaba
  «por cotizar» aunque hubiera un lugar con precio al lado del punto.
* Hallazgo 3: Google Geocoding espera a lo sumo 1,5 s para conectar y 2,5 s para leer.
* Hallazgo 12: armar la página del motorizado nunca hace fallar la confirmación de la venta (ni la factura).
* El aviso «La entrega la hace un proveedor externo.»: solo en la entrega a domicilio del checkout.
"""
import os
import re
from datetime import timedelta
from unittest.mock import patch

from odoo.addons.dcasa_brian_tienda.tests.common import TiendaCase
from odoo.addons.dcasa_envios.controllers.choferes import reiniciar_limite
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.addons.dcasa_envios.tests.common import importar
from odoo.tests import HttpCase, new_test_user, tagged

from .common import CERCA, UbicacionCase

AVISO = 'La entrega la hace un proveedor externo.'
SIN_CLAVES = {'GOOGLE_MAPS_CLAVE_NAVEGADOR': '', 'GOOGLE_MAPS_CLAVE_SERVIDOR': ''}
CAMBIO = '🚚 El envío del pedido cambió'


def promocion_de_hoy(env):
    """Una promoción de envío vigente hoy (y ninguna otra): más de $100 sin ITBMS, envío gratis en Panamá Oeste, sin
    abono en el resto. Cifras de prueba, no las de la tienda."""
    Promocion = env['dcasa.envio.promocion']
    Promocion.search([]).write({'active': False})
    hoy = Promocion._hoy()
    return Promocion.create({
        'name': 'Promoción de prueba', 'desde': hoy, 'hasta': hoy + timedelta(days=5), 'minimo': 100,
        'mide': 'sin_itbms', 'provincias_gratis': 'Panamá Oeste', 'abono': 0, 'excluye_colchon': False})


def tabla_aprobada(env, login):
    gerencia = new_test_user(env, login=login, name='Gerencia Revisión Pasarela',
                             groups='base.group_user,dcasa_base.group_gerencia')
    importar(env, gerencia)
    env['dcasa.envio.tarifa'].search([], limit=1).with_user(gerencia).action_aprobar()
    return gerencia


class _SinGoogle:
    """Sin claves de Google y con el límite por IP limpio."""

    def setUp(self):
        super().setUp()
        reiniciar_limite()
        self.addCleanup(reiniciar_limite)
        entorno = patch.dict(os.environ, SIN_CLAVES)
        entorno.start()
        self.addCleanup(entorno.stop)


@tagged('post_install', '-at_install')
class TestRevisionPasarela(UbicacionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.domicilio = cls.env['delivery.carrier'].sudo().search([('dcasa_por_cotizar', '=', True)], limit=1)
        cls.producto = cls.env['product.product'].create({'name': 'Cuna revisión', 'list_price': 250, 'type': 'consu',
                                                          'sale_ok': True})
        cls.barato = cls.env['product.product'].create({'name': 'Chupón revisión', 'list_price': 20, 'type': 'consu',
                                                        'sale_ok': True})
        cls.promocion = promocion_de_hoy(cls.env)
        cls.precio = cls.env['dcasa.envio.tarifa'].sudo().cotizar_lugar(cls.villa)['total']
        Lugar = cls.env['dcasa.envio.lugar']
        cls.vecina = Lugar.search([('name', '=', 'Villa Prueba')], limit=1)        # La Chorrera, a ~15 m de la otra
        cls.colon = Lugar.search([('name', '=', 'Barrio Simulado')], limit=1)      # Colón: otra provincia
        cls.Enlace = cls.env['dcasa.ubicacion.enlace'].sudo()

    def cotizacion(self, producto=None):
        return self.env['sale.order'].create({'partner_id': self.clienta.id,
                                              'order_line': [(0, 0, {'product_id': (producto or self.producto).id})]})

    @staticmethod
    def envio(orden):
        return orden.order_line.filtered(lambda ln: ln.is_delivery and not ln.dcasa_promocion_envio_id)

    @staticmethod
    def promocion_de(orden):
        return orden.order_line.filtered('dcasa_promocion_envio_id')

    @staticmethod
    def notas(orden):
        orden.invalidate_recordset(['message_ids'])
        return ' '.join(orden.message_ids.mapped('body'))

    def marcar_desde_el_pedido(self, orden, lat, lon):
        enlace, _url = self.Enlace._crear(self.clienta, orden=orden, creado_por='pedido')
        enlace._confirmar(lat, lon, 'pin', referencia='Casa 9')

    # --- Hallazgo 1 ---------------------------------------------------------------------------------------------------

    def test_sumar_el_envio_con_la_casa_marcada_y_la_promocion_no_falla(self):
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 1')
        orden = self.cotizacion()
        solo_productos = orden.amount_total
        puesto = orden._dcasa_envio_poner(self.villa, self.precio)
        self.assertTrue(puesto['puesto'], puesto)
        envio = self.envio(orden)
        self.assertEqual(puesto['linea_envio'], envio)
        self.assertEqual((envio.price_unit, envio.dcasa_envio_lugar_id), (self.precio, self.villa))
        promocion = self.promocion_de(orden)
        self.assertEqual(len(promocion), 1, 'una sola línea de promoción')
        self.assertEqual(puesto['linea_promocion'], promocion)
        self.assertEqual(promocion.price_unit, -self.precio)
        self.assertEqual(orden.amount_total, solo_productos, 'envío gratis: el total es el de los productos')

    def test_sumar_otro_lugar_que_el_del_punto_deja_el_que_se_pidio(self):
        """Juan suma el lugar que se cotizó en la conversación: el punto no lo cambia por su cuenta."""
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 1')
        orden = self.cotizacion()
        precio = self.env['dcasa.envio.tarifa'].sudo().cotizar_lugar(self.vecina)['total']
        puesto = orden._dcasa_envio_poner(self.vecina, precio)
        self.assertTrue(puesto['puesto'], puesto)
        self.assertEqual(self.envio(orden).dcasa_envio_lugar_id, self.vecina)
        self.assertEqual(len(self.promocion_de(orden)), 1)

    # --- Hallazgo 2 ---------------------------------------------------------------------------------------------------

    def test_marcar_la_casa_desde_el_link_de_pago_no_quita_la_promocion_prometida(self):
        orden = self.cotizacion()
        orden._dcasa_envio_poner(self.villa, self.precio)      # la clienta todavía sin punto
        orden.action_quotation_sent()
        total, lineas = orden.amount_total, orden.order_line.ids
        terminos = self.promocion_de(orden).dcasa_promocion_terminos
        self.assertTrue(terminos)
        self.promocion.active = False                           # Gerencia la archiva: lo prometido se respeta
        self.marcar_desde_el_pedido(orden, *CERCA)              # el mismo lugar y el mismo precio
        self.assertEqual(orden.amount_total, total, 'antes subía de 267,50 a 282,50')
        self.assertEqual(orden.order_line.ids, lineas, 'mismo lugar y mismo precio: el envío no se rehace')
        self.assertEqual(self.promocion_de(orden).dcasa_promocion_terminos, terminos)
        self.assertNotIn(CAMBIO, self.notas(orden))

    def test_otro_lugar_del_mismo_distrito_conserva_lo_prometido(self):
        orden = self.cotizacion()
        precio = self.env['dcasa.envio.tarifa'].sudo().cotizar_lugar(self.vecina)['total']
        orden._dcasa_envio_poner(self.vecina, precio)
        orden.action_quotation_sent()
        total = orden.amount_total
        terminos = self.promocion_de(orden).dcasa_promocion_terminos
        self.promocion.active = False
        self.marcar_desde_el_pedido(orden, *CERCA)              # el punto cae en Villa Prueba II, La Chorrera
        self.assertEqual(self.envio(orden).dcasa_envio_lugar_id, self.villa, 'el envío sale del punto')
        self.assertEqual(self.promocion_de(orden).dcasa_promocion_terminos, terminos, 'lo prometido vuelve')
        self.assertEqual(orden.amount_total, total, 'sigue gratis')

    def test_en_otro_distrito_la_promesa_no_viaja_y_queda_la_nota(self):
        orden = self.cotizacion()
        orden._dcasa_envio_poner(self.villa, self.precio)
        orden.action_quotation_sent()
        self.promocion.active = False
        self.marcar_desde_el_pedido(orden, self.colon.lat, self.colon.lon)
        self.assertEqual(self.envio(orden).dcasa_envio_lugar_id, self.colon)
        self.assertFalse(self.promocion_de(orden), 'en Colón la promesa de La Chorrera no vale y hoy no hay promoción')
        notas = self.notas(orden)
        self.assertIn(CAMBIO, notas)
        self.assertIn(f'antes $0, ahora {dinero(orden._dcasa_ubic_monto_envio())}', notas)
        self.assertIn('La promoción de envío que tenía ya no aplica a ese lugar.', notas)

    def test_si_cambia_lo_que_paga_por_el_envio_queda_la_nota(self):
        orden = self.cotizacion(producto=self.barato)           # no llega al mínimo de la promoción
        orden._set_delivery_method(self.domicilio)              # sin punto: «por cotizar» en $0
        orden.action_quotation_sent()
        self.marcar_desde_el_pedido(orden, *CERCA)
        self.assertEqual(self.envio(orden).price_unit, self.precio)
        ahora = dinero(orden._dcasa_ubic_monto_envio())
        self.assertIn(f'{CAMBIO} con la casa que marcó la clienta: antes $0, ahora {ahora}.', self.notas(orden))

    # --- Hallazgo 5 ---------------------------------------------------------------------------------------------------

    def test_el_lugar_guardado_que_ya_no_esta_se_vuelve_a_buscar_con_el_punto(self):
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 1')
        self.assertEqual(self.clienta.dcasa_ubic_lugar_id, self.villa)
        orden = self.cotizacion()
        self.villa.with_user(self.gerencia_envios).write({'active': False})     # Gerencia lo archiva
        nuevo = self.env['dcasa.ubicacion']._zona(*CERCA)['lugar']
        self.assertTrue(nuevo)
        self.assertNotEqual(nuevo, self.villa)
        envio = orden._dcasa_envio_por_ubicacion()
        self.assertTrue(envio, 'antes quedaba «por cotizar»')
        self.assertEqual(envio['lugar'], nuevo)
        self.assertEqual(self.clienta.dcasa_ubic_lugar_id, nuevo, 'queda guardado')
        # Sin lugar guardado (el punto se marcó antes de cargar la tabla): también se busca con el punto.
        self.clienta.sudo().dcasa_ubic_lugar_id = False
        self.assertEqual(orden._dcasa_envio_por_ubicacion()['lugar'], nuevo)
        self.assertEqual(self.clienta.dcasa_ubic_lugar_id, nuevo)

    # --- Hallazgo 3 ---------------------------------------------------------------------------------------------------

    def test_google_espera_1_5_s_para_conectar_y_2_5_s_para_leer(self):
        respuesta = type('R', (), {'ok': True, 'json': lambda self: {'status': 'ZERO_RESULTS', 'results': []}})()
        with patch.dict('os.environ', {'GOOGLE_MAPS_CLAVE_SERVIDOR': 'B' * 39}), \
                patch('odoo.addons.dcasa_ubicacion.models.zona.requests.get', return_value=respuesta) as pedido:
            self.env['dcasa.ubicacion']._calle_de_google(8.93337, -79.83337)
        self.assertEqual(pedido.call_args.kwargs['timeout'], (1.5, 2.5))

    # --- Hallazgo 12 --------------------------------------------------------------------------------------------------

    def test_armar_la_pagina_del_motorizado_nunca_hace_fallar_la_venta_ni_la_factura(self):
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 1')
        orden = self.cotizacion(producto=self.barato)
        orden.carrier_id = self.domicilio
        Entrega = type(self.env['dcasa.ubicacion.entrega'])
        with patch.object(Entrega, '_de_la_venta', side_effect=RuntimeError('falla de prueba')), \
                self.assertLogs('odoo.addons.dcasa_ubicacion.models.entrega', level='ERROR') as registro:
            orden.action_confirm()
            factura = orden._create_invoices()
            factura.action_post()
        self.assertEqual(orden.state, 'sale')
        self.assertEqual(factura.state, 'posted')
        self.assertEqual(len(registro.records), 2, 'al confirmar y al publicar la factura, solo queda en el registro')
        self.assertTrue(orden._dcasa_entrega_motorizado(), 'después se arma igual')


@tagged('post_install', '-at_install')
class TestSumarEnvioDelChatDeLaTienda(_SinGoogle, TiendaCase):
    """Hallazgo 1 por la ruta de Andrés (``POST /dcasa/brian/v1/carrito/envio``): respondía 500."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tabla_aprobada(cls.env, 'ger_rev_pasarela_chat')
        promocion_de_hoy(cls.env)
        cls.villa = cls.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba II')], limit=1)
        cls.clienta = cls.env['res.partner'].create({'name': 'Lía Revisión', 'phone': '+507 6123-4599'})

    def test_con_la_casa_marcada_y_la_promocion_suma_el_envio(self):
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 1')
        datos = self.post('carrito/agregar', {'producto_id': self.base_cama.product_variant_id.id, 'cantidad': 3})
        self.assertTrue(datos.json().get('ok'), datos.text)
        orden = self.env['sale.order'].sudo().search([('website_id', '!=', False)], order='id desc', limit=1)
        orden.write({'partner_id': self.clienta.id, 'partner_shipping_id': self.clienta.id})
        respuesta = self.post('carrito/envio', {'lugar_id': self.villa.id})
        self.assertEqual(respuesta.status_code, 200, respuesta.text[:300])
        self.assertTrue(respuesta.json()['ok'], respuesta.text[:300])
        envios = orden.order_line.filtered('is_delivery')
        self.assertEqual(len(envios.filtered('dcasa_promocion_envio_id')), 1)
        self.assertEqual(envios.filtered('dcasa_envio_lugar_id').dcasa_envio_lugar_id, self.villa)


@tagged('post_install', '-at_install')
class TestAvisoDelProveedorExterno(_SinGoogle, HttpCase):
    """«La entrega la hace un proveedor externo.»: en el método de entrega a domicilio del checkout y en ningún otro
    lado (ni «Retiro en tienda», ni el portal, ni los PDF de la venta y la factura, ni el correo)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tabla_aprobada(cls.env, 'ger_rev_pasarela_aviso')
        cls.domicilio = cls.env['delivery.carrier'].sudo().search([('dcasa_por_cotizar', '=', True)], limit=1)
        cls.domicilio.website_published = True
        cls.website = cls.env['website'].search([], limit=1)
        cls.producto = cls.env['product.product'].create({'name': 'Chupón aviso', 'list_price': 20, 'type': 'consu',
                                                          'sale_ok': True, 'is_published': True})
        cls.usuario = new_test_user(cls.env, login='rev_pasarela_aviso', name='Eva Aviso', groups='base.group_portal',
                                    email='eva.aviso.revision@example.com')
        cls.partner = cls.usuario.partner_id
        cls.partner.write({'phone': '+507 6123-4501', 'street': 'Calle 1', 'city': 'La Chorrera',
                           'country_id': cls.env.ref('base.pa').id})

    def setUp(self):
        super().setUp()
        self.orden = self.env['sale.order'].sudo().create({
            'partner_id': self.partner.id, 'website_id': self.website.id,
            'order_line': [(0, 0, {'product_id': self.producto.id})]})
        self.authenticate('rev_pasarela_aviso', 'rev_pasarela_aviso')

    def checkout(self):
        pagina = self.url_open('/shop/checkout')
        self.assertEqual(pagina.status_code, 200)
        return pagina.text

    def test_sale_en_la_entrega_a_domicilio_despues_del_destino(self):
        self.partner._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 24')
        self.orden._set_delivery_method(self.domicilio)
        html = self.checkout()
        self.assertEqual(html.count(AVISO), 1, 'una vez: solo en la entrega a domicilio')
        etiqueta = next(m.group(0) for m in re.finditer(r'<label[^>]*name="o_delivery_method_label".*?</label>', html,
                                                         re.S) if AVISO in m.group(0))
        self.assertLess(etiqueta.index('o_dcasa_entrega_destino'), etiqueta.index(AVISO), 'después del «Hasta …»')
        self.assertIn('o_dcasa_entrega_externa', etiqueta)

    def test_sin_precio_del_punto_tambien_sale(self):
        self.orden._set_delivery_method(self.domicilio)
        self.assertEqual(self.checkout().count(AVISO), 1)

    def test_no_sale_en_el_portal_los_pdf_ni_el_correo(self):
        self.partner._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Casa 24')
        self.orden._set_delivery_method(self.domicilio)
        self.orden.action_confirm()
        portal = self.url_open(self.orden.get_portal_url())
        self.assertEqual(portal.status_code, 200)
        self.assertIn(self.orden.name, portal.text)
        self.assertNotIn(AVISO, portal.text)
        Reporte = self.env['ir.actions.report']
        self.assertNotIn(AVISO, Reporte._render_qweb_html('sale.action_report_saleorder', self.orden.ids)[0].decode())
        factura = self.orden._create_invoices()
        factura.action_post()
        self.assertNotIn(AVISO, Reporte._render_qweb_html('account.account_invoices', factura.ids)[0].decode())
        plantilla = self.orden._find_mail_template()
        self.assertTrue(plantilla)
        self.assertNotIn(AVISO, str(plantilla._render_field('body_html', self.orden.ids)[self.orden.id]))
