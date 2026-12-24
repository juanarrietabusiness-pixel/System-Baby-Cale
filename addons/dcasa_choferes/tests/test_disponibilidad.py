"""La disponibilidad mínima de los choferes (23 dic 2026): el interruptor «Disponible / No estoy» y la última vez que
abrió la aplicación, los avisos push solo a los disponibles, el aviso a Gerencia cuando no hay nadie o algo se traba,
«dejar el pedido» con motivos de un toque (y «regresa a la bodega» si ya había salido), «Mandar al chofer» con el
único chofer en «No estoy» y la línea «Choferes hoy» del tablero. Sin dinero, sin datos de la clienta y sin script."""
import logging
import re
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_guia.models import guia as G
from odoo.exceptions import AccessError
from odoo.tests import BaseCase, HttpCase, tagged

from ..models import disponibilidad as D
from ..motor import reglas
from ..motor import tablero as motor_tablero
from .common import CELULAR_MARIO, ChoferesComun
from .test_push import PushComun
from .test_rediseno import CUENTA, DISPONIBLES, HISTORIAL, MIAS, PestanasComun, plano

CAMBIAR = '/choferes/disponible'


@tagged('post_install', '-at_install')
class TestReglasDeDisponibilidad(BaseCase):

    def test_las_horas_de_cada_aviso_y_lo_raro_cuenta_como_apagado(self):
        self.assertEqual((reglas.HORAS_SIN_TOMAR, reglas.HORAS_SIN_SALIR, reglas.HORAS_SIN_CERRAR), (5, 2, 4))
        self.assertEqual([reglas.horas_de_aviso(h) for h in (1, 5, 72)], [1, 5, 72])
        for raro in (0, -1, 73, None, '5', 5.0, True):
            self.assertEqual(reglas.horas_de_aviso(raro), 0, repr(raro))

    def test_los_cinco_motivos_de_dejar_y_lo_que_queda_en_el_libro(self):
        self.assertEqual([nombre for _, nombre in reglas.MOTIVOS_DE_DEJAR],
                         ['No puedo ir', 'Carro dañado', 'No cabe', 'La clienta pidió otro día', 'Otro'])
        self.assertEqual(reglas.motivo_de_dejar('carro', 'lo que sea'), 'Carro dañado')
        self.assertEqual(reglas.motivo_de_dejar('otro', '  se mojó\nla caja '), 'se mojó la caja')
        self.assertEqual(reglas.motivo_de_dejar('', 'Se me dañó el carro'), 'Se me dañó el carro')
        self.assertEqual(reglas.motivo_de_dejar('inventado', ''), '')
        self.assertIsNotNone(reglas.problema_de_motivo(reglas.motivo_de_dejar('otro', '')))

    def test_regresar_a_la_tienda_es_un_paso_con_su_propio_tipo(self):
        self.assertFalse(reglas.puede_pasar('tomada', 'pendiente'))
        self.assertTrue(reglas.puede_pasar('tomada', 'pendiente', tipo=reglas.TIPO_REGRESA))
        self.assertFalse(reglas.puede_pasar('entregada', 'pendiente', tipo=reglas.TIPO_REGRESA))
        hoy = date(2026, 12, 23)
        self.assertEqual(motor_tablero.etapa('pendiente', hoy=hoy, regresa=True), 'devuelta',
                         'en el tablero va a «Devuelto: falta recibir en bodega»')
        self.assertEqual(motor_tablero.etapa('pendiente', hoy=hoy), 'por_mandar')


