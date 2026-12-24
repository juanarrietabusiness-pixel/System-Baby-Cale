"""«Mis entregas» como la abre un chofer en su celular: entrar con celular y PIN, la lista, tomar un pedido (dos a la
vez), marcar cómo salió, la sesión que se corta al suspender o cambiar el PIN y que de ahí no se llega a nada de
Odoo."""
import io
import re
from unittest.mock import patch

from PIL import Image

from odoo.addons.dcasa_choferes.controllers import main as ruta
from odoo.addons.dcasa_choferes.models import entrega as modelo_entrega
from odoo.tests import HttpCase, tagged

from .common import CELULAR_LUIS, CELULAR_MARIO, OTRO_PIN, PIN, ChoferesComun

# Desde el rediseño del 23 dic 2026 la página única se partió en pestañas. ``LISTA`` es la dirección de siempre (la de
# los avisos y la app instalada): ya no pinta nada, lleva a «Mías» si el chofer lleva algo y, si no, a «Disponibles».
LISTA = '/choferes/entregas'
DISPONIBLES = '/choferes/disponibles'
MIAS = '/choferes/mias'
HISTORIAL = '/choferes/historial'
CUENTA = '/choferes/cuenta'
PESTANAS = (DISPONIBLES, MIAS, '/choferes/ruta', HISTORIAL, CUENTA)
TEXTO_NO_COINCIDEN = 'Ese celular y ese PIN no coinciden'


def jpeg_chico():
    salida = io.BytesIO()
    Image.new('RGB', (80, 60), (30, 90, 200)).save(salida, 'JPEG')
    return salida.getvalue()


def sin_lo_que_cambia(html):
    """La página sin lo que cambia en cada respuesta (el nonce y el token): para comparar dos 404."""
    html = re.sub(r'nonce="[^"]+"', 'nonce=""', html)
    return re.sub(r'(name="csrf_token" value=")[^"]+', r'\1', html)


