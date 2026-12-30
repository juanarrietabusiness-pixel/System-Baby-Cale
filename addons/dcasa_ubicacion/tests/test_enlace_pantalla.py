"""La página del enlace (/u/<secreto>) a pantalla completa (2026-12-28; docs/UBICACION.md).

El mismo patrón que la capa del mapa del checkout (``test_capa_mapa.py``), sin «dialog»: la página entera ES «marcar la
casa». Con el enlace vigente y el mapa, la página ocupa la pantalla y no se desplaza: el buscador arriba, el mapa con
el pin fijo al centro (y su etiqueta), «Mi ubicación» flotando sobre el mapa y una hoja abajo, siempre a la vista, con
qué falta, la zona y el envío, el número de casa (el paso 3 del mensaje del chat) y «Sí, aquí es».

Aquí se mide en Chrome a 320 × 640, 390 × 844 (teléfonos) y 1366 × 650 (una portátil con las barras del navegador):

* recién abierta: nada se desplaza ni se desborda de lado, el mapa es lo más grande, y el botón final está a la vista,
  apagado, con lo que falta escrito encima;
* tras mover el mapa a mano: el botón sigue dentro de la pantalla sin deslizar; con la zona salen la zona, el envío y
  el número de casa, y el campo y el botón se ven a la vez; con la casa escrita el botón se enciende, y guarda;
* cuando la caja del mapa cambia de tamaño (la hoja crece, el teclado), el punto que la clienta marcó no se corre;
* con el teclado afuera (simulado: el área visible se encoge), el campo y el botón quedan dentro de lo que se ve;
* si «guardar» falla, el respaldo sale a la vista sin mover el botón;
* sin mapa (sin la clave de Google) sigue sirviendo con el buscador y «Mi ubicación», en una página que baja.

Regla (docs/CONTEXTO_AGENTICO.md, 2026-12-27): con el navegador abierto la prueba no toca la base. El enlace se crea
antes de abrir Chrome y lo guardado se lee después de cerrarlo; antes de cerrar se espera a que la página termine.
"""
import os
from unittest.mock import patch

from odoo.addons.website_dcasa.tests.chrome_movil import ChromeMovilCase
from odoo.tests import tagged

from .test_auditoria_2_clienta import CLAVE_FALSA, MAPA_FALSO
from .test_auditoria_clienta import WHATSAPP_TIENDA, _preparar_tabla, _SinClaves

# (ancho, alto, ¿teléfono?). 1366 × 650 es una portátil con las barras del navegador.
TAMANOS = [(320, 640, True), (390, 844, True), (1366, 650, False)]

