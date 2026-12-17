"""Brian/MCP: la foto y el video de un producto desde un enlace (pedido del dueño de Baby Caleb, 2026-12-17).

El MCP no lleva archivos: se da un enlace https y Odoo lo baja con la descarga segura de los adjuntos de Juan
(``adjuntos.descargar``: solo direcciones públicas en los puertos 80/443, sin redirecciones, con tope de tamaño y de
tiempo, leído por trozos). Manda el contenido, no el nombre ni lo que diga el servidor: fotos JPEG, PNG o WebP de
hasta 10 MB (Odoo las achica a 1920 px), video MP4 de hasta 16 MB (el tope de WhatsApp para un video). Las dos
herramientas son de construcción: corren como quien pide (Gerencia de ventas y administradores) y Brian las audita como
las demás.

La foto va donde la pone la ficha del producto: la principal (``image_1920``) o una más de la galería
(``product.image``); con el código de una talla, a esa talla (``image_variant_1920`` o la galería de la talla), como
las fotos del catálogo (dcasa_catalogo/catalogo.py, ``poner_fotos``).

El video vive en ``product.template.dcasa_video`` (dcasa_catalogo): un adjunto (R2) que Odoo sirve solo si el producto
está publicado, y que Caleb manda con ``enviar_video_producto`` (el contrato, en ``herramientas_juan._j_ficha_corta``).
"""
import base64

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from . import adjuntos as A

GERENTE_VENTAS = ('sales_team.group_sale_manager',)
MB = 1024 * 1024
MAX_FOTO_BYTES = A.MAX_BYTES
MAX_VIDEO_BYTES = 16 * MB
MAX_URL = 2048
USOS_FOTO = ('principal', 'extra')
MIME_VIDEO = 'video/mp4'
# Marcas del encabezado «ftyp» que NO son un video MP4 aunque empiecen igual: el .mov del iPhone (QuickTime), el audio
# de iTunes y las fotos HEIC/AVIF. WhatsApp no los manda como video.
MARCAS_QUE_NO_SON_MP4 = {
    b'qt  ': 'un video .mov (QuickTime, el del iPhone)',
    b'M4A ': 'un audio', b'M4B ': 'un audio', b'M4P ': 'un audio',
    b'heic': 'una foto HEIC', b'heix': 'una foto HEIC', b'mif1': 'una foto HEIC', b'msf1': 'una foto HEIC',
    b'avif': 'una foto AVIF', b'avis': 'una foto AVIF',
}
PARAM_PRODUCTO = {'type': 'string', 'description': 'Nombre o código del producto, p. ej. «Pañales Nateen» o «NAT-M».'}


