"""Telegram con botones (Lote B, el dueño, 2026-12-09: «la dueña está esperando hace rato eso y no quiere complicarse
la vida»).

Abajo del chat de Brian queda un **menú fijo** con seis botones grandes (el teclado de Telegram, que no se esconde):

* **💰 Pagos por revisar**: los comprobantes que esperan (``dcasa.pago.validacion`` por validar), uno por mensaje, con
  la clienta, la venta, cuánto se factura y los botones **✅ Pago correcto** / **❌ No llegó** (los mismos del aviso,
  ``juan:p`` / ``juan:n``, y solo a quien puede validar). Ese mensaje queda anotado como una salida más del aviso: si
  el pago se resuelve en otro lado (la pantalla, Brian, otro teléfono), también se contesta ahí.
* **💬 Clientas esperando**: las conversaciones con una persona en las que la clienta escribió último (hasta 24 horas),
  cada una con **Atender** / **Que siga Caleb** y el pie para contestarle respondiendo a ese mensaje (como los avisos).
* **📦 Por despachar**: lo del panel de Bodega (``entregas_por_despachar``), con un botón a la página del motorizado
  cuando la venta va a domicilio (``_menu_boton_de_ruta``, lo pone ``dcasa_ubicacion``).
* **📊 Ventas de hoy**: ``reporte_del_dia``, en corto.
* **📋 Pendientes de hoy**: ``pendientes_de_hoy`` y, arriba, cuántos pagos y clientas esperan.
* **❓ Ayuda**: qué hace cada botón.

Los botones **no pasan por la IA**: contestan al instante, no cuestan y corren COMO LA PERSONA, por las mismas
herramientas de Brian que usa el MCP (``brian.herramientas.ejecutar``: su política, sus grupos y su registro) o con los
permisos de la pantalla de Conversaciones. Todo lo de este menú ya se puede hacer por el MCP:
``comprobantes_pendientes`` y ``validar_pago_y_facturar`` / ``pago_no_llego``, ``resumen_de_conversaciones``,
``entregas_por_despachar``, ``reporte_del_dia`` y ``pendientes_de_hoy``. Lo que se escribe a mano sigue yendo a Brian
como siempre.

También son comandos (``/menu``, ``/pagos``, ``/clientas``, ``/despachar``, ``/ventas``, ``/pendientes``), en el botón
«Menú» de Telegram (``setMyCommands``).

El menú le llega solo a cada chat vinculado: el mantenimiento de cada 5 minutos se lo manda una vez por versión
(``MENU_VERSION``), y también sale al vincularse y con /start, /ayuda o /menu.
"""
import logging
import re
import unicodedata
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .avisos_texto import armar
from .conversacion import HORAS_MAXIMAS_DE_ESPERA_AVISADA, PIE_DE_AVISO
from .conversacion_noche import MAX_TEXTO_DE_BOTON
from .pago_validacion import puede_validar

_logger = logging.getLogger(__name__)

# Súbela cuando cambien los botones: el menú nuevo les llega solo a todos los chats vinculados.
MENU_VERSION = 1
CLAVE_COMANDOS = 'dcasa_conversaciones.telegram_comandos_version'
MAX_PAGOS = 5
MAX_CLIENTAS = 5
MAX_ENTREGAS = 8
MAX_REPARTO = 20          # chats por vuelta del mantenimiento
MAX_TEXTO_DEL_MENU = 40   # un botón del menú es corto: un mensaje largo nunca se toma por uno

BOTONES = [
    ('pagos', '💰 Pagos por revisar'),
    ('clientas', '💬 Clientas esperando'),
    ('despachar', '📦 Por despachar'),
    ('ventas', '📊 Ventas de hoy'),
    ('pendientes', '📋 Pendientes de hoy'),
    ('ayuda', '❓ Ayuda'),
]
COMANDOS = {'/menu': 'menu', '/pagos': 'pagos', '/clientas': 'clientas', '/despachar': 'despachar',
            '/ventas': 'ventas', '/pendientes': 'pendientes'}
# Los del botón «Menú» de Telegram (``setMyCommands``): /ayuda, /nuevo y /desvincular los atiende Brian.
COMANDOS_DE_TELEGRAM = [
    ('menu', 'Ver los botones'),
    ('pagos', 'Pagos por revisar'),
    ('clientas', 'Clientas esperando'),
    ('despachar', 'Entregas por despachar'),
    ('ventas', 'Ventas de hoy'),
    ('pendientes', 'Pendientes de hoy'),
    ('nuevo', 'Empezar una conversación nueva con Brian'),
    ('ayuda', 'Qué hace cada botón'),
]


