"""La política de privacidad explica «Entrar con Google» cuando está encendido (apagado: test_revision.py)."""
import re

from odoo.tests import HttpCase, tagged

from .common import CLIENT_ID, SECRETO


@tagged('post_install', '-at_install')
class TestPrivacidadGoogle(HttpCase):

    def setUp(self):
        super().setUp()
        self.env.ref('auth_oauth.provider_google').write({
            'enabled': True, 'client_id': CLIENT_ID, 'dcasa_client_secret': SECRETO})

    def test_la_politica_lo_dice_con_google_encendido(self):
        html = ' '.join(self.url_open('/privacidad').text.split())
        seccion = re.search(r'<div id="privacidad-google">(.*?)</div>', html)
        self.assertTrue(seccion)
        for frase in ('nos confirma tu nombre y tu correo', 'no la usamos ni la guardamos', 'dirección IP',
                      'Solo si marcas aparte la casilla de Meta', 'desde «Mis datos»'):
            self.assertIn(frase, seccion.group(1))
        self.assertLess(html.index('id="privacidad-google"'), html.index('id="privacidad-meta"'))

    def test_se_dibuja_sin_pagina(self):
        """La compuerta de Meta dibuja el cuerpo sin petición: la sección nueva no la rompe."""
        html = str(self.env['ir.qweb']._render('website_dcasa.privacidad_cuerpo', {}))
        self.assertIn('id="privacidad-google"', html)
        self.assertIn('id="privacidad-meta"', html)
