"""Los viajes por lote, «dejar» un pedido y el tope de pedidos a la vez, como los ve un chofer en su celular (por HTTP):
marcar varios pedidos y tomarlos juntos, «Mi ruta» con las paradas en orden sugerido y los enlaces de cada una, dejar un
pedido con su motivo y el mensaje claro cuando se llega al tope. El chofer no ve dinero, ni el número de la venta, ni la
dirección de lo que no ha tomado."""
import re
from unittest.mock import patch

from odoo.tests import HttpCase, tagged

from ..motor import reglas
from .common import CELULAR_LUIS, CELULAR_MARIO, PIN
from .test_lotes import LotesComun

LISTA = '/choferes/entregas'            # la de siempre: lleva a «Mías» si lleva algo y, si no, a «Disponibles»
DISPONIBLES = '/choferes/disponibles'
MIAS = '/choferes/mias'
CUENTA = '/choferes/cuenta'
RUTA = '/choferes/ruta'
NUMEROS = r'class="num">(ENT-\d+)<'


@tagged('post_install', '-at_install')
class TestLotesPorHttp(LotesComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.cookies = {}

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def entrar(self, nombre='luis', celular=CELULAR_LUIS, pin=PIN):
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        respuesta = self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': celular, 'pin': pin},
                                  allow_redirects=False)
        self.cookies[nombre] = self.opener.cookies.copy()
        return respuesta

    def como(self, nombre):
        self.opener.cookies.clear()
        self.opener.cookies.update(self.cookies[nombre])

    def post(self, ruta_post, datos=None, token=None):
        """Un POST con su token. ``datos`` puede traer ``codigo`` repetido (una lista), como la casilla del form."""
        datos = dict(datos or {}, csrf_token=token or self.csrf_de(self.url_open(CUENTA).text))
        return self.url_open(ruta_post, data=datos, allow_redirects=False)

    def ver(self, ruta_get):
        return self.url_open(ruta_get, allow_redirects=False)

    def flash(self):
        """El aviso de la página (el que dejó el POST anterior)."""
        pagina = self.url_open(LISTA).text
        encontrado = re.search(r'<p[^>]*role="status"[^>]*>\s*(.*?)</p>', pagina, re.S)
        return ' '.join(encontrado.group(1).split()) if encontrado else ''

    def numeros(self, texto):
        return re.findall(NUMEROS, texto)

    def sin_dinero_ni_venta(self, texto):
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        self.assertNotIn(self.pedido_envio.name, texto)
        self.assertNotIn('<script', texto)
        self.assertNotIn('style="', texto, 'sin estilos en línea: la CSP los frenaría')

    # -- la lista: marcar varios --------------------------------------------------------------------------------------

    def test_la_lista_deja_marcar_varios_sin_ensenar_nada_privado(self):
        self.entrar()
        texto = self.url_open(LISTA).text
        self.assertIn('action="/choferes/tomar-varios"', texto)
        self.assertEqual(texto.count('name="codigo"'), 5, 'una casilla por pedido disponible')
        self.assertIn('Tomar los marcados', texto)
        self.assertIn('Marcar para tomarlo en el mismo viaje', texto)
        for entrega in self.todas:
            self.assertIn(f'value="{entrega.codigo}"', texto)
        for privado in ('Calle de prueba', '6000-', 'Rosa', 'waze', 'CLIENTE DE PRUEBA'):
            self.assertNotIn(privado, texto)
        self.sin_dinero_ni_venta(texto)
        self.assertNotIn('Ver mi ruta', texto, 'sin pedidos tomados no hay ruta que ver')

    def test_con_un_solo_pedido_disponible_no_ofrece_marcar(self):
        self.entrar()
        for entrega in self.todas[1:]:
            entrega._tomar(self.mario)
        texto = self.url_open(DISPONIBLES).text
        self.assertNotIn('Tomar los marcados', texto)
        self.assertNotIn('name="codigo"', texto)
        self.assertEqual(texto.count('Ver detalle'), 1)

    # -- tomar varios juntos ------------------------------------------------------------------------------------------

    def test_toma_varios_juntos_y_llega_a_su_ruta(self):
        self.entrar()
        codigos = [self.lejos.codigo, self.cerca.codigo, self.medio.codigo]
        respuesta = self.post('/choferes/tomar-varios', {'codigo': codigos})
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, RUTA))
        self.env.invalidate_all()
        for entrega in self.lejos | self.cerca | self.medio:
            self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
            self.assertEqual(self.libro(entrega)[-1], ('toma', 'disponible', 'tomada', 'chofer'))
        self.assertEqual(self.cerca_2.estado, 'disponible')
        pagina = self.url_open(RUTA)
        self.assertEqual(pagina.status_code, 200)
        self.assertIn('Listo, tomaste 3 pedidos', pagina.text)

    def test_la_ruta_va_en_orden_sugerido_con_los_enlaces_de_cada_parada(self):
        self.entrar()
        self.post('/choferes/tomar-varios', {'codigo': [e.codigo for e in self.todas]})
        pagina = self.url_open(RUTA).text
        esperado = [e.name for e in (self.cerca | self.cerca_2 | self.medio | self.lejos | self.sin_punto)]
        self.assertEqual(self.numeros(pagina), esperado)
        self.assertEqual(re.findall(r'class="parada">Parada (\d+)<', pagina), ['1', '2', '3', '4', '5'])
        self.assertIn('Orden sugerido', pagina)
        self.assertIn('línea recta', pagina)
        self.assertEqual(pagina.count('https://waze.com/ul?ll='), 4, 'las cuatro con punto, su enlace de Waze')
        self.assertEqual(pagina.count('https://www.google.com/maps/dir/?api=1&amp;destination='), 4)
        self.assertEqual(pagina.count('Sin punto en el mapa'), 1, 'la que no tiene punto lo dice y va al final')
        self.assertIn('Calle de prueba 1', pagina, 'ya las tomó: ve la dirección del suyo')
        for entrega in self.todas:
            self.assertIn(f'href="/choferes/entrega/{entrega.codigo}"', pagina, 'cada una se abre y se marca aparte')
        self.sin_dinero_ni_venta(pagina)
        # Es un orden, no un dato nuevo: ni distancias ni coordenadas en la página.
        for sobra in ('metros', 'distancia'):
            self.assertNotIn(sobra, pagina, sobra)

    def test_la_ruta_sin_nada_tomado_lo_dice(self):
        self.entrar()
        pagina = self.url_open(RUTA).text
        self.assertIn('No llevas ningún pedido ahora', pagina)
        self.assertNotIn('Parada 1', pagina)

    def test_un_solo_pedido_marcado_se_abre_directo(self):
        self.entrar()
        respuesta = self.post('/choferes/tomar-varios', {'codigo': [self.cerca.codigo]})
        self.assertEqual(respuesta.headers['Location'], f'/choferes/entrega/{self.cerca.codigo}')
        self.assertEqual(self.cerca.chofer_id, self.luis)

    def test_con_dos_o_mas_pedidos_la_lista_ofrece_la_ruta(self):
        self.entrar()
        self.assertNotIn('Ver mi ruta', self.url_open(MIAS).text, 'sin pedidos tomados no hay ruta que ver')
        self.post('/choferes/tomar-varios', {'codigo': [self.cerca.codigo]})
        # Desde el rediseño del 23 dic 2026 la ruta se ofrece también con un solo pedido (antes, desde dos).
        self.assertIn('Ver mi ruta (1 parada)', self.url_open(LISTA).text)
        self.post('/choferes/tomar-varios', {'codigo': [self.lejos.codigo]})
        texto = self.url_open(LISTA).text
        self.assertIn('Ver mi ruta (2 paradas)', texto)
        self.assertIn('href="/choferes/ruta"', texto)
        self.assertNotIn('name="codigo"', texto, 'lo que lleva no tiene casilla')
        self.assertEqual(self.url_open(DISPONIBLES).text.count('name="codigo"'), 3, 'los 3 disponibles sí')

    def test_sin_marcar_nada_avisa_y_no_cambia_nada(self):
        self.entrar()
        respuesta = self.post('/choferes/tomar-varios')
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, DISPONIBLES))
        self.assertIn('Marca al menos un pedido', self.flash())
        self.env.invalidate_all()
        self.assertEqual(set(self.todas.mapped('estado')), {'disponible'})

    def test_un_codigo_inventado_o_de_otro_chofer_no_se_toma_y_los_buenos_si(self):
        self.entrar()
        self.cerca_2._tomar(self.mario)
        respuesta = self.post('/choferes/tomar-varios', {'codigo': [
            self.lejos.codigo, self.cerca_2.codigo, 'codigo-inventado-xyz', '', 'x', self.lejos.codigo]})
        self.assertEqual(respuesta.headers['Location'], f'/choferes/entrega/{self.lejos.codigo}')
        self.env.invalidate_all()
        self.assertEqual((self.lejos.chofer_id, self.cerca_2.chofer_id), (self.luis, self.mario))
        self.assertEqual(len(self.lejos.evento_ids), 2, 'repetido en el formulario no lo toma dos veces')

    def test_si_ninguno_sirve_dice_lo_mismo_de_siempre(self):
        self.entrar()
        self.cerca_2._tomar(self.mario)
        respuesta = self.post('/choferes/tomar-varios', {'codigo': [self.cerca_2.codigo, 'inventado-1234']})
        self.assertEqual(respuesta.headers['Location'], DISPONIBLES)
        self.assertIn('Ya la tomó otro chofer o ya no hace falta', self.flash())

    def test_si_otro_chofer_gana_uno_a_la_vez_los_demas_se_toman_y_se_avisa(self):
        self.entrar()
        codigos = [self.cerca.codigo, self.lejos.codigo]
        # Entre que Luis marca y toca «Tomar», Mario toma uno: el formulario lo tenía disponible, pero ya no lo está.
        original = type(self.Entrega)._tomar_varias

        def con_mario_primero(entregas, chofer):
            entregas.filtered(lambda e: e == self.cerca)._tomar(self.mario)
            return original(entregas, chofer)
        with patch.object(type(self.Entrega), '_tomar_varias', con_mario_primero):
            respuesta = self.post('/choferes/tomar-varios', {'codigo': codigos})
        self.assertEqual(respuesta.headers['Location'], f'/choferes/entrega/{self.lejos.codigo}')
        self.assertIn('uno ya lo había tomado otro chofer', self.flash())

    def test_sin_sesion_nada_se_toma_ni_se_ve(self):
        respuesta = self.ver(RUTA)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes'))
        token = self.csrf_de(self.ver('/choferes').text)
        for ruta_post in ('/choferes/tomar-varios', f'/choferes/entrega/{self.cerca.codigo}/dejar'):
            respuesta = self.post(ruta_post, {'codigo': [self.cerca.codigo], 'motivo': 'Se me dañó el carro'},
                                  token=token)
            self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes'), ruta_post)
        self.env.invalidate_all()
        self.assertEqual(self.cerca.estado, 'disponible')

    def test_sin_el_token_de_csrf_no_se_hace_nada(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        for ruta_post in ('/choferes/tomar-varios', f'/choferes/entrega/{self.cerca.codigo}/dejar'):
            for datos in ({'x': '1'}, {'csrf_token': 'falso', 'motivo': 'Se me dañó el carro',
                                       'codigo': self.lejos.codigo}):
                respuesta = self.url_open(ruta_post, data=datos, allow_redirects=False)
                self.assertEqual(respuesta.status_code, 400, ruta_post)
        self.env.invalidate_all()
        self.assertEqual((self.cerca.estado, self.lejos.estado), ('tomada', 'disponible'))

    def test_la_ruta_de_cada_chofer_es_solo_la_suya(self):
        self.entrar('luis', CELULAR_LUIS)
        self.entrar('mario', CELULAR_MARIO)
        self.como('luis')
        self.post('/choferes/tomar-varios', {'codigo': [self.cerca.codigo, self.lejos.codigo]})
        self.como('mario')
        self.post('/choferes/tomar-varios', {'codigo': [self.medio.codigo, self.cerca_2.codigo]})
        self.assertEqual(self.numeros(self.url_open(RUTA).text), [self.cerca_2.name, self.medio.name])
        self.como('luis')
        self.assertEqual(self.numeros(self.url_open(RUTA).text), [self.cerca.name, self.lejos.name])

    # -- el tope --------------------------------------------------------------------------------------------------

    def test_sin_tope_la_pantalla_no_habla_del_tope(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        for pagina in (DISPONIBLES, MIAS):
            texto = self.url_open(pagina).text
            self.assertNotIn('a la vez', texto, pagina)
            self.assertNotIn('pedidos a la vez', texto, pagina)

    def test_al_llegar_al_tope_la_lista_lo_dice_y_no_ofrece_tomar_mas(self):
        self.poner_tope(2)
        self.entrar()
        self.cerca._tomar(self.luis)
        self.assertIn('Llevas 1 de 2 pedidos a la vez.', self.url_open(MIAS).text)
        texto = self.url_open(DISPONIBLES).text
        self.assertIn('Llevas 1 de 2 pedidos a la vez.', texto)
        self.assertIn('Tomar los marcados', texto)
        self.cerca_2._tomar(self.luis)
        for pagina in (DISPONIBLES, MIAS):
            texto = self.url_open(pagina).text
            self.assertIn('Llevas 2 de 2 pedidos a la vez. Es lo más que puedes llevar: entrega o deja uno para tomar '
                          'otro.', ' '.join(texto.split()), pagina)
        texto = self.url_open(DISPONIBLES).text
        self.assertNotIn('Tomar los marcados', texto)
        self.assertNotIn('name="codigo"', texto)
        self.assertIn('Ver detalle', texto, 'los ve, pero no los toma')

    def test_la_vista_previa_al_llegar_al_tope_trae_el_mensaje_y_no_el_boton(self):
        self.poner_tope(1)
        self.entrar()
        self.cerca._tomar(self.luis)
        previa = self.url_open(f'/choferes/entrega/{self.lejos.codigo}')
        self.assertEqual(previa.status_code, 200)
        self.assertIn('Ya llevas 1 pedido y lo más que se puede llevar a la vez son 1', previa.text)
        self.assertNotIn('Tomar este pedido', previa.text)
        self.assertNotIn('Calle de prueba', previa.text)

    def test_tomar_uno_en_el_tope_no_lo_toma_y_lo_explica(self):
        self.poner_tope(1)
        self.entrar()
        self.cerca._tomar(self.luis)
        respuesta = self.post(f'/choferes/entrega/{self.lejos.codigo}/tomar')
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, DISPONIBLES))
        self.assertIn('Ya llevas 1 pedido y lo más que se puede llevar a la vez son 1', self.flash())
        self.env.invalidate_all()
        self.assertEqual((self.lejos.estado, len(self.lejos.evento_ids)), ('disponible', 1))

    def test_tomar_varios_de_mas_no_toma_ninguno_y_dice_cuantos_caben(self):
        self.poner_tope(2)
        self.entrar()
        respuesta = self.post('/choferes/tomar-varios', {'codigo': [
            self.cerca.codigo, self.cerca_2.codigo, self.lejos.codigo]})
        self.assertEqual(respuesta.headers['Location'], DISPONIBLES)
        self.assertIn('Marcaste 3 pedidos, pero solo puedes tomar 2 pedidos más', self.flash())
        self.env.invalidate_all()
        self.assertEqual(set((self.cerca | self.cerca_2 | self.lejos).mapped('estado')), {'disponible'})
        respuesta = self.post('/choferes/tomar-varios', {'codigo': [self.cerca.codigo, self.cerca_2.codigo]})
        self.assertEqual(respuesta.headers['Location'], RUTA)

    def test_el_mensaje_del_tope_no_lleva_dinero(self):
        self.poner_tope(1)
        self.entrar()
        self.cerca._tomar(self.luis)
        self.post('/choferes/tomar-varios', {'codigo': [self.lejos.codigo, self.cerca_2.codigo]})
        for pagina in (LISTA, DISPONIBLES):
            self.sin_dinero_ni_venta(self.url_open(pagina).text)

    # -- dejar un pedido ------------------------------------------------------------------------------------------

    def test_el_pedido_que_llevo_ofrece_dejarlo_con_un_motivo_obligatorio(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        pagina = self.url_open(f'/choferes/entrega/{self.cerca.codigo}').text
        self.assertIn('No puedo llevarlo: dejar el pedido', pagina)
        # Desde el 23 dic 2026 «dejar» tiene su pantalla: cinco motivos de un toque y, con «Otro», un campo corto.
        self.assertIn(f'href="/choferes/entrega/{self.cerca.codigo}/dejar"', pagina)
        pagina = self.url_open(f'/choferes/entrega/{self.cerca.codigo}/dejar').text
        self.assertIn(f'action="/choferes/entrega/{self.cerca.codigo}/dejar"', pagina)
        self.assertEqual(pagina.count('name="motivo_clave"'), 5)
        self.assertRegex(pagina, r'<input[^>]*name="motivo_clave"[^>]*required="required"')
        self.assertRegex(pagina, r'<input[^>]*name="motivo"[^>]*maxlength="200"')
        self.assertIn('No pasa nada', pagina, 'dejarlo se dice sin regaño')

    def test_deja_el_pedido_con_su_motivo_y_otro_chofer_lo_ve_disponible(self):
        self.entrar('luis', CELULAR_LUIS)
        self.entrar('mario', CELULAR_MARIO)
        self.como('luis')
        self.cerca._tomar(self.luis)
        respuesta = self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': ' Se me dañó\nel carro '})
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, LISTA))
        self.assertIn('Listo: dejaste el pedido', self.flash())
        self.env.invalidate_all()
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id.id), ('disponible', False))
        self.assertEqual(self.libro(self.cerca)[-1], ('libera', 'tomada', 'disponible', 'chofer'))
        self.assertIn('Motivo: Se me dañó el carro', self.cerca.evento_ids[-1].nota)
        # Luis ya no ve su dirección ni su foto…
        pagina = self.url_open(f'/choferes/entrega/{self.cerca.codigo}').text
        self.assertIn('Tomar este pedido', pagina, 'ahora es uno más de los disponibles')
        self.assertNotIn('Calle de prueba', pagina)
        self.assertEqual(self.url_open(f'/choferes/entrega/{self.cerca.codigo}/fachada').status_code, 404)
        # … y Mario lo ve disponible, sin que se le diga quién lo dejó ni por qué.
        self.como('mario')
        lista = self.url_open(LISTA).text
        self.assertIn(self.cerca.name, lista)
        self.assertNotIn('Se me dañó', lista)
        self.assertNotIn('Luis', lista)

    def test_sin_motivo_vuelve_a_la_pagina_con_el_error_y_no_deja_nada(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        for motivo in ('', '  ', 'ab'):
            respuesta = self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': motivo})
            self.assertEqual(respuesta.status_code, 200, repr(motivo))
            self.assertIn(reglas.MENSAJE_MOTIVO, respuesta.text)
            self.assertIn('¿Por qué lo dejas?', respuesta.text, 'se queda en la pantalla de dejar')
        self.env.invalidate_all()
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id), ('tomada', self.luis))
        self.assertEqual(len(self.cerca.evento_ids), 2)

    def test_dejarlo_dos_veces_no_repite_nada(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': 'Se me dañó el carro'})
        self.env.invalidate_all()
        lineas = len(self.cerca.evento_ids)
        respuesta = self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': 'Se me dañó el carro'})
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, LISTA))
        self.assertIn('Ese pedido ya no lo llevas', self.flash())
        self.env.invalidate_all()
        self.assertEqual(len(self.cerca.evento_ids), lineas)

    def test_no_se_deja_el_pedido_de_otro_ni_uno_inventado(self):
        self.entrar('luis', CELULAR_LUIS)
        self.entrar('mario', CELULAR_MARIO)
        self.como('mario')
        self.cerca._tomar(self.mario)
        self.como('luis')
        propio = self.url_open(f'/choferes/entrega/{self.cerca.codigo}/dejar', data={
            'csrf_token': self.csrf_de(self.url_open(CUENTA).text), 'motivo': 'Se me dañó el carro'},
            allow_redirects=False)
        inventado = self.url_open('/choferes/entrega/inventado-12345/dejar', data={
            'csrf_token': self.csrf_de(self.url_open(CUENTA).text), 'motivo': 'Se me dañó el carro'},
            allow_redirects=False)
        self.assertEqual((propio.status_code, inventado.status_code), (404, 404), 'la misma respuesta para los dos')
        self.env.invalidate_all()
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id), ('tomada', self.mario))

    def test_lo_que_ya_cerro_no_se_deja(self):
        self.entrar()
        self.cerca._tomar(self.luis)
        self.cerca._marcar(self.luis, 'entregada')
        respuesta = self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': 'Ya no lo quiero'})
        self.assertEqual(respuesta.headers['Location'], LISTA)
        self.env.invalidate_all()
        self.assertEqual(self.cerca.estado, 'entregada')

    def test_dejarlo_libera_su_cupo_y_se_vuelve_a_ofrecer_una_sola_vez(self):
        self.poner_tope(1)
        self.entrar()
        self.cerca._tomar(self.luis)
        self.post(f'/choferes/entrega/{self.cerca.codigo}/dejar', {'motivo': 'Se me dañó el carro'})
        self.env.invalidate_all()
        self.assertEqual(self.cerca.estado, 'disponible')
        self.assertFalse(self.cerca.sin_tomar_avisada_el)
        self.assertEqual(self.post(f'/choferes/entrega/{self.lejos.codigo}/tomar').headers['Location'],
                         f'/choferes/entrega/{self.lejos.codigo}')
        self.assertEqual(len([e for e in self.cerca.evento_ids if e.tipo == 'ofrece']), 1,
                         'dejarlo no vuelve a escribir «quedó disponible»: es una línea de «la soltaron»')
