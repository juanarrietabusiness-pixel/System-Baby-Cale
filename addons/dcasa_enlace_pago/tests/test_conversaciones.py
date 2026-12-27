"""«Enlace de pago» desde Conversaciones y con Brian: quién puede, de quién es la venta, qué frena, qué se le escribe a
la clienta y que mandarlo dos veces seguidas no lo repite. Datos inventados."""
from unittest.mock import patch

from odoo.addons.dcasa_brian.models.registro import BrianError
from odoo.addons.dcasa_conversaciones.tests.common import JuanCase
from odoo.addons.dcasa_conversaciones.tests.test_panel_interfaz import PanelUiCase
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .test_vigencia import EnlaceVigenciaComun


@tagged('post_install', '-at_install')
class TestEnlaceDesdeElChat(EnlaceVigenciaComun, JuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preparar()

    def setUp(self):
        super().setUp()
        self.poner_existencias(5)
        self.conv = self.conversacion('Hola, quiero pagar mi pedido')
        self.conv.partner_id = self.cliente
        self.orden.user_id = self.vendedora
        self.configurar_worker()
        self.Panel = self.env['dcasa.conversacion'].with_user(self.vendedora)

    def test_lista_lo_que_se_puede_cobrar_con_sus_avisos(self):
        datos = self.Panel.ordenes_para_enlace(self.conv.id)
        (fila,) = datos['ordenes']
        self.assertEqual((fila['id'], fila['total'], fila['estado']),
                         (self.orden.id, round(self.orden.amount_total, 2), 'Cotización'))
        self.assertIn('no lleva el envío', ' '.join(fila['avisos']))
        self.cliente.email = False
        self.poner_existencias(0)
        avisos = ' '.join(self.Panel.ordenes_para_enlace(self.conv.id)['ordenes'][0]['avisos'])
        self.assertIn('no tiene correo', avisos)
        self.assertIn('Ya no alcanza en bodega: PAÑAL VIGENCIA', avisos)

    def test_copiar_saca_el_enlace_y_no_manda_nada(self):
        antes = len(self.conv.mensaje_ids)
        r = self.Panel.enlace_de_pago(self.conv.id, self.orden.id)
        self.assertIn(f'/my/orders/{self.orden.id}?access_token=', r['enlace'])
        self.assertIn('allow_payment=yes', r['enlace'])
        self.assertFalse(r['enviado'])
        self.assertEqual(len(self.conv.mensaje_ids), antes)
        self.assertTrue(self.orden.dcasa_enlace_vence)
        self.assertEqual((self.orden.require_payment, self.orden.require_signature, self.orden.prepayment_percent),
                         (True, False, 1.0), 'cobra el total, sin firma')

    def test_mandarlo_sale_por_el_chat_una_sola_vez(self):
        r = self.Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)
        self.assertTrue(r['mensaje'])
        (mensaje,) = self.conv.mensaje_ids.filtered(lambda m: r['enlace'] in (m.texto or ''))
        self.assertIn(f'Aquí puede pagar en línea su pedido {self.orden.name}', mensaje.texto)
        self.assertIn(f'${self.orden.amount_total:,.2f}', mensaje.texto)
        self.assertEqual(self.orden.state, 'sent')
        self.assertTrue(self.Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)['ya_estaba'])
        self.assertEqual(len(self.conv.mensaje_ids.filtered(lambda m: r['enlace'] in (m.texto or ''))), 1)

    def test_la_venta_tiene_que_ser_de_la_clienta_del_chat(self):
        self.conv.partner_id = self.env['res.partner'].create({'name': 'Otra Clienta Prueba'})
        with self.assertRaisesRegex(UserError, 'no es de la clienta'):
            self.Panel.enlace_de_pago(self.conv.id, self.orden.id)
        self.assertFalse(self.orden.dcasa_enlace_vence)

    def test_apagado_el_servidor_lo_rechaza(self):
        self.ajustes.enlace_linea_activo = False
        self.assertFalse(self.Panel.iniciar_panel()['bot']['enlace_pago'])
        with self.assertRaises(AccessError):
            self.Panel.enlace_de_pago(self.conv.id, self.orden.id)

    def test_lo_que_no_se_cobra_con_enlace(self):
        Reglas = self.env['dcasa.enlace.pago']
        validacion = self.env['dcasa.pago.validacion'].create({
            'conversacion_id': self.conv.id, 'partner_id': self.cliente.id, 'orden_id': self.orden.id})
        with self.assertRaisesRegex(UserError, 'ya mandó un comprobante'):
            Reglas._url(self.orden)
        self.assertFalse(Reglas._ordenes(self.cliente))
        validacion.sudo().unlink()
        self.orden.validity_date = '2020-01-01'
        with self.assertRaisesRegex(UserError, 'ya venció'):
            Reglas._url(self.orden)
        self.orden.validity_date = False
        with patch.object(type(Reglas), '_formas_de_pago', lambda *a: []), \
                self.assertRaisesRegex(UserError, 'ninguna forma de pago en línea'):
            Reglas._url(self.orden)
        self.orden._action_cancel()
        with self.assertRaisesRegex(UserError, 'cancelada'):
            Reglas._url(self.orden)

    def test_sin_pasarela_da_el_enlace_fijo_de_yappy_con_el_total(self):
        self.ajustes.enlace_pago_yappy = 'https://link.yappy.com.pa/stc/PRUEBA'
        with patch.object(type(self.env['dcasa.enlace.pago']), '_formas_de_pago', lambda *a: []):
            self.assertEqual(self.Panel.ordenes_para_enlace(self.conv.id)['ordenes'][0]['modo'], 'yappy')
            r = self.Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)
            self.assertEqual((r['modo'], r['enlace']), ('yappy', 'https://link.yappy.com.pa/stc/PRUEBA'))
            self.assertIn(f'ponga exactamente ${self.orden.amount_total:,.2f}', r['texto'])
            self.assertTrue(self.Panel.enlace_de_pago(self.conv.id, self.orden.id, enviar=True)['ya_estaba'])
        self.assertFalse(self.orden.dcasa_enlace_vence, 'el fijo no tiene reloj')

    def test_sin_nada_con_que_cobrar_no_sale_el_boton(self):
        self.ajustes.enlace_pago_yappy = False
        self.env['payment.provider'].search([]).write({'state': 'disabled'})
        self.assertFalse(self.Panel.iniciar_panel()['bot']['enlace_pago'])

    def test_brian_lo_saca_y_no_lo_manda(self):
        Brian = self.env['brian.herramientas'].with_user(self.vendedora)
        antes = len(self.conv.mensaje_ids)
        r = Brian._h_sacar_enlace_de_pago_en_linea(self.orden.name.lower())
        self.assertIn('/my/orders/', r['enlace'])
        self.assertIn(r['enlace'], r['mensaje_para_la_clienta'])
        self.assertEqual(len(self.conv.mensaje_ids), antes)
        with self.assertRaises(BrianError):
            Brian._h_sacar_enlace_de_pago_en_linea('S99999999')

    def test_el_enlace_de_tarjeta_del_asistente_no_sale_vencido(self):
        Brian = self.env['brian.herramientas']
        Brian._j_enlace_del_portal(self.orden)
        self.assertFalse(self.orden.dcasa_enlace_vence, 'sin enlace con reloj, todo como antes')
        self.sacar_enlace()
        self.orden.dcasa_enlace_vence = '2020-01-01 00:00:00'
        Brian._j_enlace_del_portal(self.orden)
        self.assertFalse(self.orden._dcasa_enlace_vencido())


