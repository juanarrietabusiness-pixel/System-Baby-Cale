"""La política de privacidad explica «Entrar con Google» antes de que el botón se encienda (Google lo exige)."""
import re

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestPrivacidadGoogle(HttpCase):

    def test_la_politica_lo_dice_con_el_boton_apagado(self):
        self.env.ref('auth_oauth.provider_google').write({'enabled': False, 'client_id': False})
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
