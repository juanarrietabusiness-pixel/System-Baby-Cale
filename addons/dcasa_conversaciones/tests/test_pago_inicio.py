"""«Pagos por validar» en el Inicio (idea de D'CASA, pedida por el dueño el 2026-12-23): los mismos comprobantes de la
conversación, a un toque y con las mismas reglas de «✅ Pago correcto» y «❌ No llegó». Datos inventados."""
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.pago_inicio import espera_en_palabras
from .test_pago_validacion import PagoCase

INICIO = '/odoo/action-dcasa_interfaz.action_dcasa_inicio'
ESPERAR = """
    const esperar = async (fn, que, ms = 20000) => {
        const inicio = performance.now();
        while (performance.now() - inicio < ms) {
            const r = fn();
            if (r) { return r; }
            await new Promise((ok) => setTimeout(ok, 100));
        }
        throw new Error('No apareció ' + que);
    };
    const exigir = (bien, que) => { if (!bien) { throw new Error(que); } };
"""


@tagged('post_install', '-at_install')
class TestPagosEnElInicio(PagoCase):

    def inicio(self, usuario=None):
        return self.env['dcasa.pago.validacion'].with_user(usuario or self.caja)

    def test_solo_la_ve_quien_factura_y_cobra(self):
        self.cotizacion()
        validacion = self.traspaso()
        self.assertIsNone(self.inicio(self.vendedora).inicio_pagos())
        self.assertIsNone(self.env['dcasa.tablero'].with_user(self.vendedora)._pagos_por_validar())
        self.assertEqual(self.env['dcasa.tablero'].with_user(self.caja)._pagos_por_validar()['cantidad'],
                         self.env['dcasa.pago.validacion'].search_count([('estado', '=', 'pendiente')]))
        for llamada in (lambda i: i.inicio_si_entro(validacion.id, 901.0), lambda i: i.inicio_no_entro(validacion.id),
                        lambda i: i.inicio_abrir(validacion.id)):
            with self.assertRaises(AccessError):
                llamada(self.inicio(self.vendedora))
        self.assertEqual(validacion.estado, 'pendiente')

    def test_la_fila_dice_el_total_con_el_envio_y_trae_la_imagen(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        fila = next(f for f in self.inicio().inicio_pagos()['filas'] if f['id'] == validacion.id)
        self.assertEqual((fila['orden'], fila['monto'], fila['freno'], fila['arrastra']), (orden.name, 901.0, '', True))
        self.assertIn('/web/image/', fila['imagen'])
        self.assertEqual(fila['espera'], 'Acaba de llegar')

    def test_si_entro_es_pago_correcto(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        respuesta = self.inicio().inicio_si_entro(validacion.id, 901.0)
        self.assertFalse(respuesta['repetido'])
        self.assertEqual((validacion.estado, validacion.origen, validacion.resuelta_por),
                         ('pagado', 'inicio', self.caja))
        (factura,) = self.facturas(orden)
        self.assertEqual((factura.state, factura.amount_total), ('posted', 901.0))
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertNotIn(validacion.id, [f['id'] for f in respuesta['datos']['filas']])
        resuelto = next(f for f in respuesta['datos']['validados']['filas'] if f['id'] == validacion.id)
        self.assertEqual((resuelto['monto'], resuelto['quien']), (901.0, 'Caja Toque'))
        # Un segundo toque (otra pestaña) no factura otra vez.
        self.assertTrue(self.inicio().inicio_si_entro(validacion.id, 901.0)['repetido'])
        self.assertEqual(len(self.facturas(orden)), 1)

    def test_si_el_total_cambio_no_registra_nada(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        with self.assertRaisesRegex(UserError, 'cambió'):
            self.inicio().inicio_si_entro(validacion.id, 856.0)
        for malo in (None, True, '901'):
            with self.assertRaises(UserError):
                self.inicio().inicio_si_entro(validacion.id, malo)
        self.assertEqual(validacion.estado, 'pendiente')
        self.assertFalse(self.facturas(orden))

    def test_no_entro_le_pide_revisarlo_y_no_factura(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        respuesta = self.inicio().inicio_no_entro(validacion.id)
        self.assertEqual((validacion.estado, validacion.origen), ('no_llego', 'inicio'))
        self.assertFalse(self.facturas(orden))
        self.assertIn(validacion.id, [f['id'] for f in respuesta['datos']['rechazados']['filas']])

    def test_sin_cotizacion_o_cancelada_se_abre_en_la_conversacion(self):
        validacion = self.traspaso()
        fila = next(f for f in self.inicio().inicio_pagos()['filas'] if f['id'] == validacion.id)
        self.assertIn('no se sabe de qué cotización', fila['freno'])
        self.assertFalse(fila['arrastra'])
        with self.assertRaisesRegex(UserError, 'No se registró nada'):
            self.inicio().inicio_si_entro(validacion.id, 0.0)
        self.assertEqual(self.inicio().inicio_abrir(validacion.id)['params'], {'conversacion_id': self.conv.id})
        orden = self.cotizacion()
        validacion.orden_id = orden
        orden._action_cancel()
        fila = next(f for f in self.inicio().inicio_pagos()['filas'] if f['id'] == validacion.id)
        self.assertIn(f'{orden.name} se canceló', fila['freno'])

    def test_la_espera_en_palabras(self):
        self.assertEqual([espera_en_palabras(m) for m in (0.4, 25, 60, 47 * 60, 49 * 60)],
                         ['Acaba de llegar', 'Espera hace 25 min', 'Espera hace 1 h', 'Espera hace 47 h',
                          'Espera hace 2 días'])


@tagged('post_install', '-at_install')
class TestPagosEnElInicioNavegador(HttpCase, PagoCase):

    def preparar(self):
        # Sin las de otras pruebas ni de la base: lo que se mide es esta clienta.
        self.env['dcasa.pago.validacion'].search([('estado', '=', 'pendiente')]).unlink()
        self.jefa = new_test_user(self.env, login='jefa_pagos', password='jefa_pagos', name='Jefa Pagos',
                                  groups='base.group_user,dcasa_base.group_gerencia,dcasa_base.group_caja')
        orden = self.cotizacion()
        return orden, self.traspaso()

    def recorrer(self, ventana, codigo):
        self.browser_size = ventana
        self.touch_enabled = ventana.startswith('390')
        self.browser_js(INICIO, '(async () => {' + ESPERAR + codigo + "console.log('test successful');})().catch("
                        "(e) => console.error(e.message));", login='jefa_pagos')

    def test_en_el_celular_se_valida_con_dos_toques(self):
        orden, validacion = self.preparar()
        self.recorrer('390x844', """
            const pago = await esperar(() => document.querySelector('.o_dcasa_pagos .o_dcasa_pago'), 'el pago');
            exigir(!document.querySelector('.o_dcasa_pagos_vista'), 'en el celular no hay columnas');
            exigir(pago.textContent.includes('901.00'), 'el total con envío: ' + pago.textContent);
            exigir(document.documentElement.scrollWidth <= window.innerWidth + 1, 'se sale de la pantalla');
            pago.querySelector('.o_dcasa_pago_si').click();
            (await esperar(() => document.querySelector('.o_dcasa_pago_registrar'), 'confirmar')).click();
            await esperar(() => document.querySelector('.o_dcasa_pagos .o_dcasa_vacio'), 'que ya no quede ninguno');
        """)
        self.env.invalidate_all()
        self.assertEqual((validacion.estado, len(self.facturas(orden))), ('pagado', 1))

    def test_en_la_computadora_se_arrastra_y_pide_confirmar(self):
        orden, validacion = self.preparar()
        self.recorrer('1440x900', """
            (await esperar(() => document.querySelector('.o_dcasa_pagos_ver_columnas'), 'Columnas')).click();
            const tarjeta = await esperar(() => document.querySelector('.o_dcasa_pago_tarjeta[draggable="true"]'), 'tarjeta');
            const destino = document.querySelector('.o_dcasa_pagos_columna[data-columna="rechazado"]');
            const datos = new DataTransfer();
            tarjeta.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: datos }));
            await esperar(() => document.querySelector('.o_dcasa_pagos_arrastrando'), 'arrastrando');
            destino.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: datos }));
            destino.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: datos }));
            const rechazar = await esperar(() => document.querySelector('.o_dcasa_pago_rechazar'), 'que pida confirmar');
            exigir(rechazar.closest('[data-columna="rechazado"]'), 'la tarjeta espera en su columna');
            rechazar.click();
            await esperar(() => document.querySelector('[data-columna="rechazado"] .o_dcasa_pago_resuelto'), 'el rechazado');
        """)
        self.env.invalidate_all()
        self.assertEqual((validacion.estado, len(self.facturas(orden))), ('no_llego', 0))
