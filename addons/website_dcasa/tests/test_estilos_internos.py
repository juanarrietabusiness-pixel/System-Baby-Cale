"""La portada no baja los estilos de pagar ni de Mi cuenta (``website_dcasa.estilos_internos``)."""
import re

from odoo.tests import HttpCase, tagged

PAQUETE = 'website_dcasa.estilos_internos'


@tagged('post_install', '-at_install')
class TestEstilosInternos(HttpCase):

    def css(self, paquete):
        adjunto = self.env['ir.qweb']._get_asset_bundle(paquete, js=False).css()
        return adjunto.raw.decode()

    def test_solo_la_portada_se_queda_sin_ellos(self):
        self.assertNotIn(PAQUETE, self.url_open('/').text)
        for ruta in ('/shop', '/shop/cart', '/web/login', '/contactus'):
            with self.subTest(ruta=ruta):
                html = self.url_open(ruta).text
                principal = html.index('web.assets_frontend.min.css')
                self.assertGreater(html.index(f'{PAQUETE}.min.css'), principal, 'después de los de siempre')

    def test_cada_regla_esta_en_un_solo_paquete(self):
        generales, internos = self.css('web.assets_frontend'), self.css(PAQUETE)
        for clase in ('.o_dcasa_pago_cabecera', '.o_dcasa_mc_bloque', '.o_dcasa_yappy'):
            with self.subTest(clase=clase):
                self.assertIn(clase, internos)
                self.assertNotRegex(generales, re.escape(clase) + r'\\b')
        # Solo lo nuestro: Bootstrap y la letra de los íconos no se repiten.
        self.assertNotRegex(internos, r'(?m)(^|\})\s*\.(btn-primary|container)\s*\{')
        self.assertNotIn('@font-face', internos)
