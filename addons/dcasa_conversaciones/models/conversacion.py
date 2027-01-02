"""Conversación con un cliente por un canal (WhatsApp, Telegram, Messenger, Instagram).

Identidad: ``(canal, id_externo)`` es único. El cliente es una ficha ``res.partner`` con el celular
como llave (ver ``res_partner.py``). Quién contesta lo dice ``estado``:

* ``bot``      — contesta el asistente (Juan);
* ``humano``   — una vendedora la tomó (o el asistente la pasó): el bot calla hasta que se la
                 devuelvan o venza ``pausada_hasta`` (sin fecha = hasta que la devuelvan);
* ``cerrada``  — terminada; si el cliente escribe de nuevo, se reabre con el asistente.

Odoo es la verdad y decide el seguimiento (quién y cuándo): ver ``_programar_seguimiento``.

Seguridad: los métodos que cambian algo con ``sudo()`` son privados (``_``) o exigen el grupo de
ventas; los botones (``action_*``) lo comprueban en el servidor, no solo en la vista.
"""
import base64
import hashlib
import logging
from datetime import datetime, timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, ConcurrencyError, UserError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from . import adjuntos as A
from . import celulares, transaccion
from . import crm_reglas as R
from . import horario as H
from .ajustes import CANALES, CANALES_CON_CELULAR
from .mensaje import CLAVE_SISTEMA, VENTANA_ADOPCION

_logger = logging.getLogger(__name__)

# Los canales que solo dejan escribir dentro de las 24 h desde el último mensaje de la clienta (juan/src/canales: la
# capacidad ``ventana24h``). Telegram y WhatsApp por QR no tienen ventana.
CANALES_CON_VENTANA = ('whatsapp_cloud', 'instagram', 'messenger')
# Una hora de margen: el mensaje sale con el cron (segundos o minutos después) y puede reintentarse.
VENTANA_SEGURA = timedelta(hours=23)
CRON_DE_ENVIOS = 'dcasa_conversaciones.ir_cron_mantenimiento'

GRUPO_VENDEDORA = 'sales_team.group_sale_salesman'
ESTADOS = [('bot', 'Con el asistente'), ('humano', 'Con una vendedora'), ('cerrada', 'Cerrada')]
MAX_BURBUJAS = 200
OPORTUNIDAD_RECIENTE = timedelta(days=30)
ESPERA_CONFIRMACION_SEGUIMIENTO = timedelta(hours=24)
MAX_REINTENTOS_SEGUIMIENTO = 6
PAUSA_REINTENTO_SEGUIMIENTO = timedelta(minutes=15)
# Una espera más vieja que esto ya no es una espera que se avise (un fin de semana, un feriado): es otra cosa.
HORAS_MAXIMAS_DE_ESPERA_AVISADA = 24
MAX_NOTA = 1000
# Los avisos por Telegram de una conversación traen esta línea: quien responde a ese mensaje le escribe al cliente
# (models/telegram_consola.py). Texto fijo, sin traducir: es lo que se busca al recibir la respuesta.
PIE_DE_AVISO = '↩ Responde a este mensaje para escribirle al cliente. (Conversación n.º %s)'
REFERENCIA_DE_AVISO = r'Conversación n\.º (\d+)'
# La lista de la mañana (varios clientes de la noche) no lleva ese pie: trae un «Atender» por cliente y esta frase, con
# la que la consola reconoce que alguien le respondió a la lista en vez de al «Listo» de un cliente.
FRASE_DE_LA_LISTA = 'Toca «Atender» en el que vas a contestar.'
MAX_NOTA_PARA_EL_BOT = 500
# Lo único que el equipo (vendedoras y Gerencia) cambia a mano (formulario o RPC) en una conversación. Lo demás (estado,
# pausa por los botones, nota para el asistente, seguimiento, último mensaje, resumen) lo escribe el sistema con sudo,
# por los métodos que aplican sus reglas, o un administrador del sistema (issue #25). Una clave en el contexto NO
# alcanza: el contexto lo manda el cliente por RPC.
CAMPOS_DE_LA_VENDEDORA = frozenset({
    'partner_id', 'asignada_a', 'etiqueta_ids', 'pausada_hasta', 'borrador', 'borrador_adjunto_ids'})
CANAL_BUS = 'dcasa_conversaciones/evento'
# «no lo contacten» es lo que manda el Worker de verdad (juan/src/motor/conversacion.ts: «el cliente pidió que no lo
# contacten»); los demás, por tolerancia.
MOTIVOS_DE_BAJA = ('no_contactar', 'no contactar', 'no lo contacten', 'baja', 'opt_out', 'opt-out', 'pidio_no',
                   'pidió no')
# Quien espera a una persona deja de «esperar» a la semana (la misma que usa Sofía para «Contéstale»): si alguien lo
# atendió por otro lado (una llamada, en la tienda) y no lo marcó, el seguimiento no queda frenado para siempre.
DIAS_ESPERA_A_UNA_PERSONA = 7
# Cuántos mensajes del equipo se miran (los más recientes) para saber si su pedido ya salió o ya se entregó.
MENSAJES_DEL_EQUIPO = 20
# Lo que se avisa al abrir de lo que llegó de noche (con «De noche nadie recibe clientes»): de lo más a lo menos
# importante. Ver ``conversacion_noche.py``.
ARCHIVOS_DE_NOCHE = [('comprobante', 'Un comprobante de pago'), ('identidad', 'Un documento de identidad'),
                     ('documento', 'Un archivo o una imagen que Juan no leyó')]
# El cliente de la noche ya no espera como «de la noche» (Juan lo volvió a pasar de día y se avisó como siempre): lo que
# mandó (``archivo_de_noche``) sigue su camino.
SIN_PEDIDO_DE_NOCHE = {'aviso_de_noche': False, 'aviso_de_noche_motivo': False, 'aviso_de_noche_urgente': False,
                       'aviso_de_noche_a_todas': False}
# Alguien del equipo ya se ocupó del cliente: lo que quedó de la noche ya no se avisa.
SIN_AVISOS_DE_NOCHE = {**SIN_PEDIDO_DE_NOCHE, 'archivo_de_noche': False, 'archivo_de_noche_avisado': False}
# Fotos, videos y archivos: a lo más un aviso por conversación cada tanto (una ráfaga de fotos no es una ráfaga de
# avisos).
PAUSA_ENTRE_AVISOS_DE_ARCHIVO = timedelta(minutes=10)


