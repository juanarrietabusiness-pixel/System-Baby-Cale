"""Brian y los reels de Instagram de la portada (``website_dcasa/models/reels.py``) — 2026-12-17, «Todo lleva MCP».

Lo mismo que «Sitio web › Configuración › Reels de la portada», por el chat, Telegram y el MCP. Gerencia o
administradores, como la pantalla; todo corre con los permisos de quien pregunta (sin ``sudo`` para escribir).

* ``ver_reels`` (lectura): si la sección está encendida y sale, los reels en su orden (texto, enlace, si salen), los
  quitados, dónde se ve en la página y dónde se cambia.
* ``cambiar_reels`` (construcción): encender o apagar la sección (``mostrar``) y cambiar el orden (``orden``).
* ``poner_reel`` (construcción): sin ``reel`` agrega uno nuevo al final; con ``reel`` le cambia el enlace, la portada,
  el texto o si sale (``activo``).
* ``quitar_reel`` (construcción): **archiva** el reel (sale de la portada y se vuelve a poner con ``poner_reel`` y
  ``activo``); borrarlo del todo, con su foto, se hace en la pantalla. Todo se deshace con otra llamada.
* Son cuatro y no una porque cada herramienta lleva como mucho cinco parámetros simples (el contrato de Brian para
  los modelos pequeños, ``dcasa_brian/tests/test_herramientas.py``).
* **La portada llega como enlace https a una imagen** (JPG, PNG o WebP): por el MCP solo viaja texto. Se baja con el
  mismo descargador de los adjuntos de Juan (``dcasa_conversaciones/models/adjuntos.py``: solo direcciones públicas,
  puertos 80/443, sin redirecciones, con tope de tamaño y de tiempo); se revisa por su contenido que sea una imagen y
  el modelo la deja en WebP, sin metadatos y dentro de 1080 × 1920. Por eso viven aquí y no en ``dcasa_brian``: ese
  módulo no puede depender de ``dcasa_conversaciones`` (es al revés), y este ya depende de los dos.
"""
import base64
from urllib.parse import urlsplit

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_conversaciones.models import adjuntos
from odoo.addons.website_dcasa.models import reels as R
from odoo.exceptions import AccessError, ValidationError

GERENCIA_O_ADMIN = (('dcasa_base.group_gerencia', 'base.group_system'),)
DONDE = 'Sitio web › Configuración › Reels de la portada'
EN_LA_PAGINA = 'en la portada de la tienda, debajo de «Lo más buscado» y antes de «Lo que dicen nuestras mamás.»'
QUE_CAMBIA = {'url': 'el enlace', 'titulo': 'el texto', 'active': 'si sale', 'portada': 'la portada'}
NO_CAMBIE = ' No cambié nada.'
COMO_LEERLO = (
    f'Salen como mucho {R.MAX_REELS}, en el orden de «reels», y solo con «mostrar» encendido. Cada portada abre su '
    'enlace de Instagram en una pestaña nueva; la página no carga nada de Instagram. «texto» es lo que lee el lector '
    'de pantalla a quien no ve la foto. «quitados» están archivados: no salen, y se vuelven a poner con '
    'poner_reel (reel=…, activo=true). Un cambio se ve en la página al momento.'
)


