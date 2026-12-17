"""``poner_foto_producto`` y ``poner_video_producto`` (Brian/MCP, 2026-12-17) y el video en la ficha de Caleb.

La descarga es la segura de los adjuntos (test_adjuntos): aquí se simula el DNS y la respuesta, nunca sale nada a
internet. Lo que se mira: solo https y direcciones públicas, el tope de tamaño, el contenido (no el nombre) y adónde va
cada foto; el video queda como MP4 (con su tipo) y Caleb recibe su enlace solo si el producto lo tiene y está
publicado; Odoo lo sirve sin sesión solo si el producto está publicado (así lo baja el Worker).
"""
import base64
import io
from unittest.mock import patch

from PIL import Image

from odoo.tests import HttpCase, new_test_user, tagged

from .test_adjuntos import resolver, respuesta_falsa
from .test_herramientas import HerramientasCase

MB = 1024 * 1024
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00\x00\x00\x00mp42isom' + b'\x01' * 64
MOV = b'\x00\x00\x00\x14ftypqt  ' + b'\x00' * 64


def png(color='red'):
    salida = io.BytesIO()
    Image.new('RGB', (8, 8), color).save(salida, format='PNG')
    return salida.getvalue()


def bajando(contenido, ip='93.184.216.34', cabeceras=None):
    """El DNS da una dirección pública y la respuesta trae ``contenido``."""
    return resolver(ip), patch('requests.get', return_value=respuesta_falsa(contenido, cabeceras=cabeceras))


