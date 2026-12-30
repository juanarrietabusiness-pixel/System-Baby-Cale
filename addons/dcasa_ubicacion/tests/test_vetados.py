"""A donde no enviamos (el dueño, 2026-12-30), con el punto del mapa: la página ``/u``, el checkout, la venta y el
asistente. Lugares y puntos inventados."""
import json
from unittest.mock import patch

from odoo.addons.dcasa_conversaciones.tests.test_envios_juan import EnviosJuanCase
from odoo.addons.dcasa_envios.controllers.choferes import reiniciar_limite
from odoo.addons.dcasa_envios.tests.common import importar
from odoo.tests import HttpCase, new_test_user, tagged

from ..controllers.publico import vista_previa
from ..models.zona import UbicacionInvalida
from .common import CERCA, UbicacionCase

COSTA = (8.9415, -79.8416)      # junto a «Costa Inventada» del fixture
ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'


@tagged('post_install', '-at_install')
class TestPuntoVetado(UbicacionCase):

    def setUp(self):
        super().setUp()
        self.producto = self.env['product.product'].create({'name': 'Artículo de prueba', 'type': 'consu',
                                                            'list_price': 20.0})

    def venta(self):
        return self.env['sale.order'].create({'partner_id': self.clienta.id, 'order_line': [
            (0, 0, {'product_id': self.producto.id})]})

    def vetar(self, nombre='Costa Inventada', nivel='lugar', alcance='todo'):
        return self.env['dcasa.envio.veto'].create({'name': nombre, 'nivel': nivel, 'alcance': alcance})

    def test_el_punto_manda_sobre_lo_escrito(self):
        veto = self.vetar()
        orden = self.venta()
        self.clienta.street = 'Costa Inventada'
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Costa Inventada')
        self.clienta._dcasa_poner_ubicacion(*CERCA, 'pin', referencia='Frente a Costa Inventada')
        self.assertEqual(orden._dcasa_lugar_vetado(), '', 'su casa está en otro lado')
        self.clienta._dcasa_poner_ubicacion(*COSTA, 'pin', referencia='Casa')
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Costa Inventada')
        veto.action_quitar()
        self.assertEqual(orden._dcasa_lugar_vetado(), '')

    def test_por_el_corregimiento_o_el_distrito_del_punto(self):
        orden = self.venta()
        self.clienta._dcasa_poner_ubicacion(*COSTA, 'pin', referencia='Casa')
        distrito = self.clienta.dcasa_distrito
        self.assertTrue(distrito)
        self.vetar(distrito, 'distrito')
        self.assertEqual(orden._dcasa_lugar_vetado(), distrito)

    def test_la_vista_previa_lo_dice_sin_precio(self):
        antes = vista_previa(self.env, *COSTA)
        self.assertEqual(antes['no_enviamos'], '')
        self.assertTrue(antes['precio'])
        self.vetar()
        datos = vista_previa(self.env, *COSTA)
        self.assertEqual((datos['no_enviamos'], datos['precio']), ('Por ahora no enviamos a Costa Inventada', None))
        self.assertTrue(vista_previa(self.env, *CERCA)['precio'])

    def test_el_enlace_no_guarda_un_punto_vetado(self):
        self.vetar(alcance='domicilio')
        orden = self.venta()
        enlace, _url = self.env['dcasa.ubicacion.enlace']._crear(self.clienta, orden=orden)
        with self.assertRaisesRegex(UbicacionInvalida, 'no llevamos a domicilio a Costa Inventada') as falla:
            enlace._confirmar(*COSTA, 'pin', referencia='Casa')
        self.assertEqual(falla.exception.motivo, 'vetado')
        self.assertFalse(self.clienta._dcasa_ubic_punto())
        # El enlace sigue sirviendo para marcar otra dirección.
        enlace._confirmar(*CERCA, 'pin', referencia='Casa')
        self.assertTrue(self.clienta._dcasa_ubic_punto())

    def test_con_la_venta_confirmada_no_se_frena(self):
        orden = self.venta()
        orden.action_confirm()
        self.vetar()
        enlace, _url = self.env['dcasa.ubicacion.enlace']._crear(self.clienta, orden=orden)
        enlace._confirmar(*COSTA, 'pin', referencia='Casa')
        self.assertTrue(self.clienta._dcasa_ubic_punto())
        self.assertEqual(orden._dcasa_lugar_vetado(), '')

    def test_la_excepcion_vale_para_el_punto(self):
        self.vetar()
        orden = self.venta()
        self.clienta._dcasa_poner_ubicacion(*COSTA, 'pin', referencia='Casa')
        orden.with_user(self.gerencia_envios)._dcasa_poner_excepcion('va con un familiar')
        self.assertEqual(orden._dcasa_lugar_vetado(), '')
        self.assertEqual(vista_previa(self.env, *COSTA, orden=orden)['no_enviamos'], '')


@tagged('post_install', '-at_install')
class TestAsistentePuntoVetado(EnviosJuanCase):

    def test_con_su_casa_en_un_lugar_vetado_no_se_cobra(self):
        self.ajustes.write({'enlace_pago_yappy': ENLACE, 'ubicacion_antes_de_pagar': True})
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba II')], limit=1))
        self.confirma()
        self.env['dcasa.envio.veto'].create({'name': 'Costa Inventada'})
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'falta_ubicacion')
        self.confirma('(ubicación)')
        self.conv.partner_id._dcasa_poner_ubicacion(*COSTA, 'whatsapp', confirmada=True)
        datos = self.salida('enlace_de_pago', {})
        self.assertEqual(datos['estado'], 'no_enviamos', datos)
        self.assertNotIn(ENLACE, json.dumps(datos))
        self.assertNotIn('pasar_a_vendedora', json.dumps(datos))


