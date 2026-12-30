"""Lo PURO de «Entrar con Google» (sin base de datos ni red): los plazos, los topes, el código de un solo uso y la
revisión de lo que Google dice de la persona.

Seguridad (no negociable; ver docs/MI_CUENTA_GOOGLE.md):

* El viaje a Google va por el flujo de CÓDIGO con PKCE (el ``code`` se cambia por los datos en el servidor, con
el secreto
  del cliente), con ``state`` y ``nonce`` guardados en la sesión del servidor. El flujo implícito de Odoo (el token
  viaja en la dirección) no comprueba a qué aplicación se le dio el token y deja pasar cualquier dirección de regreso.
* Solo se acepta a quien Google dice que tiene el correo VERIFICADO (``email_verified``), y el ``aud`` tiene que ser el
  ID de cliente de la tienda.
* El código para ligar la cuenta son 6 números al azar (``secrets``), vive 10 minutos, sirve una vez y deja de servir al
  quinto error. En la base solo queda su sello (HMAC), nunca el código.
"""
import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from .acceso import celular_escrito

# Las direcciones de Google, fijas en el código: así una dirección mal puesta en un ajuste no manda la llave de
# la tienda a otro sitio.
URL_AUTORIZAR = 'https://accounts.google.com/o/oauth2/v2/auth'
URL_TOKEN = 'https://oauth2.googleapis.com/token'
URL_USERINFO = 'https://openidconnect.googleapis.com/v1/userinfo'
EMISORES = frozenset({'https://accounts.google.com', 'accounts.google.com'})
ALCANCE = 'openid email profile'
RUTA_VUELTA = '/mi-cuenta/google/vuelta'
SEGUNDOS_DE_HOLGURA = 300   # reloj del servidor vs. reloj de Google

# El viaje a Google y de vuelta.
MINUTOS_DEL_VIAJE = 10
# Lo que vale lo que ya comprobó Google mientras la persona escribe su celular y su código.
MINUTOS_DE_LA_IDENTIDAD = 30

# El código de un solo uso (por correo, o el que da el equipo).
LARGO_CODIGO = 6
MINUTOS_CODIGO = 10
INTENTOS_POR_CODIGO = 5
# Un código nuevo para la misma ficha no sale antes de esto (que nadie use el botón para matar el código de otro ni para
# llenarle el buzón).
SEGUNDOS_ENTRE_CODIGOS = 60
# Topes por hora para PEDIR códigos: por celular, por conexión y por cuenta de Google.
CODIGOS_POR_HORA_CELULAR = 3
CODIGOS_POR_HORA_CONEXION = 8
CODIGOS_POR_HORA_GOOGLE = 5
# Y en todo el sitio: que nadie gaste con esto el cupo de correos de las facturas (como ``ENLACES_PIN_POR_HORA``
# del PIN). Solo cuentan los códigos que de verdad salen, no los pedidos de celulares que no existen.
CODIGOS_POR_HORA_SITIO = 40
# Espera creciente por errores al escribir el código, contados en 24 horas: (errores, minutos de espera).
ESCALONES_DE_ESPERA = ((5, 15), (10, 60), (15, 360), (20, 1440))
HORAS_DE_MEMORIA = 24
# Cuánto vale el paso «confirma el cambio de Google» después de acertar el código.
MINUTOS_PARA_CONFIRMAR_CAMBIO = 5

# Lo que se guarda en la sesión del servidor.
SESSION_VIAJE = 'dcasa_google_viaje'        # state, nonce, verificador y a dónde volver
SESSION_IDENTIDAD = 'dcasa_google_identidad'  # lo que Google dijo (sub, correo, nombre) mientras se liga
SESSION_CELULAR = 'dcasa_google_celular'    # el celular que la persona escribió en el paso 1
SESSION_UNIR = 'dcasa_google_unir'          # el usuario con sesión que une sus compras de antes (su id)
SESSION_CAMBIO = 'dcasa_google_cambio'      # el pase para confirmar el cambio de Google

PROPOSITOS = [('ligar', 'Ligar'), ('cambiar', 'Cambiar')]
CANALES = [('correo', 'Correo'), ('mostrador', 'Lo dio el equipo'), ('whatsapp', 'WhatsApp')]
ACCIONES = [('crear', 'Cuenta creada con Google'), ('ligar', 'Google ligado'), ('cambiar', 'Google cambiado'),
            ('quitar', 'Google quitado')]


