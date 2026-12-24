"""El rediseño de la aplicación de los choferes (tanda 1, 23 dic 2026): la barra de cinco pestañas (Disponibles · Mías ·
Ruta · Historial · Cuenta), la vista en lista o por zona y el orden que escoge cada chofer, la tarjeta corta con el
peaje, el detalle antes de tomar con la ruta hasta el CENTRO de la zona (nunca a la casa), el paso a paso de un pedido
tomado, el historial por día, los estados vacíos y el modo oscuro.

Lo que no cambia y aquí se vuelve a comprobar en las pantallas nuevas: sin dinero, sin nada de la clienta antes de
tomar,
sin script y con la misma CSP, y la misma respuesta para un pedido ajeno y uno inventado."""
import math
import re
from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytz
from psycopg2 import IntegrityError

from odoo import fields
from odoo.addons.dcasa_base import DCASA_TZ
from odoo.exceptions import AccessError
from odoo.tests import BaseCase, HttpCase, tagged
from odoo.tools import mute_logger

from ..models import entrega as modelo_entrega
from ..motor import reglas
from . import test_navegador
from .common import CELULAR_LUIS, CELULAR_MARIO, PIN, ChoferesComun

LISTA = '/choferes/entregas'
DISPONIBLES = '/choferes/disponibles'
MIAS = '/choferes/mias'
RUTA = '/choferes/ruta'
HISTORIAL = '/choferes/historial'
CUENTA = '/choferes/cuenta'
PESTANAS = {DISPONIBLES: 'Disponibles', MIAS: 'Mías', RUTA: 'Mi ruta', HISTORIAL: 'Historial', CUENTA: 'Cuenta'}
NUMEROS = r'class="num">(ENT-\d+)<'
# Lo de la clienta que no puede salir antes de tomar el pedido (los datos de «CLIENTE DE PRUEBA ENVIO» de common.py).
PRIVADO = ('Calle de prueba', '6000-0001', '6000-9999', 'Rosa', 'portón', 'CLIENTE DE PRUEBA', 'waze', 'tel:',
           'whatsapp', '/fachada', '8.9011', '79.8011')
# La lista hacía 16 consultas de datos antes del rediseño (más la sesión y los ajustes). Con margen para versiones.
TOPE_DE_CONSULTAS = 40


def plano(html):
    """El texto de la página, sin etiquetas y con los espacios juntos."""
    return ' '.join(re.sub(r'<[^>]+>', ' ', html).split())


@tagged('post_install', '-at_install')
class TestReglasDelRediseno(BaseCase):
    """Las reglas nuevas, sin base de datos."""

    def test_las_claves_nuevas_son_de_la_zona_y_no_de_dinero_ni_del_cliente(self):
        self.assertIn('peaje', reglas.CLAVES_DISPONIBLE)
        self.assertIn('ruta_zona', reglas.CLAVES_DISPONIBLE)
        self.assertIn('tomada_hace', reglas.CLAVES_TOMADA)
        self.assertNotIn('tomada_hace', reglas.CLAVES_DISPONIBLE)
        permitidas = set(reglas.CLAVES_DISPONIBLE) | set(reglas.CLAVES_TOMADA) | set(reglas.CLAVES_HISTORIAL)
        # ``pago`` entró el 23 dic 2026 (así en el origen: el chofer ve lo que se le paga por el viaje). Es la única
        # clave de dinero, con forma fija (``reglas.pago_limpio``), y solo la llena ``dcasa_choferes_cuentas``.
        for prohibida in ('precio', 'total', 'monto', 'saldo', 'factura', 'venta', 'pedido', 'paga', 'tarifa',
                          'envio', 'order_id', 'vendedora', 'lat', 'lon', 'punto'):
            self.assertNotIn(prohibida, permitidas)
        self.assertIn('pago', reglas.CLAVES_DISPONIBLE)
        # Antes de tomar sigue sin haber nada de la clienta (ni su ruta puerta a puerta).
        for privada in ('cliente', 'direccion', 'direccion_mapa', 'telefono', 'referencia', 'recibe', 'nota_venta',
                        'waze', 'google', 'sin_punto', 'foto_casa', 'respaldo', 'avisar_llegue'):
            self.assertNotIn(privada, reglas.CLAVES_DISPONIBLE)

    def test_el_punto_de_la_zona_solo_sale_de_un_barrio_o_un_corregimiento(self):
        self.assertEqual(reglas.punto_de_zona(8.9011, -79.8011, 'barrio'), '8.90110,-79.80110')
        self.assertEqual(reglas.punto_de_zona(8.9, -79.8, 'corregimiento'), '8.90000,-79.80000')
        # Un edificio o un lugar conocido son un punto demasiado preciso para enseñarlo antes de tomar.
        for tipo in ('edificio', 'referencia', '', None, False, 'BARRIO', 5):
            self.assertEqual(reglas.punto_de_zona(8.9, -79.8, tipo), '', repr(tipo))
        for lat, lon in ((0, 0), (0.0, 0.0), (None, -79.8), (8.9, None), ('8.9', '-79.8'), (True, True),
                         (math.nan, -79.8), (math.inf, 1), (91, 0), (8.9, 181), (-91, -181)):
            self.assertEqual(reglas.punto_de_zona(lat, lon, 'barrio'), '', (lat, lon))

    def test_la_vista_y_el_orden_que_escoge_el_chofer(self):
        self.assertEqual([clave for clave, _ in reglas.VISTAS_DEL_CHOFER], ['lista', 'zona'])
        self.assertEqual([clave for clave, _ in reglas.ORDENES_DEL_CHOFER], ['tienda', 'cerca', 'lejos', 'antiguo'])
        for raro in (None, '', 'mapa', 5, True, 'ZONA'):
            self.assertEqual(reglas.vista_del_chofer(raro), 'lista')
            self.assertEqual(reglas.eleccion_de_orden(raro), 'tienda')
        self.assertEqual(reglas.vista_del_chofer('zona'), 'zona')
        self.assertEqual(reglas.eleccion_de_orden('lejos'), 'lejos')
        # Lo que escoge el chofer manda; si no escogió, vale el ajuste de Gerencia (y si ese no sirve, el de fábrica).
        self.assertEqual(reglas.orden_para_el_motorizado('cerca', 'antiguo'), reglas.ORDEN_CERCANIA)
        self.assertEqual(reglas.orden_para_el_motorizado('lejos', 'antiguo'), reglas.ORDEN_LEJOS)
        self.assertEqual(reglas.orden_para_el_motorizado('antiguo', 'lejos'), reglas.ORDEN_ANTIGUO)
        self.assertEqual(reglas.orden_para_el_motorizado('tienda', 'lejos'), reglas.ORDEN_LEJOS)
        self.assertEqual(reglas.orden_para_el_motorizado('tienda', None), reglas.ORDEN_LISTA_DE_FABRICA)
        self.assertEqual(reglas.orden_para_el_motorizado('inventado', 'raro'), reglas.ORDEN_LISTA_DE_FABRICA)
        # Las palabras de la dirección no dicen cómo se llama el orden por dentro.
        for clave in ('tienda', 'cerca'):
            self.assertNotIn(clave, reglas.ORDENES_VALIDOS)

    def test_agrupar_por_zona_no_cambia_el_orden_ni_agrega_datos(self):
        pedidos = [
            {'codigo': 'a', 'zona': 'Barrio Árbol, La Chorrera', 'km': '4 km', 'peaje': False},
            {'codigo': 'b', 'zona': 'Villa Zeta, Capira', 'km': '27 km', 'peaje': True},
            {'codigo': 'c', 'zona': 'BARRIO ARBOL, la chorrera ', 'km': '4 km', 'peaje': False},
            {'codigo': 'd', 'zona': '', 'km': ''},
            {'codigo': 'e', 'zona': 'Sin Coma'},
        ]
        grupos = reglas.agrupar_por_zona(pedidos)
        self.assertEqual([[p['codigo'] for p in g['pedidos']] for g in grupos], [['a', 'c'], ['b'], ['d'], ['e']])
        self.assertEqual([(g['titulo'], g['sub'], g['km'], g['peaje']) for g in grupos], [
            ('Barrio Árbol', 'La Chorrera', '4 km', False), ('Villa Zeta', 'Capira', '27 km', True),
            ('Zona por confirmar', '', '', False), ('Sin Coma', '', '', False)])
        self.assertEqual(grupos[2]['llave'], '', 'sin zona no hay llave: no se puede «marcar la zona»')
        self.assertEqual(set(grupos[0]), {'llave', 'titulo', 'sub', 'km', 'peaje', 'pedidos'})
        self.assertEqual(reglas.agrupar_por_zona([]), [])
        self.assertEqual(reglas.agrupar_por_zona(None), [])
        # «Marcar los N»: los de esa zona, sin acentos ni mayúsculas; una llave vacía o rara no marca nada.
        self.assertEqual(reglas.codigos_de_la_zona(pedidos, grupos[0]['llave']), {'a', 'c'})
        self.assertEqual(reglas.codigos_de_la_zona(pedidos, ' Barrio ARBOL, La Chorrera'), {'a', 'c'})
        for rara in ('', None, 5, ['x'], 'no existe', '%', "' OR 1=1 --"):
            self.assertEqual(reglas.codigos_de_la_zona(pedidos, rara), set(), repr(rara))

    def test_los_textos_cortos(self):
        productos = [{'cantidad': '1', 'nombre': 'Cama'}, {'cantidad': '2', 'nombre': 'Mesa'},
                     {'cantidad': '1', 'nombre': 'Silla'}, {'cantidad': '4', 'nombre': 'Cojín'}, 'basura']
        self.assertEqual(reglas.resumen_de_productos(productos), '1 × Cama · 2 × Mesa · 1 × Silla y 1 más')
        self.assertEqual(reglas.resumen_de_productos(productos[:2]), '1 × Cama · 2 × Mesa')
        self.assertEqual(reglas.resumen_de_productos(productos, 6), '1 × Cama · 2 × Mesa · 1 × Silla · 4 × Cojín')
        self.assertEqual(reglas.resumen_de_productos(None), '')
        self.assertEqual([reglas.hace_txt(s) for s in (0, 59, 60, 3599, 3600, 86400, 3 * 86400, -5)],
                         ['ahora', 'ahora', 'hace 1 min', 'hace 59 min', 'hace 1 h', 'hace 1 día', 'hace 3 días',
                          'ahora'])
        for raro in (None, 'x', True, math.nan, math.inf):
            self.assertEqual(reglas.hace_txt(raro), '')
            self.assertEqual(reglas.llego_hace(raro), '')
        self.assertEqual(reglas.llego_hace(300), 'llegó hace 5 min')
        self.assertEqual(reglas.llego_hace(10), 'llegó ahora')
        self.assertEqual(reglas.cuantos_txt(1, 'pedido', 'pedidos'), '1 pedido')
        self.assertEqual(reglas.cuantos_txt(0, 'pedido', 'pedidos'), '0 pedidos')
        self.assertEqual(reglas.partes_de_zona('Barrio Colón, La Chorrera'), ('Barrio Colón', 'La Chorrera'))
        self.assertEqual(reglas.partes_de_zona(None), ('', ''))
        # El numerito de la pestaña nunca pasa de dos cifras.
        self.assertEqual([reglas.globo(n) for n in (0, 1, 99, 100, 128)], ['0', '1', '99', '99+', '99+'])
        for raro in (None, '5', True, -1, 2.5):
            self.assertEqual(reglas.globo(raro), '')

    def test_la_hora_y_el_dia_del_historial(self):
        self.assertEqual(reglas.hora_txt(datetime(2026, 12, 23, 15, 40)), '3:40 p. m.')
        self.assertEqual(reglas.hora_txt(datetime(2026, 12, 23, 0, 5)), '12:05 a. m.')
        self.assertEqual(reglas.hora_txt(datetime(2026, 12, 23, 12, 0)), '12:00 p. m.')
        self.assertEqual(reglas.hora_txt(None), '')
        hoy = date(2026, 12, 23)       # miércoles
        self.assertEqual(reglas.dia_txt(hoy, hoy), 'Hoy · miércoles 23')
        self.assertEqual(reglas.dia_txt(date(2026, 12, 22), hoy), 'Ayer · martes 22')
        self.assertEqual(reglas.dia_txt(date(2026, 12, 20), hoy), 'domingo 20')
        self.assertEqual(reglas.dia_txt(None, hoy), '')

    def test_los_dias_de_historial_van_de_uno_a_un_mes_y_lo_raro_cuenta_como_de_fabrica(self):
        self.assertEqual(reglas.DIAS_HISTORIAL, 7)
        self.assertEqual([reglas.dias_historial_vigentes(d) for d in (1, 3, 7, 31)], [1, 3, 7, 31])
        for raro in (0, -1, 32, 1000, None, '7', 7.0, True):
            self.assertEqual(reglas.dias_historial_vigentes(raro), 7, repr(raro))

    def test_el_numero_que_vio_el_chofer_solo_vale_si_tiene_forma_de_numero_de_entrega(self):
        self.assertEqual(reglas.numero_visto('ENT-00042'), 'ENT-00042')
        for raro in (None, '', 'S00042', 'ENT-', 'ENT-00042 <b>', '<script>', 'ENT-1234567890', ' ENT-00042', 5,
                     'ent-00042', 'ENT-00042\nENT-00043'):
            self.assertEqual(reglas.numero_visto(raro), '', repr(raro))
        self.assertEqual(reglas.lista_de_numeros(['ENT-1']), 'ENT-1')
        self.assertEqual(reglas.lista_de_numeros(['ENT-1', 'ENT-2']), 'ENT-1 y ENT-2')
        self.assertEqual(reglas.lista_de_numeros(['ENT-1', '', 'ENT-2', 'ENT-3']), 'ENT-1, ENT-2 y ENT-3')
        self.assertEqual(reglas.lista_de_numeros([]), '')


