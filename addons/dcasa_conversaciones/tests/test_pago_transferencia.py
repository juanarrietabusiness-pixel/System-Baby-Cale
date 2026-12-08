"""Pagar por transferencia (decisión del dueño, 2026-12-04: «Transferencia: ¿Caleb puede dar los datos de la cuenta? →
Sí puede»). Primero el enlace de Yappy, como siempre; solo si la clienta no puede o no quiere pagar con Yappy, o pide
transferencia, los datos de la cuenta (o la tarjeta en la tienda en línea). El pago lo valida siempre una persona.

* Ajustes de Juan › «Datos para transferencia»: texto corto, sin enlaces y con un número de cuenta; llega al Worker en
  ``GET /config`` (``datos_transferencia``). Solo Gerencia lo cambia.
* ``datos_de_transferencia`` (Juan): los datos tal cual y, si hay una cotización abierta, su TOTAL calculado por Odoo.
  Sin datos configurados: ningún dato de cuenta, a una vendedora. No programa un recordatorio y cancela el del enlace.
* ``ver_enlace_de_pago`` los muestra; ``cambiar_datos_de_transferencia`` (Brian y MCP, solo Gerencia) es sensible: la
  tarjeta «¿Lo hago?» muestra los de ahora y los nuevos, completos, y queda en la auditoría y en el historial.

Todos los datos de cuenta de aquí son de ejemplo, inventados: no son de ningún banco ni de ninguna tienda."""
import json
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import new_test_user, tagged

from ..models import horario as H
from ..models.ajustes import MAX_DATOS_TRANSFERENCIA, numeros_de_cuenta
from .test_envios_juan import EnviosJuanCase

ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'
DATOS = 'Banco Inventado\nCuenta de ahorros\n00-11-22-333333-4\nTitular: Tienda de Prueba S.A.'
OTROS = 'Banco Inventado\nCuenta corriente\n99-88-77-666666-5\nTitular: Otra Tienda de Prueba'


@tagged('post_install', '-at_install')
class TestDatosEnAjustes(EnviosJuanCase):

    def test_solo_acepta_datos_cortos_sin_enlaces_y_con_un_numero_de_cuenta(self):
        for malo in ('Banco Inventado, cuenta de ahorros, a nombre de la tienda',   # sin número de cuenta
                     'Banco Inventado\nCuenta 1234567',                            # un número corto
                     'Yappy al 6000-0000',                                         # solo un celular
                     f'{DATOS}\nhttps://estafa.example/pagar',
                     f'{DATOS}\nvea estafa.example/pagar',
                     f'{DATOS}\n{"x" * MAX_DATOS_TRANSFERENCIA}'):
            with self.subTest(datos=malo), self.assertRaises(ValidationError):
                self.ajustes.datos_transferencia = malo
        self.ajustes.datos_transferencia = ('  Banco   Inventado \n\nCuenta de ahorros\n 00-11-22-333333-4 \n'
                                            'Titular: Tienda de Prueba S.A.  ')
        self.assertEqual(self.ajustes._datos_transferencia(), DATOS, 'cada línea sin espacios de más ni líneas vacías')
        self.assertEqual(numeros_de_cuenta(DATOS), ['0011223333334'])
        self.ajustes.datos_transferencia = False
        self.assertEqual(self.ajustes._datos_transferencia(), '')

    def test_llega_al_worker_y_esta_en_el_formulario(self):
        self.ajustes.datos_transferencia = False
        self.assertEqual(self.ajustes.como_json()['datos_transferencia'], '', 'de fábrica, vacío: una vendedora')
        self.ajustes.datos_transferencia = DATOS
        self.assertEqual(self.ajustes.como_json()['datos_transferencia'], DATOS)
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        self.assertIn('name="datos_transferencia"', vista.arch)
        self.assertTrue(self.ajustes._fields['datos_transferencia'].tracking, 'cada cambio queda en el historial')

    def test_solo_gerencia_lo_cambia(self):
        self.ajustes.datos_transferencia = DATOS
        with self.assertRaises(AccessError):
            self.ajustes.with_user(self.vendedora).write({'datos_transferencia': OTROS})
        self.assertEqual(self.ajustes._datos_transferencia(), DATOS)


