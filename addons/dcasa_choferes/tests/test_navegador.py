"""«Mis entregas» en un navegador de verdad, como la abre un chofer en su celular (390 px) y, de pasada, en una
computadora.

* Sin scroll de lado, 16 px de margen, botones de al menos 44 px de alto y letra de 16 px o más en los campos (para que
  el iPhone no haga zoom al escribir).
* La página baja con el dedo (eventos táctiles por el protocolo de Chrome, no ``scrollTop``) y los tres «cómo salió»
  se abren al tocarlos.
* Marca: cada elemento amarillo está sobre un fondo azul (el amarillo nunca toca el blanco) y sin sombras ni degradados.
"""
import contextlib
import json

from odoo.tests import HttpCase, tagged
from odoo.tests.common import ChromeBrowser

from ..motor import reglas
from .common import CELULAR_LUIS, PIN, ChoferesComun

# Los de Baby Caleb (docs/MARCA_BABY_CALEB.md): el naranja de los botones y el navy de las franjas.
AMARILLO = 'rgb(238, 146, 74)'
AZUL = 'rgb(27, 50, 70)'

MEDIR = """(() => {
    const raiz = document.scrollingElement;
    const cajas = [...document.querySelectorAll('main .tarjeta, main .hero, main details, main form')]
        .map((e) => e.getBoundingClientRect());
    return {scroll: window.scrollY, alto: raiz.scrollHeight, visible: window.innerHeight,
            ancho: raiz.scrollWidth, anchoVisible: window.innerWidth,
            izquierda: Math.min(...cajas.map((c) => c.left)),
            derecha: Math.min(...cajas.map((c) => window.innerWidth - c.right)),
            overflowY: getComputedStyle(document.body).overflowY,
            overflowHtml: getComputedStyle(document.documentElement).overflowY,
            botones: [...document.querySelectorAll('.boton, summary')]
                .map((b) => Math.round(b.getBoundingClientRect().height)),
            campos: [...document.querySelectorAll('input:not([type=hidden]), textarea')]
                .map((c) => parseFloat(getComputedStyle(c).fontSize)),
            texto: document.body.textContent};
})()"""

BRAND = """(() => {
    const fondo = (e) => {
        for (let n = e; n; n = n.parentElement) {
            const c = getComputedStyle(n).backgroundColor;
            if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') { return c; }
        }
        return 'rgb(255, 255, 255)';
    };
    const amarillos = [...document.querySelectorAll('body *')].filter(
        (e) => getComputedStyle(e).backgroundColor === 'AMARILLO' || getComputedStyle(e).color === 'AMARILLO');
    const mal = amarillos.filter((e) => {
        const propio = getComputedStyle(e).backgroundColor === 'AMARILLO';
        const sobre = propio ? fondo(e.parentElement) : fondo(e);
        return sobre !== 'AZUL';
    }).map((e) => e.tagName + '.' + e.className);
    const planos = [...document.querySelectorAll('body *')].filter((e) => {
        const s = getComputedStyle(e);
        return s.boxShadow !== 'none' || s.backgroundImage !== 'none' || s.textShadow !== 'none';
    }).map((e) => e.tagName + '.' + e.className);
    return {amarillos: amarillos.length, mal, planos,
            cabecera: getComputedStyle(document.querySelector('.cab')).backgroundColor};
})()""".replace('AMARILLO', AMARILLO).replace('AZUL', AZUL)