# Lo que se ve. «entero»: la caja cabe en la pantalla. «encima»: nada la tapa (lo que hay en su centro es ella misma).
VER = """
window.esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));
window.$ = (s) => document.querySelector(s);
window.hasta = async (cond, ms = 6000) => {
    for (let i = 0; i < ms / 50 && !cond(); i++) await esperar(50);
    return cond();
};
window.caja = (s) => { const e = typeof s === 'string' ? $(s) : s; const r = e && e.getBoundingClientRect();
                       return r && r.height && r.width ? r : null; };
window.entero = (s, alto = innerHeight) => { const r = caja(s);
    return !!r && r.top >= -1 && r.left >= -1 && r.bottom <= alto + 1 && r.right <= innerWidth + 1; };
window.encima = (s) => { const e = typeof s === 'string' ? $(s) : s, r = caja(e);
    if (!r) return false;
    const que = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!que && (que === e || e.contains(que)); };
// Lo que se sale de la pantalla por un lado (lo recortado a 1 px para el lector de pantalla no cuenta).
window.desborda = () => [...document.querySelectorAll('body *')].filter((e) => {
    const r = e.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && (r.right > innerWidth + 1 || r.left < -1);
}).map((e) => e.id || e.className || e.tagName).slice(0, 5);
window.ver = (alto = innerHeight) => {
    const mapa = caja('#o_dcasa_mapa'), pin = caja('.pin'), hoja = caja('.hoja-pie'), boton = $('#o_dcasa_confirmar');
    const arriba = caja('.arriba'), centro = caja('.centro'), laHoja = caja('.hoja');
    return {
        clases: document.body.className,
        // La página no se desplaza: ni está desplazada ni tiene hacia dónde.
        fija: [Math.round(scrollY), document.documentElement.scrollHeight <= innerHeight + 1,
               getComputedStyle(document.body).overflowY],
        ancho: document.documentElement.scrollWidth <= innerWidth, desborda: desborda(),
        boton: entero(boton, alto) && encima(boton), encendido: !boton.disabled,
        alto_boton: Math.round(caja(boton).height), ancho_boton: Math.round(caja(boton).width),
        texto_boton: boton.textContent.trim(), arriba_boton: Math.round(caja(boton).top),
        falta: $('#o_dcasa_falta').textContent,
        falta_vista: !$('#o_dcasa_falta').textContent || (entero('#o_dcasa_falta', alto) && encima('#o_dcasa_falta')),
        mapa: mapa ? [Math.round(mapa.width), Math.round(mapa.height)] : null,
        // El pin, entero dentro del mapa que se ve (entre el buscador y la hoja).
        pin: !!pin && !!centro && pin.top >= centro.top && pin.bottom <= centro.bottom && entero('.pin', alto),
        punta_del_pin: pin && mapa ? [Math.round(pin.left + pin.width / 2 - (mapa.left + mapa.width / 2)),
                                      Math.round(pin.bottom - (mapa.top + mapa.height / 2))] : null,
        etiqueta: $('#o_dcasa_pista').textContent, etiqueta_vista: entero('.pista', alto),
        gps: entero('#o_dcasa_gps', alto) && encima('#o_dcasa_gps'),
        gps_medidas: caja('#o_dcasa_gps') ? [Math.round(caja('#o_dcasa_gps').width),
                                             Math.round(caja('#o_dcasa_gps').height)] : null,
        gps_texto: $('#o_dcasa_gps').textContent.replace(/\\s+/g, ' ').trim(),
        buscador: entero('#o_dcasa_buscar', alto) && encima('#o_dcasa_buscar'),
        // Sin mapa la hoja no es una caja (sus piezas bajan con la página): no hay orden que medir.
        orden: !!arriba && !!centro && !!laHoja && [Math.round(centro.top - arriba.bottom),
                                                    Math.round(laHoja.top - centro.bottom),
                                                    Math.round(alto - hoja.bottom)],
        casa: entero('#o_dcasa_referencia', alto) && encima('#o_dcasa_referencia'),
        casa_esta: !!caja('#o_dcasa_referencia'),
        // Tapada (recortada a 1 px para el lector de pantalla) no cuenta como a la vista.
        titulo: !!caja('#o_dcasa_titulo') && caja('#o_dcasa_titulo').width > 1 && entero('#o_dcasa_titulo', alto),
        tarjeta: !$('#o_dcasa_tarjeta').hidden,
        zona: $('#o_dcasa_zona').textContent, precio: $('#o_dcasa_precio').textContent,
        aviso: [$('#o_dcasa_aviso').textContent, !!caja('#o_dcasa_aviso')],
        mas: !!caja('#o_dcasa_mas'), opcionales: !!caja('#o_dcasa_recibe'),
    };
};
window.conZona = () => hasta(() => /Villa/.test($('#o_dcasa_zona').textContent) && !$('#o_dcasa_tarjeta').hidden
    && $('#o_dcasa_falta').textContent !== '⏳ Un momento…');
window.moverAMano = (lat = 8.9012, lon = -79.8013) => {
    const m = window.mapaFalso;
    m.disparar('dragstart');
    m.setZoom(18);
    m.arrastrar(lat - m.c.lat(), lon - m.c.lng());
};
window.escribir = (s, texto) => { $(s).value = texto; $(s).dispatchEvent(new Event('input', { bubbles: true })); };
window.gps = (accuracy) => { navigator.geolocation.getCurrentPosition = (ok) =>
    ok({ coords: { latitude: 8.9012, longitude: -79.8013, accuracy } }); };
// Las peticiones de zona que salen (cada una es «el punto cambió») y un corte de red a pedido.
window.zonas = [];
(() => {
    const deVerdad = window.fetch;
    window.fetch = (url, op) => {
        if (/\\/zona$/.test(String(url))) window.zonas.push(JSON.parse(op.body));
        if (/\\/guardar$/.test(String(url)) && window.cortar)
            return new Promise((_ok, mal) => setTimeout(() => mal(new TypeError('Failed to fetch')), 50));
        return deVerdad(url, op);
    };
})();
true;
"""

# Antes de cerrar Chrome (o de irse a otra página): que la página termine (sus letras y lo que tenga en camino).
FIN = """
(async () => {
    for (let i = 0; i < 200 && document.readyState !== 'complete'; i++) await new Promise((ok) => setTimeout(ok, 50));
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    await new Promise((ok) => setTimeout(ok, 300));
    return document.readyState;
})()
"""

# Recién abierta: lo que se ve sin tocar nada, y lo que dice la cabeza de la página.
ABIERTA = """
(async () => {
    await esperar(200);
    const s = { ve: ver(), gesto: window.mapaFalso && window.mapaFalso.op.gestureHandling,
                viewport: $('meta[name=viewport]').content,
                pasos: [...document.querySelectorAll('.paso')].filter((e) => caja(e)).map((e) => e.textContent),
                letra: ['#o_dcasa_buscar', '#o_dcasa_referencia', '#o_dcasa_recibe', '#o_dcasa_tel']
                    .map((q) => parseFloat(getComputedStyle($(q)).fontSize)),
                vivos: ['#o_dcasa_falta', '#o_dcasa_aviso', '#o_dcasa_tarjeta']
                    .map((q) => $(q).getAttribute('aria-live')),
                alerta: $('#o_dcasa_error').getAttribute('role'),
                h1: [...document.querySelectorAll('h1')].filter((e) => caja(e)).map((e) => e.textContent.trim()) };
    // El foco se ve: el contorno del botón del GPS con el teclado.
    $('#o_dcasa_gps').focus({ focusVisible: true });
    s.foco = getComputedStyle($('#o_dcasa_gps')).outlineStyle;
    $('#o_dcasa_gps').blur();
    return s;
})()
"""

