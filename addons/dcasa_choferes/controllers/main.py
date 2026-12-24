"""«Mis entregas»: la pantalla móvil de los choferes (``/choferes``, sin usuario de Odoo). Ver docs/CHOFERES.md.

* ``GET /choferes``: entrar con el celular y el PIN. ``POST /choferes/entrar``: lo comprueba (con el mismo texto y el
  mismo tiempo para «no existe», «PIN malo» y «cuenta bloqueada»: no es un buscador de quién es chofer). ``POST
  /choferes/salir``. ``GET|POST /choferes/pin``: elegir el PIN (obligatorio con uno temporal).
* **Cinco pestañas** (una barra fija abajo; rediseño del 23 dic 2026): ``GET /choferes/disponibles`` (los pedidos
  listos: zona, km y qué lleva, sin dinero; en lista o por zona y en el orden que escoja el chofer), ``/choferes/mias``
  (los que lleva), ``/choferes/ruta``, ``/choferes/historial`` (lo que cerró, por día) y ``/choferes/cuenta`` (avisos,
  PIN, salir). ``GET /choferes/entregas`` es la dirección de siempre: lleva a «Mías» si lleva algo y, si no, a
  «Disponibles».
* ``GET /choferes/entrega/<código>``: un pedido (disponible: el detalle con «Tomar»; tomado por él: la dirección, el
  teléfono y las rutas, y los tres botones de «cómo salió»). ``POST …/tomar``, ``POST …/en-camino``, ``POST …/marcar``
  y ``POST …/dejar`` (devolverlo a «disponible», con un motivo corto). ``GET …/fachada``: la foto de la casa, solo de
  un pedido que él lleva.
* **Viajes por lote**: ``POST /choferes/tomar-varios`` toma juntos los pedidos marcados (cada uno con su propio
estado y su
  propio libro) y ``GET /choferes/ruta`` muestra lo que lleva en el orden sugerido de paradas (``motor/ruta.py``),
  con los
  enlaces de Waze y Google Maps que ya trae cada pedido tomado. El tope de pedidos a la vez (Ajustes de los
  choferes; 0 =
  sin tope) lo exige ``dcasa.chofer.entrega._exigir_cupo``.
* **La sesión** guarda el chofer y la «huella» de su PIN (``dcasa_chofer``): si Gerencia cambia el PIN o lo suspende, la
  sesión deja de valer en la siguiente petición. Las sesiones viven en la base (``dcasa_sesiones``).
* **Solo lo permitido**: cada página sale de ``dcasa.chofer.entrega._vista_*``, que recorta a la lista blanca de
  ``motor/reglas.py``. El código del pedido es al azar; uno que no existe y uno ajeno dan la MISMA respuesta (404).
  Todo se lee con ``sudo()`` DESPUÉS de saber quién es el chofer: el chofer no tiene permisos de Odoo.
* Formularios con CSRF; sin ``<script>``; ``Cache-Control: no-store``, ``noindex``, ``Referrer-Policy:
no-referrer`` y una CSP con nonce. Topes por IP (la red /64 en IPv6): 10 intentos de entrada por minuto, 120
peticiones por minuto. La foto pasa por ``casa.procesar_foto`` (sin EXIF), de a dos a la vez, y se guarda en el libro
de la entrega.
"""
import logging
import secrets
import threading
from datetime import datetime, time, timedelta
from urllib.parse import quote

import pytz

from odoo import fields, http
from odoo.addons.dcasa_base import DCASA_TZ
from odoo.addons.dcasa_base.red import llave_ip
from odoo.addons.dcasa_envios.controllers.choferes import excede
from odoo.addons.dcasa_socios.models import reglas as R
from odoo.addons.dcasa_ubicacion.motor import casa
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..models.entrega import EntregaNoDisponible, TopeDePedidos
from ..motor import reglas

_logger = logging.getLogger(__name__)

RAIZ = '/choferes'
SESSION_CHOFER = 'dcasa_chofer'
SESSION_AVISO = 'dcasa_chofer_aviso'
MAX_POR_MINUTO = 120
MAX_ENTRAR_POR_MINUTO = 10
ESPERA_S = 60
MAX_CUERPO = 4096                                         # un formulario sin foto
MAX_CUERPO_FOTO = casa.MAX_FOTO_BYTES + 256 * 1024      # la foto más lo demás del formulario
MAX_CUERPO_LOTE = 16 * 1024                               # «Tomar los marcados»: hasta 100 casillas con su número
MAX_DISPONIBLES = 100
MAX_CERRADAS = 100                                        # las filas del historial, las más nuevas primero
REFRESCO_S = 60                                           # «Disponibles» se pide sola cada minuto
_FOTOS_A_LA_VEZ = threading.BoundedSemaphore(2)
NO_COINCIDEN = ('Ese celular y ese PIN no coinciden. Después de varios intentos fallidos hay que esperar un rato para '
                'volver a probar. Si olvidaste tu PIN, pídele uno nuevo a Baby Caleb.')