class BrianHerramientasMediosProducto(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _m_bajar(self, url, maximo, que):
        """Los bytes del enlace, o un ``BrianError`` que dice qué hacer. ``que``: «la foto», «el video»."""
        url = str(url or '').strip()
        if not url:
            raise BrianError(f'Dame el enlace https de {que}.')
        if len(url) > MAX_URL or not url.lower().startswith('https://'):
            raise BrianError(f'El enlace de {que} tiene que empezar con https:// (y no pasar de {MAX_URL} '
                             'letras).')
        if not A.url_permitida(url):
            raise BrianError(f'No puedo bajar {que} de ese enlace: tiene que ser una dirección pública de internet, '
                             'sin usuario ni puerto raro.')
        datos = A.descargar(url, max_bytes=maximo)
        if not datos:
            raise BrianError(f'No pude bajar {que} de ese enlace: no respondió, tardó demasiado, pasa de '
                             f'{maximo // MB} MB o lleva a otra página. Usa el enlace directo al archivo (el que se '
                             'abre solo con el archivo, sin una página de por medio).')
        return datos

    @api.model
    def _m_producto_o_talla(self, texto):
        """``(plantilla, variante)``: con el código exacto de UNA talla de un producto con varias, esa talla; si no, el
        producto entero y la variante vacía."""
        texto = str(texto or '').strip()
        variantes = self.env['product.product'].search(
            ['|', ('default_code', '=ilike', texto), ('barcode', '=ilike', texto)], limit=2) if texto else None
        if variantes and len(variantes) == 1 and variantes.product_tmpl_id.product_variant_count > 1:
            return variantes.product_tmpl_id, variantes
        return self._b_plantilla(texto), self.env['product.product']

    @api.model
    def _m_aviso_sin_publicar(self, plantilla):
        if plantilla.is_published:
            return {}
        return {'aviso': 'El producto sigue sin publicar en la web: la clienta y el asistente no lo ven hasta '
                         'publicarlo (publicar_producto_web).'}

    @herramienta(
        nombre='poner_foto_producto',
        descripcion='Pone la foto de un producto desde un enlace https (JPEG, PNG o WebP de hasta 10 MB): como la '
                    'principal o como una más de su galería. Con el código de una talla, va a esa talla.',
        parametros={
            'producto': {'type': 'string',
                         'description': 'Nombre o código del producto o de una talla, p. ej. «Pañales Nateen» o '
                                        '«NAT-M».'},
            'url': {'type': 'string', 'description': 'Enlace https directo a la foto, p. ej. «https://…/foto.jpg».'},
            'uso': {'type': 'string', 'enum': list(USOS_FOTO),
                    'description': '«principal» cambia la foto principal; «extra» la agrega a la galería. Por defecto '
                                   '«principal».'},
        },
        requeridos=['producto', 'url'],
        nivel='construccion', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['pon esta foto a Pañales Nateen: https://… → uso=principal',
                  'agrega esta foto a la galería de la talla NAT-M: https://… → producto=NAT-M, uso=extra'],
    )
    def _h_poner_foto_producto(self, producto, url, uso='principal'):
        uso = uso or 'principal'
        if uso not in USOS_FOTO:
            raise BrianError('«uso» es «principal» (cambia la foto principal) o «extra» (una más de la galería).')
        plantilla, variante = self._m_producto_o_talla(producto)
        (variante or plantilla).check_access('write')
        datos = self._m_bajar(url, MAX_FOTO_BYTES, 'la foto')
        formato = A.tipo_de_imagen(datos)
        if not formato:
            raise BrianError('Ese enlace no es una foto JPEG, PNG o WebP (miré el archivo, no el nombre). Si es una '
                             'página, abre la foto y copia el enlace de la imagen.')
        imagen = base64.b64encode(datos)
        destino = variante.display_name if variante else plantilla.display_name
        if uso == 'principal':
            if variante:
                variante.image_variant_1920 = imagen
            else:
                plantilla.image_1920 = imagen
        else:
            galeria = variante.product_variant_image_ids if variante else plantilla.product_template_image_ids
            self.env['product.image'].create({
                'name': destino[:100],
                **({'product_variant_id': variante.id} if variante else {'product_tmpl_id': plantilla.id}),
                'sequence': max(galeria.mapped('sequence') or [0]) + 1,
                'image_1920': imagen,
            })
        galeria = variante.product_variant_image_ids if variante else plantilla.product_template_image_ids
        return {
            'mensaje': (f'Foto principal de «{destino}» puesta.' if uso == 'principal'
                        else f'Foto agregada a la galería de «{destino}».'),
            'producto': plantilla.display_name,
            **({'talla': variante.default_code or variante.display_name} if variante else {}),
            'uso': uso, 'formato': formato.upper(), 'peso_kb': round(len(datos) / 1024),
            'fotos_en_galeria': len(galeria),
            'publicado_en_web': bool(plantilla.is_published),
            **self._m_aviso_sin_publicar(plantilla),
        }

    @api.model
    def _m_revisar_mp4(self, datos):
        if A.tipo_de_medio(datos, 'video') != MIME_VIDEO:
            raise BrianError('Ese enlace no es un video MP4 (miré el archivo, no el nombre). Conviértelo a MP4 o usa '
                             'el enlace directo al archivo.')
        marca = bytes(datos[8:12])
        if marca in MARCAS_QUE_NO_SON_MP4:
            raise BrianError(f'Ese archivo es {MARCAS_QUE_NO_SON_MP4[marca]}, no un video MP4: conviértelo a MP4 '
                             '(WhatsApp no lo manda así).')

    @herramienta(
        nombre='poner_video_producto',
        descripcion='Pone, cambia o quita (quitar=true) el video de un producto desde un enlace https a un MP4 de '
                    'hasta 16 MB. El asistente lo manda por el chat cuando una clienta pide verlo, si el producto está '
                    'publicado.',
        parametros={
            'producto': PARAM_PRODUCTO,
            'url': {'type': 'string',
                    'description': 'Enlace https directo al video MP4, p. ej. «https://…/video.mp4». No hace falta '
                                   'para quitarlo.'},
            'quitar': {'type': 'boolean', 'description': 'true quita el video que tiene. Por defecto false.'},
        },
        requeridos=['producto'],
        nivel='construccion', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['pon este video a Pañales Nateen: https://…/nateen.mp4',
                  'quita el video de Velvee → quitar=true'],
    )
    def _h_poner_video_producto(self, producto, url=None, quitar=False):
        plantilla = self._b_plantilla(producto)
        plantilla.check_access('write')
        tenia = plantilla._dcasa_video_adjunto()
        nombre = plantilla.display_name
        if quitar:
            if str(url or '').strip():
                raise BrianError('Dime una sola cosa: quitar el video o el enlace del video nuevo (para cambiarlo, '
                                 'basta el enlace).')
            if not tenia:
                return {'mensaje': f'«{nombre}» no tenía video: no cambié nada.', 'producto': nombre,
                        'tiene_video': False}
            plantilla.dcasa_video = False
            return {'mensaje': f'Quité el video de «{nombre}»: el asistente ya no lo manda.', 'producto': nombre,
                    'tiene_video': False}
        datos = self._m_bajar(url, MAX_VIDEO_BYTES, 'el video')
        self._m_revisar_mp4(datos)
        plantilla.dcasa_video = base64.b64encode(datos)
        # Odoo, sin libmagic, no reconoce el MP4 y lo guardaría como «application/octet-stream» (también al cambiarlo:
        # escribir el archivo vuelve a adivinar el tipo). Meta y el puente de WhatsApp necesitan el tipo correcto para
        # mandarlo como video.
        plantilla._dcasa_video_adjunto().write({'mimetype': MIME_VIDEO})
        peso = round(len(datos) / MB, 1)
        respuesta = {
            'mensaje': f'Video {"cambiado" if tenia else "puesto"} en «{nombre}» ({peso} MB).',
            'producto': nombre, 'tiene_video': True, 'peso_mb': peso,
            'publicado_en_web': bool(plantilla.is_published),
            **self._m_aviso_sin_publicar(plantilla),
        }
        if plantilla.is_published:
            respuesta['como_lo_manda'] = ('El asistente lo manda por el chat cuando una clienta pide ver el producto '
                                          'en video o de verdad.')
            respuesta['enlace'] = plantilla._dcasa_video_url(self._j_base_url())
        return respuesta