class BrianHerramientasReels(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------ lo común

    @api.model
    def _reels_sitio(self):
        return self.env['website'].get_current_website()

    @api.model
    def _reels_ajustes(self, sitio, crear=False):
        """Los ajustes del sitio con los permisos de quien pregunta (se crean apagados si faltan y se pide)."""
        Ajustes = self.env['dcasa.reels.ajustes']
        ajustes = Ajustes.search([('website_id', '=', sitio.id)], limit=1)
        if not ajustes and crear:
            ajustes = Ajustes.create({'website_id': sitio.id, 'mostrar': False})
        return ajustes

    @api.model
    def _reels_lista(self, sitio):
        """Todos los reels del sitio (también los quitados), en el orden de la portada."""
        return self.env['dcasa.reel'].with_context(active_test=False).search([('website_id', '=', sitio.id)])

    @api.model
    def _reels_estado(self, mensaje=None):
        """Lo que contestan las dos: la sección, los reels en orden y dónde se ven y se cambian."""
        sitio = self._reels_sitio()
        ajustes = self._reels_ajustes(sitio)
        visibles = list(sitio._dcasa_reels_ids())
        todos = self._reels_lista(sitio)
        activos = todos.filtered('active')
        if visibles:
            seccion = f'sale en la portada con {len(visibles)} reel{"" if len(visibles) == 1 else "s"}'
        elif ajustes.mostrar:
            seccion = 'encendida, pero no sale: no hay ningún reel activo con portada'
        else:
            seccion = 'apagada: no sale en la portada'
        datos = {
            'mostrar': bool(ajustes.mostrar),
            'la_seccion': seccion,
            'reels': [{
                'id': reel.id,
                'orden': posicion,
                'texto': reel.titulo,
                'enlace': reel.url,
                'sale_en_la_portada': reel.id in visibles,
            } for posicion, reel in enumerate(activos, start=1)],
            'quitados': [{'id': reel.id, 'texto': reel.titulo, 'enlace': reel.url} for reel in todos - activos],
            'maximo_en_la_portada': R.MAX_REELS,
            'donde_se_ve': EN_LA_PAGINA,
            'donde_se_cambia': DONDE,
            'como_leerlo': COMO_LEERLO,
        }
        if len(activos) > R.MAX_REELS:
            datos['ojo'] = (f'Hay {len(activos)} activos y salen solo los {R.MAX_REELS} primeros: quita uno o '
                            'cambia el orden.')
        if mensaje:
            datos['mensaje'] = mensaje
        return datos

    @api.model
    def _reels_enlace(self, url_instagram):
        enlace = R.enlace_instagram(url_instagram)
        if not enlace:
            raise BrianError('«url_instagram» tiene que ser el enlace de un reel o una publicación de Instagram, como '
                             'https://www.instagram.com/reel/ABC123/ o https://www.instagram.com/p/ABC123/ (el de '
                             '«Copiar enlace» en Instagram).' + NO_CAMBIE)
        return enlace

    @api.model
    def _reels_texto(self, texto):
        texto = ' '.join((texto or '').split())
        if not texto:
            raise BrianError('Falta «texto»: una frase corta que cuente lo que se ve en el video (la lee el lector de '
                             'pantalla).' + NO_CAMBIE)
        if len(texto) > R.MAX_TITULO:
            raise BrianError(f'«texto» va en una frase corta: hasta {R.MAX_TITULO} letras.' + NO_CAMBIE)
        return texto

    @api.model
    def _reels_portada(self, url_portada):
        """La portada bajada de un enlace https público, en base64; ``BrianError`` si no se pudo o no es una imagen."""
        url = (url_portada or '').strip()
        try:
            partes = urlsplit(url)
        except ValueError:
            partes = None
        if not partes or partes.scheme != 'https' or not partes.hostname:
            raise BrianError('«url_portada» tiene que ser un enlace https a una imagen JPG, PNG o WebP (por ejemplo, '
                             'https://…/portada.jpg).' + NO_CAMBIE)
        datos = adjuntos.descargar(url, max_bytes=R.MAX_BYTES_PORTADA)
        if not datos:
            raise BrianError(
                'No pude bajar la imagen de «url_portada»: el enlace tiene que ser público, llevar directo a la imagen '
                f'(sin redirecciones) y pesar hasta {R.MAX_BYTES_PORTADA // (1024 * 1024)} MB. También se puede subir '
                f'en {DONDE}.' + NO_CAMBIE)
        if R.tipo_de_imagen(datos) is None:
            raise BrianError('Lo que hay en «url_portada» no es una imagen JPG, PNG o WebP (se mira el contenido, no '
                             'el nombre).' + NO_CAMBIE)
        return base64.b64encode(datos)

    @api.model
    def _reels_reel(self, sitio, reel):
        if not reel:
            raise BrianError('Falta «reel»: el número (id) del reel, como sale en ver_reels.' + NO_CAMBIE)
        encontrado = self._reels_lista(sitio).filtered(lambda r: r.id == reel)
        if not encontrado:
            raise BrianError(f'No hay un reel con el número {reel} en este sitio: mira los números con ver_reels.'
                             + NO_CAMBIE)
        return encontrado

    @api.model
    def _reels_orden(self, sitio, orden):
        """Los números de ``orden`` («3, 1, 2») en ese orden; los activos que no se nombran van después, como
        estaban."""
        try:
            numeros = [int(parte) for parte in str(orden or '').replace(';', ',').split(',') if parte.strip()]
        except ValueError:
            numeros = None
        if not numeros:
            raise BrianError('«orden» son los números de los reels separados por comas, en el orden en que quieres '
                             'que salgan (por ejemplo «12, 9, 15»).' + NO_CAMBIE)
        if len(set(numeros)) != len(numeros):
            raise BrianError('En «orden» hay un número repetido.' + NO_CAMBIE)
        activos = self._reels_lista(sitio).filtered('active')
        sobran = [n for n in numeros if n not in activos.ids]
        if sobran:
            raise BrianError(f'Estos números no son reels activos de este sitio: {", ".join(map(str, sobran))}. Mira '
                             'los números con ver_reels.' + NO_CAMBIE)
        return activos.browse(numeros) | activos

    # ------------------------------------------------------------------ las herramientas

    @api.model
    @herramienta(
        nombre='ver_reels',
        descripcion='Los reels de Instagram de la portada de la tienda: si la sección está encendida y sale, cada reel '
                    'en su orden (número, texto, enlace, si sale) y dónde se ven y se cambian. Solo lectura.',
        nivel='lectura', categoria='general', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿qué reels salen en la página?', '¿están encendidos los reels de la portada?',
                  '¿en qué orden salen los videos de Instagram en la web?'],
    )
    def _h_ver_reels(self):
        try:
            return self._reels_estado()
        except AccessError as error:
            raise BrianError(str(error)) from None

    @api.model
    @herramienta(
        nombre='cambiar_reels',
        descripcion='Enciende o apaga la sección de reels de Instagram de la portada y cambia su orden. Agregar o '
                    'cambiar un reel: poner_reel; quitarlo: quitar_reel.',
        parametros={
            'mostrar': {'type': 'boolean', 'description': 'true enciende la sección en la portada; false la apaga.'},
            'orden': {'type': 'string',
                      'description': 'Los números de los reels separados por comas, en el orden en que salen, p. ej. '
                                     '«12, 9, 15» (los que no nombres van después).'},
        },
        nivel='construccion', categoria='general', grupos=GERENCIA_O_ADMIN,
        ejemplos=['enciende los reels de la portada → mostrar=true',
                  'apaga los videos de Instagram de la web → mostrar=false',
                  'pon primero el reel 15 → orden=«15, 12, 9»'],
    )
    def _h_cambiar_reels(self, mostrar=None, orden=None):
        if mostrar is not None and not isinstance(mostrar, bool):
            raise BrianError('«mostrar» es true (encender) o false (apagar).' + NO_CAMBIE)
        orden = str(orden).strip() if orden is not None else ''
        if mostrar is None and not orden:
            raise BrianError('Dime qué cambio: mostrar=true o false para encender o apagar la sección, u «orden» con '
                             'los números de los reels. Para agregar o cambiar un reel es poner_reel; para quitarlo, '
                             'quitar_reel.' + NO_CAMBIE)
        return self._reels_con_permiso(self._reels_cambiar, mostrar, orden)

    @api.model
    @herramienta(
        nombre='poner_reel',
        descripcion='Agrega un reel de Instagram a la portada de la tienda (sin «reel») o cambia uno que ya está '
                    '(con «reel»): enlace, portada, texto o si sale. La portada va como enlace https a una imagen.',
        parametros={
            'reel': {'type': 'integer',
                     'description': 'Número (id) del reel que cambia, como sale en ver_reels. Sin él, agrega uno '
                                    'nuevo al final.'},
            'url_instagram': {'type': 'string',
                              'description': 'Enlace del reel o la publicación: instagram.com/reel/… o '
                                             'instagram.com/p/….'},
            'url_portada': {'type': 'string',
                            'description': 'Enlace https a la foto de la portada (vertical 9:16, JPG, PNG o WebP, '
                                           'hasta 8 MB).'},
            'texto': {'type': 'string',
                      'description': f'Lo que se ve en el video, en una frase (hasta {R.MAX_TITULO} letras): lo lee el '
                                     'lector de pantalla.'},
            'activo': {'type': 'boolean',
                       'description': 'Con «reel»: true vuelve a poner un reel quitado; false lo quita.'},
        },
        nivel='construccion', categoria='general', grupos=GERENCIA_O_ADMIN,
        ejemplos=['agrega este reel con esta foto → url_instagram=…, url_portada=…, texto=…',
                  'cambia la foto del reel 12 → reel=12, url_portada=…',
                  'vuelve a poner el reel 9 → reel=9, activo=true'],
    )
    def _h_poner_reel(self, reel=None, url_instagram=None, url_portada=None, texto=None, activo=None):
        if activo is not None and not isinstance(activo, bool):
            raise BrianError('«activo» es true o false.' + NO_CAMBIE)
        datos = {'url_instagram': url_instagram, 'url_portada': url_portada, 'texto': texto, 'activo': activo}
        if reel:
            return self._reels_con_permiso(self._reels_reemplazar, reel, **datos)
        if activo is False:
            raise BrianError('Un reel nuevo sale activo: «activo» es para uno que ya está (con «reel»).' + NO_CAMBIE)
        datos.pop('activo')
        return self._reels_con_permiso(self._reels_agregar, **datos)

    @api.model
    @herramienta(
        nombre='quitar_reel',
        descripcion='Quita un reel de Instagram de la portada de la tienda: queda archivado y se vuelve a poner con '
                    'poner_reel (reel=…, activo=true).',
        parametros={'reel': {'type': 'integer', 'description': 'Número (id) del reel, como sale en ver_reels.'}},
        nivel='construccion', categoria='general', grupos=GERENCIA_O_ADMIN,
        ejemplos=['quita el reel 12 de la página → reel=12', 'saca ese video de la portada → reel=…'],
    )
    def _h_quitar_reel(self, reel=None):
        return self._reels_con_permiso(self._reels_quitar, reel)

    # ------------------------------------------------------------------ lo que hacen

    @api.model
    def _reels_con_permiso(self, hacer, *args, **kwargs):
        """Corre un cambio con los permisos de quien pregunta y contesta con el estado; los errores del modelo vuelven
        como texto para el chat, diciendo que no cambió nada."""
        try:
            self.env['dcasa.reel'].check_access('write')
            return hacer(self._reels_sitio(), *args, **kwargs)
        except AccessError as error:
            raise BrianError(str(error)) from None
        except ValidationError as error:
            raise BrianError(str(error) + NO_CAMBIE) from None

    @api.model
    def _reels_cambiar(self, sitio, mostrar, orden):
        hecho = [self._reels_ordenar(sitio, orden)] if orden else []
        if mostrar is not None:
            ajustes = self._reels_ajustes(sitio, crear=True)
            if ajustes.mostrar == mostrar:
                hecho.append(f'La sección ya estaba {"encendida" if mostrar else "apagada"}.')
            else:
                ajustes.mostrar = mostrar
                hecho.append('Encendí los reels en la portada.' if mostrar else
                             'Apagué los reels: la sección ya no sale en la portada.')
        estado = self._reels_estado(' '.join(hecho))
        if mostrar and not sitio._dcasa_reels_ids():
            estado['ojo_no_sale'] = 'La sección está encendida, pero no sale hasta que haya un reel activo con portada.'
        return estado

    @api.model
    def _reels_agregar(self, sitio, url_instagram=None, url_portada=None, texto=None):
        enlace = self._reels_enlace(url_instagram)
        titulo = self._reels_texto(texto)
        portada = self._reels_portada(url_portada)
        ajustes = self._reels_ajustes(sitio, crear=True)
        ultimo = max(self._reels_lista(sitio).mapped('sequence') or [0])
        nuevo = self.env['dcasa.reel'].create({'ajustes_id': ajustes.id, 'website_id': sitio.id,
                                               'sequence': ultimo + 10, 'titulo': titulo, 'url': enlace,
                                               'portada': portada})
        mensaje = f'Agregué el reel {nuevo.id} («{nuevo.titulo}») al final de la lista.'
        if not ajustes.mostrar:
            mensaje += ' La sección está apagada: para que salga, cambiar_reels con mostrar=true.'
        return self._reels_estado(mensaje)

    @api.model
    def _reels_reemplazar(self, sitio, reel, url_instagram=None, url_portada=None, texto=None, activo=None):
        actual = self._reels_reel(sitio, reel)
        valores = {}
        if url_instagram:
            valores['url'] = self._reels_enlace(url_instagram)
        if texto is not None:
            valores['titulo'] = self._reels_texto(texto)
        if activo is not None:
            valores['active'] = activo
        if url_portada:
            valores['portada'] = self._reels_portada(url_portada)
        if not valores:
            raise BrianError('Para cambiar el reel dime qué cambia: url_instagram, url_portada, texto o activo.'
                             + NO_CAMBIE)
        actual.write(valores)
        return self._reels_estado(f'Cambié el reel {actual.id}: {", ".join(QUE_CAMBIA[c] for c in valores)}.')

    @api.model
    def _reels_quitar(self, sitio, reel):
        actual = self._reels_reel(sitio, reel)
        if not actual.active:
            return self._reels_estado(f'El reel {actual.id} ya estaba quitado: no cambié nada.')
        actual.active = False
        return self._reels_estado(f'Quité el reel {actual.id} («{actual.titulo}») de la portada. Queda archivado: se '
                                  'vuelve a poner con poner_reel (reel=…, activo=true).')

    @api.model
    def _reels_ordenar(self, sitio, orden):
        nuevos = self._reels_orden(sitio, orden)
        for posicion, actual in enumerate(nuevos, start=1):
            if actual.sequence != posicion * 10:
                actual.sequence = posicion * 10
        return 'Listo el orden: ' + ', '.join(str(reel.id) for reel in nuevos) + '.'
