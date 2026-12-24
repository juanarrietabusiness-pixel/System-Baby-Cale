# ruff: noqa: E501  (JavaScript del navegador embebido en texto, como en las demás pruebas *_navegador.py)
"""Gerencia mueve tarjetas del tablero de entregas en el navegador (20 dic 2026): arrastrar una tarjeta a otra columna
(las columnas donde se puede soltar se marcan; lo imposible avisa y no cambia nada), «Mover a…» en la tarjeta (también
a 390 px) y la ventana chica que pide el chofer. El tablero se pone al día sin recargar la página. Datos inventados."""
import os
import shutil
import subprocess
import unittest

from odoo.tests import HttpCase, tagged

from .test_tablero_mover import MoverComun

AYUDAS = """
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));
const esperar = async (f, que, ms = 20000) => {
    const fin = Date.now() + ms;
    while (Date.now() < fin) { const v = f(); if (v) { return v; } await pausa(100); }
    throw new Error('No apareció: ' + que);
};
const columna = (titulo) => [...document.querySelectorAll('.o_kanban_group')].find((g) => (g.querySelector('.o_column_title')?.textContent || '').trim().startsWith(titulo));
const tarjeta = (pedido) => [...document.querySelectorAll('.o_kanban_record')].find((r) => r.textContent.includes(pedido));
const enColumna = (pedido, titulo) => { const c = columna(titulo); return c && [...c.querySelectorAll('.o_kanban_record')].some((r) => r.textContent.includes(pedido)); };
const punto = (el) => { const r = el.getBoundingClientRect(); return { clientX: r.left + r.width / 2, clientY: r.top + Math.min(r.height / 2, 40) }; };
const pe = (tipo, en, p) => en.dispatchEvent(new PointerEvent(tipo, { bubbles: true, cancelable: true, button: 0, buttons: 1, pointerId: 1, pointerType: 'mouse', isPrimary: true, ...p }));
// Arrastra (como el ratón) la tarjeta del pedido hasta la columna; ``antesDeSoltar`` mira la pantalla a medio camino.
const arrastrar = async (pedido, titulo, antesDeSoltar) => {
    const el = tarjeta(pedido);
    const destino = columna(titulo);
    const a = punto(el), b = punto(destino);
    pe('pointerdown', el, a);
    await pausa(50);
    pe('pointermove', window, { clientX: a.clientX + 15, clientY: a.clientY + 15 });
    await pausa(80);
    pe('pointermove', window, b);
    destino.dispatchEvent(new PointerEvent('pointerenter', { bubbles: false, clientX: b.clientX, clientY: b.clientY, pointerId: 1 }));
    pe('pointermove', window, { clientX: b.clientX + 2, clientY: b.clientY + 2 });
    await pausa(120);
    if (antesDeSoltar) { await antesDeSoltar(destino); }
    pe('pointerup', window, b);
    await pausa(150);
};
"""