@tagged('post_install', '-at_install')
class TestRutasDelChofer(ChoferesComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.cookies = {}

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def entrar(self, nombre='luis', celular=CELULAR_LUIS, pin=PIN):
        """Una sesión nueva (como un teléfono distinto): entra y deja sus cookies guardadas bajo ``nombre``."""
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        respuesta = self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': celular, 'pin': pin},
                                  allow_redirects=False)
        self.cookies[nombre] = self.opener.cookies.copy()
        return respuesta

    def como(self, nombre):
        self.opener.cookies.clear()
        self.opener.cookies.update(self.cookies[nombre])

    def token(self):
        return self.csrf_de(self.url_open(CUENTA).text)       # «Cuenta» siempre trae un formulario (el de «Salir»)

    def post(self, ruta_post, datos=None, files=None, token=None):
        datos = dict(datos or {}, csrf_token=token or self.token())
        return self.url_open(ruta_post, data=datos, files=files, allow_redirects=False)

    def ver(self, ruta_get):
        return self.url_open(ruta_get, allow_redirects=False)

    def codigo(self, salida):
        return self.entrega_de(salida).codigo

    def llevar(self, nombre, chofer, salida=None):
        """El chofer entra y toma esa entrega (por el modelo, para preparar el caso)."""
        entrega = self.disponible(salida)
        entrega._tomar(chofer)
        self.entrar(nombre, chofer.celular, PIN)
        return entrega

    # -- entrar y salir ---------------------------------------------------------------------------------------------

    def test_la_pagina_de_entrar_y_sus_cabeceras(self):
        respuesta = self.ver('/choferes')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-store')
        self.assertIn('noindex', respuesta.headers['X-Robots-Tag'])
        self.assertEqual(respuesta.headers['Referrer-Policy'], 'no-referrer')
        csp = respuesta.headers['Content-Security-Policy']
        self.assertIn("default-src 'none'", csp)
        self.assertRegex(csp, r"style-src 'nonce-[\w-]+'")
        self.assertNotIn('script-src', csp, 'no hay script: lo que no se permite, no corre')
        self.assertNotIn('<script', respuesta.text)
        self.assertIn('action="/choferes/entrar"', respuesta.text)
        self.assertIn('width=device-width', respuesta.text)
        self.assertNotIn('style="', respuesta.text, 'sin estilos en línea: la CSP los frenaría')

    def test_sin_sesion_nada_se_abre(self):
        codigo = self.disponible().codigo
        for ruta_get in (LISTA, *PESTANAS, '/choferes/pin', f'/choferes/entrega/{codigo}'):
            with self.subTest(ruta_get):
                respuesta = self.ver(ruta_get)
                self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes'))
        self.assertEqual(self.ver(f'/choferes/entrega/{codigo}/fachada').status_code, 404)
        token = self.csrf_de(self.ver('/choferes').text)
        for ruta_post in (f'/choferes/entrega/{codigo}/tomar', f'/choferes/entrega/{codigo}/marcar', '/choferes/pin'):
            with self.subTest(ruta_post):
                respuesta = self.post(ruta_post, {'resultado': 'entregada'}, token=token)
                self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes'))
        self.env.invalidate_all()
        self.assertEqual(self.entrega_de(self.entrega_envio).estado, 'disponible')

    def test_entra_con_su_celular_en_cualquier_formato_y_su_pin(self):
        for celular in (CELULAR_LUIS, '60001111', '+507 6000 1111', '507-6000-1111'):
            with self.subTest(celular):
                respuesta = self.entrar(celular=celular)
                self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, LISTA))
        pagina = self.url_open(LISTA)
        self.assertEqual(pagina.status_code, 200)
        self.assertTrue(pagina.url.endswith(DISPONIBLES), 'sin pedidos tomados, entra a «Disponibles»')
        self.assertIn('Hola, Luis Inventado', self.url_open(CUENTA).text)
        salida = self.post('/choferes/salir')
        self.assertEqual((salida.status_code, salida.headers['Location']), (303, '/choferes'))
        self.assertEqual(self.ver(LISTA).headers['Location'], '/choferes', 'salió: ya no entra')

    def test_el_mismo_mensaje_si_no_existe_el_pin_esta_mal_no_tiene_pin_o_esta_bloqueado(self):
        self.env['dcasa.chofer'].create({'name': 'Sin PIN', 'celular': '6000-5555'})
        bloqueado = self.env['dcasa.chofer'].create({'name': 'Bloqueado', 'celular': '6000-6666'})
        bloqueado._guardar_pin(PIN)
        for _ in range(5):
            bloqueado._registrar_fallo()
        casos = {'no existe': ('6000-7777', PIN), 'PIN malo': (CELULAR_LUIS, OTRO_PIN), 'sin PIN': ('6000-5555', PIN),
                 'bloqueado con el PIN bueno': ('6000-6666', PIN), 'celular vacío': ('', PIN),
                 'PIN vacío': (CELULAR_LUIS, ''),
                 'celular largo': ('9' * 500, PIN)}
        cuerpos = set()
        for nombre, (celular, pin) in casos.items():
            with self.subTest(nombre):
                respuesta = self.entrar(celular=celular, pin=pin)
                self.assertEqual(respuesta.status_code, 200, 'se queda en la página de entrar')
                self.assertIn(TEXTO_NO_COINCIDEN, respuesta.text)
                cuerpos.add(re.search(r'<p class="aviso error" role="alert">(.*?)</p>', respuesta.text, re.S).group(1))
                self.assertNotIn('Hola,', respuesta.text)
        self.assertEqual(len(cuerpos), 1, 'un solo texto para todos los casos')
        self.assertEqual(self.ver(LISTA).headers['Location'], '/choferes')

    def test_comprueba_un_pin_de_mentira_para_que_el_tiempo_no_delate(self):
        with patch('odoo.addons.dcasa_choferes.models.chofer.PIN_CRYPT.dummy_verify') as falso:
            self.entrar(celular='6000-7777')                       # no existe
            self.assertEqual(falso.call_count, 1)
            self.entrar(celular=CELULAR_LUIS, pin=OTRO_PIN)         # existe, PIN malo: la comprobación es la de verdad
            self.assertEqual(falso.call_count, 1)

    def test_cinco_fallos_bloquean_aunque_despues_ponga_el_pin_bueno(self):
        for _ in range(5):
            self.entrar(pin=OTRO_PIN)
        self.env.invalidate_all()
        self.assertTrue(self.luis._bloqueado())
        self.assertIn(TEXTO_NO_COINCIDEN, self.entrar(pin=PIN).text)
        self.luis.with_user(self.ger).action_desbloquear()
        self.assertEqual(self.entrar(pin=PIN).status_code, 303)

    def test_la_entrada_tiene_tope_por_minuto(self):
        with patch.object(ruta, 'MAX_ENTRAR_POR_MINUTO', 3):
            respuestas = [self.entrar(celular='6000-7777') for _ in range(5)]
        self.assertEqual([r.status_code for r in respuestas], [200, 200, 200, 429, 429])
        self.assertIn('Retry-After', respuestas[-1].headers)
        self.assertIn('Un momento', respuestas[-1].text)

    def test_un_chofer_suspendido_o_archivado_no_entra(self):
        self.luis.sudo().write({'estado': 'suspendido'})
        respuesta = self.entrar()
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Tu cuenta no está activa', respuesta.text)
        self.assertEqual(self.ver(LISTA).headers['Location'], '/choferes')
        self.luis.sudo().write({'estado': 'activo', 'active': False})
        self.assertIn('Tu cuenta no está activa', self.entrar().text)

    def test_sin_pimienta_dice_que_no_esta_listo_en_vez_de_dar_500(self):
        with patch.dict('os.environ', {'DCASA_PIN_PEPPER': ''}):
            respuesta = self.entrar()
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Habla con Baby Caleb', respuesta.text)

    def test_sin_el_token_de_csrf_no_se_hace_nada(self):
        self.entrar()
        entrega = self.disponible()
        for ruta_post, datos in ((f'/choferes/entrega/{entrega.codigo}/tomar', {}), ('/choferes/salir', {}),
                                 ('/choferes/entrar', {'celular': CELULAR_LUIS, 'pin': PIN})):
            with self.subTest(ruta_post):
                respuesta = self.url_open(ruta_post, data=datos or {'x': '1'}, allow_redirects=False)
                self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(self.url_open(f'/choferes/entrega/{entrega.codigo}/tomar', data={'csrf_token': 'falso'},
                                       allow_redirects=False).status_code, 400)
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'disponible')

    # -- el PIN ------------------------------------------------------------------------------------------------------

    def test_con_un_pin_temporal_primero_elige_el_suyo(self):
        accion = self.luis.with_user(self.ger).action_reiniciar_pin()
        temporal = accion['params']['title'].rsplit(': ', 1)[1]
        self.assertEqual(self.entrar(pin=PIN).status_code, 200, 'el de antes ya no entra')
        respuesta = self.entrar(pin=temporal)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes/pin'))
        for ruta_get in (LISTA, *PESTANAS, f'/choferes/entrega/{self.disponible().codigo}'):
            self.assertEqual(self.ver(ruta_get).headers['Location'], '/choferes/pin', 'no ve nada sin elegir el PIN')
        pagina = self.url_open('/choferes/pin').text
        self.assertIn('Elige tu PIN', pagina)
        self.assertNotIn('Tu PIN de ahora', pagina, 'con uno temporal no se pide el de ahora')
        token = self.csrf_de(pagina)
        for pin, pin2, texto in (('111111', '111111', 'muy fácil de adivinar'), ('123456', '123456', 'seguidos'),
                                 ('12', '12', 'son 6 números'), ('abcdef', 'abcdef', 'solo números'),
                                 ('60001111', '60001111', 'son 6 números'), ('735190', '735191', 'no coinciden')):
            with self.subTest(pin):
                respuesta = self.url_open('/choferes/pin', data={'csrf_token': token, 'pin': pin, 'pin2': pin2})
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn(texto, respuesta.text)
        respuesta = self.url_open('/choferes/pin', data={'csrf_token': token, 'pin': OTRO_PIN, 'pin2': OTRO_PIN},
                                  allow_redirects=False)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, LISTA))
        self.assertEqual(self.ver(DISPONIBLES).status_code, 200, 'la sesión de ahora sigue valiendo')
        self.env.invalidate_all()
        self.assertFalse(self.luis.pin_temporal)
        self.assertTrue(self.luis._pin_correcto(OTRO_PIN))
        self.assertFalse(self.luis._pin_correcto(temporal))
        self.assertTrue(any('eligió su PIN' in (m.body or '') for m in self.luis.message_ids))

    def test_cambiar_el_pin_pide_el_de_ahora_y_cierra_las_otras_sesiones(self):
        self.entrar('telefono')
        self.entrar('tableta')
        self.como('telefono')
        pagina = self.url_open('/choferes/pin').text
        self.assertIn('Tu PIN de ahora', pagina)
        token = self.csrf_de(pagina)
        malo = self.url_open('/choferes/pin', data={'csrf_token': token, 'pin_actual': OTRO_PIN, 'pin': '735190',
                                                    'pin2': '735190'})
        self.assertIn('no coincide', malo.text)
        self.env.invalidate_all()
        self.assertEqual(self.luis.intentos_fallidos, 1)
        bueno = self.url_open('/choferes/pin', data={'csrf_token': token, 'pin_actual': PIN, 'pin': OTRO_PIN,
                                                     'pin2': OTRO_PIN}, allow_redirects=False)
        self.assertEqual(bueno.headers['Location'], LISTA)
        self.assertEqual(self.ver(DISPONIBLES).status_code, 200, 'este teléfono sigue dentro')
        self.como('tableta')
        self.assertEqual(self.ver(LISTA).headers['Location'], '/choferes', 'la otra sesión ya no vale')

    def test_suspender_o_reiniciar_el_pin_corta_la_sesion_en_la_siguiente_peticion(self):
        self.entrar('luis')
        self.assertEqual(self.ver(DISPONIBLES).status_code, 200)
        self.luis.with_user(self.ger).action_suspender()
        for ruta_get in (LISTA, *PESTANAS):
            self.assertEqual(self.ver(ruta_get).headers['Location'], '/choferes', ruta_get)
        self.luis.with_user(self.ger).action_activar()
        self.assertEqual(self.ver(DISPONIBLES).headers['Location'], '/choferes', 'la sesión no revive sola')
        self.entrar('luis')
        self.assertEqual(self.ver(DISPONIBLES).status_code, 200)
        self.luis.with_user(self.ger).action_reiniciar_pin()
        for ruta_get in (LISTA, *PESTANAS):
            self.assertEqual(self.ver(ruta_get).headers['Location'], '/choferes', ruta_get)

    # -- la lista y un pedido ----------------------------------------------------------------------

    def test_la_lista_trae_zona_km_y_que_lleva_y_nada_privado(self):
        self.entrar()
        pagina = self.url_open(DISPONIBLES)
        self.assertEqual(pagina.status_code, 200)
        texto = pagina.text
        self.assertIn('Barrio Inventado, La Chorrera', texto)
        self.assertIn('12,5 km', texto)
        self.assertIn('ZZCAMA DE PRUEBA', texto)
        self.assertIn('ZZMESA DE PRUEBA', texto)
        self.assertRegex(texto, r'ENT-\d{5}')
        self.assertIn('http-equiv="refresh"', texto, 'se actualiza sola')
        self.assertEqual(texto.count('Ver detalle'), 2, 'la de envío y la del flete')
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        for privado in ('Calle de prueba', '6000-0001', 'Rosa', 'portón', 'waze', 'api.whatsapp.com', 'tel:'):
            self.assertNotIn(privado, texto)
        self.assertNotIn('$', texto, 'ni un solo precio')

    def test_la_lista_se_pone_al_dia_sola_con_lo_que_se_va_pagando(self):
        self.entrar()
        self.assertEqual(self.url_open(DISPONIBLES).text.count('Ver detalle'), 2)
        pedido, salida = self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio)
        self.assertEqual(self.url_open(DISPONIBLES).text.count('Ver detalle'), 2, 'la sincronía espera un minuto')
        modelo_entrega._ULTIMA_SINCRONIA.clear()
        self.assertEqual(self.url_open(DISPONIBLES).text.count('Ver detalle'), 3)

    def test_la_vista_previa_no_ensena_la_direccion_y_tomar_la_ensena(self):
        self.entrar()
        codigo = self.disponible().codigo
        previa = self.url_open(f'/choferes/entrega/{codigo}')
        self.assertEqual(previa.status_code, 200)
        self.assertIn('Tomar este pedido', previa.text)
        self.assertIn('Barrio Inventado, La Chorrera', previa.text)
        for privado in ('Calle de prueba', '6000-0001', 'Rosa', 'waze'):
            self.assertNotIn(privado, previa.text)
        respuesta = self.post(f'/choferes/entrega/{codigo}/tomar')
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, f'/choferes/entrega/{codigo}'))
        pedido = self.url_open(f'/choferes/entrega/{codigo}')
        texto = pedido.text
        self.assertIn('Listo, es tuya', texto)
        # «Ya voy en camino» se ve: no hereda la letra blanca del enlace «Salir» de la franja azul (23 dic 2026).
        self.assertIn('Ya voy en camino', texto)
        self.assertRegex(texto, r'<form[^>]*class="ya-voy"[^>]*/en-camino')
        self.assertNotRegex(texto, r'<form[^>]*class="salir"[^>]*/en-camino')
        self.assertIn('Calle de prueba 1', texto)
        self.assertIn('Casa verde de portón negro', texto)
        self.assertIn('Rosa, su mamá', texto)
        self.assertIn('6000-0001', texto)
        self.assertIn('href="tel:60000001"', texto)
        self.assertIn('https://waze.com/ul?ll=', texto)
        self.assertIn('https://www.google.com/maps/dir/', texto)
        self.assertIn('https://api.whatsapp.com/send?phone=50760000001', texto)
        self.assertIn('Ruta sin corredores', texto)
        for boton in ('Entregado', 'No estuvo en casa', 'Se devolvió'):
            self.assertIn(boton, texto)
        self.assertNotIn('Tomar este pedido', texto)
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        self.assertNotIn(self.pedido_envio.name, texto)
        self.env.invalidate_all()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(self.libro(entrega)[-1], ('toma', 'disponible', 'tomada', 'chofer'))
        # Toca «tomar» otra vez (doble toque): no repite nada.
        otra = self.post(f'/choferes/entrega/{codigo}/tomar')
        self.assertEqual(otra.headers['Location'], f'/choferes/entrega/{codigo}')
        self.env.invalidate_all()
        self.assertEqual(len(entrega.evento_ids), 2)
        # Lo que lleva sale en «Mías» (ahí lo lleva la dirección de siempre), y ya no entre las disponibles.
        self.assertEqual(self.ver(LISTA).headers['Location'], MIAS)
        mias = self.url_open(LISTA).text
        self.assertIn(entrega.name, mias)
        self.assertIn('Ver el pedido', mias)
        self.assertIn('Calle de prueba 1', mias)
        disponibles = self.url_open(DISPONIBLES).text
        self.assertEqual(disponibles.count('Ver detalle'), 1)
        self.assertNotIn(entrega.name, disponibles)
        self.assertNotIn('Calle de prueba', disponibles)

    def test_la_lista_va_por_cercania_y_zona_sin_agregar_datos(self):
        def cliente_en(nombre, zona, km, telefono):
            lugar = self.env['dcasa.envio.lugar'].create({'name': zona, 'dist': 'La Chorrera', 'km': km})
            cliente = self.cliente(nombre, telefono=telefono, calle='Calle de prueba 9')
            cliente.write({'partner_latitude': 8.9, 'partner_longitude': -79.8, 'dcasa_ubic_origen': 'pin',
                           'dcasa_ubic_confirmada': True, 'dcasa_barriada': zona, 'dcasa_distrito': 'La Chorrera',
                           'dcasa_ubic_lugar_id': lugar.id})
            return cliente
        lejano = cliente_en('CLIENTE DE PRUEBA LEJANO', 'Zona Lejana', 40, '6000-3333')
        cercano = cliente_en('CLIENTE DE PRUEBA CERCANO', 'Barrio Cercano', 3, '6000-4444')
        # Llegan en este orden: lejano, cercano, el de siempre (12,5 km), otro cercano y uno sin kilómetros (el flete).
        _p1, salida_lejos = self.venta(lejano, [(self.cama, 1)], metodo=self.metodo_envio)
        _p2, salida_cerca = self.venta(cercano, [(self.cama, 1)], metodo=self.metodo_envio)
        _p3, salida_cerca_2 = self.venta(cercano, [(self.cama, 1)], metodo=self.metodo_envio)
        self.sincronizar()
        esperado = [self.entrega_de(s).name for s in (salida_cerca, salida_cerca_2, self.entrega_envio, salida_lejos,
                                                       self.entrega_flete)]
        self.entrar()
        disponibles = self.url_open(DISPONIBLES).text
        self.assertEqual(re.findall(r'class="num">(ENT-\d+)<', disponibles), esperado)
        # Lo que lleva también sale por cercanía, sin importar cuál tomó primero.
        self.entrega_de(salida_lejos)._tomar(self.luis)
        self.entrega_de(salida_cerca)._tomar(self.luis)
        llevo = self.url_open(MIAS).text
        self.assertEqual(re.findall(r'class="num">(ENT-\d+)<', llevo),
                         [self.entrega_de(salida_cerca).name, self.entrega_de(salida_lejos).name])
        # El orden no agregó nada a lo que ve el chofer: ni dinero ni la clave de orden.
        texto = self.url_open(DISPONIBLES).text + llevo
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        self.assertNotIn('cercania', texto)

    def test_dos_choferes_a_la_vez_solo_uno_la_toma(self):
        self.entrar('luis', CELULAR_LUIS)
        self.entrar('mario', CELULAR_MARIO)
        codigo = self.disponible().codigo
        self.como('luis')
        self.assertEqual(self.ver(DISPONIBLES).status_code, 200)
        self.como('mario')
        self.assertIn(codigo, self.url_open(DISPONIBLES).text, 'los dos la ven en su lista')
        self.como('luis')
        tomada = self.post(f'/choferes/entrega/{codigo}/tomar')
        self.assertEqual(tomada.headers['Location'], f'/choferes/entrega/{codigo}')
        self.como('mario')
        respuesta = self.post(f'/choferes/entrega/{codigo}/tomar')
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, DISPONIBLES))
        lista = self.url_open(DISPONIBLES).text
        self.assertIn('Ya la tomó otro chofer', lista)
        self.assertNotIn(codigo, lista)
        self.env.invalidate_all()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.chofer_id, self.luis)
        self.assertEqual([t[0] for t in self.libro(entrega)], ['ofrece', 'toma'])

    def test_el_mensaje_de_que_ya_la_tomo_otro_sale_en_la_lista(self):
        self.entrar('luis', CELULAR_LUIS)
        self.entrar('mario', CELULAR_MARIO)
        codigo = self.disponible().codigo
        self.como('luis')
        self.post(f'/choferes/entrega/{codigo}/tomar')
        self.como('mario')
        self.post(f'/choferes/entrega/{codigo}/tomar')
        self.assertIn('Ya la tomó otro chofer', self.url_open(DISPONIBLES).text)

    def test_un_pedido_ajeno_y_uno_inventado_dan_la_misma_respuesta(self):
        entrega = self.llevar('luis', self.luis)
        self.entrar('mario', CELULAR_MARIO)
        self.como('mario')
        inventado = self.ver('/choferes/entrega/codigoInventado123')
        ajeno = self.ver(f'/choferes/entrega/{entrega.codigo}')
        self.assertEqual((inventado.status_code, ajeno.status_code), (404, 404))
        self.assertEqual(sin_lo_que_cambia(ajeno.text), sin_lo_que_cambia(inventado.text))
        token = self.token()
        for codigo in (entrega.codigo, 'codigoInventado123'):
            respuesta = self.post(f'/choferes/entrega/{codigo}/marcar', {'resultado': 'entregada'}, token=token)
            self.assertEqual(respuesta.status_code, 404, f'marcar {codigo}')
        # Tomar uno que ya lleva otro y tomar uno inventado: la misma respuesta (y el mismo aviso).
        avisos = set()
        for codigo in (entrega.codigo, 'codigoInventado123'):
            respuesta = self.post(f'/choferes/entrega/{codigo}/tomar', token=token)
            self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, DISPONIBLES),
                             f'tomar {codigo}')
            avisos.add(re.search(r'<p[^>]*class="aviso error"[^>]*>(.*?)</p>', self.url_open(DISPONIBLES).text, re.S)
                       .group(1))
        self.assertEqual(len(avisos), 1)
        self.assertEqual(self.ver(f'/choferes/entrega/{entrega.codigo}/fachada').status_code, 404)
        for corto in ('a', 'x' * 100, '%00', 'ñ' * 12):
            self.assertEqual(self.ver(f'/choferes/entrega/{corto}').status_code, 404, corto)
        self.assertNotIn('Calle de prueba', ajeno.text)
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis), 'nada cambió')

    def test_la_lista_de_otro_chofer_no_trae_lo_que_lleva_alguien_mas(self):
        entrega = self.llevar('luis', self.luis)
        self.entrar('mario', CELULAR_MARIO)
        self.assertEqual(self.ver(LISTA).headers['Location'], DISPONIBLES, 'Mario no lleva nada')
        for pestana in PESTANAS:
            pagina = self.url_open(pestana).text
            with self.subTest(pestana):
                self.assertNotIn(entrega.codigo, pagina)
                self.assertNotIn(entrega.name, pagina)
                self.assertNotIn('Calle de prueba', pagina)
        self.assertIn('No llevas ningún pedido', self.url_open(MIAS).text)

    def test_de_la_sesion_del_chofer_no_se_llega_a_nada_de_odoo(self):
        self.llevar('luis', self.luis)
        carga = {'jsonrpc': '2.0', 'method': 'call', 'params': {
            'model': 'sale.order', 'method': 'search_read', 'args': [[]],
            'kwargs': {'fields': ['name', 'amount_total']}}}
        respuesta = self.url_open('/web/dataset/call_kw/sale.order/search_read', json=carga, allow_redirects=False)
        self.assertNotIn(self.pedido_envio.name, respuesta.text)
        datos = respuesta.json()
        self.assertIn('error', datos)
        self.assertNotIn('result', datos)
        for ruta_odoo in ('/odoo', '/odoo/action-sale.action_orders', '/my/orders', '/my/invoices'):
            respuesta = self.url_open(ruta_odoo, allow_redirects=False)
            with self.subTest(ruta_odoo):
                self.assertNotEqual(respuesta.status_code, 200)
                self.assertNotIn(self.pedido_envio.name, respuesta.text)

    # -- cómo salió --------------------------------------------------------------------------------

    def test_marca_entregado_con_nota_y_foto(self):
        entrega = self.llevar('luis', self.luis)
        archivos = {'foto': ('casa.jpg', jpeg_chico(), 'image/jpeg')}
        respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar',
                              {'resultado': 'entregada', 'nota': 'Lo recibió Rosa'}, files=archivos)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, LISTA))
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'entregada')
        evento = entrega.evento_ids[-1]
        self.assertEqual((evento.tipo, evento.origen, evento.chofer_id, evento.nota),
                         ('entrega', 'chofer', self.luis, 'Lo recibió Rosa'))
        self.assertTrue(evento.foto)
        lista = self.url_open(LISTA).text
        self.assertIn('Listo: quedó anotado como «Entregado»', lista)
        self.assertNotIn(entrega.name, lista, 'ya no lo lleva y no es un disponible: está en su historial')
        historial = self.url_open(HISTORIAL).text
        self.assertIn(entrega.name, historial)
        self.assertIn('Entregada', historial)
        for pagina in (lista, historial):
            self.assertNotIn('Calle de prueba', pagina, 'ya no ve la dirección')
        cerrada = self.url_open(f'/choferes/entrega/{entrega.codigo}')
        self.assertEqual(cerrada.status_code, 200)
        self.assertIn('ya no se ven', cerrada.text)
        for privado in ('Calle de prueba', '6000-0001', 'waze', 'tel:'):
            self.assertNotIn(privado, cerrada.text)
        # Marcar otra vez: no repite nada.
        otra = self.post(f'/choferes/entrega/{entrega.codigo}/marcar',
                         {'resultado': 'devuelta', 'nota': 'ahora se devolvió'})
        self.assertEqual(otra.headers['Location'], LISTA)
        self.assertIn('ya lo marcaste', self.url_open(LISTA).text)
        self.env.invalidate_all()
        self.assertEqual((entrega.estado, len(entrega.evento_ids)), ('entregada', 3))

    def test_entregado_sin_nota_ni_foto(self):
        entrega = self.llevar('luis', self.luis)
        respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar', {'resultado': 'entregada', 'nota': ''})
        self.assertEqual(respuesta.headers['Location'], LISTA)
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'entregada')

    def test_no_estuvo_y_se_devolvio_piden_la_nota_y_se_queda_en_la_pantalla(self):
        entrega = self.llevar('luis', self.luis)
        for resultado in ('no_estuvo', 'devuelta'):
            respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar', {'resultado': resultado, 'nota': ' '})
            with self.subTest(resultado):
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn('Cuéntanos en una frase qué pasó', respuesta.text)
                titulo = 'No estuvo en casa' if resultado == 'no_estuvo' else 'Se devolvió'
                self.assertRegex(respuesta.text, rf'<details open="open">\s*<summary>{titulo}')
                self.assertIn('Calle de prueba 1', respuesta.text, 'sigue viendo adónde llevarlo')
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'tomada')
        respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar',
                              {'resultado': 'no_estuvo', 'nota': 'Nadie abrió'})
        self.assertEqual(respuesta.headers['Location'], LISTA)
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'no_estuvo')
        self.assertIn('Listo: quedó anotado como «No estuvo en casa»', self.url_open(LISTA).text)

    def test_se_devolvio_por_la_pantalla_avisa_y_no_toca_nada(self):
        entrega = self.llevar('luis', self.luis)
        factura = self.pedido_envio.invoice_ids
        residual, cama = factura.amount_residual, self.existencia(self.cama)
        respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar',
                              {'resultado': 'devuelta', 'nota': 'Se mudaron'})
        self.assertEqual(respuesta.headers['Location'], LISTA)
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'devuelta')
        self.assertEqual((factura.amount_residual, self.existencia(self.cama)), (residual, cama))
        self.assertTrue(self.entrega_envio.activity_ids.filtered(lambda a: 'devolvió' in (a.summary or '')))

    def test_una_foto_que_no_sirve_o_un_resultado_inventado_no_cierran_nada(self):
        entrega = self.llevar('luis', self.luis)
        mala = self.post(f'/choferes/entrega/{entrega.codigo}/marcar', {'resultado': 'entregada', 'nota': 'x'},
                         files={'foto': ('casa.jpg', b'no es una foto', 'image/jpeg')})
        self.assertEqual(mala.status_code, 200)
        self.assertIn('No pudimos abrir esa foto', mala.text)
        for inventado in ('cancelada', 'tomada', '', 'entregada ; --'):
            respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar', {'resultado': inventado, 'nota': 'x'})
            with self.subTest(inventado):
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn('qué quieres marcar', respuesta.text)
        self.env.invalidate_all()
        self.assertEqual(entrega.estado, 'tomada')

    def test_la_nota_no_inyecta_html_en_ninguna_pantalla(self):
        entrega = self.llevar('luis', self.luis)
        respuesta = self.post(f'/choferes/entrega/{entrega.codigo}/marcar',
                              {'resultado': 'no_estuvo', 'nota': '<script>alert(1)</script>'})
        self.assertEqual(respuesta.headers['Location'], LISTA)
        # La nota que queda en una repetición con error también va escapada.
        otra = self.disponible(self.entrega_flete)
        otra._tomar(self.luis)
        error = self.post(f'/choferes/entrega/{otra.codigo}/marcar',
                          {'resultado': 'devuelta', 'nota': '<img src=x onerror=1>'}, files={
                              'foto': ('x.jpg', b'no es', 'image/jpeg')})
        self.assertNotIn('<img src=x', error.text)
        self.assertIn('&lt;img src=x', error.text)

    def test_la_foto_de_la_casa_es_solo_de_quien_lleva_el_pedido(self):
        self.cliente_envio._dcasa_poner_fachada(jpeg_chico())
        self.entrar('luis')
        self.entrar('mario', CELULAR_MARIO)
        entrega = self.disponible()
        self.como('luis')
        fachada = f'/choferes/entrega/{entrega.codigo}/fachada'
        self.assertEqual(self.ver(fachada).status_code, 404, 'antes de tomarla no')
        entrega._tomar(self.luis)
        respuesta = self.ver(fachada)
        self.assertEqual((respuesta.status_code, respuesta.headers['Content-Type']), (200, 'image/jpeg'))
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-store')
        pedido = self.url_open(f'/choferes/entrega/{entrega.codigo}').text
        self.assertIn(f'src="{fachada}"', pedido)
        self.como('mario')
        self.assertEqual(self.ver(fachada).status_code, 404)

    def test_las_peticiones_tienen_tope(self):
        self.entrar()
        with patch.object(ruta, 'MAX_POR_MINUTO', 4):
            respuestas = [self.ver(DISPONIBLES) for _ in range(6)]
        self.assertEqual([r.status_code for r in respuestas], [200, 200, 200, 200, 429, 429])
        self.assertIn('Retry-After', respuestas[-1].headers)
        self.assertIn('Un momento', respuestas[-1].text)
