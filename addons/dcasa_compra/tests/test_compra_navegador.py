# ruff: noqa: E501  (JavaScript del navegador dentro del texto)
"""La página de la compra, la Zona de Ataque y la ventana «Enlace de pago», en un navegador de verdad.

``TestCapturasDeLaCompra``: solo con ``DCASA_CAPTURAS_DIR=<carpeta>``; cada paso en el celular (390 × 844, escala 2) con
Playwright de Node. Datos inventados."""
import json
import os
import resource
import shutil
import subprocess
import unittest
from unittest.mock import patch

import requests

from odoo import fields
from odoo.addons.dcasa_conversaciones.tests.test_panel_interfaz import ACCION, ESPERAR
from odoo.addons.dcasa_ubicacion.tests.common import CERCA
from odoo.addons.dcasa_ubicacion.tests.test_vetados import COSTA
from odoo.addons.dcasa_zona_ataque.models.reglas import COTIZACION
from odoo.tests import tagged

from .common import VETADO
from .test_compra_http import CompraHttpCase

PEDIR = requests.get   # el de verdad, antes de que las pruebas de Conversaciones lo tapen
ACCION_ZONA = '/odoo/action-dcasa_zona_ataque.accion_zona'

AYUDAS_JS = """
const q = (s) => document.querySelector(s);
const visto = (s) => { const e = q(s); return e && e.offsetParent !== null ? e : null; };
const texto = (s) => (q(s)?.textContent || "").replace(/\\s+/g, " ").trim();
const esperar = async (f, que) => { for (let i = 0; i < 100; i++) { const r = f(); if (r) return r; await new Promise((l) => setTimeout(l, 100)); }
    throw new Error("no llegó: " + que + " · " + document.body.innerText.slice(0, 400)); };
const poner = (s, v) => { q(s).value = v; q(s).dispatchEvent(new Event("input", { bubbles: true })); };
"""

FOTOS_JS = r"""
const { chromium } = require(process.env.PW_MODULO || 'playwright');
const [base, ruta, salida, sesion, pasos] = process.argv.slice(2);
(async () => {
    const navegador = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || undefined });
    const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'es-PA' });
    if (sesion) { await ctx.addCookies([{ name: 'session_id', value: sesion, url: base }]); }
    const pagina = await ctx.newPage();
    const errores = [];
    pagina.on('pageerror', (e) => errores.push(String(e)));
    await pagina.goto(base + ruta, { waitUntil: 'domcontentloaded', timeout: 120000 });
    for (const [que, a, b] of JSON.parse(pasos)) {
        if (que === 'ver') { await pagina.waitForSelector(a, { state: 'visible', timeout: 60000 }); }
        else if (que === 'escribir') { await pagina.fill(a, b); }
        else if (que === 'tocar') { await pagina.locator(a, b ? { hasText: b } : {}).first().click(); await pagina.waitForTimeout(500); }
        else if (que === 'foto') {
            await pagina.waitForTimeout(700);
            for (const ancho of [360, 390]) {
                await pagina.setViewportSize({ width: ancho, height: 844 });
                const lado = await pagina.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
                if (lado > 1) { throw new Error(`scroll de lado en ${a} a ${ancho}: ${lado}`); }
            }
            await pagina.screenshot({ path: `${salida}/${a}.png`, fullPage: b !== 'pantalla' });
        }
    }
    if (errores.length) { throw new Error(errores.join(' | ')); }
    await navegador.close();
})().catch((e) => { console.error(e); process.exit(1); });
"""


def sin_tope_de_memoria():
    """Odoo le pone un tope de memoria a su proceso, y Node no arranca con ese tope."""
    resource.setrlimit(resource.RLIMIT_AS, (resource.getrlimit(resource.RLIMIT_AS)[1],) * 2)


