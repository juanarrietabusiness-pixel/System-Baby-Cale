"""Reels de Instagram en la portada (pedido del dueño, aprobado el 2026-12-17, con interruptor).

* **Lo que se ve**: entre «Lo más buscado» y lo que dicen las mamás, de una a cuatro portadas verticales (9:16); cada
  una abre su reel (o su publicación) de Instagram en una pestaña nueva. **Sin reproductor ni scripts de Instagram**:
  la portada es una foto nuestra servida por el sitio, así la página sigue rápida y nada de afuera se carga (ni
  rastreadores ni una política de seguridad más abierta). La plantilla es ``website_dcasa.seccion_reels``
  (``views/homepage_templates.xml``) y el estilo, «Reels de Instagram» en ``static/src/scss/dcasa.scss``.
* **El dato**: ``dcasa.reels.ajustes`` (uno por sitio) con el interruptor «Mostrar los reels en la portada»
  (``mostrar``, **apagado de fábrica**: desplegar esto no cambia la portada hasta que alguien lo encienda) y la lista
  ``dcasa.reel``: lo que se ve en la portada (el texto que lee el lector de pantalla), el enlace de Instagram, la foto
  de la portada, el orden y si está activo. Sin interruptor, o sin ningún reel activo con portada, la sección no sale.
* **El enlace** solo puede ser un reel o una publicación de Instagram (``instagram.com/reel/…``, ``/reels/…`` o
  ``/p/…``, también con el usuario delante) y se guarda limpio: ``https://www.instagram.com/reel/<código>/``, sin lo
  que Instagram le pega al compartir (``?igsh=…``).
* **La portada** se guarda siempre en WebP, enderezada, sin metadatos (la ubicación de una foto del teléfono no sale)
  y dentro de 1080 × 1920; al lado, una de 540 × 960 para el teléfono (``portada_chica``). Solo JPG, PNG o WebP de
  verdad (por su contenido, no por el nombre), hasta ``MAX_BYTES_PORTADA`` y ``MAX_PIXELES_PORTADA``.
* **Quién**: Gerencia y los administradores, en «Sitio web › Configuración › Reels de la portada» y por Brian y el MCP
  (``ver_reels``, ``cambiar_reels``, ``poner_reel`` y ``quitar_reel``, en
  ``dcasa_brian_tienda/models/herramientas_reels.py``). Un visitante no lee estos modelos: la portada los pide con
  ``sudo`` y la foto se sirve por ``/web/image`` solo mientras el reel sale en la portada (``_can_return_content``).
* **La caché de la página** (hasta 1 h) lleva la firma de los reels (``Website._dcasa_reels_firma``): un cambio se ve
  al momento.
"""
import base64
import binascii
import io
import re
from urllib.parse import urlsplit

from PIL import Image, ImageOps, WebPImagePlugin  # noqa: F401 — odoo.tools.image deja solo los formatos que registra

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.http import request

# Cuántos reels salen como mucho (el pedido: «3–4 portadas»; más no caben en una fila de la computadora).
MAX_REELS = 4
MAX_TITULO = 125   # lo que se recomienda para un texto alternativo: una frase
MAX_BYTES_PORTADA = 8 * 1024 * 1024
MAX_PIXELES_PORTADA = 40_000_000   # una «bomba» de descompresión es pequeña en bytes y enorme en píxeles
LADO_PORTADA = (1080, 1920)
LADO_CHICA = (540, 960)
CALIDAD_WEBP = 80
FORMATOS_PORTADA = ('JPEG', 'PNG', 'WEBP')
FONDO_CREMA = (0xF9, 0xF6, 0xED)   # bg de la marca: una portada con transparencias se aplana sobre el crema
HOSTS_INSTAGRAM = frozenset({'instagram.com', 'www.instagram.com', 'm.instagram.com'})
_RUTA_INSTAGRAM = re.compile(r'^/(?:[A-Za-z0-9._]{1,30}/)?(reels?|p)/([A-Za-z0-9_-]{5,64})/?$')
_RUTA_PERFIL = re.compile(r'^/[A-Za-z0-9._]{1,30}/?$')
_MEMO = '_dcasa_reels_portada'