@tagged('post_install', '-at_install')
class TestRutasVetadas(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        gerencia = new_test_user(cls.env, login='ger_vetos_u', groups='base.group_user,dcasa_base.group_gerencia')
        importar(cls.env, gerencia)
        cls.env['dcasa.envio.tarifa'].search([], limit=1).with_user(gerencia).action_aprobar()
        cls.clienta = cls.env['res.partner'].create({'name': 'Bea Prueba'})
        cls.env['dcasa.envio.veto'].create({'name': 'Costa Inventada', 'motivo': 'un motivo interno'})

    def setUp(self):
        super().setUp()
        reiniciar_limite()
        self.addCleanup(reiniciar_limite)
        entorno = patch.dict('os.environ', {'GOOGLE_MAPS_CLAVE_NAVEGADOR': '', 'GOOGLE_MAPS_CLAVE_SERVIDOR': ''})
        entorno.start()
        self.addCleanup(entorno.stop)

    def test_la_pagina_lo_dice_y_el_servidor_no_guarda(self):
        _enlace, url = self.env['dcasa.ubicacion.enlace']._crear(self.clienta)
        base = '/u/' + url.rsplit('/u/', 1)[1]

        def mandar(ruta, punto, **otros):
            return self.url_open(base + ruta, data=json.dumps({'lat': punto[0], 'lon': punto[1], **otros}),
                                 headers={'Content-Type': 'application/json'})
        zona = mandar('/zona', COSTA)
        self.assertEqual(zona.json()['no_enviamos'], 'Por ahora no enviamos a Costa Inventada')
        self.assertFalse(zona.json()['precio'])
        self.assertNotIn('motivo interno', zona.text)
        malo = mandar('/guardar', COSTA, origen='pin', referencia='Casa')
        self.assertGreaterEqual(malo.status_code, 400)
        self.assertEqual(malo.json()['motivo'], 'vetado')
        self.assertIn('no enviamos a Costa Inventada', malo.text)
        self.clienta.invalidate_recordset()
        self.assertFalse(self.clienta._dcasa_ubic_punto())
        self.assertEqual(mandar('/guardar', CERCA, origen='pin', referencia='Casa').status_code, 200)


@tagged('post_install', '-at_install')
class TestTiendaVetada(HttpCase):
    """El checkout de la tienda: el domicilio no se puede escoger ni pagar; el retiro sí."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        gerencia = new_test_user(cls.env, login='ger_vetos_t', groups='base.group_user,dcasa_base.group_gerencia')
        importar(cls.env, gerencia)
        cls.env['dcasa.envio.tarifa'].search([], limit=1).with_user(gerencia).action_aprobar()
        cls.website = cls.env['website'].search([], limit=1)
        cls.domicilio = cls.env['sale.order']._dcasa_envio_transportista()
        cls.domicilio.website_published = True
        cls.retiro = cls.env['delivery.carrier'].create({
            'name': 'Retiro inventado', 'fixed_price': 0.0, 'website_published': True,
            'product_id': cls.env['product.product'].create({'name': 'Retiro', 'type': 'service'}).id})
        cls.cuenta = new_test_user(cls.env, login='vetos_clienta', password='vetos_clienta',
                                   groups='base.group_portal')
        cls.partner = cls.cuenta.partner_id
        cls.partner.write({'phone': '+507 6123-0000', 'email': 'vetos@example.com', 'street': 'Casa 1',
                           'city': 'Panamá', 'country_id': cls.env.ref('base.pa').id})
        cls.partner._dcasa_poner_ubicacion(*COSTA, 'gps', precision=9, confirmada=True, referencia='Casa 1')
        producto = cls.env['product.product'].create({
            'name': 'Artículo web', 'type': 'consu', 'list_price': 20.0, 'website_published': True})
        cls.orden = cls.env['sale.order'].create({
            'partner_id': cls.partner.id, 'website_id': cls.website.id,
            'order_line': [(0, 0, {'product_id': producto.id})]})
        cls.orden._set_delivery_method(cls.domicilio)

    def setUp(self):
        super().setUp()
        self.authenticate('vetos_clienta', 'vetos_clienta')

    def test_el_domicilio_no_se_paga_y_el_retiro_si(self):
        aviso = 'no llevamos a domicilio a Costa Inventada'
        self.assertNotIn(aviso, self.url_open('/shop/checkout').text)
        veto = self.env['dcasa.envio.veto'].create({'name': 'Costa Inventada', 'alcance': 'domicilio'})
        self.assertIn(aviso, self.url_open('/shop/checkout').text)
        self.assertEqual(self.orden._dcasa_lugar_vetado(), 'Costa Inventada')
        pago = self.url_open('/shop/payment')
        self.assertIn(self.orden._dcasa_mensaje_vetado().split('.')[0], pago.text, 'dice por qué no se puede pagar')
        self.assertNotIn('name="o_payment_radio"', pago.text)
        self.orden._set_delivery_method(self.retiro)
        self.assertEqual(self.orden._dcasa_lugar_vetado(), '')
        self.assertNotIn('no enviamos', self.url_open('/shop/payment').text.lower())
        self.orden._set_delivery_method(self.domicilio)
        veto.action_quitar()
        self.assertNotIn(aviso, self.url_open('/shop/checkout').text)