class CompraNavegadorCase(CompraHttpCase):

    def setUp(self):
        """Las pruebas de Conversaciones no dejan llamar a ``requests.get``, y Odoo le habla así al navegador que abre
        en esta misma máquina: solo eso pasa."""
        super().setUp()

        def solo_al_navegador(url, *args, **kwargs):
            self.assertRegex(url, r'^http://(127\.0\.0\.1|localhost):')
            return PEDIR(url, *args, **kwargs)
        parche = patch('requests.get', side_effect=solo_al_navegador)
        parche.start()
        self.addCleanup(parche.stop)

    def preparar_equipo(self):
        """La vendedora con su chat y su caso en la Zona."""
        self.configurar_worker()
        self.orden.user_id = self.vendedora
        self.conv.sudo().asignada_a = self.vendedora
        Caso = self.env['dcasa.za.caso'].sudo()
        Caso.search([]).unlink()
        self.caso = Caso.create({'partner_id': self.cliente.id, 'orden_id': self.orden.id, 'conversacion_id': self.conv.id,
                                 'motivo': COTIZACION, 'desde': fields.Datetime.now()})
        self.env.flush_all()


@tagged('post_install', '-at_install')
class TestLaPaginaEnElNavegador(CompraNavegadorCase):

    def test_completa_sus_datos_con_los_errores_al_lado(self):
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_paso_datos"), "sus datos");
    if (!visto("[data-una-vez]") || !/una sola vez/i.test(texto("[data-una-vez]"))) { throw new Error("falta el aviso de una sola vez"); }
    for (const campo of document.querySelectorAll("#o_paso_datos input")) {
        if (parseFloat(getComputedStyle(campo).fontSize) < 16) { throw new Error("letra chica (zoom) en " + campo.id); }
    }
    if (visto("#o_pagar")) { throw new Error("todavía no se paga"); }
    poner("#o_nombre", "Rosa"); poner("#o_cedula", "8123456"); poner("#o_correo", "rosa@gmial.com");
    q("#o_seguir").click();
    await esperar(() => visto("#o_e_cedula"), "el error de la cédula al lado del campo");
    if (!visto("#o_e_nombre") || !visto("#o_sugerido")) { throw new Error("faltan errores"); }
    poner("#o_nombre", "Rosa María Prueba"); poner("#o_cedula", "8-765-1234");
    q("#o_sugerido").click();
    if (!visto("#o_paso_entrega")) { q("#o_seguir").click(); }
    await esperar(() => visto("#o_paso_entrega"), "su entrega");
    if (visto("#o_pagar")) { throw new Error("sin la casa no se paga"); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)
        self.env.invalidate_all()
        self.assertEqual((self.cliente.name, self.cliente.vat, self.cliente.email),
                         ('Rosa María Prueba', '8-765-1234', 'rosa@gmail.com'))

    def test_con_todo_completo_confirma_la_direccion_y_sale_pagar(self):
        self.un_lunes_por_la_manana()
        self.llenar()
        self.env.flush_all()
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_pregunta"), "la pregunta de la dirección");
    if (visto("[data-una-vez]")) { throw new Error("no le falta nada: sin el aviso de una sola vez"); }
    if (visto("#o_paso_datos")) { throw new Error("no se le piden los datos otra vez"); }
    if (document.body.innerText.includes("8-765-1234")) { throw new Error("la cédula sale tapada"); }
    q("#o_si").click();
    const pagar = await esperar(() => { const b = visto("#o_pagar"); return b && !b.disabled ? b : null; }, "el botón de pagar");
    if (!/\\$/.test(pagar.textContent)) { throw new Error(pagar.textContent); }
    if (!/1:00/.test(texto("#o_salida_texto"))) { throw new Error("falta el aviso de la hora: " + texto("#o_salida_texto")); }
    if (pagar.getBoundingClientRect().height < 44) { throw new Error("botón chico"); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)
        self.env.invalidate_all()
        self.assertFalse(self.orden._dcasa_compra_por_que_no_paga())

    def test_si_el_envio_sube_lo_acepta_y_entonces_sale_pagar(self):
        """El recuadro del envío (2027-01-02): cotizó a «Villa Prueba» ($15) y su casa guardada queda en «Costa
        Inventada» ($45). Ve el de antes, el de ahora y el total nuevo, y no paga hasta aceptarlo."""
        self.sumar(self.villa)
        self.dice()
        self.llenar(punto=False)
        self.cliente._dcasa_poner_ubicacion(*COSTA, 'enlace', confirmada=True)
        self.env.flush_all()
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_pregunta"), "la pregunta de la dirección");
    if (visto("#o_cambio")) { throw new Error("el recuadro sale después de decir a dónde va"); }
    q("#o_si").click();
    await esperar(() => visto("#o_cambio"), "el recuadro del envío");
    const caja = texto("#o_cambio");
    for (const dato of ["Envío antes", "$15", "Envío ahora", "$45", "Total nuevo", "$60"]) {
        if (!caja.includes(dato)) { throw new Error("falta «" + dato + "» en el recuadro: " + caja); }
    }
    const aceptar = visto("#o_aceptar");
    if (!aceptar || !/Acepto el total de \\$60/.test(aceptar.textContent)) { throw new Error("falta el botón de aceptar"); }
    if (aceptar.getBoundingClientRect().height < 44) { throw new Error("botón chico"); }
    if (!visto("#o_pagar") || !q("#o_pagar").disabled) { throw new Error("sin aceptar no se paga"); }
    if (!visto("#o_falta_aceptar")) { throw new Error("falta decirle qué sigue"); }
    if (visto("#o_compra_aviso")) { throw new Error("el aviso suelto ya no sale: " + texto("#o_compra_aviso")); }
    aceptar.click();
    await esperar(() => { const b = visto("#o_pagar"); return b && !b.disabled ? b : null; }, "el botón de pagar");
    if (visto("#o_aceptar") || visto("#o_falta_aceptar")) { throw new Error("ya aceptó: el botón se va"); }
    if (!visto("#o_cambio") || !/ya aceptó/i.test(texto("#o_cambio"))) { throw new Error("el recuadro se queda, sin botón"); }
    if (q("#o_pagar").textContent !== "Pagar $60") { throw new Error(q("#o_pagar").textContent); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)
        self.env.invalidate_all()
        self.assertFalse(self.orden._dcasa_compra_por_que_no_paga())
        self.assertEqual(self.orden.dcasa_compra_envio_aceptado, 45.0)

    def test_si_el_envio_baja_solo_se_le_avisa(self):
        """De fábrica cotizó a «Costa Inventada» ($45) y su casa queda en «Villa Prueba II» ($15)."""
        self.llenar()
        self.env.flush_all()
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_pregunta"), "la pregunta de la dirección");
    q("#o_si").click();
    await esperar(() => visto("#o_cambio"), "el recuadro del envío");
    const caja = texto("#o_cambio");
    for (const dato of ["Su envío bajó", "$45", "$15", "Total nuevo", "$30"]) {
        if (!caja.includes(dato)) { throw new Error("falta «" + dato + "» en el recuadro: " + caja); }
    }
    if (visto("#o_aceptar") || visto("#o_falta_aceptar")) { throw new Error("si baja no hay un paso más"); }
    const pagar = await esperar(() => { const b = visto("#o_pagar"); return b && !b.disabled ? b : null; }, "el botón de pagar");
    if (pagar.textContent !== "Pagar $30") { throw new Error(pagar.textContent); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)

    def test_si_el_envio_no_cambia_no_sale_el_recuadro(self):
        self.sumar(self.villa)
        self.dice()
        self.llenar()
        self.env.flush_all()
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_pregunta"), "la pregunta de la dirección");
    q("#o_si").click();
    await esperar(() => { const b = visto("#o_pagar"); return b && !b.disabled ? b : null; }, "el botón de pagar");
    if (visto("#o_cambio") || visto("#o_aceptar")) { throw new Error("no cambió: no sale nada"); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)

    def test_con_un_pago_a_medio_abrir_completa_lo_que_falta(self):
        self.llenar()
        self.confirmar(self.registro)
        self.pagar(self.orden, 'draft')
        self.cliente.email = False
        self.env.flush_all()
        self.browser_js(self.ruta, '(async () => {' + AYUDAS_JS + """
    await esperar(() => visto("#o_paso_datos"), "sus datos");
    if (visto("#o_nombre") || visto("#o_cedula")) { throw new Error("solo se pide lo que falta"); }
    poner("#o_correo", "rosa.prueba@gmail.com"); q("#o_seguir").click();
    const pagar = await esperar(() => { const b = visto("#o_pagar"); return b && !b.disabled ? b : null; }, "seguir con el pago");
    if (pagar.textContent !== "Seguir con el pago") { throw new Error(pagar.textContent); }
    if (visto("#o_no") || /Usar otro|Cambiar/.test(document.body.innerText)) { throw new Error("lo demás no se cambia"); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", login=None)

    def test_la_zona_saca_el_enlace(self):
        self.preparar_equipo()
        self.browser_js(ACCION_ZONA, ESPERAR + """
(async () => {
    (await esperar(() => document.querySelector(".o_zona_pago"), "el botón de la Zona")).click();
    const caja = await esperar(() => document.querySelector(".o_zona_caja_pago"), "la caja");
    if (document.querySelector("form.o_zona_caja")) { throw new Error("se abrió también la caja de escribir"); }
    if (!caja.querySelector(".o_zona_mandar")) { throw new Error("falta mandarlo por el chat"); }
    caja.querySelector(".o_zona_copiar").click();
    const area = await esperar(() => document.querySelector(".o_zona_caja_pago textarea"), "el mensaje a la vista");
    if (!area.value.includes("/mi-compra/")) { throw new Error(area.value); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", ready='odoo.isReady', login=self.vendedora.login)

    def test_conversaciones_dice_que_es_el_enlace_unico(self):
        self.preparar_equipo()
        self.browser_js(f'{ACCION}?conversacion={self.conv.id}', ESPERAR + """
(async () => {
    await esperar(() => document.querySelectorAll(".o_dcj_fila").length || document.querySelector(".o_dcj_hilo_cuerpo .o_dcj_burbuja"), "la lista");
    if (!document.querySelector(".o_dcj_hilo_cuerpo .o_dcj_burbuja")) { await abrirConversacion("Rosa"); }
    (await esperar(() => document.querySelector(".o_dcj_herramienta_pago:not([disabled])"), "el botón")).click();
    await esperar(() => document.querySelector(".o_dcj_enlace_unico"), "que es el enlace único");
    document.querySelector(".o_dcj_enlace_copiar").click();
    const campo = await esperar(() => document.querySelector(".o_dcj_enlace_pago textarea"), "el mensaje a la vista");
    if (!campo.value.includes("/mi-compra/")) { throw new Error(campo.value); }
    console.log("test successful");
})().catch((e) => console.error(e.message || e));""", ready='odoo.isReady', login=self.vendedora.login)


@tagged('post_install', '-at_install')
@unittest.skipUnless(os.environ.get('DCASA_CAPTURAS_DIR'), 'solo para sacar capturas a mano')
class TestCapturasDeLaCompra(CompraNavegadorCase):

    def fotos(self, ruta, pasos, sesion=''):
        salida = os.environ['DCASA_CAPTURAS_DIR']
        os.makedirs(salida, exist_ok=True)
        script = os.path.join(salida, '_compra.js')
        with open(script, 'w', encoding='utf-8') as archivo:
            archivo.write(FOTOS_JS)
        self.env.flush_all()
        with self.allow_requests(all_requests=True):
            r = subprocess.run([shutil.which('node') or 'node', script, self.base_url(), ruta, salida, sesion,
                                json.dumps(pasos)], capture_output=True, text=True, timeout=600, check=False,
                               preexec_fn=sin_tope_de_memoria)
        os.remove(script)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.env.invalidate_all()

    def test_1_faltan_datos(self):
        self.fotos(self.ruta, [
            ['ver', '#o_paso_datos'], ['foto', '01_faltan_datos_y_una_sola_vez'],
            ['escribir', '#o_nombre', 'Rosa'], ['escribir', '#o_cedula', '8123456'],
            ['escribir', '#o_correo', 'rosa.prueba@gmial.com'], ['tocar', '#o_seguir'], ['ver', '#o_e_cedula'],
            ['foto', '02_errores_al_lado'],
            ['escribir', '#o_nombre', 'Rosa María Prueba'], ['escribir', '#o_cedula', '8-765-1234'],
            ['escribir', '#o_correo', 'rosa.prueba@gmail.com'], ['tocar', '#o_seguir'],
            ['ver', '#o_paso_entrega'], ['foto', '03_su_entrega'],
            ['tocar', '.elige[data-opcion=mapa]'], ['ver', 'body'], ['foto', '04_la_casa_en_el_mapa']])

    def test_2_la_pregunta_y_pagar(self):
        self.llenar()
        self.fotos(self.ruta, [['ver', '#o_pregunta'], ['foto', '05_pregunta_de_la_direccion'], ['tocar', '#o_si'],
                               ['ver', '#o_pagar'], ['foto', '06_aviso_de_la_hora_y_pagar']])
        self.env.flush_all()
        self.fotos(self.url_del_pedido(), [['ver', 'body'], ['foto', '07_pagina_del_pedido']])

    def test_3_lugar_vetado(self):
        self.llenar()
        with patch(VETADO, return_value='Isla Inventada'):
            self.fotos(self.ruta, [['ver', '#o_vetado'], ['foto', '08_lugar_vetado']])

    def test_4_el_equipo(self):
        self.preparar_equipo()
        sesion = self.authenticate(self.vendedora.login, self.vendedora.login).sid
        self.fotos(ACCION_ZONA, [['ver', '.o_zona_pago'], ['foto', '09_zona_boton', 'pantalla'], ['tocar', '.o_zona_pago'],
                                 ['tocar', '.o_zona_copiar'], ['ver', '.o_zona_caja_pago textarea'],
                                 ['foto', '10_zona_enlace', 'pantalla']], sesion)
        self.fotos(ACCION, [['tocar', '.o_dcj_fila', self.cliente.name], ['tocar', '.o_dcj_cajon_boton'],
                            ['ver', '.o_dcj_herramienta_pago:not([disabled])'],
                            ['foto', '11_conversaciones_boton', 'pantalla'], ['tocar', '.o_dcj_herramienta_pago'],
                            ['ver', '.o_dcj_enlace_unico'], ['foto', '12_conversaciones_enlace', 'pantalla']], sesion)


# Junto a «Barrio Prueba» del fixture (a 0.5 km de la tienda de prueba).
BARRIO = (8.9000, -79.8000)


@tagged('post_install', '-at_install')
@unittest.skipUnless(os.environ.get('DCASA_CAPTURAS_DIR'), 'solo para sacar capturas a mano')
class TestCapturasDelRecuadroDelEnvio(CompraNavegadorCase):
    """El recuadro del envío en el celular (pedido del dueño, 2027-01-02), con una tarifa de juguete que da $5 en
    «Barrio Prueba» y $7 en «Villa Prueba II», y cotiza aparte lo que pasa de 28 km («Costa Inventada», a 35)."""

    fotos = TestCapturasDeLaCompra.fotos

    def setUp(self):
        super().setUp()
        tarifa = self.tarifa.with_user(self.gerencia)
        tarifa.write({'minimo': 5, 'ancla_a_km': 10, 'ancla_a_precio': 23.9, 'ancla_b_km': 100,
                      'ancla_b_precio': 203.9, 'paso': '1', 'modo': 'arriba', 'max_km': 28})
        if not self.tarifa.aprobada:
            tarifa.action_aprobar()
        self.barrio = self.env['dcasa.envio.lugar'].search([('name', '=', 'Barrio Prueba')], limit=1)
        self.villa_ii = self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba II')], limit=1)

    def cotizo_a(self, lugar, precio):
        self.sumar(lugar)
        self.dice()
        self.assertEqual(self.envio_de(self.orden), precio)

    def su_casa(self, punto):
        self.llenar(punto=False)
        self.cliente._dcasa_poner_ubicacion(*punto, 'enlace', confirmada=True)
        self.cliente.dcasa_referencia = 'Casa 24, portón negro'

    def test_1_sube_de_5_a_7_y_lo_acepta(self):
        self.cotizo_a(self.barrio, 5.0)
        self.su_casa(CERCA)
        self.fotos(self.ruta, [
            ['ver', '#o_pregunta'], ['foto', '13_antes_de_confirmar_total_20'], ['tocar', '#o_si'],
            ['ver', '#o_aceptar'], ['foto', '14_el_envio_subio_de_5_a_7_falta_aceptar'],
            ['foto', '14b_el_recuadro_en_pantalla', 'pantalla'],
            ['tocar', '#o_aceptar'], ['ver', '#o_pagar:not([disabled])'], ['foto', '15_aceptado_ya_puede_pagar']])
        self.assertEqual((self.envio_de(self.orden), self.orden.amount_total), (7.0, 22.0))
        self.assertEqual(self.orden.dcasa_compra_envio_aceptado, 7.0)

    def test_2_baja_de_7_a_5_solo_se_le_avisa(self):
        self.cotizo_a(self.villa_ii, 7.0)
        self.su_casa(BARRIO)
        self.fotos(self.ruta, [['ver', '#o_pregunta'], ['tocar', '#o_si'], ['ver', '#o_cambio'],
                               ['ver', '#o_pagar:not([disabled])'], ['foto', '16_el_envio_bajo_de_7_a_5_sin_paso_de_mas']])
        self.assertEqual(self.envio_de(self.orden), 5.0)

    def test_3_no_cambia_no_sale_nada(self):
        self.cotizo_a(self.villa_ii, 7.0)
        self.su_casa(CERCA)
        self.fotos(self.ruta, [['ver', '#o_pregunta'], ['tocar', '#o_si'], ['ver', '#o_pagar:not([disabled])'],
                               ['foto', '17_no_cambio_no_sale_nada']])

    def test_4_fuera_de_la_calculadora_no_paga(self):
        """Su casa queda a 35 km y la tarifa cotiza aparte desde 28: no puede pagar con el envío de $5."""
        self.cotizo_a(self.barrio, 5.0)
        self.su_casa(COSTA)
        self.fotos(self.ruta, [['ver', '#o_pregunta'], ['tocar', '#o_si'], ['ver', '#o_no_paga'],
                               ['foto', '18_fuera_de_la_calculadora_no_puede_pagar']])
        estado = self.registro._como_lo_ve()
        self.assertEqual(estado['entrega']['precio'], 'Por confirmar')
        self.assertIn('envio', estado['faltan'])
        self.assertFalse(estado['puede_pagar'])
        self.assertEqual(len(self.tareas('Poner el precio del envío')), 1)

    def test_5_ya_pagado_no_cambia_nada(self):
        self.cotizo_a(self.villa_ii, 7.0)
        self.su_casa(CERCA)
        self.confirmar(self.registro)
        self.pagar(self.orden)
        self.fotos(self.ruta, [['ver', '#o_compra_fin'], ['foto', '19_ya_pagado_no_se_cambia']])