@tagged('post_install', '-at_install')
class TestDisponibilidadDelChofer(PestanasComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.telegramas = []
        Venta = type(self.env['sale.order'])
        parche = patch.object(Venta, '_dcasa_telegram_despues',
                              lambda ventas, usuarios, texto: self.telegramas.append((usuarios, texto)) or 0)
        parche.start()
        self.addCleanup(parche.stop)

    def avisos_en_bandeja(self, entrega):
        return [plano(m.body or '') for m in entrega.picking_id.sudo().message_ids if '🚚' in (m.body or '')]

    # -- la ficha ------------------------------------------------------------------------------------------------------

    def test_la_ficha_dice_si_esta_disponible_cuando_abrio_la_app_y_si_no_tiene_aplicacion(self):
        carlos = self.env['dcasa.chofer'].create({'name': 'Carlos Inventado', 'celular': '6000-3333'})   # sin PIN
        self.assertTrue(self.luis.disponible, 'de fábrica, disponible: nada cambia al desplegar')
        self.assertEqual((self.luis.sin_aplicacion, carlos.sin_aplicacion), (False, True))
        self.assertFalse(self.luis.ultima_vez_el)
        self.assertEqual(self.env['dcasa.chofer']._disponibles_ahora(), self.luis | self.mario)
        # Abrir la aplicación lo anota, a lo más una vez por minuto y sin llenar el rastro de la ficha.
        mensajes = len(self.luis.message_ids)
        self.entrar()
        self.url_open(DISPONIBLES)
        self.env.invalidate_all()
        primera = self.luis.ultima_vez_el
        self.assertTrue(primera)
        self.assertFalse(self.luis._marcar_visto(), 'dentro del mismo minuto no vuelve a escribir')
        self.luis.sudo().ultima_vez_el = primera - timedelta(minutes=2)
        self.assertTrue(self.luis._marcar_visto())
        self.assertFalse(self.mario.ultima_vez_el, 'cada chofer, lo suyo')
        self.env.flush_all()
        self.assertEqual(len(self.luis.message_ids), mensajes)
        for vista in ('list', 'form'):
            arch = self.env['dcasa.chofer'].with_user(self.ger).get_view(view_type=vista)['arch']
            for campo in ('disponible', 'ultima_vez_el', 'sin_aplicacion'):
                self.assertIn(campo, arch)

    # -- el interruptor ------------------------------------------------------------------------------------------------

    def test_el_interruptor_es_un_formulario_y_no_estoy_no_le_cierra_la_lista(self):
        entrega = self.disponible()
        self.entrar()
        respuesta = self.ver(DISPONIBLES)
        texto = respuesta.text
        self.assertRegex(texto, r'<form class="inter" method="post" action="/choferes/disponible">')
        self.assertRegex(texto, r'role="switch"[^>]*aria-checked="true"')
        self.assertIn('Disponible', plano(texto))
        self.assertNotIn('No te estamos avisando', texto)
        self.sin_script(respuesta)
        for pagina in (HISTORIAL, CUENTA, '/choferes/ruta'):
            self.assertNotIn('class="inter"', self.url_open(pagina).text, pagina)
        # Sin el token no cambia nada.
        self.assertEqual(self.url_open(CAMBIAR, data={'estado': 'no'}, allow_redirects=False).status_code, 400)
        self.env.invalidate_all()
        self.assertTrue(self.luis.disponible)
        apagar = self.post(CAMBIAR, {'estado': 'no', 'volver': 'disponibles'})
        self.assertEqual((apagar.status_code, apagar.headers['Location']), (303, DISPONIBLES))
        self.env.invalidate_all()
        self.assertEqual((self.luis.disponible, self.mario.disponible), (False, True))
        texto = self.url_open(DISPONIBLES).text
        self.assertRegex(texto, r'role="switch"[^>]*aria-checked="false"')
        self.assertIn('No estoy', plano(texto))
        self.assertIn('No te estamos avisando de pedidos nuevos.', texto)
        self.assertNotIn('entrégalo', texto, 'no lleva nada: no hay nada que entregar o dejar')
        self.assertIn(entrega.name, texto, 'en «No estoy» SÍ ve la lista')
        self.assertIn('No te estamos avisando', self.url_open(MIAS).text)
        # Lo raro no cambia nada; «volver» solo sabe de dos pantallas.
        for raro in ('', 'quizas', 'true', '1'):
            self.assertEqual(self.post(CAMBIAR, {'estado': raro, 'volver': 'https://evil.example'})
                             .headers['Location'], DISPONIBLES)
        self.env.invalidate_all()
        self.assertFalse(self.luis.disponible)
        self.assertEqual(self.post(CAMBIAR, {'estado': 'si', 'volver': 'mias'}).headers['Location'], MIAS)
        self.env.invalidate_all()
        self.assertTrue(self.luis.disponible)
        self.opener.cookies.clear()
        sin_sesion = self.url_open('/choferes')
        fuera = self.url_open(CAMBIAR, data={'csrf_token': self.csrf_de(sin_sesion.text), 'estado': 'no'},
                              allow_redirects=False)
        self.assertEqual(fuera.headers['Location'], '/choferes')

    def test_en_no_estoy_puede_tomar_y_al_tomar_vuelve_solo_a_disponible(self):
        envio, flete = self.disponible(), self.disponible(self.entrega_flete)
        otro = self.pedido_en('Alfa Sur', 3)
        self.entrar()
        self.post(CAMBIAR, {'estado': 'no'})
        tomar = self.post(f'/choferes/entrega/{envio.codigo}/tomar')
        self.assertEqual(tomar.headers['Location'], f'/choferes/entrega/{envio.codigo}')
        self.assertIn('Volviste a «Disponible».', self.flash(MIAS))
        self.env.invalidate_all()
        self.assertEqual((envio.chofer_id, self.luis.disponible), (self.luis, True))
        # Llevando uno y otra vez en «No estoy»: la pantalla le recuerda lo que lleva, con enlace a «Mías».
        self.post(CAMBIAR, {'estado': 'no'})
        texto = self.url_open(DISPONIBLES).text
        self.assertRegex(plano(texto), r'Llevas 1 pedido: entrégalo o déjalo \.')
        self.assertIn('<a href="/choferes/mias">entrégalo o déjalo</a>', texto)
        self.post('/choferes/tomar-varios', {'codigo': [flete.codigo, otro.codigo]})
        self.assertIn('Volviste a «Disponible».', self.flash(MIAS))
        self.env.invalidate_all()
        self.assertTrue(self.luis.disponible)
        # Quien ya estaba disponible no ve ese mensaje.
        self.assertNotIn('Volviste', self.flash(MIAS))

    def test_la_cuenta_minima_dice_que_ve_la_tienda(self):
        self.entrar()
        texto = self.url_open(CUENTA).text
        self.assertLessEqual(texto.count('<li>'), 3, 'avisos, PIN y, si la tienda tiene teléfono, llamarla')
        self.assertNotIn('Instalar la app', texto, 'se instala desde «Avisos»')
        self.assertIn('Baby Caleb ve si estás disponible y cuándo abriste la app. No ve dónde estás.', texto)
        self.assertRegex(texto, r'<button class="enlace" type="submit">Salir</button>')
        self.assertIn('Avisos de pedidos nuevos', texto)

    # -- avisos a Gerencia -------------------------------------------------------------------------------------------

    def test_si_entra_un_pedido_y_nadie_esta_disponible_gerencia_se_entera_al_momento(self):
        (self.luis | self.mario).sudo().write({'disponible': False})
        entrega = self.disponible()
        avisos = self.avisos_en_bandeja(entrega)
        self.assertEqual(len(avisos), 1)
        self.assertIn(f'Choferes: {entrega.name} (Barrio Inventado, La Chorrera): hay un pedido nuevo y ningún chofer '
                      'está disponible', avisos[0])
        self.assertTrue(self.telegramas)
        usuarios, texto = self.telegramas[0]
        self.assertIn(self.ger, usuarios)
        self.assertNotIn(self.vend, usuarios)
        for mensaje in [texto, *avisos]:
            for privado in ('CLIENTE DE PRUEBA', 'Calle de prueba', '6000-0001', 'Rosa', '$', self.pedido_envio.name):
                self.assertNotIn(privado, mensaje)
        self.assertEqual(entrega.estado, 'disponible', 'el pedido se queda en la lista')
        # Con alguien disponible no hay aviso.
        self.telegramas.clear()
        self.mario.sudo().disponible = True
        otra = self.pedido_en('Alfa Sur', 3)
        self.assertEqual((self.avisos_en_bandeja(otra), self.telegramas), ([], []))

    def test_un_aviso_que_falla_no_rompe_la_entrega_y_solo_advierte(self):
        (self.luis | self.mario).sudo().write({'disponible': False})
        Salida = type(self.env['stock.picking'])
        with patch.object(Salida, 'message_post', side_effect=RuntimeError('sin bandeja')), \
                self.assertLogs(D._logger, level=logging.WARNING) as registro:
            entrega = self.disponible()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertTrue(all(linea.levelno == logging.WARNING for linea in registro.records), 'advertencia, no error')
        self.telegramas.clear()
        with patch.object(type(self.env['sale.order']), '_dcasa_telegram_despues', side_effect=RuntimeError('caído')), \
                self.assertLogs(D._logger, level=logging.WARNING):
            otra = self.pedido_en('Alfa Sur', 3)
        self.assertEqual(otra.estado, 'disponible')
        self.assertEqual(len(self.avisos_en_bandeja(otra)), 1, 'sin Telegram queda el mensaje en la bandeja')

    def test_los_tres_avisos_de_trabado_salen_una_sola_vez_y_son_ajustes(self):
        self.assertEqual(self.env['dcasa.chofer.ajustes']._horas_de_aviso(),
                         {'horas_sin_tomar': 5, 'horas_sin_salir': 2, 'horas_sin_cerrar': 4})
        envio, flete = self.disponible(), self.disponible(self.entrega_flete)
        otro = self.pedido_en('Alfa Sur', 3)
        ahora = fields.Datetime.now()
        self.assertEqual(self.Entrega._avisar_trabados(), 0, 'nada lleva tanto tiempo')
        envio.sudo().disponible_desde = ahora - timedelta(hours=6)                       # nadie lo toma
        flete._tomar(self.luis)
        flete.sudo().tomada_el = ahora - timedelta(hours=3)                              # lo tomó y no sale
        otro._tomar(self.mario)
        otro._salir(self.mario)
        otro.sudo().write({'tomada_el': ahora - timedelta(hours=9), 'en_camino_el': ahora - timedelta(hours=5)})
        self.telegramas.clear()
        self.assertEqual(self.Entrega._avisar_trabados(), 3)
        self.assertIn('nadie lo ha tomado en 5 h', self.avisos_en_bandeja(envio)[-1])
        self.assertIn('lo tomó Luis Inventado y no ha salido en 2 h', self.avisos_en_bandeja(flete)[-1])
        self.assertIn('va en camino con Mario Inventado y no se ha cerrado en 4 h', self.avisos_en_bandeja(otro)[-1])
        self.assertEqual(len(self.telegramas), 3)
        for _usuarios, texto in self.telegramas:
            for privado in ('CLIENTE DE PRUEBA', 'Calle de prueba', '6000-0', '$'):
                self.assertNotIn(privado, texto)
        self.assertEqual(self.Entrega._avisar_trabados(), 0, 'una sola vez por entrega y motivo')
        self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.telegramas), 3, 'el cron tampoco repite')
        # Son ajustes de Gerencia (en horas; 0 apaga) y nada cambia de estado por avisar.
        self.assertEqual((envio.estado, flete.estado, otro.estado), ('disponible', 'tomada', 'tomada'))
        self.ajustes.with_user(self.ger).write({'horas_sin_tomar': 0, 'horas_sin_salir': 0, 'horas_sin_cerrar': 0})
        (envio | flete | otro).sudo().write({'aviso_g_sin_tomar_el': False, 'aviso_g_sin_salir_el': False,
                                             'aviso_g_sin_cerrar_el': False})
        self.assertEqual(self.Entrega._avisar_trabados(), 0, 'apagados')
        self.ajustes.with_user(self.ger).horas_sin_tomar = 7
        self.assertEqual(self.Entrega._avisar_trabados(), 0, 'lleva 6 horas y el ajuste dice 7')
        with self.assertRaises(AccessError):
            self.ajustes.with_user(self.vend).horas_sin_tomar = 1
        arch = self.env['dcasa.chofer.ajustes'].with_user(self.ger).get_view(view_type='form')['arch']
        for campo in ('horas_sin_tomar', 'horas_sin_salir', 'horas_sin_cerrar'):
            self.assertIn(campo, arch)

    # -- dejar el pedido ---------------------------------------------------------------------------------------------

    def test_dejar_con_un_motivo_de_un_toque_y_sin_tono_de_castigo(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.entrar()
        respuesta = self.ver(f'/choferes/entrega/{entrega.codigo}/dejar')
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(texto, r'<h1>\s*Dejar el pedido\s*</h1>')
        self.assertEqual(re.findall(r'name="motivo_clave"[^>]*value="(\w+)"', texto),
                         ['no_puedo', 'carro', 'no_cabe', 'otro_dia', 'otro'])
        self.assertIn('No pasa nada: vuelve a la lista para que lo tome otro chofer.', texto)
        self.assertNotIn('Regrésalo a la bodega', texto, 'todavía no ha salido')
        self.assertEqual(texto.count('class="barra"'), 1)
        for castigo in ('castig', 'multa', 'sanci', 'penaliz', 'descont', 'culpa', '¿estás seguro'):
            self.assertNotIn(castigo, texto.lower(), castigo)
        for privado in ('Calle de prueba', '6000-0001', 'Rosa', 'waze'):
            self.assertNotIn(privado, texto, 'la pantalla de dejar no repite los datos de la clienta')
        self.sin_dinero(texto)
        self.sin_script(respuesta)
        # «Otro» sin escribir nada: se queda en la pantalla con el error y lo que había escogido.
        vacio = self.post(f'/choferes/entrega/{entrega.codigo}/dejar', {'motivo_clave': 'otro', 'motivo': ' '})
        self.assertEqual(vacio.status_code, 200)
        self.assertIn(reglas.MENSAJE_MOTIVO, vacio.text)
        self.assertRegex(vacio.text, r'value="otro"[^>]*checked="checked"')
        listo = self.post(f'/choferes/entrega/{entrega.codigo}/dejar', {'motivo_clave': 'carro', 'motivo': 'x'})
        self.assertEqual((listo.status_code, listo.headers['Location']), (303, '/choferes/entregas'))
        self.assertIn('Ya lo puede tomar otro chofer', self.flash())
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False))
        self.assertIn('Motivo: Carro dañado', entrega.evento_ids[-1].nota)
        self.assertFalse(entrega.regresa_a_tienda_el)
        # Uno que no lleva: la pantalla de dejar no se abre (el aviso de siempre o el mismo 404).
        self.assertEqual(self.ver(f'/choferes/entrega/{entrega.codigo}/dejar').headers['Location'],
                         '/choferes/entregas')
        self.assertEqual(self.ver('/choferes/entrega/codigoInventado123/dejar').status_code, 404)

    def test_si_ya_salio_lo_regresa_a_la_tienda_y_no_se_ofrece_hasta_que_bodega_lo_recibe(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._salir(self.luis)
        self.entrar('luis')
        self.entrar('mario', CELULAR_MARIO)
        self.como('luis')
        self.assertIn('Regrésalo a la bodega; Bodega lo recibe.',
                      self.url_open(f'/choferes/entrega/{entrega.codigo}/dejar').text)
        salida = entrega.picking_id.sudo()
        antes = (salida.state, self.existencia(self.cama), self.pedido_envio.invoice_ids.amount_residual)
        self.telegramas.clear()
        listo = self.post(f'/choferes/entrega/{entrega.codigo}/dejar', {'motivo_clave': 'no_cabe'})
        self.assertEqual(listo.headers['Location'], '/choferes/entregas')
        self.assertIn('Regrésalo a la bodega; Bodega lo recibe.', self.flash())
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, entrega.chofer_id.id, entrega.regresa_chofer_id), ('pendiente', False,
                                                                                             self.luis))
        self.assertTrue(entrega.regresa_a_tienda_el)
        self.assertFalse(entrega.en_camino_el)
        self.assertEqual(self.libro(entrega)[-1], ('regresa', 'tomada', 'pendiente', 'chofer'))
        self.assertIn('Motivo: No cabe', entrega.evento_ids[-1].nota)
        self.assertIn('lo regresa a la bodega', self.avisos_en_bandeja(entrega)[-1])
        self.assertTrue(self.telegramas, 'Gerencia se entera')
        # No vuelve a la lista: ni la sincronía la ofrece, ni Mario la ve, ni Luis sigue viendo la dirección.
        self.sincronizar()
        self.Entrega._cron_sincronizar()
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'pendiente')
        self.como('mario')
        self.assertNotIn(entrega.name, self.url_open(DISPONIBLES).text)
        self.como('luis')
        self.assertEqual(self.ver(f'/choferes/entrega/{entrega.codigo}').status_code, 404)
        self.assertNotIn('Calle de prueba', self.url_open(MIAS).text)
        # En el tablero va a «Devuelto: falta recibir en bodega», con su botón.
        fila = self.env['dcasa.chofer.tablero'].sudo().search([('entrega_id', '=', entrega.id)])
        self.assertEqual(fila.etapa, 'devuelta')
        # Lo recibe Bodega o Gerencia (una vendedora no): vuelve a la lista. Nada de inventario ni de dinero.
        with self.assertRaises(AccessError):
            entrega.with_user(self.vend)._recibir_en_bodega()
        entrega.with_user(self.ger)._recibir_en_bodega()
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, bool(entrega.regresa_a_tienda_el)), ('disponible', False))
        self.assertEqual([t[0] for t in self.libro(entrega)[-2:]], ['recibe_bodega', 'ofrece'])
        self.assertEqual((salida.state, self.existencia(self.cama),
                          self.pedido_envio.invoice_ids.amount_residual), antes)
        self.como('mario')
        self.assertIn(entrega.name, self.url_open(DISPONIBLES).text)

    # -- mandar al chofer con el único chofer en «No estoy» -----------------------------------------------------------

    def test_mandar_al_unico_chofer_que_no_esta_lo_deja_en_la_lista_y_avisa_a_gerencia(self):
        self.ajustes.modo_ofrecer = 'zona'
        self.mario.write({'estado': 'suspendido'})          # queda un solo chofer con PIN
        self.luis.sudo().disponible = False
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_envio)
        self.env.flush_all()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False),
                         'no se le asigna a quien dijo «No estoy»')
        self.assertFalse(entrega.en_camino_el)
        self.assertIn('ningún chofer está disponible', self.avisos_en_bandeja(entrega)[-1])
        self.assertTrue(self.telegramas)
        self.assertNotIn('asigna', [t[0] for t in self.libro(entrega)])
        # Si vuelve a «Disponible», lo siguiente que le manden sí se le asigna directo (como siempre).
        self.luis.sudo().disponible = True
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_flete)
        flete = self.entrega_de(self.entrega_flete)
        self.assertEqual((flete.estado, flete.chofer_id), ('tomada', self.luis))

    # -- el tablero ----------------------------------------------------------------------------------------------------

    def test_la_linea_choferes_hoy_del_tablero_y_quien_la_ve(self):
        carlos = self.env['dcasa.chofer'].create({'name': 'Carlos Inventado', 'celular': '6000-3333'})   # sin PIN
        envio = self.disponible()
        envio._tomar(self.luis)
        self.mario.sudo().disponible = False
        Chofer = self.env['dcasa.chofer']
        hoy = Chofer.with_user(self.ger).choferes_hoy()
        self.assertEqual([(f['nombre'], f['estado'], f['texto']) for f in hoy['fichas']], [
            (carlos.name, 'sin_app', 'sin app'), ('Luis Inventado', 'disponible', 'disponible · lleva 1'),
            ('Mario Inventado', 'no_esta', 'no está')])
        self.assertFalse(hoy['alerta'], 'Luis está disponible')
        self.assertTrue(hoy['puede_asignar'])
        self.assertEqual(set(hoy['fichas'][0]), {'id', 'nombre', 'estado', 'texto', 'ultima'},
                         'ni celular ni PIN ni clientes')
        self.luis.sudo().disponible = False
        hoy = Chofer.with_user(self.zona).choferes_hoy()
        self.assertEqual(hoy['alerta'], {'esperan': 1}, 'nadie disponible y el del flete espera')
        self.assertEqual(hoy['fichas'][1]['texto'], 'no está · lleva 1')
        # Quien no ve los envíos no recibe nada; el chofer no es usuario de Odoo (no llega por RPC).
        for usuario in (self.vend, self.sin_rol, self.portal):
            self.assertEqual(Chofer.with_user(usuario).choferes_hoy(), {'fichas': [], 'alerta': False})
        self.assertTrue(self.env.ref('dcasa_choferes.accion_entregas_esperando').exists())