class IdentidadInvalida(Exception):
    """Lo que Google contestó no sirve para entrar. ``motivo`` es para el registro del servidor, nunca para la
    página."""

    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


# ---------------------------------------------------------------------------
# El viaje a Google (state, nonce, PKCE)
# ---------------------------------------------------------------------------

def nuevo_secreto():
    """Un valor al azar para ``state``, ``nonce`` o el verificador de PKCE: 32 bytes."""
    return secrets.token_urlsafe(32)


def desafio_pkce(verificador):
    """El ``code_challenge`` (S256) del verificador."""
    digest = hashlib.sha256(verificador.encode('ascii')).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def nuevo_viaje(ahora_s, volver='/mi-cuenta'):
    """Lo que se guarda en la sesión antes de mandar a la persona a Google. ``ahora_s``: segundos (``time.time()``)."""
    return {'state': nuevo_secreto(), 'nonce': nuevo_secreto(), 'verificador': nuevo_secreto(),
            'desde': int(ahora_s), 'volver': volver}


def viaje_vigente(viaje, ahora_s):
    """¿El viaje guardado tiene su forma y no venció?"""
    if not isinstance(viaje, dict):
        return False
    if not all(isinstance(viaje.get(clave), str) and viaje[clave] for clave in ('state', 'nonce', 'verificador')):
        return False
    desde = viaje.get('desde')
    return isinstance(desde, int) and 0 <= ahora_s - desde <= MINUTOS_DEL_VIAJE * 60


def url_de_google(client_id, redirect_uri, viaje):
    """La dirección de Google a la que se manda a la persona. Siempre pide elegir la cuenta (``select_account``)."""
    parametros = {
        'response_type': 'code', 'client_id': client_id, 'redirect_uri': redirect_uri, 'scope': ALCANCE,
        'state': viaje['state'], 'nonce': viaje['nonce'], 'code_challenge': desafio_pkce(viaje['verificador']),
        'code_challenge_method': 'S256', 'prompt': 'select_account', 'access_type': 'online',
    }
    return f'{URL_AUTORIZAR}?{urlencode(parametros)}'


# ---------------------------------------------------------------------------
# Lo que Google contestó
# ---------------------------------------------------------------------------

