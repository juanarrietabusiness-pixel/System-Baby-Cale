"""Avisos push y app instalable de «Mis entregas» (``/choferes/avisos``). Ver docs/CHOFERES.md › «Avisos en el celular».

* ``GET /choferes/avisos``: la pantalla donde el chofer instala la app y activa los avisos. Es la **única** pantalla de
  «Mis entregas» con script (``/choferes/avisos.js``, del mismo sitio: ``script-src 'self'``, sin script en la página);
  las demás siguen sin script. Pide sesión de chofer.
* ``POST /choferes/avisos/suscribir`` y ``/quitar``: registran o quitan el celular del chofer de la sesión (con su
  CSRF). El celular se liga a **la ficha del chofer**, no a un usuario de Odoo (``dcasa.chofer.push``).
* ``GET /choferes/sw.js``: el service worker, servido bajo ``/choferes`` para que su alcance sea ``/choferes``.
* ``GET /choferes/manifest.webmanifest``: lo que hace instalable la pantalla en Android y en iPhone (sin Play Store ni
  App Store). Los íconos son los de ``static/src/img`` (azul de la marca, plano).

Sin las claves VAPID en el entorno todo esto queda apagado: la pantalla lo dice y no registra nada; «Disponibles» sigue
refrescándose sola cada minuto.
"""
import json
import logging
import secrets

from odoo import http
from odoo.addons.dcasa_base.red import llave_ip
from odoo.addons.dcasa_envios.controllers.choferes import excede
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import file_open

from ..motor import reglas
from .main import RAIZ, _cuentas, _limite, chofer_en_sesion

_logger = logging.getLogger(__name__)

MAX_CUERPO = 4096
MAX_REGISTROS_POR_MINUTO = 20
CABECERAS = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'}
ICONOS = '/dcasa_choferes/static/src/img/'
# Lo que hace instalable la pantalla. ``scope`` sin barra final para que ``/choferes`` (la entrada) también quede
# dentro.
MANIFIESTO = {
    'id': RAIZ,
    'name': "Baby Caleb · Mis entregas",
    'short_name': 'Mis entregas',
    'description': 'Los pedidos que llevas, en tu celular.',
    'lang': 'es',
    'dir': 'ltr',
    'start_url': RAIZ,
    'scope': RAIZ,
    'display': 'standalone',
    'orientation': 'portrait',
    'theme_color': '#1B3246',
    'background_color': '#1B3246',
    'icons': [
        {'src': ICONOS + 'chofer-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
        {'src': ICONOS + 'chofer-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
        {'src': ICONOS + 'chofer-maskable-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
    ],
}


def _json(datos, status=200):
    return request.make_json_response(datos, status=status, headers=list(CABECERAS.items()))


def _archivo(nombre, tipo, **extra):
    """Un archivo de ``static/src`` servido desde una ruta de ``/choferes`` (que el borde nunca guarda en caché)."""
    with file_open(f'dcasa_choferes/static/src/{nombre}', 'rb') as archivo:
        contenido = archivo.read()
    cabeceras = dict({'Content-Type': tipo, 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'}, **extra)
    return request.make_response(contenido, headers=list(cabeceras.items()))


def _chofer_listo():
    """``(chofer, '')`` si hay sesión de chofer y ya eligió su PIN; si no, ``(None, 'sesion' | 'pin')``."""
    chofer = chofer_en_sesion()
    if not chofer:
        return None, 'sesion'
    if chofer.pin_temporal:
        return None, 'pin'
    return chofer, ''


class AvisosDelChofer(http.Controller):

    @http.route(RAIZ + '/avisos', type='http', auth='public', methods=['GET'])
    def avisos(self, **_parametros):
        chofer, problema = _chofer_listo()
        if not chofer:
            return request.redirect(RAIZ if problema == 'sesion' else RAIZ + '/pin', code=303)
        vapid = request.env['dcasa.chofer.push'].sudo()._vapid()
        nonce = secrets.token_urlsafe(16)
        html = request.env['ir.qweb']._render('dcasa_choferes.chofer_avisos', {
            'chofer': chofer, 'nonce': nonce, 'csrf_token': request.csrf_token(), 'refrescar': 0, 'aviso': None,
            'pestana': 'cuenta', 'cuentas': _cuentas(chofer), 'globo': reglas.globo,
            'clave': vapid.publica if vapid else '', 'celulares': chofer.sudo().avisos_celulares})
        # La misma política de las demás pantallas, más lo único que esta necesita: su script (del mismo sitio), su
        # service worker, su manifiesto y hablar con el servidor.
        csp = (f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'self'; connect-src 'self'; "
               "manifest-src 'self'; worker-src 'self'; img-src 'self' data:; font-src 'self'; "
               "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        return request.make_response(html, headers=list(dict(
            CABECERAS, **{'Content-Type': 'text/html; charset=utf-8', 'X-Robots-Tag': 'noindex, nofollow',
                          'Content-Security-Policy': csp,
                          'Permissions-Policy': 'geolocation=(), camera=(), microphone=()'}).items()))

    @http.route(RAIZ + '/avisos/suscribir', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO)
    def suscribir(self, endpoint='', p256dh='', auth='', **_parametros):
        chofer, problema = _chofer_listo()
        if not chofer:
            return _json({'ok': False, 'error': problema}, 401)
        if _limite() or excede('chofer-avisos:' + llave_ip(request.httprequest.remote_addr),
                               maximo=MAX_REGISTROS_POR_MINUTO):
            return _json({'ok': False, 'error': 'tope'}, 429)
        Dispositivo = request.env['dcasa.chofer.push'].sudo()
        if not Dispositivo._vapid():
            return _json({'ok': False, 'error': 'apagado'}, 503)
        try:
            Dispositivo._registrar(chofer, *(valor if isinstance(valor, str) else ''
                                             for valor in (endpoint, p256dh, auth)))
        except UserError:
            return _json({'ok': False, 'error': 'datos'}, 400)
        return _json({'ok': True})

    @http.route(RAIZ + '/avisos/quitar', type='http', auth='public', methods=['POST'], max_content_length=MAX_CUERPO)
    def quitar(self, endpoint='', **_parametros):
        chofer, problema = _chofer_listo()
        if not chofer:
            return _json({'ok': False, 'error': problema}, 401)
        if _limite():
            return _json({'ok': False, 'error': 'tope'}, 429)
        request.env['dcasa.chofer.push'].sudo()._quitar(chofer, endpoint if isinstance(endpoint, str) else '')
        return _json({'ok': True})

    @http.route(RAIZ + '/sw.js', type='http', auth='public', methods=['GET'])
    def service_worker(self, **_parametros):
        # Sin «Service-Worker-Allowed» el alcance máximo sería «/choferes/», que deja fuera a «/choferes» (la entrada).
        return _archivo('sw.js', 'text/javascript; charset=utf-8', **{'Service-Worker-Allowed': RAIZ})

    @http.route(RAIZ + '/avisos.js', type='http', auth='public', methods=['GET'])
    def script_de_avisos(self, **_parametros):
        return _archivo('avisos.js', 'text/javascript; charset=utf-8')

    @http.route(RAIZ + '/manifest.webmanifest', type='http', auth='public', methods=['GET'])
    def manifiesto(self, **_parametros):
        return request.make_response(json.dumps(MANIFIESTO, ensure_ascii=False), headers=[
            ('Content-Type', 'application/manifest+json; charset=utf-8'), ('Cache-Control', 'no-cache'),
            ('X-Content-Type-Options', 'nosniff')])
