"""Reels de Instagram en la portada (models/reels.py, pedido del dueño aprobado el 2026-12-17, con interruptor).

* La portada: encendido y con reels, la sección sale entre «Lo más buscado» y lo que dicen las mamás, con cada portada
  que abre su enlace limpio en una pestaña nueva, con texto alternativo y sin nada de Instagram cargado en la página;
  apagado, o encendido sin reels activos, no sale. Como mucho 4, en el orden del panel.
* El enlace: solo reels o publicaciones de Instagram, guardados limpios.
* La portada: solo imágenes de verdad (JPG, PNG o WebP), siempre WebP, sin metadatos y dentro de 1080 × 1920.
* La foto se sirve a un visitante solo mientras el reel sale en la portada; la caché de la página cambia con los reels.
* Quién: Gerencia y los administradores; una vendedora no los ve.
* El teléfono: 390 px, sin desplazamiento de lado y cada portada mucho más grande que 44 px.
"""
import base64
import io

import lxml.html
from PIL import Image

from odoo import Command
from odoo.addons.website_dcasa.models import reels as R
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

from .chrome_movil import ChromeMovilCase

ENLACE = 'https://www.instagram.com/reel/{}/'


def imagen(ancho=90, alto=160, formato='PNG', color=(238, 146, 74), **extra):
    salida = io.BytesIO()
    modo = 'RGBA' if formato == 'PNG' and extra.pop('transparente', False) else 'RGB'
    Image.new(modo, (ancho, alto), color + ((0,) if modo == 'RGBA' else ())).save(salida, formato, **extra)
    return salida.getvalue()


def b64(datos):
    return base64.b64encode(datos)


class ReelsCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sitio = cls.env.ref('website.default_website')
        cls.ajustes = cls.env['dcasa.reels.ajustes']._dcasa_del_sitio(cls.sitio, crear=True)
        cls.Reel = cls.env['dcasa.reel']

    def reel(self, codigo, orden=10, **valores):
        return self.Reel.create({'website_id': self.sitio.id, 'titulo': f'Video {codigo}', 'sequence': orden,
                                 'url': f'instagram.com/reel/{codigo}/?igsh=abc123', 'portada': b64(imagen()),
                                 **valores})


