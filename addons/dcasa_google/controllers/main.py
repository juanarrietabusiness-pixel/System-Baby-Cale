"""«Entrar con Google» a Mi cuenta (``/mi-cuenta/google``). La lógica y la seguridad viven en ``models/google.py`` y
``models/reglas.py``; aquí solo están las pantallas y la sesión del navegador.

Rutas:

* ``POST /mi-cuenta/google/entrar``: guarda ``state``, ``nonce`` y el verificador de PKCE en la sesión del servidor y
  manda a la persona a Google.
* ``GET  /mi-cuenta/google/vuelta``: Google devuelve a la persona aquí. Se cambia el ``code`` por sus datos en el
servidor.
  Si esa cuenta de Google ya está ligada, entra; si no, va a ``vincular``.
* ``GET  /mi-cuenta/google/vincular``: «Crear mi cuenta» (primero) o «¿Ya compraste antes?» (celular + código).
* ``POST /mi-cuenta/google/unir``: desde «Mis datos», unir una cuenta nueva y vacía con la ficha de su celular.
* ``POST /mi-cuenta/google/codigo`` y ``/confirmar``: el celular y el código de 6 números.
* ``POST /mi-cuenta/google/cambiar``: el paso explícito para cambiar el Google de una ficha que ya tenía otro.
* ``POST /mi-cuenta/google/crear``, ``/celular`` y ``/quitar``.

A dónde se vuelve después de entrar sale SOLO de la lista de rutas de la tienda de Mi cuenta: nunca de un
parámetro libre
(sin redirecciones abiertas). La dirección que se le manda a Google es la pública del sitio, no la cabecera ``Host``.
"""
import logging
import time

from odoo import http
from odoo.addons.auth_oauth.controllers.main import OAuthController, OAuthLogin
from odoo.addons.dcasa_mi_cuenta.controllers.main import DATOS, INICIO, _redirect_seguro
from odoo.addons.dcasa_socios.controllers.main import SESSION_AVISO, SESSION_SOCIO, socio_por_pin
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request

from ..models import reglas as R
from ..models.google import (
    TEXTO_CODIGO_DE_TIENDA,
    TEXTO_CODIGO_PEDIDO,
    TEXTO_ESPERA,
    TEXTO_NO_SIRVE,
    CorreoSinProbar,
    GoogleNoListo,
)
from ..models.google_api import ErrorDeGoogle

_logger = logging.getLogger(__name__)

RUTA = '/mi-cuenta/google'
TEXTO_NO_DISPONIBLE = 'Entrar con Google todavía no está disponible. Entra con tu celular y tu PIN.'
TEXTO_NO_SE_ENTRO = ('No pudimos entrar con tu cuenta de Google. Inténtalo otra vez, entra con tu celular y tu PIN, o '
                     'escríbenos por WhatsApp.')
TEXTO_CANCELO = 'No entraste con Google. Cuando quieras, vuelve a intentarlo.'
TEXTO_CELULAR_MALO = 'Ese número de celular no parece de Panamá. Son 8 números, como 6123-4567.'
TEXTO_LIGADA_POR_CORREO = ('¡Listo! Entraste con Google: tu correo ya estaba en tu cuenta de la tienda, así que la '
                           'ligamos. Aquí ves tus compras.')
TEXTO_LIGADA_OTRO_CORREO = ('¡Listo! Tu cuenta de Google quedó ligada a tu cuenta de la tienda. Entras con tu Google; '
                            'el '
                            'correo de tu ficha no cambia.')
TEXTO_CELULAR_DE_OTRA_CUENTA = ('Ese celular ya está en otra cuenta de la tienda. Si es tuyo, escríbenos por WhatsApp: '
                                'una vendedora une tu Google con esa cuenta y tus compras quedan juntas.')


def _ip():
    return request.httprequest.remote_addr or ''


def _agente():
    agente = request.httprequest.user_agent
    partes = [p for p in ((agente.browser or '').capitalize(), (agente.platform or '').capitalize()) if p]
    return ' en '.join(partes) or (agente.string or '')[:120]