@tagged('post_install', '-at_install')
class TestMediosProducto(HerramientasCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.editor = new_test_user(
            cls.env, login='medios_gerente', name='Gerente Medios',
            groups='base.group_user,sales_team.group_sale_manager,product.group_product_manager')
        cls.queen = cls.colchon.product_variant_ids.filtered(lambda v: 'Zzqueen' in v.display_name)
        cls.queen.default_code = 'ZZ-COL-Q'

    def brian(self, nombre, argumentos, contenido=None, usuario=None, **kw):
        herramientas = self.env['brian.herramientas'].with_user(usuario or self.editor)
        if contenido is None:
            return herramientas.ejecutar(nombre, argumentos)
        dns, red = bajando(contenido, **kw)
        with dns, red:
            return herramientas.ejecutar(nombre, argumentos)

    def ok(self, respuesta):
        self.assertTrue(respuesta.get('ok'), respuesta)
        return respuesta['datos']

    def falla(self, respuesta):
        self.assertFalse(respuesta.get('ok'), respuesta)
        return respuesta['error']

    def video_de(self, plantilla):
        return plantilla._dcasa_video_adjunto()

    # ------------------------------------------------------------------
    # Fotos
    # ------------------------------------------------------------------

    def test_foto_principal_y_de_galeria(self):
        datos = self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/a.png'},
                                   png()))
        self.assertEqual((datos['uso'], datos['formato'], datos['fotos_en_galeria']), ('principal', 'PNG', 0))
        self.assertTrue(self.cama.image_1920)
        self.assertNotIn('aviso', datos, 'publicado: nada que avisar')
        datos = self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/b.png',
                                                           'uso': 'extra'}, png('blue')))
        self.assertEqual(datos['fotos_en_galeria'], 1)
        self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/c.png',
                                                   'uso': 'extra'}, png('green')))
        galeria = self.cama.product_template_image_ids.sorted('sequence')
        self.assertEqual(len(galeria), 2)
        self.assertLess(galeria[0].sequence, galeria[1].sequence, 'la nueva va al final de la galería')

    def test_con_el_codigo_de_una_talla_va_a_esa_talla(self):
        datos = self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-COL-Q', 'url': 'https://x.test/q.png'},
                                   png()))
        self.assertEqual(datos['talla'], 'ZZ-COL-Q')
        self.assertTrue(self.queen.image_variant_1920)
        self.assertFalse(self.colchon.image_1920, 'la foto de la talla no cambia la del producto')
        self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-COL-Q', 'url': 'https://x.test/q2.png',
                                                   'uso': 'extra'}, png('blue')))
        self.assertEqual(len(self.queen.product_variant_image_ids), 1)
        self.assertFalse(self.colchon.product_template_image_ids)

    def test_sin_publicar_lo_avisa(self):
        datos = self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-SECRETO', 'url': 'https://x.test/a.png'},
                                   png()))
        self.assertFalse(datos['publicado_en_web'])
        self.assertIn('publicar_producto_web', datos['aviso'])

    def test_lo_que_no_es_una_foto_no(self):
        for contenido in (b'%PDF-1.4 no soy foto', b'<svg xmlns="http://www.w3.org/2000/svg"/>', MP4):
            with self.subTest(contenido=contenido[:8]):
                error = self.falla(self.brian('poner_foto_producto',
                                              {'producto': 'ZZ-CAMA', 'url': 'https://x.test/foto.jpg'}, contenido))
                self.assertIn('no es una foto', error)
        self.assertFalse(self.cama.image_1920)

    def test_solo_enlaces_https_publicos(self):
        with patch('requests.get') as get:
            self.assertIn('https://', self.falla(self.brian(
                'poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'http://x.test/a.png'})))
            self.assertIn('https://', self.falla(self.brian(
                'poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'ftp://x.test/a.png'})))
            with resolver('10.0.0.5'):
                self.assertIn('pública', self.falla(self.brian(
                    'poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://interno.test/a.png'})))
            with resolver('169.254.169.254'):
                self.falla(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA',
                                                              'url': 'https://metadatos.test/a.png'}))
            get.assert_not_called()

    def test_tope_de_tamano_y_redirecciones(self):
        error = self.falla(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/a.png'},
                                      b'x', cabeceras={'Content-Length': str(11 * MB)}))
        self.assertIn('10 MB', error)
        dns = resolver('93.184.216.34')
        with dns, patch('requests.get', return_value=respuesta_falsa(estado=302)):
            self.falla(self.env['brian.herramientas'].with_user(self.editor).ejecutar(
                'poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/a.png'}))

    def test_solo_gerencia_de_ventas_y_queda_auditada(self):
        nombres = {e['name'] for e in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertFalse({'poner_foto_producto', 'poner_video_producto'} & nombres)
        self.falla(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/a.png'}, png(),
                              usuario=self.vendedora))
        self.assertFalse(self.cama.image_1920)
        self.ok(self.brian('poner_foto_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/a.png'}, png()))
        todas = self.env['brian.herramientas']._todas()
        self.assertEqual({todas[n]['nivel'] for n in ('poner_foto_producto', 'poner_video_producto')},
                         {'construccion'})
        self.assertTrue(self.env['brian.accion'].sudo().search([('herramienta', '=', 'poner_foto_producto')]))

    # ------------------------------------------------------------------
    # Video
    # ------------------------------------------------------------------

    def test_video_poner_cambiar_y_quitar(self):
        datos = self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/v.mp4'},
                                   MP4))
        self.assertTrue(datos['tiene_video'])
        adjunto = self.video_de(self.cama)
        self.assertEqual(adjunto.mimetype, 'video/mp4', 'sin el tipo, WhatsApp no lo manda como video')
        self.assertEqual(base64.b64decode(self.cama.dcasa_video), MP4)
        self.assertEqual(datos['enlace'], self.cama._dcasa_video_url(self.env['brian.herramientas']._j_base_url()))
        self.assertIn('/web/content/product.template/', datos['enlace'])
        self.assertTrue(self.ok(self.brian('ver_producto', {'producto': 'ZZ-CAMA'}))['tiene_video'])
        primer_enlace = datos['enlace']

        otro = MP4 + b'\x02' * 32
        datos = self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/w.mp4'},
                                   otro))
        self.assertIn('cambiado', datos['mensaje'])
        self.assertEqual(base64.b64decode(self.cama.dcasa_video), otro)
        self.assertEqual(self.video_de(self.cama).mimetype, 'video/mp4', 'también al cambiarlo')
        self.assertNotEqual(datos['enlace'], primer_enlace, 'el enlace cambia con el video (el Worker no usa el viejo)')

        self.falla(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/v.mp4',
                                                       'quitar': True}))
        datos = self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'quitar': True}))
        self.assertFalse(datos['tiene_video'])
        self.assertFalse(self.video_de(self.cama))
        self.assertIsNone(self.cama._dcasa_video_url())
        datos = self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'quitar': True}))
        self.assertIn('no tenía video', datos['mensaje'])

    def test_video_sin_publicar_no_da_enlace(self):
        datos = self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-SECRETO', 'url': 'https://x.test/v.mp4'},
                                   MP4))
        self.assertNotIn('enlace', datos)
        self.assertIn('publicar_producto_web', datos['aviso'])

    def test_lo_que_no_es_un_mp4_no(self):
        casos = ((png(), 'no es un video MP4'), (MOV, '.mov'), (b'\x1a\x45\xdf\xa3webm', 'no es un video MP4'),
                 (b'\x00\x00\x00\x18ftypheic' + b'\x00' * 16, 'HEIC'))
        for contenido, dice in casos:
            with self.subTest(dice=dice):
                error = self.falla(self.brian('poner_video_producto',
                                              {'producto': 'ZZ-CAMA', 'url': 'https://x.test/v.mp4'}, contenido))
                self.assertIn(dice, error)
        self.assertFalse(self.video_de(self.cama))

    def test_video_de_mas_de_16_mb_no(self):
        error = self.falla(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/v.mp4'},
                                      b'x', cabeceras={'Content-Length': str(16 * MB + 1)}))
        self.assertIn('16 MB', error)
        self.assertIn('enlace', self.falla(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA'})))

    # ------------------------------------------------------------------
    # Caleb: el enlace del video en la ficha (el contrato con el Worker)
    # ------------------------------------------------------------------

    def test_caleb_recibe_el_video_solo_si_hay(self):
        codigo = self.cama.dcasa_codigo_publico
        self.assertNotIn('video', self.salida('ver_producto', {'codigo': codigo}))
        self.ok(self.brian('poner_video_producto', {'producto': 'ZZ-CAMA', 'url': 'https://x.test/v.mp4'}, MP4))
        ficha = self.salida('ver_producto', {'codigo': codigo})
        base = self.env['brian.herramientas']._j_base_url()
        self.assertEqual(ficha['video'], self.cama._dcasa_video_url(base))
        self.assertTrue(ficha['video'].startswith(f'{base}/web/content/product.template/{self.cama.id}/dcasa_video/'))
        self.assertIn('?unique=', ficha['video'])
        (tarjeta,) = self.salida('buscar_productos', {'consulta': 'ZZ-CAMA'})['productos']
        self.assertEqual(tarjeta['video'], ficha['video'])
        # Los demás productos no traen la llave.
        (sofa,) = self.salida('buscar_productos', {'consulta': 'ZZ-SOFA'})['productos']
        self.assertNotIn('video', sofa)


@tagged('post_install', '-at_install')
class TestVideoServido(HttpCase):
    """El Worker baja el video sin sesión: Odoo lo sirve como MP4 si el producto está publicado, y si no, no."""

    def setUp(self):
        super().setUp()
        Template = self.env['product.template']
        self.publicado = Template.create({'name': 'Zzvideo Publicado', 'is_published': True, 'sale_ok': True})
        self.oculto = Template.create({'name': 'Zzvideo Oculto', 'is_published': False, 'sale_ok': True})
        for plantilla in self.publicado | self.oculto:
            plantilla.dcasa_video = base64.b64encode(MP4)
            plantilla._dcasa_video_adjunto().write({'mimetype': 'video/mp4'})

    def test_publicado_se_sirve_como_mp4(self):
        respuesta = self.url_open(self.publicado._dcasa_video_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.headers['Content-Type'].split(';')[0], 'video/mp4')
        self.assertEqual(respuesta.content, MP4)

    def test_sin_publicar_no_se_sirve(self):
        respuesta = self.url_open(self.oculto._dcasa_video_url())
        self.assertNotEqual(respuesta.status_code, 200)
        self.assertNotEqual(respuesta.content, MP4)
