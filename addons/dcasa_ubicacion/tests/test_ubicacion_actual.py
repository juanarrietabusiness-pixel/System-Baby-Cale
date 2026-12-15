"""La ubicación de antes y la de ahora (2026-12-02). Clientas con un punto guardado de una compra en la web dijeron «no
estoy allá… envíenlo a mi ubicación actual» y «me mudé y quiero saber cuánto cuesta el envío»: Juan cotizó (y pasó a
una vendedora) con la dirección de antes. Ahora un punto de antes se le confirma primero, sin precio ni vendedora, y
solo con su sí se cotiza. Y el destino del envío se nombra con SU zona, no con el lugar de la tabla que pone el precio,
que puede ser un sitio conocido («Envío a Basílica Menor Don Bosco (Calidonia, Panamá): $4»)."""
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_conversaciones.tests.test_api import ApiCase
from odoo.addons.dcasa_conversaciones.tests.test_cotizacion_automatica import PDF_DE_PRUEBA, RENDER
from odoo.addons.dcasa_envios.tests.common import importar
from odoo.tests import new_test_user, tagged

from ..models.enlace import HORAS_PUNTO_DE_ESTE_CHAT
from .common import CERCA, UbicacionCase

# Junto al «Hospital del Ejemplo» del fixture (un lugar conocido): él pone el precio; la barriada más cercana es
# «Villa Prueba II».
EN_EL_HOSPITAL = (8.90211, -79.80211)
SU_ZONA = 'Villa Prueba II, La Chorrera'


class CotizarComoJuan(UbicacionCase):

    def setUp(self):
        super().setUp()
        self.conv = self.conversacion(id_externo='50761230040')
        self.ficha = self.conv.partner_id

    def cotizar(self, **argumentos):
        """``cotizar_envio`` como lo llama la API de Juan (el usuario técnico, con la auditoría de Brian)."""
        resultado = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=self.conv.id).ejecutar('juan_cotizar_envio', argumentos, canal='juan')
        self.assertTrue(resultado.get('ok'), resultado)
        return resultado['datos']

    def punto_de_antes(self, dias=30):
        """Un punto de una compra de hace ``dias`` días (en la web): no es de esta conversación."""
        self.ficha._dcasa_poner_ubicacion(*CERCA, 'gps', precision=10)
        self.ficha.sudo().write({'dcasa_ubic_fecha': fields.Datetime.now() - timedelta(days=dias)})


