"""La página de la compra y sus rutas, sin sesión: ningún dato en el GET, los topes, el mapa que vuelve solo y las
otras puertas de pago cerradas. Datos inventados."""
import json
import os
from unittest.mock import patch

from odoo.addons.dcasa_envios.controllers.choferes import reiniciar_limite
from odoo.addons.dcasa_ubicacion.tests.common import CERCA
from odoo.tests import HttpCase, tagged

from .common import CompraCase


class CompraHttpCase(CompraCase, HttpCase):

    def setUp(self):
        super().setUp()
        reiniciar_limite()
        self.addCleanup(reiniciar_limite)
        entorno = patch.dict(os.environ, {'GOOGLE_MAPS_API_KEY': '', 'GOOGLE_MAPS_BROWSER_KEY': ''})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.registro = self.compra()
        self.ruta = self.registro._ruta()
        self.env.flush_all()

    def post(self, accion, cuerpo=None, ruta=None, datos=None):
        return self.url_open(f'{ruta or self.ruta}/{accion}', data=datos if datos is not None else json.dumps(
            cuerpo or {}), headers={'Content-Type': 'application/json'})

    def estado(self):
        return self.post('estado').json()['estado']

    def url_del_pedido(self):
        return f'/my/orders/{self.orden.id}?access_token={self.orden._portal_ensure_token()}'


@tagged('post_install', '-at_install')
class TestCompraPorHttp(CompraHttpCase):

    def test_la_pagina_no_lleva_datos_y_va_estricta(self):
        self.llenar()
        self.env.flush_all()
        r = self.url_open(self.ruta)
        self.assertEqual(r.status_code, 200)
        for privado in ('Rosa', '8-765-1234', 'rosa.prueba', 'portón', self.orden.name, 'access_token'):
            self.assertNotIn(privado, r.text)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        self.assertIn('noindex', r.headers['X-Robots-Tag'])
        self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])
        self.registro.invalidate_recordset()
        self.assertFalse(self.registro.abierto_el, 'la vista previa de WhatsApp no cuenta como abrirlo')
        estado = self.post('estado')
        self.assertNotIn('8-765-1234', estado.text)
        self.registro.invalidate_recordset()
        self.assertTrue(self.registro.abierto_el)

    def test_enlace_falso_404_sin_decir_nada(self):
        malo = self.ruta[:-4] + 'zzzz'
        self.assertEqual(self.url_open(malo).status_code, 404)
        r = self.post('datos', {'version': 0, 'correo': 'x@gmail.com'}, ruta=malo)
        self.assertEqual((r.status_code, r.json()), (404, {'estado': {'situacion': 'no_sirve'}}))
        self.assertEqual(self.post('borrar').status_code, 404, 'solo las acciones que hay')

    def test_tope_de_tamano_y_de_ritmo(self):
        self.assertIn(self.post('datos', datos='x' * 5000).status_code, (400, 413))
        self.assertEqual(self.post('datos', datos='[1]').status_code, 400)
        for _n in range(60):
            r = self.post('estado')
        self.assertEqual(r.status_code, 429)
        self.assertIn('Un momento', self.url_open(self.ruta).text)

    def test_de_punta_a_punta_con_el_mapa_y_sin_sus_datos_en_la_pagina_de_pago(self):
        r = self.post('datos', {'version': self.estado()['version'], 'nombre': 'Rosa María Prueba',
                                'cedula': '8-765-1234', 'correo': 'rosa.nueva@gmail.com'}).json()
        self.assertTrue(r['ok'], r)
        ir = self.post('entrega', {'version': r['estado']['version'], 'opcion': 'mapa'}).json()['ir']
        self.assertIn(self.ruta, self.url_open(ir).text)
        r = self.url_open(f'{ir}/guardar', data=json.dumps({
            'lat': CERCA[0], 'lon': CERCA[1], 'origen': 'pin', 'referencia': 'Casa 24 morada'}),
            headers={'Content-Type': 'application/json'})
        self.assertEqual((r.status_code, r.json().get('volver')), (200, self.ruta), r.text)
        estado = self.estado()
        self.assertEqual(estado['faltan'], [])
        r = self.post('pagar', {'huella': estado['huella']}).json()
        self.assertTrue(r['ok'], r)
        html = self.url_open(r['ir']).text
        self.assertIn('o_dcasa_aviso_salida', html)
        self.assertIn('1:00 p. m.', html)
        for privado in ('8-765-1234', 'rosa.nueva@gmail.com', 'Casa 24 morada'):
            self.assertNotIn(privado, html)

    def test_la_pagina_del_pedido_no_se_salta_la_casa(self):
        self.llenar()
        self.env.flush_all()
        for extra in ('', '&allow_payment=yes', '&payment_amount=10', '&showPaymentModal=true'):
            html = self.url_open(self.url_del_pedido() + extra).text
            self.assertIn('Completar y pagar', html)
            self.assertIn(self.ruta, html)
            self.assertNotIn('o_payment_form', html, extra)
            self.assertNotIn('name="o_payment_submit_button"', html)
        r = self.url_open(f'/my/orders/{self.orden.id}/transaction', data=json.dumps({'params': {
            'access_token': self.orden._portal_ensure_token(), 'provider_id': self.proveedor.id,
            'payment_method_id': self.env.ref('payment.payment_method_unknown').id, 'token_id': None,
            'amount': self.orden.amount_total, 'flow': 'direct', 'tokenization_requested': False,
            'landing_route': '/x', 'is_validation': False}}), headers={'Content-Type': 'application/json'})
        self.assertIn('error', r.json())
        self.env.invalidate_all()
        self.assertFalse(self.orden.transaction_ids)

    def test_marcar_mi_casa_del_pedido_lleva_a_la_compra(self):
        r = self.url_open(f'/u/pedido/{self.orden.id}?access_token={self.orden._portal_ensure_token()}',
                          allow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers['Location'].endswith(self.ruta))
        self.ajustes.un_solo_enlace = False
        self.env.flush_all()
        r = self.url_open(f'/u/pedido/{self.orden.id}?access_token={self.orden._portal_ensure_token()}',
                          allow_redirects=False)
        self.assertNotIn('/mi-compra/', r.headers.get('Location', ''))

    def test_el_pedido_de_siempre_sigue_igual_y_lleva_el_aviso(self):
        self.ajustes.un_solo_enlace = False
        self.orden.write({'dcasa_compra_enlace': False, 'require_payment': True})
        self.env.flush_all()
        html = self.url_open(self.url_del_pedido()).text
        self.assertNotIn('Completar y pagar', html)
        self.assertIn('o_dcasa_aviso_salida', html)
