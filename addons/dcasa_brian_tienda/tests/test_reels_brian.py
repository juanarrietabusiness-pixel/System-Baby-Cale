"""Brian y el MCP con los reels de la portada (models/herramientas_reels.py, «Todo lleva MCP»).

* Solo Gerencia y los administradores las ven y las corren; una vendedora, no.
* ``ver_reels``: la sección, los reels en orden, los quitados y dónde se ven y se cambian.
* ``cambiar_reels``: encender, apagar y ordenar. ``poner_reel``: agregar (la portada se baja de un enlace https con el
  descargador seguro de los adjuntos, que aquí se simula) y cambiar uno. ``quitar_reel``: archiva, y se vuelve a poner.
  Lo malo no cambia nada: un enlace que no es de Instagram, una portada http, una que no se pudo bajar o que no es una
  imagen. Cada una cumple el contrato de Brian (como mucho cinco parámetros simples).
* Por el MCP de verdad (``/brian/mcp``): salen en ``tools/list`` y ``ver_reels`` se lee.
"""
import base64
import io
import json
from datetime import timedelta
from unittest.mock import patch

from PIL import Image

from odoo import fields
from odoo.addons.dcasa_conversaciones.models import adjuntos
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

FOTO = 'https://cdn.example.com/portadas/reel.jpg'
DESCARGAR_DE_VERDAD = adjuntos.descargar
HERRAMIENTAS = ('ver_reels', 'cambiar_reels', 'poner_reel', 'quitar_reel')


def imagen(formato='JPEG', ancho=90, alto=160):
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (145, 201, 162)).save(salida, formato)
    return salida.getvalue()


class ReelsBrianCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sitio = cls.env['website'].get_current_website()
        cls.gerente = new_test_user(cls.env, login='reels_brian_gerente',
                                    groups='base.group_user,dcasa_base.group_gerencia')
        cls.admin = new_test_user(cls.env, login='reels_brian_admin', groups='base.group_user,base.group_system')
        cls.vendedora = new_test_user(cls.env, login='reels_brian_vendedora',
                                      groups='base.group_user,dcasa_base.group_vendedora')
        # Sin reels de antes: cada prueba arranca con el sitio limpio y la sección apagada.
        cls.env['dcasa.reel'].with_context(active_test=False).search([('website_id', '=', cls.sitio.id)]).unlink()
        cls.env['dcasa.reels.ajustes'].search([('website_id', '=', cls.sitio.id)]).mostrar = False

    def setUp(self):
        super().setUp()
        self.bajadas = []

        def descargar(url, max_bytes=adjuntos.MAX_BYTES, origen_confiable=None):
            self.bajadas.append((url, max_bytes))
            return self.contenido

        self.contenido = imagen()
        parche = patch.object(adjuntos, 'descargar', side_effect=descargar)
        parche.start()
        self.addCleanup(parche.stop)

    def ejecutar(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {}, canal='mcp')

    def ok(self, respuesta):
        self.assertTrue(respuesta['ok'], respuesta)
        return respuesta['datos']

    def error(self, respuesta):
        self.assertFalse(respuesta['ok'], respuesta)
        return respuesta['error']

    def agregar(self, codigo, texto='Cómo poner el pañal', usuario=None):
        return self.ok(self.ejecutar(usuario or self.gerente, 'poner_reel', {
            'url_instagram': f'https://www.instagram.com/reel/{codigo}/?igsh=abc',
            'url_portada': FOTO, 'texto': texto}))