@tagged('post_install', '-at_install')
class TestReelsDatos(ReelsCase):

    def test_el_enlace_solo_es_un_reel_o_una_publicacion_de_instagram_y_se_guarda_limpio(self):
        buenos = {
            'https://www.instagram.com/reel/C1a2B3c4D5e/': ENLACE.format('C1a2B3c4D5e'),
            'instagram.com/reel/C1a2B3c4D5e?igsh=MWQ1ZGUxMzBkMA==': ENLACE.format('C1a2B3c4D5e'),
            'https://instagram.com/reels/C1a2B3c4D5e/': ENLACE.format('C1a2B3c4D5e'),
            'http://m.instagram.com/reel/C1a2B3c4D5e': ENLACE.format('C1a2B3c4D5e'),
            'https://www.instagram.com/babycalebpanama/reel/C1a2B3c4D5e/': ENLACE.format('C1a2B3c4D5e'),
            'https://www.instagram.com/p/C1a2B3c4D5e/#comentarios': 'https://www.instagram.com/p/C1a2B3c4D5e/',
            '  HTTPS://WWW.INSTAGRAM.COM/p/C1a2B3c4D5e  ': 'https://www.instagram.com/p/C1a2B3c4D5e/',
        }
        for texto, limpio in buenos.items():
            with self.subTest(texto=texto):
                self.assertEqual(R.enlace_instagram(texto), limpio)
        for malo in ('', None, 12, 'https://www.instagram.com/babycalebpanama/', 'https://www.instagram.com/',
                     'https://www.instagram.com/stories/babycalebpanama/123/', 'https://instagram.com.malo.com/reel/C1a2B3c4D5e/',
                     'https://evil.com/?u=instagram.com/reel/C1a2B3c4D5e', 'javascript:alert(1)//instagram.com/reel/x',
                     'https://www.instagram.com:8443/reel/C1a2B3c4D5e/', 'https://usuario:clave@instagram.com/reel/C1a2B3c4D5e/',
                     'https://www.instagram.com/reel/C1a2B3c4D5e/extra/', 'https://www.instagram.com/reel/ab/',
                     'https://www.instagram.com/reel/C1a2 B3c4D5e/', 'ftp://instagram.com/reel/C1a2B3c4D5e/',
                     'https://www.tiktok.com/@babycaleb/video/123456789'):
            with self.subTest(malo=malo):
                self.assertIsNone(R.enlace_instagram(malo))

    def test_al_guardar_el_enlace_queda_limpio_y_uno_malo_no_se_guarda(self):
        reel = self.reel('C1a2B3c4D5e')
        self.assertEqual(reel.url, ENLACE.format('C1a2B3c4D5e'))
        with self.assertRaises(ValidationError):
            reel.url = 'https://www.youtube.com/watch?v=abc'
        with self.assertRaises(ValidationError):
            self.reel('x')

    def test_el_texto_es_una_frase_corta(self):
        reel = self.reel('C1a2B3c4D5e', titulo='  Cómo   poner el pañal  ')
        self.assertEqual(reel.titulo, 'Cómo poner el pañal')
        with self.assertRaises(ValidationError):
            reel.titulo = 'a' * (R.MAX_TITULO + 1)

    def test_la_portada_se_guarda_en_webp_sin_metadatos_y_dentro_de_1080_por_1920(self):
        exif = Image.Exif()
        exif[0x0112] = 6       # orientación: la foto del teléfono viene acostada
        exif[0x010F] = 'Telefono de prueba'
        grande = imagen(4000, 2000, 'JPEG', exif=exif.tobytes())
        reel = self.reel('C1a2B3c4D5e', portada=b64(grande))
        datos = base64.b64decode(reel.with_context(bin_size=False).portada)
        with Image.open(io.BytesIO(datos)) as guardada:
            self.assertEqual(guardada.format, 'WEBP')
            self.assertEqual(guardada.size, (960, 1920), 'enderezada (de pie) y dentro de 1080 × 1920')
            self.assertFalse(guardada.getexif(), 'sin los datos escondidos de la foto')
        chica = base64.b64decode(reel.with_context(bin_size=False).portada_chica)
        with Image.open(io.BytesIO(chica)) as foto:
            self.assertEqual((foto.format, foto.size), ('WEBP', (480, 960)))
        # Una chica no se agranda; una con transparencias se aplana sobre el crema.
        reel.portada = b64(imagen(60, 100, 'PNG', transparente=True))
        with Image.open(io.BytesIO(base64.b64decode(reel.with_context(bin_size=False).portada))) as foto:
            self.assertEqual((foto.size, foto.mode), ((60, 100), 'RGB'))
            # WebP con pérdida corre un color en una unidad o dos: se compara con margen.
            for canal, crema in zip(foto.getpixel((5, 5))[:3], R.FONDO_CREMA, strict=True):
                self.assertLessEqual(abs(canal - crema), 3)

    def test_una_portada_que_no_es_imagen_no_se_guarda(self):
        gif = io.BytesIO()
        Image.new('RGB', (10, 10)).save(gif, 'GIF')
        malas = (b'<svg xmlns="http://www.w3.org/2000/svg"/>', b'%PDF-1.4 no soy foto', gif.getvalue(),
                 b'\x89PNG\r\n\x1a\n' + b'basura' * 20, b'RIFF\x00\x00\x00\x00WEBPVP8 roto')
        for mala in malas:
            with self.subTest(mala=mala[:12]), self.assertRaises(ValidationError):
                self.reel('C1a2B3c4D5e', portada=b64(mala))
        with self.assertRaises(ValueError):
            R.portada_webp(b'\xff\xd8\xff' + b'0' * (R.MAX_BYTES_PORTADA + 1))

    def test_como_mucho_cuatro_en_el_orden_del_panel_y_solo_los_activos(self):
        self.ajustes.mostrar = True
        reels = [self.reel(f'Codigo{n}AB', orden=10 * (6 - n)) for n in range(1, 6)]
        reels[2].active = False
        esperado = [reels[4], reels[3], reels[1], reels[0]]
        self.assertEqual(list(self.sitio._dcasa_reels_ids()), [r.id for r in esperado])
        self.assertEqual([r['url'] for r in self.sitio._dcasa_reels()], [r.url for r in esperado])
        self.assertEqual(
            {r.id: r.en_portada for r in self.Reel.with_context(active_test=False).search([])},
            {r.id: r in esperado for r in reels})
        self.ajustes.mostrar = False
        self.assertEqual(self.sitio._dcasa_reels_ids(), ())
        self.assertEqual(self.sitio._dcasa_reels(), [])

    def test_la_cache_de_la_portada_cambia_con_los_reels(self):
        pagina = self.env.ref('website.homepage_page')
        pedido = type('Pedido', (), {})()
        pedido.website = self.sitio
        pedido.lang = self.env['res.lang']._lang_get('en_US')
        pedido.httprequest = type('H', (), {'path': '/'})()
        pedido.session = type('S', (), {'debug': ''})()
        reel = self.reel('C1a2B3c4D5e')
        apagada = pagina._get_cache_key(pedido)
        self.ajustes.mostrar = True
        encendida = pagina._get_cache_key(pedido)
        self.assertNotEqual(apagada, encendida)
        otro = self.reel('Otro123', orden=1)
        con_otro = pagina._get_cache_key(pedido)
        self.assertNotEqual(encendida, con_otro, 'agregar uno se ve al momento')
        otro.sequence = 99
        self.assertNotEqual(con_otro, pagina._get_cache_key(pedido), 'cambiar el orden también')
        # Cambiar uno (su texto o su foto) le cambia la fecha de modificación: dentro de una misma transacción de
        # prueba esa fecha no avanza, así que se simula como si el cambio fuera de otro día.
        antes = pagina._get_cache_key(pedido)
        self.env.cr.execute("UPDATE dcasa_reel SET write_date = '2030-01-01' WHERE id = %s", [reel.id])
        reel.invalidate_recordset(['write_date'])
        self.assertNotEqual(antes, pagina._get_cache_key(pedido), 'cambiar un reel se ve al momento')

    def test_solo_gerencia_y_los_administradores(self):
        def usuario(login, *grupos):
            return self.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login,
                'group_ids': [Command.set([self.env.ref(g).id for g in ('base.group_user', *grupos)])]})

        reel = self.reel('C1a2B3c4D5e')
        vendedora = usuario('reels_vendedora', 'dcasa_base.group_vendedora')
        gerencia = usuario('reels_gerencia', 'dcasa_base.group_gerencia')
        with self.assertRaises(AccessError):
            reel.with_user(vendedora).read(['titulo'])
        with self.assertRaises(AccessError):
            self.ajustes.with_user(vendedora).write({'mostrar': True})
        self.ajustes.with_user(gerencia).write({'mostrar': True})
        nuevo = self.Reel.with_user(gerencia).create({
            'ajustes_id': self.ajustes.id, 'titulo': 'Desde la lista', 'url': ENLACE.format('Lista123'),
            'portada': b64(imagen())})
        self.assertEqual(nuevo.website_id, self.sitio, 'el sitio sale de sus ajustes')
        accion = self.env['dcasa.reels.ajustes'].with_user(gerencia).action_abrir()
        self.assertEqual((accion['res_model'], accion['res_id']), ('dcasa.reels.ajustes', self.ajustes.id))
        menu = self.env.ref('website_dcasa.menu_dcasa_reels')
        self.assertEqual(set(menu.group_ids.mapped(lambda g: g.get_external_id()[g.id])),
                         {'dcasa_base.group_gerencia', 'base.group_system'})