@tagged('post_install', '-at_install')
class TestMisEntregasEnElNavegador(ChoferesComun, HttpCase):

    def _sesion(self):
        """Entra por HTTP (como lo haría el teléfono) y devuelve la cookie de la sesión para el navegador."""
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': CELULAR_LUIS, 'pin': PIN},
                      allow_redirects=False)
        return self.opener.cookies.get('session_id')

    @contextlib.contextmanager
    def _chrome(self, ruta, ancho=390, alto=844, tactil=True, con_sesion=True, oscuro=False):
        cookie = self._sesion() if con_sesion else None
        self.opener.cookies.clear()
        self.browser_size = f'{ancho}x{alto}'
        self.touch_enabled = tactil
        browser = ChromeBrowser(self, headless=True)
        with self.allow_requests(browser=browser), contextlib.ExitStack() as atexit:
            atexit.callback(self._wait_remaining_requests)
            atexit.enter_context(browser.cleanup)
            self.cr.flush()
            self.cr.clear()
            if tactil:
                browser._websocket_request('Emulation.setTouchEmulationEnabled', params={
                    'enabled': True, 'maxTouchPoints': 5})
                browser._websocket_request('Emulation.setDeviceMetricsOverride', params={
                    'mobile': True, 'width': ancho, 'height': alto, 'deviceScaleFactor': 2})
            if oscuro:      # como un celular en modo oscuro
                browser._websocket_request('Emulation.setEmulatedMedia', params={
                    'features': [{'name': 'prefers-color-scheme', 'value': 'dark'}]})
            if cookie:
                browser.set_cookie('session_id', cookie, '/', '127.0.0.1')
            browser.navigate_to(f'{self.base_url()}{ruta}', wait_stop=True)
            yield browser

    def _js(self, browser, expresion):
        res = browser._websocket_request('Runtime.evaluate', params={
            'expression': expresion, 'awaitPromise': True, 'returnByValue': True}, timeout=30)
        if res.get('exceptionDetails'):
            self.fail(f'JavaScript falló: {json.dumps(res["exceptionDetails"], default=str)[:600]}')
        return res['result'].get('value')

    def _caber_en_el_celular(self, medidas):
        self.assertLessEqual(medidas['ancho'], medidas['anchoVisible'], f'hay scroll de lado: {medidas}')
        self.assertGreaterEqual(medidas['izquierda'], 15, f'sin 16 px de margen a la izquierda: {medidas}')
        self.assertGreaterEqual(medidas['derecha'], 15, f'sin 16 px de margen a la derecha: {medidas}')
        self.assertNotIn('hidden', (medidas['overflowY'], medidas['overflowHtml']), 'nada de overflow: hidden')
        self.assertTrue(medidas['botones'] and min(medidas['botones']) >= 44, f'botones chicos: {medidas["botones"]}')
        self.assertTrue(all(tamano >= 16 for tamano in medidas['campos']), f'letra chica: {medidas["campos"]}')

    def _marca(self, browser):
        marca = self._js(browser, BRAND)
        self.assertEqual(marca['mal'], [], 'el amarillo solo sobre el azul')
        self.assertEqual(marca['planos'], [], 'sin sombras ni degradados')
        self.assertEqual(marca['cabecera'], AZUL)
        return marca

    def test_entrar_en_el_celular(self):
        with self._chrome('/choferes', con_sesion=False) as browser:
            medidas = self._js(browser, MEDIR)
            self._caber_en_el_celular(medidas)
            self.assertIn('Tu celular', medidas['texto'])
            marca = self._marca(browser)
            self.assertEqual(marca['amarillos'], 1, 'el botón «Entrar», sobre el bloque azul')

    def test_la_lista_en_el_celular(self):
        numero = self.disponible().name       # (se lee antes: con Chrome abierto no se toca la base desde aquí)
        with self._chrome('/choferes/entregas') as browser:
            medidas = self._js(browser, MEDIR)
            self._caber_en_el_celular(medidas)
            self.assertIn('Disponibles', medidas['texto'])
            self.assertIn(numero, medidas['texto'])
            self.assertIn('Barrio Inventado, La Chorrera', medidas['texto'])
            self._marca(browser)

    def test_la_lista_con_varios_pedidos_deja_marcarlos_en_el_celular(self):
        """Con varios disponibles: una casilla grande por pedido y la barra azul con el botón amarillo (el amarillo
        solo sobre el azul), sin scroll de lado y con la letra de los campos en 16 px o más."""
        self.sincronizar()
        with self._chrome('/choferes/entregas') as browser:
            medidas = self._js(browser, MEDIR)
            self._caber_en_el_celular(medidas)
            self.assertIn('Tomar los marcados', medidas['texto'])
            casillas = self._js(browser, """[...document.querySelectorAll('input[type=checkbox][name=codigo]')]
                .map((c) => ({alto: Math.round(c.closest('label').getBoundingClientRect().height),
                              ancho: Math.round(c.getBoundingClientRect().width)}))""")
            self.assertEqual(len(casillas), 2, 'una por pedido disponible')
            for casilla in casillas:
                self.assertGreaterEqual(casilla['alto'], 44, f'casilla chica: {casillas}')
                self.assertGreaterEqual(casilla['ancho'], 20)
            self.assertEqual(self._marca(browser)['amarillos'], 1, 'el botón de la barra azul')

    def test_mi_ruta_en_el_celular(self):
        self.sincronizar()
        for entrega in self.entrega_de(self.entrega_envio) | self.entrega_de(self.entrega_flete):
            entrega._tomar(self.luis)
        with self._chrome('/choferes/ruta') as browser:
            medidas = self._js(browser, MEDIR)
            self._caber_en_el_celular(medidas)
            self.assertIn('Parada 1', medidas['texto'])
            self.assertIn('Parada 2', medidas['texto'])
            self.assertIn('Orden sugerido', medidas['texto'])
            self.assertIn('Abrir en Waze', medidas['texto'])
            self.assertIn('Calle de prueba 1', medidas['texto'])
            marca = self._marca(browser)
            self.assertEqual(marca['amarillos'], 1, 'solo el título «Orden sugerido», sobre el azul')

    def test_dejar_el_pedido_tiene_su_pantalla_con_motivos_de_un_toque(self):
        """Desde el 23 dic 2026: cinco motivos de un toque; «Otro» abre un campo corto (sin script) y el botón
        amarillo va en la franja azul."""
        entrega = self.disponible()
        entrega._tomar(self.luis)
        with self._chrome(f'/choferes/entrega/{entrega.codigo}/dejar') as browser:
            antes = self._js(browser, MEDIR)
            self._caber_en_el_celular(antes)
            self.assertIn('¿Por qué lo dejas?', antes['texto'])
            motivo = self._js(browser, """(() => {
                const campo = document.querySelector('.otro-campo');
                const antes = getComputedStyle(campo).display;
                const chips = [...document.querySelectorAll('.motivos label')];
                chips.find((c) => c.textContent.trim() === 'Otro').click();
                const t = document.querySelector('input[name=motivo]');
                return {antes, despues: getComputedStyle(campo).display, cuantos: chips.length,
                        altos: chips.map((c) => Math.round(c.getBoundingClientRect().height)),
                        letra: parseFloat(getComputedStyle(t).fontSize), largo: t.maxLength,
                        scripts: document.scripts.length};
            })()""")
            self.assertEqual((motivo['antes'], motivo['despues']), ('none', 'block'))
            self.assertEqual(motivo['cuantos'], 5)
            self.assertGreaterEqual(min(motivo['altos']), 44)
            self.assertGreaterEqual(motivo['letra'], 16)
            self.assertEqual(motivo['largo'], reglas.MAX_MOTIVO)
            self.assertEqual(motivo['scripts'], 0)
            self.assertEqual(self._marca(browser)['amarillos'], 1)

    def test_la_vista_previa_lleva_el_boton_amarillo_sobre_el_azul(self):
        entrega = self.disponible()
        with self._chrome(f'/choferes/entrega/{entrega.codigo}') as browser:
            medidas = self._js(browser, MEDIR)
            self._caber_en_el_celular(medidas)
            self.assertIn('Tomar este pedido', medidas['texto'])
            self.assertNotIn('Calle de prueba', medidas['texto'])
            self.assertEqual(self._marca(browser)['amarillos'], 1)

    def test_un_pedido_que_llevo_baja_con_el_dedo_y_se_abren_los_tres_resultados(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        with self._chrome(f'/choferes/entrega/{entrega.codigo}') as browser:
            antes = self._js(browser, MEDIR)
            self._caber_en_el_celular(antes)
            self.assertIn('Calle de prueba 1', antes['texto'])
            self.assertIn('Abrir en Waze', antes['texto'])
            self.assertGreater(antes['alto'], antes['visible'] + 300, f'falta una página más alta: {antes}')
            self._marca(browser)
            toque = lambda tipo, puntos: browser._websocket_request(   # noqa: E731
                'Input.dispatchTouchEvent', params={'type': tipo, 'touchPoints': puntos})
            toque('touchStart', [{'x': 195, 'y': 760}])
            for paso in range(1, 21):
                toque('touchMove', [{'x': 195, 'y': 760 - paso * 25}])
            toque('touchEnd', [])
            self._js(browser, 'new Promise((ok) => setTimeout(ok, 600))')
            despues = self._js(browser, MEDIR)
            self.assertGreater(despues['scroll'], antes['scroll'] + 200, f'el dedo no baja la página: {despues}')
            abiertos = self._js(browser, """(() => {
                const todos = [...document.querySelectorAll('details')];
                const antes = todos.map((d) => d.open);
                todos.forEach((d) => d.querySelector('summary').click());
                return {antes, despues: todos.map((d) => d.open),
                        capture: [...document.querySelectorAll('input[type=file]')]
                            .map((i) => i.getAttribute('capture')),
                        requeridas: [...document.querySelectorAll('textarea')].map((t) => t.required)};
            })()""")
            # Los tres «cómo salió» («dejar el pedido» tiene su propia pantalla desde el 23 dic 2026).
            self.assertEqual(abiertos['antes'], [False, False, False])
            self.assertEqual(abiertos['despues'], [True, True, True], 'tocar el título abre cada uno')
            self.assertEqual(abiertos['capture'], ['environment'] * 3, 'la cámara de atrás')
            self.assertEqual(abiertos['requeridas'], [False, True, True],
                             'la nota es obligatoria si no se entregó')

    def test_en_la_computadora_queda_centrado_y_no_se_estira(self):
        with self._chrome('/choferes', ancho=1366, alto=768, tactil=False, con_sesion=False) as browser:
            medidas = self._js(browser, """(() => {
                const caja = document.querySelector('main.caja').getBoundingClientRect();
                return {ancho: caja.width, izquierda: caja.left, derecha: window.innerWidth - caja.right,
                        scrollLado: document.scrollingElement.scrollWidth > window.innerWidth};
            })()""")
            self.assertLessEqual(medidas['ancho'], 640)
            self.assertAlmostEqual(medidas['izquierda'], medidas['derecha'], delta=2)
            self.assertFalse(medidas['scrollLado'])