class PestanasComun(ChoferesComun):
    """Entrar como un chofer por HTTP y pedidos en varias zonas."""

    def setUp(self):
        super().setUp()
        self.cookies = {}
        self.celulares = 0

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

    def post(self, ruta_post, datos=None):
        datos = dict(datos or {}, csrf_token=self.csrf_de(self.url_open(CUENTA).text))
        return self.url_open(ruta_post, data=datos, allow_redirects=False)

    def ver(self, ruta_get):
        return self.url_open(ruta_get, allow_redirects=False)

    def flash(self, ruta_get=LISTA):
        pagina = self.url_open(ruta_get).text
        encontrado = re.search(r'<p[^>]*role="status"[^>]*>\s*(.*?)</p>', pagina, re.S)
        return ' '.join(encontrado.group(1).split()) if encontrado else ''

    def pedido_en(self, zona, km, distrito='La Chorrera', **del_lugar):
        """Un pedido a domicilio, pagado y listo, de una casa en esa zona del catálogo de lugares. Devuelve su
        entrega (disponible)."""
        self.celulares += 1
        lugar = self.env['dcasa.envio.lugar'].search([('name', '=', zona)], limit=1) or \
            self.env['dcasa.envio.lugar'].create(dict({'name': zona, 'dist': distrito, 'km': km}, **del_lugar))
        cliente = self.cliente(f'CLIENTE DE PRUEBA ZONA {self.celulares}', telefono=f'6002-{self.celulares:04d}',
                               calle='Calle de prueba 9')
        cliente.write({'partner_latitude': 8.9011, 'partner_longitude': -79.8011, 'dcasa_ubic_origen': 'pin',
                       'dcasa_ubic_confirmada': True, 'dcasa_barriada': zona, 'dcasa_distrito': distrito,
                       'dcasa_ubic_lugar_id': lugar.id})
        _pedido, salida = self.venta(cliente, [(self.cama, 1)], metodo=self.metodo_envio)
        self.sincronizar()
        entrega = self.entrega_de(salida)
        self.assertEqual(entrega.estado, 'disponible')
        return entrega

    def armar_zonas(self):
        """Cinco disponibles: dos en «Alfa Sur» (3 km), el de siempre («Barrio Inventado», 12,5 km), uno en «Zeta
        Norte» (40 km, con peaje) y el del flete (sin zona)."""
        alfa_1 = self.pedido_en('Alfa Sur', 3)
        zeta = self.pedido_en('Zeta Norte', 40, peaje=True)
        alfa_2 = self.pedido_en('Alfa Sur', 3)
        return {'alfa_1': alfa_1, 'alfa_2': alfa_2, 'zeta': zeta, 'inventado': self.entrega_de(self.entrega_envio),
                'flete': self.entrega_de(self.entrega_flete)}

    def sin_dinero(self, texto, que=''):
        for nombre, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, f'{que}: {nombre}')
        for palabra in ('$', 'B/.', 'Te pagan', 'te pagan', 'Pago por', 'saldo', 'factura', 'Factura'):
            self.assertNotIn(palabra, texto, f'{que}: {palabra}')

    def sin_script(self, respuesta):
        csp = respuesta.headers['Content-Security-Policy']
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn('script-src', csp, 'no hay script: lo que no se permite, no corre')
        self.assertNotIn('<script', respuesta.text)
        self.assertNotIn('style="', respuesta.text, 'sin estilos en línea: la CSP los frenaría')
        self.assertEqual(respuesta.headers['Permissions-Policy'], 'geolocation=(), camera=(), microphone=()',
                         'no se pide la ubicación del chofer')
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-store')