@tagged('post_install', '-at_install')
class TestDatosDeTransferencia(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.enlace_pago_yappy = ENLACE
        self.ajustes.datos_transferencia = DATOS

    def transferir(self, conv=None, **argumentos):
        return self.salida('datos_de_transferencia', argumentos, conv=conv)

    def test_sin_datos_configurados_ningun_dato_de_cuenta_y_a_una_vendedora(self):
        self.ajustes.datos_transferencia = False
        self.cotizar({'codigo': 'ZZ-SOFA'})
        datos = self.transferir()
        self.assertEqual(datos['estado'], 'sin_datos')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertIn('no des ningún número de cuenta', datos['instruccion'])
        self.assertNotIn('datos', datos)
        self.assertNotIn('$', json.dumps(datos))

    def test_da_los_datos_tal_cual_y_el_total_que_calcula_odoo(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        # Sin el envío (2026-12-08: el total es siempre productos más envío): los datos sí, como hoy; el total, no.
        sin_envio = self.transferir()
        self.assertEqual((sin_envio['estado'], sin_envio['datos']), ('sin_envio', DATOS))
        self.assertIn(DATOS, sin_envio['frase_para_el_cliente'])
        self.assertNotIn('total', sin_envio)
        self.assertNotIn('$', json.dumps(sin_envio))
        self.assertIn('cotizar_envio', sin_envio['instruccion'])
        self.assertNotIn('pasar_a_vendedora', sin_envio['instruccion'])
        self.sumar(self.costa)
        datos = self.transferir()
        self.assertEqual(datos['estado'], 'listo')
        self.assertEqual(datos['datos'], DATOS)
        self.assertEqual(datos['cotizacion'], orden.name)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        frase = datos['frase_para_el_cliente']
        for dato in (datos['total_texto'], DATOS, orden.name, 'captura del comprobante'):
            self.assertIn(dato, frase)
        self.assertNotIn(ENLACE, frase, 'la transferencia no lleva el enlace de Yappy')
        self.assertNotRegex(frase.lower(), r'\b(tú|tienes|puedes|transfiere|envíanos|tu)\b', 'de usted, siempre')
        self.assertIn('sin cambiar ni un dígito', datos['instruccion'])
        self.assertIn('nunca le digas que está pagado', datos['instruccion'])
        self.assertIs(datos['envio_incluido'], True)
        self.assertNotIn('no lleva el envío', datos['instruccion'])
        aviso = self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and 'transferencia' in (m.texto or ''))
        self.assertTrue(aviso, 'el equipo ve en el hilo que se le dieron los datos')
        self.assertIn(datos['total_texto'], aviso[-1].texto)
        self.assertNotIn('precio', json.dumps(list(datos)), 'ninguna clave dice «precio» (el Worker pondría + ITBMS)')

    def test_con_el_envio_sumado_el_total_lo_incluye(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.sumar(self.costa)
        datos = self.transferir()
        self.assertIs(datos['envio_incluido'], True)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        self.assertNotIn('no lleva el envío', datos['instruccion'])

    def test_sin_cotizacion_da_los_datos_pero_ningun_total(self):
        datos = self.transferir()
        self.assertEqual(datos['estado'], 'sin_cotizacion')
        self.assertEqual(datos['datos'], DATOS)
        self.assertIn(DATOS, datos['frase_para_el_cliente'])
        self.assertNotIn('total', datos)
        self.assertNotIn('$', json.dumps(datos))
        for palabra in ('talla', 'cantidad', 'cotizar', 'el envío va siempre', 'datos_de_transferencia'):
            self.assertIn(palabra, datos['instruccion'])
        self.assertNotIn('pasar_a_vendedora', datos['instruccion'], 'no es motivo para pasar la conversación')

    def test_con_dos_cotizaciones_pregunta_cual(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.cotizacion_de_una_vendedora('ZZ-MESA')
        primera, segunda = self.ordenes()
        datos = self.transferir()
        self.assertEqual(datos['estado'], 'cual_cotizacion')
        self.assertEqual({c['numero'] for c in datos['cotizaciones']}, {primera.name, segunda.name})
        self.assertNotIn('datos', datos)
        self.assertIn('datos_de_transferencia', datos['instruccion'])
        self.envio(lugar_id=self.costa.id)      # el envío que se le dio se suma solo a la que elige
        elegida = self.transferir(cotizacion=segunda.name.lower())
        self.assertEqual((elegida['estado'], elegida['cotizacion']), ('listo', segunda.name))
        self.assertEqual(elegida['total'], round(segunda.amount_total, 2))
        self.assertEqual(self.transferir(cotizacion='S99999')['estado'], 'cotizacion_no_encontrada')

    def test_una_compra_ya_confirmada_la_cobra_una_vendedora(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        orden.sudo().action_confirm()
        datos = self.transferir()
        self.assertEqual(datos['estado'], 'ya_confirmada')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('datos', datos)

    def test_cancela_el_recordatorio_del_enlace_de_yappy_y_no_programa_otro(self):
        """El recordatorio (2026-12-02) es UNO, con el mismo enlace de Yappy: a quien dijo que no usa Yappy no se le
        recuerda con ese enlace. La transferencia no programa otro."""
        self.startPatcher(patch.object(H, 'dentro_de_horario', return_value=True))
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.costa)
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'listo')
        self.assertTrue(self.conv.recordatorio_pago_en, 'con el enlace queda programado')
        self.assertEqual(self.transferir()['estado'], 'listo')
        self.assertFalse(self.conv.recordatorio_pago_en)
        nota = self.conv.message_ids.filtered(lambda m: 'Recordatorio de pago no enviado' in (m.body or ''))
        self.assertIn('datos para transferencia', ' '.join(nota.mapped('body')))
        # Sin enlace dado antes, tampoco se programa nada.
        otra = self.conversacion('Hola', id_externo='50760000002')
        self.transferir(conv=otra)
        self.assertFalse(otra.recordatorio_pago_en)

    def test_el_enlace_de_pago_dice_que_la_transferencia_es_solo_si_no_puede_con_yappy(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.costa)
        instruccion = self.salida('enlace_de_pago', {})['instruccion']
        self.assertIn('solo si no puede o no quiere pagar con Yappy, o pide transferencia, llama a '
                      'datos_de_transferencia', instruccion)
        self.assertNotIn('No ofrezcas otras formas de pago.', instruccion)
        self.ajustes.enlace_pago_yappy = False
        sin_enlace = self.salida('enlace_de_pago', {})
        self.assertEqual(sin_enlace['estado'], 'sin_enlace')
        self.assertIn('Si pide pagar por transferencia, llama a datos_de_transferencia', sin_enlace['instruccion'])
        self.assertNotIn('datos de cuenta', sin_enlace['instruccion'])

    def test_juan_la_tiene_y_no_es_sensible(self):
        catalogo = {t['name']: t for t in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        self.assertNotEqual(catalogo['juan_datos_de_transferencia']['nivel'], 'sensible')
        self.assertNotIn('cambiar_datos_de_transferencia', catalogo)


@tagged('post_install', '-at_install')
class TestDatosDeTransferenciaPorBrian(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.duena = new_test_user(cls.env, login='ger_pago_transferencia', name='Gerencia Transferencia',
                                  groups='base.group_user,sales_team.group_sale_manager')

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.duena)

    def test_solo_gerencia_los_ve_y_los_cambia(self):
        for usuario in (self.vendedora, self.interno, self.juan):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertFalse({'ver_enlace_de_pago', 'cambiar_datos_de_transferencia'} & nombres, usuario.login)
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_datos_de_transferencia', {'datos': OTROS})['ok'])
        catalogo = {h['name']: h for h in self.brian().catalogo()}
        self.assertEqual(catalogo['cambiar_datos_de_transferencia']['nivel'], 'sensible')
        todas = self.env['brian.herramientas']._todas()
        for nombre in ('cambiar_datos_de_transferencia', 'ver_enlace_de_pago', 'juan_datos_de_transferencia'):
            self.assertLess(len(todas[nombre]['descripcion']), 260, f'{nombre}: corta, para los modelos pequeños')

    def test_ver_los_datos(self):
        self.ajustes.datos_transferencia = False
        transferencia = self.brian().ejecutar('ver_enlace_de_pago', {})['datos']['transferencia']
        self.assertEqual((transferencia['datos'], transferencia['configurados']), (None, False))
        self.assertIn('vendedora', transferencia['nota'])
        self.ajustes.datos_transferencia = DATOS
        transferencia = self.brian().ejecutar('ver_enlace_de_pago', {})['datos']['transferencia']
        self.assertEqual((transferencia['datos'], transferencia['configurados']), (DATOS, True))
        self.assertIn('Yappy', transferencia['nota'])

    def test_cambiarlos_pide_confirmacion_muestra_todo_y_queda_auditado(self):
        self.ajustes.datos_transferencia = DATOS
        propuesta = self.brian().ejecutar('cambiar_datos_de_transferencia', {'datos': OTROS})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        resumen = propuesta['resumen']
        self.assertIn(DATOS, resumen, 'la tarjeta muestra los de ahora, completos…')
        self.assertIn(OTROS, resumen, '…y los nuevos')
        self.assertIn('le pagan a quien sea su dueño', resumen)
        self.assertEqual(self.ajustes._datos_transferencia(), DATOS, 'sin confirmar, no cambia nada')
        hecho = self.brian().confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.ajustes._datos_transferencia(), OTROS)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_datos_de_transferencia'))
        self.assertIn('99-88-77-666666-5', accion.argumentos)
        nota = self.ajustes.message_ids.filtered(lambda m: 'datos para transferencia' in (m.body or ''))
        self.assertTrue(nota, 'queda en el historial de Ajustes de Juan')
        self.assertIn('por Brian', nota[0].body)
        # Los mismos datos: no cambia nada.
        mismos = self.brian().ejecutar('cambiar_datos_de_transferencia', {'datos': OTROS})
        self.assertTrue(self.brian().confirmar(mismos['accion_id'])['ok'])
        self.assertEqual(self.ajustes._datos_transferencia(), OTROS)
        # Quitarlos: la transferencia la coordina una vendedora.
        quitar = self.brian().ejecutar('cambiar_datos_de_transferencia', {'quitar': True})
        self.assertIn('ninguno (la transferencia la coordina una vendedora)', quitar['resumen'])
        self.assertTrue(self.brian().confirmar(quitar['accion_id'])['ok'])
        self.assertEqual(self.ajustes._datos_transferencia(), '')

    def test_unos_datos_que_no_sirven_no_llegan_ni_a_la_tarjeta(self):
        for malo, se_dice in (('Banco Inventado, cuenta de ahorros', 'número de cuenta'),
                              ('Yappy al 6000-0000', 'número de cuenta'),
                              (f'{DATOS}\nhttps://estafa.example/pagar', 'enlaces'),
                              ('x' * (MAX_DATOS_TRANSFERENCIA + 1), 'largos'),
                              ('', 'quitar=true')):
            with self.subTest(datos=malo):
                resultado = self.brian().ejecutar('cambiar_datos_de_transferencia', {'datos': malo})
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'))
                self.assertIn(se_dice, resultado['error'])
