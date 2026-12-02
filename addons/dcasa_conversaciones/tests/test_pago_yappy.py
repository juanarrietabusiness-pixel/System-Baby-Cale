"""Cerrar la venta por el chat con Yappy (decisión del dueño, 2026-12-02: el 95 % de las clientas paga con Yappy y casi
todas las ventas se cierran por WhatsApp).

* Ajustes de Juan › «Enlace de pago (Yappy comercial)»: solo ``https://link.yappy.com.pa/…``; llega al Worker en
  ``GET /config`` (``enlace_pago_yappy``).
* ``enlace_de_pago`` (Juan): el enlace y el TOTAL de la cotización abierta de la conversación, calculado por Odoo (con
  el envío si se sumó). Sin cotización, que la arme; sin enlace, a una vendedora.
* ``ver_enlace_de_pago`` y ``cambiar_enlace_de_pago`` (Brian y MCP, solo Gerencia): cambiarlo pide confirmación y queda
  en la auditoría y en el historial.

El enlace de las pruebas es inventado: el de la tienda lo pone Gerencia en producción."""
import json

from odoo.exceptions import ValidationError
from odoo.tests import new_test_user, tagged

from .test_envios_juan import EnviosJuanCase

ENLACE = 'https://link.yappy.com.pa/stc/PruebaInventada123'
OTRO = 'https://link.yappy.com.pa/stc/OtroInventado456'


@tagged('post_install', '-at_install')
class TestEnlaceEnAjustes(EnviosJuanCase):

    def test_solo_acepta_un_enlace_de_cobro_de_yappy(self):
        for malo in ('http://link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa', 'https://link.yappy.com.pa/',
                     'https://link.yappy.com.pa.estafa.com/stc/x', 'https://yappy.com.pa/stc/x',
                     'https://otro@link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa:8443/stc/x',
                     'https://link.yappy.com.pa/stc/x y', 'link.yappy.com.pa/stc/x', 'https://evil.com/link.yappy.com.pa'):
            with self.subTest(enlace=malo), self.assertRaises(ValidationError):
                self.ajustes.enlace_pago_yappy = malo
        self.ajustes.enlace_pago_yappy = ENLACE
        self.assertEqual(self.ajustes._enlace_pago_yappy(), ENLACE)
        self.ajustes.enlace_pago_yappy = False
        self.assertEqual(self.ajustes._enlace_pago_yappy(), '')

    def test_llega_al_worker_y_esta_en_el_formulario(self):
        self.ajustes.enlace_pago_yappy = False
        self.assertEqual(self.ajustes.como_json()['enlace_pago_yappy'], '', 'de fábrica, vacío: cobra una vendedora')
        self.ajustes.enlace_pago_yappy = f'  {ENLACE} '
        self.assertEqual(self.ajustes.como_json()['enlace_pago_yappy'], ENLACE)
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        self.assertIn('name="enlace_pago_yappy"', vista.arch)
        self.assertTrue(self.ajustes._fields['enlace_pago_yappy'].tracking, 'cada cambio queda en el historial')