YA_NO_ESTA = 'Ya la tomó otro chofer o ya no hace falta. Mira la lista: puede haber más pedidos.'
CUENTA_INACTIVA = 'Tu cuenta no está activa. Habla con Baby Caleb.'
PIN_TEMPORAL = 'Elige un PIN nuevo: el que te dieron era temporal.'
NO_ESTA_LISTO = 'Esto todavía no está listo. Habla con Baby Caleb.'
SIN_MARCAR = 'Marca al menos un pedido para tomarlo. Si quieres uno solo, ábrelo con «Ver detalle».'
VOLVISTE = ' Volviste a «Disponible».'
CABECERAS = {
    'Cache-Control': 'no-store',
    'X-Robots-Tag': 'noindex, nofollow',
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
}


def _cabeceras(**extra):
    return list(dict(CABECERAS, **extra).items())


def chofer_en_sesion():
    """El chofer de la sesión (con ``sudo``) o vacío: la ficha tiene que seguir activa, no suspendida, y su PIN no
    haber cambiado desde que entró."""
    Chofer = request.env['dcasa.chofer'].sudo()
    datos = request.session.get(SESSION_CHOFER)
    identificador = datos.get('id') if isinstance(datos, dict) else None
    chofer = Chofer.browse(identificador).exists() if isinstance(identificador, int) \
        and not isinstance(identificador, bool) else Chofer
    if not chofer or not chofer._puede_entrar() or chofer._huella() != datos.get('huella'):
        request.session.pop(SESSION_CHOFER, None)
        return Chofer
    return chofer


def _aviso(texto, tipo='info'):
    request.session[SESSION_AVISO] = {'texto': texto, 'tipo': tipo}


def _ahora_local():
    """Ahora, en la hora de Panamá."""
    return datetime.now(pytz.timezone(DCASA_TZ))


def _a_local(momento):
    """Un instante de la base (UTC, sin zona) en la hora de Panamá; ``None`` si no hay."""
    return pytz.utc.localize(momento).astimezone(pytz.timezone(DCASA_TZ)) if momento else None


def _inicio_del_dia(dia):
    """La medianoche de Panamá con que empieza ese día."""
    return pytz.timezone(DCASA_TZ).localize(datetime.combine(dia, time.min))


def _a_utc(momento):
    """Un instante con zona, como lo guarda la base (UTC, sin zona)."""
    return momento.astimezone(pytz.utc).replace(tzinfo=None)


def _cuentas(chofer, disp=None, mias=None):
    """Los numeritos de la barra de pestañas: cuántos pedidos hay disponibles y cuántos lleva el chofer. Quien ya
    tiene uno de los dos lo pasa (no se cuenta dos veces)."""
    Entrega = request.env['dcasa.chofer.entrega'].sudo()
    if disp is None:
        disp = Entrega.search_count([('estado', '=', 'disponible')], limit=MAX_DISPONIBLES)
    return {'disp': disp, 'mias': Entrega._lleva_ahora(chofer) if mias is None else mias}


