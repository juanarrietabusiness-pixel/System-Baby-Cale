"""«Entrar con Google» a Mi cuenta: la lógica (la pantalla es de ``controllers/main.py``).

Qué hace, en corto (todo en docs/MI_CUENTA_GOOGLE.md):

1. Manda a la persona a Google (flujo de código con PKCE, ``state`` y ``nonce`` en la sesión del servidor) y, al volver,
   cambia el ``code`` por sus datos EN EL SERVIDOR y comprueba que Google diga que su correo está verificado.
2. Si esa cuenta de Google ya está ligada a un usuario de la tienda (portal), entra. Si no, la persona dice quién es:
   * **Ya soy cliente o socio** → escribe su celular y le llega un código de 6 números al correo de su ficha (el
     canal principal). Con el código, su Google queda ligado a SU ficha. Sin correo de ficha, una vendedora se lo
     manda por WhatsApp (``_codigo_de_mostrador``).
   * **Soy nuevo** → se crea su ficha y su usuario de la tienda con el correo que Google verificó.
3. Nunca se reasigna el usuario de otra persona, nunca se fusionan fichas y NUNCA entra ni se liga un usuario del equipo
   (el usuario que se crea es SIEMPRE del portal).

Todos los métodos son privados: nada de esto se llama por RPC. Las pantallas entran por ``controllers/main.py``; la
acción de la ficha (``res_partner.py``) comprueba el grupo en el servidor.
"""
import logging
import time

from psycopg2 import IntegrityError

from odoo import SUPERUSER_ID, Command, api, fields, models
from odoo.addons.dcasa_base.red import llave_ip
from odoo.addons.dcasa_socios.models import reglas as RS
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import email_normalize

from . import google_api as API
from . import reglas as R
from .frenos import sello_de

_logger = logging.getLogger(__name__)

CLASE_CORREO = 'acceso'   # la clase de dcasa_correo para los correos de acceso (mismo interruptor que el PIN)

# Lo que se le dice a la persona. Los textos de los frenos y del código son SIEMPRE los mismos, exista o no el celular.
TEXTO_CODIGO_PEDIDO = ('Si ese celular está en la tienda y su ficha tiene un correo al que podamos escribirle, te '
                       'mandamos un código de 6 números. Escríbelo aquí abajo: vale 10 minutos y sirve una sola vez. '
                       'Si no te llega, escríbenos por WhatsApp y una vendedora te vincula.')
TEXTO_CODIGO_DE_TIENDA = ('Escribe aquí el código de 6 números que te dio una vendedora: vale 10 minutos y sirve '
                          'una sola vez. Si todavía no lo tienes, escríbenos por WhatsApp y una vendedora te '
                          'vincula.')
TEXTO_NO_SIRVE = ('Ese código no sirve o ya venció. Pide uno nuevo o escríbenos por WhatsApp y una vendedora te '
                  'vincula.')
TEXTO_ESPERA = 'Probaste muchas veces. Espera %s para volver a intentar, o escríbenos por WhatsApp.'
TEXTO_NO_SE_PUDO = ('No pudimos ligar tu cuenta de Google. Escríbenos por WhatsApp y una vendedora te '
                    'vincula.')
TEXTO_YA_LIGADA = ('Esta cuenta de la tienda ya está ligada a otra cuenta de Google. Si quieres cambiarla, pídenos el '
                   'código otra vez: te pedimos uno nuevo para confirmarlo.')
TEXTO_GOOGLE_YA_ES_DE_OTRA = 'Esa cuenta de Google ya está ligada a otra cuenta de la tienda.'
TEXTO_CORREO_YA_ESTA = ('Ese correo ya está en la tienda. Si ya eres cliente, toca «¿Ya compraste antes?» y escribe '
                        'tu celular: así ligamos tu Google a tu ficha, sin crear otra.')
TEXTO_CORREO_SIN_PROBAR = ('Ese correo está escrito en otra cuenta de la tienda, pero nadie ha comprobado que sea de '
                           'esa persona. Si esa cuenta es tuya, toca «¿Ya compraste antes?» y escribe tu celular. Si '
                           'no es tuya, toca «Crear una cuenta aparte».')
TEXTO_NO_QUITAR = ('Google es tu única forma de entrar. Primero elige tu PIN (en «Mis datos», «Hazte socio») y después '
                   'quítalo, o escríbenos por WhatsApp.')


class CorreoSinProbar(UserError):
    """El correo de Google está en una ficha de la que nadie comprobó que sea suyo: la persona elige si es su ficha o
    crea una cuenta aparte."""


class GoogleNoListo(Exception):
    """El proveedor está apagado o le faltan el ID de cliente o el secreto."""