@tagged('post_install', '-at_install')
class TestLosAvisosPushSoloALosDisponibles(PushComun):

    def test_el_push_de_pedido_nuevo_no_le_llega_a_quien_dijo_no_estoy(self):
        de_luis, de_mario = self.celular(self.luis), self.celular(self.mario)
        self.assertEqual(self.Push._celulares_para().chofer_id, self.luis | self.mario)
        self.mario.sudo().disponible = False
        self.assertEqual(self.Push._celulares_para().chofer_id, self.luis)
        self.oferta_unica()
        self.Push._cron_enviar()
        self.assertEqual((len(self.avisos_a(de_luis)), len(self.avisos_a(de_mario))), (1, 0))


@tagged('post_install', '-at_install')
class TestLaGuiaDeDisponibilidad(ChoferesComun):

    def test_la_guia_explica_la_disponibilidad_y_los_avisos_a_gerencia(self):
        tareas = {t['id']: t for t in G.cargar_catalogo()['tareas']}
        for clave in ('choferes-disponibilidad', 'choferes-avisos-trabados'):
            tarea = tareas[clave]
            texto = ' '.join((tarea['titulo'], tarea['logras'], tarea.get('nota', '')))
            self.assertLessEqual(len(tarea['titulo']), 90)
            self.assertNotIn('$', texto)
        self.assertEqual(tareas['choferes-avisos-trabados']['destino'],
                         {'menu': 'dcasa_choferes.menu_envios_choferes_ajustes'})