class DcasaConversacion(models.Model):
    _name = 'dcasa.conversacion'
    _description = 'Conversación con un cliente'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'ultima_actividad desc nulls last, id desc'

    name = fields.Char('Conversación', compute='_compute_name', store=True)
    canal = fields.Selection(CANALES, required=True, readonly=True, index=True)
    id_externo = fields.Char('Id en el canal', required=True, readonly=True, index=True,
                             help='Celular (WhatsApp, sin +), chat_id (Telegram) o PSID/IGSID (Meta).')
    partner_id = fields.Many2one('res.partner', 'Cliente', index=True, ondelete='restrict', tracking=True)
    celular = fields.Char('Celular', compute='_compute_celular')
    estado = fields.Selection(ESTADOS, default='bot', required=True, index=True, tracking=True)
    pausada_hasta = fields.Datetime(
        'El asistente calla hasta', tracking=True,
        help='Vacío con la conversación en manos de una vendedora = hasta que se la devuelvan al asistente.')
    asignada_a = fields.Many2one('res.users', 'Atiende', domain=[('share', '=', False)], tracking=True,
                                 index='btree_not_null')
    bot_atiende = fields.Boolean('Contesta el asistente', compute='_compute_bot_atiende')
    ultima_actividad = fields.Datetime('Última actividad', index=True, readonly=True)
    ultimo_mensaje_cliente = fields.Datetime('Último mensaje del cliente')
    ultimo_mensaje_texto = fields.Char('Último mensaje', readonly=True)
    ultimo_mensaje_autor = fields.Selection([('cliente', 'Cliente'), ('bot', 'Asistente'), ('vendedora', 'Vendedora')],
                                            readonly=True)
    inicio = fields.Datetime('Empezó', readonly=True, default=fields.Datetime.now)
    oportunidad_id = fields.Many2one('crm.lead', 'Oportunidad', copy=False, index='btree_not_null',
                                     ondelete='set null', readonly=True)
    mensaje_ids = fields.One2many('dcasa.mensaje', 'conversacion_id', string='Mensajes')
    mensajes_count = fields.Integer('Cantidad de mensajes', compute='_compute_contadores')
    por_enviar_count = fields.Integer('Por enviar', compute='_compute_contadores')
    chat_html = fields.Html('Chat', compute='_compute_chat_html', sanitize=False)
    etiqueta_ids = fields.Many2many('dcasa.conversacion.etiqueta', 'dcasa_conversacion_etiqueta_rel',
                                    'conversacion_id', 'etiqueta_id', string='Etiquetas')
    foto_perfil = fields.Image(
        'Foto de perfil', max_width=256, max_height=256, attachment=True, copy=False, readonly=True,
        help='La foto de perfil de quien escribe, reducida. La trae el asistente si Ajustes de Juan lo permite.')
    foto_perfil_en = fields.Datetime('Foto de perfil guardada', readonly=True, copy=False)
    foto_perfil_huella = fields.Char(
        'Huella de la foto de perfil', readonly=True, copy=False, groups='base.group_system',
        help='Para no volver a guardar la misma foto cada semana.')
    nota_para_el_bot = fields.Text(
        'Nota para el asistente', readonly=True,
        help='Lo que una vendedora le dejó dicho al devolverle la conversación (p. ej. «ya quedó la cita»). '
             'El asistente la lee en cada respuesta hasta que otra persona tome la conversación.')
    envio_eleccion = fields.Json(
        'Lugares de envío ofrecidos', readonly=True, copy=False, groups='base.group_user',
        help='Lo que cotizar_envio le mostró al cliente (la lista de «varios» y la pregunta «¿El envío es para …?») y '
             'el lugar que confirmó, cada uno con su hora: el asistente solo elige de ahí y da el precio después del '
             '«sí» del cliente (incidente del 2026-12-14). Lo escribe el sistema.')
    ultimo_cliente_msg_id = fields.Integer(
        'Último mensaje del cliente (id)', readonly=True, copy=False,
        help='Id del último mensaje del cliente: con él se sabe, sin contar nada, si hay algo sin leer.')
    borrador = fields.Text('Tu respuesta')
    borrador_adjunto_ids = fields.Many2many('ir.attachment', 'dcasa_conversacion_borrador_rel', 'conversacion_id',
                                            'adjunto_id', string='Adjuntar')

    # --- Seguimiento (Odoo decide quién y cuándo; el Worker redacta y envía) -------------------------
    seguimientos_enviados = fields.Integer('Seguimientos enviados', readonly=True)
    ultimo_seguimiento_en = fields.Datetime('Último seguimiento', readonly=True)
    seguimiento_proximo = fields.Datetime('Próximo seguimiento', readonly=True, index='btree_not_null')
    seguimiento_pedido_en = fields.Datetime('Seguimiento pedido', readonly=True,
                                            help='Cuándo se le pidió al Worker; se limpia al confirmar.')
    seguimiento_numero_pedido = fields.Integer(readonly=True)
    seguimiento_reintentos = fields.Integer(readonly=True)
    seguimiento_programado_en = fields.Datetime(
        'Seguimiento programado el', readonly=True, copy=False,
        help='Cuándo se calculó el próximo seguimiento. El atraso se cuenta desde lo más tarde entre esto y la hora '
             'que tocaba: uno que se programó tarde (una oportunidad creada al día siguiente) no es un atraso.')
    traspaso_sin_atender_desde = fields.Datetime(
        'Espera a una persona desde', readonly=True, copy=False,
        help='Juan la pasó a una persona y nadie del equipo le ha escrito todavía (aunque la pausa haya vencido y la '
             'conversación haya vuelto al asistente). Mientras tanto no hay seguimiento automático: el cliente espera '
             'a una persona, no un «¿sigues interesado?» (issue #25). Se borra cuando alguien del equipo le escribe, '
             'la devuelve al asistente o la cierra.')
    resumen_ia = fields.Text('Resumen con IA', readonly=True, copy=False)
    resumen_ia_en = fields.Datetime('Resumen hecho el', readonly=True, copy=False)
    resumen_ia_hasta_id = fields.Integer(
        'Último mensaje resumido', readonly=True, copy=False,
        help='Id del último mensaje que el resumen ya cubre: si hay uno más nuevo, el resumen está desactualizado.')
    espera_avisada_en = fields.Datetime(
        'Último aviso de espera', readonly=True, copy=False,
        help='Cuándo se avisó que el cliente esperaba respuesta. Se avisa una vez por espera: vuelve a avisar si el '
             'cliente escribe de nuevo y nadie le contesta.')
    ultimo_aviso_archivo_en = fields.Datetime(
        'Último aviso de archivo', readonly=True,
        help='Para no avisar de cada foto de una ráfaga: a lo más una vez cada 10 minutos.')
    ultimo_aviso_sin_leer_en = fields.Datetime(
        'Último aviso de una imagen sin leer (sin hablar de pago)', readonly=True, copy=False,
        help='Una imagen que Juan no leyó porque ya iban muchas o el lector está apagado, y el cliente no habla de '
             'pago: a lo más un aviso por conversación al día.')
    estado_pendiente_de_avisar = fields.Boolean(
        readonly=True, help='El cambio de estado aún no se le avisó al Worker (se reintenta solo).')
    # --- De noche (con «De noche nadie recibe clientes»): lo que se avisa al abrir. Ver ``conversacion_noche.py``.
    aviso_de_noche = fields.Datetime(
        'Pidió una persona de noche', readonly=True, copy=False, index='btree_not_null',
        help='Juan la pasó a una persona con la tienda cerrada: nadie la recibió ni se avisó. Al abrir se reparte y a '
             'quien le toque le llega un solo aviso con su lista. Se borra al avisar o en cuanto alguien del equipo se '
             'ocupa del cliente.')
    aviso_de_noche_motivo = fields.Char('Lo que anotó Juan de noche', readonly=True, copy=False)
    aviso_de_noche_urgente = fields.Boolean('Juan lo marcó urgente de noche', readonly=True, copy=False)
    aviso_de_noche_a_todas = fields.Boolean(
        'Al abrir no había quién lo recibiera', readonly=True, copy=False,
        help='Al abrir no había ninguna vendedora disponible: se avisó a todas, como de día, y sigue esperando su '
             'turno.')
    archivo_de_noche = fields.Selection(
        ARCHIVOS_DE_NOCHE, 'Mandó de noche', readonly=True, copy=False, index='btree_not_null',
        help='Lo más importante que el cliente mandó con la tienda cerrada (un comprobante, su cédula, o un archivo o '
             'una imagen que Juan no leyó): se avisa al abrir a las personas de siempre.')
    archivo_de_noche_avisado = fields.Boolean(
        'Lo de la noche ya se avisó a las de siempre', readonly=True, copy=False,
        help='El comprobante (o lo que mandó) ya les llegó a las personas de siempre; queda anotado para el renglón de '
             'la lista de quien reciba al cliente.')

    _conversacion_unica = models.Constraint(
        'UNIQUE(canal, id_externo)', 'Ya existe una conversación con esa persona por ese canal.')
    # La lista de la bandeja es «las más recientes primero, de 30 en 30»: con estos índices es una lectura de
    # índice y no ordenar toda la tabla (probado con 5.000 conversaciones).
    _lista_idx = models.Index('(ultima_actividad DESC NULLS LAST, id DESC)')
    _estado_lista_idx = models.Index('(estado, ultima_actividad DESC NULLS LAST)')

    # ------------------------------------------------------------------
    # Cómputos
    # ------------------------------------------------------------------

    @api.depends('partner_id.name', 'id_externo', 'canal')
    def _compute_name(self):
        etiquetas = dict(CANALES)
        for conv in self:
            quien = conv.partner_id.name or conv.id_externo or ''
            conv.name = f'{quien} · {etiquetas.get(conv.canal, conv.canal or "")}'

    @api.depends('partner_id', 'id_externo', 'canal')
    def _compute_celular(self):
        for conv in self:
            tipo, valor = self.env['res.partner']._dcasa_conv_celular_de_ficha(conv.partner_id) \
                if conv.partner_id else (None, '')
            if not tipo and conv.canal in CANALES_CON_CELULAR:
                tipo, valor = celulares.interpretar(conv.id_externo)
            conv.celular = celulares.para_mostrar(tipo, valor) if tipo else False

    @api.depends('estado', 'pausada_hasta')
    def _compute_bot_atiende(self):
        ahora = fields.Datetime.now()
        for conv in self:
            conv.bot_atiende = conv._controla_bot(ahora)

    @api.depends('mensaje_ids', 'mensaje_ids.estado_envio')
    def _compute_contadores(self):
        datos = {}
        for conv, estado, n in self.env['dcasa.mensaje']._read_group(
                [('conversacion_id', 'in', self.ids), ('tipo', '=', 'mensaje')],
                ['conversacion_id', 'estado_envio'], ['__count']):
            datos.setdefault(conv.id, {})[estado] = n
        for conv in self:
            cuenta = datos.get(conv.id, {})
            conv.mensajes_count = sum(cuenta.values())
            conv.por_enviar_count = cuenta.get('por_enviar', 0) + cuenta.get('fallido', 0)

    @api.depends('mensaje_ids.texto', 'mensaje_ids.estado_envio', 'mensaje_ids.adjunto_ids', 'partner_id.name')
    def _compute_chat_html(self):
        horario = self.env['dcasa.juan.ajustes'].obtener().horario()
        for conv in self:
            mensajes = conv.mensaje_ids.sorted(lambda m: (m.ts, m.id))[-MAX_BURBUJAS:]
            if not mensajes:
                conv.chat_html = Markup('<div class="o_dcasa_chat o_dcasa_chat_vacio">%s</div>') % escape(
                    self.env._('Todavía no hay mensajes.'))
                continue
            burbujas = Markup('').join(m._burbuja_html(horario) for m in mensajes)
            conv.chat_html = Markup('<div class="o_dcasa_chat">%s</div>') % burbujas

    # ------------------------------------------------------------------
    # Quién contesta
    # ------------------------------------------------------------------

    def _controla_bot(self, ahora=None):
        """¿Contesta el asistente ahora? Con la pausa vencida, también (el bot no se queda mudo para siempre)."""
        self.ensure_one()
        ahora = ahora or fields.Datetime.now()
        if self.estado == 'bot':
            return True
        return self.estado == 'humano' and bool(self.pausada_hasta) and self.pausada_hasta <= ahora

    def _normalizar_pausa(self):
        """Si venció la pausa, la conversación vuelve al asistente (y su seguimiento se programa desde ahora)."""
        ahora = fields.Datetime.now()
        for conv in self.sudo().filtered(lambda c: c.estado == 'humano' and c.pausada_hasta
                                         and c.pausada_hasta <= ahora):
            conv.write({'estado': 'bot', 'pausada_hasta': False, 'reparto_desde': False})
            conv._programar_seguimiento(desde=ahora)

    def _bot_activo(self, ajustes=None):
        """El asistente puede contestar: está encendido (global y canal) y la conversación es suya."""
        self.ensure_one()
        ajustes = ajustes or self.env['dcasa.juan.ajustes'].obtener()
        return bool(ajustes.canal_activo(self.canal) and self.estado != 'cerrada' and self._controla_bot())

    def _estado_para_worker(self, ajustes=None):
        self.ensure_one()
        ajustes = ajustes or self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        return {
            'bot_activo': self._bot_activo(ajustes),
            'estado': 'bot' if self.estado == 'humano' and self._controla_bot(ahora) else self.estado,
            'pausada_hasta': H.a_iso(self.pausada_hasta) if self.estado == 'humano' else None,
            'dentro_de_horario': H.dentro_de_horario(ahora, ajustes.horario()),
            'nota_para_el_bot': (self.nota_para_el_bot or None) if self._bot_activo(ajustes) else None,
        }

    @api.model
    def _estado_sin_conversacion(self, canal, ajustes=None):
        ajustes = ajustes or self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        return {'bot_activo': bool(ajustes.canal_activo(canal)), 'estado': 'bot', 'pausada_hasta': None,
                'dentro_de_horario': H.dentro_de_horario(ahora, ajustes.horario()), 'nota_para_el_bot': None}

    # ------------------------------------------------------------------
    # Permisos
    # ------------------------------------------------------------------

    @api.model
    def _exigir_vendedora(self):
        """Los botones se comprueban en el servidor: por RPC cualquiera podría llamarlos."""
        if not self.env.su and not self.env.user.has_group(GRUPO_VENDEDORA):
            raise AccessError(self.env._('Solo el equipo de ventas puede atender conversaciones.'))

    def write(self, vals):
        if not self.env.su:
            if {'canal', 'id_externo'} & set(vals):
                raise AccessError(self.env._('El canal y la persona de una conversación no se cambian.'))
            ajenos = set(vals) - CAMPOS_DE_LA_VENDEDORA
            if ajenos and not self.env.user.has_group('base.group_system'):
                raise AccessError(self.env._(
                    'Eso de la conversación no se cambia a mano (%s): usa los botones de la pantalla.',
                    ', '.join(sorted(ajenos))))
        # El cliente de otra vendedora no se quita a mano (formulario o RPC) sin la regla de la pantalla: ni cambiándole
        # quién lo atiende ni venciéndole la pausa (es devolverlo al asistente por otra vía).
        if not self.env.su and {'pausada_hasta', 'estado'} & set(vals):
            self._revisar_pausa_a_mano()
        tomas = self._revisar_asignacion_a_mano(vals['asignada_a']) \
            if 'asignada_a' in vals and not self.env.su else {}
        if 'asignada_a' in vals and not self.env.su:
            # Asignada a mano: el cliente de la noche ya es de esa persona y el reparto de la mañana no lo mueve.
            vals = dict(vals, **SIN_PEDIDO_DE_NOCHE)
        if vals.get('nota_para_el_bot'):
            # El asistente la lee en cada respuesta: nunca más larga que lo que permite la pantalla.
            vals = dict(vals, nota_para_el_bot=str(vals['nota_para_el_bot'])[:MAX_NOTA_PARA_EL_BOT])
        anteriores = {conv: conv.partner_id for conv in self} if vals.get('partner_id') else {}
        resultado = super().write(vals)
        if tomas:
            self._dejar_dicho_el_cambio(tomas)
        for conv, anterior in anteriores.items():
            if anterior and anterior != conv.partner_id:
                # La ficha provisional que Juan creó para esta conversación es de la misma persona: su «No contactar»
                # va con ella (issue #25). La de OTRA persona (una conversación mal ligada que se corrige) no pasa su
                # marca.
                if anterior.sudo().dcasa_creado_por == 'juan':
                    conv._dcasa_heredar_no_contactar(anterior)
                conv._dcasa_soltar_provisional(anterior)
        if 'oportunidad_id' in vals:
            # La intención de compra habilita el seguimiento: al ligar o soltar la oportunidad se recalcula.
            self._programar_seguimiento()
        return resultado

    def _dcasa_soltar_provisional(self, provisional):
        """La conversación pasó a la ficha de siempre (llegó el celular, o una persona eligió la ficha correcta): la
        ficha provisional que Juan creó para este canal ya no hace falta (etapa 3: una persona, una ficha).

        Su oportunidad de esta conversación pasa a la ficha nueva. Y si la provisional quedó VACÍA (sin celular,
        correo ni RUC, sin ventas, facturas, oportunidades, otras conversaciones, contactos ni usuario), se archiva con
        una nota: no se borra nada y se puede recuperar. Si tiene algo propio, se queda como está (la verá Gerencia en
        Posibles duplicados si comparte un dato). Nunca hace fallar el mensaje que llegó."""
        self.ensure_one()
        provisional = provisional.sudo().with_context(active_test=False)
        destino = self.partner_id.sudo()
        if not provisional.exists() or provisional == destino or provisional.dcasa_creado_por != 'juan':
            return False
        try:
            with self.env.cr.savepoint():
                Lead = self.env['crm.lead'].sudo().with_context(active_test=False)
                Lead.search([('partner_id', '=', provisional.id), ('dcasa_conversacion_ids', 'in', self.ids)]).write(
                    {'partner_id': destino.id})
                if provisional._dcasa_conv_provisional_vacia():
                    provisional.write({'active': False})
                    provisional.message_post(body=self.env._(
                        'Ficha provisional archivada: la conversación de %(canal)s pasó a la ficha «%(ficha)s».',
                        canal=dict(CANALES).get(self.canal, self.canal), ficha=destino.display_name),
                        subtype_xmlid='mail.mt_note')
                    return True
        except Exception:  # noqa: BLE001 - limpiar nunca tumba el mensaje que llegó
            _logger.warning('No se pudo soltar la ficha provisional %s de la conversación %s', provisional.id,
                            self.id, exc_info=True)
        return False

    def _dcasa_heredar_no_contactar(self, anterior):
        """La conversación pasó a otra ficha de la MISMA persona: si en la anterior pidió que no le escriban, la marca
        va con ella (si no, se quedaba en la ficha vieja, a veces archivada, y la persona volvía a recibir
        seguimientos)."""
        self.ensure_one()
        anterior = anterior.sudo().with_context(active_test=False)
        nueva = self.partner_id.sudo()
        if not nueva or nueva == anterior or not anterior.exists() or not anterior.dcasa_no_contactar \
                or nueva.dcasa_no_contactar:
            return False
        nueva.write({'dcasa_no_contactar': True})
        nueva.message_post(body=escape(self.env._(
            '«No contactar»: lo pidió por %(canal)s, cuando su conversación estaba en la ficha «%(ficha)s».',
            canal=dict(CANALES).get(self.canal, self.canal), ficha=anterior.display_name)),
            subtype_xmlid='mail.mt_note')
        self.sudo().write({'seguimiento_proximo': False})
        return True

    def unlink(self):
        """Borrar una conversación (derecho de borrado, Ley 81) borra sus mensajes y adjuntos por el ORM."""
        self.check_access('unlink')   # primero el permiso; los mensajes se borran con sudo
        self._olvidar_preguntas()
        self.sudo().mensaje_ids.unlink()
        return super().unlink()

    def _olvidar_preguntas(self):
        """Las preguntas «sin respuesta» que salieron SOLO de estas conversaciones se van con ellas; si otras
        conversaciones también la hicieron, se queda la pregunta (sin el contexto de esta)."""
        Pregunta = self.env['dcasa.pregunta_pendiente'].sudo()
        dominio = ['|', ('conversacion_id', 'in', self.ids), ('conversacion_ids', 'in', self.ids)]
        for pregunta in Pregunta.search(dominio):
            if pregunta.conversacion_ids - self:
                if pregunta.conversacion_id in self:
                    pregunta.resumen = False
            else:
                pregunta.unlink()

    # ------------------------------------------------------------------
    # Entrada de mensajes (la usa la API; privado: escribe con sudo)
    # ------------------------------------------------------------------

    @api.model
    def _bloquear(self, canal, id_externo):
        """Serializa lo concurrente de UNA misma conversación (dos mensajes a la vez no la duplican)."""
        self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',
                            [f'dcasa_conversacion:{canal}:{id_externo}'])

    @api.model
    def _obtener_o_crear(self, canal, id_externo, nombre=None, celular=None, ts=None):
        """La conversación (creándola con su ficha de cliente si hace falta). Devuelve ``(conv, creada)``."""
        conv = self.sudo().search([('canal', '=', canal), ('id_externo', '=', id_externo)], limit=1)
        if conv:
            conv._actualizar_ficha(nombre, celular)
            return conv, False
        ficha = self.env['res.partner']._dcasa_conv_ficha(canal, id_externo, nombre, celular)
        conv = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True).create({
            'canal': canal, 'id_externo': id_externo, 'partner_id': ficha.id,
            'estado': 'bot', 'inicio': ts or fields.Datetime.now(),
        })
        return conv, True

    def _actualizar_ficha(self, nombre=None, celular=None):
        """Con datos nuevos del canal: el nombre real reemplaza al provisional; un celular nuevo se enlaza."""
        self.ensure_one()
        partner = self.partner_id.sudo()
        if not partner:
            return
        Partner = self.env['res.partner']
        provisional = Partner._dcasa_conv_nombre_provisional(self.canal, self.id_externo)
        if nombre and partner.name in (provisional, Partner._dcasa_conv_nombre_provisional(
                self.canal, self.id_externo, celular)):
            partner.write({'name': nombre.strip()[:200]})
        tipo, valor = celulares.interpretar(celular or '')
        if tipo and not partner.phone and self.canal not in CANALES_CON_CELULAR:
            otra = Partner._dcasa_conv_buscar(celular)
            if otra and otra != partner:
                self.write({'partner_id': otra.id})
                self._dcasa_heredar_no_contactar(partner)   # el canal dice que es la misma persona
                self._dcasa_soltar_provisional(partner)
            elif not otra:
                partner.write({'phone': celulares.para_mostrar(tipo, valor)})

    @api.model
    def _registrar_mensaje(self, datos):
        """Registra un mensaje (idempotente por ``id_mensaje``). Devuelve ``(conversacion, mensaje, creado)``.

        ``datos``: ``canal, id_externo, id_mensaje, direccion, autor, ts`` y, opcionales, ``nombre,
        celular, texto, adjuntos`` y (2026-11-07) ``cita`` (``{id_canal, texto?}``: el mensaje que el cliente citó),
        ``reenviado`` (``una``/``muchas``) y ``partes`` (``[{id_canal, tipo, texto}]``: los ids que el canal dio a cada
        burbuja de un mensaje nuestro), ya validados por la API. Un Juan viejo no los manda y todo sigue igual.
        """
        canal, id_externo = datos['canal'], datos['id_externo']
        self._bloquear(canal, id_externo)
        conv, _creada = self.sudo()._obtener_o_crear(canal, id_externo, datos.get('nombre'), datos.get('celular'),
                                              datos.get('ts'))
        conv._normalizar_pausa()
        Mensaje = self.env['dcasa.mensaje'].sudo()
        propio = conv._adoptar_mensaje_de_odoo(datos)
        if propio:
            if datos.get('partes'):
                propio._crear_partes(datos['partes'])
            return conv, propio, False
        mensaje, creado = Mensaje._crear_si_no_existe({
            'conversacion_id': conv.id, 'id_mensaje': datos['id_mensaje'], 'direccion': datos['direccion'],
            'autor': datos['autor'], 'texto': datos.get('texto') or False, 'ts': datos['ts'],
            'estado_envio': 'recibido' if datos['direccion'] == 'entrante' else 'enviado',
            'reenviado': datos.get('reenviado') or False,
            **Mensaje._valores_de_cita(conv, datos.get('cita')),
        })
        if datos.get('partes'):
            mensaje._crear_partes(datos['partes'])
        if not creado:
            # Repetición: si antes fallaron adjuntos y ahora vienen otra vez, se vuelven a intentar.
            if datos.get('adjuntos') and mensaje.adjuntos_fallidos:
                mensaje.adjunto_ids.sudo().unlink()
                mensaje._adjuntar(datos['adjuntos'])
            return conv, mensaje, False
        if datos.get('adjuntos'):
            mensaje._adjuntar(datos['adjuntos'])
        # Un mensaje del teléfono que no toma la conversación (``toma: False``: la respuesta automática de WhatsApp
        # Business o un mensaje para empezar, 2026-12-02) queda en la historia sin callar al asistente ni cancelar su
        # seguimiento.
        conv.with_context(dcasa_sin_toma=datos.get('toma') is False)._despues_de_mensaje(mensaje)
        if datos['direccion'] == 'entrante' and datos['autor'] == 'cliente' and datos.get('adjuntos'):
            conv._avisar_archivos_del_cliente(datos['adjuntos'], mensaje)
        mensaje._publicar_en_chatter()
        conv._notificar_panel('mensaje', mensaje)
        return conv, mensaje, True

    def _adoptar_mensaje_de_odoo(self, datos):
        """Lo que una vendedora escribió en Odoo y el Worker devuelve como eco se queda como UN mensaje."""
        self.ensure_one()
        if datos['direccion'] != 'saliente' or datos['autor'] != 'vendedora' or not datos.get('texto'):
            return self.env['dcasa.mensaje']
        Mensaje = self.env['dcasa.mensaje'].with_context(**{CLAVE_SISTEMA: True})
        if Mensaje.search_count([('conversacion_id', '=', self.id), ('id_mensaje', '=', datos['id_mensaje'])]):
            return self.env['dcasa.mensaje']   # ya está por su id: el camino normal lo trata como repetición
        propio = Mensaje.search([
            ('conversacion_id', '=', self.id), ('origen', '=', 'odoo'), ('id_mensaje', '=like', 'odoo-%'),
            ('texto', '=', datos['texto']), ('estado_envio', '!=', 'programado'),
            ('create_date', '>=', fields.Datetime.now() - VENTANA_ADOPCION),
        ], order='id desc', limit=1)
        if propio:
            propio.write({'id_mensaje': datos['id_mensaje'], 'estado_envio': 'enviado', 'error_envio': False})
        return propio

    def _despues_de_mensaje(self, mensaje):
        """Lo que un mensaje nuevo cambia en la conversación: actividad, quién contesta y seguimiento."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        valores = {'ultima_actividad': max(self.ultima_actividad or mensaje.ts, mensaje.ts)}
        sin_toma = mensaje.autor == 'vendedora' and self.env.context.get('dcasa_sin_toma')
        if not sin_toma:
            # El del teléfono que no toma (2026-12-02) no cuenta como «el último»: el seguimiento mira quién escribió
            # último (``_motivo_sin_seguimiento``) y se perdería. Queda en la historia, nada más.
            valores.update({'ultimo_mensaje_texto': (mensaje.texto or self.env._('(adjunto)'))[:140],
                            'ultimo_mensaje_autor': mensaje.autor})
        if mensaje.autor == 'cliente':
            valores.update({
                'ultimo_mensaje_cliente': mensaje.ts, 'seguimiento_proximo': False,
                'seguimiento_pedido_en': False, 'seguimiento_numero_pedido': 0, 'seguimiento_reintentos': 0,
            })
            if not H.es_solo_cortesia(mensaje.texto):
                # Un «Ok» o un «gracias» no empieza la cuenta otra vez: le salían cuatro seguimientos (2026-12-23).
                valores.update({'seguimientos_enviados': 0, 'ultimo_seguimiento_en': False})
            valores['ultimo_cliente_msg_id'] = max(self.ultimo_cliente_msg_id, mensaje.id)
            if self.estado == 'cerrada':
                valores['estado'] = 'bot'
                self._aviso(self.env._('La conversación estaba cerrada y se reabrió porque el cliente escribió.'))
            if self._llego_el_otro_dia(mensaje.ts, ajustes.horario()):
                valores.update({'escribirle_el': False, 'escribirle_desde': False})   # escribió ella ese día
            if H.pide_no_contactar(mensaje.texto):
                self._marcar_no_contactar(self.env._('El cliente pidió que no lo contactemos.'))
        elif sin_toma:
            pass   # solo la actividad: el asistente sigue y su seguimiento también
        elif mensaje.autor == 'vendedora':
            valores['seguimiento_proximo'] = False
            valores['reparto_desde'] = False   # alguien del equipo le contestó (p. ej. desde el teléfono)
            valores['traspaso_sin_atender_desde'] = False
            valores.update(SIN_AVISOS_DE_NOCHE)
            valores.update(self._valores_de_pausa(ajustes, ahora, cambia_a_humano=self.estado != 'humano'))
        self.write(valores)
        if mensaje.autor == 'bot':
            self._programar_seguimiento()

    def _valores_de_pausa(self, ajustes, ahora, cambia_a_humano):
        """Estado y pausa cuando una vendedora escribe: toma la conversación o renueva la pausa (Ajustes de Juan ›
        «Cuando una persona escribe, el asistente calla»)."""
        hasta = ajustes.fin_de_pausa('atender', ahora)
        if cambia_a_humano:
            return {'estado': 'humano', 'pausada_hasta': hasta}
        if not self.pausada_hasta:
            return {}   # «hasta que la devuelvan»: se queda así
        return {'pausada_hasta': max(self.pausada_hasta, hasta) if hasta else False}

    def _marcar_no_contactar(self, motivo):
        self.ensure_one()
        partner = self.partner_id.sudo()
        if partner and not partner.dcasa_no_contactar:
            partner.write({'dcasa_no_contactar': True})
            self.sudo().message_post(body=escape(motivo), subtype_xmlid='mail.mt_note')
        self.sudo().write({'seguimiento_proximo': False, 'escribirle_el': False, 'escribirle_desde': False})

    # ------------------------------------------------------------------
    # Seguimiento: Odoo decide quién y cuándo
    # ------------------------------------------------------------------

    def _ya_compro(self):
        """¿Ya es cliente? Tiene alguna factura pagada, de antes o de después de empezar la conversación."""
        self.ensure_one()
        return bool(self.partner_id) and self.partner_id._dcasa_conv_ya_compro()

    def _compra_en_marcha(self):
        """¿Ya compró o ya pagó, aunque la factura todavía no lo diga? (pedido del dueño, 2026-12-23: seguimientos a
        quien ya había comprado). Una venta confirmada, un comprobante recibido (``pago_validacion.py``) o el aviso del
        equipo de que su pedido ya salió o ya se entregó."""
        self.ensure_one()
        cliente = self.partner_id.sudo().commercial_partner_id
        if cliente and self.env['sale.order'].sudo().search_count(
                [('partner_id', 'child_of', cliente.id), ('state', '=', 'sale')], limit=1):
            return True
        return self._equipo_cerro_el_pedido()

    def _equipo_cerro_el_pedido(self, desde=None):
        """¿Alguien del equipo escribió (también desde el teléfono) que su pedido salió, se entregó o queda en
        mandárselo?"""
        self.ensure_one()
        dominio = [('conversacion_id', '=', self.id), ('autor', '=', 'vendedora')]
        if desde:
            dominio.append(('ts', '>=', desde))
        del_equipo = self.env['dcasa.mensaje'].sudo().search(dominio, order='ts desc, id desc',
                                                             limit=MENSAJES_DEL_EQUIPO)
        return any(H.avisa_que_se_entrego(m.texto) or H.avisa_que_se_envia(m.texto) for m in del_equipo)

    def _motivo_por_compra(self):
        self.ensure_one()
        if self._ya_compro():
            return 'ya es cliente: ya compró'
        return 'ya compró o ya mandó el pago' if self._compra_en_marcha() else None

    def _con_intencion_de_compra(self):
        """¿Mostró intención de compra? Hay una oportunidad de CRM viva (ni ganada ni perdida) ligada a la conversación.

        El asistente la crea cuando el cliente muestra interés concreto (un mueble puntual, un presupuesto, quiere ir a
        la tienda) y una vendedora puede crearla con un botón. Sin oportunidad, el seguimiento no corre.
        """
        self.ensure_one()
        oportunidad = self.oportunidad_id.sudo()
        return bool(oportunidad and oportunidad.active and oportunidad.won_status == 'pending')

    def _motivo_sin_seguimiento(self, ahora=None, ajustes=None):
        """Por qué NO toca seguimiento ahora (texto corto), o ``None`` si toca. Es la regla 10 del contrato."""
        self.ensure_one()
        ahora = ahora or fields.Datetime.now()
        ajustes = ajustes or self.env['dcasa.juan.ajustes'].obtener()
        if not ajustes.canal_activo(self.canal):
            return 'el asistente está apagado'
        if ajustes.seguimiento_maximo <= 0:
            return 'el seguimiento está apagado'
        if self.estado == 'cerrada':
            return 'la conversación está cerrada'
        if not self._controla_bot(ahora):
            return 'la atiende una persona'
        if self.traspaso_sin_atender_desde and \
                self.traspaso_sin_atender_desde > ahora - timedelta(days=DIAS_ESPERA_A_UNA_PERSONA):
            return 'espera a una persona: Juan se la pasó y nadie del equipo le escribió'
        if self.partner_id.dcasa_no_contactar:
            return 'pidió que no lo contacten'
        if not self.ultimo_mensaje_cliente:
            return 'la persona nunca escribió'
        otro_dia = bool(self.escribirle_el)   # «compro el viernes» (``conversacion_otro_dia.py``)
        if not otro_dia and self.ultimo_mensaje_autor != 'bot':
            return 'el último mensaje no es del asistente'
        if self.seguimientos_enviados >= ajustes.seguimiento_maximo:
            return 'ya recibió todos los seguimientos'
        por_persona = self._motivo_por_persona(ajustes)
        if por_persona:
            return por_persona
        # «Pago el 8»: con el día anotado en su cotización no sale ningún seguimiento antes (ni ese día: le escribe la
        # cotización con el total). Antes solo se miraba cuando había un «escribirle el» (examen de Caleb, 2027-01).
        por_compra = self._motivo_del_otro_dia() if otro_dia else (
            self._motivo_por_compra() or self._motivo_por_fecha_de_pago())
        if por_compra:
            return por_compra
        if not otro_dia and not self._con_intencion_de_compra():
            return 'no mostró intención de compra'
        return None

    def _motivo_por_persona(self, ajustes):
        """El seguimiento es por PERSONA (su ficha), no por conversación (issue #25): quien escribe por WhatsApp y por
        Telegram recibía hasta dos por canal. Solo lo hace la conversación por donde la persona escribió último, y los
        seguimientos que le salieron por sus otros canales después de ese mensaje cuentan para el máximo."""
        self.ensure_one()
        if not self.partner_id:
            return None
        hermanas = self.sudo().search([('partner_id', '=', self.partner_id.id), ('id', '!=', self.id)])
        if not hermanas:
            return None
        nunca = datetime.min
        mia = (self.ultimo_mensaje_cliente or nunca, self.id)
        # Solo le quitan el turno las que podrían hacer el seguimiento ellas mismas: un «hola» por otro canal sin
        # oportunidad, un canal apagado o una conversación cerrada no dejan a la persona sin ninguno.
        podrian = hermanas.filtered(lambda h: h.estado != 'cerrada' and ajustes.canal_activo(h.canal)
                                    and h._con_intencion_de_compra())
        if any((h.ultimo_mensaje_cliente, h.id) > mia for h in podrian if h.ultimo_mensaje_cliente):
            return 'el cliente siguió por otro canal'
        desde = self.ultimo_mensaje_cliente or nunca
        otros = sum(h.seguimientos_enviados for h in hermanas
                    if h.ultimo_seguimiento_en and h.ultimo_seguimiento_en >= desde)
        if otros and self.seguimientos_enviados + otros >= ajustes.seguimiento_maximo:
            return 'ya recibió todos los seguimientos (contando sus otros canales)'
        return None

    def _seguimiento_en_camino_por_otro_canal(self):
        """¿Ya hay un seguimiento pedido al Worker por otra conversación de la misma persona? Entonces este espera (se
        pospone, no se borra)."""
        self.ensure_one()
        return bool(self.partner_id) and bool(self.sudo().search_count([
            ('partner_id', '=', self.partner_id.id), ('id', '!=', self.id), ('seguimiento_pedido_en', '!=', False)],
            limit=1))

    def _programar_seguimiento(self, desde=None):
        """Calcula y guarda ``seguimiento_proximo`` según las reglas de la dueña (ver ``horario.py``)."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        horario, regla = ajustes.horario(), ajustes.regla_seguimiento()
        ahora = fields.Datetime.now()
        for conv in self.sudo():
            proximo = False
            if conv.seguimiento_pedido_en:
                proximo = False   # ya hay uno en camino: el aviso del Worker lo cierra
            elif conv._motivo_sin_seguimiento(ahora, ajustes) is not None:
                proximo = False
            elif conv.escribirle_el:
                proximo = conv._hora_del_otro_dia(horario, regla.solo_horario_laboral) or False
            else:
                base = max(conv.ultima_actividad, desde) if desde and conv.ultima_actividad else (
                    conv.ultima_actividad or desde)
                proximo = H.proximo_seguimiento(
                    conv.seguimientos_enviados, base, conv.ultimo_seguimiento_en, regla, horario) or False
            if not proximo:
                programado = False
            elif proximo == conv.seguimiento_proximo:
                # La misma cuenta de antes (p. ej. la oportunidad cambió de etapa al volver de una caída): el atraso se
                # sigue contando desde que se programó la primera vez, o lo atrasado saldría de golpe.
                programado = conv.seguimiento_programado_en
            else:
                programado = ahora
            conv.write({'seguimiento_proximo': proximo, 'seguimiento_programado_en': programado})

    @api.model
    def _cron_seguimientos(self):
        """Cada 15 minutos: a quien le toca seguimiento, se lo pide al Worker (que redacta y envía)."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if not self.env['dcasa.juan.cliente'].configurado() or not ajustes.bot_activo_global:
            return 0
        ahora = fields.Datetime.now()
        self._saltar_seguimientos_atrasados(ahora, ajustes)
        pendientes = self.sudo().search([
            ('seguimiento_proximo', '!=', False), ('seguimiento_proximo', '<=', ahora),
            ('estado', '!=', 'cerrada')], order='seguimiento_proximo', limit=50)
        pedidos = 0
        for conv in pendientes:
            try:
                # Sin savepoint: cada seguimiento se CONFIRMA en la base antes de llamar al Worker (ver abajo).
                pedidos += 1 if conv._intentar_seguimiento(ahora, ajustes) else 0
            except Exception:   # noqa: BLE001 — un fallo no frena a los demás
                transaccion.deshacer(self.env)
                _logger.exception('Juan: falló el seguimiento de la conversación %s', conv.id)
        return pedidos

    @api.model
    def _saltar_seguimientos_atrasados(self, ahora, ajustes):
        """Lo que se atrasó más de ``seguimiento_atraso_maximo_horas`` (el sistema estuvo detenido, un despliegue, el
        asistente apagado) no sale tarde ni de golpe (issue #25): ese seguimiento se da por pasado SIN enviarse, queda
        una nota y se programa el siguiente (que también se salta si ya venció). Devuelve cuántos saltó."""
        if not ajustes.seguimiento_atraso_maximo_horas:
            return 0
        limite = ahora - timedelta(hours=ajustes.seguimiento_atraso_maximo_horas)
        saltados = 0
        # Atrasado = ya tocaba Y ya estaba programado antes del límite: uno calculado tarde (una oportunidad creada al
        # día siguiente) cuenta desde que se programó, no desde la hora (ya pasada) que dio la cuenta.
        for conv in self.sudo().search([
                ('seguimiento_proximo', '!=', False), ('seguimiento_proximo', '<', limite),
                '|', ('seguimiento_programado_en', '=', False), ('seguimiento_programado_en', '<', limite),
                ('seguimiento_pedido_en', '=', False), ('estado', '!=', 'cerrada')], order='seguimiento_proximo',
                limit=500):
            try:
                with self.env.cr.savepoint():
                    saltados += 1 if conv._saltar_seguimiento_atrasado(ahora, ajustes, limite) else 0
            except Exception:   # noqa: BLE001 — una conversación rara no deja a las demás con su atraso
                _logger.exception('Juan: no pude saltar el seguimiento atrasado de la conversación %s', conv.id)
        return saltados

    def _saltar_seguimiento_atrasado(self, ahora, ajustes, limite):
        """Salta el atrasado y, si el siguiente también venció durante la misma caída, lo salta también (si no, salía en
        esta misma vuelta del cron). El siguiente hereda el atraso: no cuenta como «programado tarde»."""
        self.ensure_one()
        if self.escribirle_el and H.a_local(ahora, ajustes.horario()).date() <= self.escribirle_el:
            return False   # el del día que dijo la clienta vale ese día entero
        saltado = False
        for __ in range(max(ajustes.seguimiento_maximo, 1)):   # cada vuelta suma uno: no da más vueltas que el máximo
            if not self.seguimiento_proximo or self.seguimiento_proximo >= limite:
                break
            if self._motivo_sin_seguimiento(ahora, ajustes):
                self.write({'seguimiento_proximo': False})   # ya no tocaba: como siempre, sin contar nada
                break
            numero = self.seguimientos_enviados + 1
            tocaba = H.texto_fecha_hora(self.seguimiento_proximo, ajustes.horario())
            if self.escribirle_el:
                numero = max(ajustes.seguimiento_maximo, numero)   # era uno solo: pasado el día, no sale ninguno
            self.write({'seguimientos_enviados': numero, 'seguimiento_proximo': False, 'seguimiento_reintentos': 0,
                        'escribirle_el': False, 'escribirle_desde': False})
            self.message_post(body=escape(self.env._(
                'Seguimiento n.º %(n)s no se envió: le tocaba el %(cuando)s y pasaron más de %(h)s horas sin poder '
                'mandarlo (por ejemplo, el sistema estuvo detenido o el asistente apagado). No se manda tarde.',
                n=numero, cuando=tocaba, h=ajustes.seguimiento_atraso_maximo_horas)),
                subtype_xmlid='mail.mt_note')
            self._programar_seguimiento()
            saltado = True
        return saltado

    def _intentar_seguimiento(self, ahora, ajustes):
        """Revisa TODO otra vez (el estado pudo cambiar desde que se programó) y, si toca, lo pide."""
        self.ensure_one()
        motivo = self._motivo_sin_seguimiento(ahora, ajustes)
        if motivo:
            self.write({'seguimiento_proximo': False})
            return False
        if self._seguimiento_en_camino_por_otro_canal():
            self.write({'seguimiento_proximo': ahora + PAUSA_REINTENTO_SEGUIMIENTO})   # espera a que ese termine
            return False
        horario = ajustes.horario()
        if ajustes.seguimiento_solo_horario_laboral and not H.dentro_de_horario(ahora, horario):
            self.write({'seguimiento_proximo': H.siguiente_horario_laboral(ahora, horario) or False})
            return False
        numero = self.seguimientos_enviados + 1
        interes, ultimo_mensaje = self._interes(), H.a_iso(self.ultima_actividad)
        # El Worker contesta DESPUÉS de haber llamado a ``/seguimiento/hecho`` (y a ``/mensaje`` con el texto que
        # envió), que escriben esta misma fila. Si esta transacción llegara a escribir después con su «foto» vieja,
        # Postgres la rechazaría («could not serialize access») o, peor, pisaría lo que el Worker ya confirmó. Por eso
        # el pedido se anota y se CONFIRMA (commit) antes de llamar, y al volver se lee todo de nuevo.
        self.write({'seguimiento_pedido_en': ahora, 'seguimiento_numero_pedido': numero, 'seguimiento_proximo': False})
        transaccion.confirmar(self.env)
        respuesta = self.env['dcasa.juan.cliente'].pedir_seguimiento(
            self.id, self.canal, self.id_externo, numero, interes=interes, ultimo_mensaje_ts=ultimo_mensaje,
            otro_dia=bool(self.escribirle_el), pedido=self._pedido_para_el_seguimiento())
        # Mientras esperaba, esta transacción volvió a abrirse (al leer la dirección del Worker) con una «foto» ANTERIOR
        # a lo que el Worker confirmó: se cierra y se lee todo de nuevo, o se vería (y se pisaría) el estado viejo.
        transaccion.confirmar(self.env)
        self.env.invalidate_all()
        if self.seguimientos_enviados >= numero:
            return True   # el Worker ya lo confirmó (enviado o descartado) mientras contestaba
        if respuesta.get('ok') and respuesta.get('resultado') == 'pospuesto':
            # El Worker no lo envió ahora (fuera de horario, asistente apagado): sin ``hecho``; se reintenta luego.
            siguiente = H.siguiente_horario_laboral(ahora, ajustes.horario()) \
                if ajustes.seguimiento_solo_horario_laboral else None
            self.write({'seguimiento_pedido_en': False, 'seguimiento_numero_pedido': 0,
                        'seguimiento_proximo': max(siguiente or ahora, ahora + PAUSA_REINTENTO_SEGUIMIENTO)})
            return False
        if respuesta.get('ok'):
            self.write({'seguimiento_reintentos': 0})   # sigue «pedido»: el aviso del Worker lo cierra
            return True
        # El Worker no lo aceptó: ya no hay nada pedido.
        self.write({'seguimiento_pedido_en': False, 'seguimiento_numero_pedido': 0})
        reintentos = self.seguimiento_reintentos + 1
        if reintentos >= MAX_REINTENTOS_SEGUIMIENTO or respuesta.get('estado_http') in (400, 404, 422):
            self.write({'seguimiento_proximo': False, 'seguimiento_reintentos': reintentos})
            self.sudo().message_post(body=escape(self.env._(
                'No pude pedirle el seguimiento n.º %(n)s al Worker: %(e)s', n=numero,
                e=respuesta.get('error') or '')), subtype_xmlid='mail.mt_note')
        else:
            self.write({'seguimiento_reintentos': reintentos,
                        'seguimiento_proximo': ahora + PAUSA_REINTENTO_SEGUIMIENTO * reintentos})
        return False

    def _interes(self):
        self.ensure_one()
        if self.oportunidad_id:
            nombre = self.oportunidad_id.name or ''
            prefijo = f'{dict(CANALES).get(self.canal, self.canal)}: '   # «WhatsApp (QR): cama queen» → «cama queen»
            return (nombre[len(prefijo):] if nombre.startswith(prefijo) else nombre)[:200]
        ultimo = self.env['dcasa.mensaje'].search([('conversacion_id', '=', self.id), ('autor', '=', 'cliente')],
                                                  order='ts desc, id desc', limit=1)
        return (ultimo.texto or '')[:200]

    def _seguimiento_hecho(self, numero, resultado, motivo=None, otro_dia=None):
        """El Worker confirmó que envió (o descartó) el seguimiento ``numero``. Idempotente. ``otro_dia``: lo descartó
        porque la clienta dijo que compra otro día («AAAA-MM-DD», o vacío si no dijo cuál)."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        motivo = (motivo or '').strip()[:200]
        pedido = bool(self.seguimiento_pedido_en) and self.seguimiento_numero_pedido == numero
        if resultado != 'enviado' and not pedido and self._ciclo_reiniciado(ahora, ajustes):
            # Un «descartado» tardío (issue #25): el cliente escribió después de que se pidió y el ciclo ya empezó de
            # nuevo; cerrarlo dejaría al ciclo nuevo sin seguimientos. Un «no me contacten» se honra igual. (Un
            # «enviado» sí cuenta siempre: el mensaje le llegó.)
            if any(clave in motivo.lower() for clave in MOTIVOS_DE_BAJA):
                self._marcar_no_contactar(
                    self.env._('El Worker descartó el seguimiento: la persona pidió no ser contactada.'))
            _logger.info('Juan: aviso tardío del seguimiento n.º %s de la conversación %s: el cliente ya reinició el '
                         'ciclo, no lo cierra.', numero, self.id)
            return {'repetido': True, 'tardio': True}
        # ¿Era el del día que dijo la clienta? Es uno solo: salga o no, se cierra.
        del_dia = pedido and bool(self.escribirle_el)
        sin_dia = {'escribirle_el': False, 'escribirle_desde': False} if del_dia else {}
        if resultado != 'enviado' and self.escribirle_el and not pedido:
            return {'repetido': True}   # ya quedó anotado el día: un aviso repetido no lo cierra
        if resultado != 'enviado' and otro_dia is not None and not del_dia \
                and self._anotar_otro_dia(otro_dia):
            return {'repetido': False}
        if resultado == 'enviado':
            if numero <= self.seguimientos_enviados:
                return {'repetido': True}
            self.write({'seguimientos_enviados': max(ajustes.seguimiento_maximo, numero) if del_dia else numero,
                        'ultimo_seguimiento_en': ahora, 'seguimiento_pedido_en': False,
                        'seguimiento_numero_pedido': 0, 'seguimiento_reintentos': 0, **sin_dia})
            texto = self.env._('Seguimiento n.º %s enviado.', numero)
            self._aviso(texto)
        else:
            # Descartado: el Worker decidió no enviarlo. Se cierra el ciclo (nunca más insistencia).
            if self.seguimientos_enviados >= ajustes.seguimiento_maximo and not self.seguimiento_pedido_en:
                return {'repetido': True}
            self.write({'seguimientos_enviados': max(ajustes.seguimiento_maximo, numero), 'seguimiento_proximo': False,
                        'seguimiento_pedido_en': False, 'seguimiento_numero_pedido': 0, **sin_dia})
            texto = self.env._('Seguimiento n.º %s descartado por el Worker.', numero)
            if any(clave in motivo.lower() for clave in MOTIVOS_DE_BAJA):
                self._marcar_no_contactar(
                    self.env._('El Worker descartó el seguimiento: la persona pidió no ser contactada.'))
        if motivo:
            texto = f'{texto} ({motivo})'
        self.sudo().message_post(body=escape(texto), subtype_xmlid='mail.mt_note')
        self._programar_seguimiento()
        return {'repetido': False}

    def _ciclo_reiniciado(self, ahora, ajustes):
        """Sin un pedido en camino para ese número: ¿el cliente escribió DESPUÉS de que se pidió? Ningún seguimiento se
        pide antes de ``seguimiento_primero_horas`` desde su último mensaje, así que si escribió hace menos que eso el
        aviso es de un ciclo anterior. (Si Odoo no oyó la respuesta del Worker, el cliente no escribió: sí cuenta.)"""
        self.ensure_one()
        return bool(self.ultimo_mensaje_cliente) and \
            self.ultimo_mensaje_cliente > ahora - timedelta(hours=ajustes.seguimiento_primero_horas)

    @api.model
    def _cron_mantenimiento(self):
        """Cada 5 minutos: reintenta envíos y avisos, devuelve las pausas vencidas y cierra seguimientos sin aviso."""
        # Primero el recordatorio de pago (models/recordatorio_pago.py): lo que deja «por enviar» sale en esta vuelta.
        self._cron_recordatorios_de_pago()
        # El comprobante de las facturas pagadas sin «Pago correcto» (comprobante_whatsapp.py): sale en esta vuelta.
        # Aparte, en su savepoint: si falla, el resto del mantenimiento (envíos, avisos, pausas) sigue igual.
        try:
            with self.env.cr.savepoint():
                self.env['account.move']._dcasa_cron_comprobantes_por_whatsapp()
        except Exception:   # noqa: BLE001 — los comprobantes nunca frenan el mantenimiento
            _logger.exception('Juan: falló el envío de comprobantes por WhatsApp; el mantenimiento sigue.')
        try:
            with self.env.cr.savepoint():
                self.env['dcasa.pago.validacion']._cron_sacar_resueltos()
        except Exception:   # noqa: BLE001 — la lista del Inicio nunca frena el mantenimiento
            _logger.exception('Juan: falló sacar los comprobantes ya resueltos; el mantenimiento sigue.')
        self.env['dcasa.mensaje']._cron_enviar_programados()
        self.env['dcasa.mensaje']._cron_reintentar_envios()
        vencidas = self.sudo().search([('estado', '=', 'humano'), ('pausada_hasta', '!=', False),
                                       ('pausada_hasta', '<=', fields.Datetime.now())])
        for conv in vencidas:
            conv._normalizar_pausa()
            conv.estado_pendiente_de_avisar = True
        self._reintentar_avisos_de_estado()
        self._cerrar_seguimientos_sin_aviso()
        self._avisar_clientes_esperando()
        self.env['dcasa.presencia']._limpiar()
        self.env['dcasa.telegram_borrador']._purgar_vencidos()
        # El menú de botones de Telegram, a los chats que todavía no lo tienen (telegram_menu.py; nunca falla).
        self.env['brian.telegram.enlace']._menu_repartir()

    @api.model
    def _avisar_clientes_esperando(self):
        """Avisa por Telegram de cada cliente que lleva más de ``aviso_espera_minutos`` sin respuesta de una persona.

        Una vez por espera (si el cliente vuelve a escribir y nadie contesta, se vuelve a avisar). Va a quien atiende la
        conversación; si nadie la atiende o no tiene Telegram, a las personas de siempre. No avisa fuera del horario
        laboral (si así se pidió, o con «De noche nadie recibe clientes») ni de esperas de más de un día (ya son otra
        cosa), ni del cliente de la noche que todavía espera su turno en el reparto (le llega en la lista de la mañana a
        quien le toque: ``_avisar_lo_de_la_noche``), salvo que ya se haya avisado a todas porque no había nadie al
        abrir. Devuelve cuántos avisos mandó.
        """
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if ajustes.aviso_espera_minutos <= 0:
            return 0
        ahora = fields.Datetime.now()
        if (ajustes.aviso_espera_solo_horario or ajustes.reparto_nadie_de_noche) and \
                not H.dentro_de_horario(ahora, ajustes.horario()):
            return 0
        esperando = self.sudo().search([
            ('estado', '=', 'humano'), ('ultimo_mensaje_autor', '=', 'cliente'),
            ('ultimo_mensaje_cliente', '<=', ahora - timedelta(minutes=ajustes.aviso_espera_minutos)),
            ('ultimo_mensaje_cliente', '>=', ahora - timedelta(hours=HORAS_MAXIMAS_DE_ESPERA_AVISADA)),
            # El de la noche que espera su turno se avisa en la lista de quien lo reciba; el que ya se avisó a todas (no
            # había nadie al abrir) se recuerda como de día si el cliente insiste.
            '|', ('aviso_de_noche', '=', False), ('aviso_de_noche_a_todas', '=', True),
        ], order='ultimo_mensaje_cliente', limit=50)
        avisos = 0
        sin_avisar = esperando.filtered(
            lambda c: not c.espera_avisada_en or c.espera_avisada_en < c.ultimo_mensaje_cliente)
        for conv in sin_avisar:
            conv.espera_avisada_en = ahora   # primero: si el aviso falla no se repite cada 5 minutos
            minutos = int((ahora - conv.ultimo_mensaje_cliente).total_seconds() // 60)
            enviados = 0
            if conv.asignada_a:
                enviados = conv._avisar_por_telegram(conv._texto_espera(minutos, para_quien_lo_tiene=True),
                                                     usuarios=conv.asignada_a, acciones=True, seguir=True)
            if not enviados:
                conv._avisar_por_telegram(conv._texto_espera(minutos, para_quien_lo_tiene=False), acciones=True,
                                          seguir=True)
            avisos += 1
        return avisos

    @api.model
    def _reintentar_avisos_de_estado(self):
        if not self.env['dcasa.juan.cliente'].configurado():
            return
        for conv in self.sudo().search([('estado_pendiente_de_avisar', '=', True)], limit=50):
            conv._avisar_estado_al_worker()

    @api.model
    def _cerrar_seguimientos_sin_aviso(self):
        """Un seguimiento pedido hace > 24 h sin aviso del Worker: si salió un mensaje del asistente
        después de pedirlo se da por enviado; si no, se cierra el ciclo (nunca se insiste a ciegas)."""
        limite = fields.Datetime.now() - ESPERA_CONFIRMACION_SEGUIMIENTO
        for conv in self.sudo().search([
                ('seguimiento_pedido_en', '!=', False), ('seguimiento_pedido_en', '<=', limite)]):
            salio = self.env['dcasa.mensaje'].search_count([
                ('conversacion_id', '=', conv.id), ('autor', '=', 'bot'), ('ts', '>=', conv.seguimiento_pedido_en)])
            conv._seguimiento_hecho(conv.seguimiento_numero_pedido or 1, 'enviado' if salio else 'descartado',
                                    None if salio else 'sin confirmación del Worker')

    # ------------------------------------------------------------------
    # Avisar al Worker del cambio de estado (tomar / devolver)
    # ------------------------------------------------------------------

    def _avisar_estado_al_worker(self):
        """``POST /odoo/estado``. Si falla queda pendiente y se reintenta; el estado de Odoo manda de todos modos
        porque el Worker pregunta ``GET /estado`` justo antes de enviar."""
        for conv in self.sudo():
            if not self.env['dcasa.juan.cliente'].configurado():
                conv.estado_pendiente_de_avisar = False
                continue
            humano = conv.estado == 'humano' and not conv._controla_bot()
            respuesta = self.env['dcasa.juan.cliente'].cambiar_estado(
                conv.canal, conv.id_externo, 'humano' if humano else 'bot',
                pausada_hasta=H.a_iso(conv.pausada_hasta) if humano else None,
                nota=None if humano else conv.nota_para_el_bot)
            conv.estado_pendiente_de_avisar = not respuesta.get('ok')

    # ------------------------------------------------------------------
    # Botones de la bandeja
    # ------------------------------------------------------------------

    def _poner_en_humano(self, usuario=None, minutos=None, cuando='atender'):
        """El asistente calla: por ``minutos`` (0 = hasta que la devuelvan) o lo que digan los ajustes para ``cuando``
        (``'atender'``: una persona la toma; ``'pasar'``: el asistente la pasó; ver ``fin_de_pausa``)."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        if minutos is None:
            hasta = ajustes.fin_de_pausa(cuando, ahora)
        else:
            hasta = ahora + timedelta(minutes=minutos) if minutos else False
        for conv in self.sudo():
            valores = {'estado': 'humano', 'pausada_hasta': hasta,
                       'seguimiento_proximo': False, 'nota_para_el_bot': False}
            if usuario:
                # Una persona la toma: es suya (el reparto ya no la mueve, y lo de la noche ya no se avisa).
                valores.update({'asignada_a': usuario.id, 'reparto_desde': False, **SIN_AVISOS_DE_NOCHE})
            conv.write(valores)

    def _accion_abrir_en_panel(self):
        """La pantalla de Conversaciones con esta conversación a la vista (desde el CRM o la ficha del contacto)."""
        self.ensure_one()
        accion = self.env['ir.actions.actions']._for_xml_id('dcasa_conversaciones.accion_conversaciones')
        accion['params'] = {'conversacion_id': self.id}
        return accion

    def action_atender(self):
        """«Atender»: el asistente calla, la conversación pasa a la vendedora y el Worker se entera. El cliente que
        atiende otra vendedora activa no se toma desde aquí (no hay cómo preguntar): se toma desde Conversaciones."""
        self._exigir_vendedora()
        self.check_access('write')
        self._exigir_confirmacion_para_tomar(self.env.user)
        self._tomar(self.env.user)
        return True

    def action_devolver_al_bot(self):
        """«Devolver al asistente»: vuelve a contestar el bot; su seguimiento cuenta desde ahora."""
        self._exigir_vendedora()
        self.check_access('write')
        self._exigir_que_no_se_lo_quite(self.env.user, self.env._('devolverlo al asistente'))
        self._devolver(self.env.user)
        return True

    def action_traspaso_atendido(self):
        """«Ya la atendí»: Juan la pasó a una persona y alguien del equipo la atendió por otro lado (una llamada, en la
        tienda). Deja de «esperar a una persona» y Juan puede volver a hacerle seguimiento."""
        self._exigir_vendedora()
        self.check_access('write')
        ahora = fields.Datetime.now()
        for conv in self.sudo().filtered('traspaso_sin_atender_desde'):
            # Ya la atendió una persona: deja de esperar al reparto (no cuenta para el tope ni pasa a otra).
            conv.write({'traspaso_sin_atender_desde': False, 'reparto_desde': False, **SIN_AVISOS_DE_NOCHE})
            conv._aviso(self.env._('%s marcó que ya atendió a esta persona.', self.env.user.name))
            conv._programar_seguimiento(desde=ahora)
            conv._notificar_panel('estado')
        return True

    def action_cerrar(self):
        self._exigir_vendedora()
        self.check_access('write')
        self._exigir_que_no_se_lo_quite(self.env.user, self.env._('cerrar la conversación'))
        self._cerrar(self.env.user)
        return True

    # ------------------------------------------------------------------
    # Tomar, devolver, cerrar: UNA sola ruta para los botones y para la API de la pantalla
    # ------------------------------------------------------------------

    def _tomar(self, usuario, minutos=None):
        """Una persona toma la conversación: el asistente calla (por ``minutos`` o lo que digan los ajustes). Si era el
        cliente que atendía otra vendedora, queda dicho (ver ``_cambio_de_mano``); quien llama ya pidió la
        confirmación cuando hacía falta (``_exigir_confirmacion_para_tomar``)."""
        horario = self.env['dcasa.juan.ajustes'].obtener().horario()
        anteriores = {conv.id: conv._vendedora_que_lo_atiende(usuario) for conv in self}
        del_reparto = self.sudo().filtered('reparto_desde')
        self._poner_en_humano(usuario=usuario, minutos=minutos)
        for conv in self.sudo():
            # Queda en el libro del reparto: quien la tomó la está atendiendo y «pasar a otra si no contesta» no la
            # toca.
            anterior = anteriores[conv.id]
            if anterior:
                frase = conv._cambio_de_mano(anterior, usuario, 'atender')
            else:
                conv._registrar_asignacion_a_mano(usuario)
                frase = self.env._('%s tomó la conversación.', usuario.name)
            if conv.pausada_hasta:
                texto = self.env._('%(frase)s El asistente calla hasta %(hasta)s.',
                                   frase=frase, hasta=H.texto_fecha_hora(conv.pausada_hasta, horario))
            else:
                texto = self.env._('%s El asistente calla hasta que se la devuelvan.', frase)
            conv._aviso(texto)
            conv._notificar_panel('estado')
        self._avisar_estado_al_worker()
        if del_reparto:
            del_reparto._adelantar_reparto()

    def _devolver(self, usuario, nota=None):
        """Vuelve a contestar el asistente; la nota (opcional) se la lee en cada respuesta."""
        nota = ' '.join(str(nota or '').split())[:MAX_NOTA_PARA_EL_BOT] or False
        ahora = fields.Datetime.now()
        for conv in self.sudo():
            conv.write({'estado': 'bot', 'pausada_hasta': False, 'nota_para_el_bot': nota, 'reparto_desde': False,
                        'traspaso_sin_atender_desde': False, **SIN_AVISOS_DE_NOCHE})
            conv._programar_seguimiento(desde=ahora)
            texto = self.env._('%s devolvió la conversación al asistente.', usuario.name)
            if nota:
                texto = f'{texto} ' + self.env._('Nota para el asistente: %s', nota)
            conv._aviso(texto)
            conv._notificar_panel('estado')
        self._avisar_estado_al_worker()

    def _cerrar(self, usuario):
        for conv in self.sudo():
            conv.write({'estado': 'cerrada', 'pausada_hasta': False, 'seguimiento_proximo': False,
                        'nota_para_el_bot': False, 'reparto_desde': False, 'traspaso_sin_atender_desde': False,
                        **SIN_AVISOS_DE_NOCHE})
            conv._aviso(self.env._('%s cerró la conversación.', usuario.name))
            conv._notificar_panel('estado')

    # ------------------------------------------------------------------
    # Avisos en el hilo y en las pantallas abiertas
    # ------------------------------------------------------------------

    def _aviso(self, texto):
        """Una línea del sistema dentro del hilo («Ana tomó la conversación»). No sale por el canal."""
        self.ensure_one()
        return self.env['dcasa.mensaje']._crear_interno(self.sudo(), 'aviso', texto)

    def _dcasa_puede_escribir_ya(self, ajustes=None, ahora=None):
        """¿El asistente puede escribirle ahora por esta conversación, sin una plantilla de Meta? (WhatsApp por QR y
        Telegram, siempre; WhatsApp de la API oficial, Instagram y Messenger, dentro de las 24 h desde su último
        mensaje, con una hora de margen.) El «No contactar» lo mira quien llama."""
        self.ensure_one()
        conv = self.sudo()
        ajustes = ajustes or self.env['dcasa.juan.ajustes'].obtener()
        ahora = ahora or fields.Datetime.now()
        if not conv.id_externo or not ajustes.canal_activo(conv.canal):
            return False
        if conv.canal in CANALES_CON_VENTANA:
            return bool(conv.ultimo_mensaje_cliente) and conv.ultimo_mensaje_cliente >= ahora - VENTANA_SEGURA
        return True

    def _dcasa_escribir_como_asistente(self, texto):
        """El mensaje queda «por enviar» a nombre del asistente (Juan sigue atendiendo y lo ve en su historia) y se
        adelanta el cron que manda lo pendiente: sale en cuanto se confirme esta transacción. Si el Worker no responde,
        se reintenta como cualquier otro (nada se pierde: al agotarse queda «No se pudo enviar» a la vista)."""
        self.ensure_one()
        conv = self.sudo()
        Mensaje = self.env['dcasa.mensaje']
        mensaje, _creado = Mensaje._crear_si_no_existe({
            'conversacion_id': conv.id, 'id_mensaje': Mensaje._id_local(), 'direccion': 'saliente', 'autor': 'bot',
            'texto': texto, 'ts': fields.Datetime.now(), 'origen': 'odoo', 'estado_envio': 'por_enviar'})
        conv._notificar_panel('mensaje', mensaje)
        cron = self.env.ref(CRON_DE_ENVIOS, raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()
        return mensaje

    def _usuarios_del_panel(self):
        grupo = self.env.ref(GRUPO_VENDEDORA)
        # all_group_ids: la gerencia también es de ventas por herencia de grupos, aunque no lo tenga marcado. Solo
        # personas: un agente de IA no es del equipo del panel (no recibe avisos ni turnos, no se le pasa nada).
        return self.env['res.users'].sudo().search(
            [('all_group_ids', 'in', grupo.ids), ('share', '=', False)])._dcasa_solo_personas()

    def _notificar_panel(self, evento, mensaje=None, activo=None):
        """Avisa por el bus de Odoo a las pantallas abiertas que algo cambió (mensaje nuevo, estado, etiquetas…).

        Viaja SOLO ids y estado, nunca el texto: el bus guarda lo que se envía y una pantalla pide el detalle
        con sus permisos. Un fallo aquí jamás tumba lo que se estaba haciendo.
        """
        for conv in self.sudo():
            try:
                with self.env.cr.savepoint():
                    carga = {
                        'evento': evento, 'conversacion_id': conv.id, 'estado': conv.estado,
                        'asignada_a': conv.asignada_a.id or None, 'ultima_actividad': H.a_iso(conv.ultima_actividad),
                        'mensaje_id': mensaje.id if mensaje else None,
                        'autor': mensaje.autor if mensaje else None,
                    }
                    if activo is not None:
                        carga['activo'] = bool(activo)
                    for usuario in conv._usuarios_del_panel():
                        usuario._bus_send(CANAL_BUS, carga)
            except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
                # No es del aviso: al entrar al savepoint se escriben las escrituras pendientes de la petición, y si
                # chocaron con otra transacción hay que repetir TODA la petición (Odoo lo hace si el error sube).
                raise
            except Exception:   # noqa: BLE001 — avisar a las pantallas es un extra
                _logger.exception('Juan: no se pudo avisar a las pantallas (conversación %s)', conv.id)

    @api.model
    def _notificar_recibos(self, cambios):
        """Palomitas y reacciones nuevas: UN aviso por persona del equipo con todos los cambios de la tanda.

        Son muchos (tres por mensaje), así que el aviso es liviano: solo ids y el estado (ni texto ni emoji). La
        pantalla que tiene abierta esa conversación pone la palomita al día sin pedir nada al servidor (y, si es una
        reacción o algo que no llegó, trae el hilo). No es un mensaje nuevo: no suena, no sube «sin leer» ni mueve la
        lista. Un fallo aquí jamás tumba lo que se estaba haciendo.
        """
        if not cambios:
            return
        try:
            with self.env.cr.savepoint():
                carga = {'evento': 'recibos', 'cambios': cambios[:200]}
                for usuario in self._usuarios_del_panel():
                    usuario._bus_send(CANAL_BUS, carga)
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise
        except Exception:   # noqa: BLE001 — avisar a las pantallas es un extra
            _logger.exception('Juan: no se pudo avisar a las pantallas de %s palomitas o reacciones', len(cambios))

    def _nombre_de_pila(self):
        """El primer nombre del cliente, o vacío si solo tenemos el provisional («WhatsApp 6123-4567»)."""
        self.ensure_one()
        partner = self.partner_id.sudo()
        nombre = (partner.name or '').strip()
        Partner = self.env['res.partner']
        if not nombre or nombre in (
                Partner._dcasa_conv_nombre_provisional(self.canal, self.id_externo),
                Partner._dcasa_conv_nombre_provisional(self.canal, self.id_externo, partner.phone)):
            return ''
        return nombre.split()[0]

    def action_enviar(self):
        """Escribir desde Odoo: el mensaje sale por el Worker; si no responde, queda «por enviar» y se reintenta. Al
        cliente que atiende otra vendedora activa no se le escribe desde aquí (no hay cómo preguntar)."""
        self._exigir_vendedora()
        self.check_access('write')
        self.ensure_one()
        self._exigir_confirmacion_para_tomar(self.env.user)
        texto = (self.borrador or '').strip()
        adjuntos = self.borrador_adjunto_ids
        if not texto and not adjuntos:
            raise UserError(self.env._('Escribe algo o adjunta un archivo antes de enviar.'))
        mensaje = self._crear_mensaje_de_odoo(texto, adjuntos)
        self.sudo().write({'borrador': False, 'borrador_adjunto_ids': [(5, 0, 0)]})
        mensaje._enviar()
        if mensaje.exists() and mensaje.estado_envio != 'enviado':
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                'title': self.env._('Quedó por enviar'),
                'message': self.env._('El Worker no respondió. Tu mensaje no se pierde: se reintenta solo.'),
                'type': 'warning', 'sticky': False}}
        return True

    def _crear_mensaje_de_odoo(self, texto, adjuntos=None, usuario=None, programado_para=None, cita=None):
        """Registra lo que una vendedora escribe en Odoo y toma la conversación.

        Sale «por enviar»; con ``programado_para`` (UTC) queda «programado»: no toma la conversación ni cambia nada
        hasta que llegue la hora (``_despachar_programado``). ``cita``: el mensaje al que responde («Responder»).
        """
        self.ensure_one()
        usuario = usuario or self.env.user
        conv = self.sudo()
        ahora = fields.Datetime.now()
        cita = (cita or self.env['dcasa.mensaje']).sudo()
        mensaje, _creado = self.env['dcasa.mensaje']._crear_si_no_existe({
            'conversacion_id': conv.id, 'id_mensaje': self.env['dcasa.mensaje']._id_local(), 'direccion': 'saliente',
            'autor': 'vendedora', 'texto': texto or False, 'ts': programado_para or ahora, 'origen': 'odoo',
            'usuario_id': usuario.id, 'estado_envio': 'programado' if programado_para else 'por_enviar',
            'programado_para': programado_para or False,
            # Sin copia de lo citado: se lee del original (si se borra, se borra también de aquí; revisión 2026-11-07).
            'cita_id': cita.id or False, 'cita_id_canal': (cita._id_canal_para_citar() if cita else '') or False})
        if adjuntos:
            mensaje.with_context(**{CLAVE_SISTEMA: True}).write({'adjunto_ids': [(4, a.id) for a in adjuntos]})
            adjuntos.sudo().write({'res_model': 'dcasa.mensaje', 'res_id': mensaje.id})
        if programado_para:
            conv._notificar_panel('mensaje', mensaje)
            return mensaje
        conv._tomar_al_enviar(mensaje, texto, usuario, ahora)
        return mensaje

    def _tomar_al_enviar(self, mensaje, texto, usuario, ahora):
        """Lo que pasa en la conversación cuando una vendedora le escribe al cliente: la toma y el asistente calla."""
        self.ensure_one()
        conv = self.sudo()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        la_tomo = conv.estado != 'humano'
        anterior = conv._vendedora_que_lo_atiende(usuario)
        del_reparto = bool(conv.reparto_desde)
        conv.write({
            'ultima_actividad': ahora, 'ultimo_mensaje_texto': (texto or self.env._('(adjunto)'))[:140],
            'ultimo_mensaje_autor': 'vendedora', 'seguimiento_proximo': False, 'asignada_a': usuario.id,
            'nota_para_el_bot': False, 'reparto_desde': False, 'traspaso_sin_atender_desde': False,
            **SIN_AVISOS_DE_NOCHE, **conv._valores_de_pausa(ajustes, ahora, cambia_a_humano=la_tomo)})
        mensaje._publicar_en_chatter()
        if anterior:
            # Era el cliente de otra vendedora (quien llama ya pidió la confirmación si estaba activa).
            conv._aviso(conv._cambio_de_mano(anterior, usuario, 'escribir'))
        elif la_tomo:
            conv._aviso(self.env._('%s tomó la conversación al escribir. El asistente calla.', usuario.name))
        conv._notificar_panel('mensaje', mensaje)
        if del_reparto:
            conv._adelantar_reparto()

    def _guardar_foto_de_perfil(self, contenido):
        """Valida y guarda la foto de perfil (bytes). Devuelve ``True`` si quedó guardada.

        Solo JPEG, PNG o WebP de verdad (por sus primeros bytes, no por lo que diga el nombre), de hasta
        ``A.MAX_FOTO_DE_PERFIL`` y de tamaño razonable; se reduce y se guarda en la conversación (no en el contacto).
        """
        self.ensure_one()
        foto = A.imagen_de_perfil(contenido)
        if not foto:
            return False
        huella = hashlib.sha256(foto).hexdigest()
        conv = self.sudo()
        if conv.foto_perfil_en and conv.foto_perfil_huella == huella:
            conv.write({'foto_perfil_en': fields.Datetime.now()})   # la misma foto: no se guarda otro archivo
            return True
        conv.write({'foto_perfil': base64.b64encode(foto), 'foto_perfil_huella': huella,
                    'foto_perfil_en': fields.Datetime.now()})
        return True

    def _despachar_programado(self, mensaje):
        """Llegó la hora de un mensaje programado: sale como uno nuevo (queda al final del hilo) y toma la conversación.

        Devuelve el mensaje nuevo, «por enviar». El programado desaparece: sus archivos pasan al nuevo.
        """
        self.ensure_one()
        if self._programado_no_sale(mensaje):
            return self.env['dcasa.mensaje']   # el cliente ahora lo atiende otra vendedora: no sale (ya quedó dicho)
        usuario = mensaje.usuario_id or self.env.user
        nuevo = self._crear_mensaje_de_odoo(mensaje.texto, mensaje.adjunto_ids.sudo(), usuario=usuario,
                                            cita=mensaje.cita_id)
        mensaje.with_context(**{CLAVE_SISTEMA: True}).write({'adjunto_ids': [(5, 0, 0)]})
        mensaje.sudo().unlink()
        self._aviso(self.env._('Salió el mensaje que %s dejó programado.', usuario.name))
        return nuevo

    def action_reintentar_envios(self):
        self._exigir_vendedora()
        self.mensaje_ids.filtered(lambda m: m.estado_envio in ('por_enviar', 'fallido') and m.origen == 'odoo') \
            .action_reintentar()
        return True

    def action_crear_oportunidad(self):
        self._exigir_vendedora()
        self.check_access('write')
        self.ensure_one()
        lead, nueva = self._oportunidad(resumen=self.env._('Creada por %s desde la bandeja.', self.env.user.name),
                                        interes=None, usuario=self.env.user)
        return {'type': 'ir.actions.act_window', 'res_model': 'crm.lead', 'res_id': lead.id, 'view_mode': 'form',
                'name': lead.name, 'target': 'current'}

    def action_ver_oportunidad(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'crm.lead', 'res_id': self.oportunidad_id.id,
                'view_mode': 'form', 'name': self.oportunidad_id.name}

    # ------------------------------------------------------------------
    # Oportunidad y notas (las usan los botones y las herramientas del asistente)
    # ------------------------------------------------------------------

    def _oportunidad(self, resumen, interes=None, presupuesto=None, usuario=None, zona=None, cuando=None):
        """La oportunidad de CRM de esta conversación: la abierta si ya hay una reciente; si no, una nueva.

        Devuelve ``(lead, nueva)``. No duplica: una oportunidad abierta de los últimos 30 días del
        mismo cliente se reutiliza (el resumen nuevo queda como nota en ella). ``zona`` y ``cuando`` son lo que
        dijo el cliente: llenan lo que esté vacío y nunca pisan lo que ya escribió una persona.
        """
        self.ensure_one()
        Lead = self.env['crm.lead'].sudo()
        ahora = fields.Datetime.now()
        abierta = self.oportunidad_id.sudo() if (
            self.oportunidad_id and self.oportunidad_id.active and self.oportunidad_id.won_status == 'pending') \
            else Lead
        if not abierta and self.partner_id:
            abierta = Lead.search([
                ('partner_id', '=', self.partner_id.id), ('type', '=', 'opportunity'), ('won_status', '=', 'pending'),
                ('create_date', '>=', ahora - OPORTUNIDAD_RECIENTE)], order='id desc', limit=1)
        etiqueta = dict(CANALES).get(self.canal, self.canal)
        nota = Markup('<p><strong>%s</strong></p><p>%s</p>') % (
            escape(self.env._('Desde la conversación de %s', etiqueta)), escape(resumen or ''))
        if abierta:
            if not abierta.dcasa_conversacion_ids and not abierta.dcasa_auto_off:
                # La creó una persona a mano: se liga a la conversación, pero el CRM automático no la mueve.
                abierta.with_context(dcasa_auto=True).write({
                    'dcasa_auto_off': True,
                    # Sin temperatura saldría de primera en la lista (los vacíos van primero de mayor a menor).
                    'dcasa_temperatura': abierta.dcasa_temperatura or R.FRIO,
                    'dcasa_temperatura_motivo': (
                        abierta.dcasa_temperatura_motivo or self.env._('la maneja una persona'))})
            abierta._dcasa_publicar_nota(nota)   # sin repetir la misma nota (issue #25)
            if presupuesto and not abierta.expected_revenue:
                abierta.write({'expected_revenue': presupuesto})
            if not self.oportunidad_id:
                self.sudo().write({'oportunidad_id': abierta.id})
            self._despues_de_oportunidad(abierta, zona, cuando)
            return abierta, False
        partner = self.partner_id.sudo()
        titulo = (interes or resumen or self.env._('Consulta')).strip().replace('\n', ' ')
        valores = {
            'name': f'{etiqueta}: {titulo}'[:120],
            'type': 'opportunity',
            'partner_id': partner.id,
            'phone': partner.phone or False,
            'email_from': partner.email or False,
            'description': nota,
            'user_id': (usuario or self.asignada_a).id if (usuario or self.asignada_a) else False,
        }
        if presupuesto and presupuesto > 0:
            valores['expected_revenue'] = presupuesto
        lead = Lead.with_context(mail_create_nosubscribe=True).create(valores)
        self.sudo().write({'oportunidad_id': lead.id})
        self._aviso(self.env._('Se creó la oportunidad «%s».', lead.name))
        self._notificar_panel('estado')
        self._despues_de_oportunidad(lead, zona, cuando)
        return lead, True

    def _despues_de_oportunidad(self, lead, zona=None, cuando=None):
        """Los datos que dijo el cliente y su temperatura, al momento. Nada de esto puede tumbar a quien llamó."""
        if zona or cuando:
            lead._dcasa_seguro('datos del cliente', lambda: lead._dcasa_anotar_datos(zona, cuando))
        if lead._dcasa_activo():
            lead._dcasa_seguro('temperatura', lambda: lead._dcasa_manejables() and lead._dcasa_recalcular_temperatura())

    def _ligar_cotizacion(self, orden):
        """La cotización hecha desde esta conversación queda ligada a su oportunidad (se crea si no hay).

        Sin esto Odoo no sabe qué oportunidad terminó en venta: ni «Propuesta» ni «Ganada» se podrían deducir.
        Pedir una cotización ES interés concreto. Devuelve la oportunidad, o ``None`` si algo falló (la cotización ya
        estaba hecha y no se toca).
        """
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                texto = ', '.join(
                    f'{linea.product_uom_qty:g} × {linea.product_id.display_name}'
                    for linea in orden.sudo().order_line if not linea.display_type)[:200]
                lead, _nueva = self._oportunidad(
                    resumen=self.env._('Cotización %(numero)s: %(texto)s.', numero=orden.name, texto=texto),
                    interes=texto[:100] or orden.name)
                orden.sudo().write({'opportunity_id': lead.id})
            return lead
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise   # Odoo repite toda la petición; tragarlo dejaría la cotización sin oportunidad para siempre
        except Exception:   # noqa: BLE001 — ligar es un extra: no puede tumbar la cotización ya hecha
            _logger.exception('No pude ligar la cotización %s a una oportunidad.', orden.id)
            self.env.invalidate_all()
            return None

    def _nota_en_ficha(self, nota, titulo=None):
        """Nota interna en el chatter de la ficha del cliente."""
        self.ensure_one()
        partner = self.partner_id.sudo()
        cuerpo = Markup('<p><strong>%s</strong></p><p>%s</p>') % (
            escape(titulo or self.env._('Nota del asistente')), escape((nota or '')[:MAX_NOTA]))
        partner.message_post(body=cuerpo, message_type='comment', subtype_xmlid='mail.mt_note',
                             author_id=self.env['dcasa.mensaje']._partner_del_bot().id)

    # ------------------------------------------------------------------
    # Pasar a una vendedora (herramienta del asistente)
    # ------------------------------------------------------------------

    def _pasar_a_vendedora(self, motivo, urgencia='normal'):
        """Pausa al asistente, deja una actividad y avisa. Devuelve lo que el asistente le dice al cliente.

        De noche, con «De noche nadie recibe clientes» (Ajustes de Juan), no se le da a nadie ni se avisa por Telegram:
        queda esperando la apertura (``_dejar_para_la_manana``). La actividad y el aviso en el hilo, como siempre."""
        self.ensure_one()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        horario = ajustes.horario()
        dentro = H.dentro_de_horario(ahora, horario)
        de_noche = not dentro and ajustes.reparto_nadie_de_noche
        urgente = urgencia == 'alta'
        self._poner_en_humano(cuando='pasar')
        # Espera a una persona hasta que alguien del equipo le escriba (aunque la pausa venza): sin «¿sigues
        # interesado?».
        self.sudo().write({'traspaso_sin_atender_desde': ahora})
        if de_noche:
            frase_de_noche = self._dejar_para_la_manana(motivo, urgente)
            por_turno, regla, sin_nadie, razon = self.env['res.users'], '', False, ''
        else:
            # Si era un cliente de la noche que espera su turno, este aviso es el que vale: la vuelta siguiente del
            # reparto ya no lo avisa otra vez como «de la noche» (lo que mandó, si falta avisarlo, sí).
            self.sudo().write(SIN_PEDIDO_DE_NOCHE)
            reparto = self._repartir()
            frase_de_noche = None
            por_turno, regla, sin_nadie, razon = reparto.usuario, reparto.regla, reparto.sin_nadie, reparto.razon
        responsable = self.asignada_a or ajustes.responsable_id or self.env.ref('base.user_admin', False)
        cliente = self.partner_id.display_name or self.id_externo
        resumen = self.env._('%(u)sAtender a %(c)s (%(canal)s)', u='URGENTE: ' if urgente else '', c=cliente,
                             canal=dict(CANALES).get(self.canal, self.canal))
        if responsable:
            self.sudo().activity_schedule(
                'mail.mail_activity_data_todo', summary=resumen[:200],
                note=escape((motivo or '')[:MAX_NOTA]) or False, user_id=responsable.id)
        if not de_noche:
            # Fuera de horario sin el interruptor: se avisa como de día, y el aviso dice qué le prometió Juan.
            cuando = None if dentro else H.cuando_atienden(ahora, horario).rstrip('.')
            # Le tocó (por turno o porque ya era su cliente): el aviso va a ella (si tiene Telegram vinculado; si no, a
            # las de siempre).
            enviados = self._avisar_por_telegram(
                self._texto_traspaso(motivo, urgente, para_ella=True, misma=regla == 'misma', cuando=cuando),
                usuarios=por_turno, acciones=True, seguir=True) if por_turno else 0
            if not enviados:
                self._avisar_por_telegram(self._texto_traspaso(
                    motivo, urgente, para_ella=False, sin_nadie=sin_nadie, cuando=cuando), acciones=True, seguir=True)
        self._aviso(self.env._('El asistente pasó la conversación a una vendedora. Motivo: %s',
                               (motivo or '—')[:300]))
        if frase_de_noche:
            self._aviso(frase_de_noche)
        elif por_turno:
            self._aviso(razon)
        elif sin_nadie:
            self._aviso(self.env._(
                'Nadie estaba disponible para recibirla: la tarea quedó con %s y se avisó a todo el equipo.',
                responsable.name if responsable else '—'))
        self._notificar_panel('estado')
        return self._respuesta_del_traspaso(ahora, horario, dentro, urgente)

    def _respuesta_del_traspaso(self, ahora, horario, dentro, urgente):
        """Lo que el asistente le dice al cliente al pasarlo a una vendedora (también al sumar otro comprobante a uno
        que espera validación, ``pago_validacion.py``)."""
        cuando = H.cuando_atienden(ahora, horario)
        if dentro:
            texto = self.env._(
                'Listo, ya avisé a una vendedora para que te atienda por aquí. Ella te escribe en cuanto pueda.')
        else:
            texto = self.env._('Ya dejé tu consulta anotada para una vendedora. Te escribe %s.', cuando.rstrip('.'))
        return {'texto_para_el_cliente': texto, 'dentro_de_horario': dentro, 'urgente': urgente}

    def _asignar_por_turno(self):
        """Con el reparto «por turnos», asigna la conversación a quien lleva más tiempo sin recibir una, de entre
        las vendedoras disponibles (Gerencia, las administradoras y las que Gerencia sacó del reparto no entran).
        Devuelve a quién le tocó, o vacío si no hay reparto, ya la tenía una vendedora o no hay nadie disponible
        (entonces sigue el camino de siempre: el responsable por defecto). El reparto «parejo» no pasa por aquí: ver
        ``_repartir``."""
        self.ensure_one()
        if self._tiene_duena_que_recibe() or self.env['dcasa.juan.ajustes'].obtener().reparto_modo != 'turnos':
            return self.env['res.users']
        disponibles = self.env['dcasa.reparto']._disponibles()
        if not disponibles:
            return self.env['res.users']
        # Un contador (no la hora: dos conversaciones en el mismo segundo no pueden caerle a la misma persona).
        elegida = min(disponibles, key=lambda u: (u.dcasa_turno, u.id))
        elegida.dcasa_turno = max(self._usuarios_del_panel().mapped('dcasa_turno') or [0]) + 1
        self.sudo().asignada_a = elegida
        return elegida

    def _avisar_mencion(self, nota, mencionadas, fecha_tarea=None):
        """Avisa a las mencionadas en una nota: bandeja de Odoo, Telegram y, si se pidió, una tarea con fecha.

        Devuelve ``{'telegram': n, 'tareas': n}``. Nunca rompe el guardado de la nota.
        """
        self.ensure_one()
        resultado = {'telegram': 0, 'tareas': 0}
        autora = nota.usuario_id.name or self.env._('Una compañera')
        quien = self.name or self.celular or self.env._('un cliente')
        try:
            with self.env.cr.savepoint():
                self.sudo().message_post(
                    body=Markup('<p>%s</p><p>%s</p>') % (
                        escape(self.env._('%(autora)s te mencionó en una nota de la conversación con %(quien)s:',
                                          autora=autora, quien=quien)),
                        escape((nota.texto or '')[:MAX_NOTA])),
                    partner_ids=mencionadas.partner_id.ids, subtype_xmlid='mail.mt_note', message_type='comment')
                resultado['telegram'] = self._avisar_por_telegram(
                    self._texto_mencion(autora, nota.texto), usuarios=mencionadas)
                if fecha_tarea:
                    for usuario in mencionadas:
                        self.sudo().activity_schedule(
                            'mail.mail_activity_data_todo', date_deadline=fecha_tarea, user_id=usuario.id,
                            summary=self.env._('Nota de %(autora)s: conversación con %(quien)s',
                                               autora=autora, quien=quien)[:200],
                            note=escape((nota.texto or '')[:MAX_NOTA]))
                        resultado['tareas'] += 1
        except Exception:   # noqa: BLE001
            _logger.exception('Juan: no se pudo avisar de la mención en la conversación %s', self.id)
        return resultado

    def _avisar_por_telegram(self, texto, usuarios=None, acciones=False, botones=None, seguir=False):
        """Aviso por Telegram (el bot de Brian). Nunca falla: es un extra de la actividad. Devuelve a cuántas les llegó.

        ``usuarios``: solo a esas personas (por ejemplo, las mencionadas en una nota). Sin ellas: a quienes se eligieron
        en Ajustes de Juan, o a todas las vendedoras con Telegram vinculado.

        ``acciones``: el aviso es de un cliente que espera. Lleva el botón «Atender» y, al final, de qué conversación
        es: quien responde a ese mensaje le escribe al cliente (con confirmación; ver ``telegram_consola.py``).

        ``seguir`` (con ``acciones``): el cliente espera a una persona (lo pasó el asistente, o lleva rato sin
        respuesta). Al lado de «Atender» va «Que siga Caleb» (el nombre del asistente): se lo devuelve al asistente,
        como «Devolver al asistente» de la pantalla (el dueño, 2026-12-02: «véndele tú»).

        ``botones``: los de un aviso de varios clientes (la lista de la mañana): un «Atender» por cliente y sin pie.

        Lo que llega se anota también en la conversación de Brian de ese chat (nota oculta, ``_anotar_aviso``): si la
        persona le pregunta después por el aviso, Brian sabe de qué le habla.
        """
        if acciones and len(self) == 1:
            texto = f'{texto}\n\n{PIE_DE_AVISO % self.id}'
            fila = [{'text': 'Atender', 'callback_data': f'juan:t:{self.id}'}]
            if seguir:
                fila.append({'text': self.env._('Que siga %s', self._asistente()),
                             'callback_data': f'juan:d:{self.id}'})
            botones = [fila]
        referencia = self._referencia_para_brian(botones)
        Enlace = self.env['brian.telegram.enlace'].sudo()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        dominio = [('activo', '=', True)]
        if usuarios:
            dominio.append(('user_id', 'in', usuarios.ids))
        elif ajustes.usuarios_aviso_ids:
            dominio.append(('user_id', 'in', ajustes.usuarios_aviso_ids.ids))
        else:
            dominio.append(('user_id.all_group_ids', 'in', self.env.ref(GRUPO_VENDEDORA).ids))
        enviados = 0
        for enlace in Enlace.search(dominio, limit=10):
            salio = None
            # Los de un cliente pueden llevar botones según quién lo recibe («Pago correcto», pago_validacion.py).
            propios = self._botones_del_aviso(enlace, botones) if acciones else botones
            try:
                with self.env.cr.savepoint():
                    if propios:
                        salio = Enlace._enviar(enlace.chat_id, texto, botones=propios)
                    else:
                        salio = Enlace._enviar(enlace.chat_id, texto)
                    enviados += 1
            except Exception:   # noqa: BLE001
                _logger.exception('Juan: no se pudo avisar por Telegram')
            if salio:   # solo lo que Telegram aceptó: lo que no llegó, la persona no lo leyó
                enlace._anotar_aviso(texto, referencia)
                self._aviso_salio(enlace, salio, texto, propios)
        return enviados

    def _botones_del_aviso(self, enlace, botones):
        """Los botones del aviso de un cliente para ``enlace`` (quien lo recibe). Aquí, los de siempre."""
        return botones

    def _aviso_salio(self, enlace, salio, texto, botones):
        """Telegram aceptó el aviso de un cliente (``salio``: lo que devolvió). Aquí no se hace nada más."""
        return None

    def _referencia_para_brian(self, botones=None):
        """La línea que el sistema agrega a la nota del aviso para Brian (fuera de los datos, donde el nombre del
        cliente o lo que anotó el asistente podrían traer un «n.º 12» falso): de qué conversación es, para que pueda
        verla o devolvérsela al asistente. La lista de la mañana trae varias (una por botón)."""
        ids = []
        for fila in botones or ():
            for boton in fila:
                dato = str(boton.get('callback_data') or '')
                if dato.startswith('juan:t:') and dato[len('juan:t:'):].isdigit():
                    ids.append(int(dato[len('juan:t:'):]))
        ids = list(dict.fromkeys(ids)) or (self.ids if len(self) == 1 else [])
        if not ids:
            return ''
        if len(ids) == 1:
            return f'Es de la conversación con un cliente n.º {ids[0]} (el número para ver_conversacion_cliente).'
        return ('Son de las conversaciones con clientes n.º ' + ', '.join(map(str, ids))
                + ' (en ese orden; el número es para ver_conversacion_cliente).')