@tagged('post_install', '-at_install')
class TestMoverEnElNavegador(MoverComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.mandada()             # el pedido de envío: «Mandado, sin tomar»
        self.foto()

    def abrir(self, codigo, login='ger_choferes'):
        self.env.cr.flush()
        envoltura = ('(async () => {\n' + AYUDAS + codigo + '\n})()'
                     '.catch((e) => console.error(e.stack || e.message || e));')
        self.browser_js('/odoo/action-dcasa_choferes.accion_tablero_entregas', envoltura, ready='odoo.isReady',
                        login=login, timeout=180)

    def test_arrastrar_y_mover_a(self):
        pedido = self.pedido_envio.name
        self.abrir(f"""
            const pedido = {pedido!r};
            await esperar(() => tarjeta(pedido) && enColumna(pedido, 'Mandado, sin tomar'), 'la tarjeta en «Mandado, sin tomar»');
            window.__sinRecargar = 1;
            // 1) Arrastrar a «Por mandar»: las columnas posibles se marcan mientras se arrastra.
            await arrastrar(pedido, 'Por mandar', async (destino) => {{
                if (!destino.classList.contains('o_dcasa_destino_si')) {{ throw new Error('La columna destino no se marcó: ' + destino.className); }}
                if (!(destino.dataset.dcasaMovida || '').includes('Quitar de la lista')) {{ throw new Error('No dice qué pasa: ' + destino.dataset.dcasaMovida); }}
                if (!columna('Devuelto').classList.contains('o_dcasa_destino_no')) {{ throw new Error('«Devuelto» debía apagarse'); }}
            }});
            await esperar(() => enColumna(pedido, 'Por mandar'), 'la tarjeta en «Por mandar» tras soltarla');
            if (document.querySelector('.o_dcasa_destino_si, .o_dcasa_arrastrando')) {{ throw new Error('Quedaron marcas del arrastre'); }}
            // 2) Lo imposible: a «Devuelto» avisa y no cambia nada.
            await arrastrar(pedido, 'Devuelto');
            await esperar(() => [...document.querySelectorAll('.o_notification')].some((n) => n.textContent.includes('En camino')), 'el aviso de por qué no');
            if (!enColumna(pedido, 'Por mandar')) {{ throw new Error('La tarjeta se movió'); }}
            // 3) «Mover a…» → «Mandado, sin tomar».
            tarjeta(pedido).querySelector('.o_dcasa_mover_boton').click();
            const op = await esperar(() => document.querySelector('.o_dcasa_mover_menu .o_dcasa_mover_op_sin_tomar'), 'el menú «Mover a…»');
            if (!document.querySelector('.o_dcasa_mover_menu .o_dcasa_mover_op_devuelta.o_dcasa_mover_op_no')) {{ throw new Error('«Devuelto» debía salir tachado'); }}
            op.click();
            await esperar(() => enColumna(pedido, 'Mandado, sin tomar'), 'la tarjeta de vuelta en «Mandado, sin tomar»');
            // 4) «Mover a…» → «En camino» pide el chofer en una ventana chica.
            tarjeta(pedido).querySelector('.o_dcasa_mover_boton').click();
            (await esperar(() => document.querySelector('.o_dcasa_mover_menu .o_dcasa_mover_op_en_camino'), 'la opción «En camino»')).click();
            await esperar(() => document.querySelector('.modal .o_field_widget[name=chofer_id]'), 'la ventana que pide el chofer');
            document.querySelector('.modal .modal-footer .btn-secondary').click();
            await esperar(() => !document.querySelector('.modal'), 'la ventana cerrada');
            if (window.__sinRecargar !== 1) {{ throw new Error('La página se recargó'); }}
            console.log('test successful');
        """)
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.estado, 'disponible')
        tipos = [(e.tipo, e.origen) for e in entrega.evento_ids]
        self.assertIn(('retira', 'gerencia'), tipos)
        self.assertEqual(tipos[-1], ('manda', 'gerencia'))

    def test_en_el_celular_mover_a(self):
        self.browser_size = '390x844'
        self.touch_enabled = True
        pedido = self.pedido_envio.name
        self.abrir(f"""
            const pedido = {pedido!r};
            const el = await esperar(() => tarjeta(pedido), 'la tarjeta');
            el.scrollIntoView();
            el.querySelector('.o_dcasa_mover_boton').click();
            (await esperar(() => document.querySelector('.o_dcasa_mover_menu .o_dcasa_mover_op_por_mandar'), 'el menú')).click();
            await esperar(() => document.querySelector('.o_notification') && [...document.querySelectorAll('.o_notification')].some((n) => n.textContent.includes('Por mandar')), 'el aviso');
            console.log('test successful');
        """)
        self.assertEqual(self.entrega_de(self.entrega_envio).estado, 'pendiente')

    def test_la_zona_no_mueve(self):
        pedido = self.pedido_envio.name
        self.abrir(f"""
            const pedido = {pedido!r};
            await esperar(() => tarjeta(pedido), 'la tarjeta');
            await pausa(500);
            if (document.querySelector('.o_dcasa_mover_boton')) {{ throw new Error('A quien reparte no le sale «Mover a…»'); }}
            if (document.querySelector('.o_kanban_record.o_draggable')) {{ throw new Error('Quien reparte no arrastra'); }}
            console.log('test successful');
        """, login='zona_choferes')