class DcasaGoogle(models.AbstractModel):
    _name = 'dcasa.google'
    _description = 'Entrar con Google a Mi cuenta'

    # ------------------------------------------------------------------------
    # El proveedor y el viaje a Google
    # ------------------------------------------------------------------------

    @api.model
    def _ajustes(self):
        """(proveedor, ID de cliente, secreto). Lanza ``GoogleNoListo`` si falta algo."""
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        if not self.env['auth.oauth.provider']._dcasa_google_listo():
            raise GoogleNoListo()
        return proveedor, proveedor.client_id.strip(), proveedor.dcasa_client_secret.strip()

    @api.model
    def _correos_activos(self):
        """¿Están saliendo hoy los correos a clientes? Es del sitio entero (no de un celular): con ellos apagados o en
        staging, la página no promete un código por correo y solo queda el que da el equipo por WhatsApp."""
        return bool(self.env['res.partner']._dcasa_correos_a_clientes())

    @api.model
    def _url_de_vuelta(self):
        """La dirección a la que Google devuelve a la persona: la pública del sitio (nunca la cabecera ``Host``) y la
        ruta fija. Es la que se escribe en Google Cloud, «URI de redireccionamiento autorizado»."""
        return self.env['res.partner']._dcasa_base_publica() + R.RUTA_VUELTA

    @api.model
    def _empezar(self, volver='/mi-cuenta', ahora_s=None):
        """``(url de Google, viaje)``: el viaje se guarda en la sesión del servidor y se comprueba al volver."""
        _proveedor, client_id, _secreto = self._ajustes()
        viaje = R.nuevo_viaje(ahora_s if ahora_s is not None else time.time(), volver)
        return R.url_de_google(client_id, self._url_de_vuelta(), viaje), viaje

    @api.model
    def _identidad_de_la_vuelta(self, codigo, estado, viaje, ahora_s=None):
        """Lo que Google dice de la persona al volver: ``{'sub', 'correo', 'nombre'}``. Lanza ``R.IdentidadInvalida``
        (algo
        no cuadra), ``API.ErrorDeGoogle`` (Google no contestó) o ``GoogleNoListo``. El ``viaje`` se gasta aunque falle:
        quien llama lo saca de la sesión ANTES de llegar aquí."""
        ahora_s = ahora_s if ahora_s is not None else time.time()
        _proveedor, client_id, secreto = self._ajustes()
        if not R.viaje_vigente(viaje, ahora_s):
            raise R.IdentidadInvalida('el viaje a Google venció o no existe')
        if not (isinstance(estado, str) and estado and secrets_iguales(estado, viaje['state'])):
            raise R.IdentidadInvalida('state que no es el del viaje')
        if not isinstance(codigo, str) or not 10 <= len(codigo) <= 2048:
            raise R.IdentidadInvalida('code con mala forma')
        respuesta = API.intercambiar_codigo(client_id, secreto, codigo, self._url_de_vuelta(), viaje['verificador'])
        identidad = R.validar_identidad(R.reclamos_del_id_token(respuesta['id_token']), client_id, viaje['nonce'],
                                        ahora_s)
        # Dos preguntas a Google (el id_token y userinfo, con el access_token) tienen que decir lo mismo.
        if not R.coinciden_las_dos_respuestas(identidad, API.pedir_userinfo(respuesta['access_token'])):
            raise R.IdentidadInvalida('el id_token y userinfo no dicen lo mismo')
        identidad['desde'] = int(ahora_s)
        return identidad

    @api.model
    def _identidad_vigente(self, identidad, ahora_s=None):
        """¿La identidad guardada en la sesión tiene su forma y no venció?"""
        ahora_s = ahora_s if ahora_s is not None else time.time()
        return (isinstance(identidad, dict) and isinstance(identidad.get('sub'), str) and identidad['sub']
                and isinstance(identidad.get('correo'), str) and isinstance(identidad.get('desde'), int)
                and 0 <= ahora_s - identidad['desde'] <= R.MINUTOS_DE_LA_IDENTIDAD * 60)

    # ------------------------------------------------------------------------
    # Quién es quién
    # ------------------------------------------------------------------------

    @api.model
    def _usuario_por_sub(self, sub):
        """El usuario ya ligado a esa cuenta de Google (incluso archivado), o vacío."""
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        Usuarios = self.env['res.users'].sudo().with_context(active_test=False)
        if not (proveedor and sub):
            return Usuarios.browse()
        return Usuarios.search([('oauth_provider_id', '=', proveedor.id), ('oauth_uid', '=', sub)], limit=1)

    @api.model
    def _usuarios_de(self, ficha):
        return self.env['res.users'].sudo().with_context(active_test=False).search([('partner_id', '=', ficha.id)])

    @api.model
    def _elegible(self, ficha, usuarios=None):
        """¿Se puede ligar Google a esta ficha? Una persona (no una empresa) activa, que no es del equipo y que tiene
        a lo
        sumo UN usuario de la tienda. Con un usuario del equipo en la ficha, o con varios usuarios, la respuesta es no:
        nunca se adivina cuál es."""
        ficha = ficha.sudo()
        if not ficha or not ficha.active or ficha.is_company or ficha._is_public() \
                or ficha in self.env['res.company'].sudo().search([]).partner_id:
            return False
        usuarios = self._usuarios_de(ficha) if usuarios is None else usuarios
        if len(usuarios) > 1:
            return False
        return all(usuario._dcasa_google_apto() for usuario in usuarios)

    @api.model
    def _ficha_del_celular(self, celular):
        """La ficha (la persona misma, no un contacto de una empresa) que tiene ese celular como llave del programa o en
        su teléfono. Si hay dos o ninguna, vacío: nunca se adivina."""
        Partner = self.env['res.partner'].sudo().with_context(active_test=False)
        normal = R.celular_del_programa(celular)
        if not normal:
            return Partner.browse()
        candidatas = Partner.search(['|', ('dcasa_celular', '=', normal), ('dcasa_telefono_digitos', '=', normal)],
                                    limit=10)
        # La persona misma: sin padre. El contacto de una compra web sin cuenta (dcasa_contactos) es su propia ficha
        # comercial pero cuelga de la ficha dueña del celular: no es otra persona con ese celular.
        fichas = candidatas.filtered(lambda p: p.commercial_partner_id == p and not p.parent_id)
        return fichas if len(fichas) == 1 else Partner.browse()

    @api.model
    def _ficha_del_correo_verificado(self, identidad, socio=None):
        """La ficha cuyo correo es el que Google acaba de verificar, para ligarla SIN código (Google ya probó que ese
        buzón es de quien entra), o vacío. Solo si es UNA: ninguna otra persona (ficha o cuenta de la tienda) tiene ese
        correo, la ficha no tiene ningún usuario (ni del equipo ni de la tienda) y se puede ligar (``_elegible``: una
        persona activa, no una empresa ni la empresa propia). Con el PIN de alguien y el correo sin comprobar, tampoco
        (``_reclamada_sin_probar_el_correo``), salvo que ``socio`` (la ficha que entró con su PIN en esta sesión) sea
        ESA misma ficha: el de otra no abre nada. Nunca se adivina: con dos, con un usuario o con un empleado
        con ese correo, vacío (la persona sigue por «¿Ya compraste antes?» con su celular y el código)."""
        Partner = self.env['res.partner'].sudo().with_context(active_test=False)
        correo = email_normalize((identidad or {}).get('correo') or '')
        if not correo:
            return Partner.browse()
        personas = Partner.search([('parent_id', '=', False), ('email_normalized', '=', correo)], limit=3)
        if len(personas) != 1:
            return Partner.browse()
        ficha = Partner.search([('id', '=', personas.id)] + Partner._dcasa_dominio_fichas())
        if not ficha or not ficha.active or self._usuarios_de(ficha) or not self._elegible(ficha):
            return Partner.browse()
        if self._reclamada_sin_probar_el_correo(ficha) and (not socio or socio.id != ficha.id):
            return Partner.browse()
        return ficha

    @api.model
    def _reclamada_sin_probar_el_correo(self, ficha):
        """¿La ficha tiene el PIN de alguien y un correo que nadie comprobó? ``/socios/registro`` guarda el correo que
        se escriba: puede ser el de otra persona. Tener ese buzón no prueba que la ficha sea suya, y quien puso el PIN
        seguiría entrando."""
        ficha = ficha.sudo()
        return ficha.dcasa_reclamada and not ficha._dcasa_correo_esta_verificado()

    @api.model
    def _tiene_el_correo_sin_probar(self, ficha, correo):
        """¿Esta ficha solo tiene ESCRITO ese correo (con el PIN o el usuario de la tienda de quien lo escribió) y nadie
        lo comprobó? Entonces no le cierra la puerta a su dueña. No cuenta la de una empresa, la del equipo ni la de
        quien entra a la tienda con ese mismo correo."""
        ficha = ficha.sudo()
        usuarios = self._usuarios_de(ficha)
        if ficha.is_company or ficha._dcasa_correo_esta_verificado() \
                or any(not usuario.share or email_normalize(usuario.login) == correo for usuario in usuarios):
            return False
        return bool(usuarios or ficha.dcasa_reclamada)

    @api.model
    def _google_de(self, ficha):
        """``(usuario, sub)``: el usuario de la tienda de la ficha y la cuenta de Google que tiene ligada (o ``''``)."""
        usuario = self._usuarios_de(ficha)[:1]
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        sub = usuario.oauth_uid if usuario and usuario.oauth_provider_id == proveedor else ''
        return usuario, sub or ''

    # ------------------------------------------------------------------------
    # Pedir el código (paso 1) y probarlo (paso 2)
    # ------------------------------------------------------------------------

    @api.model
    def _claves(self, celular, ip, sub):
        Freno = self.env['dcasa.google.freno']
        return {'celular': Freno._clave('cel', R.celular_del_programa(celular) or celular),
                'conexion': Freno._clave('ip', llave_ip(ip or '')), 'google': Freno._clave('sub', sub)}

    @api.model
    def _pedir_codigo(self, celular, identidad, ip, ahora=None):
        """La persona escribió su celular: si ese celular es de una ficha que se puede ligar y tiene un correo al que
        escribirle, le sale un código. NUNCA lanza ni devuelve nada que la página pueda enseñar: contesta igual exista o
        no el celular (el resultado es para las pruebas). Un celular o una conexión que pidió mucho no recibe más."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        try:
            Freno = self.env['dcasa.google.freno']
            claves = self._claves(celular, ip, identidad['sub'])
            if Freno._tope_de_pedidos(ahora, celular=(claves['celular'], R.CODIGOS_POR_HORA_CELULAR),
                                      conexion=(claves['conexion'], R.CODIGOS_POR_HORA_CONEXION),
                                      google=(claves['google'], R.CODIGOS_POR_HORA_GOOGLE)):
                return {'enviado': False, 'motivo': 'tope'}
            Freno._anotar(list(claves.values()), 'pedir', ahora)   # cuenta IGUAL exista o no el celular
            ficha = self._ficha_del_celular(celular)
            if not ficha:
                return {'enviado': False, 'motivo': 'sin_ficha'}
            with self.env.cr.savepoint():
                return self._pedir_codigo_de(ficha, identidad, ahora)
        except Exception:  # noqa: BLE001 — una falla no puede cambiar lo que ve quien pregunta por un celular
            _logger.exception('Google: no se pudo preparar el código (sin datos de la persona en este mensaje).')
            return {'enviado': False, 'motivo': 'error'}

    @api.model
    def _pedir_codigo_de(self, ficha, identidad, ahora):
        usuarios = self._usuarios_de(ficha)
        if not self._elegible(ficha, usuarios):
            return {'enviado': False, 'motivo': 'no_elegible'}
        Codigo = self.env['dcasa.google.codigo']
        if Codigo._emitido_hace_menos_de(ficha, R.SEGUNDOS_ENTRE_CODIGOS, ahora):
            return {'enviado': False, 'motivo': 'reciente'}   # el que ya salió sigue valiendo
        correo = self._correo_para_el_codigo(ficha, identidad)
        if not correo:
            return {'enviado': False, 'motivo': 'sin_canal'}
        if Codigo._salieron_en_la_ultima_hora(ahora) >= R.CODIGOS_POR_HORA_SITIO:
            _logger.warning('Google: se llegó al tope de %s códigos por hora en todo el sitio; este no sale.',
                            R.CODIGOS_POR_HORA_SITIO)
            return {'enviado': False, 'motivo': 'tope_sitio'}
        _usuario, sub_ligado = self._google_de(ficha)
        proposito = 'cambiar' if sub_ligado and sub_ligado != identidad['sub'] else 'ligar'
        codigo = Codigo._emitir(ficha, proposito, 'correo', sello_de(self.env, 'sub', identidad['sub']), ahora=ahora)
        ficha._dcasa_encolar_correo(
            self.env._("Tu código de acceso"), 'dcasa_google.correo_codigo',
            {'codigo': R.codigo_fmt(codigo), 'minutos': R.MINUTOS_CODIGO, 'cambiar': proposito == 'cambiar',
             'google_correo': tapar(identidad['correo'])}, CLASE_CORREO)
        return {'enviado': True, 'motivo': '', 'proposito': proposito, 'canal': 'correo', 'codigo': codigo}

    @api.model
    def _correo_para_el_codigo(self, ficha, identidad):
        """El correo de la ficha al que se le manda el código, o ``''``. Solo el de la FICHA, nunca el de la cuenta de
        Google de quien pide (con él, cualquiera con cualquier Google y un celular ajeno se mandaría el código a sí
        mismo). Tiene que estar verificado, o ser el mismo que Google acaba de verificar (entonces es el mismo buzón que
        ya probó tener quien entró), salvo que la ficha tenga PIN: ese correo no prueba que la ficha sea suya, y el
        código se lo da el equipo por WhatsApp. Y los correos a clientes tienen que estar saliendo
        (apagados en staging)."""
        ficha = ficha.sudo()
        correo = email_normalize(ficha.email or '')
        if not correo or self._reclamada_sin_probar_el_correo(ficha) \
                or not (ficha._dcasa_correo_esta_verificado() or correo == identidad['correo']):
            return ''
        return correo if ficha._dcasa_puede_mandar_acceso(correo) else ''

    @api.model
    def _probar_codigo(self, celular, escrito, identidad, ip, ahora=None):
        """La persona escribió el código. Devuelve ``(estado, ficha, codigo)``: ``'ok'`` (acertó: el código ya se
        gastó), ``'espera'`` (muchos errores: el segundo dato trae los segundos que faltan) o ``'no'``. Contesta igual
        exista o no el celular y los
        errores cuentan contra el celular, la conexión y la cuenta de Google aunque el celular no exista."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        Freno = self.env['dcasa.google.freno']
        vacio = self.env['res.partner'].browse()
        claves = list(self._claves(celular, ip, identidad['sub']).values())
        espera = Freno._espera_por_errores(claves, ahora)
        if espera:
            return 'espera', espera, self.env['dcasa.google.codigo']
        ficha = self._ficha_del_celular(celular)
        registro = self.env['dcasa.google.codigo']
        if ficha and self._elegible(ficha):
            registro = registro._vivo(ficha, ahora)
        acierto = bool(registro) and registro._comprobar(escrito, sello_de(self.env, 'sub', identidad['sub']), ahora)
        if not acierto:
            Freno._anotar(claves, 'error', ahora)
            return 'no', vacio, registro.browse()
        return 'ok', ficha, registro

    # ------------------------------------------------------------------------
    # Ligar, cambiar, crear y quitar
    # ------------------------------------------------------------------------

    @api.model
    def _ligar(self, ficha, identidad, canal, ip, agente, actor=None, cambiar=False, ahora=None, mover_de=None):
        """Liga la cuenta de Google a la ficha y devuelve su usuario de la tienda. Lanza ``UserError`` con el texto para
        la persona. Con ``cambiar`` reemplaza el Google que ya tenía (``ligar`` nunca lo hace). Con ``mover_de`` (el
        usuario con sesión que creó su cuenta con «Crear mi cuenta» y ahora une sus compras de antes, ya con el código
        de la ficha) ese Google pasa de su cuenta nueva y vacía a la ficha: su usuario nuevo queda archivado."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        ficha = ficha.sudo()
        usuarios = self._usuarios_de(ficha)
        if not self._elegible(ficha, usuarios):
            raise UserError(TEXTO_NO_SE_PUDO)
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        usuario = usuarios[:1]
        de_esa_cuenta = self._usuario_por_sub(identidad['sub'])
        dejar = self.env['res.users']
        if de_esa_cuenta and de_esa_cuenta != usuario:
            if not (mover_de and de_esa_cuenta == mover_de.sudo() and self._cuenta_que_se_puede_dejar(mover_de)):
                raise UserError(TEXTO_GOOGLE_YA_ES_DE_OTRA)   # un Google, una ficha
            dejar = de_esa_cuenta
        _usuario, sub_ligado = self._google_de(ficha)
        if sub_ligado and sub_ligado != identidad['sub'] and not cambiar:
            raise UserError(TEXTO_YA_LIGADA)
        accion = 'cambiar' if sub_ligado and sub_ligado != identidad['sub'] else 'ligar'
        try:
            with self.env.cr.savepoint():
                if dejar:
                    # La cuenta nueva y vacía suelta su Google y su usuario (el correo de Google) y se archiva.
                    # Como el sistema: Odoo no deja que un usuario se archive a sí mismo, y quien une es esa cuenta.
                    dejar.with_user(SUPERUSER_ID).write({
                        'oauth_provider_id': False, 'oauth_uid': False, 'oauth_access_token': False,
                        'login': f'google-unida.{dejar.id}', 'active': False})
                if usuario:
                    usuario.write({'oauth_provider_id': proveedor.id, 'oauth_uid': identidad['sub']})
                else:
                    usuario = self._crear_usuario(ficha, identidad)
        except (ValidationError, IntegrityError):
            _logger.warning('Google: no se pudo ligar la cuenta (conflicto al guardar).')
            raise UserError(TEXTO_NO_SE_PUDO) from None
        self._marcar_correo_verificado(ficha, identidad, ahora)
        if dejar:
            vieja = dejar.partner_id.sudo()
            self._registrar(vieja, dejar, 'quitar', '', identidad, ip, agente, None, ahora)
            vieja._dcasa_dejar_rastro(self.env._(
                'La persona unió esta cuenta (creada con Google, sin compras) con su ficha de siempre, «%s», con el '
                'código de esa ficha: su Google pasó allá y este usuario quedó archivado.', ficha.display_name))
        self._registrar(ficha, usuario, accion, canal, identidad, ip, agente, actor, ahora)
        self._avisar(ficha, accion, identidad, agente, ahora)
        return usuario

    @api.model
    def _cuenta_que_se_puede_dejar(self, usuario):
        """¿Ese usuario (del portal, con Google) puede soltar su Google para unirse a su ficha de antes? Solo si su
        ficha es suya sola y está vacía: sin compras, facturas, puntos ni código de socio (no se fusionan fichas)."""
        usuario = usuario.sudo()
        ficha = usuario.partner_id
        if not (usuario._dcasa_google_apto() and ficha and ficha.commercial_partner_id == ficha
                and not ficha.parent_id and not ficha.dcasa_socio_codigo and not ficha.supplier_rank):
            return False
        if len(self._usuarios_de(ficha)) != 1:
            return False
        dominio = [('partner_id', 'child_of', ficha.id)]
        # Solo pregunta si la ficha tiene alguna factura de cliente (un proveedor ya quedó fuera arriba): no devuelve
        # ningún asiento.
        facturas = dominio + [('move_type', 'in', ('out_invoice', 'out_refund'))]
        return not (self.env['sale.order'].sudo().search_count(dominio, limit=1)
                    or self.env['account.move'].sudo().search_count(facturas, limit=1)
                    or self.env['dcasa.movimiento'].sudo().search_count([('partner_id', '=', ficha.id)], limit=1))

    @api.model
    def _identidad_de_la_cuenta(self, usuario):
        """Lo que Google dijo de quien YA entró con Google (para unir sus compras de antes desde «Mis datos»), o
        ``None``. El correo es el que Google verificó al ligarla (el registro), o su nombre de usuario."""
        usuario = usuario.sudo()
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        if not (proveedor and usuario._dcasa_google_apto() and usuario.oauth_provider_id == proveedor
                and usuario.oauth_uid):
            return None
        ultimo = self.env['dcasa.google.vinculo'].sudo().search(
            [('user_id', '=', usuario.id), ('accion', 'in', ('crear', 'ligar', 'cambiar'))], limit=1)
        correo = email_normalize(ultimo.google_correo or usuario.login or '')
        if not correo:
            return None
        return {'sub': usuario.oauth_uid, 'correo': correo, 'nombre': usuario.name, 'desde': int(time.time())}

    @api.model
    def _crear_usuario(self, ficha, identidad):
        """El usuario de la tienda de una ficha que no tiene: SIEMPRE del portal. Se comprueba al crearlo: si por lo que
        sea no quedó solo en el portal, se deshace todo."""
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        portal = self.env.ref('base.group_portal')
        compania = self.env.company
        usuario = self.env['res.users'].sudo().with_context(
            no_reset_password=True, tracking_disable=True, mail_create_nolog=True, mail_notrack=True).create({
                'partner_id': ficha.id,
                'login': self._login_libre(identidad['correo'], identidad['sub']),
                'group_ids': [Command.set(portal.ids)],
                'company_id': compania.id, 'company_ids': [Command.set(compania.ids)],
                'oauth_provider_id': proveedor.id, 'oauth_uid': identidad['sub'],
            })
        if not usuario._dcasa_google_apto() or usuario.group_ids != portal:
            raise AccessError(self.env._('El usuario que se iba a crear no quedó solo en el portal: se deshace.'))
        return usuario

    @api.model
    def _login_libre(self, correo, sub):
        """El correo de Google como nombre de usuario, si nadie lo tiene (ni siquiera archivado); si no, uno propio
        que no choca. Nunca se toca la cuenta de otra persona que ya tenga ese correo como usuario."""
        Usuarios = self.env['res.users'].sudo().with_context(active_test=False)
        if not Usuarios.search_count([('login', '=ilike', correo)], limit=1):
            return correo
        return f'google.{sello_de(self.env, "sub", sub)}'

    @api.model
    def _crear_cuenta(self, identidad, ip, agente, ahora=None, aparte=False):
        """Una persona nueva: su ficha y su usuario de la tienda, con el correo que Google verificó. Si ese correo ya es
        de una ficha, no se crea otra (se le dice que ligue la suya). Si en esa ficha solo está escrito y nadie lo
        comprobó, se le avisa (``CorreoSinProbar``) y, si dice que no es la suya (``aparte``), se crea sin tocar la
        otra. Lanza ``UserError``."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        Partner = self.env['res.partner'].sudo().with_context(active_test=False)
        correo = identidad['correo']
        # Una persona (sin padre) con ese correo: una dirección de entrega o el contacto de una compra web sin cuenta
        # con ese correo no es otra persona y no frena «Soy nuevo».
        otras = Partner.search([('parent_id', '=', False), ('email_normalized', '=', correo)])
        if not all(self._tiene_el_correo_sin_probar(otra, correo) for otra in otras):
            raise UserError(TEXTO_CORREO_YA_ESTA)
        if otras and not aparte:
            raise CorreoSinProbar(TEXTO_CORREO_SIN_PROBAR)
        if otras:   # el candado «un correo, una persona» (dcasa_contactos): aquí la dueña comprobada es quien entra
            Partner = Partner.with_context(dcasa_sin_duplicados=True)
        nombre = ' '.join((identidad.get('nombre') or '').split())[:100] or correo.split('@')[0]
        try:
            with self.env.cr.savepoint():
                ficha = Partner.with_context(tracking_disable=True).create({
                    'name': nombre, 'email': correo, 'company_type': 'person',
                    'dcasa_correo_verificado': correo, 'dcasa_correo_verificado_en': ahora})
                usuario = self._crear_usuario(ficha, identidad)
        except (ValidationError, IntegrityError):
            _logger.warning('Google: no se pudo crear la cuenta nueva (conflicto al guardar).')
            raise UserError(TEXTO_NO_SE_PUDO) from None
        self._registrar(ficha, usuario, 'crear', '', identidad, ip, agente, None, ahora)
        for otra in otras:
            otra._dcasa_dejar_rastro(self.env._(
                'Quien tiene de verdad el correo de esta ficha (lo comprobó Google) dijo que no es suya y creó una '
                'cuenta aparte. Pregúntale a esta persona cuál es su correo.'))
        return usuario

    @api.model
    def _puede_quitar(self, usuario):
        """¿Le queda otra forma de entrar sin Google? Un PIN que abre (con su celular y sin suspender) o una
        contraseña."""
        ficha = usuario.sudo().partner_id.commercial_partner_id
        if ficha.dcasa_reclamada and ficha.dcasa_celular and ficha.dcasa_socio_estado == 'activo':
            return True
        # Odoo nunca deja leer ``password`` por el ORM: solo se pregunta si hay una.
        self.env.cr.execute("SELECT 1 FROM res_users WHERE id = %s AND COALESCE(password, '') != ''", [usuario.id])
        return bool(self.env.cr.fetchone())

    @api.model
    def _quitar(self, ficha, ip, agente, actor=None, ahora=None, solo_usuario=None):
        """Desliga el Google de la ficha (la persona con su sesión, o Gerencia). El usuario y la ficha se quedan. Con
        ``solo_usuario`` (quien quita desde su sesión) tiene que ser el usuario de ESA ficha: el contacto de una empresa
        no le quita el Google a la cuenta de la empresa, y no se quita si es su única forma de entrar (Gerencia sí
        puede: la persona perdió esa cuenta o se la robaron)."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        usuario, sub = self._google_de(ficha.sudo())
        if solo_usuario is not None and (usuario != solo_usuario.sudo() or solo_usuario.partner_id != ficha):
            raise UserError(self.env._('Esa cuenta no tiene ningún Google ligado.'))
        if not (usuario and sub):
            raise UserError(self.env._('Esa cuenta no tiene ningún Google ligado.'))
        if solo_usuario is not None and not self._puede_quitar(usuario):
            raise UserError(TEXTO_NO_QUITAR)
        identidad = {'sub': sub, 'correo': ''}
        usuario.write({'oauth_provider_id': False, 'oauth_uid': False, 'oauth_access_token': False})
        self._registrar(ficha.sudo(), usuario, 'quitar', '', identidad, ip, agente, actor, ahora)
        self._avisar(ficha.sudo(), 'quitar', identidad, agente, ahora)
        return True

    @api.model
    def _marcar_correo_verificado(self, ficha, identidad, ahora):
        """Si el correo de la ficha es el que Google acaba de verificar, queda verificado (así ya se le puede
        mandar un código). Un correo distinto no se toca."""
        correo = email_normalize(ficha.email or '')
        if correo and correo == identidad['correo'] and not ficha._dcasa_correo_esta_verificado():
            ficha.write({'dcasa_correo_verificado': correo, 'dcasa_correo_verificado_en': ahora})

    @api.model
    def _registrar(self, ficha, usuario, accion, canal, identidad, ip, agente, actor, ahora):
        """El registro (quién, cuándo, desde dónde) y la nota en la ficha. Nunca el código ni los tokens de Google."""
        self.env['dcasa.google.vinculo'].sudo().create({
            'partner_id': ficha.id, 'user_id': usuario.id or False, 'accion': accion, 'canal': canal or False,
            'google_correo': identidad.get('correo') or False,
            'google_sello': sello_de(self.env, 'sub', identidad['sub']) if identidad.get('sub') else False,
            'ip': (ip or '')[:64], 'agente': (agente or '')[:120], 'actor_id': actor.id if actor else False,
            'momento': ahora})
        quien = {'crear': 'Se creó su cuenta con Google', 'ligar': 'Se ligó una cuenta de Google',
                 'cambiar': 'Se cambió la cuenta de Google', 'quitar': 'Se quitó la cuenta de Google'}[accion]
        detalle = [quien + (f' ({identidad["correo"]})' if identidad.get('correo') else '')]
        if canal:
            detalle.append({'correo': 'con el código que le llegó a su correo',
                            'mostrador': 'con un código que generó %s' % (
                                actor.name if actor else 'el equipo'),
                            'whatsapp': 'con un código por WhatsApp',
                            'google': 'sin código: el correo de su ficha es el que Google verificó'}.get(canal, canal))
        elif actor:
            detalle.append(f'lo hizo {actor.name}')
        if ip:
            detalle.append(f'desde la conexión {ip}')
        ficha._dcasa_dejar_rastro('. '.join(detalle) + '.')

    @api.model
    def _avisar(self, ficha, accion, identidad, agente, ahora):
        """El aviso al correo de la ficha («se ligó / cambió / quitó un Google»). Mejor esfuerzo: nunca lanza ni frena
        lo que ya se hizo (sin correo, con los correos a clientes apagados o si algo falla, no sale)."""
        try:
            ficha = ficha.sudo()
            correo = email_normalize(ficha.email or '')
            if not correo or not ficha._dcasa_puede_mandar_acceso(correo):
                return False
            with self.env.cr.savepoint():
                ficha._dcasa_encolar_correo(
                    self.env._("Cambió el acceso con Google a tu cuenta"), 'dcasa_google.correo_aviso',
                    {'accion': accion, 'google_correo': tapar(identidad.get('correo') or ''), 'agente': agente or '',
                     'cuando': ahora.strftime('%Y-%m-%d %H:%M') + ' UTC'}, CLASE_CORREO)
            return True
        except Exception:  # noqa: BLE001
            _logger.exception('Google: no se pudo avisar del cambio (sin datos de la persona).')
            return False

    # ------------------------------------------------------------------------
    # El código que da el equipo (la tienda es 100 % en línea: va por WhatsApp)
    # ------------------------------------------------------------------------

    @api.model
    def _codigo_de_mostrador(self, ficha, vendedora, ahora=None):
        """Un código para esta ficha, que la vendedora manda por WhatsApp al celular de la ficha (la persona lo escribe,
        con su celular, en la pantalla de Google). Devuelve ``(código, propósito)``; queda anotado quién lo generó.
        Lanza ``UserError``."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        ficha = ficha.commercial_partner_id.sudo()
        usuarios = self._usuarios_de(ficha)
        if not self._elegible(ficha, usuarios):
            raise UserError(self.env._(
                'A esta ficha no se le puede ligar Google desde aquí (es una empresa, está archivada o su cuenta es '
                'del equipo o tiene más de un usuario).'))
        celular = ficha.dcasa_celular or R.celular_del_programa(ficha.phone)
        if self._ficha_del_celular(celular) != ficha:
            raise UserError(self.env._(
                'A esta ficha no se le encuentra por su celular (le falta, o lo comparte con otra ficha). Arréglalo '
                'primero: la persona escribe su celular para ligar su Google.'))
        _usuario, sub_ligado = self._google_de(ficha)
        proposito = 'cambiar' if sub_ligado else 'ligar'
        codigo = self.env['dcasa.google.codigo']._emitir(ficha, proposito, 'mostrador', '', vendedora, ahora)
        ficha._dcasa_dejar_rastro(self.env._(
            '%(quien)s generó un código para %(que)s el Google de esta cuenta.', quien=vendedora.name,
            que=self.env._('cambiar') if proposito == 'cambiar' else self.env._('ligar')))
        return codigo, proposito