def reclamos_del_id_token(id_token):
    """Los datos (claims) de un ``id_token`` de Google, SIN revisar la firma: el ``id_token`` llegó directo del servidor
    de Google por HTTPS, como respuesta a nuestra petición con el secreto del cliente (OpenID Connect, 3.1.3.7: en ese
    caso la firma no hace falta; la dirección es fija en este archivo). Lanza ``IdentidadInvalida``."""
    if not isinstance(id_token, str) or id_token.count('.') != 2 or len(id_token) > 8192:
        raise IdentidadInvalida('id_token con mala forma')
    cuerpo = id_token.split('.')[1]
    try:
        datos = json.loads(base64.urlsafe_b64decode(cuerpo + '=' * (-len(cuerpo) % 4)).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise IdentidadInvalida('id_token que no se lee') from None
    if not isinstance(datos, dict):
        raise IdentidadInvalida('id_token que no es un objeto')
    return datos


def _texto(valor, largo):
    return valor.strip()[:largo] if isinstance(valor, str) else ''


def validar_identidad(reclamos, client_id, nonce, ahora_s):
    """Revisa lo que Google dijo y devuelve ``{'sub', 'correo', 'nombre'}``. Lanza ``IdentidadInvalida`` si algo no
    cuadra: emisor, a qué aplicación se le dio (``aud``), vencimiento, ``nonce``, quién es (``sub``) y, sobre todo, que
    Google diga que el correo está VERIFICADO (``email_verified`` es ``true``, no «true» ni 1)."""
    if reclamos.get('iss') not in EMISORES:
        raise IdentidadInvalida('emisor que no es Google')
    aud = reclamos.get('aud')
    audiencias = [aud] if isinstance(aud, str) else (aud if isinstance(aud, list) else [])
    if not client_id or client_id not in audiencias:
        raise IdentidadInvalida('el id_token es de otra aplicación (aud)')
    if len(audiencias) > 1 and reclamos.get('azp') != client_id:
        raise IdentidadInvalida('azp distinto')
    expira = reclamos.get('exp')
    if isinstance(expira, bool) or not isinstance(expira, (int, float)) or expira + SEGUNDOS_DE_HOLGURA < ahora_s:
        raise IdentidadInvalida('id_token vencido')
    emitido = reclamos.get('iat')
    if isinstance(emitido, bool) or not isinstance(emitido, (int, float)) or emitido - SEGUNDOS_DE_HOLGURA > ahora_s:
        raise IdentidadInvalida('id_token emitido en el futuro')
    esperado = nonce.encode() if isinstance(nonce, str) else b''
    recibido = reclamos.get('nonce')
    if not esperado or not isinstance(recibido, str) or not secrets.compare_digest(recibido.encode(), esperado):
        raise IdentidadInvalida('nonce que no es el del viaje')
    sub = _texto(reclamos.get('sub'), 255)
    if not sub:
        raise IdentidadInvalida('sin sub')
    if reclamos.get('email_verified') is not True:
        raise IdentidadInvalida('el correo de Google no está verificado')
    correo = correo_normal(reclamos.get('email'))
    if not correo:
        raise IdentidadInvalida('sin correo')
    return {'sub': sub, 'correo': correo, 'nombre': _texto(reclamos.get('name'), 120)}


def correo_normal(valor):
    """El correo en minúsculas si tiene forma de correo (una sola arroba, sin espacios ni saltos), o ``''``."""
    correo = _texto(valor, 254).lower()
    return correo if re.fullmatch(r"[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+", correo) else ''


def coinciden_las_dos_respuestas(identidad, userinfo):
    """El ``id_token`` y la respuesta de ``userinfo`` (otra llamada a Google, con el ``access_token``) dicen lo mismo de
    quién es (``sub``) y de su correo, y las dos dicen que el correo está verificado."""
    if not isinstance(userinfo, dict) or userinfo.get('email_verified') is not True:
        return False
    sub = userinfo.get('sub')
    correo = correo_normal(userinfo.get('email'))
    return isinstance(sub, str) and bool(sub) and sub == identidad['sub'] and correo == identidad['correo']


# ---------------------------------------------------------------------------
# El código de un solo uso
# ---------------------------------------------------------------------------

def nuevo_codigo():
    """Seis números al azar (``secrets``), con ceros a la izquierda si hacen falta."""
    return f'{secrets.randbelow(10 ** LARGO_CODIGO):0{LARGO_CODIGO}d}'


def codigo_escrito(valor):
    """Lo que escribió la persona («123 456», «123-456») como seis números, o ``''`` si no lo son."""
    texto = re.sub(r'[\s-]', '', valor) if isinstance(valor, str) else ''
    return texto if len(texto) == LARGO_CODIGO and texto.isascii() and texto.isdigit() else ''


def codigo_fmt(codigo):
    """'482915' → '482 915': en dos grupos se dicta sin equivocarse."""
    medio = LARGO_CODIGO // 2
    return f'{codigo[:medio]} {codigo[medio:]}' if codigo and len(codigo) == LARGO_CODIGO else (codigo or '')


def minutos_de_espera(errores):
    """Cuántos minutos de espera tocan tras ``errores`` códigos equivocados en 24 horas (0 = ninguno)."""
    espera = 0
    for umbral, minutos in ESCALONES_DE_ESPERA:
        if errores >= umbral:
            espera = minutos
    return espera


def cuanto_falta(segundos):
    """«unos minutos», «15 minutos», «2 horas»: para decirle a la persona cuánto esperar sin ser exactos."""
    minutos = max(1, -(-int(segundos) // 60))
    if minutos < 60:
        return 'un minuto' if minutos == 1 else f'{minutos} minutos'
    horas = -(-minutos // 60)
    return 'una hora' if horas == 1 else f'{horas} horas'


def celular_del_programa(valor):
    """El celular escrito como lo teclea la persona, en sus 8 números de Panamá, o ``''``."""
    return celular_escrito(valor)


def dentro_de(minutos):
    return timedelta(minutes=minutos)
