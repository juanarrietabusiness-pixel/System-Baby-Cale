"""Las reglas de los avisos push de «Mis entregas», en Python puro y sin base de datos (docs/CHOFERES.md › «Avisos en
el celular»).

* **Las claves VAPID** (la identidad con la que Baby Caleb le habla a los servicios de aviso de Google, Apple y Mozilla)
  **nunca van en el repositorio ni en la base**: se leen de las variables de entorno ``DCASA_VAPID_PUBLIC``,
  ``DCASA_VAPID_PRIVATE`` y ``DCASA_VAPID_SUBJECT`` (:func:`leer_vapid`). Si falta alguna o no se corresponden, la
  función queda apagada: la lista del chofer sigue refrescándose sola cada minuto.
* **Qué dispositivo se acepta** (:func:`suscripcion_invalida`): el servidor va a hacer un POST a la dirección que el
  teléfono entregó, así que solo se aceptan las de los servicios de aviso conocidos (https, puerto 443, sin usuario): un
  chofer no puede apuntar al servidor hacia una dirección interna.
* **Qué dice el aviso** (:func:`aviso_de_oferta`): solo «Hay un pedido nuevo en <zona>» y qué hacer. Nunca nombre,
  dirección, teléfono, número de venta ni dinero: el aviso se ve en la pantalla bloqueada.
"""
import base64
import binascii
import re
from collections import namedtuple
from urllib.parse import urlsplit

VAR_PUBLICA = 'DCASA_VAPID_PUBLIC'
VAR_PRIVADA = 'DCASA_VAPID_PRIVATE'
VAR_SUJETO = 'DCASA_VAPID_SUBJECT'

# Los servicios de aviso de los navegadores: Chrome, Edge, Brave y Samsung (Google), Firefox, Safari y iPhone (Apple) y
# el Edge de Windows. El resto no se acepta: el servidor no le hace un POST a cualquier dirección que mande un celular.
HOSTS_EXACTOS = frozenset({'fcm.googleapis.com', 'updates.push.services.mozilla.com', 'web.push.apple.com'})
SUFIJOS_DE_HOST = ('.push.services.mozilla.com', '.push.apple.com', '.notify.windows.com')

MAX_ENDPOINT = 1000
MAX_DISPOSITIVOS_POR_CHOFER = 5      # un celular y su tablet, con holgura; el más viejo se cae al pasar de aquí
MAX_FALLOS = 3                       # rechazos seguidos (400, 401, 403) antes de olvidar un dispositivo
TTL_SEGUNDOS = 600                   # un «pedido nuevo» que no llegó en 10 minutos ya no vale: la lista lo muestra
MAX_ZONA = 80
TITULO = "Baby Caleb · Pedido nuevo"
RUTA_AL_TOCAR = '/choferes'
LARGO_AUTH = 16
LARGO_P256DH = 65

Vapid = namedtuple('Vapid', 'publica privada sujeto')
_BASE64_URL = re.compile(r'[A-Za-z0-9_-]+={0,2}')
_ASCII_SEGURO = re.compile(r'[\x21-\x7e]+')        # sin espacios, saltos de línea, control ni acentos


# --- Claves VAPID -----------------------------------------------------------------------------------------------------

def base64url_a_bytes(texto):
    """Los bytes de un texto en base64 «seguro para URL» (con o sin relleno), o ``None`` si no lo es."""
    if not isinstance(texto, str) or not _BASE64_URL.fullmatch(texto.strip()):
        return None
    limpio = texto.strip().rstrip('=')
    try:
        return base64.urlsafe_b64decode(limpio + '=' * (-len(limpio) % 4))
    except (binascii.Error, ValueError):
        return None


def bytes_a_base64url(datos):
    return base64.urlsafe_b64encode(datos).decode('ascii').rstrip('=')


