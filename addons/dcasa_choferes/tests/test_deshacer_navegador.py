# ruff: noqa: E501  (JavaScript del navegador embebido en texto, como en las demás pruebas *_navegador.py)
"""Deshacer «Entregado» en el navegador (así en el origen, 20 dic 2026): Gerencia arrastra la tarjeta de
«Entregado hoy» a «En camino», la ventana chica pide por qué y, al deshacerlo, la tarjeta vuelve a «En camino» sin
recargar la página. Datos inventados."""
from odoo.tests import HttpCase, tagged

from .test_deshacer import MOTIVO, DeshacerComun
from .test_tablero_mover_navegador import AYUDAS


@tagged('post_install', '-at_install')
class TestDeshacerEnElNavegador(DeshacerComun, HttpCase):

    def abrir(self, codigo, login='ger_choferes'):
        self.env.cr.flush()
        envoltura = ('(async () => {\n' + AYUDAS + codigo + '\n})()'
                     '.catch((e) => console.error(e.stack || e.message || e));')
        self.browser_js('/odoo/action-dcasa_choferes.accion_tablero_entregas', envoltura, ready='odoo.isReady',
                        login=login, timeout=180)

    def test_arrastrar_de_entregado_hoy_a_en_camino(self):
        entrega = self.entregada()
        pedido = self.pedido_envio.name
        self.abrir(f"""
            const pedido = {pedido!r};
            await esperar(() => tarjeta(pedido) && enColumna(pedido, 'Entregado hoy'), 'la tarjeta en «Entregado hoy»');
            window.__sinRecargar = 1;
            await arrastrar(pedido, 'En camino', async (destino) => {{
                if (!destino.classList.contains('o_dcasa_destino_si')) {{ throw new Error('«En camino» debía marcarse: ' + destino.className); }}
                if (!(destino.dataset.dcasaMovida || '').includes('Deshacer')) {{ throw new Error('No dice qué pasa: ' + destino.dataset.dcasaMovida); }}
                if (!columna('Por mandar').classList.contains('o_dcasa_destino_no')) {{ throw new Error('«Por mandar» debía apagarse'); }}
            }});
            await esperar(() => document.querySelector('.modal .o_dcasa_deshacer_aviso'), 'la ventana que pide por qué');
            const nota = await esperar(() => document.querySelector('.modal .o_field_widget[name=nota] textarea'), 'la nota');
            nota.value = {MOTIVO!r};
            nota.dispatchEvent(new Event('input', {{ bubbles: true }}));
            nota.dispatchEvent(new Event('change', {{ bubbles: true }}));
            await pausa(200);
            const boton = [...document.querySelectorAll('.modal .modal-footer button')].find((b) => b.textContent.includes('Deshacer entregado'));
            if (!boton) {{ throw new Error('Falta el botón «Deshacer entregado»'); }}
            boton.click();
            await esperar(() => !document.querySelector('.modal'), 'la ventana cerrada');
            await esperar(() => enColumna(pedido, 'En camino'), 'la tarjeta de vuelta en «En camino»');
            if (enColumna(pedido, 'Entregado hoy')) {{ throw new Error('Sigue en «Entregado hoy»'); }}
            if (window.__sinRecargar !== 1) {{ throw new Error('La página se recargó'); }}
            console.log('test successful');
        """)
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(entrega.evento_ids.sorted('id')[-1].tipo, 'deshace')