@tagged('post_install', '-at_install')
class TestLasPestanasDelChofer(PestanasComun, HttpCase):

    # -- la barra de pestañas ------------------------------------------------------------------------------------------

    def test_cada_pestana_tiene_su_titulo_marca_donde_estas_y_sigue_sin_script(self):
        self.entrar()
        for ruta_get, titulo in PESTANAS.items():
            with self.subTest(ruta_get):
                respuesta = self.ver(ruta_get)
                self.assertEqual(respuesta.status_code, 200)
                texto = respuesta.text
                self.assertRegex(texto, rf'<h1>\s*{titulo}\s*</h1>', 'cada pantalla dice dónde estás')
                self.assertIn(f'<title>{titulo} · Mis entregas</title>', texto)
                # Las cinco pestañas, con la de ahora marcada (y solo esa).
                for destino in PESTANAS:
                    self.assertIn(f'<a href="{destino}"', texto)
                self.assertRegex(texto, rf'<a href="{ruta_get}" class="on" aria-current="page">')
                self.assertEqual(texto.count('aria-current="page"'), 1)
                self.sin_script(respuesta)
                # Celular: la barra respeta el borde de abajo del teléfono, y hay modo oscuro gris (no azul marino).
                self.assertIn('viewport-fit=cover', texto)
                self.assertIn('env(safe-area-inset-bottom', texto)
                self.assertIn('@media (prefers-color-scheme: dark)', texto)
                self.assertIn('--fondo: #121212', texto)
                self.assertEqual('http-equiv="refresh"' in texto, ruta_get == DISPONIBLES,
                                 'solo «Disponibles» se actualiza sola')
                self.sin_dinero(texto, ruta_get)

    def test_la_direccion_de_siempre_lleva_a_disponibles_o_a_mias_si_lleva_algo(self):
        entrega = self.disponible()
        self.entrar()
        respuesta = self.ver(LISTA)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, DISPONIBLES))
        self.assertEqual(self.ver('/choferes').headers['Location'], LISTA, 'la entrada (y la app instalada) va ahí')
        entrega._tomar(self.luis)
        respuesta = self.ver(LISTA)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, MIAS))
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(self.ver(LISTA).headers['Location'], DISPONIBLES)

    def test_los_numeritos_de_las_pestanas_cuentan_lo_disponible_y_lo_que_llevo(self):
        entrega = self.disponible()
        self.entrar()

        def numeritos(ruta_get):
            texto = self.url_open(ruta_get).text
            return (re.findall(r'<span class="n">(\d+)</span><span>Disponibles</span>', texto),
                    re.findall(r'<span class="n">(\d+)</span><span>Mías</span>', texto))
        for ruta_get in PESTANAS:
            self.assertEqual(numeritos(ruta_get), (['2'], []), ruta_get)
        entrega._tomar(self.luis)
        for ruta_get in (*PESTANAS, f'/choferes/entrega/{entrega.codigo}', '/choferes/pin', '/choferes/avisos'):
            self.assertEqual(numeritos(ruta_get), (['1'], ['1']), ruta_get)

    def test_sin_sesion_y_con_pin_temporal_no_hay_pestanas(self):
        self.assertNotIn('class="nav"', self.url_open('/choferes').text)
        self.entrar()
        self.assertIn('class="nav"', self.url_open(DISPONIBLES).text)
        self.luis.sudo().write({'pin_temporal': True})
        pagina = self.url_open('/choferes/pin').text
        self.assertNotIn('class="nav"', pagina, 'primero elige su PIN')
        self.assertIn('Elige tu PIN', pagina)

    def test_las_paginas_de_no_esta_y_de_muchos_intentos_no_son_un_callejon(self):
        self.entrar()
        no_esta = self.ver('/choferes/entrega/codigoInventado123')
        self.assertEqual(no_esta.status_code, 404)
        self.assertIn('class="nav"', no_esta.text)
        self.assertNotIn('aria-current="page"', no_esta.text)
        self.assertIn(f'href="{DISPONIBLES}"', no_esta.text)
        with patch('odoo.addons.dcasa_choferes.controllers.main.MAX_POR_MINUTO', 0):
            tope = self.ver(DISPONIBLES)
        self.assertEqual(tope.status_code, 429)
        self.assertIn('class="nav"', tope.text)
        self.assertNotIn('class="n"', tope.text, 'quien pasó el tope no cuesta consultas: sin numeritos')

    # -- disponibles: la tarjeta corta ------------------------------------------------------------------------------

    def test_la_tarjeta_corta_trae_lo_que_sirve_para_decidir_y_nada_del_cliente(self):
        peaje = self.pedido_en('Residencial Peaje', 18, distrito='Arraiján', peaje=True, lat=8.95, lon=-79.66)
        self.entrar()
        respuesta = self.ver(DISPONIBLES)
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        # La de siempre: zona, km desde la bodega, qué lleva en corto, piezas, «llegó hace…» y su número.
        self.assertIn('Barrio Inventado, La Chorrera', texto)
        self.assertRegex(texto, r'12,5 km\s*<small>desde la bodega</small>')
        self.assertIn('2 × ZZCAMA DE PRUEBA · 1 × ZZMESA DE PRUEBA', texto)
        self.assertIn('3 piezas', texto)
        self.assertRegex(texto, r'llegó (ahora|hace \d+ min)')
        self.assertEqual(len(re.findall(NUMEROS, texto)), 3)
        # «Pasa por peaje» solo donde el catálogo de lugares lo dice.
        self.assertEqual(texto.count('Pasa por peaje'), 1)
        tarjeta = texto.split(f'value="{peaje.codigo}"')[1].split('</article>')[0]
        self.assertIn('Pasa por peaje', tarjeta)
        self.assertIn('Residencial Peaje, Arraiján', tarjeta)
        # Nada de la clienta, ni la ruta (esa va en el detalle y solo hasta la zona), ni dinero.
        for privado in (*PRIVADO, 'google.com/maps', '8.95', '79.66'):
            self.assertNotIn(privado, texto, privado)
        self.sin_dinero(texto)
        self.sin_script(respuesta)

    # -- disponibles: por zona y el orden ---------------------------------------------------------------------------

    def test_la_vista_por_zona_agrupa_con_su_titulo_y_se_recuerda_por_chofer(self):
        e = self.armar_zonas()
        self.entrar('luis')
        self.entrar('mario', CELULAR_MARIO)
        self.como('luis')
        lista = self.url_open(DISPONIBLES).text
        self.assertNotIn('class="grupo"', lista, 'de entrada, en lista')
        self.assertEqual(lista.count('<article class="tarjeta"'), 5)
        respuesta = self.ver(DISPONIBLES + '?vista=zona')
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(texto.count('class="grupo"'), 4, 'tres zonas y «Zona por confirmar»')
        self.assertEqual(re.findall(r'<p class="g1">([^<]+)</p>', texto),
                         ['Alfa Sur', 'Barrio Inventado', 'Zeta Norte', 'Zona por confirmar'])
        self.assertIn('La Chorrera · 3 km · 2 pedidos', plano(texto))
        self.assertIn('La Chorrera · 40 km · 1 pedido Pasa por peaje', plano(texto))
        self.assertIn('5 pedidos en 4 zonas', plano(texto))
        self.assertEqual(re.findall(NUMEROS, texto), [e[c].name for c in ('alfa_1', 'alfa_2', 'inventado', 'zeta',
                                                                           'flete')])
        self.assertEqual(texto.count('name="codigo"'), 5, 'cada fila se puede marcar')
        self.assertIn('Marcar los 2', plano(texto))
        for entrega in e.values():
            self.assertIn(f'href="/choferes/entrega/{entrega.codigo}"', texto, 'tocar una fila abre su detalle')
        for privado in PRIVADO:
            self.assertNotIn(privado, texto, privado)
        self.sin_dinero(texto)
        self.sin_script(respuesta)
        # Queda guardado en SU ficha: la próxima vez entra por zona, también desde otro celular. A Mario no le cambia.
        self.env.invalidate_all()
        self.assertEqual((self.luis.vista_lista, self.mario.vista_lista), ('zona', False))
        self.assertIn('class="grupo"', self.url_open(DISPONIBLES).text)
        self.entrar('luis-otro-celular')
        self.assertIn('class="grupo"', self.url_open(DISPONIBLES).text)
        self.como('mario')
        self.assertNotIn('class="grupo"', self.url_open(DISPONIBLES).text)
        self.como('luis')
        self.assertNotIn('class="grupo"', self.url_open(DISPONIBLES + '?vista=lista').text)
        # Lo que no existe no rompe nada ni se guarda.
        for rara in ('mapa', '', '%3Cscript%3E'):
            self.assertEqual(self.ver(DISPONIBLES + '?vista=' + rara).status_code, 200, rara)
        self.env.invalidate_all()
        self.assertEqual(self.luis.vista_lista, 'lista')

    def test_el_chofer_escoge_el_orden_y_el_de_gerencia_es_el_de_entrada(self):
        e = self.armar_zonas()
        for clave, hora in (('alfa_1', '11'), ('alfa_2', '08'), ('zeta', '09'), ('inventado', '10'), ('flete', '07')):
            e[clave].sudo().disponible_desde = f'2026-12-11 {hora}:00:00'
        self.entrar('luis')
        self.entrar('mario', CELULAR_MARIO)
        self.como('luis')

        def orden(ruta_get=DISPONIBLES):
            nombres = {entrega.name: clave for clave, entrega in e.items()}
            return [nombres[n] for n in re.findall(NUMEROS, self.url_open(ruta_get).text)]
        de_gerencia = ['alfa_2', 'alfa_1', 'inventado', 'zeta', 'flete']      # por zona; en la zona, el más antiguo
        self.assertEqual(self.ajustes.orden_lista, 'zona_antiguo')
        self.assertEqual(orden(), de_gerencia)
        self.assertRegex(self.url_open(DISPONIBLES).text, r'class="chip on" aria-current="true">Sugerido<')
        self.assertEqual(orden(DISPONIBLES + '?orden=cerca'), ['alfa_1', 'alfa_2', 'inventado', 'zeta', 'flete'])
        self.assertEqual(orden(DISPONIBLES + '?orden=lejos'), ['zeta', 'inventado', 'alfa_1', 'alfa_2', 'flete'])
        self.assertEqual(orden(DISPONIBLES + '?orden=antiguo'), ['flete', 'alfa_2', 'zeta', 'inventado', 'alfa_1'])
        # Se recuerda por chofer (a Mario no le cambia) y vale también en la vista por zona.
        self.env.invalidate_all()
        self.assertEqual((self.luis.orden_propio, self.mario.orden_propio), ('antiguo', False))
        self.assertEqual(orden(), ['flete', 'alfa_2', 'zeta', 'inventado', 'alfa_1'])
        self.assertRegex(self.url_open(DISPONIBLES).text, r'class="chip on" aria-current="true">Más antiguo<')
        self.assertEqual(orden(DISPONIBLES + '?vista=zona'), ['flete', 'alfa_2', 'alfa_1', 'zeta', 'inventado'],
                         'las zonas salen donde aparece su primer pedido')
        self.como('mario')
        self.assertEqual(orden(), de_gerencia)
        # Si Gerencia cambia su ajuste, cambia para quien no escogió; quien escogió se queda con lo suyo.
        self.ajustes.orden_lista = 'lejos'
        self.assertEqual(orden(), ['zeta', 'inventado', 'alfa_1', 'alfa_2', 'flete'])
        self.como('luis')
        self.assertEqual(orden(DISPONIBLES + '?vista=lista'), ['flete', 'alfa_2', 'zeta', 'inventado', 'alfa_1'])
        # Volver al de la tienda, y lo que no existe no rompe nada ni se guarda.
        self.assertEqual(orden(DISPONIBLES + '?orden=tienda'), ['zeta', 'inventado', 'alfa_1', 'alfa_2', 'flete'])
        for raro in ('cercania', 'zona_antiguo', "x'%20OR%201=1", '', '../'):
            self.assertEqual(self.ver(DISPONIBLES + '?orden=' + raro).status_code, 200, raro)
        self.env.invalidate_all()
        self.assertEqual(self.luis.orden_propio, 'tienda')
        texto = self.url_open(DISPONIBLES).text
        self.assertNotIn('cercania', texto)
        self.assertNotIn('zona_antiguo', texto)
        self.sin_dinero(texto)

    def test_marcar_los_de_una_zona_solo_marca_las_casillas(self):
        e = self.armar_zonas()
        self.entrar()
        texto = self.url_open(DISPONIBLES + '?vista=zona').text
        enlace = re.search(r'<a class="marcar-z" href="([^"]+)">\s*Marcar\s*los\s*2', texto).group(1)
        self.assertEqual(enlace, '/choferes/disponibles?marcar=alfa%20sur%2C%20la%20chorrera')
        marcada = self.url_open(enlace).text
        self.assertEqual(marcada.count('checked="checked"'), 2)
        for clave in ('alfa_1', 'alfa_2'):
            self.assertRegex(marcada, rf'value="{re.escape(e[clave].codigo)}" checked="checked"')
        self.env.invalidate_all()
        self.assertEqual({entrega.estado for entrega in e.values()}, {'disponible'}, 'marcar no toma nada')
        for rara in ('no%20existe', '', '%25', '%3Cscript%3E', 'alfa'):
            pagina = self.url_open(DISPONIBLES + '?marcar=' + rara).text
            self.assertNotIn('checked="checked"', pagina, rara)
            self.assertNotIn('<script', pagina)

    def test_el_formulario_de_marcar_varios_lleva_la_franja_azul_y_la_cuenta_sin_script(self):
        self.armar_zonas()
        self.entrar()
        for ruta_get in (DISPONIBLES + '?vista=lista', DISPONIBLES + '?vista=zona'):
            respuesta = self.ver(ruta_get)
            texto = respuesta.text
            with self.subTest(ruta_get):
                self.assertRegex(texto, r'<form class="lote" method="post" action="/choferes/tomar-varios">')
                self.assertIn('name="csrf_token"', texto)
                self.assertEqual(texto.count('name="codigo"'), 5)
                self.assertEqual(len(re.findall(r'name="numero_[\w-]+" value="ENT-\d+"', texto)), 5)
                self.assertEqual(texto.count('Tomar los marcados'), 1)
                self.assertEqual(texto.count('class="barra"'), 1, 'un solo botón amarillo: en la franja azul')
                # La cuenta de marcados es de CSS (un contador), no de script.
                self.assertIn('counter-increment: marcados', texto)
                self.sin_script(respuesta)

    def test_tomar_los_marcados_dice_cual_ya_no_estaba_sin_buscar_pedidos_ajenos(self):
        e = self.armar_zonas()
        self.entrar()
        e['zeta']._tomar(self.mario)      # entre que Luis cargó su lista y tocó «Tomar los marcados»

        def tomar(codigos, numeros):
            datos = {'codigo': codigos}
            datos.update({f'numero_{codigo}': numero for codigo, numero in numeros.items()})
            return self.post('/choferes/tomar-varios', datos)
        # El pedido que ya tomó Mario y un código inventado: los dos con el número que «vio» Luis. Los dos se nombran
        # igual (el servidor repite lo que mandó el propio chofer; no busca en la base un pedido que él no puede ver).
        respuesta = tomar([e['alfa_1'].codigo, e['zeta'].codigo, 'codigoInventado123', e['alfa_2'].codigo],
                          {e['zeta'].codigo: e['zeta'].name, 'codigoInventado123': 'ENT-99999',
                           e['alfa_1'].codigo: e['alfa_1'].name})
        self.assertEqual(respuesta.headers['Location'], RUTA)
        aviso = self.flash(RUTA)
        self.assertIn('Listo, tomaste 2 pedidos', aviso)
        self.assertIn(f"{e['zeta'].name} y ENT-99999 ya no estaban: los tomó otro chofer o ya no hacen falta.", aviso)
        self.assertNotIn(e['alfa_1'].name, aviso, 'los que sí tomó no se nombran como perdidos')
        self.env.invalidate_all()
        self.assertEqual((e['alfa_1'].chofer_id, e['alfa_2'].chofer_id, e['zeta'].chofer_id),
                         (self.luis, self.luis, self.mario))
        # Sin el número (o con algo que no tiene forma de número), no se nombra ni se inyecta nada.
        respuesta = tomar([e['inventado'].codigo, e['zeta'].codigo, 'otroInventado456'],
                          {e['zeta'].codigo: '<b>S00042</b>', 'otroInventado456': 'S00042'})
        self.assertEqual(respuesta.headers['Location'], f"/choferes/entrega/{e['inventado'].codigo}")
        pagina = self.url_open(respuesta.headers['Location']).text
        self.assertIn('Listo, es tuyo.', pagina)
        for sobra in ('ya no estaba', 'S00042', '<b>S', e['zeta'].name):
            self.assertNotIn(sobra, pagina, sobra)
        # Si ninguno sirve, lo mismo de siempre para el ajeno y para el inventado.
        for codigo in (e['zeta'].codigo, 'otroInventado456'):
            respuesta = tomar([codigo], {codigo: 'ENT-00001'})
            self.assertEqual(respuesta.headers['Location'], DISPONIBLES)
            self.assertIn('Ya la tomó otro chofer o ya no hace falta', self.flash(DISPONIBLES))

    def test_si_otro_gana_uno_en_el_mismo_instante_se_dice_cual(self):
        e = self.armar_zonas()
        self.entrar()
        original = type(self.Entrega)._tomar_varias

        def con_mario_primero(entregas, chofer):
            entregas.filtered(lambda x: x == e['alfa_1'])._tomar(self.mario)
            return original(entregas, chofer)
        with patch.object(type(self.Entrega), '_tomar_varias', con_mario_primero):
            respuesta = self.post('/choferes/tomar-varios', {'codigo': [e['alfa_1'].codigo, e['alfa_2'].codigo]})
        self.assertEqual(respuesta.headers['Location'], f"/choferes/entrega/{e['alfa_2'].codigo}")
        self.assertIn(f"uno ya lo había tomado otro chofer: {e['alfa_1'].name}.", self.flash(MIAS))

    # -- el detalle antes de tomar -------------------------------------------------------------------------------------

    def test_el_detalle_antes_de_tomar_trae_la_ruta_al_centro_de_la_zona_y_nunca_a_la_casa(self):
        entrega = self.disponible()
        self.lugar.write({'lat': 8.9512, 'lon': -79.6614, 'peaje': True})
        self.assertEqual(self.lugar.tipo, 'barrio')
        self.entrar()
        respuesta = self.ver(f'/choferes/entrega/{entrega.codigo}')
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(texto, rf'<h1>\s*Pedido {entrega.name}\s*</h1>')
        self.assertRegex(texto, r'<a href="/choferes/disponibles" class="on" aria-current="page">')
        self.assertIn('Ruta hasta la zona', texto)
        # De la tienda (el punto fijo de la calculadora de envíos) al centro del barrio (el del catálogo de lugares).
        self.assertIn('href="https://www.google.com/maps/dir/?api=1&amp;origin=8.98,-79.52&amp;'
                      'destination=8.95120%2C-79.66140&amp;travelmode=driving"', texto)
        self.assertEqual(texto.count('google.com/maps'), 1)
        self.assertIn('Te lleva al centro del barrio, no a la casa', texto)
        self.assertIn('Pasa por peaje', texto)
        # Qué lleva, completo, y lo que se abre al tomarlo.
        self.assertIn('Qué lleva · 3 piezas', plano(texto))
        self.assertIn('ZZCAMA DE PRUEBA', texto)
        self.assertIn('ZZMESA DE PRUEBA', texto)
        self.assertIn('Al tomarlo vas a ver', texto)
        for linea in ('Nombre de quien recibe', 'Dirección exacta y cómo reconocer la casa',
                      'Teléfono para llamar o escribir', 'Ruta puerta a puerta en Waze o Google Maps',
                      'Foto de la casa, si la clienta la dio'):
            self.assertIn(linea, texto)
        self.assertEqual(texto.count('Tomar este pedido'), 1)
        self.assertEqual(texto.count('class="barra"'), 1)
        self.assertIn('Si lo tomas, es tuyo hasta que lo entregues o lo dejes', texto)
        # Nada de la clienta: ni su punto (8.9011, -79.8011), ni su calle, ni su teléfono, ni quién recibe, ni la foto.
        for privado in PRIVADO:
            self.assertNotIn(privado, texto, privado)
        self.sin_dinero(texto)
        self.sin_script(respuesta)
        # Lo que sale del modelo es exactamente la lista blanca, y la ruta es la de la ZONA.
        vista = entrega._vista_disponible()
        # (``pago`` solo sale si Gerencia encendió «El chofer ve lo que se le paga»: de fábrica, no.)
        self.assertEqual(set(vista), set(reglas.CLAVES_DISPONIBLE) - {'pago'})
        self.assertTrue(vista['peaje'])
        self.assertNotIn('8.9011', vista['ruta_zona'])
        self.assertIn('destination=8.95120%2C-79.66140', vista['ruta_zona'])

    def test_sin_punto_de_zona_o_si_el_lugar_es_un_edificio_no_hay_ruta_antes_de_tomar(self):
        entrega = self.disponible()
        self.entrar()
        casos = {'sin punto en el catálogo': {'lat': 0, 'lon': 0, 'tipo': 'barrio'},
                 'un edificio': {'lat': 8.9512, 'lon': -79.6614, 'tipo': 'edificio'},
                 'un lugar conocido': {'lat': 8.9512, 'lon': -79.6614, 'tipo': 'referencia'}}
        for nombre, valores in casos.items():
            self.lugar.write(valores)
            texto = self.url_open(f'/choferes/entrega/{entrega.codigo}').text
            with self.subTest(nombre):
                self.assertNotIn('google.com/maps', texto)
                self.assertNotIn('8.9512', texto)
                self.assertIn('La ruta hasta la casa la ves al tomar el pedido', texto)
                self.assertEqual(entrega._vista_disponible()['ruta_zona'], '')
        # El del flete no tiene lugar del catálogo: ni ruta ni peaje, y no se rompe.
        flete = self.entrega_de(self.entrega_flete)
        self.assertEqual((flete._vista_disponible()['ruta_zona'], flete._vista_disponible()['peaje']), ('', False))
        self.assertEqual(self.ver(f'/choferes/entrega/{flete.codigo}').status_code, 200)

    def test_el_detalle_dice_cuantos_llevas(self):
        envio, flete = self.disponible(), self.disponible(self.entrega_flete)
        self.entrar()
        self.assertNotIn('Llevas', self.url_open(f'/choferes/entrega/{envio.codigo}').text)
        flete._tomar(self.luis)
        self.assertIn('Llevas 1 pedido. Si lo tomas', plano(self.url_open(f'/choferes/entrega/{envio.codigo}').text))

    # -- un pedido tomado y «Mías» -------------------------------------------------------------------------------------

    def test_el_pedido_tomado_va_paso_a_paso_con_un_solo_boton_principal(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.entrar()
        respuesta = self.ver(f'/choferes/entrega/{entrega.codigo}')
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(texto, rf'<h1>\s*Pedido {entrega.name}\s*</h1>')
        self.assertRegex(texto, r'<a href="/choferes/mias" class="on" aria-current="page">')
        self.assertRegex(plano(texto), r'Lo tienes tú · tomado (ahora|hace \d+ min)')
        # Tomado → Salir → Entregar.
        self.assertRegex(texto, r'<li class="hecho">✓ Tomado</li>\s*<li class="ahora">Salir</li>\s*<li>Entregar</li>')
        # Los botones de ruta y de aviso van arriba, pegados a la dirección: antes de «Qué lleva» y de «¿Cómo salió?».
        for arriba in ('https://waze.com/ul?ll=', 'https://www.google.com/maps/dir/', 'href="tel:60000001"',
                       'https://api.whatsapp.com/send?phone=50760000001', 'Ya llegué'):
            self.assertIn(arriba, texto)
            self.assertLess(texto.index(arriba), texto.index('Qué lleva'), arriba)
        self.assertLess(texto.index('Qué lleva'), texto.index('id="como-salio"'))
        # Un solo botón principal, en la franja azul: «Ya voy en camino».
        self.assertEqual(texto.count('class="barra"'), 1)
        franja = texto.split('class="barra"')[1]
        self.assertRegex(franja, r'<form[^>]*class="ya-voy"[^>]*/en-camino')
        self.assertIn('Ya voy en camino', franja)
        self.assertEqual(texto.count('Ya voy en camino'), 1)
        # «No puedo llevarlo»: claro, con su motivo y sin castigo en el texto.
        self.assertIn('No puedo llevarlo: dejar el pedido', texto)
        self.assertIn(f'href="/choferes/entrega/{entrega.codigo}/dejar"', texto)
        self.assertIn('No pasa nada', self.url_open(f'/choferes/entrega/{entrega.codigo}/dejar').text)
        for castigo in ('castig', 'multa', 'sanci', 'penaliz', 'descont', 'culpa', 'falta grave'):
            self.assertNotIn(castigo, texto.lower(), castigo)
        self.assertIn('Después de guardar ya no ves la dirección ni el teléfono', texto)
        self.sin_dinero(texto)
        self.sin_script(respuesta)
        # Sale: el paso cambia y el botón principal pasa a ser «Cerrar la entrega».
        salio = self.post(f'/choferes/entrega/{entrega.codigo}/en-camino')
        self.assertEqual(salio.headers['Location'], f'/choferes/entrega/{entrega.codigo}')
        texto = self.url_open(f'/choferes/entrega/{entrega.codigo}').text
        self.assertRegex(texto, r'<li class="hecho">✓ Tomado</li>\s*<li class="hecho">✓ En camino</li>\s*'
                                r'<li class="ahora">Entregar</li>')
        self.assertNotIn('Ya voy en camino', texto)
        self.assertEqual(texto.count('class="barra"'), 1)
        self.assertRegex(texto.split('class="barra"')[1], r'<a class="boton" href="#como-salio">Cerrar la entrega</a>')
        self.assertRegex(plano(texto), r'En camino · tomado')

    def test_mias_separa_lo_que_va_en_camino_de_lo_que_esta_por_salir(self):
        envio, flete = self.disponible(), self.disponible(self.entrega_flete)
        self.entrar()
        vacia = self.url_open(MIAS).text
        self.assertIn('No llevas ningún pedido', vacia)
        self.assertIn(f'href="{DISPONIBLES}"', vacia)
        self.assertNotIn('Ver mi ruta', vacia)
        for entrega in envio | flete:
            entrega._tomar(self.luis)
        texto = self.url_open(MIAS).text
        self.assertIn('Llevas 2 pedidos', plano(texto))
        self.assertNotIn('<h2>En camino</h2>', texto)
        self.assertIn('<h2>Por salir</h2>', texto)
        self.assertEqual(texto.count('Lo tienes tú'), 2)
        self.assertIn('Ver mi ruta (2 paradas)', plano(texto))
        # Lo más usado a un toque: Waze, llamar y «Ya voy» (un formulario con su CSRF).
        self.assertIn('https://waze.com/ul?ll=', texto)
        self.assertIn('href="tel:60000001"', texto)
        self.assertEqual(len(re.findall(r'<form method="post" action="/choferes/entrega/[\w-]+/en-camino">', texto)), 2)
        self.assertIn('Calle de prueba 1', texto, 'ya los tomó: ve adónde van')
        self.sin_dinero(texto)
        # «Ya voy» desde la tarjeta.
        salio = self.post(f'/choferes/entrega/{envio.codigo}/en-camino')
        self.assertEqual(salio.headers['Location'], f'/choferes/entrega/{envio.codigo}')
        texto = self.url_open(MIAS).text
        self.assertIn('Llevas 2 pedidos · 1 en camino', plano(texto))
        en_camino, por_salir = texto.split('<h2>En camino</h2>')[1].split('<h2>Por salir</h2>')
        self.assertEqual(re.findall(NUMEROS, en_camino), [envio.name])
        self.assertEqual(re.findall(NUMEROS, por_salir), [flete.name])
        self.assertIn(f'href="/choferes/entrega/{envio.codigo}#como-salio"', en_camino)
        self.assertNotIn('/en-camino', en_camino)
        self.assertIn('/en-camino', por_salir)
        self.env.invalidate_all()
        self.assertTrue(envio.en_camino_el)

    # -- el historial --------------------------------------------------------------------------------------------------

    def cerrar(self, entrega, resultado, hace, nota='Nadie abrió'):
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, resultado, '' if resultado == 'entregada' else nota)
        cuando = fields.Datetime.now() - hace
        self.env.cr.execute('UPDATE dcasa_chofer_entrega SET cerrada_el = %s WHERE id = %s', [cuando, entrega.id])
        self.env.invalidate_all()
        return pytz.utc.localize(cuando).astimezone(pytz.timezone(DCASA_TZ))

    def test_el_historial_va_por_dia_con_su_hora_y_cuenta_lo_de_hoy_y_lo_de_la_semana(self):
        hoy_1 = self.disponible()
        ayer = self.disponible(self.entrega_flete)
        hoy_2, viejo = self.pedido_en('Alfa Sur', 3), self.pedido_en('Zeta Norte', 40)
        self.assertEqual(self.env['dcasa.chofer.ajustes']._dias_historial_vigentes(), 7, 'de fábrica, una semana')
        momentos = {
            'hoy_1': self.cerrar(hoy_1, 'entregada', timedelta(seconds=30)),
            'hoy_2': self.cerrar(hoy_2, 'no_estuvo', timedelta(seconds=10)),
            'ayer': self.cerrar(ayer, 'entregada', timedelta(hours=26)),
            'viejo': self.cerrar(viejo, 'entregada', timedelta(days=10)),
        }
        hoy = datetime.now(pytz.timezone(DCASA_TZ)).date()
        lunes = hoy - timedelta(days=hoy.weekday())
        de_hoy = sum(1 for clave in ('hoy_1', 'ayer', 'viejo') if momentos[clave].date() == hoy)
        de_la_semana = sum(1 for clave in ('hoy_1', 'ayer', 'viejo') if momentos[clave].date() >= lunes)
        self.entrar()
        respuesta = self.ver(HISTORIAL)
        texto = respuesta.text
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(texto, rf'<b>{de_hoy}</b><span>Entregados hoy</span>')
        self.assertRegex(texto, rf'<b>{de_la_semana}</b><span>Entregados esta semana</span>')
        # Los de los últimos 7 días, del más nuevo al más viejo; el de hace 10 días ya no se ve en el celular.
        self.assertEqual(re.findall(NUMEROS, texto), [hoy_2.name, hoy_1.name, ayer.name])
        self.assertNotIn(viejo.name, texto)
        for clave in ('hoy_1', 'hoy_2', 'ayer'):
            self.assertIn(reglas.hora_txt(momentos[clave]), texto, 'cada fila dice a qué hora se cerró')
            self.assertIn(reglas.dia_txt(momentos[clave].date(), hoy), texto, 'y va bajo su día')
        self.assertIn('Entregada', texto)
        self.assertIn('No estuvo en casa', texto)
        self.assertIn('últimos 7 días', plano(texto))
        # Sin dirección, teléfono ni nota, y sin dinero.
        for privado in (*PRIVADO, 'Nadie abrió'):
            self.assertNotIn(privado, texto, privado)
        self.sin_dinero(texto)
        self.sin_script(respuesta)
        # Gerencia decide cuántos días ve el chofer (Envíos › Ajustes de los choferes).
        self.ajustes.with_user(self.ger).dias_historial = 31
        self.assertEqual(re.findall(NUMEROS, self.url_open(HISTORIAL).text),
                         [hoy_2.name, hoy_1.name, ayer.name, viejo.name])
        self.ajustes.with_user(self.ger).dias_historial = 1
        self.assertEqual(re.findall(NUMEROS, self.url_open(HISTORIAL).text), [hoy_2.name, hoy_1.name])
        # En el sistema no se borró nada.
        self.assertEqual(viejo.estado, 'entregada')
        # El historial de Mario no trae nada de Luis.
        self.entrar('mario', CELULAR_MARIO)
        de_mario = self.url_open(HISTORIAL).text
        self.assertNotIn('ENT-', de_mario)
        self.assertRegex(de_mario, r'<b>0</b><span>Entregados hoy</span>')

    def test_los_dias_de_historial_son_un_ajuste_de_gerencia_con_sus_limites(self):
        self.assertEqual(self.ajustes.dias_historial, 7)
        with self.assertRaises(AccessError):
            self.ajustes.with_user(self.vend).dias_historial = 3
        for malo in (0, -1, 32):
            with self.assertRaises(IntegrityError), self.env.cr.savepoint(), mute_logger('odoo.sql_db'):
                self.ajustes.with_user(self.ger).dias_historial = malo
                self.env.flush_all()
        self.env.invalidate_all()
        self.ajustes.with_user(self.ger).dias_historial = 3
        self.env.flush_all()
        self.assertEqual(self.env['dcasa.chofer.ajustes']._dias_historial_vigentes(), 3)
        self.assertIn('dias_historial', self.env['dcasa.chofer.ajustes'].with_user(self.ger).get_view(
            view_type='form')['arch'])

    # -- cuenta y estados vacíos ------------------------------------------------------------------------------------

    def test_la_cuenta_junta_avisos_pin_la_tienda_y_salir(self):
        self.env.ref('base.main_company').sudo().phone = '+507 6000-0000'
        self.entrar()
        respuesta = self.ver(CUENTA)
        texto = respuesta.text
        self.assertIn('Hola, Luis Inventado', texto)
        self.assertIn(self.luis.celular, texto)
        for enlace in ('href="/choferes/avisos"', 'href="/choferes/pin"', 'href="tel:'):
            self.assertIn(enlace, texto)
        self.assertIn('Llamar a Baby Caleb', texto)
        self.assertRegex(texto, r'<form method="post" action="/choferes/salir">\s*<input type="hidden" '
                                r'name="csrf_token"')
        self.assertIn('Baby Caleb ve si estás disponible y cuándo abriste la app. No ve dónde estás.', texto)
        self.sin_script(respuesta)
        self.assertIn('id="instalar"', self.url_open('/choferes/avisos').text)
        self.assertRegex(self.url_open('/choferes/pin').text, r'<a class="volver" href="/choferes/cuenta">')
        salida = self.post('/choferes/salir')
        self.assertEqual((salida.status_code, salida.headers['Location']), (303, '/choferes'))
        self.assertEqual(self.ver(CUENTA).headers['Location'], '/choferes', 'salió: ya no entra')
        # Sin teléfono de la tienda no se ofrece llamar (no se inventa un número).
        self.env.ref('base.main_company').sudo().phone = False
        self.entrar()
        self.assertNotIn('Llamar a Baby Caleb', self.url_open(CUENTA).text)

    def test_los_estados_vacios_dicen_que_pasa_y_ofrecen_una_salida(self):
        self.ajustes.modo_ofrecer = 'zona'       # nada se ofrece solo: la lista está vacía
        self.entrar()
        disponibles = self.url_open(DISPONIBLES).text
        self.assertIn('No hay pedidos disponibles ahora', disponibles)
        self.assertIn('Te avisamos por notificación', disponibles)
        self.assertIn('href="/choferes/avisos"', disponibles)
        self.assertIn('Sin pedidos por ahora', disponibles)
        self.assertNotIn('que llevas', disponibles)
        self.assertNotIn('class="seg"', disponibles, 'sin pedidos no hay nada que ordenar')
        self.assertNotIn('Tomar los marcados', disponibles)
        mias = self.url_open(MIAS).text
        self.assertIn('No llevas ningún pedido', mias)
        self.assertIn(f'<a class="boton" href="{DISPONIBLES}">', mias)
        ruta = self.url_open(RUTA).text
        self.assertIn('No llevas ningún pedido ahora', ruta)
        self.assertIn(f'<a class="boton" href="{DISPONIBLES}">', ruta)
        historial = self.url_open(HISTORIAL).text
        self.assertIn('Nada por aquí todavía', historial)
        self.assertIn(f'<a class="boton" href="{DISPONIBLES}">', historial)
        # Con un pedido tomado y nada disponible, «Disponibles» ofrece ir a lo que llevas.
        self.ajustes.modo_ofrecer = 'todos'
        entrega = self.disponible()
        self.disponible(self.entrega_flete)._tomar(self.mario)
        entrega._tomar(self.luis)
        disponibles = self.url_open(DISPONIBLES).text
        self.assertIn('No hay pedidos disponibles ahora', disponibles)
        self.assertRegex(disponibles, rf'(?s)<a class="boton" href="{MIAS}">.*?Ver\s*el que llevas')

    # -- lo que no cambia: dinero, privacidad y el mismo 404 ---------------------------------------------------------

    def test_ninguna_pantalla_nueva_trae_dinero_y_lo_ajeno_no_se_ve(self):
        e = self.armar_zonas()
        e['alfa_1']._tomar(self.luis)
        e['alfa_2']._tomar(self.luis)
        e['alfa_2']._marcar(self.luis, 'entregada')
        e['zeta']._tomar(self.mario)
        self.entrar()
        paginas = [*PESTANAS, DISPONIBLES + '?vista=zona', DISPONIBLES + '?orden=lejos',
                   f"/choferes/entrega/{e['alfa_1'].codigo}", f"/choferes/entrega/{e['alfa_2'].codigo}",
                   f"/choferes/entrega/{e['inventado'].codigo}", '/choferes/pin', '/choferes/avisos']
        for ruta_get in paginas:
            texto = self.url_open(ruta_get).text
            with self.subTest(ruta_get):
                self.sin_dinero(texto, ruta_get)
                self.assertNotIn(e['zeta'].name, texto, 'lo que lleva otro chofer no sale en ningún lado')
                self.assertNotIn(e['zeta'].codigo, texto)
                self.assertNotIn(self.pedido_envio.name, texto)
        ajeno = self.ver(f"/choferes/entrega/{e['zeta'].codigo}")
        inventado = self.ver('/choferes/entrega/codigoInventado123')
        limpio = lambda html: re.sub(r'(nonce="|name="csrf_token" value=")[^"]+', r'\1', html)     # noqa: E731
        self.assertEqual((ajeno.status_code, inventado.status_code), (404, 404))
        self.assertEqual(limpio(ajeno.text), limpio(inventado.text))

    # -- rendimiento -------------------------------------------------------------------------------------------------

    def consultas(self, ruta_get):
        """Cuántas consultas hace esa página, ya con la sincronía al día y la caché caliente."""
        self.assertEqual(self.url_open(ruta_get).status_code, 200)
        self.env.invalidate_all()
        antes = self.cr.sql_log_count
        self.assertEqual(self.url_open(ruta_get).status_code, 200)
        return self.cr.sql_log_count - antes

    def test_disponibles_hace_las_mismas_consultas_con_dos_que_con_diez(self):
        self.entrar()
        rutas = (DISPONIBLES + '?vista=lista', DISPONIBLES + '?vista=zona')
        con_dos = {ruta_get: self.consultas(ruta_get) for ruta_get in rutas}
        for numero in range(8):
            self.pedido_en(f'Zona {numero % 3}', 5 + numero, peaje=bool(numero % 2), lat=8.9 + numero / 100,
                           lon=-79.7)
        modelo_entrega._ULTIMA_SINCRONIA.clear()
        self.assertEqual(self.url_open(DISPONIBLES).text.count('name="codigo"'), 10)
        for ruta_get, antes in con_dos.items():
            ahora = self.consultas(ruta_get)
            with self.subTest(ruta_get):
                self.assertGreater(antes, 0, 'la cuenta de consultas sí mide algo')
                self.assertEqual(ahora, antes, 'la lista no hace una consulta más por cada pedido (sin N+1)')
                self.assertLessEqual(ahora, TOPE_DE_CONSULTAS)