def generar_claves():
    """Un par de claves VAPID nuevo: ``(privada, publica)`` en base64 seguro para URL (el formato de las variables)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    privada = ec.generate_private_key(ec.SECP256R1())
    secreto = privada.private_numbers().private_value.to_bytes(32, 'big')
    publica = privada.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return bytes_a_base64url(secreto), bytes_a_base64url(publica)


def _publica_de(privada_bytes):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    clave = ec.derive_private_key(int.from_bytes(privada_bytes, 'big'), ec.SECP256R1())
    return clave.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def sujeto_valido(sujeto):
    """El «sub» de VAPID: ``mailto:alguien@dominio`` o una dirección https (Apple rechaza cualquier otra cosa)."""
    if not isinstance(sujeto, str) or not 8 <= len(sujeto) <= 200 or not _ASCII_SEGURO.fullmatch(sujeto):
        return False
    if sujeto.startswith('mailto:'):
        usuario, _, dominio = sujeto[len('mailto:'):].partition('@')
        return bool(usuario and '.' in dominio and '@' not in dominio)
    partes = urlsplit(sujeto)
    return partes.scheme == 'https' and bool(partes.hostname)


def leer_vapid(entorno):
    """``(Vapid, '')`` si las tres variables están y las dos claves son un par; si no, ``(None, motivo)`` con
    ``motivo`` en ``faltan`` (nada configurado: apagado, lo normal), ``incompleto`` (algunas sí y otras no),
    ``sujeto`` o ``claves`` (no se corresponden o no son claves VAPID). ``entorno``: ``os.environ`` o un diccionario."""
    publica = (entorno.get(VAR_PUBLICA) or '').strip()
    privada = (entorno.get(VAR_PRIVADA) or '').strip()
    sujeto = (entorno.get(VAR_SUJETO) or '').strip()
    if not (publica or privada or sujeto):
        return None, 'faltan'
    if not (publica and privada and sujeto):
        return None, 'incompleto'
    if not sujeto_valido(sujeto):
        return None, 'sujeto'
    privada_bytes, publica_bytes = base64url_a_bytes(privada), base64url_a_bytes(publica)
    if not privada_bytes or len(privada_bytes) != 32 or not publica_bytes or len(publica_bytes) != LARGO_P256DH:
        return None, 'claves'
    try:
        if _publica_de(privada_bytes) != publica_bytes:
            return None, 'claves'
    except ValueError:
        return None, 'claves'
    return Vapid(bytes_a_base64url(publica_bytes), bytes_a_base64url(privada_bytes), sujeto), ''


# --- El dispositivo que se registra -----------------------------------------------------------------------------------

def endpoint_valido(endpoint):
    """¿Es la dirección de un servicio de aviso conocido? https, puerto 443, sin usuario ni fragmento y solo ASCII."""
    if not isinstance(endpoint, str) or not 12 <= len(endpoint) <= MAX_ENDPOINT:
        return False
    if not _ASCII_SEGURO.fullmatch(endpoint):
        return False
    if '\\' in endpoint:
        return False
    try:
        partes = urlsplit(endpoint)
        puerto = partes.port
    except ValueError:
        return False
    if partes.scheme != 'https' or partes.username is not None or partes.password is not None or partes.fragment:
        return False
    if puerto not in (None, 443):
        return False
    host = partes.hostname or ''
    if not host:
        return False
    return host in HOSTS_EXACTOS or host.endswith(SUFIJOS_DE_HOST)


def suscripcion_invalida(endpoint, p256dh, auth):
    """``None`` si la suscripción del celular sirve; si no, el motivo corto (``endpoint``, ``p256dh`` o ``auth``).
    ``p256dh`` es el punto de la curva P-256 del navegador (65 bytes) y ``auth`` su secreto de 16 bytes."""
    if not endpoint_valido(endpoint):
        return 'endpoint'
    llave = base64url_a_bytes(p256dh)
    if not llave or len(llave) != LARGO_P256DH or llave[0] != 4:
        return 'p256dh'
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), llave)
    except ValueError:
        return 'p256dh'
    secreto = base64url_a_bytes(auth)
    if not secreto or len(secreto) != LARGO_AUTH:
        return 'auth'
    return None


def normalizar_llave(texto):
    """La misma llave en su forma de siempre (sin relleno), para guardarla y compararla."""
    datos = base64url_a_bytes(texto)
    return bytes_a_base64url(datos) if datos else ''


# --- Lo que dice el aviso y qué se hace con la respuesta --------------------------------------------------------------

def aviso_de_oferta(zona, tag=''):
    """El aviso de una oferta nueva. Solo la zona (la misma que el chofer ya ve antes de tomar el pedido) y qué hacer:
    jamás nombre, dirección, teléfono, número de venta ni dinero. Al tocarlo se abre ``/choferes``."""
    zona = ' '.join((zona or '').split())[:MAX_ZONA]
    donde = f' en {zona}' if zona else ''
    return {'titulo': TITULO, 'cuerpo': f'Hay un pedido nuevo{donde}. Ábrelo y tómalo si puedes llevarlo.',
            'url': RUTA_AL_TOCAR, 'tag': tag}


def clasificar_respuesta(estado_http):
    """Qué hacer con lo que contestó el servicio de aviso: ``ok``, ``caducada`` (404 o 410: el celular ya no existe,
    se olvida), ``rechazada`` (400, 401 o 403: ese dispositivo no sirve con nuestras claves; tras varios seguidos se
    olvida) o ``reintentable`` (todo lo demás: 429, 5xx…; no se castiga al dispositivo)."""
    if 200 <= estado_http < 300:
        return 'ok'
    if estado_http in (404, 410):
        return 'caducada'
    if estado_http in (400, 401, 403):
        return 'rechazada'
    return 'reintentable'