# Mover el mapa a mano: el botón nunca sale de la pantalla; con la zona salen el número de casa y el precio; con la
# casa escrita se enciende; lo opcional se abre sin llevarse el botón; y guarda.
A_MANO = """
(async () => {
    const s = {};
    moverAMano();
    await esperar(150);
    s.sin_zona = ver();
    s.con_zona_llego = await conZona();
    await esperar(250);
    s.con_zona = ver();
    escribir('#o_dcasa_referencia', 'Casa 24, portón negro');
    await esperar(150);
    s.con_casa = ver();
    if (caja('#o_dcasa_mas')) {
        $('#o_dcasa_mas').click();
        await esperar(250);
        s.abierto = [$('#o_dcasa_mas').getAttribute('aria-expanded'), ver()];
        // Lo opcional cabe o se desplaza DENTRO de la hoja: el último campo se puede traer a la vista.
        $('label[for=o_dcasa_foto]').scrollIntoView({ block: 'nearest' });
        await esperar(150);
        s.foto = [entero('label[for=o_dcasa_foto]') && encima('label[for=o_dcasa_foto]'), ver()];
        $('#o_dcasa_mas').click();
        await esperar(200);
    }
    await esperar(900);            // pasa la ventana en que el mapa sostiene el punto tras un cambio de tamaño
    s.zonas = window.zonas.length;
    $('#o_dcasa_confirmar').click();
    s.guardo = await hasta(() => !$('#o_dcasa_hecho').hidden);
    await esperar(150);
    s.listo = { clases: document.body.className, titulo: $('#o_dcasa_hecho h1').textContent,
                zona: $('#o_dcasa_hecho_zona').textContent, formulario: $('#o_dcasa_formulario').hidden,
                a_la_vista: entero('#o_dcasa_hecho h1'), ancho: document.documentElement.scrollWidth <= innerWidth };
    return s;
})()
"""

# La caja del mapa cambia de tamaño (la hoja crece al llegar la zona; el teclado). Si el mapa, al medirse, corre su
# centro, la casa marcada cambiaría sola: el punto se sostiene. Y el mismo corrimiento SIN cambio de tamaño sí cuenta
# (si no, lo primero no probaría nada), igual que si la clienta tiene el dedo en el mapa.
TAMANO = """
(async () => {
    const s = {}, m = window.mapaFalso, LatLng = window.google.maps.LatLng;
    const centro = () => [m.c.lat(), m.c.lng()].map((n) => Math.round(n * 1e6) / 1e6);
    const correr = () => { m.c = new LatLng(m.c.lat() + 0.0003, m.c.lng()); m.idle(); };
    const cambiarElTamano = async () => { $('#o_dcasa_mapa').classList.toggle('prueba-mas-chico');
                                          await esperar(120); };
    const estilo = document.createElement('style');
    estilo.nonce = $('#o_dcasa_ubic').dataset.nonce;
    estilo.textContent = '#o_dcasa_mapa.prueba-mas-chico { height: 70% !important; }';
    document.head.appendChild(estilo);
    moverAMano();
    await conZona();
    escribir('#o_dcasa_referencia', 'Casa 24');
    await esperar(1000);
    const punto = centro(), pedidas = window.zonas.length;
    s.antes = [punto, !$('#o_dcasa_confirmar').disabled];
    // 1) Cambia el tamaño y el mapa corre su centro: vuelve al punto y no se pide otra zona.
    const alto = caja('#o_dcasa_mapa').height;
    await cambiarElTamano();
    s.cambio_el_alto = Math.round(alto - caja('#o_dcasa_mapa').height) > 20;
    correr();
    await esperar(700);
    s.sostenido = [centro(), window.zonas.length - pedidas, !$('#o_dcasa_confirmar').disabled,
                   $('#o_dcasa_zona').textContent];
    // 2) El mismo corrimiento sin cambio de tamaño (pasada la ventana): es un punto nuevo.
    await esperar(900);
    correr();
    await esperar(900);
    s.sin_cambio = [centro()[0] !== punto[0], window.zonas.length - pedidas];
    // 3) Con el dedo en el mapa, el cambio de tamaño no lo devuelve a ningún lado.
    await conZona();
    const antes = window.zonas.length;
    m.disparar('dragstart');
    m.c = new LatLng(8.9013, -79.8014);
    await cambiarElTamano();
    s.con_el_dedo = centro();
    m.idle();
    await esperar(900);
    s.soltado = [centro(), window.zonas.length - antes];
    await conZona();
    return s;
})()
"""

# El teclado del teléfono, simulado: el área visible (visualViewport) se encoge 300 px y avisa. La página toma ese
# alto: el campo donde se escribe y «Sí, aquí es» quedan dentro de lo que se ve.
TECLADO = """
(async () => {
    const s = {}, vv = window.visualViewport, visible = innerHeight - 300;
    moverAMano();
    await conZona();
    await esperar(250);
    $('#o_dcasa_referencia').focus();
    Object.defineProperty(vv, 'height', { configurable: true, get: () => visible });
    vv.dispatchEvent(new Event('resize'));
    await esperar(500);
    s.visible = visible;
    s.con_teclado = [document.body.className, Math.round(caja(document.body).height), ver(visible),
                     document.activeElement.id, Math.round(scrollY)];
    escribir('#o_dcasa_referencia', 'Casa 24');
    await esperar(150);
    s.escrito = ver(visible);
    // «Listo» en el teclado: suelta el campo (el teclado se cierra).
    $('#o_dcasa_referencia').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    delete vv.height;
    vv.dispatchEvent(new Event('resize'));
    await esperar(400);
    s.sin_teclado = [document.body.className, Math.round(caja(document.body).height), innerHeight,
                     document.activeElement.id, ver()];
    await esperar(900);
    return s;
})()
"""