def enlace_instagram(texto):
    """El enlace limpio de un reel o una publicación de Instagram, o ``None`` si no es uno.

    ``https://www.instagram.com/reel/<código>/`` (de ``/reel/``, ``/reels/`` o ``usuario/reel/``) o
    ``https://www.instagram.com/p/<código>/``. Se aceptan sin ``https://`` y con lo que Instagram pega al compartir
    (``?igsh=…``), que se quita. Nada de otros sitios, puertos, usuarios con clave ni espacios.
    """
    if not isinstance(texto, str):
        return None
    texto = texto.strip()
    if not texto or len(texto) > 500 or any(c.isspace() for c in texto):
        return None
    if '://' not in texto:
        texto = f'https://{texto}'
    try:
        partes = urlsplit(texto)
        puerto = partes.port
    except ValueError:
        return None
    if partes.scheme not in ('https', 'http') or puerto is not None or partes.username or partes.password:
        return None
    if (partes.hostname or '').lower() not in HOSTS_INSTAGRAM:
        return None
    coincide = _RUTA_INSTAGRAM.match(partes.path)
    if not coincide:
        return None
    tipo = 'p' if coincide.group(1) == 'p' else 'reel'
    return f'https://www.instagram.com/{tipo}/{coincide.group(2)}/'


def perfil_instagram(texto):
    """El enlace del perfil de Instagram del sitio (``https://www.instagram.com/<usuario>``) o ``''``."""
    try:
        partes = urlsplit((texto or '').strip())
    except ValueError:
        return ''
    if partes.scheme != 'https' or (partes.hostname or '').lower() not in HOSTS_INSTAGRAM or partes.port:
        return ''
    if not _RUTA_PERFIL.match(partes.path):
        return ''
    return f'https://www.instagram.com{partes.path.rstrip("/")}'


def tipo_de_imagen(datos):
    """``JPEG``, ``PNG`` o ``WEBP`` según los primeros bytes (el nombre del archivo no cuenta); si no, ``None``."""
    cabeza = bytes(datos[:16])
    if cabeza[:3] == b'\xff\xd8\xff':
        return 'JPEG'
    if cabeza[:8] == b'\x89PNG\r\n\x1a\n':
        return 'PNG'
    if cabeza[:4] == b'RIFF' and cabeza[8:12] == b'WEBP':
        return 'WEBP'
    return None


def portada_webp(datos, lado=LADO_PORTADA):
    """La portada lista para guardar: WebP dentro de ``lado`` (sin agrandar), enderezada según su orientación, sin
    metadatos y sin transparencias (sobre el crema). ``ValueError`` con el porqué en palabras sencillas."""
    if not isinstance(datos, (bytes, bytearray)) or not datos:
        raise ValueError('La portada está vacía.')
    if len(datos) > MAX_BYTES_PORTADA:
        raise ValueError(f'La portada pesa más de {MAX_BYTES_PORTADA // (1024 * 1024)} MB: usa una más liviana.')
    if tipo_de_imagen(datos) is None:
        raise ValueError('La portada tiene que ser una imagen JPG, PNG o WebP.')
    try:
        with Image.open(io.BytesIO(bytes(datos))) as original:
            if original.format not in FORMATOS_PORTADA:
                raise ValueError('La portada tiene que ser una imagen JPG, PNG o WebP.')
            if original.width * original.height > MAX_PIXELES_PORTADA:
                raise ValueError('La portada es demasiado grande (en píxeles): usa una de tamaño normal.')
            imagen = ImageOps.exif_transpose(original)
            if imagen.mode in ('RGBA', 'LA', 'PA') or (imagen.mode == 'P' and 'transparency' in imagen.info):
                rgba = imagen.convert('RGBA')
                fondo = Image.new('RGB', rgba.size, FONDO_CREMA)
                fondo.paste(rgba, mask=rgba.getchannel('A'))
                imagen = fondo
            else:
                imagen = imagen.convert('RGB')
            imagen.thumbnail(lado, Image.LANCZOS)
            salida = io.BytesIO()
            imagen.save(salida, format='WEBP', quality=CALIDAD_WEBP, method=4)
    except ValueError:
        raise
    except Exception:   # noqa: BLE001 — una imagen rota o tramposa no se guarda: se dice en palabras sencillas
        raise ValueError('La portada no se pudo leer como imagen: prueba con otra.') from None
    return salida.getvalue()


