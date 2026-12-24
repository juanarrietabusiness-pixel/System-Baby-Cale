"""La pantalla «Avisos de pedidos nuevos» en un navegador de verdad (Chrome, 390 px, como la abre un chofer): su script
corre sin romperse, registra el service worker y deja ver «Activar avisos»; cabe en el celular; el amarillo no aparece
sin azul. No suscribe nada ni manda ningún aviso: solo mira la pantalla."""
import os
from unittest.mock import patch

from odoo.tests import HttpCase, tagged

from . import test_navegador
from .test_push import PushComun

ESPERAR_Y_MEDIR = """new Promise((listo) => {
    const medir = () => {
        const estado = document.getElementById('av-estado').textContent;
        const visibles = (selector) => [...document.querySelectorAll(selector)]
            .filter((e) => e.offsetParent !== null).map((e) => e.getBoundingClientRect());
        const raiz = document.scrollingElement;
        const cajas = visibles('main details, main .aviso, main .boton');
        return {estado, ancho: raiz.scrollWidth, anchoVisible: window.innerWidth,
                izquierda: Math.min(...cajas.map((c) => c.left)),
                derecha: Math.min(...cajas.map((c) => window.innerWidth - c.right)),
                botones: visibles('.boton, summary').map((c) => Math.round(c.height)),
                activar: !document.getElementById('av-activar').hidden,
                quitar: !document.getElementById('av-desactivar').hidden,
                texto: document.body.textContent};
    };
    const cada = setInterval(() => {
        if (!document.getElementById('av-estado').textContent.startsWith('Revisando')) {
            clearInterval(cada);
            listo(medir());
        }
    }, 200);
    setTimeout(() => { clearInterval(cada); listo(medir()); }, 15000);
})"""


@tagged('post_install', '-at_install')
class TestAvisosEnElNavegador(PushComun, HttpCase):
    # Lo de abrir Chrome con la sesión del chofer es lo mismo que en test_navegador.py: se reutiliza tal cual.
    # (sin traer la clase al módulo: así el cargador de pruebas no la corre dos veces)
    _sesion = test_navegador.TestMisEntregasEnElNavegador._sesion
    _chrome = test_navegador.TestMisEntregasEnElNavegador._chrome
    _js = test_navegador.TestMisEntregasEnElNavegador._js
    _marca = test_navegador.TestMisEntregasEnElNavegador._marca

    def test_la_pantalla_de_avisos_en_el_celular(self):
        with self._chrome('/choferes/avisos') as browser:
            medidas = self._js(browser, ESPERAR_Y_MEDIR)
            self.assertNotIn('Revisando', medidas['estado'], f'el script no llegó a decidir nada: {medidas}')
            self.assertLessEqual(medidas['ancho'], medidas['anchoVisible'], f'hay scroll de lado: {medidas}')
            self.assertGreaterEqual(medidas['izquierda'], 15, f'sin 16 px de margen a la izquierda: {medidas}')
            self.assertGreaterEqual(medidas['derecha'], 15, f'sin 16 px de margen a la derecha: {medidas}')
            self.assertTrue(medidas['botones'] and min(medidas['botones']) >= 44, f'botones chicos: {medidas}')
            # En Chrome de verdad, sin haber tocado nada: el permiso está sin decidir y no hay suscripción.
            self.assertEqual(medidas['estado'], 'Los avisos no están activados en este celular.', medidas)
            self.assertTrue(medidas['activar'])
            self.assertFalse(medidas['quitar'])
            for pieza in ('Avisos de pedidos nuevos', 'Android (Chrome)', 'iPhone (Safari)'):
                self.assertIn(pieza, medidas['texto'])
            self.assertNotIn(self.privada_vapid, medidas['texto'])
            marca = self._marca(browser)
            self.assertEqual(marca['amarillos'], 0)

    def test_sin_claves_la_pantalla_lo_dice_y_no_ofrece_activar(self):
        with patch.dict(os.environ, {'DCASA_VAPID_PRIVATE': ''}), self._chrome('/choferes/avisos') as browser:
            medidas = self._js(browser, ESPERAR_Y_MEDIR)
            self.assertFalse(medidas['activar'])
            self.assertIn('todavía no están encendidos', medidas['texto'])
            self.assertLessEqual(medidas['ancho'], medidas['anchoVisible'])

    def test_el_service_worker_queda_registrado_con_alcance_choferes(self):
        with self._chrome('/choferes/avisos') as browser:
            self._js(browser, ESPERAR_Y_MEDIR)
            registro = self._js(browser, """navigator.serviceWorker.getRegistration('/choferes').then((r) => {
                const sw = r && (r.active || r.waiting || r.installing);
                return sw ? {alcance: new URL(r.scope).pathname, script: new URL(sw.scriptURL).pathname} : null;
            })""")
            self.assertEqual(registro, {'alcance': '/choferes', 'script': '/choferes/sw.js'})
