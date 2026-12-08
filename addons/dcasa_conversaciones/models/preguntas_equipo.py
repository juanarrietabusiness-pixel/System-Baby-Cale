"""Lo que el asistente no resolvió solo, para que el equipo lo conteste y él lo aprenda (pedido del jefe, 2026-12-04).

La lista («Conversaciones › Preguntas sin respuesta», ``dcasa.pregunta_pendiente``) junta tres cosas, cada una con su
conversación y lo que preguntó la clienta tal cual (sin correos ni números largos):

* ``sin_respuesta``: lo que el asistente no supo contestar (su herramienta ``registrar_pregunta_sin_respuesta``). Desde
  el 2.5 ya no pasa la conversación por eso: dice que el equipo se lo confirma, lo anota y sigue vendiendo.
* ``pase``: pasó la conversación a una persona y no era un comprobante de pago (``_pasar_a_vendedora``; el comprobante
  se reconoce por la palabra «comprobante» en el motivo, que es el que el asistente usa siempre para eso). Lo que pasa
  Brian o un agente de IA por el MCP (``pasar_a_persona``) no cuenta: no es algo que el asistente no resolvió.
* ``correccion``: alguien del equipo le escribió a la clienta mientras la atendía el asistente (desde Odoo, Telegram o
  el teléfono): contestó en su lugar o lo corrigió. Lo que escribió queda como borrador para enseñárselo. La respuesta
  automática de WhatsApp Business (``toma: False``) no cuenta, ni lo que sale por Brian o un agente de IA
  (``responder_conversacion``, marca ``CONTEXTO_IA``): quien lo pidió ya lo sabe y puede enseñarlo en el mismo pedido.

Sale de la lista al enseñarla (``ensenar_a_caleb`` con ``pregunta_id`` o ``conversacion``, o «Convertir en
conocimiento») o al marcarla resuelta o descartada (``resolver_pregunta`` o los botones de la pantalla).

Avisos a Gerencia por Telegram (solo a quien lo tiene vinculado), los dos configurables en *Ajustes de Juan*:

* al momento, cuando el asistente no supo algo, dentro del horario laboral (de noche espera al resumen);
* un resumen al día, dentro del horario laboral, solo si hay algo nuevo desde el anterior. Sale a la hora de
  *Hora del resumen* (de fábrica 0:00, que quiere decir «al abrir»: la hora «Desde» del horario laboral); si esa hora
  cae fuera del horario de ese día, sale al abrir. El cron pasa cada 30 minutos, así que sale en la primera pasada
  desde esa hora.

Ninguno lleva el pie «Conversación n.º …» de los avisos de clientes: responderle a uno no le quita la conversación al
asistente, va a Brian, que la contesta con ``responder_conversacion`` (con ``que_siga_el_asistente``) y la enseña con
``ensenar_a_caleb``. Lo que viene de la clienta se limpia de esa marca, para que nadie pueda desviar una respuesta a
otra conversación.

Nada de esto hace fallar al asistente ni a la persona que escribe: un error aquí queda en el registro y nada más.
"""
import logging

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from . import conocimiento_texto as C
from . import horario as H
from .agentes_ia import CONTEXTO_IA
from .avisos_texto import sin_referencia
from .conocimiento import MAX_PREGUNTA
from .publico import normalizar

_logger = logging.getLogger(__name__)

PALABRA_DE_COMPROBANTE = 'comprobante'   # un pase con esta palabra en el motivo es un comprobante: no va a la lista
MENSAJES_A_MIRAR = 20        # mensajes hacia atrás donde se busca lo último que preguntó la clienta
MAX_EN_EL_RESUMEN = 10       # cuántas se listan en el resumen de Telegram (las demás se cuentan)
MAX_LETRAS_EN_AVISO = 300    # de cada pregunta o motivo en un aviso por Telegram
CONVERSACIONES_POR_LINEA = 3
TITULOS_DEL_RESUMEN = {
    'sin_respuesta': 'No supo contestar:',
    'pase': 'Pasó a una persona (no era un comprobante):',
    'correccion': 'Contestó alguien del equipo en su lugar:',
}