@tagged('post_install', '-at_install')
class TestLasPreferenciasDelChofer(ChoferesComun):

    def test_se_guardan_en_su_ficha_y_lo_que_no_sirve_se_ignora(self):
        self.assertEqual(self.luis._preferencias(), ('lista', 'tienda'))
        self.assertEqual(self.luis._preferencias('zona', 'lejos'), ('zona', 'lejos'))
        self.assertEqual((self.luis.vista_lista, self.luis.orden_propio), ('zona', 'lejos'))
        self.assertEqual(self.luis._preferencias(), ('zona', 'lejos'), 'se recuerda')
        for vista, orden in (('mapa', 'cercania'), (5, 7), ('', ''), (None, None), ('ZONA', 'LEJOS')):
            self.assertEqual(self.luis._preferencias(vista, orden), ('zona', 'lejos'), (vista, orden))
        self.assertEqual(self.luis._preferencias('lista', 'tienda'), ('lista', 'tienda'))
        self.assertEqual(self.mario._preferencias(), ('lista', 'tienda'), 'cada chofer, lo suyo')


@tagged('post_install', '-at_install')
class TestLasPestanasEnElNavegador(PestanasComun, HttpCase):
    """En Chrome, a 390 px: la barra queda fija abajo, la franja azul encima de ella con el único amarillo, y el modo
    oscuro es gris (y el amarillo sigue solo sobre el azul)."""
    _sesion = test_navegador.TestMisEntregasEnElNavegador._sesion
    _chrome = test_navegador.TestMisEntregasEnElNavegador._chrome
    _js = test_navegador.TestMisEntregasEnElNavegador._js
    _marca = test_navegador.TestMisEntregasEnElNavegador._marca
    _caber_en_el_celular = test_navegador.TestMisEntregasEnElNavegador._caber_en_el_celular

    FIJOS = """(() => {
        const uno = (s) => document.querySelector(s);
        const caja = (s) => (uno(s) ? uno(s).getBoundingClientRect() : null);
        const color = (s) => (uno(s) ? getComputedStyle(uno(s)).backgroundColor : null);
        const nav = caja('.nav'), barra = caja('.barra');
        const pestanas = [...document.querySelectorAll('.nav a')];
        return {alto: window.innerHeight, navAbajo: Math.round(nav.bottom), navArriba: Math.round(nav.top),
                navFija: getComputedStyle(uno('.nav')).position,
                pestanas: pestanas.map((a) => a.textContent.replace(/[0-9]+/g, '').trim()),
                altoPestanas: Math.min(...pestanas.map((a) => a.getBoundingClientRect().height)),
                ahora: pestanas.filter((a) => a.getAttribute('aria-current') === 'page')
                    .map((a) => a.getAttribute('href')),
                barraAbajo: barra ? Math.round(barra.bottom) : null,
                barraVisible: !!uno('.barra') && getComputedStyle(uno('.barra')).visibility === 'visible',
                fondo: color('body'), cabecera: color('.cab'), tarjeta: color('.tarjeta'),
                botonBarra: color('.barra .boton'), fondoBarra: color('.barra')};
    })()"""

    def test_la_barra_de_pestanas_queda_fija_abajo_y_la_franja_azul_encima(self):
        entrega = self.disponible()
        with self._chrome(f'/choferes/entrega/{entrega.codigo}') as browser:
            self._caber_en_el_celular(self._js(browser, test_navegador.MEDIR))
            fijos = self._js(browser, self.FIJOS)
            self.assertEqual(fijos['navFija'], 'fixed')
            self.assertEqual(fijos['navAbajo'], fijos['alto'], 'pegada al borde de abajo')
            self.assertEqual(fijos['pestanas'], ['Disponibles', 'Mías', 'Ruta', 'Historial', 'Cuenta'])
            self.assertGreaterEqual(fijos['altoPestanas'], 44)
            self.assertEqual(fijos['ahora'], ['/choferes/disponibles'])
            self.assertEqual(fijos['barraAbajo'], fijos['navArriba'], 'la franja azul va justo encima de las pestañas')
            self.assertEqual((fijos['fondoBarra'], fijos['botonBarra']), (test_navegador.AZUL, test_navegador.AMARILLO))
            self.assertEqual(self._marca(browser)['amarillos'], 1, 'un solo botón amarillo, sobre el azul')

    def test_la_franja_de_tomar_los_marcados_sale_al_marcar_y_no_usa_script(self):
        self.sincronizar()
        with self._chrome('/choferes/disponibles') as browser:
            self._caber_en_el_celular(self._js(browser, test_navegador.MEDIR))
            self.assertFalse(self._js(browser, self.FIJOS)['barraVisible'], 'sin nada marcado no estorba')
            self.assertEqual(self._js(browser, 'document.scripts.length'), 0)
            self._js(browser, "document.querySelector('input[name=codigo]').click()")
            fijos = self._js(browser, self.FIJOS)
            self.assertTrue(fijos['barraVisible'], 'al marcar uno sale la franja con «Tomar los marcados»')
            self.assertEqual(fijos['barraAbajo'], fijos['navArriba'])
            self.assertEqual(self._marca(browser)['amarillos'], 1)

    def test_el_modo_oscuro_es_gris_y_el_amarillo_sigue_solo_sobre_el_azul(self):
        entrega = self.disponible()
        gris = lambda color: len(set(re.findall(r'\d+', color)[:3])) == 1      # noqa: E731
        for ruta_get in (f'/choferes/entrega/{entrega.codigo}', '/choferes/disponibles', '/choferes/historial'):
            with self.subTest(ruta_get), self._chrome(ruta_get, oscuro=True) as browser:
                if ruta_get != '/choferes/historial':       # vacío: no hay tarjetas que medir
                    self._caber_en_el_celular(self._js(browser, test_navegador.MEDIR))
                fijos = self._js(browser, self.FIJOS)
                self.assertEqual(fijos['fondo'], 'rgb(18, 18, 18)', 'gris oscuro, no azul marino')
                self.assertEqual(fijos['cabecera'], 'rgb(30, 30, 30)')
                for parte in ('fondo', 'cabecera', 'tarjeta'):
                    self.assertTrue(fijos[parte] is None or gris(fijos[parte]), f'{parte} no es gris: {fijos[parte]}')
                marca = self._js(browser, test_navegador.BRAND)
                self.assertEqual(marca['mal'], [], 'el amarillo solo sobre el azul, también de noche')
                self.assertEqual(marca['planos'], [], 'sin sombras ni degradados')
                if fijos['fondoBarra']:
                    # La franja azul con el botón amarillo es igual en los dos modos.
                    self.assertEqual((fijos['fondoBarra'], fijos['botonBarra']),
                                     (test_navegador.AZUL, test_navegador.AMARILLO))

    CHICO = """(() => {
        const pestanas = [...document.querySelectorAll('.nav a')];
        const etiquetas = pestanas.map((a) => a.querySelector('span:last-child'));
        const nav = document.querySelector('.nav').getBoundingClientRect();
        const barra = document.querySelector('.barra');
        const tarjetas = [...document.querySelectorAll('main .tarjeta')].map((t) => t.getBoundingClientRect());
        const techo = barra && getComputedStyle(barra).visibility === 'visible'
            ? barra.getBoundingClientRect().top : nav.top;
        return {ancho: document.scrollingElement.scrollWidth, anchoVisible: window.innerWidth,
                letra: parseFloat(getComputedStyle(pestanas[0]).fontSize),
                titulo: Math.round(document.querySelector('h1').getBoundingClientRect().height),
                chips: Math.max(0, ...[...document.querySelectorAll('.chip')]
                    .map((c) => c.scrollWidth - c.clientWidth)),
                cortadas: etiquetas.filter((e) => e.scrollWidth > e.clientWidth).map((e) => e.textContent),
                aire: Math.min(...pestanas.map((a, i) => (a.getBoundingClientRect().width
                    - etiquetas[i].getBoundingClientRect().width) / 2)),
                toque: Math.min(...pestanas.map((a) => Math.min(a.getBoundingClientRect().width,
                                                                 a.getBoundingClientRect().height))),
                globos: [...document.querySelectorAll('.nav .n')].every((g) => {
                    const c = g.getBoundingClientRect(), p = g.parentElement.getBoundingClientRect();
                    return c.left >= p.left && c.right <= p.right; }),
                fijos: Math.round(window.innerHeight - techo), alto: window.innerHeight,
                libre: Math.round(techo), masAlta: Math.round(Math.max(0, ...tarjetas.map((t) => t.height)))};
    })()"""

    def test_en_un_celular_chico_las_pestanas_caben_con_aire_y_queda_sitio_para_una_tarjeta(self):
        """320 x 568 (el celular más chico que se usa): las cinco etiquetas caben sin cortarse y con 8 px de aire,
        cada pestaña se toca bien (44 px o más), no hay scroll de lado y, aun con la franja azul, en lo que queda
        libre cabe entera una tarjeta."""
        entrega = self.disponible()
        self.disponible(self.entrega_flete)
        for ancho, alto, letra in ((320, 568, 11), (360, 640, 12)):
            with self.subTest(ancho=ancho), self._chrome('/choferes/disponibles', ancho=ancho, alto=alto) as browser:
                self._js(browser, "document.querySelector('input[name=codigo]').click()")
                chico = self._js(browser, self.CHICO)
                self.assertLessEqual(chico['ancho'], chico['anchoVisible'], f'hay scroll de lado: {chico}')
                self.assertEqual(chico['cortadas'], [], 'ninguna etiqueta se corta')
                self.assertLessEqual(chico['titulo'], 36, f'el título se partió en dos renglones: {chico}')
                self.assertLessEqual(chico['chips'], 1, f'una opción de orden no cabe: {chico}')
                self.assertGreaterEqual(chico['aire'], 8, f'la etiqueta toca el borde de su pestaña: {chico}')
                self.assertEqual(chico['letra'], letra)
                self.assertGreaterEqual(chico['toque'], 44)
                self.assertTrue(chico['globos'], 'el numerito no se sale de su pestaña')
                self.assertLessEqual(chico['fijos'], chico['alto'] / 3, f'lo fijo de abajo ocupa de más: {chico}')
                self.assertLessEqual(chico['masAlta'], chico['libre'], f'no cabe ni una tarjeta entera: {chico}')
        entrega._tomar(self.luis)
        # Los botones de las tarjetas no se parten en dos renglones ni se salen (Mías, Ruta y el pedido).
        for ruta_get in ('/choferes/mias', '/choferes/ruta', f'/choferes/entrega/{entrega.codigo}'):
            with self.subTest(ruta_get), self._chrome(ruta_get, ancho=320, alto=568) as browser:
                botones = self._js(browser, """[...document.querySelectorAll('.rej .boton:not(.ancho)')].map((b) => ({
                    texto: b.textContent.trim(), alto: Math.round(b.getBoundingClientRect().height),
                    seSale: b.scrollWidth > b.clientWidth + 1}))""")
                self.assertTrue(botones)
                for boton in botones:
                    self.assertFalse(boton['seSale'], f'no cabe: {boton}')
                    self.assertLessEqual(boton['alto'], 50, f'se partió en dos renglones: {boton}')
                    self.assertGreaterEqual(boton['alto'], 44)
        with self._chrome(f'/choferes/entrega/{entrega.codigo}', ancho=320, alto=568) as browser:
            chico = self._js(browser, self.CHICO)
            self.assertLessEqual(chico['ancho'], chico['anchoVisible'], f'hay scroll de lado: {chico}')
            self.assertLessEqual(chico['fijos'], chico['alto'] / 3, f'lo fijo de abajo se come la pantalla: {chico}')
            self.assertEqual(chico['cortadas'], [])