# «Guardar» falla (sin red): el respaldo sale a la vista, junto al error, y «Sí, aquí es» no se mueve.
FALLA = """
(async () => {
    const s = {};
    gps(10);
    $('#o_dcasa_gps').click();
    await conZona();
    escribir('#o_dcasa_referencia', 'Casa 24');
    await esperar(1000);
    const antes = ver();
    window.cortar = true;
    $('#o_dcasa_confirmar').click();
    await hasta(() => !!$('#o_dcasa_error').textContent);
    await esperar(700);
    const despues = ver();
    s.error = $('#o_dcasa_error').textContent;
    s.respaldo = [$('#o_dcasa_respaldo').hidden, entero('#o_dcasa_respaldo') && encima('#o_dcasa_copiar'),
                  caja('#o_dcasa_respaldo').bottom <= caja('#o_dcasa_error').top + 1];
    s.boton = [antes.boton, despues.boton, despues.encendido, despues.texto_boton];
    // El botón sigue pegado abajo: lo único que le quita sitio es el error que salió encima de él, en el pie.
    s.pegado = [antes.orden[2], despues.orden[2]];
    s.error_vista = entero('#o_dcasa_error') && encima('#o_dcasa_error');
    return s;
})()
"""

# El buscador: sus resultados caen SOBRE el mapa (no lo empujan); lo buscado es la barriada, no la puerta, así que hay
# que mover el mapa: lo dice la línea de «qué falta», una sola vez (el aviso del mapa, que dice lo mismo, no se repite).
BUSCAR = """
(async () => {
    const s = {}, alto = () => Math.round(caja('#o_dcasa_mapa').height);
    const antes = alto();
    $('#o_dcasa_buscar').focus();
    escribir('#o_dcasa_buscar', 'Villa Prueba');
    await hasta(() => !!$('#o_dcasa_lista .opcion'));
    const opcion = $('#o_dcasa_lista .opcion');
    s.lista = [alto() - antes, entero(opcion) && encima(opcion), Math.round(caja(opcion).height),
               caja('#o_dcasa_lista').top >= caja('#o_dcasa_buscar').bottom - 4,
               caja('#o_dcasa_lista').top < caja('.centro').bottom];
    opcion.click();
    await esperar(300);
    s.buscado = [ver(), $('#o_dcasa_lista').children.length, document.activeElement.id];
    moverAMano(8.90125, -79.80135);
    s.llego = await conZona();
    await esperar(200);
    s.movido = ver();
    await esperar(900);
    return s;
})()
"""

# Sin mapa: una página que baja, con el título, el buscador, «Mi ubicación» (grande, con su paso) y el número de casa
# a la vista desde el principio. El GPS bueno da la zona y, con la casa, guarda.
SIN_MAPA = """
(async () => {
    const s = { ve: ver(), h1: caja('#o_dcasa_titulo') && Math.round(caja('#o_dcasa_titulo').top),
                orden: [caja('#o_dcasa_titulo').bottom <= caja('#o_dcasa_buscar').top,
                        caja('#o_dcasa_buscar').bottom <= caja('#o_dcasa_gps').top,
                        caja('#o_dcasa_gps').bottom <= caja('#o_dcasa_referencia').top,
                        caja('#o_dcasa_referencia').bottom <= caja('#o_dcasa_confirmar').top],
                otra_casa: caja('.otra-casa') && $('.otra-casa').textContent.trim(),
                mapa_marco: !!caja('.mapa-marco'), alto_pagina: document.documentElement.scrollHeight };
    gps(10);
    $('#o_dcasa_gps').click();
    s.llego = await conZona();
    s.con_zona = ver();
    s.zona_antes_de_la_casa = caja('#o_dcasa_tarjeta').bottom <= caja('#o_dcasa_referencia').top;
    escribir('#o_dcasa_referencia', 'Casa 24, portón negro');
    await esperar(150);
    $('#o_dcasa_confirmar').scrollIntoView({ block: 'nearest' });
    await esperar(150);
    s.con_casa = ver();
    $('#o_dcasa_confirmar').click();
    s.guardo = await hasta(() => !$('#o_dcasa_hecho').hidden);
    s.listo = [$('#o_dcasa_hecho h1').textContent, $('#o_dcasa_hecho_zona').textContent];
    return s;
})()
"""


