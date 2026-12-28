"""La capa del mapa del checkout: la opción B (2026-12-27; docs/UBICACION.md).

El mapa ya no va dentro del formulario de la dirección: «Marcar en el mapa» abre un paso a pantalla completa (un
«dialog» modal) con el buscador arriba, el mapa en todo lo que queda y una hoja abajo que dice siempre qué falta y, con
la zona, la zona, el precio del envío y «Sí, aceptar». El punto solo entra al formulario al aceptar ahí.

Aquí se mide en Chrome, en cuatro tamaños (tres teléfonos y una portátil con las barras del navegador):

* el botón de aceptar está SIEMPRE dentro de la pantalla y nada lo tapa (ni la cabecera ni la barra de «Confirmar»);
* mover el mapa a mano no deja aceptar sin zona, y «Confirmar» no da por bueno un punto que no se aceptó en la capa;
* «Volver» no pierde lo escrito ni cambia el punto que el formulario ya tenía;
* sin mapa (sin la clave de Google) la capa sirve con el buscador y «Mi ubicación»;
* Escape la cierra, el foco no se sale de ella y lo de atrás no se desplaza;
* el aviso de otro distrito y el «sin señal» viven en la hoja.

Estas pruebas reemplazan a ``test_franja.py`` (la opción A: el mapa dentro del formulario con la franja pegada debajo).
"""
import json
import os
from unittest.mock import patch

from odoo.addons.website_dcasa.tests.chrome_movil import ChromeMovilCase
from odoo.tests import new_test_user, tagged
from odoo.tools import file_open

from .common import CERCA
from .test_auditoria_2_clienta import AYUDA, CLAVE_FALSA, MAPA_FALSO, TestNavegadorAuditoria2
from .test_auditoria_clienta import LISTO, WHATSAPP_TIENDA, _preparar_tabla, _SinClaves

# (ancho, alto, ¿teléfono?). 1366 × 650 es una portátil con las barras del navegador.
TAMANOS = [(320, 640, True), (390, 664, True), (390, 844, True), (1366, 650, False)]
TELEFONO_BAJO = TAMANOS[1]

# Lo que se ve con la capa abierta. «entero»: la caja cabe en la pantalla. «encima»: nada la tapa (lo que hay en su
# centro es ella misma). «aceptar» es el botón que toca en ese momento: «Sí, aceptar» o, con el aviso de otro distrito,
# «📍 Es aquí».
VER = """
window.caja = (s) => { const e = typeof s === 'string' ? $(s) : s; const r = e && e.getBoundingClientRect();
                       return r && r.height ? r : null; };
window.entero = (s) => { const r = caja(s);
    return !!r && r.top >= -1 && r.left >= -1 && r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1; };
window.encima = (s) => { const e = typeof s === 'string' ? $(s) : s, r = caja(e);
    if (!r) return false;
    const que = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    // Un botón apagado no recibe el puntero (Bootstrap): lo que hay en su centro es la hoja donde vive.
    return !!que && (que === e || e.contains(que) || (e.disabled && que === e.parentElement)); };
window.ver = () => {
    const capa = $('.o_dcasa_ubic_capa'), si = $('.o_dcasa_ubic_si');
    const aceptar = si.classList.contains('d-none') ? $('.o_dcasa_ubic_cruce_si') : si;
    const hoja = caja('.o_dcasa_ubic_tarjeta'), rc = caja(capa);
    return { abierta: capa.open, aceptar: entero(aceptar) && encima(aceptar), encendido: !aceptar.disabled,
             alto_aceptar: Math.round(caja(aceptar).height),
             pin: entero('.o_dcasa_ubic_pin') && encima('.o_dcasa_ubic_mapa_marco'),
             hoja: entero('.o_dcasa_ubic_tarjeta'), pegada: Math.round(rc.bottom - hoja.bottom),
             medidas: [rc.top, rc.bottom, hoja.top, hoja.bottom, innerHeight].map(Math.round),
             titular: $('.o_dcasa_ubic_pregunta').textContent.trim(),
             aviso: $('.o_dcasa_ubic_aviso').textContent.trim(),
             etiqueta: $('.o_dcasa_ubic_pista').textContent.trim(), zona: $('.o_dcasa_ubic_zona').textContent.trim(),
             precio: $('.o_dcasa_ubic_precio').textContent.trim(),
             zona_visible: visible('.o_dcasa_ubic_dato_zona') && !!caja('.o_dcasa_ubic_dato_zona') };
};
window.ocultos = () => ['lat', 'lon', 'origen', 'confirmada', 'cruce_ok'].map((n) => $(`[name=dcasa_ubic_${n}]`).value);
window.conZona = () => hasta(
    () => /Villa/.test($('.o_dcasa_ubic_zona').textContent) && !$('.o_dcasa_ubic_si').disabled);
window.moverAMano = (lat = 8.9012, lon = -79.8013) => {
    const m = window.mapaFalso;
    m.disparar('dragstart');
    m.setZoom(18);
    m.arrastrar(lat - m.c.lat(), lon - m.c.lng());
};
window.resumen = () => ({ datos: visible('.o_dcasa_ubic_punto_datos'), abrir: visible('.o_dcasa_ubic_abrir'),
                          zona: $('.o_dcasa_ubic_punto_zona').textContent.trim(),
                          precio: $('.o_dcasa_ubic_punto_precio').textContent.trim(),
                          estado: $('.o_dcasa_ubic_punto_estado').textContent.trim(),
                          listo: visible('.o_dcasa_ubic_ok') });
true;
"""