@tagged('post_install', '-at_install')
class TestUbicacionDeAntes(CotizarComoJuan):

    def test_un_punto_de_antes_se_confirma_primero_sin_precio_ni_vendedora(self):
        self.punto_de_antes()
        datos = self.cotizar()
        self.assertEqual(datos['estado'], 'confirmar_ubicacion')
        self.assertEqual(datos['ubicacion_guardada'], SU_ZONA, 'la barriada y el distrito, nunca la dirección')
        texto = json.dumps(datos, ensure_ascii=False)
        self.assertNotIn('$', texto, 'todavía sin precio')
        self.assertNotIn('pasar_a_vendedora', texto, 'preguntar a dónde va no es motivo para pasar la conversación')
        self.assertNotIn('8.90', texto)
        self.assertIn('confirmada=true', datos['instruccion'])
        self.assertIn('se mudó', datos['instruccion'])
        self.assertIn('barriada o sector', datos['instruccion'], 'si se mudó: primero la barriada, por texto')
        self.assertFalse(self.conv.dcasa_ubic_confirmada_el)

    def test_con_su_si_cotiza_con_ese_punto_y_no_vuelve_a_preguntar(self):
        self.punto_de_antes()
        datos = self.cotizar(confirmada=True)
        self.assertEqual(datos['estado'], 'precio')
        self.assertIs(datos['por_ubicacion'], True)
        self.assertEqual(datos['lugar']['lugar_id'], self.villa.id)
        self.assertEqual(datos['zona_de_entrega'], SU_ZONA)
        self.assertEqual(self.conv.dcasa_ubic_confirmada_para_id, self.ficha)
        self.assertTrue(self.conv.dcasa_ubic_confirmada_el)
        self.assertEqual(self.cotizar()['estado'], 'precio', 'ya lo confirmó en este chat: no se le pregunta otra vez')
        # Los modelos pequeños mandan «true» como texto: también vale (``coercer``).
        self.conv.sudo().write({'dcasa_ubic_confirmada_el': False, 'dcasa_ubic_confirmada_para_id': False})
        self.assertEqual(self.cotizar(confirmada='true')['estado'], 'precio')

    def test_la_confirmacion_vence_y_un_punto_nuevo_no_se_pregunta(self):
        self.punto_de_antes()
        self.cotizar(confirmada=True)
        self.conv.sudo().dcasa_ubic_confirmada_el = fields.Datetime.now() - timedelta(
            hours=HORAS_PUNTO_DE_ESTE_CHAT + 1)
        self.assertEqual(self.cotizar()['estado'], 'confirmar_ubicacion', 'otro día, otra compra: se pregunta de nuevo')
        # La que comparte ahora (el clip, el enlace) es de este chat: se cotiza sin preguntar.
        self.ficha._dcasa_poner_ubicacion(*CERCA, 'whatsapp')
        self.assertEqual(self.cotizar()['estado'], 'precio')

    def test_la_confirmacion_es_de_esa_direccion(self):
        self.punto_de_antes()
        otra = self.env['res.partner'].create({'name': 'Otra casa', 'parent_id': self.ficha.id, 'type': 'delivery'})
        self.conv.sudo().write({'dcasa_ubic_confirmada_el': fields.Datetime.now(),
                                'dcasa_ubic_confirmada_para_id': otra.id})
        self.assertEqual(self.cotizar()['estado'], 'confirmar_ubicacion', 'confirmó otra dirección, no esta')
        self.conv.sudo().dcasa_ubic_confirmada_para_id = self.ficha
        self.assertTrue(self.conv._dcasa_ubic_punto_de_este_chat(self.ficha))
        # Un punto de hace una hora (la web de hoy) es de este chat aunque no lo haya confirmado.
        self.conv.sudo().write({'dcasa_ubic_confirmada_el': False, 'dcasa_ubic_confirmada_para_id': False})
        self.ficha.sudo().dcasa_ubic_fecha = fields.Datetime.now() - timedelta(hours=1)
        self.assertTrue(self.conv._dcasa_ubic_punto_de_este_chat(self.ficha))
        self.ficha.sudo().dcasa_ubic_fecha = fields.Datetime.now() - timedelta(hours=HORAS_PUNTO_DE_ESTE_CHAT + 1)
        self.assertFalse(self.conv._dcasa_ubic_punto_de_este_chat(self.ficha))

    def test_sin_punto_guardado_el_si_no_inventa_nada(self):
        datos = self.cotizar(confirmada=True)
        self.assertEqual(datos['estado'], 'sin_ubicacion')
        self.assertFalse(self.conv.dcasa_ubic_confirmada_el)

    def test_con_un_lugar_escrito_no_se_pregunta_por_el_punto(self):
        self.punto_de_antes()
        # Lo escrito sí se confirma (2026-12-14): «¿El envío es para …?», sin precio, y con su «sí» el precio.
        pregunta = self.cotizar(lugar='Villa Prueba II')
        self.assertEqual(pregunta['estado'], 'confirmar_lugar')
        self.assertNotIn('$', json.dumps(pregunta, ensure_ascii=False))
        datos = self.cotizar(lugar_id=pregunta['lugar']['lugar_id'], lugar_confirmado=True)
        self.assertEqual(datos['estado'], 'precio')
        self.assertNotIn('zona_de_entrega', datos, 'lo que escribió se nombra como lo escribió')
        self.assertFalse(self.conv.dcasa_ubic_confirmada_el)

    def test_el_punto_guardado_y_confirmado_no_pasa_por_confirmar_lugar(self):
        """El punto de la clienta no es una suposición (2026-12-14): con su «sí» a la ubicación de antes, el precio
        sale enseguida, sin «¿El envío es para …?», y ese lugar queda como el confirmado."""
        self.punto_de_antes()
        datos = self.cotizar(confirmada=True)
        self.assertEqual(datos['estado'], 'precio')
        self.assertEqual(self.conv.envio_eleccion['confirmado']['lugar_id'], self.villa.id)
        # Volver a cotizar ese mismo lugar (por su lugar_id) tampoco pregunta.
        self.assertEqual(self.cotizar(lugar_id=self.villa.id)['estado'], 'precio')

    def test_no_es_ninguno_no_usa_el_punto_guardado(self):
        self.punto_de_antes()
        datos = self.cotizar(no_es_ninguno=True)
        self.assertEqual(datos['estado'], 'pedir_ubicacion', 'por WhatsApp: su ubicación de ahora')
        self.assertNotIn('$', json.dumps(datos, ensure_ascii=False))

    def test_confirmada_esta_en_el_esquema_de_juan(self):
        catalogo = {t['name']: t for t in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        propiedad = catalogo['juan_cotizar_envio']['input_schema']['properties']['confirmada']
        self.assertEqual(propiedad['type'], 'boolean')
        self.assertIn('se mudó', propiedad['description'])


@tagged('post_install', '-at_install')
class TestDestinoConSuZona(CotizarComoJuan):

    def test_un_lugar_conocido_pone_el_precio_pero_el_destino_es_su_barriada(self):
        hospital = self.env['dcasa.envio.lugar'].search([('name', '=', 'Hospital del Ejemplo')])
        self.ficha._dcasa_poner_ubicacion(*EN_EL_HOSPITAL, 'whatsapp')
        self.assertEqual(self.ficha.dcasa_ubic_lugar_id, hospital)
        datos = self.cotizar()
        self.assertEqual(datos['estado'], 'precio')
        escrito = self.cotizar(lugar_id=hospital.id)
        self.assertEqual((datos['envio_normal'], datos['envio_normal_texto']),
                         (escrito['envio_normal'], escrito['envio_normal_texto']), 'el precio no cambia')
        self.assertEqual(datos['promocion'], escrito['promocion'], 'la promoción tampoco')
        frase = datos['frase_para_el_cliente']
        self.assertIn(SU_ZONA, frase)
        self.assertNotIn('Hospital', frase)
        self.assertIn('Hospital del Ejemplo', escrito['frase_para_el_cliente'], 'lo escrito, como siempre')
        self.assertEqual(datos['lugar'], {'lugar_id': hospital.id, 'nombre': SU_ZONA, 'zona': escrito['lugar']['zona']})
        self.assertEqual(datos['zona_de_entrega'], SU_ZONA)
        # La guardia del Worker deja nombrar su zona (si no, «lugarNoCotizado» rechazaba la frase).
        (lugar,) = datos['respaldo_envio']['lugares']
        for nombre in ('Villa Prueba II', 'La Chorrera', 'Hospital del Ejemplo'):
            self.assertIn(nombre, lugar['nombres'])
        self.assertEqual({k: v for k, v in lugar.items() if k != 'nombres'},
                         {k: v for k, v in escrito['respaldo_envio']['lugares'][0].items() if k != 'nombres'})

    def test_agregar_envio_vuelve_a_nombrar_su_zona(self):
        """``agregar_envio`` solo recibe el lugar_id: si su precio salió de la ubicación, la frase nombra su zona."""
        self.startPatcher(patch(RENDER, return_value=PDF_DE_PRUEBA))     # sin wkhtmltopdf: el PDF de mentira
        hospital = self.env['dcasa.envio.lugar'].search([('name', '=', 'Hospital del Ejemplo')])
        self.ficha._dcasa_poner_ubicacion(*EN_EL_HOSPITAL, 'whatsapp')
        Herramientas = self.env['brian.herramientas']
        self.cotizar()
        previa = Herramientas._j_envio_cotizacion_previa(self.conv, hospital.id)
        self.assertEqual((previa['por_ubicacion'], previa['zona_de_entrega']), (True, SU_ZONA))
        self.assertTrue(Herramientas._j_envio_cotizado_en_la_conversacion(self.conv, hospital.id))
        de_la_conversacion = self.env._('Conversación %s', self.conv.name or self.conv.id_externo)
        orden = self.env['sale.order'].sudo().create({
            'partner_id': self.ficha.id, 'origin': de_la_conversacion,
            'order_line': [(0, 0, {'product_id': self.env['product.product'].sudo().create(
                {'name': 'ZZUB Pañales', 'list_price': 20.0, 'sale_ok': True}).id, 'product_uom_qty': 1})]})
        resultado = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=self.conv.id).ejecutar(
                'juan_agregar_envio', {'lugar_id': hospital.id, 'con_pdf': True}, canal='juan')
        self.assertTrue(resultado.get('ok'), resultado)
        datos = resultado['datos']
        self.assertTrue(datos['sumado'], datos)
        self.assertTrue(datos['resumen_para_el_cliente'], 'el resumen corto va siempre (1.1)')
        self.assertTrue(datos['documento'], 'si lo pide (con_pdf), el PDF se vuelve a armar con el envío')
        self.assertIn(orden.name, datos['frase_para_el_cliente'])
        self.assertIn(SU_ZONA, datos['frase_para_el_cliente'])
        self.assertNotIn('Hospital', datos['frase_para_el_cliente'])
        self.assertIn('Villa Prueba II', datos['respaldo_envio']['lugares'][0]['nombres'])


