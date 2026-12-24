# ruff: noqa: E501  (JavaScript del navegador embebido en texto, como en las demás pruebas *_navegador.py)
"""Inicio › «Entregas pendientes» partido en dos (19 dic 2026): la lista de siempre a la izquierda, el mini tablero de los
choferes a la derecha; el borde se arrastra (también con el teclado), el ancho queda recordado, doble clic lo devuelve;
«⤢ Ampliar» le da todo el ancho al tablero y «Ver tablero completo» abre Envíos › Tablero de entregas. A 390 px van una
debajo de la otra, sin borde y sin desplazamiento de lado."""
from odoo.tests import HttpCase, tagged

from .common import ChoferesComun

AYUDAS = """
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));
const esperar = async (f, que, ms = 20000) => {
    const fin = Date.now() + ms;
    while (Date.now() < fin) { const v = f(); if (v) { return v; } await pausa(100); }
    throw new Error('No apareció: ' + que);
};
"""


@tagged('post_install', '-at_install')
class TestEntregasPendientesDivididas(ChoferesComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = 'todos'
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.env['dcasa.chofer.tablero']._refrescar()

    def abrir(self, codigo):
        self.env.cr.flush()
        envoltura = ('(async () => {\n' + AYUDAS + codigo + '\n})()'
                     '.catch((e) => console.error(e.stack || e.message || e));')
        self.browser_js('/odoo/entregas-pendientes', envoltura, ready='odoo.isReady', login='ger_choferes', timeout=120)

    def test_el_borde_se_arrastra_y_el_tablero_se_amplia(self):
        self.abrir("""
            const sep = await esperar(() => document.querySelector('.o_dc_entregas_separador'), 'el separador');
            await esperar(() => document.querySelector('.o_dc_logis_cuenta_con_chofer strong'), 'las cuentas');
            await esperar(() => document.querySelector('.o_dc_entregas_izq .o_list_renderer'), 'la lista de siempre');
            const panel = () => Math.round(document.querySelector('.o_dc_entregas_der').getBoundingClientRect().width);
            if (sep.getAttribute('role') !== 'separator' || sep.getAttribute('aria-valuenow') !== '440') { throw new Error('El separador: ' + sep.outerHTML.slice(0, 200)); }
            if (document.querySelector('.o_dc_logis_cuenta_con_chofer strong').textContent.trim() !== '1') { throw new Error('La cuenta «Con el chofer»'); }
            const antes = panel();
            sep.focus();
            sep.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
            await pausa(200);
            if (panel() !== antes + 20) { throw new Error('La flecha no movió el borde: ' + antes + ' → ' + panel()); }
            const clave = Object.keys(localStorage).find((k) => k.includes('logistica_ancho_panel'));
            if (!clave || localStorage.getItem(clave) !== String(antes + 20)) { throw new Error('No quedó recordado: ' + clave); }
            const x = sep.getBoundingClientRect().left;
            sep.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, clientX: x, clientY: 300, pointerId: 1 }));
            document.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x - 60, clientY: 300, pointerId: 1 }));
            document.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: x - 60, clientY: 300, pointerId: 1 }));
            await pausa(200);
            if (Math.abs(panel() - (antes + 80)) > 3) { throw new Error('Arrastrar no movió el borde: ' + panel()); }
            sep.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
            await pausa(200);
            if (panel() !== antes) { throw new Error('El doble clic no lo devolvió: ' + panel()); }
            // «⤢ Ampliar»: el tablero ocupa todo; la lista se esconde y vuelve.
            document.querySelector('.o_dc_logis_ampliar').click();
            await esperar(() => document.querySelector('.o_dc_ampliado'), 'ampliado');
            if (document.querySelector('.o_dc_entregas_izq').offsetParent !== null) { throw new Error('La lista sigue a la vista'); }
            document.querySelector('.o_dc_logis_ampliar').click();
            await esperar(() => !document.querySelector('.o_dc_ampliado') && document.querySelector('.o_dc_entregas_izq').offsetParent, 'la lista de vuelta');
            // «Ver tablero completo»: Envíos › Tablero de entregas.
            document.querySelector('.o_dc_logis_ver_tablero').click();
            await esperar(() => document.querySelector('.o_dcasa_resumen'), 'el tablero de entregas completo');
            console.log('test successful');
        """)

    def test_en_el_celular_van_una_debajo_de_la_otra(self):
        self.browser_size = '390x844'
        self.touch_enabled = True
        self.abrir("""
            await esperar(() => document.querySelector('.o_dc_logis_cuentas'), 'el tablero');
            const sep = document.querySelector('.o_dc_entregas_separador');
            if (sep && sep.offsetParent !== null) { throw new Error('En el celular no hay borde'); }
            const izq = document.querySelector('.o_dc_entregas_izq').getBoundingClientRect();
            const der = document.querySelector('.o_dc_entregas_der').getBoundingClientRect();
            if (der.top < izq.bottom - 1) { throw new Error('No van una debajo de la otra'); }
            if (document.documentElement.scrollWidth > window.innerWidth + 1) { throw new Error('Se desplaza de lado'); }
            console.log('test successful');
        """)