# El formulario antes de abrir: sin mapa a la vista, con la instrucción y el botón grande. Y la capa recién abierta.
ABRIR = """
(async () => {
    await llenar();
    const capa = $('.o_dcasa_ubic_capa'), abrir = $('.o_dcasa_ubic_abrir');
    const s = { antes: { capa: capa.open, mapa: !!caja('.o_dcasa_ubic_mapa'), buscador: !!caja('.o_dcasa_ubic_buscar'),
                         guia: $('.o_dcasa_ubic_guia').textContent.replace(/\\s+/g, ' ').trim(),
                         alto_abrir: Math.round(caja(abrir).height), resumen: resumen(),
                         // Los dos pasos, numerados: la pastilla del 1 va antes del botón y la del 2 antes del
                         // número de casa. Al «Escribir» no hay pasos.
                         pasos: [...document.querySelectorAll('.o_dcasa_ubic_paso')].filter((e) => caja(e))
                             .map((e) => e.textContent.trim()),
                         orden_pasos: caja('.o_dcasa_ubic_guia .o_dcasa_ubic_paso').bottom <= caja(abrir).top
                             && caja(abrir).bottom <= caja('.o_dcasa_ubic_paso_casa').top
                             && caja('.o_dcasa_ubic_paso_casa').bottom <= caja('#o_dcasa_referencia').top } };
    $('#o_dcasa_modo_escrita').click();
    await esperar(100);
    s.antes.pasos_al_escribir = [...document.querySelectorAll('.o_dcasa_ubic_paso')].filter((e) => caja(e)).length;
    $('#o_dcasa_modo_mapa').click();
    await esperar(100);
    // Lo que la capa tiene que tapar: la cabecera de la tienda y la barra (o el botón) de «Confirmar».
    abrir.scrollIntoView({ block: 'center' });
    await esperar(300);
    const y0 = scrollY;
    const fijos = [...document.querySelectorAll('header#top, [name=website_sale_main_button]')]
        .map((e) => caja(e)).filter((r) => r && r.bottom > 0 && r.top < innerHeight)
        .map((r) => [r.left + r.width / 2, Math.min(innerHeight - 2, Math.max(2, r.top + r.height / 2))]);
    abrir.click();
    await esperar(400);
    const rc = caja(capa);
    s.capa = { modal: capa.matches(':modal'), rol: [capa.getAttribute('role'), capa.getAttribute('aria-modal'),
                                                    $('#' + capa.getAttribute('aria-labelledby')).textContent.trim()],
               caja: [rc.left, rc.top, rc.width, rc.height].map(Math.round), pantalla: [innerWidth, innerHeight],
               tapa: fijos.length > 0 && fijos.every(([x, y]) => capa.contains(document.elementFromPoint(x, y))),
               foco_dentro: capa.contains(document.activeElement), foco: document.activeElement.className,
               orden: [encima('.o_dcasa_capa_volver') && entero('.o_dcasa_capa_volver'),
                       encima('.o_dcasa_ubic_buscar') && entero('.o_dcasa_ubic_buscar'),
                       encima('.o_dcasa_ubic_gps') && entero('.o_dcasa_ubic_gps')],
               buscador_arriba: caja('.o_dcasa_ubic_buscar').bottom <= caja('.o_dcasa_ubic_tarjeta').top,
               tactiles: ['.o_dcasa_capa_volver', '.o_dcasa_ubic_gps', '.o_dcasa_ubic_si', '.o_dcasa_ubic_buscar']
                   .map((q) => Math.round(Math.min(caja(q).width, caja(q).height))),
               gps_nombre: $('.o_dcasa_ubic_gps').getAttribute('aria-label'),
               volver_nombre: $('.o_dcasa_capa_volver').getAttribute('aria-label') };
    s.ve = ver();
    // Al abrir, la página de atrás no salta; y queda sin desplazamiento (después se prueba con la rueda y con el dedo).
    window.y0 = y0;
    s.fondo = [Math.round(scrollY - y0), getComputedStyle(document.documentElement).overflowY];
    return s;
})()
"""

# Mover el mapa a mano: mientras no hay zona no se puede aceptar; con la zona, el pin y el botón se ven a la vez; el
# punto no entra al formulario hasta el «Sí, aceptar», que cierra la capa y deja el foco en el número de casa.
A_MANO = """
(async () => {
    await llenar();
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    const s = { gesto: window.mapaFalso.op.gestureHandling };
    moverAMano();
    await esperar(150);
    s.sin_zona = [ver(), ocultos()];
    $('.o_dcasa_ubic_si').click();           // apagado: no hace nada
    s.clic_apagado = [$('.o_dcasa_ubic_capa').open, ocultos()[3]];
    await conZona();
    s.con_zona = [ver(), ocultos(), $('[name=street]').value, $('[name=city]').value];
    $('.o_dcasa_ubic_si').click();
    await esperar(200);
    s.aceptado = { capa: $('.o_dcasa_ubic_capa').open, ocultos: ocultos(), foco: document.activeElement.name,
                   calle: $('[name=street]').value, ciudad: $('[name=city]').value, resumen: resumen(),
                   fondo_libre: !document.documentElement.classList.contains('o_dcasa_con_capa') };
    return s;
})()
"""

# «Volver» sin aceptar: no pierde lo escrito, no deja punto, y «Confirmar» no lo da por bueno. Después, con un punto ya
# aceptado: «Cambiar», mover a otra barriada y «Volver» deja el punto de antes (en los campos y en el resumen).
VOLVER = """
(async () => {
    await llenar();
    poner('dcasa_referencia', 'Casa 24, portón negro'); poner('dcasa_recibe', 'Carmen');
    const escrito = () => ['name', 'email', 'phone', 'dcasa_referencia', 'dcasa_recibe']
        .map((n) => $(`form.address_autoformat [name=${n}]`).value);
    const s = { antes: escrito() };
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    moverAMano();
    await conZona();
    $('.o_dcasa_capa_volver').click();
    await esperar(200);
    s.volvio = { capa: $('.o_dcasa_ubic_capa').open, escrito: escrito(), ocultos: ocultos(), resumen: resumen(),
                 foco: document.activeElement.className, calle: $('[name=street]').value };
    confirmarOdoo();
    await esperar(200);
    s.confirmar = [ocultos()[3], $('.o_dcasa_ubic_falta_punto').textContent, document.activeElement.className];
    // Ahora sí lo acepta.
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    s.reabre = ver();
    $('.o_dcasa_ubic_si').click();
    await esperar(200);
    s.aceptado = [ocultos(), resumen()];
    // «Cambiar», a otra barriada, y «Volver»: el punto del formulario es el de antes.
    $('.o_dcasa_ubic_cambiar_punto').click();
    await esperar(300);
    moverAMano(8.9314, -79.8314);
    await hasta(() => /Nueva/.test($('.o_dcasa_ubic_zona').textContent) && !$('.o_dcasa_ubic_si').disabled);
    s.otra = [ver().zona, ocultos()];
    $('.o_dcasa_capa_volver').click();
    await esperar(150);
    s.al_volver = [ocultos(), resumen(), document.activeElement.className];
    await conZona();
    await esperar(150);
    s.despues = [ocultos(), resumen(), window.mapaFalso.c.lat(), escrito()];
    return s;
})()
"""