CAPTURAS_JS = r"""
const { chromium } = require(process.env.PW_MODULO);
const [base, sid, salida, pedido] = process.argv.slice(2);
(async () => {
    const navegador = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || undefined });
    for (const [nombre, ancho, alto, movil] of [['escritorio', 1440, 900, false], ['telefono', 390, 844, true]]) {
        const ctx = await navegador.newContext({ viewport: { width: ancho, height: alto }, deviceScaleFactor: 2, isMobile: movil, hasTouch: movil });
        await ctx.addCookies([{ name: 'session_id', value: sid, url: base }]);
        const pagina = await ctx.newPage();
        await pagina.goto(base + '/odoo/action-dcasa_choferes.accion_tablero_entregas', { waitUntil: 'domcontentloaded', timeout: 120000 });
        const tarjeta = pagina.locator('.o_kanban_record', { hasText: pedido }).first();
        await tarjeta.waitFor({ timeout: 60000 });
        await pagina.waitForTimeout(1200);
        if (!movil) {
            // Arrastrando la tarjeta a «En camino»: la columna marcada y lo que va a pasar.
            const caja = await tarjeta.boundingBox();
            const destino = await pagina.locator('.o_kanban_group', { has: pagina.locator('.o_column_title', { hasText: 'En camino' }) }).first().boundingBox();
            await pagina.mouse.move(caja.x + caja.width / 2, caja.y + 30);
            await pagina.mouse.down();
            await pagina.mouse.move(caja.x + caja.width / 2 + 20, caja.y + 50, { steps: 4 });
            await pagina.mouse.move(destino.x + destino.width / 2, destino.y + 160, { steps: 12 });
            await pagina.waitForTimeout(500);
            await pagina.screenshot({ path: `${salida}/choferes_tablero_gerencia_arrastrar_${nombre}.png` });
            await pagina.mouse.up();
            await pagina.waitForSelector('.modal .o_field_widget[name=chofer_id]', { timeout: 30000 });
            await pagina.waitForTimeout(600);
            await pagina.screenshot({ path: `${salida}/choferes_tablero_gerencia_escoger_chofer_${nombre}.png` });
            await pagina.locator('.modal .modal-footer .btn-secondary').click();
            await pagina.waitForTimeout(800);
        }
        await tarjeta.scrollIntoViewIfNeeded();
        await tarjeta.locator('.o_dcasa_mover_boton').click();
        await pagina.waitForSelector('.o_dcasa_mover_menu .o_dcasa_mover_op', { timeout: 30000 });
        await pagina.waitForTimeout(500);
        await pagina.screenshot({ path: `${salida}/choferes_tablero_gerencia_mover_a_${nombre}.png` });
        await ctx.close();
    }
    await navegador.close();
})().catch((e) => { console.error(e); process.exit(1); });
"""


@tagged('post_install', '-at_install')
class TestCapturasTableroGerencia(MoverComun, HttpCase):

    @unittest.skipUnless(os.environ.get('DCASA_CAPTURAS_DIR'), 'solo para sacar capturas a mano')
    def test_capturas(self):
        salida = os.environ['DCASA_CAPTURAS_DIR']
        os.makedirs(salida, exist_ok=True)
        # Un tablero con algo en cada columna (inventado): mandado, uno con el chofer, uno sin mandar.
        self.mandada()
        otra = self.Entrega.with_user(self.ger)._mandar_orden(self.pedido_flete)
        self.assertTrue(otra['mandadas'])
        self.entrega_de(self.entrega_flete).with_user(self.ger)._asignar(self.luis)
        self.foto()
        modulo = os.environ.get('PW_MODULO', '/opt/node-tools/node_modules/playwright')
        script = os.path.join(salida, '_capturas_tablero_gerencia.js')
        with open(script, 'w', encoding='utf-8') as archivo:
            archivo.write(CAPTURAS_JS)
        self.authenticate('ger_choferes', 'ger_choferes')
        self.env.cr.flush()
        with self.allow_requests(all_requests=True):
            resultado = subprocess.run(
                [shutil.which('node') or 'node', script, self.base_url(), self.session.sid, salida,
                 self.pedido_envio.name],
                env={**os.environ, 'PW_MODULO': modulo}, capture_output=True, text=True, timeout=900, check=False)
        os.remove(script)
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)