def secrets_iguales(a, b):
    """Comparación en tiempo constante de dos textos (con «ñ» o lo que sea: en bytes)."""
    import secrets
    return secrets.compare_digest(a.encode('utf-8', 'replace'), b.encode('utf-8', 'replace'))


def tapar(correo):
    """«lu•••@gmail.com»: se reconoce sin que se lea entero."""
    if not correo or '@' not in correo:
        return correo or ''
    usuario, _arroba, dominio = correo.partition('@')
    return f'{usuario[:2]}•••@{dominio}'


class DcasaGoogleSesion(models.AbstractModel):
    """Lo que las plantillas y la pantalla de «Mis datos» preguntan de la sesión (todo privado)."""
    _inherit = 'dcasa.google'

    @api.model
    def _estado_de_la_sesion(self):
        """``{'listo', 'ligado', 'correo', 'puede_unir', 'puede_quitar'}``: si el botón «Entrar con
        Google» se puede ofrecer hoy, si la persona que mira ya tiene un Google ligado y cuál (tapado). Para
        el visitante sin sesión, ``ligado`` es falso."""
        listo = self.env['auth.oauth.provider']._dcasa_google_listo()
        usuario = self.env.user
        ligado, correo = False, ''
        if usuario and not usuario._is_public():
            usuario_s, sub = self._google_de(usuario.partner_id.commercial_partner_id.sudo()) \
                if usuario.partner_id.commercial_partner_id else (usuario.browse(), '')
            ligado = bool(usuario_s and usuario_s == usuario.sudo() and sub)
            if ligado:
                ultimo = self.env['dcasa.google.vinculo'].sudo().search(
                    [('partner_id', '=', usuario.partner_id.commercial_partner_id.id),
                     ('accion', 'in', ('ligar', 'cambiar', 'crear'))], limit=1)
                correo = tapar(ultimo.google_correo or '')
        puede_unir = bool(ligado and self._cuenta_que_se_puede_dejar(usuario))
        return {'listo': listo, 'ligado': ligado, 'correo': correo, 'puede_unir': puede_unir,
                'puede_quitar': bool(ligado and self._puede_quitar(usuario))}

    @api.model
    def _celular_para_socio(self, usuario, celular, ip, ahora=None):
        """Una persona que entró con Google y todavía no tiene celular lo escribe para volverse socio (después elige
        su PIN con el paso de siempre, ``/socios/activar``). Devuelve ``'ok'``, ``'invalido'``, ``'ya_tiene'`` (su
        ficha ya tiene celular: que siga a ``/socios``), ``'ya_esta'`` (ese celular ya es de una ficha: que ligue la
        suya con el código)
        o ``'tope'``. Solo para quien tiene Google ligado y una ficha sin código de socio."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        usuario = usuario.sudo()
        ficha = usuario.partner_id.commercial_partner_id.sudo()
        if not (usuario._dcasa_google_apto() and usuario.oauth_uid and ficha == usuario.partner_id
                and not ficha.dcasa_socio_codigo):
            return 'invalido'
        if ficha.dcasa_celular or ficha.phone:
            return 'ya_tiene'
        normal = R.celular_del_programa(celular)
        if not normal:
            return 'invalido'
        Freno = self.env['dcasa.google.freno']
        claves = {'usuario': (Freno._clave('socio-cel', usuario.id), 5),
                  'conexion': (Freno._clave('socio-ip', llave_ip(ip or '')), 20)}
        if Freno._tope_de_pedidos(ahora, **claves):
            return 'tope'
        Freno._anotar([clave for clave, _tope in claves.values()], 'pedir', ahora)
        otras = self.env['res.partner']._dcasa_fichas_del_telefono(normal) - ficha
        if otras:
            return 'ya_esta'
        try:
            with self.env.cr.savepoint():
                ficha.write({'phone': RS.celular_fmt(normal)})
        except ValidationError:
            return 'ya_esta'
        ficha._dcasa_dejar_rastro(self.env._('Escribió su celular desde su cuenta con Google para volverse socio.'))
        return 'ok'