# El gesto de «atrás» del teléfono (Safari, Instagram y Facebook no disparan «cancel»): cierra la capa, no sale del
# checkout. Y al cerrar con un botón no queda un paso de más en el historial.
ATRAS = """
(async () => {
    await llenar();
    poner('dcasa_referencia', 'Casa 24, portón negro');
    const paso = () => !!(history.state && history.state.dcasaCapaDelMapa);
    const como = () => ({ capa: $('.o_dcasa_ubic_capa').open, paso: paso(), ruta: location.pathname,
                          casa: $('[name=dcasa_referencia]').value, confirmada: ocultos()[3],
                          foco: document.activeElement.className });
    const s = { ruta: location.pathname, largo: history.length };
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    s.abre = [paso(), history.length];
    moverAMano();
    await conZona();
    history.back();
    await hasta(() => !$('.o_dcasa_ubic_capa').open);
    s.atras = como();
    // Otra vez, y ahora con «Volver»: el paso se gasta solo.
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    $('.o_dcasa_capa_volver').click();
    await esperar(300);
    s.volver = como();
    // Y al aceptar, sin número de casa: el foco va ahí y gastar el paso no mueve la página a otro lado.
    poner('dcasa_referencia', '');
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    moverAMano();
    await conZona();
    $('.o_dcasa_ubic_si').click();
    await esperar(300);
    s.casa_a_la_vista = [document.activeElement.name, entero('#o_dcasa_referencia')];
    poner('dcasa_referencia', 'Casa 24, portón negro');
    s.acepta = como();
    s.largo_al_final = history.length;
    s.desplazar = history.scrollRestoration;
    return s;
})()
"""

# Sin mapa (sin la clave de Google): el buscador y «Mi ubicación», y la hoja más alta (aviso de «aproximado» + zona +
# precio + botón) entera en la pantalla.
SIN_MAPA = """
(async () => {
    await llenar();
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    const gps_boton = $('.o_dcasa_ubic_gps');
    const s = { abierta: ver(), mapa: !!caja('.o_dcasa_ubic_mapa_marco'),
                boton_gps: [entero(gps_boton) && encima(gps_boton), Math.round(caja(gps_boton).height),
                      !!caja('.o_dcasa_ubic_gps_texto'), gps_boton.textContent.trim()] };
    // Sin permiso de ubicación: el aviso manda al buscador, que está ARRIBA de la hoja.
    sinPermiso();
    gps_boton.click();
    await esperar(200);
    s.sin_permiso = [$('.o_dcasa_ubic_aviso').textContent, $('.o_dcasa_ubic_permiso').textContent, ver().aceptar];
    // Buscar la barriada: la lista se despliega sin sacar la hoja de la pantalla.
    const buscar = $('.o_dcasa_ubic_buscar');
    buscar.focus();
    buscar.value = 'Villa';
    buscar.dispatchEvent(new Event('input', { bubbles: true }));
    await hasta(() => !!$('.o_dcasa_ubic_opcion'));
    s.lista = [entero('.o_dcasa_ubic_opcion') && encima('.o_dcasa_ubic_opcion'), ver().aceptar,
               Math.round(caja('.o_dcasa_ubic_opcion').height)];
    $('.o_dcasa_ubic_opcion').click();
    await conZona();
    s.aproximado = ver();
    s.lista_cerrada = !$('.o_dcasa_ubic_opcion');
    $('.o_dcasa_ubic_si').click();
    await esperar(200);
    s.aceptado = [$('.o_dcasa_ubic_capa').open, ocultos().slice(2, 4), resumen()];
    // Y con «Mi ubicación» de un teléfono con buen GPS.
    $('.o_dcasa_ubic_cambiar_punto').click();
    await esperar(300);
    gps(10);
    $('.o_dcasa_ubic_gps').click();
    await conZona();
    s.gps = ver();
    $('.o_dcasa_ubic_si').click();
    await esperar(200);
    s.gps_aceptado = [$('.o_dcasa_ubic_capa').open, ocultos().slice(2, 4)];
    return s;
})()
"""

# El regalo: escribió San Miguelito y el punto está en La Chorrera. El aviso y sus dos botones viven en la hoja.
OTRO_DISTRITO = """
(async () => {
    await llenar();
    poner('street', 'San Ensayito, calle 8'); poner('city', 'San Miguelito');
    poner('dcasa_referencia', 'Casa 8');
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    moverAMano();
    await hasta(() => /San Miguelito/.test($('.o_dcasa_ubic_cruce').textContent)
                      && !$('.o_dcasa_ubic_cruce_si').disabled);
    const s = { ve: ver(), cruce: $('.o_dcasa_ubic_cruce').textContent,
                botones: [visible('.o_dcasa_ubic_si'), entero('.o_dcasa_ubic_cruce_si'),
                          entero('.o_dcasa_ubic_cruce_no'),
                          Math.round(caja('.o_dcasa_ubic_cruce_no').height)],
                // Los dos en UNA fila (también a 320 px), sin que el texto se corte, y el mapa que queda a la vista.
                fila: ['.o_dcasa_ubic_cruce_si', '.o_dcasa_ubic_cruce_no'].map((q) => {
                    const e = $(q), r = caja(e);
                    return [Math.round(r.top), Math.round(r.left), Math.round(r.right), e.scrollWidth <= e.clientWidth];
                }),
                alto_mapa: Math.round(caja('.o_dcasa_ubic_mapa_marco').height) };
    $('.o_dcasa_ubic_cruce_no').click();
    s.otra_casa = [document.activeElement.className, $('.o_dcasa_ubic_aviso').textContent, $('.o_dcasa_ubic_capa').open,
                   ocultos()[3]];
    $('.o_dcasa_ubic_cruce_si').click();
    await esperar(200);
    s.es_aqui = [$('.o_dcasa_ubic_capa').open, ocultos().slice(3), resumen(), $('[name=street]').value];
    // De vuelta en el formulario: cada botón dice qué cambia.
    const cambiar = $('.o_dcasa_ubic_cambiar_punto');
    s.cambiar = [cambiar.textContent.trim(), cambiar.scrollWidth <= cambiar.clientWidth,
                 Math.round(caja(cambiar).height), caja(cambiar).right <= caja('.o_dcasa_ubic_punto_datos').right];
    s.corregir = $('.o_dcasa_ubic_corregir').textContent.trim();
    return s;
})()
"""