def _bytes(valor):
    """Los bytes de un campo de imagen (base64 en texto o en bytes)."""
    if isinstance(valor, str):
        valor = valor.encode()
    try:
        return base64.b64decode(valor, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('La portada no se pudo leer como imagen: prueba con otra.') from None


def _b64(datos):
    return base64.b64encode(datos)


class DcasaReelsAjustes(models.Model):
    """Los reels de la portada de un sitio: el interruptor y la lista. Uno por sitio, como los ajustes del carrusel
    (``dcasa.portada.ajustes``): Gerencia escribe aquí y no en ``website``."""
    _name = 'dcasa.reels.ajustes'
    _description = 'Reels de Instagram de la portada'
    _order = 'website_id'

    website_id = fields.Many2one('website', 'Sitio', required=True, ondelete='cascade', index=True,
                                 default=lambda self: self.env['website'].get_current_website())
    mostrar = fields.Boolean(
        'Mostrar los reels en la portada', default=False,
        help='Encendido: la portada muestra la sección «Reels» con las portadas activas (hasta 4), debajo de «Lo más '
             'buscado». Apagado, o sin portadas activas, la sección no sale.')
    reel_ids = fields.One2many('dcasa.reel', 'ajustes_id', 'Reels', context={'active_test': False},
                               help='Cada reel es una portada que abre su video de Instagram en una pestaña nueva. '
                                    'Salen en este orden; los apagados no salen.')

    _sitio_unico = models.Constraint('unique(website_id)', 'Cada sitio tiene un solo juego de reels.')

    def write(self, vals):
        if 'website_id' in vals and any(ajustes.website_id.id != vals['website_id'] for ajustes in self):
            raise ValidationError(self.env._('Los reels no se pasan a otro sitio: cada sitio tiene los suyos.'))
        return super().write(vals)

    @api.model
    def _dcasa_del_sitio(self, sitio, crear=False):
        """Los ajustes de ``sitio`` (vacíos si no hay y no se pide crearlos), en sudo: los lee la portada pública."""
        Ajustes = self.sudo()
        ajustes = Ajustes.search([('website_id', '=', sitio.id)], limit=1)
        if not ajustes and crear:
            ajustes = Ajustes.create({'website_id': sitio.id})
        return ajustes

    @api.model
    def action_abrir(self):
        """El menú «Reels de la portada»: los ajustes del sitio actual (los crea apagados si faltan)."""
        sitio = self.env['website'].get_current_website()
        ajustes = self.search([('website_id', '=', sitio.id)], limit=1) or self.create({'website_id': sitio.id})
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Reels de la portada'),
            'res_model': self._name,
            'res_id': ajustes.id,
            'view_mode': 'form',
            'views': [(self.env.ref('website_dcasa.view_dcasa_reels_ajustes_form').id, 'form')],
            'target': 'current',
        }