@tagged('post_install', '-at_install')
class TestReelsEnLaPortada(ChromeMovilCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sitio = cls.env.ref('website.default_website')
        cls.ajustes = cls.env['dcasa.reels.ajustes']._dcasa_del_sitio(cls.sitio, crear=True)
        # Un producto publicado: así sale «Lo más buscado» y se puede ver que los reels van debajo.
        cls.env['product.template'].create({'name': 'PAÑAL DE PRUEBA REELS', 'list_price': 10.0,
                                            'is_published': True, 'taxes_id': [Command.clear()]})
        cls.reels = cls.env['dcasa.reel'].create([{
            'website_id': cls.sitio.id, 'sequence': n, 'titulo': f'Cómo usar el producto {n}',
            'url': f'https://www.instagram.com/reel/Reel{n}Codigo/?igsh=xyz', 'portada': b64(imagen()),
        } for n in range(1, 5)])

    def portada(self):
        return self.url_open('/').text

    def test_encendido_con_reels_la_seccion_sale_debajo_de_lo_mas_buscado(self):
        self.ajustes.mostrar = True
        html = self.portada()
        self.assertIn('id="reels"', html)
        self.assertLess(html.index('Lo más buscado'), html.index('id="reels"'))
        self.assertLess(html.index('id="reels"'), html.index('Lo que dicen nuestras mamás.'))
        seccion = lxml.html.fromstring(html).get_element_by_id('reels')
        self.assertEqual(seccion.get('aria-labelledby'), 'dcasa-reels-titulo')
        self.assertEqual(seccion.xpath('string(.//h2)').strip(), 'Míralo en video')
        enlaces = seccion.xpath('.//a[contains(@class, "o_dcasa_reel")]')
        self.assertEqual([a.get('href') for a in enlaces],
                         [f'https://www.instagram.com/reel/Reel{n}Codigo/' for n in range(1, 5)],
                         'cada portada abre su reel (limpio, sin ?igsh) en el orden del panel')
        for n, (a, reel) in enumerate(zip(enlaces, self.reels, strict=True), start=1):
            self.assertEqual((a.get('target'), a.get('rel')), ('_blank', 'noopener noreferrer'))
            self.assertIn('se abre en una pestaña nueva', a.text_content())
            img = a.find('.//img')
            self.assertEqual(img.get('alt'), f'Cómo usar el producto {n}')
            self.assertIn(f'/web/image/dcasa.reel/{reel.id}/portada_chica', img.get('src'))
            self.assertIn(f'/web/image/dcasa.reel/{reel.id}/portada', img.get('srcset'))
            self.assertEqual(img.get('loading'), 'lazy')
        perfil = seccion.xpath('.//a[contains(@class, "o_dcasa_link")]')
        self.assertEqual([a.get('href') for a in perfil], ['https://www.instagram.com/babycalebpanama'],
                         '«Ver más en Instagram» lleva al perfil del sitio')
        # Nada de Instagram se carga en la página: ni reproductor, ni scripts, ni marcos.
        self.assertFalse(seccion.xpath('.//iframe | .//script | .//blockquote | .//video'))
        for de_instagram in ('embed.js', 'cdninstagram', 'instagram.com/embed'):
            self.assertNotIn(de_instagram, html)

        # El quinto activo no sale (como mucho 4) y uno apagado tampoco.
        self.reels[1].active = False
        quinto = self.env['dcasa.reel'].create({'website_id': self.sitio.id, 'sequence': 50, 'titulo': 'El quinto',
                                                'url': ENLACE.format('Quinto123'), 'portada': b64(imagen())})
        seccion = lxml.html.fromstring(self.portada()).get_element_by_id('reels')
        self.assertEqual([a.get('href') for a in seccion.xpath('.//a[contains(@class, "o_dcasa_reel")]')],
                         [r.url for r in self.reels - self.reels[1]] + [quinto.url])

    def test_apagado_no_sale(self):
        self.ajustes.mostrar = False
        html = self.portada()
        self.assertNotIn('o_dcasa_reels', html)
        self.assertNotIn('instagram.com/reel/', html)

    def test_encendido_sin_reels_activos_no_sale(self):
        self.ajustes.mostrar = True
        self.reels.active = False
        self.assertNotIn('o_dcasa_reels', self.portada())
        self.reels.unlink()
        self.assertNotIn('o_dcasa_reels', self.portada())

    def test_la_foto_se_sirve_al_visitante_solo_mientras_sale_en_la_portada(self):
        reel = self.reels[0]
        ruta = f'/web/image/dcasa.reel/{reel.id}/portada_chica'
        self.ajustes.mostrar = True
        respuesta = self.url_open(ruta)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.headers['Content-Type'], 'image/webp')
        self.ajustes.mostrar = False
        self.assertNotEqual(self.url_open(ruta).headers['Content-Type'], 'image/webp',
                            'apagado: un visitante no la lee (sale la imagen genérica de Odoo)')

    def test_en_el_telefono_sin_desplazamiento_de_lado_y_portadas_grandes(self):
        self.ajustes.mostrar = True
        with self._chrome_movil(390) as browser:
            browser.navigate_to(self.base_url() + '/', wait_stop=True)
            self.assertTrue(browser._wait_ready(), 'la portada no terminó de cargar')
            medidas = self._evaluar(browser, """(() => {
                const seccion = document.getElementById('reels');
                seccion.scrollIntoView();
                const tarjetas = [...seccion.querySelectorAll('a.o_dcasa_reel')].map((a) => {
                    const r = a.getBoundingClientRect();
                    return [Math.round(r.width), Math.round(r.height), a.querySelector('img').alt];
                });
                const titulo = getComputedStyle(seccion.querySelector('h2')).fontSize;
                return {tarjetas, ancho: document.documentElement.scrollWidth, pantalla: window.innerWidth,
                        titulo: parseFloat(titulo)};
            })()""")
        self.assertLessEqual(medidas['ancho'], medidas['pantalla'] + 1, 'la página no se arrastra de lado')
        self.assertEqual(len(medidas['tarjetas']), 4)
        for ancho, alto, alt in medidas['tarjetas']:
            self.assertGreaterEqual(min(ancho, alto), 44, 'lo que se toca mide al menos 44 px')
            self.assertGreater(alto, ancho, 'portada vertical')
            self.assertTrue(alt)
        self.assertGreaterEqual(medidas['titulo'], 16)
