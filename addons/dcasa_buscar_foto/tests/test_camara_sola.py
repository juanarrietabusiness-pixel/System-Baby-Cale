"""La camarita del buscador va sola (el dueño, 2026-12-30): debajo de la caja salía además otra camarita con el texto
«Busca con una foto», que sobraba. Ese renglón no vuelve, en ninguna caja ni tamaño de pantalla; la cámara de la caja
sigue, se puede tocar y conserva su nombre para el lector de pantalla."""
import re

from odoo.addons.website_dcasa.tests.chrome_movil import ChromeMovilCase
from odoo.tests import HttpCase, tagged

NOMBRE = 'Busca con una foto'


@tagged('post_install', '-at_install')
class TestCamaraSola(HttpCase):

    def test_el_renglon_de_abajo_no_vuelve_y_la_camara_conserva_su_nombre(self):
        self.assertFalse(self.env.ref('dcasa_buscar_foto.pista_de_la_camara', raise_if_not_found=False))
        for ruta in ('/', '/shop'):
            with self.subTest(ruta=ruta):
                html = self.url_open(ruta).text
                self.assertNotIn('o_dcasa_foto_pista', html)
                camaras = re.findall(r'<label[^>]*o_dcasa_foto_boton_icono.*?</label>', html, re.S)
                self.assertGreaterEqual(len(camaras), 2, 'la cabecera y la tienda llevan cámara')
                for camara in camaras:
                    self.assertIn(f'title="{NOMBRE}"', camara)
                    self.assertRegex(camara, rf'<span[^>]*visually-hidden[^>]*>{NOMBRE}</span>')
                # Fuera de los botones (y sin mirar los comentarios), ese texto no sale en ninguna caja.
                for caja in re.findall(r'<form[^>]*o_searchbar_form.*?</form>', html, re.S):
                    sin_camara = re.sub(r'<label[^>]*o_dcasa_foto_boton.*?</label>', '', caja, flags=re.S)
                    self.assertNotIn(NOMBRE, sin_camara)


@tagged('post_install', '-at_install')
class TestCamaraSolaEnElNavegador(ChromeMovilCase):

    def test_una_sola_camara_a_la_vista_sin_hueco_y_se_puede_tocar(self):
        for ancho in (390, 1366):
            with self.subTest(ancho=ancho), self._chrome_movil(ancho) as browser:
                browser.navigate_to(self.base_url() + '/shop', wait_stop=True)
                self.assertTrue(browser._wait_ready())
                ve = self._evaluar(browser, """(async () => {
                    for (let i = 0; i < 200 && document.body.getAttribute('is-ready') !== 'true'; i++) {
                        await new Promise((ok) => setTimeout(ok, 50));
                    }
                    const f = [...document.querySelectorAll('.o_wsale_products_searchbar_form')]
                        .find((e) => e.offsetParent);
                    const grupo = f.querySelector('.input-group').getBoundingClientRect();
                    const boton = f.querySelector('.o_dcasa_foto_boton').getBoundingClientRect();
                    const toca = document.elementFromPoint(boton.left + boton.width / 2, boton.top + boton.height / 2);
                    return {
                        camaras: [...f.querySelectorAll('.fa-camera')].filter((e) => e.offsetParent).length,
                        sobra: Math.round(f.getBoundingClientRect().bottom - grupo.bottom),
                        medidas: [boton.width, boton.height],
                        toca: !!toca && toca.classList.contains('o_dcasa_foto_archivo'),
                    };
                })()""")
                self.assertEqual(ve['camaras'], 1)
                self.assertLessEqual(ve['sobra'], 2, 'debajo de la caja no queda un hueco')
                self.assertGreaterEqual(min(ve['medidas']), 44)
                self.assertTrue(ve['toca'], 'al tocar la cámara se abre el selector de fotos')