@tagged('post_install', '-at_install')
class TestTiendaUsarMiUbicacion(ApiCase):
    """«Usar mi ubicación» del chat de la tienda (contrato §4): las coordenadas se cambian por el lugar más cercano y no
    siguen; el destino se nombra con la zona del punto."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        gerencia = new_test_user(cls.env, login='ger_ubic_tienda', name='Gerencia Ubicación Tienda',
                                 groups='base.group_user,dcasa_base.group_gerencia')
        importar(cls.env, gerencia)
        cls.env['dcasa.envio.tarifa'].search([], limit=1).with_user(gerencia).action_aprobar()

    def test_junto_a_un_lugar_conocido_el_destino_es_la_barriada(self):
        respuesta = self.post('herramienta', {'nombre': 'cotizar_envio', 'origen': 'tienda',
                                              'argumentos': {'lat': EN_EL_HOSPITAL[0], 'lon': EN_EL_HOSPITAL[1]}})
        self.assertEqual(respuesta.status_code, 200)
        resultado = respuesta.json()['resultado']
        self.assertEqual(resultado['estado'], 'precio')
        self.assertIs(resultado['por_ubicacion'], True)
        self.assertIn(SU_ZONA, resultado['frase_para_el_cliente'])
        self.assertNotIn('Hospital', resultado['frase_para_el_cliente'])
        self.assertEqual(resultado['lugar']['nombre'], SU_ZONA)
        self.assertNotIn('8.902', json.dumps(resultado), 'las coordenadas no vuelven')