@tagged('post_install', '-at_install')
class TestEnlaceDePago(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.enlace_pago_yappy = ENLACE

    def pagar(self, conv=None, **argumentos):
        return self.salida('enlace_de_pago', argumentos, conv=conv)

    def test_sin_enlace_configurado_cobra_una_vendedora(self):
        self.ajustes.enlace_pago_yappy = False
        self.cotizar({'codigo': 'ZZ-SOFA'})
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'sin_enlace')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('enlace', datos)
        self.assertNotIn('$', json.dumps(datos))

    def test_sin_cotizacion_que_confirme_y_la_arme(self):
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'sin_cotizacion')
        for palabra in ('talla', 'cantidad', 'ubicación', 'cotizar', 'agregar_envio'):
            self.assertIn(palabra, datos['instruccion'])
        self.assertNotIn('enlace', datos)
        self.assertNotIn('pasar_a_vendedora', datos['instruccion'], 'no es motivo para pasar la conversación')

    def test_da_el_enlace_y_el_total_que_calcula_odoo(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'listo')
        self.assertEqual(datos['enlace'], ENLACE)
        self.assertEqual(datos['cotizacion'], orden.name)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        self.assertIn(datos['total_texto'], datos['frase_para_el_cliente'])
        self.assertIn(ENLACE, datos['frase_para_el_cliente'])
        self.assertIn('captura del comprobante', datos['instruccion'])
        self.assertIn('ponga ese monto exacto en Yappy', datos['instruccion'])
        self.assertIn('nunca le digas que está pagado', datos['instruccion'])
        self.assertIs(datos['envio_incluido'], False)
        self.assertIn('no lleva el envío', datos['instruccion'])
        aviso = self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and 'enlace de pago' in (m.texto or ''))
        self.assertTrue(aviso, 'el equipo ve en el hilo que se le dio el enlace')
        self.assertNotIn('precio', json.dumps(list(datos)), 'ninguna clave dice «precio» (el Worker pondría + ITBMS)')

    def test_con_el_envio_sumado_el_total_lo_incluye(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        sin_envio = orden.amount_total
        self.sumar(self.costa)
        datos = self.pagar()
        self.assertIs(datos['envio_incluido'], True)
        self.assertEqual(datos['total'], round(orden.amount_total, 2))
        self.assertNotIn('no lleva el envío', datos['instruccion'])
        self.assertTrue(orden.order_line.filtered('is_delivery'))
        self.assertGreaterEqual(datos['total'], round(sin_envio, 2))

    def test_con_dos_cotizaciones_pregunta_cual(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.cotizar({'codigo': 'ZZ-MESA'})
        primera, segunda = self.ordenes()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'cual_cotizacion')
        self.assertEqual({c['numero'] for c in datos['cotizaciones']}, {primera.name, segunda.name})
        self.assertNotIn('enlace', datos)
        elegida = self.pagar(cotizacion=primera.name.lower())
        self.assertEqual((elegida['estado'], elegida['cotizacion']), ('listo', primera.name))
        self.assertEqual(elegida['total'], round(primera.amount_total, 2))
        self.assertEqual(self.pagar(cotizacion='S99999')['estado'], 'cotizacion_no_encontrada')

    def test_una_compra_ya_confirmada_la_cobra_una_vendedora(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        orden.sudo().action_confirm()
        datos = self.pagar()
        self.assertEqual(datos['estado'], 'ya_confirmada')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('enlace', datos)

    def test_la_fecha_de_entrega_solo_con_la_condicion_del_mismo_dia(self):
        """Decisión del dueño (2026-12-02): el día de llegada lo confirma una vendedora; lo único que se dice es la
        condición del mismo día que trae la base de conocimiento. Ninguna hora escrita en el código."""
        instruccion = self.envio(lugar='Costa Inventada')['instruccion']
        self.assertIn('buscar_conocimiento', instruccion)
        self.assertIn('sale hoy', instruccion)
        self.assertIn('vendedora', instruccion)
        self.assertNotRegex(instruccion, r'\d{1,2}:\d{2}|p\. m\.|mediod', 'ninguna hora a mano')

    def test_juan_la_tiene_y_no_es_sensible(self):
        catalogo = {t['name']: t for t in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        self.assertNotEqual(catalogo['juan_enlace_de_pago']['nivel'], 'sensible')
        self.assertNotIn('ver_enlace_de_pago', catalogo)
        self.assertNotIn('cambiar_enlace_de_pago', catalogo)


@tagged('post_install', '-at_install')
class TestEnlaceDePagoPorBrian(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.duena = new_test_user(cls.env, login='ger_pago_yappy', name='Gerencia Pago',
                                  groups='base.group_user,sales_team.group_sale_manager')

    def brian(self, usuario=None):
        return self.env['brian.herramientas'].with_user(usuario or self.duena)

    def test_solo_gerencia_lo_ve_y_lo_cambia(self):
        for usuario in (self.vendedora, self.interno):
            nombres = {h['name'] for h in self.brian(usuario).catalogo()}
            self.assertFalse({'ver_enlace_de_pago', 'cambiar_enlace_de_pago'} & nombres, usuario.login)
            self.assertFalse(self.brian(usuario).ejecutar('cambiar_enlace_de_pago', {'enlace': OTRO})['ok'])
        catalogo = {h['name']: h for h in self.brian().catalogo()}
        self.assertEqual(catalogo['ver_enlace_de_pago']['nivel'], 'lectura')
        self.assertEqual(catalogo['cambiar_enlace_de_pago']['nivel'], 'sensible')

    def test_ver_el_enlace(self):
        self.ajustes.enlace_pago_yappy = False
        self.assertIs(self.brian().ejecutar('ver_enlace_de_pago', {})['datos']['configurado'], False)
        self.ajustes.enlace_pago_yappy = ENLACE
        datos = self.brian().ejecutar('ver_enlace_de_pago', {})['datos']
        self.assertEqual((datos['enlace'], datos['configurado']), (ENLACE, True))

    def test_cambiarlo_pide_confirmacion_y_queda_auditado(self):
        self.ajustes.enlace_pago_yappy = ENLACE
        propuesta = self.brian().ejecutar('cambiar_enlace_de_pago', {'enlace': OTRO})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn(ENLACE, propuesta['resumen'], 'la tarjeta muestra el de ahora…')
        self.assertIn(OTRO, propuesta['resumen'], '…y el nuevo')
        self.assertEqual(self.ajustes._enlace_pago_yappy(), ENLACE, 'sin confirmar, no cambia nada')
        hecho = self.brian().confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.ajustes._enlace_pago_yappy(), OTRO)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_enlace_de_pago'))
        self.assertIn(OTRO, accion.argumentos)
        self.assertTrue(self.ajustes.message_ids.filtered(lambda m: 'enlace de pago' in (m.body or '')))
        quitar = self.brian().ejecutar('cambiar_enlace_de_pago', {'quitar': True})
        self.assertTrue(self.brian().confirmar(quitar['accion_id'])['ok'])
        self.assertEqual(self.ajustes._enlace_pago_yappy(), '')

    def test_un_enlace_que_no_es_de_yappy_no_llega_ni_a_la_tarjeta(self):
        for malo in ('https://estafa.example/pagar', 'http://link.yappy.com.pa/stc/x', 'https://link.yappy.com.pa.x.com/a'):
            with self.subTest(enlace=malo):
                resultado = self.brian().ejecutar('cambiar_enlace_de_pago', {'enlace': malo})
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'))
                self.assertIn('link.yappy.com.pa', resultado['error'])