def _pagina(plantilla, valores=None, status=200, refrescar=False):
    """Una página con su CSP (el nonce es de esta respuesta) y sin guardarse en ningún lado. Con ``pestana`` lleva la
    barra de pestañas de abajo, con sus numeritos (``cuentas``; si no llegan, se cuentan aquí)."""
    nonce = secrets.token_urlsafe(16)
    valores = dict(valores or {}, nonce=nonce, csrf_token=request.csrf_token(),
                   refrescar=REFRESCO_S if refrescar else 0)
    valores.setdefault('aviso', request.session.pop(SESSION_AVISO, None))
    valores.setdefault('chofer', None)
    valores.setdefault('pestana', '')
    if valores['chofer'] and valores['pestana'] and 'cuentas' not in valores:
        valores['cuentas'] = _cuentas(valores['chofer'])
    valores.setdefault('cuentas', {})
    valores['globo'] = reglas.globo
    html = request.env['ir.qweb']._render(plantilla, valores)
    csp = (f"default-src 'none'; style-src 'nonce-{nonce}'; img-src 'self' data:; font-src 'self'; "
           "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
    return request.make_response(html, status=status, headers=_cabeceras(**{
        'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': csp,
        'Permissions-Policy': 'geolocation=(), camera=(), microphone=()'}))


def _a(ruta):
    return request.redirect(ruta, code=303)


def _limite():
    return excede('chofer:' + llave_ip(request.httprequest.remote_addr), maximo=MAX_POR_MINUTO)


def _tope(chofer=None):
    # Sin contar nada en la base: quien pasó el tope de peticiones no debe costar consultas. Las pestañas salen sin
    # numeritos.
    respuesta = _pagina('dcasa_choferes.chofer_tope', {
        'chofer': chofer or None, 'pestana': 'tope' if chofer else '', 'cuentas': {}}, status=429)
    respuesta.headers['Retry-After'] = str(ESPERA_S)
    return respuesta


def _cuantos_lleva(chofer):
    """Cuántos pedidos tiene tomados el chofer ahora."""
    return request.env['dcasa.chofer.entrega']._lleva_ahora(chofer)


def _no_hay(chofer):
    """Lo mismo para un pedido que no existe y uno que es de otro: nadie descubre números."""
    return _pagina('dcasa_choferes.chofer_no_hay', {'chofer': chofer, 'pestana': 'no'}, status=404)


class MisEntregas(http.Controller):

    # ------------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------------

    def _iniciar_sesion(self, chofer):
        request.session[SESSION_CHOFER] = {'id': chofer.id, 'huella': chofer._huella()}
        if hasattr(request.session, 'should_rotate'):
            request.session.should_rotate = True

    def _con_sesion(self):
        """``(chofer, None)`` si hay sesión válida y no falta elegir el PIN; si no, ``(None, respuesta)`` (a entrar, o
        a elegir el PIN)."""
        chofer = chofer_en_sesion()
        if not chofer:
            return None, _a(RAIZ)
        if chofer.pin_temporal:
            _aviso(PIN_TEMPORAL)
            return None, _a(RAIZ + '/pin')
        chofer._marcar_visto()       # «última vez que abrió la aplicación» (a lo más una vez por minuto)
        return chofer, None

    def _pedido(self, codigo, chofer, *, mio=False):
        """El pedido de ese código si el chofer puede verlo: uno disponible (la vista previa) o uno que es suyo.
        ``mio``: solo los suyos. Si no, vacío (da el mismo 404 que uno inexistente)."""
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        if not isinstance(codigo, str) or not 8 <= len(codigo) <= 40:
            return Entrega
        entrega = Entrega.search([('codigo', '=', codigo)], limit=1)
        if not entrega:
            return Entrega
        if entrega.chofer_id == chofer:
            return entrega
        return entrega if (not mio and entrega.estado == 'disponible') else Entrega

    # ------------------------------------------------------------------------
    # Entrar y salir
    # ------------------------------------------------------------------------

    @http.route(RAIZ, type='http', auth='public', methods=['GET'])
    def inicio(self, **_parametros):
        if chofer_en_sesion():
            return _a(RAIZ + '/entregas')
        return _pagina('dcasa_choferes.chofer_entrar')

    @http.route(RAIZ + '/entrar', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO)
    def entrar(self, celular='', pin='', **_parametros):
        if excede('chofer-entrar:' + llave_ip(request.httprequest.remote_addr), maximo=MAX_ENTRAR_POR_MINUTO):
            return _tope()
        Chofer = request.env['dcasa.chofer'].sudo()
        chofer = Chofer._por_celular(celular)
        # Nunca se distingue «ese celular no existe» de «ese PIN está mal», «no tiene PIN» o «está bloqueado»: sería un
        # buscador de quién es chofer de Baby Caleb. Mismo texto y, con el PIN de mentira, el mismo tiempo.
        if not chofer or not chofer.pin_hash or chofer._bloqueado():
            Chofer._pin_de_mentira()
            return _pagina('dcasa_choferes.chofer_entrar', {'error': NO_COINCIDEN, 'celular': celular[:20]})
        try:
            correcto = chofer._pin_correcto(pin if isinstance(pin, str) else '')
        except R.FaltaConfigurar:
            return _pagina('dcasa_choferes.chofer_entrar', {'error': NO_ESTA_LISTO})
        if not correcto:
            chofer._registrar_fallo()
            return _pagina('dcasa_choferes.chofer_entrar', {'error': NO_COINCIDEN, 'celular': celular[:20]})
        if not chofer._puede_entrar():
            return _pagina('dcasa_choferes.chofer_entrar', {'error': CUENTA_INACTIVA})
        chofer._desbloquear()
        self._iniciar_sesion(chofer)
        if chofer.pin_temporal:
            _aviso(PIN_TEMPORAL)
            return _a(RAIZ + '/pin')
        return _a(RAIZ + '/entregas')

    @http.route(RAIZ + '/salir', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO)
    def salir(self, **_parametros):
        request.session.pop(SESSION_CHOFER, None)
        return _a(RAIZ)

    # ------------------------------------------------------------------------
    # Elegir el PIN
    # ------------------------------------------------------------------------

    @http.route(RAIZ + '/pin', type='http', auth='public', methods=['GET', 'POST'],
                max_content_length=MAX_CUERPO)
    def pin(self, pin_actual='', pin='', pin2='', **_parametros):
        chofer = chofer_en_sesion()
        if not chofer:
            return _a(RAIZ)
        if _limite():
            return _tope(chofer)
        # Con el PIN temporal no hay pestañas: primero elige el suyo.
        datos = {'chofer': chofer, 'temporal': chofer.pin_temporal,
                 'pestana': '' if chofer.pin_temporal else 'cuenta'}
        if request.httprequest.method != 'POST':
            return _pagina('dcasa_choferes.chofer_pin', datos)
        pin, pin2 = (pin or '').strip(), (pin2 or '').strip()
        if not chofer.pin_temporal:
            if chofer._bloqueado() or not chofer._pin_correcto(pin_actual or ''):
                if not chofer._bloqueado():
                    chofer._registrar_fallo()
                return _pagina('dcasa_choferes.chofer_pin', dict(datos, error='Tu PIN de ahora no coincide.'))
        problema = R.problema_del_pin(pin, chofer.celular or '')
        if problema:
            return _pagina('dcasa_choferes.chofer_pin', dict(datos, error=R.EXPLICACION_PIN[problema]))
        if pin != pin2:
            return _pagina('dcasa_choferes.chofer_pin',
                           dict(datos, error='Los dos PIN no coinciden. Escríbelo otra vez.'))
        try:
            chofer._guardar_pin(pin)
        except R.FaltaConfigurar:
            return _pagina('dcasa_choferes.chofer_pin', dict(datos, error=NO_ESTA_LISTO))
        chofer._rastro('El chofer eligió su PIN.')
        self._iniciar_sesion(chofer)      # la huella cambió con el PIN nuevo: la sesión de ahora sigue valiendo
        _aviso('Listo: tu PIN quedó guardado.', 'ok')
        return _a(RAIZ + '/entregas')

    # ------------------------------------------------------------------------
    # Las pestañas: Disponibles, Mías, Ruta, Historial y Cuenta
    # ------------------------------------------------------------------------

    @http.route(RAIZ + '/entregas', type='http', auth='public', methods=['GET'])
    def lista(self, **_parametros):
        """La dirección de siempre (la de los avisos, la app instalada y los favoritos): lleva a «Mías» si el chofer
        lleva algo y, si no, a «Disponibles»."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        return _a(RAIZ + ('/mias' if _cuantos_lleva(chofer) else '/disponibles'))

    @http.route(RAIZ + '/disponibles', type='http', auth='public', methods=['GET'])
    def disponibles(self, vista=None, orden=None, marcar=None, **_parametros):
        """Los pedidos listos para tomar (zona, km y qué lleva, sin dinero), en lista o por zona y en el orden que
        escoja el chofer (``?vista=`` y ``?orden=``; lo que escoge queda en su ficha). ``?marcar=<zona>`` deja marcados
        los de esa zona («Marcar los N»): solo marca casillas, no toma nada."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        Entrega._sincronizar_si_hace_falta()
        vista, eleccion = chofer._preferencias(vista, orden)
        # «tienda» es el ajuste «Orden de la lista» de Gerencia (el de entrada); lo demás lo escogió el chofer. La
        # llave usa solo la zona, los km y la llegada que ya ve.
        de_gerencia = request.env['dcasa.chofer.ajustes']._orden_lista_vigente() \
            if eleccion == reglas.ORDEN_DE_LA_TIENDA else None
        llave = reglas.orden_para_el_motorizado(eleccion, de_gerencia)
        entregas = sorted(Entrega.search([('estado', '=', 'disponible')], order='id', limit=MAX_DISPONIBLES),
                          key=lambda e: e._clave_de_orden(llave))
        pedidos = [e._vista_disponible() for e in entregas if e.chofer_id != chofer]
        lleva = _cuantos_lleva(chofer)
        cupo = self._cupo(lleva)
        elegir = not cupo['lleno'] and len(pedidos) > 1
        grupos = reglas.agrupar_por_zona(pedidos) if vista == reglas.VISTA_ZONA else []
        for grupo in grupos:
            grupo['marcar'] = f"{RAIZ}/disponibles?marcar={quote(grupo['llave'], safe='')}" if grupo['llave'] else ''
        return _pagina('dcasa_choferes.chofer_disponibles', {
            'chofer': chofer, 'pestana': 'disp', 'cuentas': {'disp': len(pedidos), 'mias': lleva},
            'disponibles': pedidos, 'grupos': grupos, 'cupo': cupo, 'elegir': elegir,
            'marcados': reglas.codigos_de_la_zona(pedidos, marcar) if elegir else set(),
            'vista': vista, 'orden': eleccion, 'vistas': reglas.VISTAS_DEL_CHOFER,
            'ordenes': reglas.ORDENES_DEL_CHOFER, 'resumen': reglas.resumen_de_productos,
            'a_las': reglas.hora_txt(_ahora_local()),
        }, refrescar=True)

    @http.route(RAIZ + '/mias', type='http', auth='public', methods=['GET'])
    def mias(self, **_parametros):
        """Lo que lleva el chofer: primero lo que ya va en camino y después lo que todavía no sale, con lo más usado
        (Waze, llamar, «Ya voy») a un toque."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        orden = request.env['dcasa.chofer.ajustes']._orden_lista_vigente()
        entregas = sorted(Entrega.search([('chofer_id', '=', chofer.id), ('estado', '=', 'tomada')], order='id'),
                          key=lambda e: e._clave_de_orden(orden))
        pedidos = [e._vista_tomada() for e in entregas]
        return _pagina('dcasa_choferes.chofer_mias', {
            'chofer': chofer, 'pestana': 'mias', 'cuentas': _cuentas(chofer, mias=len(pedidos)),
            'en_camino': [p for p in pedidos if p.get('en_camino')],
            'por_salir': [p for p in pedidos if not p.get('en_camino')],
            'cupo': self._cupo(len(pedidos)), 'resumen': reglas.resumen_de_productos,
        })

    @http.route(RAIZ + '/historial', type='http', auth='public', methods=['GET'])
    def historial(self, **_parametros):
        """Lo que el chofer ya cerró, por día y con su hora (sin dirección ni teléfono), y cuántos entregó hoy y en
        la semana. Los días que se ven son los de Envíos › Ajustes de los choferes."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        dias = request.env['dcasa.chofer.ajustes']._dias_historial_vigentes()
        ahora = fields.Datetime.now()
        cerradas = Entrega.search([
            ('chofer_id', '=', chofer.id), ('estado', 'in', reglas.CERRADOS_POR_EL_CHOFER),
            ('cerrada_el', '>=', ahora - timedelta(days=dias))], order='cerrada_el desc, id desc', limit=MAX_CERRADAS)
        hoy = _ahora_local().date()
        por_dia = {}
        for entrega in cerradas:
            pedido = entrega._vista_historial()
            cuando = _a_local(fields.Datetime.to_datetime(pedido.get('cuando') or None))
            dia = por_dia.setdefault(cuando.date() if cuando else None, {
                'titulo': reglas.dia_txt(cuando.date(), hoy) if cuando else 'Sin fecha', 'filas': [], 'entregados': 0})
            dia['filas'].append({'p': pedido, 'hora': reglas.hora_txt(cuando) if cuando else ''})
            dia['entregados'] += pedido.get('estado') == 'entregada'
        entregadas = [('chofer_id', '=', chofer.id), ('estado', '=', 'entregada')]
        return _pagina('dcasa_choferes.chofer_historial', {
            'chofer': chofer, 'pestana': 'hist', 'dias': list(por_dia.values()), 'dias_que_ve': dias,
            'tope_filas': MAX_CERRADAS if len(cerradas) >= MAX_CERRADAS else 0,
            'hoy': Entrega.search_count(entregadas + [('cerrada_el', '>=', _a_utc(_inicio_del_dia(hoy)))]),
            'semana': Entrega.search_count(entregadas + [
                ('cerrada_el', '>=', _a_utc(_inicio_del_dia(hoy - timedelta(days=hoy.weekday()))))]),
            'cuantos': reglas.cuantos_txt, 'pago_semana': chofer.sudo()._pago_de_la_semana_seguro(),
        })

    @http.route(RAIZ + '/cuenta', type='http', auth='public', methods=['GET'])
    def cuenta(self, **_parametros):
        """Lo de la cuenta del chofer en un solo lugar: sus avisos, instalar la app, cambiar el PIN, llamar a Baby Caleb
        y salir."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        tienda = (request.env.company.sudo().phone or '').strip()
        return _pagina('dcasa_choferes.chofer_cuenta', {
            'chofer': chofer, 'pestana': 'cuenta', 'celulares': chofer.sudo().avisos_celulares,
            'tienda': tienda, 'tienda_tel': casa.tel(tienda)})

    def _cupo(self, lleva):
        """Lo que se le dice al chofer del tope de pedidos a la vez: ``tope`` (0 = sin tope), cuántos lleva y si ya
        llegó."""
        tope = request.env['dcasa.chofer.ajustes']._tope_pedidos_vigente()
        tope = tope if reglas.hay_tope(tope) else 0
        return {'tope': tope, 'lleva': lleva, 'lleno': bool(tope) and lleva >= tope,
                'texto': reglas.mensaje_tope(tope, lleva) if tope and lleva >= tope else ''}

    @http.route(RAIZ + '/ruta', type='http', auth='public', methods=['GET'])
    def ruta(self, **_parametros):
        """«Mi ruta»: lo que lleva, en el orden sugerido de paradas (solo sugiere; no agrega ningún dato)."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        mias = Entrega.search([('chofer_id', '=', chofer.id), ('estado', '=', 'tomada')], order='id')
        return _pagina('dcasa_choferes.chofer_ruta', {
            'chofer': chofer, 'pestana': 'ruta', 'cuentas': _cuentas(chofer, mias=len(mias)),
            'paradas': [e._vista_tomada() for e in mias._ruta_sugerida()], 'resumen': reglas.resumen_de_productos})

    # ------------------------------------------------------------------------
    # Un pedido
    # ------------------------------------------------------------------------

    @http.route(RAIZ + '/entrega/<string:codigo>', type='http', auth='public', methods=['GET'])
    def entrega(self, codigo, **_parametros):
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        entrega = self._pedido(codigo, chofer)
        if not entrega:
            return _no_hay(chofer)
        if entrega.chofer_id == chofer and entrega.estado == 'tomada':
            return _pagina('dcasa_choferes.chofer_pedido', {
                'chofer': chofer, 'pestana': 'mias', 'pedido': entrega._vista_tomada(),
                'resultados': reglas.RESULTADOS})
        if entrega.chofer_id == chofer:
            return _pagina('dcasa_choferes.chofer_cerrada', {
                'chofer': chofer, 'pestana': 'hist', 'pedido': entrega._vista_historial()})
        lleva = _cuantos_lleva(chofer)
        return _pagina('dcasa_choferes.chofer_previa', {
            'chofer': chofer, 'pestana': 'disp', 'pedido': entrega._vista_disponible(), 'cupo': self._cupo(lleva),
            'lleva': reglas.cuantos_txt(lleva, 'pedido', 'pedidos') if lleva else ''})

    @http.route(RAIZ + '/entrega/<string:codigo>/tomar', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO)
    def tomar(self, codigo, **_parametros):
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        entrega = self._pedido(codigo, chofer)
        if not entrega:
            # La tomó otro chofer, ya no hace falta o el código no existe: la misma respuesta (nadie descubre códigos) y
            # la que más ayuda en la calle: «ya la tomó otro».
            _aviso(YA_NO_ESTA, 'error')
            return _a(RAIZ + '/disponibles')
        if entrega.chofer_id == chofer:
            return _a(f'{RAIZ}/entrega/{codigo}')      # ya la tenía: un segundo toque no repite nada
        no_estaba = not chofer.disponible
        try:
            entrega._tomar(chofer)
        except (EntregaNoDisponible, TopeDePedidos, AccessError) as error:
            _aviso(error.args[0], 'error')
            return _a(RAIZ + '/disponibles')
        _aviso('Listo, es tuya. Abajo ves adónde llevarla.' + (VOLVISTE if no_estaba else ''), 'ok')
        return _a(f'{RAIZ}/entrega/{codigo}')

    @http.route(RAIZ + '/tomar-varios', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO_LOTE)
    def tomar_varios(self, **_parametros):
        """Toma juntos los pedidos marcados en la lista (un viaje por lote). Cada uno es una entrega aparte, con su
        estado y su libro, y pasa por la misma regla de siempre. Si el tope no deja tomarlos todos, no toma ninguno y
        dice cuántos caben. Si alguno de los marcados ya no estaba, dice cuál (con el número que el chofer vio en su
        lista, ``numero_<código>``: no se busca en la base un pedido que no puede ver)."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        formulario = request.httprequest.form
        codigos = list(dict.fromkeys(c for c in formulario.getlist('codigo') if isinstance(c, str)))
        if not codigos:
            _aviso(SIN_MARCAR, 'error')
            return _a(RAIZ + '/disponibles')
        Entrega = request.env['dcasa.chofer.entrega'].sudo()
        entregas, idos = Entrega, []
        for codigo in codigos[:MAX_DISPONIBLES]:
            entrega = self._pedido(codigo, chofer)
            if entrega and entrega.estado == 'disponible':
                entregas |= entrega
            elif not entrega:
                # Ajeno o inventado: lo mismo. Solo se repite el número que el propio chofer mandó (si tiene forma de
                # número de entrega); sin él, no se nombra.
                idos.append(reglas.numero_visto(formulario.get('numero_' + codigo)))
        if not entregas:
            _aviso(YA_NO_ESTA, 'error')
            return _a(RAIZ + '/disponibles')
        no_estaba = not chofer.disponible
        try:
            tomadas, perdidas = entregas._tomar_varias(chofer)
        except (EntregaNoDisponible, TopeDePedidos, AccessError) as error:
            _aviso(error.args[0], 'error')
            return _a(RAIZ + '/disponibles')
        texto = 'Listo, es tuyo. Abajo ves adónde llevarlo.' if len(tomadas) == 1 else \
            f'Listo, tomaste {len(tomadas)} pedidos. Abajo está tu ruta, en el orden que te sugerimos.'
        if perdidas:
            texto += (' De los que marcaste, uno ya lo había tomado otro chofer' if len(perdidas) == 1 else
                      f' De los que marcaste, {len(perdidas)} ya los había tomado otro chofer')
            texto += f": {reglas.lista_de_numeros(perdidas.mapped('name'))}."
        nombrados = [numero for numero in idos if numero]
        if nombrados:
            texto += (f' {reglas.lista_de_numeros(nombrados)} ya no estaba: lo tomó otro chofer o ya no hace falta.'
                      if len(nombrados) == 1 else
                      f' {reglas.lista_de_numeros(nombrados)} ya no estaban: los tomó otro chofer o ya no hacen falta.')
        _aviso(texto + (VOLVISTE if no_estaba else ''), 'ok')
        return _a(RAIZ + '/ruta' if len(tomadas) > 1 else f'{RAIZ}/entrega/{tomadas.codigo}')

    @http.route(RAIZ + '/entrega/<string:codigo>/dejar', type='http', auth='public', methods=['GET', 'POST'],
                max_content_length=MAX_CUERPO)
    def dejar(self, codigo, motivo='', motivo_clave='', **_parametros):
        """El chofer deja un pedido que había tomado, con un motivo (uno de los cinco de un toque, o lo que escriba en
        «Otro»). Si todavía no salió, vuelve a «disponible» para otro; si ya salió con el mueble, lo regresa a la
        tienda y no se ofrece hasta que Bodega lo reciba. ``GET``: la pantalla para escoger el motivo."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        # Un pedido que ya no lleva (lo acaba de dejar, lo cerró o es uno disponible) da el aviso de siempre; uno de
        # otro chofer o uno que no existe, el mismo 404.
        entrega = self._pedido(codigo, chofer)
        if not entrega:
            return _no_hay(chofer)
        if entrega.estado != 'tomada' or entrega.chofer_id != chofer:
            _aviso('Ese pedido ya no lo llevas: no se repite nada.', 'info')
            return _a(RAIZ + '/entregas')
        if request.httprequest.method != 'POST':
            return self._pagina_de_dejar(entrega, chofer)
        escrito = motivo if isinstance(motivo, str) else ''
        motivo = reglas.motivo_de_dejar(motivo_clave, escrito)
        salio = bool(entrega.en_camino_el)
        try:
            entrega._dejar(chofer, motivo)
        except EntregaNoDisponible as error:
            _aviso(error.args[0], 'error')
            return _a(RAIZ + '/entregas')
        except UserError as error:      # falta el motivo…
            return self._pagina_de_dejar(entrega, chofer, error=error.args[0], clave=motivo_clave, escrito=escrito)
        _aviso('Listo: dejaste el pedido. Regrésalo a la bodega; Bodega lo recibe.' if salio else
               'Listo: dejaste el pedido. Ya lo puede tomar otro chofer y tú dejas de ver su dirección.', 'ok')
        return _a(RAIZ + '/entregas')

    def _pagina_de_dejar(self, entrega, chofer, error='', clave='', escrito=''):
        return _pagina('dcasa_choferes.chofer_dejar', {
            'chofer': chofer, 'pestana': 'mias', 'pedido': entrega._vista_tomada(), 'error': error,
            'motivos': reglas.MOTIVOS_DE_DEJAR, 'clave': clave if clave in dict(reglas.MOTIVOS_DE_DEJAR) else '',
            'escrito': reglas.motivo_limpio(escrito), 'max_motivo': reglas.MAX_MOTIVO})

    @http.route(RAIZ + '/disponible', type='http', auth='public', methods=['POST'], max_content_length=MAX_CUERPO)
    def disponible(self, estado='', volver='', **_parametros):
        """El interruptor «Disponible / No estoy» (un formulario con su CSRF, sin script). «No estoy» no le cierra
        nada: solo deja de recibir avisos de pedidos nuevos."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        if estado in ('si', 'no'):
            chofer._poner_disponible(estado == 'si')
        return _a(RAIZ + ('/mias' if volver == 'mias' else '/disponibles'))

    @http.route(RAIZ + '/entrega/<string:codigo>/en-camino', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO)
    def en_camino(self, codigo, **_parametros):
        """«Ya voy en camino»: el chofer sale con el pedido (sigue siendo suyo; la clienta y la tienda ven «En
        camino»)."""
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        entrega = self._pedido(codigo, chofer, mio=True)
        if not entrega:
            return _no_hay(chofer)
        try:
            entrega._salir(chofer)
        except EntregaNoDisponible as error:
            _aviso(error.args[0], 'error')
            return _a(RAIZ + '/entregas')
        _aviso('Listo: la tienda y la clienta ven que vas en camino. ¡Buen viaje!', 'ok')
        return _a(RAIZ + '/entrega/' + entrega.codigo)

    @http.route(RAIZ + '/entrega/<string:codigo>/marcar', type='http', auth='public', methods=['POST'],
                max_content_length=MAX_CUERPO_FOTO)
    def marcar(self, codigo, resultado='', nota='', **_parametros):
        chofer, salida = self._con_sesion()
        if salida:
            return salida
        if _limite():
            return _tope(chofer)
        entrega = self._pedido(codigo, chofer, mio=True)
        if not entrega:
            return _no_hay(chofer)
        if entrega.estado != 'tomada':
            _aviso('Ese viaje ya lo marcaste: no se repite nada.', 'info')
            return _a(RAIZ + '/entregas')
        archivo = request.httprequest.files.get('foto')
        foto = archivo.read(casa.MAX_FOTO_BYTES + 1) if archivo and archivo.filename else b''
        if foto and not _FOTOS_A_LA_VEZ.acquire(blocking=False):
            return self._pedido_con_error(
                entrega, chofer, 'Estamos recibiendo otras fotos. Intenta otra vez en unos segundos.',
                resultado=resultado, nota=nota)
        try:
            entrega._marcar(chofer, resultado if isinstance(resultado, str) else '', nota, foto or None)
        except EntregaNoDisponible as error:
            _aviso(error.args[0], 'error')
            return _a(RAIZ + '/entregas')
        except UserError as error:      # la nota que falta, una foto que no sirve…
            return self._pedido_con_error(entrega, chofer, error.args[0], resultado=resultado, nota=nota)
        finally:
            if foto:
                _FOTOS_A_LA_VEZ.release()
        _aviso(f"Listo: quedó anotado como «{reglas.RESULTADOS[resultado]['texto']}».", 'ok')
        return _a(RAIZ + '/entregas')

    def _pedido_con_error(self, entrega, chofer, error, resultado='', nota=''):
        return _pagina('dcasa_choferes.chofer_pedido', {
            'chofer': chofer, 'pestana': 'mias', 'pedido': entrega._vista_tomada(),
            'resultados': reglas.RESULTADOS, 'error': error,
            'abierto': resultado if resultado in reglas.RESULTADOS or resultado == 'dejar' else '',
            'nota': reglas.nota_limpia(nota)})

    @http.route(RAIZ + '/entrega/<string:codigo>/fachada', type='http', auth='public', methods=['GET'])
    def fachada(self, codigo, **_parametros):
        chofer, salida = self._con_sesion()
        if salida or _limite():
            return request.make_response('Not Found', status=404, headers=_cabeceras(**{
                'Content-Type': 'text/plain; charset=utf-8'}))
        entrega = self._pedido(codigo, chofer, mio=True)
        jpeg = entrega._fachada_jpeg() if entrega and entrega.estado == 'tomada' else None
        if not jpeg:
            return request.make_response('Not Found', status=404, headers=_cabeceras(**{
                'Content-Type': 'text/plain; charset=utf-8'}))
        return request.make_response(jpeg, headers=_cabeceras(**{
            'Content-Type': 'image/jpeg', 'Content-Disposition': 'inline; filename="casa.jpg"',
            'Content-Security-Policy': "default-src 'none'; sandbox", 'Cross-Origin-Resource-Policy': 'same-origin'}))
