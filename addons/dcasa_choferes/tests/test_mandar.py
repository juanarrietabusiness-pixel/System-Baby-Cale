"""«Mandar al chofer» (tanda 5, 2026-12-11): de fábrica, un pedido listo y pagado NO aparece solo en la lista del
chofer: aparece cuando quien reparte o Gerencia lo manda. Con un solo chofer con PIN queda asignado a él; si
falta algo, se dice qué en palabras sencillas; el aviso por WhatsApp es solo un enlace con un texto fijo (sin nada
de la clienta, ni dinero, ni dirección); mandar dos veces no repite nada; y el chofer sigue sin ver facturas, chats,
ventas ni saldo."""
import re
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from .common import CELULAR_LUIS, PIN, ChoferesComun
from .test_rutas import LISTA


@tagged('post_install', '-at_install')
class TestMandarAlChofer(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = 'zona'           # el modo de fábrica (el común parte de «todos»)

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def mandar(self, pedido=None, usuario=None):
        return self.Entrega.with_user(usuario or self.zona)._mandar_orden(pedido or self.pedido_envio)

    def con_un_solo_chofer(self):
        self.mario.write({'estado': 'suspendido'})
        return self.luis

    def entrega_del(self, pedido=None):
        return self.Entrega.search([('order_id', '=', (pedido or self.pedido_envio).id)])

    def texto_del_enlace(self, enlace):
        consulta = parse_qs(urlparse(enlace).query)
        return consulta['phone'][0], unquote(consulta['text'][0])

    # -- el modo ----------------------------------------------------------------------------------------------------

    def test_de_fabrica_solo_se_ofrece_lo_que_manda_la_zona(self):
        valores = self.env['dcasa.chofer.ajustes'].default_get(['modo_ofrecer', 'orden_lista',
                                                                'mandar_asigna_si_hay_uno'])
        self.assertEqual(valores, {'modo_ofrecer': 'zona', 'orden_lista': 'zona_antiguo',
                                   'mandar_asigna_si_hay_uno': True})
        self.ajustes.unlink()
        self.assertEqual(self.env['dcasa.chofer.ajustes']._modo_ofrecer_vigente(), 'zona',
                         'sin ficha vale el de fábrica')
        self.assertEqual(self.env['dcasa.chofer.ajustes']._orden_lista_vigente(), 'zona_antiguo')

    def test_en_modo_zona_la_sincronia_no_ofrece_nada_por_su_cuenta(self):
        self.sincronizar()
        self.assertFalse(self.entrega_del(), 'el pedido está listo y pagado, pero nadie lo mandó')
        self.assertFalse(self.Entrega.search([]))
        self.Entrega._cron_sincronizar()
        self.assertFalse(self.Entrega.search([]))

    def test_en_modo_todos_todo_queda_como_era(self):
        self.ajustes.modo_ofrecer = 'todos'
        self.sincronizar()
        entrega = self.entrega_del()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(entrega.mandada_el)

    def test_lo_que_ya_estaba_disponible_no_se_retira_al_pasar_a_modo_zona(self):
        self.ajustes.modo_ofrecer = 'todos'
        entrega = self.disponible()
        self.ajustes.modo_ofrecer = 'zona'
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')

    def test_una_pendiente_solo_se_ofrece_sola_si_ya_la_habian_mandado(self):
        self.ajustes.modo_ofrecer = 'todos'
        manda, no_manda = self.disponible(), self.disponible(self.entrega_flete)
        for entrega in (manda, no_manda):
            entrega._transicion('pendiente', 'disponible', tipo='espera', origen='sistema')
        manda.sudo().mandada_el = '2026-12-11 12:00:00'
        self.ajustes.modo_ofrecer = 'zona'
        self.sincronizar()
        self.assertEqual((manda.estado, no_manda.estado), ('disponible', 'pendiente'))

    # -- mandar -----------------------------------------------------------------------------------------------------

    def test_con_dos_choferes_se_ofrece_a_todos_y_se_avisa_a_cada_uno(self):
        resultado = self.mandar()
        entrega = self.entrega_del()
        self.assertEqual((entrega.estado, entrega.mandada_por_id), ('disponible', self.zona))
        self.assertTrue(entrega.mandada_el)
        self.assertEqual([e['numero'] for e in resultado['mandadas']], [entrega.name])
        self.assertEqual(resultado['ya_estaban'], [])
        self.assertIn('Listo.', resultado['mensaje'])
        self.assertEqual({a['chofer'] for a in resultado['avisos']}, {'Luis Inventado', 'Mario Inventado'})
        libro = self.libro(entrega)
        self.assertEqual(libro[0], ('ofrece', False, 'disponible', 'sistema'))
        self.assertEqual(libro[-1], ('manda', 'disponible', 'disponible', 'zona'))
        self.assertEqual(entrega.evento_ids[-1].usuario_id, self.zona)
        notas = self.pedido_envio.message_ids.filtered(lambda m: 'la mandó' in (m.body or ''))
        self.assertEqual(len(notas), 1, 'queda una nota en la venta')

    def test_con_un_solo_chofer_con_pin_queda_asignado_a_el(self):
        luis = self.con_un_solo_chofer()
        resultado = self.mandar()
        entrega = self.entrega_del()
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', luis))
        self.assertEqual(self.libro(entrega), [('ofrece', False, 'disponible', 'sistema'),
                                               ('manda', 'disponible', 'disponible', 'zona'),
                                               ('asigna', 'disponible', 'tomada', 'zona')])
        self.assertIn('quedó con Luis Inventado', resultado['mensaje'])
        self.assertEqual([a['chofer'] for a in resultado['avisos']], ['Luis Inventado'])

    def test_con_un_solo_chofer_y_el_ajuste_apagado_solo_se_le_ofrece(self):
        self.con_un_solo_chofer()
        self.ajustes.mandar_asigna_si_hay_uno = False
        resultado = self.mandar()
        entrega = self.entrega_del()
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False))
        self.assertIn('está en la lista de los choferes', resultado['mensaje'])
        self.assertEqual([a['chofer'] for a in resultado['avisos']], ['Luis Inventado'])

    def test_quien_no_tiene_pin_o_esta_suspendido_no_cuenta(self):
        carlos = self.env['dcasa.chofer'].create({'name': 'Carlos Inventado', 'celular': '6000-3333'})   # sin PIN
        self.mario.write({'estado': 'suspendido'})
        self.assertEqual(self.Entrega._choferes_que_cuentan(), self.luis)
        self.assertNotIn(carlos, self.Entrega._choferes_que_cuentan())
        self.mandar()
        self.assertEqual(self.entrega_del().chofer_id, self.luis, 'Carlos no tiene PIN: todavía no cuenta')
        carlos._guardar_pin(PIN)
        self.assertEqual(self.Entrega._choferes_que_cuentan(), self.luis | carlos)

    def test_mandar_dos_veces_no_repite_nada(self):
        self.con_un_solo_chofer()
        primera = self.mandar()
        entrega = self.entrega_del()
        libro, eventos = self.libro(entrega), self.Evento.search_count([])
        segunda = self.mandar()
        self.assertEqual(self.libro(entrega), libro)
        self.assertEqual(self.Evento.search_count([]), eventos)
        self.assertEqual(len(self.entrega_del()), 1)
        self.assertEqual((segunda['mandadas'], [e['numero'] for e in segunda['ya_estaban']]), ([], [entrega.name]))
        self.assertIn('Ya estaba mandada.', segunda['mensaje'])
        self.assertTrue(primera['mandadas'])

    def test_las_faltas_se_dicen_con_palabras_sencillas(self):
        casos = {
            'abono': (self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio, pago=0.6)[0],
                      'abono'),
            'sin pago': (self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio, pago=0)[0],
                         'pago todavía no está validado'),
            'sin salida lista': (self.venta(self.cliente_envio, [(self.zapatera, 1)], metodo=self.metodo_envio)[0],
                                 'todavía no está lista'),
            'retiro en tienda': (self.pedido_retiro, 'para retirar'),
            'sin método de entrega': (self.pedido_sin, 'ponle su método de entrega'),
        }
        for nombre, (pedido, frase) in casos.items():
            with self.subTest(nombre):
                with self.assertRaises(UserError) as error:
                    self.mandar(pedido)
                self.assertIn('No se puede mandar todavía.', str(error.exception))
                self.assertIn(frase, str(error.exception))
                self.assertFalse(self.entrega_del(pedido), 'no se creó nada')

    def test_sin_ningun_chofer_con_pin_dice_que_falta(self):
        self.luis.write({'estado': 'suspendido'})
        self.mario.write({'estado': 'suspendido'})
        with self.assertRaises(UserError) as error:
            self.mandar()
        self.assertIn('ficha activa y PIN', str(error.exception))
        self.assertFalse(self.entrega_del())

    def test_una_venta_sin_confirmar_no_se_manda(self):
        borrador = self.env['sale.order'].create({'partner_id': self.cliente_envio.id})
        with self.assertRaises(UserError) as error:
            self.mandar(borrador)
        self.assertIn('todavía no está confirmada', str(error.exception))

    def test_no_se_vuelve_a_mandar_sola_una_que_ya_tuvo_su_viaje(self):
        self.con_un_solo_chofer()
        self.mandar()
        entrega = self.entrega_del()
        entrega._marcar(self.luis, 'no_estuvo', nota='No contestaron')
        with self.assertRaises(UserError) as error:
            self.mandar()
        self.assertIn('Volver a ofrecer', str(error.exception))
        self.assertEqual(entrega.estado, 'no_estuvo')

    def test_solo_gerencia_y_la_zona_mandan(self):
        for usuario in (self.vend, self.vend_solo_suyo, self.bodeguero, self.caja, self.portal, self.sin_rol):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.mandar(usuario=usuario)
            with self.subTest('botón de la venta', usuario=usuario.login), self.assertRaises(AccessError):
                self.pedido_envio.with_user(usuario).action_dcasa_mandar_al_chofer()
        self.assertFalse(self.entrega_del())
        self.mandar(usuario=self.ger)
        self.assertEqual(self.entrega_del().evento_ids[-1].origen, 'gerencia')

    def test_un_error_raro_no_deja_nada_a_medias_ni_toca_la_venta(self):
        antes = (self.pedido_envio.state, self.entrega_envio.state)
        with patch.object(type(self.Entrega), '_crear_de', side_effect=RuntimeError('se cayó')), \
                mute_logger('odoo.addons.dcasa_choferes.models.mandar'):
            with self.assertRaises(UserError) as error:
                self.mandar()
        self.assertIn('No se cambió nada', str(error.exception))
        self.assertNotIn('se cayó', str(error.exception), 'el error técnico no se le enseña a quien trabaja')
        self.assertFalse(self.entrega_del())
        self.assertEqual((self.pedido_envio.state, self.entrega_envio.state), antes)

    def test_mandar_no_toca_ni_el_pago_ni_la_factura_ni_el_inventario(self):
        factura = self.pedido_envio.invoice_ids
        antes = (factura.amount_residual, factura.payment_state, factura.state, self.entrega_envio.state,
                 self.existencia(self.cama), self.env['account.payment'].search_count([]),
                 self.env['account.move'].search_count([]))
        self.con_un_solo_chofer()
        self.mandar()
        despues = (factura.amount_residual, factura.payment_state, factura.state, self.entrega_envio.state,
                   self.existencia(self.cama), self.env['account.payment'].search_count([]),
                   self.env['account.move'].search_count([]))
        self.assertEqual(antes, despues)

    def test_el_boton_de_la_venta_dice_que_quedo(self):
        self.con_un_solo_chofer()
        accion = self.pedido_envio.with_user(self.zona).action_dcasa_mandar_al_chofer()
        self.assertEqual(accion['tag'], 'display_notification')
        self.assertIn('quedó con Luis Inventado', accion['params']['message'])
        vista = self.env['sale.order'].with_user(self.zona).get_view(view_type='form')['arch']
        self.assertIn('action_dcasa_mandar_al_chofer', vista)
        # Desde el 19 dic 2026 el botón se esconde con «dcasa_puede_mandar» (la vendedora lo ve solo con su ajuste).
        self.assertFalse(self.pedido_envio.with_user(self.vend).dcasa_puede_mandar, 'solo quien reparte y Gerencia')

    # -- el aviso por WhatsApp --------------------------------------------------------------------------------------

    def test_el_aviso_de_whatsapp_es_un_enlace_con_un_texto_fijo(self):
        luis = self.con_un_solo_chofer()
        resultado = self.mandar()
        entrega = self.entrega_del()
        telefono, texto = self.texto_del_enlace(resultado['avisos'][0]['enlace'])
        self.assertEqual(telefono, '507' + re.sub(r'\D', '', luis.celular))
        self.assertEqual(
            texto, f'Hola Luis, hay un pedido nuevo en el sistema: {entrega.name}, zona {entrega._zona_txt()}.')
        self.assertTrue(entrega._zona_txt())
        # Nada de la clienta, de su teléfono, de la dirección, de la venta ni dinero.
        for secreto in (self.pedido_envio.name, 'CLIENTE DE PRUEBA', '6000-0001', '60000001', 'Calle de prueba',
                        'Casa verde', 'Rosa', *self.sentinelas_de_dinero_y_venta().values()):
            self.assertNotIn(secreto, texto)
        self.assertEqual(resultado['avisos'][0]['numeros'], [entrega.name])

    def test_el_boton_de_la_entrega_abre_el_enlace_sin_enviar_nada(self):
        self.con_un_solo_chofer()
        self.mandar()
        entrega = self.entrega_del()
        mensajes, correos = self.env['dcasa.mensaje'].search_count([]), self.env['mail.mail'].search_count([])
        accion = entrega.with_user(self.zona).action_avisar_whatsapp()
        self.assertEqual((self.env['dcasa.mensaje'].search_count([]), self.env['mail.mail'].search_count([])),
                         (mensajes, correos), 'solo da el enlace: no manda ni anota ningún mensaje')
        self.assertEqual((accion['type'], accion['target']), ('ir.actions.act_url', 'new'))
        self.assertTrue(accion['url'].startswith('https://api.whatsapp.com/send?phone=507'))
        for usuario in (self.vend, self.portal, self.bodeguero):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                entrega.with_user(usuario).action_avisar_whatsapp()

    def test_sin_chofer_asignado_el_boton_de_avisar_dice_por_donde(self):
        self.mandar()
        with self.assertRaises(UserError) as error:
            self.entrega_del().with_user(self.zona).action_avisar_whatsapp()
        self.assertIn('Mandar al chofer', str(error.exception))

    def test_un_celular_que_no_sirve_para_whatsapp_no_da_enlace(self):
        self.con_un_solo_chofer()
        self.luis.sudo().write({'celular': '6000-1111'})
        with patch('odoo.addons.dcasa_ubicacion.motor.casa.numero_whatsapp', return_value=''):
            resultado = self.mandar()
        self.assertEqual(resultado['avisos'], [])
        self.assertNotIn('Avísale por WhatsApp', resultado['mensaje'])

