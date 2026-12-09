"""Brian en Telegram: vínculo chat ↔ usuario de Odoo, códigos de un solo uso y el bot.

Flujo
-----
1. El usuario pide un código desde su ficha (Preferencias → «Vincular Telegram») o desde
   Brian → Telegram. El código (6 dígitos) vence en 10 minutos y sirve una sola vez.
2. En Telegram le escribe al bot ``/vincular 123456``. El chat queda enlazado a ese usuario
   y todo lo que Brian haga desde ese chat corre COMO ÉL (sus permisos, sus compañías).
3. Mensajes (texto, fotos, documentos) → ``brian.conversacion.enviar`` en la conversación
   activa del chat (canal ``telegram``). Las acciones sensibles llegan con botones
   Permitir / Rechazar (con el detalle exacto); solo el mismo usuario puede pulsarlos.

Seguridad
---------
* Solo chats privados: en grupos el bot no responde (cualquiera podría pulsar un botón).
* Chats no vinculados solo reciben instrucciones para vincularse; nada más.
* **Lista de chats permitidos** (``BRIAN_TELEGRAM_CHATS``, o el parámetro ``dcasa_brian.telegram_chats``): ids numéricos
  separados por coma. Con la lista puesta, Brian **solo** atiende (y solo le escribe) a esos chats: a cualquier otro lo
  ignora en silencio (ni siquiera le contesta las instrucciones para vincularse) y nadie puede vincularse desde otro
  chat. Sin lista, todo sigue como siempre. Un valor sin ningún número cuenta como lista vacía: no atiende a nadie.
* Intentos de ``/vincular`` limitados por chat; el código se guarda con hash.
* El token (``TELEGRAM_BOT_TOKEN``) y el secreto del webhook (``BRIAN_TELEGRAM_SECRETO``)
  se leen de variables de entorno (secretos de Cloudflare); como alternativa, de los
  parámetros ``dcasa_brian.telegram_token`` / ``dcasa_brian.telegram_secreto``.
  El token nunca se escribe en el log.
"""
import hashlib
import logging
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError

from .politica import PREGUNTA_DE_AGENTE

_logger = logging.getLogger(__name__)

API_TELEGRAM = 'https://api.telegram.org'
LIMITE_MENSAJE = 4096
VIGENCIA_CODIGO = timedelta(minutes=10)
MAX_INTENTOS = 5                 # /vincular fallidos por chat cada 10 minutos
MAX_MENSAJES_MINUTO = 20         # mensajes por chat por minuto
MAX_ADJUNTO = 10 * 1024 * 1024   # 10 MB por archivo
TIMEOUT = (5, 30)
CLAVE_CHATS = 'dcasa_brian.telegram_chats'

_candado = threading.Lock()
_intentos = defaultdict(deque)
_mensajes = defaultdict(deque)


def _limitar(registro, clave, maximo, ventana):
    """True si ``clave`` ya superó ``maximo`` eventos en ``ventana`` segundos (y cuenta este)."""
    ahora = time.monotonic()
    with _candado:
        cola = registro[clave]
        while cola and cola[0] < ahora - ventana:
            cola.popleft()
        if len(cola) >= maximo:
            return True
        cola.append(ahora)
        return False


def partir_texto(texto, limite=LIMITE_MENSAJE):
    """Parte un texto largo en trozos ≤ ``limite``, preferentemente en saltos de línea."""
    texto = texto or ''
    trozos = []
    while len(texto) > limite:
        corte = texto.rfind('\n', 0, limite)
        if corte < limite // 2:
            corte = texto.rfind(' ', 0, limite)
        if corte < limite // 2:
            corte = limite
        trozos.append(texto[:corte].rstrip())
        texto = texto[corte:].lstrip('\n ')
    if texto or not trozos:
        trozos.append(texto)
    return [t for t in trozos if t] or ['…']


# El nombre de la empresa sale de la compañía ({empresa}), nunca escrito a mano. Baby Caleb (el dueño, 2026-12-02):
# decía «el asistente de D'CASA» y tuteaba; ahora, de usted, como el asistente del panel de Baby Caleb.
AYUDA = (
    "Soy Brian, el asistente de {empresa}.\n\n"
    "Escríbame lo que necesita (por ejemplo: «¿cómo van las ventas de hoy?») o mándeme "
    "una foto o un documento.\n\n"
    "Comandos:\n"
    "/nuevo — empezar una conversación nueva\n"
    "/desvincular — desconectar este chat de su usuario\n"
    "/ayuda — ver este mensaje"
)