@tagged('post_install', '-at_install')
class TestReelsBrian(ReelsBrianCase):

    def test_solo_gerencia_y_administradores(self):
        Brian = self.env['brian.herramientas']
        for usuario, las_ve in ((self.gerente, True), (self.admin, True), (self.vendedora, False)):
            nombres = {h['name'] for h in Brian.with_user(usuario).catalogo()}
            for nombre in HERRAMIENTAS:
                with self.subTest(usuario=usuario.login, nombre=nombre):
                    self.assertEqual(nombre in nombres, las_ve)
        for nombre, argumentos in (('cambiar_reels', {'mostrar': True}), ('poner_reel', {
                'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': FOTO, 'texto': 'x'}),
                ('quitar_reel', {'reel': 1})):
            with self.subTest(nombre=nombre):
                self.assertIn('no tienes permiso', self.error(self.ejecutar(self.vendedora, nombre, argumentos)))
        self.assertFalse(self.env['dcasa.reels.ajustes'].search([('website_id', '=', self.sitio.id)]).mostrar)
        self.assertEqual(self.bajadas, [], 'a quien no tiene permiso no se le baja nada')
        todas = Brian._todas()
        self.assertEqual(todas['ver_reels']['nivel'], 'lectura')
        for nombre in HERRAMIENTAS:
            with self.subTest(nombre=nombre):
                if nombre != 'ver_reels':
                    self.assertEqual(todas[nombre]['nivel'], 'construccion')
                self.assertLess(len(todas[nombre]['descripcion']), 260, 'corta, para los modelos pequeños')
                self.assertLessEqual(len(todas[nombre]['parametros']), 5, 'como mucho cinco parámetros')
                self.assertTrue(todas[nombre]['ejemplos'])

    def test_ver_reels_sin_nada(self):
        datos = self.ok(self.ejecutar(self.gerente, 'ver_reels'))
        self.assertFalse(datos['mostrar'])
        self.assertEqual(datos['reels'], [])
        self.assertIn('apagada', datos['la_seccion'])
        self.assertEqual(datos['maximo_en_la_portada'], 4)
        self.assertEqual(datos['donde_se_cambia'], 'Sitio web › Configuración › Reels de la portada')
        self.assertIn('Lo más buscado', datos['donde_se_ve'])

    def test_agregar_baja_la_portada_con_el_descargador_seguro_y_la_guarda_en_webp(self):
        datos = self.agregar('C1a2B3c4D5e', texto='  Cómo   poner el pañal ')
        self.assertEqual(self.bajadas, [(FOTO, 8 * 1024 * 1024)], 'con el tope de la portada')
        [reel] = datos['reels']
        self.assertEqual((reel['texto'], reel['enlace'], reel['orden']),
                         ('Cómo poner el pañal', 'https://www.instagram.com/reel/C1a2B3c4D5e/', 1))
        self.assertFalse(reel['sale_en_la_portada'], 'la sección sigue apagada')
        guardado = self.env['dcasa.reel'].browse(reel['id'])
        with Image.open(io.BytesIO(base64.b64decode(guardado.with_context(bin_size=False).portada))) as foto:
            self.assertEqual(foto.format, 'WEBP')
        self.assertIn('Agregué el reel', datos['mensaje'])

    def test_encender_y_apagar(self):
        datos = self.ok(self.ejecutar(self.gerente, 'cambiar_reels', {'mostrar': 'sí'}))
        self.assertTrue(datos['mostrar'])
        self.assertIn('no sale', datos['ojo_no_sale'], 'encendida sin reels: lo dice')
        datos = self.agregar('C1a2B3c4D5e')
        self.assertTrue(datos['reels'][0]['sale_en_la_portada'])
        self.assertIn('sale en la portada con 1 reel', datos['la_seccion'])
        self.assertEqual(self.sitio._dcasa_reels_ids(), (datos['reels'][0]['id'],))
        datos = self.ok(self.ejecutar(self.admin, 'cambiar_reels', {'mostrar': False}))
        self.assertFalse(datos['mostrar'])
        self.assertEqual(self.sitio._dcasa_reels_ids(), ())
        datos = self.ok(self.ejecutar(self.admin, 'cambiar_reels', {'mostrar': False}))
        self.assertIn('ya estaba apagada', datos['mensaje'])

    def test_reemplazar_quitar_volver_a_poner_y_ordenar(self):
        self.ok(self.ejecutar(self.gerente, 'cambiar_reels', {'mostrar': True}))
        a = self.agregar('Primero1', texto='Primero')['reels'][-1]['id']
        b = self.agregar('Segundo2', texto='Segundo')['reels'][-1]['id']
        c = self.agregar('Tercero3', texto='Tercero')['reels'][-1]['id']

        self.contenido = imagen('PNG')
        datos = self.ok(self.ejecutar(self.gerente, 'poner_reel', {
            'reel': str(b), 'texto': 'Segundo, nuevo', 'url_portada': FOTO,
            'url_instagram': 'instagram.com/p/OtraPub9'}))
        reel_b = next(r for r in datos['reels'] if r['id'] == b)
        self.assertEqual((reel_b['texto'], reel_b['enlace']), ('Segundo, nuevo', 'https://www.instagram.com/p/OtraPub9/'))
        self.assertIn('el enlace', datos['mensaje'])

        datos = self.ok(self.ejecutar(self.gerente, 'quitar_reel', {'reel': a}))
        self.assertEqual([r['id'] for r in datos['reels']], [b, c])
        self.assertEqual([r['id'] for r in datos['quitados']], [a])
        self.assertEqual(self.sitio._dcasa_reels_ids(), (b, c))
        self.assertTrue(self.env['dcasa.reel'].with_context(active_test=False).browse(a).exists(), 'archivado')

        datos = self.ok(self.ejecutar(self.gerente, 'quitar_reel', {'reel': a}))
        self.assertIn('ya estaba quitado', datos['mensaje'])
        datos = self.ok(self.ejecutar(self.gerente, 'poner_reel', {'reel': a, 'activo': True}))
        self.assertEqual([r['id'] for r in datos['reels']], [a, b, c])

        datos = self.ok(self.ejecutar(self.gerente, 'cambiar_reels', {'orden': f'{c}, {a}'}))
        self.assertEqual([r['id'] for r in datos['reels']], [c, a, b], 'los que no se nombran van después')
        self.assertEqual(self.sitio._dcasa_reels_ids(), (c, a, b))
        self.assertEqual([r['url'] for r in self.sitio._dcasa_reels()],
                         [self.env['dcasa.reel'].browse(i).url for i in (c, a, b)])

    def test_como_mucho_cuatro_y_avisa(self):
        self.ok(self.ejecutar(self.gerente, 'cambiar_reels', {'mostrar': True}))
        for n in range(5):
            datos = self.agregar(f'Reel{n}Codigo')
        self.assertEqual(sum(r['sale_en_la_portada'] for r in datos['reels']), 4)
        self.assertIn('salen solo los 4 primeros', datos['ojo'])

    def test_lo_malo_no_cambia_nada(self):
        self.agregar('C1a2B3c4D5e')
        antes = self.ok(self.ejecutar(self.gerente, 'ver_reels'))
        reel = antes['reels'][0]['id']
        casos = [
            ('cambiar_reels', {}, 'Dime qué cambio'),
            ('cambiar_reels', {'accion': 'agregar'}, 'Parámetros que no existen'),
            ('cambiar_reels', {'orden': 'primero, segundo'}, '«orden» son los números'),
            ('cambiar_reels', {'orden': f'{reel}, {reel}'}, 'repetido'),
            ('cambiar_reels', {'orden': '999999'}, 'no son reels activos'),
            ('poner_reel', {'url_instagram': 'https://www.tiktok.com/@bc/video/1', 'url_portada': FOTO, 'texto': 'x'},
             'reel o una publicación de Instagram'),
            ('poner_reel', {'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': FOTO}, 'Falta «texto»'),
            ('poner_reel', {'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': FOTO, 'texto': 'a' * 126},
             'frase corta'),
            ('poner_reel', {'url_instagram': 'instagram.com/reel/Nuevo123',
                            'url_portada': 'http://cdn.example.com/a.jpg', 'texto': 'x'}, 'enlace https'),
            ('poner_reel', {'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': 'file:///etc/passwd',
                            'texto': 'x'}, 'enlace https'),
            ('poner_reel', {'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': FOTO, 'texto': 'x',
                            'activo': False}, 'Un reel nuevo sale activo'),
            ('poner_reel', {'reel': 999999, 'texto': 'x'}, 'No hay un reel con el número'),
            ('poner_reel', {'reel': reel}, 'dime qué cambia'),
            ('quitar_reel', {}, 'Falta «reel»'),
            ('quitar_reel', {'reel': reel, 'texto': 'otro'}, 'Parámetros que no existen'),
        ]
        for nombre, argumentos, error in casos:
            with self.subTest(nombre=nombre, argumentos=argumentos):
                mensaje = self.error(self.ejecutar(self.gerente, nombre, argumentos))
                self.assertIn(error, mensaje)
        # La portada que no se pudo bajar o que no es una imagen.
        argumentos = {'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': FOTO, 'texto': 'Nuevo'}
        self.contenido = None
        self.assertIn('No pude bajar la imagen', self.error(self.ejecutar(self.gerente, 'poner_reel', argumentos)))
        for contenido in (b'<svg xmlns="http://www.w3.org/2000/svg"/>', b'GIF89a' + b'0' * 30):
            self.contenido = contenido
            self.assertIn('no es una imagen', self.error(self.ejecutar(self.gerente, 'poner_reel', argumentos)))
        self.contenido = b'\x89PNG\r\n\x1a\n' + b'rota' * 30   # parece PNG y no lo es: lo rechaza el modelo
        self.assertIn('no se pudo leer', self.error(self.ejecutar(self.gerente, 'poner_reel', argumentos)))
        self.assertEqual(self.ok(self.ejecutar(self.gerente, 'ver_reels'))['reels'], antes['reels'])

    def test_el_descargador_de_verdad_no_baja_de_direcciones_internas(self):
        """Sin el simulador: ``descargar`` rechaza un enlace a la red interna antes de conectarse."""
        with patch.object(adjuntos, 'descargar', DESCARGAR_DE_VERDAD), \
                patch.object(adjuntos.requests, 'get') as conectar:
            for interna in ('https://127.0.0.1/portada.jpg', 'https://169.254.169.254/latest/meta-data',
                            'https://10.0.0.5/portada.jpg', 'https://[::1]/portada.jpg'):
                respuesta = self.ejecutar(self.gerente, 'poner_reel', {
                    'url_instagram': 'instagram.com/reel/Nuevo123', 'url_portada': interna, 'texto': 'x'})
                self.assertIn('No pude bajar la imagen', self.error(respuesta))
            conectar.assert_not_called()
        self.assertEqual(self.ok(self.ejecutar(self.gerente, 'ver_reels'))['reels'], [])