class OAuthLoginDcasa(OAuthLogin):
    """La puerta de Odoo (``/web/login``, «Crear cuenta») no ofrece ningún proveedor: los clientes entran por Mi
    cuenta."""

    def list_providers(self):
        return []


class OAuthControllerDcasa(OAuthController):
    """Las rutas de OAuth de Odoo quedan cerradas: crean usuarios solas, no comparan el ``state`` con nada de la
    sesión y
    mandan a la persona a cualquier dirección que venga en él. En la tienda todo pasa por ``/mi-cuenta/google``."""

    @http.route()
    def signin(self, **kw):
        raise request.not_found()

    @http.route()
    def oea(self, **kw):
        raise request.not_found()


class MiCuentaGoogle(http.Controller):

    # ------------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------------

    @staticmethod
    def _google():
        return request.env['dcasa.google']

    @staticmethod
    def _avisar(texto, tipo='info'):
        request.session[SESSION_AVISO] = {'texto': texto, 'tipo': tipo}

    def _render(self, plantilla, valores=None):
        valores = dict(valores or {})
        valores.setdefault('aviso', request.session.pop(SESSION_AVISO, None))
        valores.setdefault('ficha', request.env['res.partner'])
        valores.setdefault('whatsapp', request.website._dcasa_whatsapp_url())
        respuesta = request.render(plantilla, valores)
        # Página de una persona (y de un paso de seguridad): ni el navegador ni el borde la guardan, y no se indexa.
        respuesta.headers['Cache-Control'] = 'no-store'
        respuesta.headers['X-Robots-Tag'] = 'noindex, nofollow'
        respuesta.headers['Referrer-Policy'] = 'no-referrer'
        return respuesta

    def _identidad(self):
        """Lo que Google dijo de quien está en esta sesión (y no venció), o ``None``."""
        identidad = request.session.get(R.SESSION_IDENTIDAD)
        if self._google()._identidad_vigente(identidad):
            return identidad
        request.session.pop(R.SESSION_IDENTIDAD, None)
        return None

    def _abrir_sesion(self, usuario, volver, aviso):
        """Abre la sesión de la tienda de ``usuario`` (ya comprobado con Google). Sin contraseña: con una llave al azar
        que solo vive en la base. Quita lo que quedó del paso por Google y la sesión de PIN de otra persona."""
        if not usuario._dcasa_google_apto():
            _logger.warning('Google: se negó abrir la sesión de un usuario que no es del portal.')
            return self._render('dcasa_google.google_error', {'error': TEXTO_NO_SE_ENTRO})
        credencial = usuario._dcasa_google_llave()
        for clave in (R.SESSION_IDENTIDAD, R.SESSION_CELULAR, R.SESSION_CAMBIO, R.SESSION_VIAJE, R.SESSION_UNIR,
                      SESSION_SOCIO):
            request.session.pop(clave, None)
        try:
            request.session.authenticate(request.env, credencial)
        except AccessDenied:
            _logger.warning('Google: la sesión no se pudo abrir (acceso denegado al autenticar).')
            return self._render('dcasa_google.google_error', {'error': TEXTO_NO_SE_ENTRO})
        self._avisar(aviso, 'success')
        return request.redirect(_redirect_seguro(volver))

    @staticmethod
    def _mover_de():
        """El usuario con sesión que está uniendo sus compras de antes (empezó en «Mis datos»), o ``None``."""
        usuario = request.env.user
        if usuario._is_public() or request.session.get(R.SESSION_UNIR) != usuario.id:
            return None
        return usuario

    # ------------------------------------------------------------------------
    # El viaje a Google
    # ------------------------------------------------------------------------

    @http.route(f'{RUTA}/entrar', type='http', auth='public', website=True, methods=['POST'], sitemap=False)
    def entrar(self, redirect='', **kwargs):
        try:
            url, viaje = self._google()._empezar(volver=_redirect_seguro(redirect))
        except GoogleNoListo:
            self._avisar(TEXTO_NO_DISPONIBLE, 'warning')
            return request.redirect(INICIO)
        request.session[R.SESSION_VIAJE] = viaje
        return request.redirect(url, local=False)

    @http.route(f'{RUTA}/vuelta', type='http', auth='public', website=True, sitemap=False)
    def vuelta(self, code='', state='', error='', **kwargs):
        # El viaje se GASTA siempre (salga bien o mal): un state sirve una sola vez.
        viaje = request.session.pop(R.SESSION_VIAJE, None)
        if error:
            return self._render('dcasa_google.google_error', {'error': TEXTO_CANCELO})
        try:
            identidad = self._google()._identidad_de_la_vuelta(code, state, viaje)
        except (R.IdentidadInvalida, ErrorDeGoogle, GoogleNoListo) as falla:
            _logger.warning('Google: no se aceptó el regreso (%s).', getattr(falla, 'motivo', None) or falla)
            return self._render('dcasa_google.google_error', {'error': TEXTO_NO_SE_ENTRO})
        usuario = self._google()._usuario_por_sub(identidad['sub'])
        if usuario:
            return self._abrir_sesion(usuario, viaje['volver'], '¡Listo! Entraste con tu cuenta de Google.')
        # Sin código cuando el correo que Google verificó es el de UNA ficha sin cuenta (el de siempre: Juan o la tienda
        # ya lo tenían). Si algo no cuadra, sigue el camino de siempre (celular y código).
        # Con su PIN puesto en esta sesión también vale aunque nadie haya comprobado el correo: probó las dos cosas.
        ficha = self._google()._ficha_del_correo_verificado(identidad, socio=socio_por_pin())
        if ficha:
            try:
                usuario = self._google()._ligar(ficha, identidad, 'google', _ip(), _agente())
            except UserError:
                _logger.warning('Google: no se pudo ligar por el correo verificado; sigue por «¿Ya compraste antes?».')
            else:
                return self._abrir_sesion(usuario, viaje['volver'], TEXTO_LIGADA_POR_CORREO)
        request.session[R.SESSION_IDENTIDAD] = dict(identidad, volver=_redirect_seguro(viaje['volver']))
        return request.redirect(f'{RUTA}/vincular')

    # ------------------------------------------------------------------------
    # Quién eres: ya soy cliente (celular + código) o soy nuevo
    # ------------------------------------------------------------------------

    @http.route(f'{RUTA}/vincular', type='http', auth='public', website=True, sitemap=False)
    def vincular(self, **kwargs):
        identidad = self._identidad()
        if not identidad:
            return request.redirect(INICIO)
        return self._render('dcasa_google.google_vincular', {
            'identidad': identidad, 'correos': self._google()._correos_activos()})

    @http.route(f'{RUTA}/codigo', type='http', auth='public', website=True, methods=['POST'], sitemap=False,
                captcha='google_codigo')
    def codigo(self, celular='', **kwargs):
        """Paso 1: el celular. La respuesta es SIEMPRE la misma: exista o no el celular, tenga o no correo, haya o no
        tope; solo cambia si de verdad salió un código."""
        identidad = self._identidad()
        if not identidad:
            return request.redirect(INICIO)
        correos = self._google()._correos_activos()
        normal = R.celular_del_programa(celular)
        if not normal:
            return self._render('dcasa_google.google_vincular', {
                'identidad': identidad, 'correos': correos, 'error': TEXTO_CELULAR_MALO})
        request.session[R.SESSION_CELULAR] = normal
        self._google()._pedir_codigo(normal, identidad, _ip())
        return self._render('dcasa_google.google_codigo', {'identidad': identidad, 'aviso': {
            'texto': TEXTO_CODIGO_PEDIDO if correos else TEXTO_CODIGO_DE_TIENDA, 'tipo': 'info'}})

    @http.route(f'{RUTA}/confirmar', type='http', auth='public', website=True, methods=['POST'], sitemap=False,
                captcha='google_confirmar')
    def confirmar(self, codigo='', **kwargs):
        """Paso 2: el código de 6 números. Con él, el Google queda ligado a la ficha de ese celular."""
        identidad = self._identidad()
        celular = request.session.get(R.SESSION_CELULAR)
        if not identidad or not celular:
            return request.redirect(INICIO)
        estado, dato, registro = self._google()._probar_codigo(celular, codigo, identidad, _ip())
        if estado == 'espera':
            return self._render('dcasa_google.google_codigo', {
                'identidad': identidad, 'error': TEXTO_ESPERA % R.cuanto_falta(dato)})
        if estado != 'ok':
            return self._render('dcasa_google.google_codigo', {'identidad': identidad, 'error': TEXTO_NO_SIRVE})
        ficha, actor = dato, registro.creado_por_id
        if registro.proposito == 'cambiar':
            # El paso explícito: el código acertó, pero NADA cambia hasta que la persona lo confirme aquí mismo.
            request.session[R.SESSION_CAMBIO] = {'ficha': ficha.id, 'canal': registro.canal, 'actor': actor.id or 0,
                                                 'sub': identidad['sub'], 'desde': int(time.time())}
            return self._render('dcasa_google.google_cambiar', {
                'identidad': identidad, 'nombre': ficha._dcasa_primer_nombre()})
        try:
            usuario = self._google()._ligar(ficha, identidad, registro.canal, _ip(), _agente(), actor=actor,
                                            mover_de=self._mover_de())
        except UserError as error:
            return self._render('dcasa_google.google_codigo', {'identidad': identidad, 'error': error.args[0]})
        # Mismo celular, otro correo: el correo de Google es con el que entra; el de la ficha se queda como está.
        igual = (ficha.sudo().email_normalized or '') == identidad['correo']
        return self._abrir_sesion(usuario, identidad.get('volver'),
                                  '¡Listo! Tu cuenta de Google quedó ligada a tu cuenta de la tienda.' if igual
                                  else TEXTO_LIGADA_OTRO_CORREO)

    @http.route(f'{RUTA}/cambiar', type='http', auth='public', website=True, methods=['POST'], sitemap=False)
    def cambiar(self, **kwargs):
        identidad = self._identidad()
        pase = request.session.pop(R.SESSION_CAMBIO, None)
        if not identidad or not isinstance(pase, dict) or not isinstance(pase.get('ficha'), int) \
                or not isinstance(pase.get('desde'), int) or pase.get('sub') != identidad['sub'] \
                or not 0 <= time.time() - pase['desde'] <= R.MINUTOS_PARA_CONFIRMAR_CAMBIO * 60:
            return request.redirect(INICIO)
        ficha = request.env['res.partner'].sudo().browse(pase['ficha']).exists()
        actor = request.env['res.users'].sudo().browse(pase.get('actor') or 0).exists()
        try:
            usuario = self._google()._ligar(ficha, identidad, pase.get('canal') or '', _ip(), _agente(), actor=actor,
                                            cambiar=True, mover_de=self._mover_de())
        except UserError as error:
            return self._render('dcasa_google.google_error', {'error': error.args[0]})
        return self._abrir_sesion(usuario, identidad.get('volver'),
                                  '¡Listo! Cambiamos la cuenta de Google de tu cuenta de la tienda.')

    @http.route(f'{RUTA}/crear', type='http', auth='public', website=True, methods=['POST'], sitemap=False,
                captcha='google_crear')
    def crear(self, aparte='', **kwargs):
        identidad = self._identidad()
        if not identidad:
            return request.redirect(INICIO)
        # Consentimiento al continuar (19 dic 2026): el botón «Crear mi cuenta» lleva debajo «Al continuar aceptas la
        # política de privacidad y los términos», con los enlaces. Ninguna regla del repositorio pide una casilla para
        # la cuenta de la tienda (los términos del programa Socios sí la piden, en /socios/registro, y no cambian).
        try:
            usuario = self._google()._crear_cuenta(identidad, _ip(), _agente(), aparte=aparte == '1')
        except UserError as error:
            return self._render('dcasa_google.google_vincular', {
                'identidad': identidad, 'correos': self._google()._correos_activos(), 'error': error.args[0],
                'aparte': isinstance(error, CorreoSinProbar)})
        return self._abrir_sesion(usuario, identidad.get('volver'),
                                  '¡Listo! Creamos tu cuenta con tu Google. Si quieres, hazte socio desde '
                                  '«Mis datos».')

    # ------------------------------------------------------------------------
    # Ya dentro: volverse socio y quitar el Google
    # ------------------------------------------------------------------------

    @http.route(f'{RUTA}/celular', type='http', auth='user', website=True, methods=['POST'], sitemap=False)
    def celular(self, celular='', **kwargs):
        """Quien entró con Google y no tiene celular lo escribe para volverse socio; el PIN y los términos los pide
        el paso
        de siempre (``/socios``)."""
        resultado = self._google()._celular_para_socio(request.env.user, celular, _ip())
        if resultado in ('ok', 'ya_tiene'):
            return request.redirect('/socios')
        if resultado == 'ya_esta' and self._google()._cuenta_que_se_puede_dejar(request.env.user):
            return self._unir(celular)   # su celular ya era de una ficha: se une con el código de esa ficha
        self._avisar({
            'ya_esta': TEXTO_CELULAR_DE_OTRA_CUENTA,
            'tope': 'Probaste muchas veces. Espera un rato o escríbenos por WhatsApp.',
        }.get(resultado, TEXTO_CELULAR_MALO), 'warning')
        return request.redirect(DATOS)

    @http.route(f'{RUTA}/unir', type='http', auth='user', website=True, methods=['POST'], sitemap=False,
                captcha='google_codigo')
    def unir(self, celular='', **kwargs):
        """«¿Ya compraste antes? Une tus compras» (Mis datos): quien creó su cuenta con Google escribe su
        celular y recibe el código de la ficha de ese celular, como en «vincular». Con el código, su Google pasa a esa
        ficha (``_ligar`` con ``mover_de``). Solo con una cuenta nueva y vacía: nunca se fusionan fichas."""
        return self._unir(celular)

    def _unir(self, celular):
        usuario = request.env.user
        identidad = self._google()._identidad_de_la_cuenta(usuario)
        if not identidad or not self._google()._cuenta_que_se_puede_dejar(usuario):
            self._avisar(TEXTO_CELULAR_DE_OTRA_CUENTA, 'warning')
            return request.redirect(DATOS)
        normal = R.celular_del_programa(celular)
        if not normal:
            self._avisar(TEXTO_CELULAR_MALO, 'warning')
            return request.redirect(DATOS)
        request.session[R.SESSION_IDENTIDAD] = dict(identidad, volver=INICIO)
        request.session[R.SESSION_CELULAR] = normal
        request.session[R.SESSION_UNIR] = usuario.id
        self._google()._pedir_codigo(normal, identidad, _ip())
        correos = self._google()._correos_activos()
        return self._render('dcasa_google.google_codigo', {'identidad': identidad, 'aviso': {
            'texto': TEXTO_CODIGO_PEDIDO if correos else TEXTO_CODIGO_DE_TIENDA, 'tipo': 'info'}})

    @http.route(f'{RUTA}/quitar', type='http', auth='user', website=True, methods=['POST'], sitemap=False)
    def quitar(self, **kwargs):
        usuario = request.env.user
        try:
            if not usuario._dcasa_google_apto():
                raise UserError('Esta cuenta no puede cambiar su Google desde aquí.')
            self._google()._quitar(usuario.partner_id.commercial_partner_id, _ip(), _agente(), solo_usuario=usuario)
        except UserError as error:
            self._avisar(error.args[0], 'warning')
        else:
            self._avisar('Listo: quitamos tu Google. Entra con tu celular y tu PIN, o vuelve a ligarlo cuando quieras.',
                         'success')
        return request.redirect(DATOS)