INSTRUCCIONES_VINCULAR = (
    "Hola, soy Brian, el asistente de {empresa}. Este chat todavía no está vinculado a un "
    "usuario.\n\n"
    "1. Entre al panel de Odoo → su perfil (Mis preferencias) → «Vincular Telegram».\n"
    "2. Envíeme aquí: /vincular 123456 (con el código que le muestra; vence en 10 minutos)."
)


class BrianTelegramCodigo(models.Model):
    _name = 'brian.telegram.codigo'
    _description = 'Código para vincular Telegram con Brian'
    _order = 'id desc'

    user_id = fields.Many2one('res.users', string='Usuario', required=True, ondelete='cascade', index=True)
    codigo_hash = fields.Char(required=True, index=True)
    vence = fields.Datetime(required=True)
    usado = fields.Boolean(default=False)

    @api.model
    def _hash(self, codigo):
        sal = self.env['ir.config_parameter'].sudo().get_param('database.secret', '')
        return hashlib.sha256(f'{sal}:{codigo}'.encode()).hexdigest()


class BrianTelegramEnlace(models.Model):
    _name = 'brian.telegram.enlace'
    _description = 'Chat de Telegram vinculado a Brian'
    _order = 'fecha desc, id desc'
    _rec_name = 'nombre'

    user_id = fields.Many2one('res.users', string='Usuario', required=True, ondelete='cascade', index=True)
    chat_id = fields.Char(string='Chat de Telegram', required=True, readonly=True, index=True)
    nombre = fields.Char(string='Nombre en Telegram', readonly=True)
    activo = fields.Boolean(default=True)
    fecha = fields.Datetime(string='Vinculado el', default=fields.Datetime.now, readonly=True)
    conversacion_id = fields.Many2one('brian.conversacion', string='Conversación activa', ondelete='set null')
    ultimo_update = fields.Integer(readonly=True)
    # La versión del menú de botones que ya le llegó a este chat (``_menu_version``; el menú lo arma
    # ``dcasa_conversaciones``). 0: ninguno.
    menu_version = fields.Integer('Versión del menú que tiene', default=0, readonly=True)

    _chat_unico = models.Constraint('unique(chat_id)', 'Ese chat de Telegram ya está vinculado.')

    # ------------------------------------------------------------------
    # Configuración
    # ------------------------------------------------------------------

    @api.model
    def _token(self):
        return os.environ.get('TELEGRAM_BOT_TOKEN') or \
            self.env['ir.config_parameter'].sudo().get_param('dcasa_brian.telegram_token') or ''

    @api.model
    def _secreto(self):
        return os.environ.get('BRIAN_TELEGRAM_SECRETO') or \
            self.env['ir.config_parameter'].sudo().get_param('dcasa_brian.telegram_secreto') or ''

    @api.model
    def _nombre_bot(self):
        bot = self.env['ir.config_parameter'].sudo().get_param('dcasa_brian.telegram_bot') or ''
        return f'@{bot}' if bot else 'el bot de Brian'

    # ------------------------------------------------------------------
    # API de Telegram
    # ------------------------------------------------------------------

    @api.model
    def _api(self, metodo, datos=None):
        """Llama a la API de bots. Devuelve ``result`` o ``None``; nunca registra el token."""
        token = self._token()
        if not token:
            _logger.warning('Brian/Telegram: falta TELEGRAM_BOT_TOKEN; no se envía %s.', metodo)
            return None
        try:
            respuesta = requests.post(f'{API_TELEGRAM}/bot{token}/{metodo}', json=datos or {}, timeout=TIMEOUT)
            cuerpo = respuesta.json()
        except (requests.RequestException, ValueError) as error:
            _logger.warning('Brian/Telegram: fallo al llamar %s (%s).', metodo, type(error).__name__)
            return None
        if not cuerpo.get('ok'):
            _logger.warning('Brian/Telegram: %s respondió %s: %s', metodo, respuesta.status_code,
                            cuerpo.get('description'))
            return None
        return cuerpo.get('result')

    @api.model
    def _chats_permitidos(self):
        """Los chats a los que Brian atiende: el conjunto de ids de ``BRIAN_TELEGRAM_CHATS`` (o del parámetro
        ``dcasa_brian.telegram_chats``), o ``None`` si no hay lista (Brian atiende como siempre). Una lista con texto
        pero sin un solo número (un error al escribirla) es un conjunto VACÍO: nadie, no «cualquiera»."""
        crudo = (os.environ.get('BRIAN_TELEGRAM_CHATS')
                 or self.env['ir.config_parameter'].sudo().get_param(CLAVE_CHATS) or '').strip()
        if not crudo:
            return None
        return set(re.findall(r'-?\d+', crudo))

    @api.model
    def _chat_permitido(self, chat_id):
        permitidos = self._chats_permitidos()
        return permitidos is None or str(chat_id) in permitidos

    @api.model
    def _empresa(self):
        """El nombre con que se presenta Brian: el de la compañía (Baby Caleb Panamá), nunca escrito a mano."""
        return (self.env.company.name or '').strip() or 'la empresa'

    @api.model
    def _enviar(self, chat_id, texto, botones=None, teclado=None):
        """Texto plano (sin parse_mode: nada que escapar), partido en trozos de 4096.

        ``botones``: los del mensaje (``inline_keyboard``). ``teclado``: el menú fijo de abajo del chat (filas de
        ``{'text': …}``, ``_teclado``); se queda puesto hasta que llegue otro. Un mensaje lleva uno u otro, nunca
        los dos (Telegram admite un solo ``reply_markup``): con botones, el teclado no se manda.

        Con lista de chats permitidos, a un chat que no está en ella no se le manda nada."""
        if not self._chat_permitido(chat_id):
            _logger.info('Brian/Telegram: no se envía a un chat que no está en la lista de permitidos.')
            return None
        trozos = partir_texto(texto)
        resultado = None
        for i, trozo in enumerate(trozos):
            datos = {'chat_id': chat_id, 'text': trozo, 'disable_web_page_preview': True}
            if i == len(trozos) - 1:
                if botones:
                    datos['reply_markup'] = {'inline_keyboard': botones}
                elif teclado:
                    datos['reply_markup'] = {'keyboard': teclado, 'resize_keyboard': True, 'is_persistent': True}
            resultado = self._api('sendMessage', datos)
        return resultado

    # ------------------------------------------------------------------
    # El menú fijo (puntos de extensión: lo arma ``dcasa_conversaciones``)
    # ------------------------------------------------------------------

    @api.model
    def _teclado(self):
        """PUNTO DE EXTENSIÓN. Las filas del menú fijo de abajo del chat (``[[{'text': …}, …], …]``), o ``None``:
        sin menú, Brian funciona como siempre (solo se le escribe)."""
        return None

    @api.model
    def _menu_version(self):
        """PUNTO DE EXTENSIÓN. La versión del menú: cuando sube, le llega otra vez a cada chat vinculado."""
        return 0

    @api.model
    def _ayuda(self):
        """PUNTO DE EXTENSIÓN. El texto de /ayuda (y del saludo al vincularse)."""
        return AYUDA.format(empresa=self._empresa())

    @api.model
    def _descargar(self, file_id):
        """Descarga un archivo del bot (getFile). Devuelve bytes o None."""
        info = self._api('getFile', {'file_id': file_id})
        if not info or not info.get('file_path'):
            return None
        if (info.get('file_size') or 0) > MAX_ADJUNTO:
            return None
        try:
            respuesta = requests.get(f'{API_TELEGRAM}/file/bot{self._token()}/{info["file_path"]}',
                                     timeout=TIMEOUT)
        except requests.RequestException as error:
            _logger.warning('Brian/Telegram: no se pudo descargar un archivo (%s).', type(error).__name__)
            return None
        if respuesta.status_code != 200 or len(respuesta.content) > MAX_ADJUNTO:
            return None
        return respuesta.content

    @staticmethod
    def _botones(accion_id):
        """Permitir / Rechazar, nada más: no existe «Siempre» (decisión de seguridad: cada acción
        sensible se aprueba una por una, también en Telegram)."""
        return [[{'text': 'Permitir', 'callback_data': f'brian:c:{accion_id}'},
                 {'text': 'Rechazar', 'callback_data': f'brian:r:{accion_id}'}]]

    @staticmethod
    def _texto_detalle(detalle):
        """«Detalle exacto» de la tarjeta, en texto plano para Telegram."""
        lineas = [f'• {d.get("etiqueta")}: {d.get("valor")}' for d in detalle or () if d.get('valor')]
        return ('\n\nDetalle exacto de lo que voy a hacer:\n' + '\n'.join(lineas)) if lineas else ''

    @api.model
    def _detalle_de_accion(self, accion_id):
        from .conversacion import _detalle_accion
        accion = self.env['brian.accion'].sudo().browse(int(accion_id)).exists()
        return _detalle_accion(accion) if accion else []

    # ------------------------------------------------------------------
    # Vincular (panel)
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def generar_codigo(self):
        """Código de un solo uso para el usuario actual. Invalida los anteriores."""
        usuario = self.env.user
        if usuario._is_public() or not usuario._is_internal():
            raise UserError(self.env._('Solo los usuarios internos pueden vincular Telegram.'))
        Codigo = self.env['brian.telegram.codigo'].sudo()
        Codigo.search([('user_id', '=', usuario.id), ('usado', '=', False)]).write({'usado': True})
        codigo = f'{secrets.randbelow(10 ** 6):06d}'
        Codigo.create({
            'user_id': usuario.id,
            'codigo_hash': Codigo._hash(codigo),
            'vence': fields.Datetime.now() + VIGENCIA_CODIGO,
        })
        return codigo

    def action_vincular(self):
        # Sin @api.model a propósito: un botón de la cabecera de una lista llama con [ids de las filas marcadas]
        # (vacía si no hay ninguna) y un método @api.model no los acepta (TypeError). «self» puede venir vacío o no.
        codigo = self.generar_codigo()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._('Vincular Telegram'),
                'message': self.env._('Envía «/vincular %(codigo)s» a %(bot)s en Telegram. '
                                      'El código vence en 10 minutos y sirve una sola vez.',
                                      codigo=codigo, bot=self._nombre_bot()),
                'sticky': True,
                'type': 'info',
            },
        }

    def action_desvincular(self):
        for enlace in self:
            if enlace.user_id != self.env.user and not self.env.user.has_group('base.group_system'):
                raise UserError(self.env._('Solo puedes desvincular tus propios chats.'))
        self.sudo().write({'activo': False, 'conversacion_id': False})
        return True

    def action_registrar_webhook(self):
        """setWebhook con la URL pública (web.base.url) y el secreto. Solo administradores.

        Botón de la cabecera de la lista: sin @api.model (ver ``action_vincular``).
        """
        if not self.env.user.has_group('base.group_system'):
            raise UserError(self.env._('Solo un administrador puede registrar el webhook.'))
        if not self._token():
            raise UserError(self.env._('Falta TELEGRAM_BOT_TOKEN (secreto de Cloudflare) o el parámetro '
                                       'dcasa_brian.telegram_token.'))
        Parametros = self.env['ir.config_parameter'].sudo()
        secreto = self._secreto()
        if not secreto:
            secreto = secrets.token_urlsafe(32)
            Parametros.set_param('dcasa_brian.telegram_secreto', secreto)
        base = (Parametros.get_param('web.base.url') or '').rstrip('/')
        if not base.startswith('https://'):
            raise UserError(self.env._('Telegram exige HTTPS: revisa el parámetro web.base.url (%s).', base))
        resultado = self._api('setWebhook', {
            'url': f'{base}/brian/telegram/{secreto}',
            'secret_token': secreto,
            'allowed_updates': ['message', 'callback_query'],
        })
        if resultado is None:
            raise UserError(self.env._('Telegram no aceptó el webhook; revisa el token y el registro del servidor.'))
        yo = self._api('getMe') or {}
        if yo.get('username'):
            Parametros.set_param('dcasa_brian.telegram_bot', yo['username'])
        mensaje = self.env._('Webhook registrado en %s/brian/telegram/…', base)
        permitidos = self._chats_permitidos()
        if permitidos is None:
            # Sin lista, cualquiera que encuentre el bot recibe las instrucciones para vincularse (y puede intentar un
            # código): se avisa con todas las letras para que la dueña ponga el chat del jefe.
            mensaje += ' ' + self.env._('ATENCIÓN: no hay lista de chats permitidos. Pon el ID del jefe en '
                                        'BRIAN_TELEGRAM_CHATS (Cloudflare) para que Brian solo le responda a él.')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Telegram', 'type': 'success' if permitidos is not None else 'warning',
                       'message': mensaje, 'sticky': permitidos is None},
        }

    # ------------------------------------------------------------------
    # Aviso fuera de banda (MCP → Telegram)
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def notificar_confirmacion(self, usuario, accion_id, resumen, origen='MCP'):
        """Si el usuario tiene Telegram vinculado, le manda la acción sensible con botones."""
        enlaces = self.sudo().search([('user_id', '=', usuario.id), ('activo', '=', True)])
        detalle = self._texto_detalle(self._detalle_de_accion(accion_id)) if enlaces else ''
        for enlace in enlaces:
            self._enviar(enlace.chat_id,
                         f'Brian ({origen}) quiere hacer algo que necesita tu permiso:\n\n{resumen}{detalle}',
                         botones=self._botones(accion_id))
        return bool(enlaces)

    @api.private
    @api.model
    def notificar_confirmacion_de_agente(self, agente, accion_id, resumen):
        """La acción sensible de un agente de IA espera a una PERSONA: se le manda, con los botones Permitir /
        Rechazar, a cada chat vinculado de quien puede confirmarla (``_brian_puede_confirmar_agentes``: Gerencia,
        administradores), nunca a otro agente ni al propio agente. Devuelve si salió a alguien."""
        enlaces = self.sudo().search([('activo', '=', True), ('user_id', '!=', agente.id)]).filtered(
            lambda e: e.user_id.active and e.user_id._brian_puede_confirmar_agentes())
        propio = resumen.startswith(PREGUNTA_DE_AGENTE)   # la herramienta ya armó el texto entero, en voz del agente
        detalle = self._texto_detalle(self._detalle_de_accion(accion_id)) if enlaces and not propio else ''
        for enlace in enlaces:
            texto = resumen if propio else (f'El agente de IA «{agente.name}» quiere hacer algo que necesita su '
                                            f'permiso:\n\n{resumen}{detalle}')
            self._enviar(enlace.chat_id, texto, botones=self._botones(accion_id))
        return bool(enlaces)

    # ------------------------------------------------------------------
    # Webhook
    # ------------------------------------------------------------------

    @api.model
    def _procesar_update(self, update):
        """Punto de entrada del webhook (se llama con superusuario; cada acción baja al usuario).

        Privado: por RPC cualquiera podría inventar un update y hablar como otro usuario vinculado.
        """
        # La lista de chats permitidos manda antes que todo: de otro chat no se responde NADA (ni instrucciones, ni
        # «/vincular», ni botones) y no se toca la base.
        if not self._chat_permitido(self._chat_del_update(update)):
            _logger.info('Brian/Telegram: mensaje ignorado de un chat que no está en la lista de permitidos.')
            return False
        if update.get('callback_query'):
            return self._procesar_callback(update['callback_query'], update.get('update_id'))
        mensaje = update.get('message')
        if not mensaje:
            return False
        chat = mensaje.get('chat') or {}
        if chat.get('type') != 'private' or not chat.get('id'):
            return False
        chat_id = str(chat['id'])
        texto = (mensaje.get('text') or mensaje.get('caption') or '').strip()
        enlace = self._enlace_vigente(chat_id)

        comando, _, resto = texto.partition(' ')
        comando = comando.split('@')[0].lower() if texto.startswith('/') else ''
        if comando == '/miid':
            return self._enviar(chat_id, f'Tu chat id es: {chat_id}')
        if comando == '/vincular':
            return self._vincular(chat_id, resto.strip(), mensaje.get('from') or {})
        if not enlace:
            return self._enviar(chat_id, INSTRUCCIONES_VINCULAR.format(empresa=self._empresa()))
        if not enlace._reclamar_update(update.get('update_id')):
            return False   # reintento de Telegram: ya procesado (o lo está procesando otra petición)
        if _limitar(_mensajes, chat_id, MAX_MENSAJES_MINUTO, 60):
            return self._enviar(chat_id, 'Vas muy rápido. Espera un minuto y vuelve a escribirme.')
        if comando in ('/start', '/ayuda', '/help'):
            enlace.sudo().menu_version = self._menu_version()
            return self._enviar(chat_id, f'Hola, {enlace.user_id.name}. {self._ayuda()}', teclado=self._teclado())
        if comando == '/nuevo':
            enlace.conversacion_id = False
            return self._enviar(chat_id, 'Listo, empezamos una conversación nueva.')
        if comando == '/desvincular':
            enlace.write({'activo': False, 'conversacion_id': False})
            return self._enviar(chat_id, 'Este chat quedó desvinculado. Para volver, pide un código nuevo en el panel.')
        return enlace._conversar(texto, mensaje)

    def _reclamar_update(self, update_id):
        """Se queda con el update ANTES de pensar: un solo ``UPDATE … WHERE ultimo_update < id`` (atómico). Antes se
        anotaba con el ORM, que lo escribe recién al final: dos entregas del mismo update (Telegram reintenta si
        tardamos) pasaban las dos el filtro y Brian contestaba dos veces. Ahora la segunda espera a que termine la
        primera y no encuentra nada que reclamar (si chocan, el controlador deja que Odoo repita la petición). Sin
        ``update_id`` no hay con qué comparar: se procesa."""
        self.ensure_one()
        if isinstance(update_id, bool) or not isinstance(update_id, int) or update_id <= 0:
            return True
        self.flush_recordset(['ultimo_update'])
        self.env.cr.execute("""
            UPDATE brian_telegram_enlace SET ultimo_update = %s
             WHERE id = %s AND COALESCE(ultimo_update, 0) < %s
         RETURNING id""", [update_id, self.id, update_id])
        reclamado = bool(self.env.cr.fetchone())
        self.invalidate_recordset(['ultimo_update'])
        return reclamado

    @staticmethod
    def _chat_del_update(update):
        """El id del chat de donde viene el update (mensaje o botón), como texto; vacío si no trae."""
        mensaje = (update.get('callback_query') or {}).get('message') if update.get('callback_query') \
            else update.get('message')
        return str(((mensaje or {}).get('chat') or {}).get('id') or '')

    def _vincular(self, chat_id, codigo, remitente):
        if _limitar(_intentos, chat_id, MAX_INTENTOS, VIGENCIA_CODIGO.total_seconds()):
            return self._enviar(chat_id, 'Demasiados intentos. Espera unos minutos y pide un código nuevo en el panel.')
        if not re.fullmatch(r'\d{6}', codigo or ''):
            return self._enviar(chat_id, 'Envía el código así: /vincular 123456')
        Codigo = self.env['brian.telegram.codigo'].sudo()
        registro = Codigo.search([('codigo_hash', '=', Codigo._hash(codigo)), ('usado', '=', False)], limit=1)
        if not registro or registro.vence < fields.Datetime.now():
            return self._enviar(chat_id, 'Ese código no es válido o ya venció. Pide uno nuevo en el panel '
                                         '(Mis preferencias → Vincular Telegram).')
        registro.usado = True
        usuario = registro.user_id
        if not usuario.active or not usuario._is_internal():
            return self._enviar(chat_id, 'Ese usuario no puede usar Brian.')
        nombre = ' '.join(filter(None, [remitente.get('first_name'), remitente.get('last_name')]))
        if remitente.get('username'):
            nombre = f'{nombre} (@{remitente["username"]})'.strip()
        valores = {'user_id': usuario.id, 'nombre': nombre or chat_id, 'activo': True,
                   'fecha': fields.Datetime.now(), 'conversacion_id': False, 'menu_version': self._menu_version()}
        enlace = self.sudo().search([('chat_id', '=', chat_id)], limit=1)
        if enlace:
            enlace.write(valores)
        else:
            self.sudo().create(dict(valores, chat_id=chat_id))
        with _candado:
            _intentos.pop(chat_id, None)
        return self._enviar(chat_id, f'Listo, {usuario.name}: este chat quedó vinculado a su usuario. '
                                            f'{self._ayuda()}', teclado=self._teclado())

    def _enlace_vigente(self, chat_id):
        """El enlace activo del chat, o vacío. Si la persona ya no puede usar Brian (usuario archivado, o ya no es
        interno) el enlace se apaga aquí mismo: vincular se revisa una vez, pero el chat sigue vivo meses."""
        enlace = self.sudo().search([('chat_id', '=', chat_id), ('activo', '=', True)], limit=1)
        if enlace and not (enlace.user_id.active and enlace.user_id._is_internal()):
            enlace.activo = False
            return self.browse()
        return enlace

    def _como_usuario(self):
        usuario = self.user_id
        return self.with_user(usuario).with_context(lang=usuario.lang, tz=usuario.tz)

    def _conversacion(self):
        """La conversación activa del chat (como el usuario); crea una si no hay."""
        self.ensure_one()
        Conversacion = self._como_usuario().env['brian.conversacion']
        conversacion = Conversacion.browse(self.conversacion_id.id).exists() if self.conversacion_id else Conversacion
        if not conversacion:
            conversacion = Conversacion.browse(Conversacion.nueva(canal='telegram')['id'])
            self.sudo().conversacion_id = conversacion.id
        return conversacion

    def _adjuntos(self, mensaje, conversacion):
        """Fotos y documentos del mensaje → ir.attachment (en la base, como el usuario)."""
        archivos = []
        if mensaje.get('photo'):
            foto = max(mensaje['photo'], key=lambda f: f.get('file_size') or f.get('width', 0))
            archivos.append((foto['file_id'], f'foto_{mensaje.get("message_id", "")}.jpg', 'image/jpeg'))
        if mensaje.get('document'):
            doc = mensaje['document']
            archivos.append((doc['file_id'], doc.get('file_name') or 'documento', doc.get('mime_type')))
        ids = []
        for file_id, nombre, mimetype in archivos:
            contenido = self._descargar(file_id)
            if contenido is None:
                continue
            valores = {'name': nombre, 'raw': contenido, 'res_model': 'brian.conversacion',
                       'res_id': conversacion.id}
            if mimetype:
                valores['mimetype'] = mimetype
            ids.append(conversacion.env['ir.attachment'].create(valores).id)
        return ids, len(archivos) - len(ids)

    def _conversar(self, texto, mensaje):
        self.ensure_one()
        self._api('sendChatAction', {'chat_id': self.chat_id, 'action': 'typing'})
        conversacion = self._conversacion()
        adjunto_ids, fallidos = self._adjuntos(mensaje, conversacion)
        if fallidos:
            self._enviar(self.chat_id, 'No pude descargar uno de los archivos (máximo 10 MB).')
        if not texto and not adjunto_ids:
            return self._enviar(self.chat_id, 'Por ahora entiendo texto, fotos y documentos.')
        citado = self._citado_del_bot(mensaje)
        if citado:
            conversacion._nota_de_cita(citado)
        resultado = conversacion.enviar(texto or 'Te mando este archivo.', adjunto_ids=adjunto_ids)
        return self._responder(resultado)

    @staticmethod
    def _citado_del_bot(mensaje):
        """El texto del mensaje del bot al que la persona respondió con «Responder» de Telegram (vacío si no respondió
        a uno del bot). Las respuestas a un aviso de un cliente no llegan aquí: las toma la consola de Juan
        (``dcasa_conversaciones``) para escribirle al cliente."""
        previo = mensaje.get('reply_to_message') or {}
        if not (previo.get('from') or {}).get('is_bot'):
            return ''
        return (previo.get('text') or previo.get('caption') or '').strip()

    def _responder(self, resultado, ignorar_accion=None):
        """Manda a Telegram lo nuevo de Brian: la respuesta FINAL del turno y las tarjetas que piden permiso.

        Lo que Brian escribe en un paso intermedio (un texto junto a una herramienta, «Déjeme revisar…») no sale: por
        Telegram llegaba como otro mensaje y parecía que contestaba dos veces (producción, 2026-12-02: «Dale, te aviso
        solo si se da la compra.» y «Dale, quedamos así…»). Queda en el historial del panel. El error del turno no se
        repite si ya es el texto que salió. ``ignorar_accion``: la tarjeta ya respondida (tras confirmar, ``mensajes``
        trae de nuevo el mensaje viejo que la contenía)."""
        suyos = []
        for mensaje in resultado.get('mensajes') or []:
            confirmacion = mensaje.get('confirmacion')
            if mensaje.get('rol') != 'assistant' or (
                    ignorar_accion and confirmacion and confirmacion.get('accion_id') == ignorar_accion):
                continue
            suyos.append(mensaje)
        con_texto = [i for i, m in enumerate(suyos) if (m.get('texto') or '').strip()]
        final = con_texto[-1] if con_texto else None
        enviados, ultimo = False, ''
        for indice, mensaje in enumerate(suyos):
            confirmacion = mensaje.get('confirmacion')
            texto = (mensaje.get('texto') or '').strip()
            if confirmacion and confirmacion.get('estado') == 'por_confirmar':
                previo = f'{texto}\n\n' if texto else ''
                detalle = self._texto_detalle(confirmacion.get('detalle'))
                self._enviar(self.chat_id,
                             f'{previo}Necesito tu permiso:\n\n{confirmacion.get("resumen") or ""}{detalle}',
                             botones=self._botones(confirmacion['accion_id']))
                enviados = True
            elif indice == final:
                self._enviar(self.chat_id, mensaje['texto'])
                enviados, ultimo = True, texto
        error = (resultado.get('error') or '').strip() if not resultado.get('ok') else ''
        if error and error != ultimo:
            self._enviar(self.chat_id, resultado['error'])
            enviados = True
        return enviados

    def _anotar_aviso(self, texto, referencia=''):
        """Un aviso automático que acaba de salir por este chat (los de Juan) queda como nota oculta en la conversación
        activa de Brian: si la persona escribe un mensaje suelto después («¿cómo sabes que vive allá?»), Brian sabe de
        qué le habla (producción, 2026-12-02: contestó «yo no te mencioné eso»). Ver ``_nota_de_aviso``.

        Nunca falla ni espera: si no hay conversación activa se abre una, salvo que el chat esté ocupado en ese momento
        (Brian pensando la respuesta de otro mensaje): entonces este aviso no se anota. Devuelve si quedó anotado."""
        self.ensure_one()
        # Lo pendiente de quien avisa se escribe antes del savepoint: si eso choca con otra petición, el error sube (y
        # Odoo repite la petición) en vez de tragárselo aquí con la transacción ya rota.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                yo = self._como_usuario()
                conversacion = yo.env['brian.conversacion'].browse(self.sudo().conversacion_id.id).exists()
                if not conversacion:
                    self.env.cr.execute('SELECT id FROM brian_telegram_enlace WHERE id = %s '
                                        'FOR NO KEY UPDATE SKIP LOCKED', [self.id])
                    if not self.env.cr.fetchone():
                        return False
                    conversacion = self._conversacion()
                conversacion._nota_de_aviso(texto, referencia)
        except Exception:  # noqa: BLE001 — anotar es un extra: el aviso ya salió
            _logger.warning('Brian/Telegram: no se pudo anotar un aviso en la conversación del chat %s.', self.id,
                            exc_info=True)
            return False
        return True

    def _procesar_callback(self, callback, update_id=None):
        mensaje = callback.get('message') or {}
        chat = mensaje.get('chat') or {}
        chat_id = str(chat.get('id') or '')
        self._api('answerCallbackQuery', {'callback_query_id': callback.get('id')})
        if chat.get('type') != 'private' or str((callback.get('from') or {}).get('id')) != chat_id:
            return False
        enlace = self._enlace_vigente(chat_id)
        coincide = re.fullmatch(r'brian:([cr]):(\d+)', callback.get('data') or '')
        if not enlace or not coincide:
            return False
        if mensaje.get('message_id'):
            self._api('editMessageReplyMarkup', {'chat_id': chat_id, 'message_id': mensaje['message_id'],
                                                 'reply_markup': {'inline_keyboard': []}})
        confirmar, accion_id = coincide.group(1) == 'c', int(coincide.group(2))
        yo = enlace._como_usuario()
        accion = yo.env['brian.accion'].sudo().browse(accion_id).exists()
        if accion and accion.create_uid != enlace.user_id and accion.create_uid._brian_es_agente():
            return self._decidir_de_agente(yo, chat_id, accion, confirmar)
        if not accion or accion.create_uid != enlace.user_id:
            return self._enviar(chat_id, 'Esa acción ya no está pendiente de confirmación.')
        conversacion = accion.conversacion_id if 'conversacion_id' in accion._fields else False
        if conversacion:
            Conversacion = yo.env['brian.conversacion'].browse(conversacion.id)
            resultado = Conversacion.confirmar_accion(accion_id) if confirmar else \
                Conversacion.rechazar_accion(accion_id)
            if not enlace._responder(resultado, ignorar_accion=accion_id):
                enlace._enviar(chat_id, 'Listo.' if confirmar else 'Cancelado.')
            return True
        # Acción sin conversación (propuesta desde MCP o preparada por el sistema para esta persona).
        Herramientas = yo.env['brian.herramientas']
        if accion.estado != 'por_confirmar':
            return self._enviar(chat_id, 'Esa acción ya no está pendiente de confirmación.')
        if accion.canal not in ('mcp', 'sistema'):
            # Nació en una conversación que ya se borró: no se ejecuta, se cierra.
            Herramientas.rechazar(accion_id)
            return self._enviar(chat_id, 'Esa conversación se borró, así que la acción quedó cancelada.')
        if not confirmar:
            Herramientas.rechazar(accion_id)
            return self._enviar(chat_id, 'Cancelado: no se hizo nada.')
        resultado = Herramientas.confirmar(accion_id)
        if resultado.get('ok'):
            return self._enviar(chat_id, 'Listo, hecho.')
        return self._enviar(chat_id, f'No se pudo: {resultado.get("error")}')

    def _decidir_de_agente(self, yo, chat_id, accion, confirmar):
        """Una persona (ya vinculada a este chat) permite o rechaza la acción sensible de un agente de IA. Las reglas
        (quién puede, que no sea el propio agente, que siga pendiente) las pone ``confirmar_de_agente``."""
        Herramientas = yo.env['brian.herramientas']
        if not confirmar:
            resultado = Herramientas.rechazar_de_agente(accion.id)
            return self._enviar(chat_id, 'Cancelado: no se hizo nada.' if resultado.get('ok')
                                else resultado.get('error') or 'No se pudo.')
        resultado = Herramientas.confirmar_de_agente(accion.id)
        if resultado.get('ok'):
            return self._enviar(chat_id, 'Listo, hecho. Quedó anotado que usted lo permitió.')
        return self._enviar(chat_id, f'No se pudo: {resultado.get("error")}')


class ResUsers(models.Model):
    _inherit = 'res.users'

    def action_dcasa_brian_vincular_telegram(self):
        if self and self != self.env.user:
            raise UserError(self.env._('Solo puedes vincular tu propio Telegram: hazlo desde tu perfil.'))
        return self.env['brian.telegram.enlace'].action_vincular()

    def write(self, vals):
        resultado = super().write(vals)
        if vals.get('active') is False:
            # Quien sale de la empresa pierde su chat de Telegram en el acto (los permisos los trae el usuario).
            self.env['brian.telegram.enlace'].sudo().search(
                [('user_id', 'in', self.ids), ('activo', '=', True)]).write({'activo': False})
        return resultado
