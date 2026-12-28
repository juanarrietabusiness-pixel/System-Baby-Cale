"""«Pagos por validar» en el Inicio (idea de D'CASA, pedida por el dueño el 2026-12-23): los mismos comprobantes de la
conversación, a un toque y con las mismas reglas de «✅ Pago correcto» y «❌ No llegó». Datos inventados."""
from unittest.mock import patch

import requests

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.pago_inicio import espera_en_palabras
from .test_pago_validacion import PagoCase

PEDIR = requests.get        # el de verdad, antes de que ``JuanCase`` lo apague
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
                        lambda i: i.inicio_abrir(validacion.id), lambda i: i.inicio_quitar(validacion.id)):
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
class TestSalirDeLaLista(PagoCase):
    """«Quitar de la lista» y lo resuelto sale solo (el dueño, 2026-12-24). Pasó con S00065, que se canceló y se rehizo
    como S00066: la tarjeta se quedaba en el Inicio."""

    def inicio(self, usuario=None):
        return self.env['dcasa.pago.validacion'].with_user(usuario or self.caja)

    def esta(self, validacion):
        return validacion.id in [f['id'] for f in self.inicio().inicio_pagos()['filas']]

    def pagar_a_mano(self, orden):
        orden = orden.sudo()
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        diario = self.env['account.journal'].sudo().search([('type', 'in', ('bank', 'cash'))], limit=1)
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=factura.ids).create({'journal_id': diario.id})._create_payments()

    def test_quitar_no_factura_no_cobra_no_escribe_y_guarda_la_foto(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        fotos, mensajes, estado = validacion.mensaje_ids.adjunto_ids, self.mensajes_del_bot(), self.conv.estado
        self.assertTrue(fotos)
        respuesta = self.inicio().inicio_quitar(validacion.id)
        self.assertIn('Se quitó de la lista', respuesta['texto'])
        self.assertFalse(self.esta(validacion))
        self.assertEqual((validacion.estado, validacion.origen, validacion.resuelta_por),
                         ('quitado', 'inicio', self.caja))
        self.assertTrue(validacion.resuelta_el, 'queda cuándo')
        self.assertIn('Caja Toque quitó', orden.message_ids[0].body)
        self.assertIn(orden.state, ('draft', 'sent'))
        self.assertFalse(self.facturas(orden))
        self.assertEqual(self.mensajes_del_bot(), mensajes, 'no se le escribe a la clienta')
        self.assertEqual(fotos.exists(), fotos)
        self.assertEqual(self.conv.estado, estado, 'quien la atiende sigue igual')
        columnas = self.inicio().inicio_pagos()
        for columna in ('validados', 'rechazados'):
            self.assertNotIn(validacion.id, [f['id'] for f in columnas[columna]['filas']])
        self.assertTrue(self.inicio().inicio_quitar(validacion.id)['repetido'], 'un segundo toque no repite nada')

    def test_se_quita_tambien_la_que_no_se_puede_validar_desde_ahi(self):
        validacion = self.traspaso()      # sin cotización
        self.inicio().inicio_quitar(validacion.id)
        self.assertEqual(validacion.estado, 'quitado')

    def test_si_manda_otro_comprobante_vuelve_a_salir(self):
        self.cotizacion()
        validacion = self.traspaso()
        self.conv.sudo().write({'estado': 'humano', 'asignada_a': self.vendedora.id})
        self.inicio().inicio_quitar(validacion.id)
        self.comprobante()
        nueva = self.conv._validacion_pendiente()
        self.assertTrue(nueva)
        self.assertNotEqual(nueva, validacion)
        self.assertTrue(self.esta(nueva))

    def test_la_cancelada_que_se_rehizo_y_se_pago_sale_sola(self):
        vieja = self.cotizacion()
        validacion = self.traspaso()
        vieja.sudo()._action_cancel()
        nueva = vieja.sudo().copy()
        self.assertTrue(self.esta(validacion), 'la nueva todavía no está pagada: sigue esperando')
        self.assertEqual(self.env['dcasa.pago.validacion']._cron_sacar_resueltos(), 0)
        self.pagar_a_mano(nueva)
        self.assertFalse(self.esta(validacion), 'ya no se pinta, sin esperar al mantenimiento')
        self.assertGreaterEqual(self.env['dcasa.pago.validacion']._cron_sacar_resueltos(), 1)
        self.assertEqual((validacion.estado, validacion.origen), ('quitado', 'sistema'))
        self.assertIn(f'{nueva.name}, ya está pagada', validacion.resultado)

    def test_la_que_ya_se_pago_por_otro_lado_sale_sola(self):
        orden = self.cotizacion()
        validacion = self.traspaso()
        self.assertTrue(self.esta(validacion))
        self.pagar_a_mano(orden)
        self.assertFalse(self.esta(validacion))
        self.env['dcasa.conversacion']._cron_mantenimiento()
        self.assertEqual(validacion.estado, 'quitado')


@tagged('post_install', '-at_install')
class TestPagosEnElInicioNavegador(HttpCase, PagoCase):

    def setUp(self):
        super().setUp()
        # ``JuanCase`` apaga ``requests.get`` para que nada salga a internet, pero Odoo lo usa para hablar con el Chrome
        # de la prueba: se deja pasar solo lo de esta máquina.
        parche = patch('requests.get', side_effect=self._solo_a_esta_maquina)
        parche.start()
        self.addCleanup(parche.stop)

    def _solo_a_esta_maquina(self, url, **kw):
        self.assertTrue(url.startswith('http://127.0.0.1:'), f'nada sale a internet en los tests: {url}')
        return PEDIR(url, **kw)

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

    def test_quitar_de_la_lista_pide_confirmar(self):
        orden, validacion = self.preparar()
        self.recorrer('390x844', """
            const pago = await esperar(() => document.querySelector('.o_dcasa_pagos .o_dcasa_pago'), 'el pago');
            pago.querySelector('.o_dcasa_pago_quitar').click();
            const si = await esperar(() => document.querySelector('.o_dcasa_pago_quitar_ya'), 'que pida confirmar');
            exigir(document.documentElement.scrollWidth <= window.innerWidth + 1, 'se sale de la pantalla');
            si.click();
            await esperar(() => document.querySelector('.o_dcasa_pagos .o_dcasa_vacio'), 'que ya no quede ninguno');
        """)
        self.env.invalidate_all()
        self.assertEqual((validacion.estado, len(self.facturas(orden))), ('quitado', 0))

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