@tagged('post_install', '-at_install')
class TestEnlaceAPantalla(_SinClaves, ChromeMovilCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _preparar_tabla(cls.env, 'ger_enlace_pantalla')
        cls.env['website'].search([]).write({'dcasa_whatsapp_number': WHATSAPP_TIENDA})
        cls.cliente = cls.env['res.partner'].create({'name': 'Eva Pantalla', 'phone': '+507 6555-0323'})

    def _tamano(self, browser, tamano):
        ancho, alto, telefono = tamano
        browser._websocket_request('Emulation.setDeviceMetricsOverride', params={
            'width': ancho, 'height': alto, 'deviceScaleFactor': 2 if telefono else 1, 'mobile': telefono})
        browser._websocket_request('Emulation.setTouchEmulationEnabled', params={'enabled': telefono})

    def _recorrer(self, camino, tamano, con_mapa=True):
        """Crea un enlace (ANTES de abrir Chrome), lo abre en ese tamaño con el mapa de mentira (o sin mapa: sin la
        clave de Google), corre el camino y espera a que la página termine. Devuelve lo que midió y el enlace (para
        leer lo guardado DESPUÉS de cerrar el navegador)."""
        enlace, url = self.env['dcasa.ubicacion.enlace']._crear(self.cliente)
        ruta = self.base_url() + '/u/' + url.rsplit('/u/', 1)[1]
        self.env.flush_all()
        clave = {'GOOGLE_MAPS_CLAVE_NAVEGADOR': CLAVE_FALSA} if con_mapa else {}
        with patch.dict(os.environ, clave), self._chrome_movil(tamano[0]) as browser:
            self._tamano(browser, tamano)
            if con_mapa:
                browser._websocket_request('Page.addScriptToEvaluateOnNewDocument', params={'source': MAPA_FALSO})
            browser.navigate_to(ruta, wait_stop=True)
            self.assertTrue(browser._wait_ready())
            self.assertTrue(self._evaluar(browser, VER))
            if con_mapa:
                self.assertTrue(self._evaluar(browser, 'hasta(() => !!window.mapaFalso)'), 'el mapa de mentira montó')
            r = self._evaluar(browser, camino)
            self.assertEqual(self._evaluar(browser, FIN), 'complete')
        return r, enlace

    def assertBotonALaVista(self, ve, donde, encendido, telefono=True):
        self.assertTrue(ve['boton'], f'{donde}: «Sí, aquí es», entero dentro de la pantalla y sin nada encima')
        self.assertEqual(ve['encendido'], encendido, f'{donde}: ¿encendido? (falta: {ve["falta"]!r})')
        self.assertGreaterEqual(ve['alto_boton'], 48, f'{donde}: el botón, de 48 px o más')
        self.assertTrue(ve['falta_vista'], f'{donde}: lo que falta se lee encima del botón')
        self.assertEqual(ve['fija'][:2], [0, True], f'{donde}: la página no se desplaza ni tiene hacia dónde')
        self.assertEqual(ve['fija'][2], 'hidden', donde)
        self.assertTrue(ve['ancho'], f'{donde}: nada se desborda de lado')
        self.assertEqual(ve['desborda'], [], f'{donde}: nada se sale por un lado')
        self.assertTrue(ve['pin'], f'{donde}: el pin, entero dentro del mapa que se ve')
        self.assertEqual(ve['punta_del_pin'], [0, 0], f'{donde}: la punta del pin marca el centro del mapa')
        self.assertTrue(ve['gps'], f'{donde}: «Mi ubicación», a la vista sobre el mapa')
        self.assertTrue(ve['buscador'], f'{donde}: el buscador, a la vista')
        if telefono:
            # De arriba abajo y sin huecos: el buscador, el mapa y la hoja, que va pegada al borde de abajo.
            self.assertEqual(ve['orden'], [0, 0, 0], donde)

    # --- Con mapa ---------------------------------------------------------------------------------------------------

    def test_1_recien_abierta_el_mapa_ocupa_la_pantalla_y_el_boton_se_ve(self):
        for tamano in TAMANOS:
            ancho, alto, telefono = tamano
            with self.subTest(tamano=tamano):
                r, _enlace = self._recorrer(ABIERTA, tamano)
                ve = r['ve']
                self.assertIn('marcar', ve['clases'].split())
                self.assertNotIn('sin-mapa', ve['clases'].split())
                self.assertBotonALaVista(ve, 'recién abierta', encendido=False, telefono=telefono)
                self.assertEqual(ve['falta'], '📍 Toque «Mi ubicación» o busque su barriada')
                self.assertEqual(ve['texto_boton'], 'Sí, aquí es', 'el nombre que dice el mensaje del chat')
                self.assertEqual((ve['etiqueta'], ve['etiqueta_vista']), ('Mueva el mapa', True))
                self.assertEqual(r['h1'], ['¿Dónde le entregamos?'])
                self.assertFalse(ve['tarjeta'], 'sin punto no hay zona ni precio que mostrar')
                # El paso 2 del chat: «Mi ubicación», con su nombre a la vista (no solo un ícono).
                self.assertEqual(ve['gps_texto'], '2 Mi ubicación')
                self.assertGreaterEqual(ve['gps_medidas'][1], 48)
                self.assertLessEqual(ve['gps_medidas'][0], 240, '«Mi ubicación» flota: no es una barra de lado a lado')
                # El mapa de la página entera se mueve con un dedo (no hay página que bajar debajo).
                self.assertEqual(r['gesto'], 'greedy')
                self.assertIn('viewport-fit=cover', r['viewport'], 'las zonas seguras del iPhone')
                self.assertTrue(all(letra >= 16 for letra in r['letra']), f'iPhone no acerca los campos: {r["letra"]}')
                self.assertEqual(r['vivos'], ['polite', 'polite', 'polite'])
                self.assertEqual(r['alerta'], 'alert')
                self.assertNotEqual(r['foco'], 'none', 'el foco del teclado se ve')
                mapa_ancho, mapa_alto = ve['mapa']
                if telefono:
                    self.assertEqual(mapa_ancho, ancho, 'el mapa, de lado a lado')
                    self.assertGreaterEqual(mapa_alto, alto * 0.5,
                                            f'el mapa es lo más grande de la pantalla: {ve["mapa"]}')
                    # El paso 3 sale cuando hay zona: mientras tanto, el mapa tiene el sitio.
                    self.assertFalse(ve['casa_esta'])
                    self.assertEqual(r['pasos'], ['2'])
                else:
                    self.assertGreaterEqual(mapa_ancho, ancho * 0.6, 'en la computadora, el mapa grande a la izquierda')
                    self.assertGreaterEqual(mapa_alto, alto * 0.85)
                    self.assertLessEqual(ve['ancho_boton'], 420, 'el botón mide lo que el panel: no se estira')
                    self.assertTrue(ve['casa'], 'en la computadora el número de casa está desde el principio')
                    self.assertEqual(r['pasos'], ['2', '3'])
                    self.assertEqual((ve['mas'], ve['opcionales']), (False, True), 'lo opcional, ya abierto')

    def test_2_tras_mover_el_mapa_a_mano_el_boton_y_el_numero_de_casa_se_ven(self):
        for tamano in TAMANOS:
            _ancho, alto, telefono = tamano
            with self.subTest(tamano=tamano):
                r, enlace = self._recorrer(A_MANO, tamano)
                # Lo guardado se lee con el navegador ya cerrado.
                enlace.invalidate_recordset()
                guardado = (enlace.estado, self.cliente.dcasa_ubic_origen, self.cliente.dcasa_referencia)
                self.cliente.dcasa_referencia = False
                sin_zona, con_zona, con_casa = r['sin_zona'], r['con_zona'], r['con_casa']
                # Movido a mano, todavía sin zona: el botón está a la vista y apagado, y dice que espere.
                self.assertBotonALaVista(sin_zona, 'movido, sin zona', encendido=False, telefono=telefono)
                self.assertEqual(sin_zona['falta'], '⏳ Un momento…')
                self.assertEqual(sin_zona['etiqueta'], 'Viendo su zona…')
                self.assertEqual(sin_zona['aviso'][0], '', 'un punto bueno no necesita aviso')
                # Llega la zona: la zona, el envío y el paso 3; el botón sigue apagado porque falta la casa.
                self.assertTrue(r['con_zona_llego'])
                self.assertBotonALaVista(con_zona, 'con zona', encendido=False, telefono=telefono)
                self.assertEqual(con_zona['falta'], '🏠 Escriba su número de casa')
                self.assertIn('Villa Prueba II', con_zona['zona'])
                self.assertTrue(con_zona['precio'].startswith('Envío $'), con_zona['precio'])
                self.assertTrue(con_zona['tarjeta'])
                self.assertFalse(con_zona['titulo'], 'la pregunta deja su sitio a la zona y el precio')
                self.assertEqual(con_zona['etiqueta'], con_zona['zona'], 'la etiqueta del pin dice la barriada')
                self.assertTrue(con_zona['etiqueta_vista'])
                self.assertTrue(con_zona['casa'], 'el número de casa, a la vista y sin nada encima')
                if telefono:
                    self.assertGreaterEqual(con_zona['mapa'][1], alto * 0.3,
                                            f'con la hoja crecida el mapa sigue sirviendo: {con_zona["mapa"]}')
                # Con la casa escrita: encendido, sin nada que falte.
                self.assertBotonALaVista(con_casa, 'con casa', encendido=True, telefono=telefono)
                self.assertEqual(con_casa['falta'], '')
                self.assertTrue(con_casa['casa'], 'el campo y el botón se ven a la vez')
                if telefono:
                    # Lo opcional va plegado; abierto, el botón no se va y lo de abajo se alcanza dentro de la hoja.
                    self.assertEqual((con_casa['mas'], con_casa['opcionales']), (True, False))
                    expandido, abierto = r['abierto']
                    self.assertEqual(expandido, 'true')
                    self.assertTrue(abierto['opcionales'])
                    self.assertBotonALaVista(abierto, 'con lo opcional abierto', encendido=True)
                    foto_a_la_vista, con_foto = r['foto']
                    self.assertTrue(foto_a_la_vista, 'la foto se alcanza desplazando la hoja, no la página')
                    self.assertBotonALaVista(con_foto, 'con la foto a la vista', encendido=True)
                # Mover a mano pidió UNA zona: que la hoja crezca (y el mapa se encoja) no es un punto nuevo.
                self.assertEqual(r['zonas'], 1, 'el punto no cambia cuando la hoja cambia de tamaño')
                # Guarda, y «¡Listo!» vuelve a ser una página normal.
                self.assertTrue(r['guardo'])
                listo = r['listo']
                self.assertEqual(listo['titulo'], '¡Listo!')
                self.assertIn('Villa Prueba II', listo['zona'])
                self.assertNotIn('marcar', listo['clases'].split())
                self.assertTrue(listo['formulario'] and listo['a_la_vista'] and listo['ancho'], listo)
                self.assertEqual(guardado, ('usado', 'pin', 'Casa 24, portón negro'))

    def test_3_el_punto_no_se_corre_cuando_el_mapa_cambia_de_tamano(self):
        r, _enlace = self._recorrer(TAMANO, TAMANOS[1])
        punto, encendido = r['antes']
        self.assertEqual(punto, [8.9012, -79.8013])
        self.assertTrue(encendido)
        self.assertTrue(r['cambio_el_alto'], 'la prueba sí le cambió el tamaño al mapa')
        centro, zonas_nuevas, sigue_encendido, zona = r['sostenido']
        self.assertEqual(centro, punto, 'el mapa volvió al punto que la clienta marcó')
        self.assertEqual(zonas_nuevas, 0, 'no era un punto nuevo: no se pidió otra zona')
        self.assertTrue(sigue_encendido, '«Sí, aquí es» no se apagó')
        self.assertIn('Villa Prueba II', zona)
        se_movio, zonas_nuevas = r['sin_cambio']
        self.assertTrue(se_movio, 'el mismo corrimiento, sin cambio de tamaño, sí es un punto nuevo')
        self.assertEqual(zonas_nuevas, 1)
        self.assertEqual(r['con_el_dedo'], [8.9013, -79.8014], 'con el dedo en el mapa no se le devuelve')
        centro, zonas_nuevas = r['soltado']
        self.assertEqual(centro, [8.9013, -79.8014])
        self.assertEqual(zonas_nuevas, 1, 'al soltar, ese es el punto')

    def test_4_con_el_teclado_el_campo_y_el_boton_quedan_a_la_vista(self):
        for tamano in TAMANOS[:2]:
            _ancho, alto, _telefono = tamano
            with self.subTest(tamano=tamano):
                r, _enlace = self._recorrer(TECLADO, tamano)
                visible = r['visible']
                clases, alto_pagina, ve, foco, desplazada = r['con_teclado']
                self.assertIn('teclado', clases.split())
                self.assertEqual(alto_pagina, visible, 'la página mide lo que se ve encima del teclado')
                self.assertEqual((foco, desplazada), ('o_dcasa_referencia', 0))
                self.assertTrue(ve['casa'], f'el campo donde se escribe, dentro de los {visible} px que se ven')
                self.assertTrue(ve['boton'], '«Sí, aquí es», también')
                self.assertEqual(ve['falta'], '🏠 Escriba su número de casa')
                self.assertTrue(ve['falta_vista'])
                self.assertTrue(ve['ancho'])
                self.assertFalse(ve['buscador'], 'escribiendo la casa, el buscador cede su sitio')
                escrito = r['escrito']
                self.assertTrue(escrito['boton'] and escrito['encendido'] and escrito['casa'], escrito)
                clases, alto_pagina, alto_pantalla, foco, ve = r['sin_teclado']
                self.assertNotIn('teclado', clases.split())
                self.assertEqual((alto_pagina, alto_pantalla), (alto, alto), 'sin teclado, otra vez toda la pantalla')
                self.assertNotEqual(foco, 'o_dcasa_referencia', '«Listo» en el teclado suelta el campo')
                self.assertBotonALaVista(ve, 'cerrado el teclado', encendido=True)

    def test_5_si_guardar_falla_el_respaldo_sale_sin_mover_el_boton(self):
        for tamano in (TAMANOS[0], TAMANOS[2]):
            with self.subTest(tamano=tamano):
                r, enlace = self._recorrer(FALLA, tamano)
                enlace.invalidate_recordset()
                self.assertEqual(enlace.estado, 'vigente', 'no guardó')
                self.assertIn('Mándenos su ubicación aquí arriba 👆', r['error'], 'con mapa, el respaldo va encima')
                oculto, a_la_vista, encima_del_error = r['respaldo']
                self.assertFalse(oculto)
                self.assertTrue(a_la_vista, 'el respaldo, entero en la pantalla y sin nada encima')
                self.assertTrue(encima_del_error, 'la flecha 👆 dice la verdad')
                self.assertEqual(r['boton'], [True, True, True, 'Sí, aquí es'],
                                 'el botón sigue a la vista y se puede reintentar')
                self.assertEqual(r['pegado'], [0, 0], 'el pie de la hoja sigue pegado abajo')
                self.assertTrue(r['error_vista'])

    def test_7_lo_buscado_cae_sobre_el_mapa_y_pide_moverlo(self):
        for tamano in (TAMANOS[0], TAMANOS[2]):
            with self.subTest(tamano=tamano):
                r, _enlace = self._recorrer(BUSCAR, tamano)
                crecio, a_la_vista, alto_opcion, debajo_del_buscador, sobre_el_mapa = r['lista']
                self.assertEqual(crecio, 0, 'los resultados no cambian el tamaño del mapa')
                self.assertTrue(a_la_vista, 'el primer resultado, a la vista y sin nada encima')
                self.assertGreaterEqual(alto_opcion, 48)
                self.assertTrue(debajo_del_buscador and sobre_el_mapa, r['lista'])
                buscado, quedan, foco = r['buscado']
                self.assertEqual(quedan, 0, 'elegido uno, la lista se cierra')
                self.assertNotEqual(foco, 'o_dcasa_buscar', 'y el teclado también: que se vea el mapa')
                self.assertBotonALaVista(buscado, 'lo buscado', encendido=False, telefono=tamano[2])
                self.assertEqual(buscado['falta'], '👆 Mueva el mapa hasta su puerta')
                self.assertEqual(buscado['aviso'], ['👆 Ahora mueva el mapa hasta su puerta', False],
                                 'el aviso del mapa dice lo mismo que «qué falta»: no se repite en la hoja')
                self.assertEqual(buscado['etiqueta'], 'Mueva el mapa')
                self.assertFalse(buscado['tarjeta'], 'la barriada buscada no es la puerta: sin zona ni precio todavía')
                self.assertTrue(r['llego'])
                self.assertEqual(r['movido']['falta'], '🏠 Escriba su número de casa')
                self.assertEqual(r['movido']['aviso'], ['', False])

    def test_8_el_telefono_acostado_pone_el_mapa_al_lado(self):
        ancho, alto = 844, 390
        r, _enlace = self._recorrer(A_MANO, (ancho, alto, True))
        for donde, encendido in (('sin_zona', False), ('con_zona', False), ('con_casa', True)):
            self.assertBotonALaVista(r[donde], f'acostado, {donde}', encendido=encendido, telefono=False)
        mapa_ancho, mapa_alto = r['con_zona']['mapa']
        self.assertGreaterEqual(mapa_ancho, ancho * 0.4, 'el mapa, a un lado')
        self.assertGreaterEqual(mapa_alto, alto * 0.8, 'y con todo el alto')
        self.assertTrue(r['con_casa']['casa'], 'el número de casa y el botón se ven a la vez')
        self.assertTrue(r['guardo'])

    # --- Sin mapa ---------------------------------------------------------------------------------------------------

    def test_6_sin_mapa_sirve_con_el_buscador_y_mi_ubicacion(self):
        for tamano in TAMANOS:
            ancho, alto, telefono = tamano
            with self.subTest(tamano=tamano):
                r, enlace = self._recorrer(SIN_MAPA, tamano, con_mapa=False)
                enlace.invalidate_recordset()
                guardado = (enlace.estado, self.cliente.dcasa_ubic_origen, self.cliente.dcasa_referencia)
                self.cliente.dcasa_referencia = False
                ve = r['ve']
                self.assertIn('sin-mapa', ve['clases'].split())
                self.assertFalse(r['mapa_marco'], 'sin mapa no hay marco vacío')
                self.assertNotEqual(ve['fija'][2], 'hidden', 'sin mapa la página baja con scroll, como siempre')
                self.assertTrue(ve['ancho'], 'nada se desborda de lado')
                self.assertEqual(ve['desborda'], [])
                self.assertEqual(r['orden'], [True, True, True, True],
                                 'el título, el buscador, «Mi ubicación», el número de casa y el botón')
                self.assertEqual(r['otra_casa'], '¿Es para otra casa? Búsquela arriba 👆')
                self.assertEqual(ve['gps_texto'], '2 Mi ubicación')
                self.assertGreaterEqual(ve['gps_medidas'][1], 56)
                self.assertTrue(ve['gps'] and ve['buscador'] and ve['casa'], 've')
                self.assertEqual(ve['falta'], '📍 Toque «Mi ubicación» o busque su barriada')
                self.assertFalse(ve['encendido'])
                self.assertTrue(ve['boton'], f'el botón va pegado abajo aunque la página sea más larga que la '
                                             f'pantalla ({r["alto_pagina"]} px de {alto})')
                if telefono:
                    self.assertGreaterEqual(ve['gps_medidas'][0], ancho - 34,
                                            'sin mapa, «Mi ubicación» es el botón grande')
                else:
                    self.assertLessEqual(ve['ancho_boton'], 560, 'en la computadora la columna no se estira')
                self.assertTrue(r['llego'])
                con_zona = r['con_zona']
                self.assertTrue(con_zona['precio'].startswith('Envío $'), con_zona['precio'])
                self.assertEqual(con_zona['falta'], '🏠 Escriba su número de casa')
                self.assertTrue(con_zona['boton'] and con_zona['falta_vista'],
                                'con la zona la página ya no cabe en el teléfono: el pie sigue pegado abajo')
                self.assertTrue(r['zona_antes_de_la_casa'])
                con_casa = r['con_casa']
                self.assertTrue(con_casa['boton'] and con_casa['encendido'], con_casa)
                self.assertTrue(con_casa['ancho'])
                self.assertTrue(r['guardo'])
                self.assertEqual(r['listo'][0], '¡Listo!')
                self.assertEqual(guardado, ('usado', 'gps', 'Casa 24, portón negro'))
