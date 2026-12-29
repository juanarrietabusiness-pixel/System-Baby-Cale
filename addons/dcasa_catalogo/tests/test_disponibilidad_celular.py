"""La etiqueta de disponibilidad se ve al abrir la ficha en el celular, sin bajar y sin que la tape la barra fija de
«Agregar al carrito» (ajuste del lote 1 de la web, 2026-11-13): va en la misma línea del precio, a la derecha de
«+ ITBMS». Medido en Chrome como teléfono, con un nombre de tres líneas y una foto cuadrada (el peor caso del
catálogo), en los tres estados y en tres teléfonos comunes."""
import base64
import io

from PIL import Image

from odoo.addons.website_dcasa.tests.chrome_movil import ChromeMovilCase
from odoo.tests import tagged

# Ancho × alto de pantalla (CSS): Android común, iPhone 12-15 y iPhone Pro Max.
# Las insignias de la marca Baby Caleb: [fondo, letra, punto]. «Disponible», salvia claro con letra navy y el punto
# verde de texto; «Quedan pocas», el naranja de relleno con letra navy (5.56); «Agotado», navy con letra crema.
COLORES = {
    'disponible': ['rgba(145, 201, 162, 0.3)', 'rgb(27, 50, 70)', 'rgb(83, 115, 92)'],
    'pocas': ['rgb(238, 146, 74)', 'rgb(27, 50, 70)', 'rgb(27, 50, 70)'],
    'agotado': ['rgb(27, 50, 70)', 'rgb(249, 246, 237)', 'rgb(249, 246, 237)'],
}
TELEFONOS = ((360, 800), (390, 844), (430, 932))

MEDIR = """
    (async () => {
        const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
        for (let i = 0; i < 200 && document.body.getAttribute('is-ready') !== 'true'; i++) { await esperar(50); }
        await esperar(300);
        window.scrollTo(0, 0);
        const insignia = document.querySelector('.o_dcasa_disponibilidad');
        const e = insignia.getBoundingClientRect();
        const ei = getComputedStyle(insignia);
        const colores = [ei.backgroundColor, ei.color,
                         getComputedStyle(insignia.querySelector('.o_dcasa_disponibilidad_punto')).backgroundColor];
        const precio = document.querySelector('.product_price').getBoundingClientRect();
        const cta = document.querySelector('#o_wsale_cta_wrapper');
        const fija = getComputedStyle(cta).position === 'fixed';
        return {
            pantalla: [innerWidth, innerHeight], pagina: document.documentElement.scrollWidth, colores,
            etiqueta: [e.top, e.bottom, e.left, e.right], precio: [precio.top, precio.bottom, precio.right],
            barra: fija ? cta.getBoundingClientRect().top : innerHeight, barraAlto: cta.getBoundingClientRect().height,
        };
    })()
"""

# Los mismos teléfonos, acostados: la foto ocupa toda la pantalla y pasa por debajo de la barra fija.
ACOSTADOS = ((740, 360), (667, 375))

TOCAR = """
    (async () => {
        const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
        for (let i = 0; i < 200 && document.body.getAttribute('is-ready') !== 'true'; i++) { await esperar(50); }
        await esperar(300);
        const boton = document.querySelector('#add_to_cart');
        const b = boton.getBoundingClientRect();
        const foto = document.querySelector('#o-carousel-product').getBoundingClientRect();
        const encima = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
        return { fija: getComputedStyle(document.querySelector('#o_wsale_cta_wrapper')).position, abajo: b.bottom,
                 cruza: foto.bottom > b.top, toca: boton.contains(encima), encima: encima && encima.className };
    })()
"""


def _foto():
    salida = io.BytesIO()
    Image.new('RGB', (1200, 1200), (205, 205, 210)).save(salida, 'JPEG')
    return base64.b64encode(salida.getvalue())


@tagged('post_install', '-at_install')
class TestDisponibilidadALaVistaEnElCelular(ChromeMovilCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        base = {'type': 'consu', 'is_storable': True, 'sale_ok': True, 'is_published': True,
                'allow_out_of_stock_order': True, 'list_price': 238.99, 'image_1920': _foto(),
                'public_categ_ids': [(6, 0, cls.env.ref('website_dcasa.public_category_colchones').ids)]}
        nombre = 'COLCHÓN DR. PRUEBA ORTOPÉDICO A CUADROS AZUL Y BLANCO, LATERAL GRIS'
        ubicacion = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        cls.productos = {}
        for estado, cantidad in (('disponible', 12), ('pocas', 3), ('agotado', 0)):
            producto = cls.env['product.template'].create({**base, 'name': f'{nombre} {estado.upper()}'})
            if cantidad:
                cls.env['stock.quant']._update_available_quantity(producto.product_variant_id, ubicacion, cantidad)
            cls.productos[estado] = producto

    def test_se_ve_al_abrir_la_ficha_en_la_linea_del_precio(self):
        for ancho, alto in TELEFONOS:
            for estado, producto in self.productos.items():
                with self.subTest(telefono=f'{ancho}x{alto}', estado=estado), self._chrome_movil(ancho) as browser:
                    browser._websocket_request('Emulation.setDeviceMetricsOverride', params={
                        'width': ancho, 'height': alto, 'deviceScaleFactor': 2, 'mobile': True})
                    browser.navigate_to(self.base_url() + producto.website_url, wait_stop=True)
                    self.assertTrue(browser._wait_ready())
                    m = self._evaluar(browser, MEDIR)
                    arriba, abajo, izquierda, derecha = m['etiqueta']
                    self.assertLessEqual(m['pagina'], ancho)
                    self.assertGreaterEqual(arriba, 0)
                    self.assertLessEqual(derecha, ancho, 'entera de ancho')
                    self.assertLessEqual(abajo, m['barra'], 'no la tapa la barra fija de «Agregar al carrito»')
                    self.assertLess(m['barraAlto'], 90, 'la barra fija en una sola fila')
                    centro_etiqueta, centro_precio = (arriba + abajo) / 2, (m['precio'][0] + m['precio'][1]) / 2
                    self.assertAlmostEqual(centro_etiqueta, centro_precio, delta=12, msg='en la línea del precio')
                    self.assertGreater(izquierda, m['precio'][2], 'a la derecha del precio y de «+ ITBMS»')
                    # Las insignias de Baby Caleb (fondo, letra, punto); nada del amarillo de D'CASA.
                    self.assertEqual(m['colores'], COLORES[estado], estado)
                    self.assertNotIn('rgb(254, 208, 15)', m['colores'])

    def test_con_el_celular_acostado_la_foto_no_tapa_agregar_al_carrito(self):
        for ancho, alto in ACOSTADOS:
            with self.subTest(telefono=f'{ancho}x{alto}'), self._chrome_movil(ancho) as browser:
                browser._websocket_request('Emulation.setDeviceMetricsOverride', params={
                    'width': ancho, 'height': alto, 'deviceScaleFactor': 2, 'mobile': True})
                browser.navigate_to(self.base_url() + self.productos['disponible'].website_url, wait_stop=True)
                self.assertTrue(browser._wait_ready())
                m = self._evaluar(browser, TOCAR)
                self.assertEqual(m['fija'], 'fixed')
                self.assertLessEqual(m['abajo'], alto, 'el botón, dentro de la pantalla')
                self.assertTrue(m['cruza'], 'la foto pasa por donde está la barra (si no, la prueba no prueba nada)')
                self.assertTrue(m['toca'], f"encima del botón está «{m['encima']}»")