def recortar(texto, maximo=MAX_LETRAS_EN_AVISO):
    texto = ' '.join(str(texto or '').split())
    return texto if len(texto) <= maximo else f'{texto[:maximo - 1].rstrip()}…'


def lista_de_numeros(numeros):
    """[21] → «conversación 21»; [21, 34] → «conversaciones 21 y 34»."""
    numeros = [str(n) for n in numeros]
    if len(numeros) == 1:
        return f'conversación {numeros[0]}'
    return f'conversaciones {", ".join(numeros[:-1])} y {numeros[-1]}'


class JuanAjustesPreguntas(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    preguntas_aviso_al_momento = fields.Boolean(
        'Avisar a Gerencia cuando el asistente no sabe algo', default=True, tracking=True,
        help='Dentro del horario laboral, apenas el asistente no sabe contestar algo, Gerencia recibe por Telegram la '
             'pregunta y el número de la conversación, para contestarle a la clienta por Brian («en la 21 dile que…») '
             'sin quitarle la conversación al asistente. De noche espera al resumen del día.')
    preguntas_resumen_diario = fields.Boolean(
        'Resumen diario de lo que no resolvió solo', default=True, tracking=True,
        help='Una vez al día, en horario laboral, Gerencia recibe por Telegram lo nuevo de «Preguntas sin respuesta»: '
             'lo que no supo, los pases a una persona que no eran un comprobante y lo que el equipo contestó en su '
             'lugar. Solo si hay algo nuevo desde el resumen anterior.')
    preguntas_resumen_hora = fields.Float(
        'Hora del resumen', default=0.0, tracking=True,
        help='A qué hora sale el resumen diario (hora de Panamá). De fábrica 0:00, que quiere decir «al abrir»: a la '
             'hora «Desde» del horario laboral, para empezar el día con lo pendiente. Si la hora que pongas cae fuera '
             'del horario de ese día, sale al abrir. Se revisa cada 30 minutos: sale en la primera revisión desde esa '
             'hora.')
    preguntas_resumen_en = fields.Datetime(
        'Último resumen de preguntas', readonly=True, copy=False,
        help='Cuándo se revisó por última vez la lista para el resumen diario (lo nuevo se cuenta desde aquí).')

    @api.constrains('preguntas_resumen_hora')
    def _check_preguntas_resumen_hora(self):
        for registro in self:
            if not 0 <= registro.preguntas_resumen_hora < 24:
                raise ValidationError(self.env._('La hora del resumen va de 0:00 a 23:59 (0:00 = al abrir).'))

    def _preguntas_hora_del_resumen(self, dia_local):
        """La hora (``time``) a la que toca el resumen ese día: la de *Hora del resumen* si cae dentro del horario de
        ese día; si no (o con 0:00, el de fábrica), la de abrir."""
        self.ensure_one()
        horario = self.horario()
        if self.preguntas_resumen_hora:
            hora = H.float_a_hora(self.preguntas_resumen_hora)
            if horario.inicio <= hora < horario.fin_del_dia(H.dia_js(dia_local)):
                return hora
        return horario.inicio


class DcasaPreguntaPendienteEquipo(models.Model):
    _inherit = 'dcasa.pregunta_pendiente'

    # ------------------------------------------------------------------
    # Anotar (y avisar al momento lo que no supo)
    # ------------------------------------------------------------------

    @api.model
    def _registrar(self, pregunta, resumen=None, conversacion=None, tipo='sin_respuesta'):
        """Como siempre, y si el asistente no supo algo en una conversación donde todavía no estaba anotado, el aviso
        al momento a Gerencia. Nunca falla por el aviso."""
        ya = self.sudo().search([('estado', '=', 'nueva'), ('tipo', '=', tipo),
                                 ('conversacion_ids', 'in', conversacion.ids)]) if conversacion else self.browse()
        registro, nueva = super()._registrar(pregunta, resumen, conversacion, tipo)
        if tipo == 'sin_respuesta' and conversacion and registro not in ya:
            try:
                with self.env.cr.savepoint():
                    registro._avisar_al_momento(conversacion)
            except Exception:   # noqa: BLE001 — el aviso es un extra: la pregunta ya quedó anotada
                _logger.exception('Juan: no se pudo avisar a Gerencia de la pregunta %s', registro.id)
        return registro, nueva

    def _avisar_al_momento(self, conversacion):
        """El aviso a Gerencia de algo que el asistente no supo (en horario laboral). Devuelve a cuántos llegó."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if not ajustes.preguntas_aviso_al_momento:
            return 0
        if not H.dentro_de_horario(fields.Datetime.now(), ajustes.horario()):
            return 0   # de noche, espera al resumen del día
        conv = conversacion.sudo()
        lineas = [
            f'❓ {conv._asistente(inicio=True)} no supo contestar algo en la conversación {conv.id} '
            f'({sin_referencia(conv._aviso_cliente())}, {conv._aviso_canal()}):',
            f'«{sin_referencia(recortar(self.texto))}»',
        ]
        if self.veces > 1:
            lineas.append(f'Ya la preguntaron {self.veces} veces.')
        lineas += [
            'Le dijo que el equipo se lo confirma y sigue atendiendo.',
            f'Para contestarle sin quitarle la conversación, dime: «en la {conv.id} dile que…» (y «apréndelo», para '
            'que lo sepa la próxima vez).',
        ]
        return self._avisar_a_gerencia('\n'.join(lineas), conv)

    @api.model
    def _avisar_a_gerencia(self, texto, conversaciones):
        """A Gerencia de ventas con Telegram vinculado (sin pie ni botones). Lo que llegó queda como nota para Brian,
        con los números de las conversaciones, para que sepa de qué le hablan. Devuelve a cuántos llegó. Nunca falla."""
        gerencia = self.env['dcasa.reparto']._gerencia_que_recibe_avisos()
        if not gerencia:
            return 0
        Enlace = self.env['brian.telegram.enlace'].sudo()
        ids = list(dict.fromkeys(conversaciones.ids))
        if len(ids) == 1:
            referencia = conversaciones[:1]._referencia_para_brian()
        elif ids:
            referencia = ('Son de las conversaciones con clientes n.º ' + ', '.join(map(str, ids))
                          + ' (el número es para ver_conversacion_cliente y responder_conversacion).')
        else:
            referencia = ''
        enviados = 0
        for enlace in Enlace.search([('activo', '=', True), ('user_id', 'in', gerencia.ids)], limit=10):
            salio = None
            try:
                with self.env.cr.savepoint():
                    salio = Enlace._enviar(enlace.chat_id, texto)
            except Exception:   # noqa: BLE001
                _logger.exception('Juan: no se pudo avisar a Gerencia por Telegram')
            if salio:   # solo lo que Telegram aceptó
                enviados += 1
                enlace._anotar_aviso(texto, referencia)
        return enviados

    # ------------------------------------------------------------------
    # El resumen diario
    # ------------------------------------------------------------------

    @api.model
    def _cron_resumen_diario(self):
        """Una vez al día, en la primera pasada dentro del horario laboral desde la *Hora del resumen* (de fábrica, al
        abrir): lo nuevo de la lista desde la revisión anterior, a Gerencia por Telegram. Sin nada nuevo no se manda
        nada. Devuelve si salió."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if not ajustes.preguntas_resumen_diario:
            return False
        horario = ajustes.horario()
        ahora = fields.Datetime.now()
        if not H.dentro_de_horario(ahora, horario):
            return False
        local = H.a_local(ahora, horario)
        if local.time() < ajustes._preguntas_hora_del_resumen(local):
            return False   # todavía no es la hora de hoy
        ultimo = ajustes.preguntas_resumen_en
        if ultimo and H.a_local(ultimo, horario).date() >= local.date():
            return False   # hoy ya se revisó
        pendientes = self.sudo().search([('estado', '=', 'nueva')], order='ultima_vez desc, id desc')
        nuevas = pendientes.filtered(lambda p: not ultimo or (p.ultima_vez or p.create_date) > ultimo)
        # La revisión de hoy queda hecha aunque no haya nada que contar: mañana se cuenta desde aquí.
        ajustes.sudo().write({'preguntas_resumen_en': ahora})
        if not nuevas:
            return False
        texto = self._texto_del_resumen(nuevas, len(pendientes) - len(nuevas))
        return bool(self._avisar_a_gerencia(texto, nuevas.mapped('conversacion_id')))

    @api.model
    def _texto_del_resumen(self, nuevas, de_antes):
        asistente = self.env['dcasa.juan.ajustes']._nombre_ante_el_equipo()
        n = len(nuevas)
        partes = [f'📋 Lo que {asistente} no resolvió solo: {n} {"cosa nueva" if n == 1 else "cosas nuevas"} desde el '
                  f'último resumen.']
        mostradas = nuevas[:MAX_EN_EL_RESUMEN]
        for tipo, titulo in TITULOS_DEL_RESUMEN.items():
            del_tipo = mostradas.filtered(lambda p, t=tipo: p.tipo == t)
            if del_tipo:
                partes += ['', titulo, *(p._linea_del_resumen() for p in del_tipo)]
        if n > len(mostradas):
            partes += ['', f'Y {n - len(mostradas)} más: míralas en Conversaciones › Preguntas sin respuesta.']
        if de_antes:
            partes += ['', f'Siguen pendientes {de_antes} de antes.']
        ejemplo = nuevas.mapped('conversacion_id')[:1].id or '(número)'
        partes += ['', f'Para contestarle a una clienta sin quitarle la conversación a {asistente}, dime: «en la '
                       f'{ejemplo} dile que…» (con «y apréndelo», lo sabrá la próxima vez). Para sacar una de la '
                       f'lista: «la {ejemplo} ya está resuelta».']
        return '\n'.join(partes)

    def _linea_del_resumen(self):
        self.ensure_one()
        numeros = self.conversacion_ids.sorted('id', reverse=True)[:CONVERSACIONES_POR_LINEA].ids \
            or self.conversacion_id.ids
        donde = lista_de_numeros(numeros) if numeros else 'sin conversación'
        if len(numeros) == 1:
            conv = self.env['dcasa.conversacion'].sudo().browse(numeros[0])
            donde += f' ({sin_referencia(conv._aviso_cliente())}, {conv._aviso_canal()})'
        linea = f'• {donde}: «{sin_referencia(recortar(self.texto))}»'
        if self.veces > 1:
            linea += f' · {self.veces} veces'
        if self.tipo == 'pase' and self.resumen:
            linea += f' · motivo: {sin_referencia(recortar(self.resumen, 160))}'
        if self.tipo == 'correccion':
            linea += f' · le contestó {self.respuesta_de_id.name or "alguien desde el teléfono"}'
        return linea


class DcasaConversacionPreguntas(models.Model):
    _inherit = 'dcasa.conversacion'

    # ------------------------------------------------------------------
    # Los pases que no eran un comprobante
    # ------------------------------------------------------------------

    def _pasar_a_vendedora(self, motivo, urgencia='normal'):
        resultado = super()._pasar_a_vendedora(motivo, urgencia)
        # Ni un comprobante ni lo que pasa Brian o un agente de IA por el MCP (``pasar_a_persona``).
        if PALABRA_DE_COMPROBANTE not in normalizar(motivo or '') and not self.env.context.get(CONTEXTO_IA):
            self._lista_anotar('pase', self.env._('Motivo: %s', ' '.join(str(motivo or '—').split())))
        return resultado

    # ------------------------------------------------------------------
    # Una persona del equipo contestó en lugar del asistente (o lo corrigió)
    # ------------------------------------------------------------------

    def _despues_de_mensaje(self, mensaje):
        """El eco del teléfono: si la atendía el asistente y una persona le escribió a la clienta, va a la lista. La
        respuesta automática de WhatsApp Business (``dcasa_sin_toma``) no cuenta."""
        estado_antes = self.estado
        resultado = super()._despues_de_mensaje(mensaje)
        if mensaje.autor == 'vendedora' and estado_antes == 'bot' and not self.env.context.get('dcasa_sin_toma'):
            self._lista_anotar('correccion', self.env._(
                'Una persona del equipo le escribió desde el teléfono mientras atendía %s.', self._asistente()),
                respuesta=mensaje)
        return resultado

    def _tomar_al_enviar(self, mensaje, texto, usuario, ahora):
        """Lo que se escribe desde Odoo o Telegram: si la atendía el asistente, va a la lista. Lo que sale por Brian o
        un agente de IA (``responder_conversacion``, con ``CONTEXTO_IA``) no: quien lo pidió ya lo sabe."""
        estado_antes = self.sudo().estado
        resultado = super()._tomar_al_enviar(mensaje, texto, usuario, ahora)
        if estado_antes == 'bot' and not self.env.context.get(CONTEXTO_IA):
            self._lista_anotar('correccion', self.env._(
                '%(quien)s le escribió mientras atendía %(asistente)s.', quien=usuario.name,
                asistente=self._asistente()), respuesta=mensaje, usuario=usuario)
        return resultado

    # ------------------------------------------------------------------
    # Ayudantes
    # ------------------------------------------------------------------

    def _lista_lo_que_pregunto(self, antes_de=None):
        """Lo último que escribió la clienta (sus mensajes seguidos, sin los del equipo en medio), limpio de correos y
        números largos. Vacío si nunca escribió."""
        self.ensure_one()
        dominio = [('conversacion_id', '=', self.id), ('tipo', '=', 'mensaje'), ('estado_envio', '!=', 'programado')]
        if antes_de:
            dominio.append(('id', '<', antes_de.id))
        recientes = self.env['dcasa.mensaje'].sudo().search(dominio, order='ts desc, id desc', limit=MENSAJES_A_MIRAR)
        suyos = []
        for mensaje in recientes:
            if mensaje.autor == 'cliente':
                if mensaje.tiene_sensible:
                    suyos.append(self.env._('[un documento]'))
                else:
                    suyos.append((mensaje.texto or '').strip() or self.env._('[un archivo]'))
            elif suyos:
                break   # ya están sus últimos mensajes seguidos
        texto = ' '.join(reversed(suyos))
        return C.limpiar_respuesta(' '.join(texto.split()), largo=MAX_PREGUNTA)

    def _lista_anotar(self, tipo, resumen, respuesta=None, usuario=None):
        """Anota en la lista (``pase`` o ``correccion``) lo último que preguntó la clienta. Con ``respuesta`` (lo que
        escribió la persona), lo guarda como borrador para enseñárselo al asistente. Nunca falla."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                pregunta = self._lista_lo_que_pregunto(antes_de=respuesta)
                if not pregunta:
                    return False   # la clienta todavía no había escrito: no hay pregunta que anotar
                registro, _nueva = self.env['dcasa.pregunta_pendiente']._registrar(
                    pregunta, resumen, self.sudo(), tipo=tipo)
                texto = C.limpiar_respuesta(respuesta.texto or '') if respuesta else ''
                if texto:
                    registro.sudo().write({
                        'respuesta_vendedora': texto, 'respuesta_de_id': usuario.id if usuario else False,
                        'respuesta_en': respuesta.ts, 'respuesta_con_cifras': C.tiene_cifras(texto)})
                return registro
        except Exception:   # noqa: BLE001 — la lista es un extra: nunca tumba un pase ni un mensaje
            _logger.exception('Juan: no se pudo anotar en Preguntas sin respuesta (conversación %s)', self.id)
            return False