@tagged('post_install', '-at_install')
class TestReelsPorMCP(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerente = new_test_user(cls.env, login='reels_mcp_gerente',
                                    groups='base.group_user,dcasa_base.group_gerencia')
        cls.clave = cls.env['res.users.apikeys'].with_user(cls.gerente).sudo()._generate(
            'brian', 'MCP reels', fields.Datetime.now() + timedelta(days=1))

    def rpc(self, metodo, params):
        cuerpo = {'jsonrpc': '2.0', 'id': 1, 'method': metodo, 'params': params}
        respuesta = self.url_open('/brian/mcp', data=json.dumps(cuerpo), headers={
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
            'Authorization': f'Bearer {self.clave}'})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['result']

    def test_salen_por_mcp(self):
        herramientas = {h['name']: h for h in self.rpc('tools/list', {})['tools']}
        self.assertTrue(herramientas['ver_reels']['annotations']['readOnlyHint'])
        self.assertIn('url_portada', herramientas['poner_reel']['inputSchema']['properties'])
        self.assertEqual(set(herramientas['cambiar_reels']['inputSchema']['properties']), {'mostrar', 'orden'})
        for nombre in ('cambiar_reels', 'poner_reel', 'quitar_reel'):
            self.assertFalse(herramientas[nombre]['annotations']['readOnlyHint'], nombre)
        cambio = self.rpc('tools/call', {'name': 'cambiar_reels', 'arguments': {'mostrar': True}})
        self.assertFalse(cambio.get('isError'), cambio)
        self.assertTrue(cambio['structuredContent']['mostrar'])
        leido = self.rpc('tools/call', {'name': 'ver_reels', 'arguments': {}})
        self.assertFalse(leido.get('isError'), leido)
        self.assertTrue(leido['structuredContent']['mostrar'])
        self.assertEqual(leido['structuredContent']['donde_se_cambia'],
                         'Sitio web › Configuración › Reels de la portada')