class DcasaReel(models.Model):
    _name = 'dcasa.reel'
    _description = 'Reel de Instagram de la portada'
    _order = 'sequence, id'

    sequence = fields.Integer('Orden', default=10)
    website_id = fields.Many2one('website', 'Sitio', required=True, ondelete='cascade', index=True,
                                 default=lambda self: self.env['website'].get_current_website())
    ajustes_id = fields.Many2one('dcasa.reels.ajustes', 'Ajustes del sitio', compute='_compute_ajustes_id',
                                 store=True, readonly=False, ondelete='cascade', index=True)
    titulo = fields.Char(
        'Qué se ve en la portada', required=True,
        help='Una frase corta que cuente lo que muestra el video (p. ej. «Cómo poner el pañal Nateen talla RN»). La '
             'lee en voz alta el lector de pantalla de quien no ve la imagen.')
    url = fields.Char(
        'Enlace de Instagram', required=True,
        help='El enlace del reel o de la publicación: instagram.com/reel/… o instagram.com/p/… (el de «Copiar '
             'enlace» en Instagram). Se abre en una pestaña nueva.')
    portada = fields.Image(
        'Portada', required=True,
        help='La foto que se ve en la portada: vertical (9:16), JPG, PNG o WebP. Se guarda en WebP, sin los datos '
             'escondidos de la foto, y dentro de 1080 × 1920.')
    portada_chica = fields.Image('Portada para el teléfono', compute='_compute_portada_chica', store=True)
    active = fields.Boolean('Activo', default=True, help='Apagado: el reel se guarda, pero no sale en la portada.')
    en_portada = fields.Boolean(
        'Sale en la portada', compute='_compute_en_portada',
        help='Sale si está activo, tiene portada y está entre los 4 primeros (y la sección está encendida).')

    @api.depends('website_id')
    def _compute_ajustes_id(self):
        Ajustes = self.env['dcasa.reels.ajustes']
        for reel in self:
            sitio = reel.website_id
            if sitio and reel.ajustes_id.website_id != sitio:
                reel.ajustes_id = Ajustes._dcasa_del_sitio(sitio, crear=True)

    @api.depends('portada')
    def _compute_portada_chica(self):
        for reel in self:
            datos = reel.with_context(bin_size=False).portada
            if not datos:
                reel.portada_chica = False
                continue
            try:
                reel.portada_chica = _b64(portada_webp(_bytes(datos), LADO_CHICA))
            except ValueError:
                reel.portada_chica = False

    @api.depends('active', 'portada', 'url', 'sequence', 'ajustes_id.mostrar')
    def _compute_en_portada(self):
        visibles = {}
        for sitio in self.website_id:
            visibles[sitio.id] = set(sitio._dcasa_reels_ids())
        for reel in self:
            reel.en_portada = reel.id in visibles.get(reel.website_id.id, ())

    @api.constrains('titulo')
    def _check_titulo(self):
        for reel in self:
            if len((reel.titulo or '').strip()) > MAX_TITULO:
                raise ValidationError(self.env._(
                    '«Qué se ve en la portada» va en una frase corta: hasta %s letras.', MAX_TITULO))

    @api.constrains('ajustes_id', 'website_id')
    def _check_ajustes_del_sitio(self):
        for reel in self:
            if reel.ajustes_id and reel.ajustes_id.website_id != reel.website_id:
                raise ValidationError(self.env._('El reel tiene que ser del mismo sitio que sus ajustes.'))

    @api.model
    def _dcasa_limpiar_valores(self, vals):
        """El enlace limpio, el texto sin espacios de más y la portada en WebP; ``ValidationError`` si algo no sirve."""
        vals = dict(vals)
        if 'url' in vals:
            limpio = enlace_instagram(vals['url'])
            if not limpio:
                raise ValidationError(self.env._(
                    'El enlace tiene que ser de un reel o una publicación de Instagram, como '
                    'https://www.instagram.com/reel/ABC123/ o https://www.instagram.com/p/ABC123/.'))
            vals['url'] = limpio
        if isinstance(vals.get('titulo'), str):
            vals['titulo'] = ' '.join(vals['titulo'].split())
        if vals.get('portada'):
            try:
                vals['portada'] = _b64(portada_webp(_bytes(vals['portada'])))
            except ValueError as error:
                raise ValidationError(str(error)) from None
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        # Desde la lista de la pantalla llega ``ajustes_id`` (su padre) y no el sitio: el sitio es el de esos ajustes.
        if any(vals.get('ajustes_id') and not vals.get('website_id') for vals in vals_list):
            self.check_access('create')
        nuevos = []
        for original in vals_list:
            vals = self._dcasa_limpiar_valores(original)
            if vals.get('ajustes_id') and not vals.get('website_id'):
                vals['website_id'] = self.env['dcasa.reels.ajustes'].sudo().browse(vals['ajustes_id']).website_id.id
            nuevos.append(vals)
        return super().create(nuevos)

    def write(self, vals):
        if 'website_id' in vals and any(reel.website_id.id != vals['website_id'] for reel in self):
            raise ValidationError(self.env._('Un reel no se pasa a otro sitio: se crea otro en ese sitio.'))
        return super().write(self._dcasa_limpiar_valores(vals))

    def _can_return_content(self, field_name=None, access_token=None):
        """La foto de la portada se sirve a cualquiera (``/web/image``) solo mientras el reel sale en la portada."""
        if field_name in ('portada', 'portada_chica') and self.sudo().id in self.sudo().website_id._dcasa_reels_ids():
            return True
        return super()._can_return_content(field_name, access_token)