# Sin señal al pedir la zona: «📶 Sin señal. Toque para reintentar» en la hoja, a la vista; un toque la vuelve a pedir.
SIN_SENAL = """
(async () => {
    await llenar();
    window.cortar = true;
    const abrir = XMLHttpRequest.prototype.open, enviar = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, url) { this.url_ = String(url); return abrir.apply(this, arguments); };
    XMLHttpRequest.prototype.send = function () {
        if (window.cortar && this.url_.includes('/tienda/ubicacion/zona')) {
            setTimeout(() => this.dispatchEvent(new ProgressEvent('error')), 20);
            return;
        }
        return enviar.apply(this, arguments);
    };
    $('.o_dcasa_ubic_abrir').click();
    await esperar(300);
    moverAMano();
    await hasta(() => visible('.o_dcasa_ubic_reintentar'));
    const r = $('.o_dcasa_ubic_reintentar');
    const s = { sin_senal: [r.textContent.trim(), entero(r) && encima(r), Math.round(caja(r).height), ver()] };
    window.cortar = false;
    r.click();
    await conZona();
    s.volvio = [ver(), visible('.o_dcasa_ubic_reintentar')];
    return s;
})()
"""

# El punto que el formulario ya traía (el de la ficha): se ve en el resumen con su zona y su precio, y «Confirmar» lo
# acepta sin pasar por la capa. Moverlo en la capa y «Volver» no lo cambia.
YA_TRAIA = """
(async () => {
    await hasta(() => visible('.o_dcasa_ubic_punto_datos'), 8000);
    const s = { al_abrir: [resumen(), ocultos()[3], $('.o_dcasa_ubic_capa').open] };
    $('.o_dcasa_ubic_cambiar_punto').click();
    await esperar(300);
    s.en_la_capa = ver();
    moverAMano(8.9314, -79.8314);
    await hasta(() => /Nueva/.test($('.o_dcasa_ubic_zona').textContent) && !$('.o_dcasa_ubic_si').disabled);
    $('.o_dcasa_capa_volver').click();
    await conZona();
    await esperar(150);
    s.al_volver = [resumen(), ocultos()[3]];
    confirmarOdoo();
    s.confirmar = ocultos();
    return s;
})()
"""

# Para la prueba de «sin señal» con el punto de la ficha: la zona se corta desde antes de que cargue la página.
CORTAR_LA_ZONA = """
(() => {
    window.cortar = true;
    const abrir = XMLHttpRequest.prototype.open, enviar = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, url) { this.url_ = String(url); return abrir.apply(this, arguments); };
    XMLHttpRequest.prototype.send = function () {
        if (window.cortar && this.url_.includes('/tienda/ubicacion/zona')) {
            setTimeout(() => this.dispatchEvent(new ProgressEvent('error')), 20);
            return;
        }
        return enviar.apply(this, arguments);
    };
})();
"""

SIN_SENAL_AL_CARGAR = """
(async () => {
    await hasta(() => /Sin señal/.test($('.o_dcasa_ubic_punto_estado').textContent), 8000);
    const s = { sin_senal: [resumen(), ocultos()[3]] };
    window.cortar = false;
    confirmarOdoo();
    s.confirmar = [ocultos()[3], $('.o_dcasa_ubic_falta_punto').textContent];
    return s;
})()
"""

TECLA = {'Escape': 27, 'Tab': 9}