@tagged('post_install', '-at_install')
class TestLaListaDelChoferConElModo(ChoferesComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = 'zona'
        self.cookies = {}

    def lista(self):
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': CELULAR_LUIS, 'pin': PIN},
                      allow_redirects=False)
        return self.url_open(LISTA).text

    def test_en_modo_zona_el_pedido_no_sale_en_la_lista_hasta_que_lo_mandan(self):
        pagina = self.lista()
        self.assertNotIn('ENT-', pagina)
        self.assertIn('No hay pedidos disponibles ahora', pagina)
        self.env['dcasa.chofer.entrega'].with_user(self.zona)._mandar_orden(self.pedido_envio)
        self.env.flush_all()
        pagina = self.lista()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertIn(entrega.name, pagina)

    def test_la_lista_dice_cuando_llego_y_las_piezas_y_nada_de_dinero(self):
        self.ajustes.modo_ofrecer = 'todos'
        entrega = self.disponible()
        pagina = self.lista()
        self.assertRegex(pagina, r'llegó (ahora|hace \d+ min)')
        self.assertIn('3 piezas', pagina)                      # 2 camas y una mesa
        self.assertIn('Barrio Inventado', pagina)
        self.assertIn('12,5 km', pagina)
        for nombre, secreto in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(secreto, pagina, nombre)
        for palabra in ('factura', 'Factura', 'saldo', 'chat', 'vendedora', 'CLIENTE DE PRUEBA', '$',
                        'Calle de prueba'):
            self.assertNotIn(palabra, pagina)
        self.assertIn(entrega.name, pagina)

    def test_el_orden_de_la_lista_sigue_el_ajuste(self):
        self.ajustes.modo_ofrecer = 'todos'
        envio, flete = self.disponible(), self.disponible(self.entrega_flete)
        self.assertEqual(self.ajustes.orden_lista, 'zona_antiguo', 'de fábrica: por zona, el más antiguo primero')
        envio.sudo().disponible_desde = '2026-12-11 10:00:00'
        flete.sudo().disponible_desde = '2026-12-11 08:00:00'
        pagina = self.lista()
        self.assertLess(pagina.index(envio.name), pagina.index(flete.name),
                        'por zona: el que tiene zona va primero, aunque el que no la tiene sea más antiguo')
        self.assertIn('llegó hace', pagina)
        self.ajustes.orden_lista = 'cercania'
        pagina = self.lista()
        self.assertLess(pagina.index(envio.name), pagina.index(flete.name), 'por cercanía: el que tiene km va primero')
        self.ajustes.orden_lista = 'antiguo'
        pagina = self.lista()
        self.assertLess(pagina.index(flete.name), pagina.index(envio.name), 'el más antiguo primero')
        self.ajustes.orden_lista = 'lejos'
        pagina = self.lista()
        self.assertLess(pagina.index(envio.name), pagina.index(flete.name), 'el más lejos primero (sin km al final)')
        self.ajustes.orden_lista = 'zona_antiguo'
        pagina = self.lista()
        self.assertLess(pagina.index(envio.name), pagina.index(flete.name))