class Website(models.Model):
    _inherit = 'website'

    def _dcasa_reels_ids(self):
        """Los reels que salen en la portada de este sitio, en orden: con el interruptor encendido, activos y con
        portada, hasta ``MAX_REELS``. Vacío si la sección está apagada."""
        self.ensure_one()
        ajustes = self.env['dcasa.reels.ajustes']._dcasa_del_sitio(self)
        if not ajustes.mostrar:
            return ()
        reels = self.env['dcasa.reel'].sudo().with_context(bin_size=True).search(
            [('website_id', '=', self.id), ('active', '=', True)])
        return tuple(reels.filtered('portada')[:MAX_REELS].ids)

    def _dcasa_reels_firma(self):
        """Lo que define la sección (encendida o no, qué reels, en qué orden y cuándo cambió cada uno): va en la clave
        de la caché de la portada (``website_page.py``), así cualquier cambio se ve al momento."""
        self.ensure_one()
        reels = self.env['dcasa.reel'].sudo().browse(self._dcasa_reels_ids())
        return tuple((reel.id, str(reel.write_date)) for reel in reels)

    def _dcasa_reels_instagram(self):
        """El perfil de Instagram del sitio para «Ver más en Instagram» (solo si es un perfil de verdad), o ``''``."""
        self.ensure_one()
        return perfil_instagram(self.social_instagram)

    def _dcasa_reels(self):
        """Los reels para la plantilla, en orden: texto, enlace y la portada (la chica para el teléfono y la grande
        para pantallas con más píxeles). Vacío: la sección no sale. Se calcula una vez por petición."""
        self.ensure_one()
        memo = getattr(request, _MEMO, None) if request else None
        if memo is not None and self.id in memo:
            return memo[self.id]
        reels = []
        for reel in self.env['dcasa.reel'].sudo().browse(self._dcasa_reels_ids()):
            chica = self.image_url(reel, 'portada_chica' if reel.portada_chica else 'portada')
            grande = self.image_url(reel, 'portada')
            reels.append({
                'reel': reel,
                'titulo': reel.titulo,
                'url': reel.url,
                'src': chica,
                'srcset': f'{chica} {LADO_CHICA[0]}w, {grande} {LADO_PORTADA[0]}w',
            })
        if request:
            if memo is None:
                memo = {}
                setattr(request, _MEMO, memo)
            memo[self.id] = reels
        return reels