def normalizar(texto):
    """«💰 Pagos por revisar» → «pagos por revisar»: sin emojis, tildes, mayúsculas ni signos."""
    texto = unicodedata.normalize('NFKD', str(texto or '')).lower()
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', texto))


POR_TEXTO = {normalizar(etiqueta): clave for clave, etiqueta in BOTONES}
POR_TEXTO['menu'] = 'menu'


def recortar(texto, maximo=MAX_TEXTO_DE_BOTON):
    return texto if len(texto) <= maximo else f'{texto[:maximo - 1]}…'


class BrianTelegramEnlaceMenu(models.Model):
    _inherit = 'brian.telegram.enlace'

    # ------------------------------------------------------------------
    # El menú (los puntos de extensión de Brian)
    # ------------------------------------------------------------------

    @api.model
    def _teclado(self):
        etiquetas = [etiqueta for _clave, etiqueta in BOTONES]
        return [[{'text': uno}, {'text': otro}] for uno, otro in zip(etiquetas[::2], etiquetas[1::2], strict=True)]

    @api.model
    def _menu_version(self):
        return MENU_VERSION

    @api.model
    def _ayuda(self):
        asistente = self.env['dcasa.juan.ajustes']._nombre_ante_el_equipo()
        return '\n\n'.join([
            f'Soy Brian, el asistente de {self._empresa()}. Abajo tiene los botones para lo de todos los días:',
            '💰 Pagos por revisar: los comprobantes que esperan. Mire primero que el dinero esté en la cuenta y '
            'toque «✅ Pago correcto» (confirma la venta, la factura y le manda el comprobante a la clienta) o '
            '«❌ No llegó». (Solo Caja o Gerencia.)',
            f'💬 Clientas esperando: las que escribieron y nadie les ha contestado. «Atender» la toma usted; «Que siga '
            f'{asistente}» se la devuelve al asistente. Para contestarle, responda a ese mensaje.',
            '📦 Por despachar: lo que falta entregar, con la dirección para el motorizado.',
            '📊 Ventas de hoy: cuánto se vendió y se cobró.',
            '📋 Pendientes de hoy: todo lo que espera, en una lista.',
            'También puede escribirme lo que necesite, como siempre (por ejemplo: «¿cómo van las ventas de hoy?») o '
            'mandarme una foto o un documento.',
            'Comandos: /menu (volver a ver los botones), /nuevo (empezar una conversación nueva), /desvincular '
            '(desconectar este chat).',
        ])

    # ------------------------------------------------------------------
    # Cuándo un mensaje es un botón
    # ------------------------------------------------------------------

    @staticmethod
    def _clave_del_menu(texto, mensaje):
        """La clave del botón o comando del menú que trae el mensaje, o ``None`` (va a Brian como siempre). Una
        respuesta a un aviso o un mensaje con archivo nunca es un botón."""
        if mensaje.get('reply_to_message') or mensaje.get('photo') or mensaje.get('document'):
            return None
        texto = (texto or '').strip()
        if texto.startswith('/'):
            return COMANDOS.get(texto.split()[0].split('@')[0].lower())
        if not texto or len(texto) > MAX_TEXTO_DEL_MENU:
            return None
        return POR_TEXTO.get(normalizar(texto))

    def _conversar(self, texto, mensaje):
        clave = self._clave_del_menu(texto, mensaje)
        if not clave:
            return super()._conversar(texto, mensaje)
        self.ensure_one()
        return self._menu(clave)

    def _menu(self, clave):
        """Contesta un botón. Nunca falla: si algo se rompe, se dice en palabras y lo demás sigue."""
        self.ensure_one()
        self._api('sendChatAction', {'chat_id': self.chat_id, 'action': 'typing'})
        try:
            with self.env.cr.savepoint():
                return getattr(self, f'_menu_{clave}')()
        except (AccessError, UserError) as error:
            return self._enviar(self.chat_id, error.args[0] if error.args else str(error))
        except Exception:  # noqa: BLE001 — un botón nunca tumba el chat
            _logger.exception('Telegram: falló el botón «%s» del chat %s', clave, self.id)
            return self._enviar(self.chat_id, 'No pude traer eso ahora. Inténtelo otra vez en un momento o '
                                              'pregúntele a Brian con sus palabras.')

    def _menu_herramienta(self, nombre, argumentos=None):
        """Los datos de una herramienta de Brian, como la persona (con su política y su registro). Si no puede o
        falla, ``UserError`` con el porqué (se le dice tal cual)."""
        resultado = self._como_usuario().env['brian.herramientas'].ejecutar(nombre, argumentos or {},
                                                                              canal='telegram')
        if not resultado.get('ok'):
            raise UserError(resultado.get('error') or 'No se pudo.')
        return resultado['datos']

    # ------------------------------------------------------------------
    # Los botones
    # ------------------------------------------------------------------

    def _menu_menu(self):
        self.sudo().menu_version = MENU_VERSION
        return self._enviar(self.chat_id, 'Aquí tiene los botones 👇 Toque «❓ Ayuda» para ver qué hace cada uno.',
                            teclado=self._teclado())

    def _menu_ayuda(self):
        self.sudo().menu_version = MENU_VERSION
        return self._enviar(self.chat_id, self._ayuda(), teclado=self._teclado())

    def _menu_pagos_pendientes(self):
        """Los comprobantes por validar que la persona puede ver (``None`` si no puede ver ninguno)."""
        Validacion = self._como_usuario().env['dcasa.pago.validacion']
        if not Validacion.has_access('read'):
            return None
        return Validacion.search([('estado', '=', 'pendiente')], order='id')

    def _menu_pagos(self):
        pendientes = self._menu_pagos_pendientes()
        if pendientes is None:
            return self._enviar(self.chat_id, 'Los pagos los revisan Caja o Gerencia.')
        if not pendientes:
            return self._enviar(self.chat_id, '✅ No hay pagos por revisar.')
        valida = puede_validar(self.user_id)
        cuantos = len(pendientes)
        encabezado = f'💰 Pagos por revisar: {cuantos}.'
        encabezado += (' Mire primero que el dinero esté en la cuenta.' if valida else
                       ' Los confirma Caja o Gerencia: usted los ve, pero no le salen los botones.')
        self._enviar(self.chat_id, encabezado)
        ahora = fields.Datetime.now()
        Conversacion = self.env['dcasa.conversacion']
        for validacion in pendientes[:MAX_PAGOS]:
            fila = validacion.sudo()
            conv = fila.conversacion_id
            cliente = conv._aviso_cliente() if conv else (fila.partner_id.display_name or 'Sin cliente')
            canal = f' ({conv._aviso_canal()})' if conv else ''
            minutos = int((ahora - fila.create_date).total_seconds() // 60)
            texto = armar(
                f'💰 {cliente}{canal}',
                fila._texto_de_la_venta(),
                fila._linea_de_comprobantes(),
                f'Llegó hace {Conversacion._cuanto_tiempo(minutos)}.',
                f'\n{PIE_DE_AVISO % conv.id}' if conv else '')
            botones = fila._botones() if valida else None
            salio = self._enviar(self.chat_id, texto, botones=botones)
            # Una salida más del aviso: si se resuelve en otro lado, también se contesta en este mensaje.
            fila._anotar_salida(self.chat_id, salio, texto, botones)
        if cuantos > MAX_PAGOS:
            self._enviar(self.chat_id, f'…y {cuantos - MAX_PAGOS} más: resuelva estos y vuelva a tocar '
                                       '«💰 Pagos por revisar».')
        return True

    def _menu_clientas_esperando(self):
        """Las conversaciones con una persona en que la clienta escribió último (hasta 24 h), las más antiguas
        primero, que la persona puede ver (``None`` si no ve Conversaciones)."""
        Conversacion = self._como_usuario().env['dcasa.conversacion']
        if not Conversacion.has_access('read'):
            return None
        desde = fields.Datetime.now() - timedelta(hours=HORAS_MAXIMAS_DE_ESPERA_AVISADA)
        return Conversacion.search([('estado', '=', 'humano'), ('ultimo_mensaje_autor', '=', 'cliente'),
                                    ('ultimo_mensaje_cliente', '>=', desde)], order='ultimo_mensaje_cliente')

    def _menu_clientas(self):
        esperando = self._menu_clientas_esperando()
        if esperando is None:
            return self._enviar(self.chat_id, 'Las conversaciones con clientas las ve el equipo de ventas.')
        if not esperando:
            return self._enviar(self.chat_id, '✅ Ninguna clienta está esperando respuesta.')
        cuantas = len(esperando)
        self._enviar(self.chat_id, f'💬 Clientas esperando: {cuantas}. «Atender» la toma usted; para contestarle, '
                                   'responda a su mensaje.')
        ahora = fields.Datetime.now()
        for conv in esperando[:MAX_CLIENTAS]:
            fila = conv.sudo()
            minutos = int((ahora - fila.ultimo_mensaje_cliente).total_seconds() // 60)
            texto = armar(fila._texto_espera(minutos, para_quien_lo_tiene=fila.asignada_a == self.user_id),
                          f'\n{PIE_DE_AVISO % conv.id}')
            botones = [[{'text': 'Atender', 'callback_data': f'juan:t:{conv.id}'},
                        {'text': recortar(f'Que siga {fila._asistente()}'), 'callback_data': f'juan:d:{conv.id}'}]]
            self._enviar(self.chat_id, texto, botones=botones)
        if cuantas > MAX_CLIENTAS:
            self._enviar(self.chat_id, f'…y {cuantas - MAX_CLIENTAS} más en la pantalla de Conversaciones.')
        return True

    @api.model
    def _menu_boton_de_ruta(self, pedido):
        """PUNTO DE EXTENSIÓN. El botón con la página del motorizado de la venta ``pedido`` (su número), o ``None``.
        Lo pone ``dcasa_ubicacion``."""
        return None

    def _menu_despachar(self):
        datos = self._menu_herramienta('entregas_por_despachar', {'limite': MAX_ENTREGAS})
        if not datos['total_pendientes']:
            return self._enviar(self.chat_id, '✅ No hay entregas por despachar.')
        tipos = datos['por_tipo']
        partes = [f'{tipos["para_despachar_envio"]} de envío', f'{tipos["para_retirar_en_tienda"]} para retirar']
        if tipos['sin_definir']:
            partes.append(f'{tipos["sin_definir"]} sin definir')
        renglones = [f'📦 Por despachar: {datos["total_pendientes"]} ({", ".join(partes)}). '
                     f'Listas para salir: {datos["listas_para_salir"]}.']
        botones = []
        for numero, entrega in enumerate(datos['entregas'], 1):
            atrasada = ' · ⚠️ atrasada' if entrega.get('atrasada') else ''
            renglones.append(armar(
                f'\n{numero}. {entrega["cliente"]} · {entrega["pedido"] or entrega["entrega"]} · {entrega["como"]} · '
                f'{entrega["estado"]}',
                f'{entrega["productos"]}',
                f'{entrega["fecha"]}{atrasada}',
                entrega.get('pago', '')))
            boton = self._menu_boton_de_ruta(entrega['pedido']) if entrega.get('pedido') else None
            if boton:
                botones.append([{**boton, 'text': recortar(f'📍 {numero} · {entrega["cliente"]}')}])
        if datos.get('nota'):
            renglones.append(f'\n{datos["nota"]}')
        if botones:
            renglones.append('\n📍 Los botones abren la dirección para el motorizado (Waze, Google Maps y llamar).')
        return self._enviar(self.chat_id, '\n'.join(renglones), botones=botones or None)

    def _menu_ventas(self):
        datos = self._menu_herramienta('reporte_del_dia')
        renglones = [f'📊 Ventas de hoy ({datos["fecha"]})']
        hoy = datos.get('ventas_de_hoy')
        if hoy:
            con_itbms = '' if hoy['total_con_itbms'] == hoy['ventas_sin_itbms'] else \
                f' sin ITBMS ({hoy["total_con_itbms"]} con ITBMS)'
            venta = 'venta' if hoy['ventas'] == 1 else 'ventas'
            renglones.append(f'Vendido: {hoy["ventas"]} {venta} · {hoy["ventas_sin_itbms"]}{con_itbms}')
            if hoy.get('envios_sin_itbms'):
                # El envío es del motorizado, no es venta (el dueño, 2026-12-10): lo vendido ya no lo lleva.
                renglones.append(f'Envíos (del motorizado): {hoy["envios_sin_itbms"]} sin ITBMS, aparte (no es venta)')
        ganancia = datos.get('ganancia_de_hoy_sin_itbms')
        if ganancia:
            porcentaje = f' ({ganancia["porcentaje"]})' if ganancia.get('porcentaje') else ''
            renglones.append(f'Ganancia bruta: {ganancia["ganancia"]}{porcentaje}. No resta gastos.')
            if ganancia.get('aviso'):
                renglones.append(f'⚠️ {ganancia["aviso"]}')
        cobros = datos.get('cobros_por_forma_de_pago') or []
        if cobros:
            detalle = ' · '.join(f'{cobro["forma"]} {cobro["monto"]}' for cobro in cobros)
            envios = datos.get('envios_en_lo_cobrado_con_itbms')
            de_envios = f', incluye {envios} de envíos' if envios else ''
            renglones.append(f'Cobrado: {detalle} (total {datos.get("total_cobrado_con_itbms", "")}{de_envios})')
            if datos.get('abonos_con_envio_sin_separar'):
                renglones.append(f'   {datos["abonos_con_envio_sin_separar"]}')
        for cifra in datos.get('cifras') or []:
            detalle = f' ({cifra["detalle"]})' if cifra.get('detalle') else ''
            envio = f' · envío aparte {cifra["envios_sin_itbms"]}' if cifra.get('envios_sin_itbms') else ''
            renglones.append(f'• {cifra["titulo"]}: {cifra["valor"]}{detalle}{envio}')
        return self._enviar(self.chat_id, '\n'.join(renglones))

    def _menu_pendientes(self):
        datos = self._menu_herramienta('pendientes_de_hoy')
        renglones = [f'📋 Pendientes de hoy ({datos["fecha"]})']
        pagos = self._menu_pagos_pendientes()
        if pagos is not None:
            renglones.append(f'• Pagos por revisar: {len(pagos)}')
        clientas = self._menu_clientas_esperando()
        if clientas is not None:
            renglones.append(f'• Clientas esperando respuesta: {len(clientas)}')
        if 'entregas_por_despachar' in datos:
            renglones.append(f'• Entregas por despachar: {datos["entregas_por_despachar"]["cuantas"]}')
        if 'cotizaciones_sin_respuesta_7_dias' in datos:
            renglones.append('• Cotizaciones sin respuesta hace más de 7 días: '
                             f'{datos["cotizaciones_sin_respuesta_7_dias"]["cuantas"]}')
        if 'compras_por_recibir' in datos:
            renglones.append(f'• Compras por recibir: {datos["compras_por_recibir"]}')
        if 'facturas_vencidas' in datos:
            vencidas = datos['facturas_vencidas']
            renglones.append(f'• Facturas vencidas: {vencidas["cuantas"]} ({vencidas["por_cobrar"]} por cobrar)')
        agotados = datos.get('publicados_agotados') or {}
        if agotados.get('cuantos'):
            ejemplos = ', '.join(agotados.get('ejemplos') or [])
            renglones.append(f'• Productos agotados en la web: {agotados["cuantos"]}' +
                             (f' ({ejemplos})' if ejemplos else ''))
        if datos.get('acciones_de_brian_por_confirmar'):
            renglones.append(f'• Cosas de Brian esperando su permiso: {datos["acciones_de_brian_por_confirmar"]}')
        renglones.append('\nToque un botón de abajo para ver el detalle.')
        return self._enviar(self.chat_id, '\n'.join(renglones))

    # ------------------------------------------------------------------
    # Que el menú le llegue solo a cada chat (mantenimiento de cada 5 minutos)
    # ------------------------------------------------------------------

    @api.model
    def _menu_repartir(self):
        """Manda el menú a los chats vinculados que todavía no tienen esta versión (una vez por chat: si no llega,
        tiene /menu) y pone los comandos del botón «Menú» de Telegram. Sin el token del bot no hace nada. Nunca
        falla: es del mantenimiento. Devuelve a cuántos chats se lo mandó."""
        if not self._token():
            return 0
        try:
            with self.env.cr.savepoint():
                self._menu_comandos()
                enlaces = self.sudo().search([('activo', '=', True), ('menu_version', '<', MENU_VERSION)],
                                             limit=MAX_REPARTO)
                for enlace in enlaces:
                    enlace.menu_version = MENU_VERSION
                    enlace._enviar(enlace.chat_id, 'Listo: ahora tiene botones abajo 👇 para lo de todos los días. '
                                                   'Toque «❓ Ayuda» para ver qué hace cada uno.',
                                   teclado=self._teclado())
                return len(enlaces)
        except Exception:  # noqa: BLE001 — el mantenimiento sigue
            _logger.exception('Telegram: no se pudo repartir el menú de botones')
            return 0

    @api.model
    def _menu_comandos(self):
        """``setMyCommands``, una vez por versión del menú (si Telegram no contesta, se reintenta en la otra vuelta)."""
        Parametros = self.env['ir.config_parameter'].sudo()
        if Parametros.get_param(CLAVE_COMANDOS) == str(MENU_VERSION):
            return False
        comandos = [{'command': comando, 'description': descripcion} for comando, descripcion in COMANDOS_DE_TELEGRAM]
        if self._api('setMyCommands', {'commands': comandos}) is None:
            return False
        Parametros.set_param(CLAVE_COMANDOS, str(MENU_VERSION))
        return True