@tagged('post_install', '-at_install')
class TestEnlaceEnElNavegador(EnlaceVigenciaComun, PanelUiCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preparar()

    def test_se_saca_y_se_manda_desde_la_caja(self):
        self.poner_existencias(5)
        self.datos_de_ejemplo()
        self.karen.partner_id = self.cliente
        self.orden.user_id = self.vendedora
        self.navegador("""
(async () => {
    await abrirConversacion("Mara Vigencia");   // la fila lleva el nombre de la clienta ya enlazada
    const boton = await esperar(() => document.querySelector(".o_dcj_herramienta_pago:not([disabled])"), "el botón");
    boton.click();
    (await esperar(() => document.querySelector(".o_dcj_enlace_copiar"), "la ventana")).click();
    const campo = await esperar(() => document.querySelector(".o_dcj_enlace_pago textarea"), "el enlace a la vista");
    if (!campo.value.includes("/my/orders/")) { throw new Error("no es el enlace de la página del pedido"); }
    const ventana = document.querySelector(".o_dcj_enlace_pago");
    if (!ventana.textContent.includes("no lleva el envío")) { throw new Error("falta el aviso del envío"); }
    document.querySelector(".o_dcj_enlace_mandar").click();
    await esperar(() => !document.querySelector(".o_dcj_enlace_pago"), "que la ventana se cierre");
    await esperar(() => aqui(".o_dcj_burbuja", "Aquí puede pagar en línea"), "el mensaje en el hilo");
    console.log("test successful");
})().catch((e) => console.error(e.message));""")
        self.assertEqual(len(self.al_worker('/odoo/enviar')), 1)
        self.assertEqual(self.orden.state, 'sent')