@tagged('post_install', '-at_install')
class TestCapaDelMapa(_SinClaves, ChromeMovilCase):

    abrir_checkout = TestNavegadorAuditoria2.abrir_checkout

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _preparar_tabla(cls.env, 'ger_capa_nav')
        cls.producto = cls.env['product.product'].create({
            'name': 'Caja de la capa', 'list_price': 20, 'type': 'consu', 'sale_ok': True, 'is_published': True})
        cls.env['website'].search([]).write({'dcasa_whatsapp_number': WHATSAPP_TIENDA})
        cls.carrito = json.dumps({'product_template_id': cls.producto.product_tmpl_id.id,
                                  'product_id': cls.producto.id, 'quantity': 1})
        cls.usuario = new_test_user(cls.env, login='capa_cliente', name='Carla Capa', groups='base.group_portal',
                                    email='carla.capa@example.com')
        cls.usuario.partner_id.write({'phone': '+507 6123-4522', 'street': 'Villa Prueba II', 'city': 'La Chorrera',
                                      'country_id': cls.env.ref('base.pa').id})
        cls.usuario.partner_id._dcasa_poner_ubicacion(*CERCA, 'gps', precision=9, confirmada=True, referencia='Casa 1')
        cls.partner_id = cls.usuario.partner_id.id

    def _tamano(self, browser, tamano):
        ancho, alto, telefono = tamano
        browser._websocket_request('Emulation.setDeviceMetricsOverride', params={
            'width': ancho, 'height': alto, 'deviceScaleFactor': 2 if telefono else 1, 'mobile': telefono})
        browser._websocket_request('Emulation.setTouchEmulationEnabled', params={'enabled': telefono})

    def _gesto(self, browser, tamano, x):
        """La rueda del ratón o, en el teléfono, un dedo que arrastra hacia arriba (lo que baja la página)."""
        _ancho, alto, telefono = tamano
        if not telefono:
            browser._websocket_request('Input.dispatchMouseEvent', params={
                'type': 'mouseWheel', 'x': x, 'y': alto // 2, 'deltaX': 0, 'deltaY': 320})
            return
        y = int(alto * 0.7)
        browser._websocket_request('Input.dispatchTouchEvent', params={
            'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
        for paso in range(1, 9):
            browser._websocket_request('Input.dispatchTouchEvent', params={
                'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y - 30 * paso}]})
        browser._websocket_request('Input.dispatchTouchEvent', params={'type': 'touchEnd', 'touchPoints': []})

    def _desplazar(self, browser, tamano):
        """Con la capa abierta, la rueda o el dedo no mueven la página de atrás; con la capa cerrada, el mismo gesto sí
        (si no, lo primero no probaría nada). Devuelve cuánto se movió en cada caso."""
        ancho = tamano[0]
        medir = 'esperar(500).then(() => Math.round(scrollY - window.y0))'
        self._gesto(browser, tamano, 8)             # sobre el fondo oscuro (en el teléfono, sobre la capa)
        self._gesto(browser, tamano, ancho // 2)    # sobre el diálogo
        movido = self._evaluar(browser, medir)
        self._evaluar(browser, "volverDelMapa().then(() => { window.y0 = scrollY; return true; })")
        self._gesto(browser, tamano, 8)
        return movido, self._evaluar(browser, medir)

    def _recorrer(self, camino, tamano, con_mapa=True, despues=None):
        """Abre el checkout en ese tamaño, con el mapa de mentira (o sin mapa: sin la clave de Google), y corre el
        camino. Devuelve lo que midió (y lo que devuelva ``despues(browser)``, si se pasa)."""
        clave = {'GOOGLE_MAPS_CLAVE_NAVEGADOR': CLAVE_FALSA} if con_mapa else {}
        with patch.dict(os.environ, clave), self._chrome_movil(tamano[0]) as browser:
            self._tamano(browser, tamano)
            self.abrir_checkout(browser, mapa_falso=con_mapa)
            self.assertTrue(self._evaluar(browser, VER))
            r = self._evaluar(browser, camino)
            return (r, despues(browser)) if despues else r

    def _tecla(self, browser, tecla):
        for tipo in ('rawKeyDown', 'keyUp'):
            browser._websocket_request('Input.dispatchKeyEvent', params={
                'type': tipo, 'key': tecla, 'code': tecla, 'windowsVirtualKeyCode': TECLA[tecla]})

    def assertAceptarALaVista(self, ve, donde, encendido=True):
        self.assertTrue(ve['abierta'], f'{donde}: la capa, abierta')
        self.assertTrue(ve['aceptar'], f'{donde}: el botón de aceptar, entero dentro de la pantalla y sin nada encima '
                                       f'{ve["medidas"]}')
        self.assertTrue(ve['hoja'], f'{donde}: la hoja entera cabe en la pantalla {ve["medidas"]}')
        self.assertLessEqual(abs(ve['pegada']), 1, f'{donde}: la hoja va pegada al borde de abajo de la capa')
        self.assertGreaterEqual(ve['alto_aceptar'], 48, f'{donde}: el botón, de 48 px o más')
        self.assertEqual(ve['encendido'], encendido, f'{donde}: ¿encendido?')

    # --- La capa ---------------------------------------------------------------------------------------------------

    def test_1_el_formulario_no_trae_el_mapa_y_la_capa_lo_tapa_todo(self):
        for tamano in TAMANOS:
            with self.subTest(tamano=tamano):
                r, (movido, cerrada) = self._recorrer(ABRIR, tamano,
                                                      despues=lambda b, t=tamano: self._desplazar(b, t))
                donde = f'{tamano[0]}×{tamano[1]}'
                antes, capa = r['antes'], r['capa']
                self.assertEqual((antes['capa'], antes['mapa'], antes['buscador']), (False, False, False),
                                 f'{donde}: en el formulario no hay mapa ni buscador')
                self.assertEqual(antes['guia'], 'Paso 1 de 2 Toque «Marcar en el mapa»: su calle y su ciudad se llenan '
                                                'solas.')
                self.assertEqual(antes['pasos'], ['Paso 1 de 2', 'Paso 2 de 2'],
                                 f'{donde}: marcar el punto se lee como el primer paso, no como una opción')
                self.assertTrue(antes['orden_pasos'],
                                f'{donde}: paso 1, el botón, paso 2 y el número de casa, en orden')
                self.assertEqual(antes['pasos_al_escribir'], 0, f'{donde}: al «Escribir» no hay pasos')
                self.assertGreaterEqual(antes['alto_abrir'], 56, '«Marcar en el mapa», un botón grande')
                self.assertEqual((antes['resumen']['datos'], antes['resumen']['abrir']), (False, True))
                self.assertTrue(capa['modal'], f'{donde}: es un diálogo modal (lo de atrás no se puede tocar)')
                self.assertEqual(capa['rol'], ['dialog', 'true', 'Marque su casa'])
                ancho, alto = capa['pantalla']
                if tamano[2]:
                    self.assertEqual(capa['caja'], [0, 0, ancho, alto], f'{donde}: en el teléfono, toda la pantalla')
                else:
                    x, y, w, h = capa['caja']
                    self.assertTrue(x >= 0 and y >= 0 and x + w <= ancho and y + h <= alto, f'{donde}: {capa["caja"]}')
                    self.assertLessEqual(abs((ancho - w) / 2 - x), 1, f'{donde}: en la computadora, centrada')
                    self.assertGreaterEqual(w, 900, f'{donde}: y grande')
                self.assertTrue(capa['tapa'], f'{donde}: la cabecera de la tienda y «Confirmar» quedan debajo')
                self.assertTrue(capa['foco_dentro'], f'{donde}: el foco entra a la capa ({capa["foco"]})')
                self.assertIn('o_dcasa_capa_titulo', capa['foco'], 'al título, no al buscador (abriría el teclado)')
                self.assertEqual(capa['orden'], [True, True, True], f'{donde}: volver, buscador y «Mi ubicación»')
                self.assertTrue(capa['buscador_arriba'])
                self.assertGreaterEqual(min(capa['tactiles']), 44,
                                        f'{donde}: táctiles de 44 px o más {capa["tactiles"]}')
                self.assertEqual((capa['gps_nombre'], capa['volver_nombre']),
                                 ('Mi ubicación', 'Volver sin cambiar el punto'), 'los botones redondos tienen nombre')
                ve = r['ve']
                self.assertAceptarALaVista(ve, f'{donde}, recién abierta', encendido=False)
                self.assertTrue(ve['pin'], f'{donde}: el pin, a la vista')
                self.assertEqual((ve['titular'], ve['aviso']),
                                 ('¿Dónde le entregamos?', '📍 Toque «Mi ubicación» o busque su barriada'),
                                 'apagada, la hoja dice por dónde empezar')
                self.assertEqual(ve['etiqueta'], 'Mueva el mapa')
                self.assertFalse(ve['zona_visible'], 'sin punto no hay zona ni precio que mostrar')
                self.assertEqual(r['fondo'], [0, 'hidden'], f'{donde}: al abrir, la página de atrás no salta')
                self.assertEqual(movido, 0, f'{donde}: con la rueda o el dedo, lo de atrás no se desplaza')
                self.assertNotEqual(cerrada, 0, f'{donde}: con la capa cerrada el mismo gesto sí mueve la página')

    def test_2_mover_a_mano_no_deja_aceptar_sin_zona_y_el_boton_siempre_se_ve(self):
        for tamano in TAMANOS:
            with self.subTest(tamano=tamano):
                r = self._recorrer(A_MANO, tamano)
                donde = f'a mano a {tamano[0]}×{tamano[1]}'
                self.assertEqual(r['gesto'], 'greedy', 'en la capa el mapa se mueve con UN dedo (la página no baja)')
                ve, ocultos = r['sin_zona']
                self.assertAceptarALaVista(ve, f'{donde}, viendo la zona', encendido=False)
                self.assertEqual(ve['etiqueta'], 'Viendo su zona…', 'sobre el pin, lo que el sistema está leyendo')
                self.assertEqual(ocultos, ['', '', '', '', ''], 'un punto movido a mano no entra solo al formulario')
                self.assertEqual(r['clic_apagado'], [True, ''], 'apagado no acepta')
                ve, ocultos, calle, ciudad = r['con_zona']
                self.assertAceptarALaVista(ve, f'{donde}, con la zona')
                self.assertTrue(ve['pin'], f'{donde}: el pin y el botón se ven a la vez')
                self.assertEqual(ve['titular'], '¿Esta es su dirección?')
                self.assertIn('Villa Prueba II', ve['zona'])
                self.assertTrue(ve['precio'].startswith('Envío $'), ve['precio'])
                self.assertEqual(ve['etiqueta'], 'Villa Prueba II', 'la etiqueta del pin dice la barriada')
                self.assertEqual((ocultos, calle, ciudad), (['', '', '', '', ''], '', ''),
                                 'hasta el «sí», el punto es un borrador: ni campos ocultos ni calle ni ciudad')
                hecho = r['aceptado']
                self.assertFalse(hecho['capa'], 'al aceptar, la capa se cierra')
                self.assertEqual(hecho['ocultos'], ['8.9012', '-79.8013', 'pin', '1', ''])
                self.assertEqual(hecho['foco'], 'dcasa_referencia', 'el foco, a lo que falta: el número de casa')
                self.assertIn('Villa Prueba II', hecho['calle'])
                self.assertEqual(hecho['ciudad'], 'La Chorrera')
                resumen = hecho['resumen']
                self.assertEqual((resumen['datos'], resumen['abrir'], resumen['listo']), (True, False, True))
                self.assertIn('Villa Prueba II', resumen['zona'])
                self.assertTrue(resumen['precio'].startswith('Envío $'))
                self.assertTrue(hecho['fondo_libre'], 'la página se vuelve a desplazar')

    def test_3_volver_no_pierde_lo_escrito_ni_acepta_el_punto(self):
        r = self._recorrer(VOLVER, TELEFONO_BAJO)
        volvio = r['volvio']
        self.assertFalse(volvio['capa'])
        self.assertEqual(volvio['escrito'], r['antes'], '«Volver» no pierde lo escrito en el formulario')
        self.assertEqual(r['antes'][3:], ['Casa 24, portón negro', 'Carmen'])
        self.assertEqual(volvio['ocultos'], ['', '', '', '', ''], 'sin el «sí», el punto no entra')
        self.assertEqual((volvio['resumen']['datos'], volvio['resumen']['abrir'], volvio['calle']), (False, True, ''))
        self.assertIn('o_dcasa_ubic_abrir', volvio['foco'], 'el foco vuelve al botón que abrió la capa')
        confirmada, falta, foco = r['confirmar']
        self.assertEqual((confirmada, falta), ('', '📍 Falta su punto: toque «Marcar en el mapa»'),
                         '«Confirmar» ya no da por bueno un punto movido a mano')
        self.assertIn('o_dcasa_ubic_abrir', foco)
        self.assertAceptarALaVista(r['reabre'], 'al abrir otra vez, el borrador sigue ahí')
        ocultos, resumen = r['aceptado']
        self.assertEqual(ocultos[:4], ['8.9012', '-79.8013', 'pin', '1'])
        self.assertTrue(resumen['datos'] and resumen['listo'])
        zona, ocultos = r['otra']
        self.assertIn('Nueva Ficción', zona)
        self.assertEqual(ocultos[:4], ['8.9012', '-79.8013', 'pin', '1'], 'mover el borrador no toca lo aceptado')
        ocultos, resumen, foco = r['al_volver']
        self.assertEqual(ocultos[:4], ['8.9012', '-79.8013', 'pin', '1'])
        self.assertTrue(resumen['datos'], 'el resumen no salta mientras se mira otra vez la zona')
        self.assertIn('Villa Prueba II', resumen['zona'])
        self.assertIn('o_dcasa_ubic_cambiar_punto', foco)
        ocultos, resumen, lat, escrito = r['despues']
        self.assertEqual(ocultos[:4], ['8.9012', '-79.8013', 'pin', '1'])
        self.assertTrue(resumen['datos'] and resumen['listo'])
        self.assertIn('Villa Prueba II', resumen['zona'], 'el resumen sigue siendo el del punto aceptado')
        self.assertAlmostEqual(lat, 8.9012, places=6, msg='y el mapa volvió a ese punto')
        self.assertEqual(escrito, r['antes'])

    def test_3b_el_atras_del_telefono_cierra_la_capa_y_no_sale_del_checkout(self):
        r = self._recorrer(ATRAS, TELEFONO_BAJO)
        self.assertEqual(r['abre'], [True, r['largo'] + 1], 'abrir la capa agrega un solo paso')
        for como in ('atras', 'volver', 'acepta'):
            with self.subTest(como=como):
                self.assertEqual((r[como]['capa'], r[como]['paso']), (False, False), 'cerrada y sin pasos de más')
                self.assertEqual((r[como]['ruta'], r[como]['casa']), (r['ruta'], 'Casa 24, portón negro'),
                                 'sigue en la dirección, con lo escrito')
        self.assertEqual(r['atras']['confirmada'], '', '«atrás» no acepta el punto')
        self.assertIn('o_dcasa_ubic_abrir', r['atras']['foco'], 'y el foco vuelve al botón que abrió la capa')
        self.assertEqual(r['acepta']['confirmada'], '1', '«Sí, aceptar» sigue aceptando')
        self.assertEqual(r['casa_a_la_vista'], ['dcasa_referencia', True],
                         'al aceptar, el número de casa queda a la vista')
        self.assertEqual(r['desplazar'], 'auto', 'el desplazamiento del navegador queda como estaba')
        self.assertEqual(r['largo_al_final'], r['largo'] + 1, 'abrir varias veces no llena el historial')

    def test_4_escape_cierra_y_el_foco_no_se_sale(self):
        def teclas(browser):
            self._evaluar(browser, "llenar().then(() => { $('.o_dcasa_ubic_abrir').focus(); "
                                   "$('.o_dcasa_ubic_abrir').click(); return esperar(300); })")
            dentro = []
            for _i in range(9):
                self._tecla(browser, 'Tab')
                dentro.append(self._evaluar(
                    browser,
                    "$('.o_dcasa_ubic_capa').contains(document.activeElement) && document.activeElement.className"))
            # Con la lista de resultados abierta, el primer Escape cierra la lista; el segundo, la capa.
            self._evaluar(browser, """(async () => {
                const b = $('.o_dcasa_ubic_buscar'); b.focus(); b.value = 'Villa';
                b.dispatchEvent(new Event('input', { bubbles: true }));
                return hasta(() => !!$('.o_dcasa_ubic_opcion'));
            })()""")
            self._tecla(browser, 'Escape')
            lista = self._evaluar(browser, "esperar(150).then(() => [!!$('.o_dcasa_ubic_opcion'), "
                                           "$('.o_dcasa_ubic_capa').open])")
            self._tecla(browser, 'Escape')
            cerrada = self._evaluar(browser, "esperar(200).then(() => [$('.o_dcasa_ubic_capa').open, "
                                             "document.activeElement.className, ocultos()[3], "
                                             "document.documentElement.classList.contains('o_dcasa_con_capa')])")
            return dentro, lista, cerrada

        for tamano in (TELEFONO_BAJO, TAMANOS[3]):
            with self.subTest(tamano=tamano):
                _r, (dentro, lista, cerrada) = self._recorrer('true', tamano, despues=teclas)
                self.assertTrue(all(dentro), f'con Tab el foco no se sale de la capa: {dentro}')
                self.assertGreaterEqual(len(set(dentro)), 3, f'y recorre sus controles: {dentro}')
                self.assertEqual(lista, [False, True], 'el primer Escape cierra la lista de resultados')
                abierta, foco, confirmada, fondo = cerrada
                self.assertFalse(abierta, 'Escape cierra la capa')
                self.assertIn('o_dcasa_ubic_abrir', foco, 'y el foco vuelve al botón que la abrió')
                self.assertEqual((confirmada, fondo), ('', False), 'sin aceptar nada')

    def test_5_sin_mapa_sirve_con_el_buscador_y_mi_ubicacion(self):
        for tamano in (TAMANOS[0], TELEFONO_BAJO, TAMANOS[3]):
            with self.subTest(tamano=tamano):
                r = self._recorrer(SIN_MAPA, tamano, con_mapa=False)
                donde = f'sin mapa a {tamano[0]}×{tamano[1]}'
                self.assertAceptarALaVista(r['abierta'], donde, encendido=False)
                self.assertFalse(r['mapa'], 'sin la clave de Google no hay marco del mapa')
                a_la_vista, alto, con_texto, texto = r['boton_gps']
                self.assertTrue(a_la_vista, f'{donde}: «Mi ubicación» a la vista')
                self.assertGreaterEqual(alto, 56)
                self.assertTrue(con_texto, 'sin mapa, «Mi ubicación» es un botón grande con su texto')
                self.assertEqual(texto, 'Mi ubicación')
                aviso, permiso, aceptar = r['sin_permiso']
                self.assertEqual(aviso, '🔒 Sin permiso de ubicación: busque su barriada aquí arriba 👆',
                                 'el buscador está arriba de la hoja: la flecha apunta arriba')
                self.assertIn('permita la ubicación', permiso)
                self.assertTrue(aceptar, f'{donde}: con el aviso de permiso, el botón sigue en la pantalla')
                opcion, aceptar, alto = r['lista']
                self.assertTrue(opcion, f'{donde}: el primer resultado, a la vista')
                self.assertGreaterEqual(alto, 48)
                ve = r['aproximado']
                self.assertAceptarALaVista(ve, f'{donde}, la hoja más alta')
                self.assertTrue(ve['aviso'].startswith('📍 Es aproximado'), ve['aviso'])
                self.assertIn('Villa', ve['zona'])
                self.assertTrue(ve['precio'].startswith('Envío $'))
                self.assertTrue(r['lista_cerrada'], 'al elegir, la lista se quita')
                abierta, ocultos, resumen = r['aceptado']
                self.assertEqual((abierta, ocultos), (False, ['busqueda', '1']), 'sin mapa la barriada vale')
                self.assertTrue(resumen['datos'])
                self.assertAceptarALaVista(r['gps'], f'{donde}, con «Mi ubicación»')
                self.assertEqual(r['gps_aceptado'], [False, ['gps', '1']])

    def test_6_el_aviso_de_otro_distrito_vive_en_la_hoja(self):
        for tamano in TAMANOS:
            with self.subTest(tamano=tamano):
                r = self._recorrer(OTRO_DISTRITO, tamano)
                donde = f'otro distrito a {tamano[0]}×{tamano[1]}'
                self.assertAceptarALaVista(r['ve'], donde)
                self.assertIn('escribió San Miguelito', r['cruce'])
                si, es_aqui, otra_casa, alto = r['botones']
                self.assertFalse(si, '«📍 Es aquí» / «🏠 Es otra casa» en lugar de «Sí, aceptar»')
                self.assertTrue(es_aqui and otra_casa, f'{donde}: los dos botones, enteros en la pantalla')
                self.assertGreaterEqual(alto, 48)
                (arriba_si, _izq, derecha_si, cabe_si), (arriba_no, izquierda_no, _der, cabe_no) = r['fila']
                self.assertEqual(arriba_si, arriba_no, f'{donde}: los dos botones en UNA fila {r["fila"]}')
                self.assertLessEqual(derecha_si, izquierda_no, f'{donde}: uno al lado del otro, sin montarse')
                self.assertTrue(cabe_si and cabe_no, f'{donde}: el texto de los dos botones cabe entero {r["fila"]}')
                if tamano[:2] == (320, 640):
                    # Con los botones uno debajo del otro quedaban 188 px de mapa; en una fila, 58 más.
                    self.assertGreaterEqual(r['alto_mapa'], 240, f'{donde}: el mapa no queda en una tira')
                foco, aviso, abierta, confirmada = r['otra_casa']
                self.assertIn('o_dcasa_ubic_buscar', foco, '«Es otra casa» lleva al buscador')
                self.assertEqual(aviso, '🔍 Busque la barriada de esa casa 👆 (o vuelva y toque «Escribir»)')
                self.assertEqual((abierta, confirmada), (True, ''))
                abierta, ocultos, resumen, calle = r['es_aqui']
                self.assertFalse(abierta)
                self.assertEqual(ocultos, ['1', '1'], 'solo «📍 Es aquí» manda el sí del cruce')
                self.assertTrue(resumen['datos'] and resumen['listo'])
                self.assertEqual(calle, 'San Ensayito, calle 8', 'lo escrito manda')
                texto, cabe, alto_cambiar, dentro = r['cambiar']
                self.assertEqual(texto, 'Cambiar punto', 'el botón de la tarjeta dice qué cambia: el punto del mapa')
                self.assertTrue(cabe and dentro, f'{donde}: «Cambiar punto» cabe entero en la tarjeta')
                self.assertGreaterEqual(alto_cambiar, 48)
                self.assertEqual(r['corregir'], 'Corregir calle', 'y el del renglón de la dirección, la calle')

    def test_7_sin_senal_se_reintenta_en_la_hoja(self):
        r = self._recorrer(SIN_SENAL, TAMANOS[0])
        texto, a_la_vista, alto, ve = r['sin_senal']
        self.assertEqual(texto, '📶 Sin señal. Toque para reintentar')
        self.assertTrue(a_la_vista, 'el botón de reintentar, entero y a la vista')
        self.assertGreaterEqual(alto, 48)
        self.assertAceptarALaVista(ve, 'sin señal', encendido=False)
        self.assertFalse(ve['zona_visible'], 'sin señal no es que el punto no sirva: no hay zona que mostrar')
        ve, reintentar = r['volvio']
        self.assertAceptarALaVista(ve, 'al volver la señal')
        self.assertFalse(reintentar)

    def _abrir_la_direccion_de_la_clienta(self, browser, antes_de_cargar=''):
        """La dirección de entrega de una clienta con cuenta, que ya tiene su punto en la ficha."""
        self._tamano(browser, TELEFONO_BAJO)
        self.authenticate('capa_cliente', 'capa_cliente', browser=browser)
        browser._websocket_request('Page.addScriptToEvaluateOnNewDocument',
                                   params={'source': MAPA_FALSO + antes_de_cargar})
        browser.navigate_to(self.base_url() + '/shop/cart', wait_stop=True)
        self.assertTrue(browser._wait_ready())
        self._evaluar(browser, LISTO)
        self._evaluar(browser, f"""fetch('/shop/cart/add', {{method: 'POST', headers: {{'Content-Type':
            'application/json'}}, body: JSON.stringify({{jsonrpc: '2.0', method: 'call', params: {self.carrito}}})}})
            .then((r) => r.status)""")
        browser.navigate_to(f'{self.base_url()}/shop/address?partner_id={self.partner_id}&address_type=delivery',
                            wait_stop=True)
        self.assertTrue(browser._wait_ready())
        self.assertEqual(self._evaluar(browser, LISTO), 'true')
        self.assertTrue(self._evaluar(browser, AYUDA))
        self.assertTrue(self._evaluar(browser, VER))

    def test_8_el_punto_que_ya_traia_se_ve_en_el_formulario_y_confirmar_lo_acepta(self):
        with patch.dict(os.environ, {'GOOGLE_MAPS_CLAVE_NAVEGADOR': CLAVE_FALSA}), \
                self._chrome_movil(TELEFONO_BAJO[0]) as browser:
            self._abrir_la_direccion_de_la_clienta(browser)
            r = self._evaluar(browser, YA_TRAIA)
            avanzo = browser._wait_ready("location.pathname === '/shop/checkout'", timeout=15)
        resumen, confirmada, abierta = r['al_abrir']
        self.assertTrue(resumen['datos'], 'el punto de la ficha se ve en el formulario, sin abrir el mapa')
        self.assertIn('Villa Prueba II', resumen['zona'])
        self.assertTrue(resumen['precio'].startswith('Envío $'), 'con su precio a la vista')
        self.assertFalse(resumen['listo'], 'todavía sin el «sí»')
        self.assertEqual((confirmada, abierta), ('', False))
        self.assertAceptarALaVista(r['en_la_capa'], '«Cambiar» abre la capa en su punto')
        resumen, confirmada = r['al_volver']
        self.assertIn('Villa Prueba II', resumen['zona'], 'mover el mapa y «Volver» no cambia el punto')
        self.assertEqual(confirmada, '')
        lat, lon, origen, confirmada, _cruce = r['confirmar']
        self.assertEqual((float(lat), float(lon)), CERCA, '«Confirmar» acepta el punto que el formulario mostraba')
        self.assertEqual((origen, confirmada), ('gps', '1'))
        self.assertTrue(avanzo, 'y sigue al paso siguiente')

    def test_8_sin_senal_con_el_punto_que_traia_confirmar_reintenta_y_sigue_solo(self):
        with patch.dict(os.environ, {'GOOGLE_MAPS_CLAVE_NAVEGADOR': CLAVE_FALSA}), \
                self._chrome_movil(TELEFONO_BAJO[0]) as browser:
            self._abrir_la_direccion_de_la_clienta(browser, antes_de_cargar=CORTAR_LA_ZONA)
            r = self._evaluar(browser, SIN_SENAL_AL_CARGAR)
            avanzo = browser._wait_ready("location.pathname === '/shop/checkout'", timeout=15)
        resumen, confirmada = r['sin_senal']
        self.assertEqual((resumen['datos'], resumen['abrir']), (False, True), 'sin señal no hay zona que mostrar')
        self.assertEqual(resumen['estado'], '📶 Sin señal. Toque «Confirmar» para reintentar')
        self.assertEqual(confirmada, '')
        self.assertEqual(r['confirmar'], ['', '⏳ Un momento: estamos viendo su zona'], '«Confirmar» la vuelve a pedir')
        self.assertTrue(avanzo, 'al llegar la zona, sigue solo (sin tocar «Confirmar» otra vez)')

    def test_9_las_flechas_y_el_codigo_no_guardan_restos_de_la_franja(self):
        with file_open('dcasa_ubicacion/static/src/lib/mapa_entrega.js') as f:
            mapa = f.read()
        with file_open('dcasa_ubicacion/static/src/interactions/checkout_ubicacion.js') as f:
            checkout = f.read()
        # La flecha depende de dónde va el aviso (en /u sigue ENCIMA del buscador y conserva la 👇).
        self.assertNotRegex(mapa, r'barriada[^"\n]*👇"', 'las flechas del mapa salen de «buscadorArriba»')
        self.assertNotRegex(checkout, r'[Bb]usca[^"\n]*👇', 'en la capa el buscador va arriba de la hoja')
        self.assertIn('buscadorArriba: true', checkout)
        self.assertIn('capa: true', checkout)
        for resto in ('alinear', 'preguntado', 'sinSalto', 'techoDeLaBarra'):
            self.assertNotIn(resto, checkout, f'«{resto}» era de la franja (opción A): ya no hace falta')
