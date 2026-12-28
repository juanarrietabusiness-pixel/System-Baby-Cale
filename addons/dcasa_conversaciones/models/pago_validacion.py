"""«Facturar en un toque»: validar el pago de un comprobante (pedido del jefe, 2026-12-04, puntos 1.2 a 1.7 y 3.9, con
los cambios del dueño del 2026-12-08).

Cuando el asistente pasa una conversación con el motivo «Comprobante recibido…» (``MOTIVO_DEL_COMPROBANTE`` del
Worker), queda un **comprobante por validar** (``dcasa.pago.validacion``) con la venta que se cree que pagó: la del
enlace de pago que se le dio o, si no, la única cotización o venta por facturar de esa clienta. El aviso lleva dos
botones, en Telegram y en la pantalla de Conversaciones:

* **✅ Pago correcto** (``_pago_correcto``), todo o nada: confirma la cotización (si ya estaba confirmada, sigue),
  la factura DESDE la venta (unida a ella) con la misma estructura de la cotización, **productos y envío** (decisión
  del dueño del 2026-12-08: la clienta ve el total con el envío), la publica sin exigir el correo, registra el pago por
  Yappy (u otra forma, por Brian) por el total de la factura y le manda el PDF («Comprobante de pago») por el mismo
  chat, a nombre del asistente. Por correo solo si la ficha tiene correo y el correo a clientes está encendido
  (``_mandar_correo``: aquí no aplica; lo hace ``dcasa_correo``). Por dentro, el envío no es venta: con la cuenta de
  «envíos por pagar al motorizado» puesta, sus líneas van a esa cuenta de pasivo (``dcasa_envios``, ``motorizado.py``).
* **La salida de bodega nunca se valida aquí** (el dueño, 2026-12-08): la venta confirmada deja la entrega creada y la
  mercancía apartada; la valida una persona de Bodega con su panel (``dcasa_barras``: solo pedidos con pago). Las
  existencias a mano no bajan con «Pago correcto».
* **❌ No llegó** (``_no_llego``): el asistente le escribe a la clienta, de usted, que todavía no vemos el pago y le
  pide revisarlo o reenviar el comprobante. No se factura nada.

**Solo «Pago correcto» confirma las ventas del asistente** (el dueño, 2026-12-08): el asistente deja cotizaciones y
ninguna de sus herramientas confirma; ``confirmar_venta`` de Brian no confirma una cotización del chatbot sin pago y
propone ``validar_pago_y_facturar`` (``herramientas_pago_validacion.py``). Los pagos en línea que ya existían (Yappy y
Tilopay de la tienda, que confirman al entrar el cobro completo) siguen igual.

Tocar ES la confirmación (una sola) y solo pueden quienes de verdad facturan y cobran (``_puede_validar``): todo corre
como esa persona, sin ``sudo`` en la contabilidad. Lo hecho se contesta en el mismo aviso (Telegram y pantalla).

Nunca dos veces: la fila se bloquea antes de resolverla y la venta también (dos toques, Telegram y la pantalla a la
vez, o Brian dos veces). Una venta ya pagada no se repite; una factura **suelta** (sin venta) de la misma clienta y
el mismo monto (con el envío o sin él) frena todo sin tocar la contabilidad (ordenarla es la limpieza 1.10).

**Si la cotización del comprobante se canceló** (el asistente la cambió por otra: S00065 → S00066, producción
2026-12-10), «Pago correcto» sigue sola a la que la reemplazó solo si es de la misma clienta, se creó después de la
cancelada y a más tardar un día después del comprobante, sigue por cobrar y es por el MISMO total. Si el total no
cuadra, no cobra nada por más veces que se toque (un doble toque, un aviso repetido de Telegram, Caja y Gerencia a la
vez): esa venta se acepta solo con su número, «✅ Sí, es de S00066» en Telegram (``juan:r:<comprobante>:<venta>``) o
Brian con ``venta=S00066``, y se vuelve a revisar al tocar.

**Varios comprobantes del mismo pedido = un solo aviso (3.9):** si hay uno sin resolver de esa conversación, el
comprobante nuevo se suma a ese (se edita el aviso de Telegram) en vez de mandar otro.
"""
import json
import logging
import re
import unicodedata
from datetime import timedelta

from markupsafe import escape

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.herramientas_comun import moneda
from odoo.addons.dcasa_brian.models.registro import BrianError
from odoo.addons.dcasa_catalogo.models.apartados import CLAVE_YA_PAGADA, YA_PAGADA
from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from . import horario as H
from .avisos_texto import armar
from .conversacion import GRUPO_VENDEDORA
from .mensaje import CLAVE_SISTEMA

_logger = logging.getLogger(__name__)

# El motivo con que el asistente pasa un comprobante (juan/src/motor/herramientas.ts, ``MOTIVO_DEL_COMPROBANTE``).
MOTIVO_DEL_COMPROBANTE = 'comprobante recibido'
# Sin forma de pago dicha, Yappy (el diario que crea dcasa_base): el 95 % de las clientas paga así (el dueño).
DIARIO_POR_DEFECTO = 'YAPPY'
GRUPO_FACTURACION = 'account.group_account_invoice'
# «El correo es opcional para esta venta» (1.7): un objeto y no un texto, para que nadie lo pueda mandar por RPC.
CLAVE_CORREO_OPCIONAL = 'dcasa_pago_correo_opcional'
_CORREO_OPCIONAL = object()
# El comprobante que se está abriendo, para el aviso por Telegram (solo desde el código: un registro no viaja por RPC).
CLAVE_VALIDACION = 'dcasa_pago_validacion'
CALLBACK_PAGO = re.compile(r'juan:([pn]):(\d+)')
# «✅ Sí, es de S00066»: el comprobante Y la venta que se acepta en su lugar (nunca «la que haya» al tocar).
CALLBACK_REEMPLAZO = re.compile(r'juan:r:(\d+):(\d+)')
BOTONES_DE_PAGO = ('juan:p:', 'juan:n:', 'juan:r:')
# La que reemplaza a una cotización cancelada se creó a más tardar un día después del comprobante.
PLAZO_REEMPLAZO = timedelta(hours=24)
COTIZACION = ('draft', 'sent')
ESTADOS = [('pendiente', 'Por validar'), ('pagado', 'Pago correcto'), ('no_llego', 'No llegó'),
           ('quitado', 'Quitado de la lista')]
CORREO = [('enviado', 'Se manda por correo'), ('falta', 'La ficha no tiene correo'),
          ('apagado', 'Correo a clientes apagado'), ('fallo', 'No se pudo mandar'), ('no_aplica', 'No aplica')]
ORIGENES = [('telegram', 'Telegram'), ('panel', 'Conversaciones'), ('inicio', 'Inicio'), ('brian', 'Brian o MCP'),
            ('sistema', 'Salió solo')]
MAX_TELEGRAM = 4000
# El comprobante que trae el traspaso: el último archivo de la clienta de este rato (no una foto de hace días).
RECIENTE = timedelta(hours=2)
# Una factura suelta YA COBRADA cuenta como «la misma compra» si es de hasta 3 días antes de la cotización (o después).
VENTANA_SUELTA = timedelta(days=3)


def es_motivo_de_comprobante(motivo):
    """¿El asistente pasa la conversación por un comprobante de pago?"""
    texto = unicodedata.normalize('NFKD', str(motivo or '').strip().lower())
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return texto.startswith(MOTIVO_DEL_COMPROBANTE)


def puede_validar(usuario):
    """Validar un pago es facturar y cobrar: equipo de ventas, Facturación y alguien que cobra (Caja, Gerencia,
    contabilidad o administrador, ``_dcasa_puede_cobrar``)."""
    return bool(usuario.has_group(GRUPO_VENDEDORA) and usuario.has_group(GRUPO_FACTURACION)
                and usuario._dcasa_puede_cobrar())


def tiene_pago(orden):
    """¿Entró algún pago de esta venta? Un cobro en línea (Yappy o Tilopay: transacción autorizada o hecha) o una
    factura publicada con cobro (aunque sea en parte). Para ``confirmar_venta``: una cotización del asistente sin pago
    no se confirma a mano."""
    orden = orden.sudo()
    if orden.transaction_ids.filtered(lambda t: t.state in ('authorized', 'done')):
        return True
    return bool(orden.invoice_ids.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted'
                                           and m.payment_state in ('paid', 'in_payment', 'partial')))


class DcasaPagoValidacion(models.Model):
    _name = 'dcasa.pago.validacion'
    _description = 'Comprobante de pago por validar'
    _order = 'id desc'

    conversacion_id = fields.Many2one('dcasa.conversacion', 'Conversación', readonly=True, ondelete='cascade',
                                      index='btree_not_null')
    partner_id = fields.Many2one('res.partner', 'Cliente', readonly=True, ondelete='set null')
    orden_id = fields.Many2one('sale.order', 'Venta o cotización', readonly=True, ondelete='set null',
                               index='btree_not_null')
    estado = fields.Selection(ESTADOS, 'Estado', default='pendiente', required=True, readonly=True, index=True)
    mensaje_ids = fields.Many2many('dcasa.mensaje', 'dcasa_pago_validacion_mensaje_rel', 'validacion_id', 'mensaje_id',
                                   'Mensajes con comprobante', readonly=True)
    comprobantes = fields.Integer('Comprobantes recibidos', compute='_compute_comprobantes')
    aviso_id = fields.Many2one('dcasa.mensaje', 'Aviso en la conversación', readonly=True, ondelete='set null')
    telegram = fields.Text('Avisos por Telegram', readonly=True,
                           help='Dónde salió el aviso (chat, mensaje, texto y botones), para contestar en él.')
    factura_id = fields.Many2one('account.move', 'Factura', readonly=True, ondelete='set null')
    resuelta_por = fields.Many2one('res.users', 'Lo resolvió', readonly=True, ondelete='set null')
    resuelta_el = fields.Datetime('Resuelto el', readonly=True)
    origen = fields.Selection(ORIGENES, 'Desde', readonly=True)
    resultado = fields.Text('Qué se hizo', readonly=True)
    correo = fields.Selection(CORREO, 'Correo', readonly=True)

    _una_pendiente_por_conversacion = models.UniqueIndex(
        "(conversacion_id) WHERE estado = 'pendiente'", 'Esa conversación ya tiene un comprobante por validar.')

    @api.depends('mensaje_ids')
    def _compute_comprobantes(self):
        for validacion in self:
            validacion.comprobantes = max(1, len(validacion.mensaje_ids))

    @api.model_create_multi
    def create(self, vals_list):
        validaciones = super().create(vals_list)
        validaciones.sudo().orden_id._dcasa_apartar_cotizacion()   # que nadie la corrija a la vez sin verlo
        return validaciones

    def write(self, vals):
        resultado = super().write(vals)
        if vals.get('orden_id'):
            self.sudo().orden_id._dcasa_apartar_cotizacion()
        return resultado

    # ------------------------------------------------------------------
    # Abrir y sumar (3.9)
    # ------------------------------------------------------------------

    @api.model
    def _orden_probable(self, conv):
        """``(orden, otras)``: la venta que se cree que pagó. Primero la del enlace de pago que se le dio; si no, la
        única cotización abierta o venta por facturar de la clienta. Con varias, ninguna (``otras`` las nombra)."""
        conv = conv.sudo()
        Orden = self.env['sale.order'].sudo()
        enlace = conv.pago_enlace_orden_id
        if enlace and enlace._dcasa_por_cobrar():
            return enlace, Orden
        if not conv.partner_id:
            return Orden, Orden
        abiertas = Orden.search(Orden._dcasa_dominio_por_cobrar(conv.partner_id), order='id desc', limit=5)
        if len(abiertas) == 1:
            return abiertas, Orden
        return Orden, abiertas

    @api.model
    def _abrir(self, conv, mensaje=None):
        """El comprobante por validar de esta conversación (el que había sin resolver o uno nuevo)."""
        conv = conv.sudo()
        pendiente = self.sudo().search([('conversacion_id', '=', conv.id), ('estado', '=', 'pendiente')], limit=1)
        if pendiente:
            return pendiente, False
        orden, _otras = self._orden_probable(conv)
        nueva = self.sudo().create({
            'conversacion_id': conv.id, 'partner_id': conv.partner_id.id, 'orden_id': orden.id,
            'mensaje_ids': [(4, mensaje.id)] if mensaje else []})
        return nueva, True

    def _sumar_comprobante(self, mensaje):
        """Otro comprobante del mismo pedido: se suma a este aviso (y se dice en Telegram y en el hilo). Devuelve si
        de verdad era uno nuevo (el mismo mensaje no cuenta dos veces)."""
        self.ensure_one()
        validacion = self.sudo()
        if not mensaje or mensaje in validacion.mensaje_ids:
            return False
        validacion.write({'mensaje_ids': [(4, mensaje.id)]})
        if validacion.comprobantes < 2:
            return True
        conv = validacion.conversacion_id
        texto = self.env._('📎 La clienta mandó otro comprobante (van %s): se sumó al aviso que espera validación.',
                           validacion.comprobantes)
        if conv:
            conv._notificar_panel('mensaje', conv._aviso(texto))
        validacion._editar_telegram(self._linea_de_comprobantes(), quitar_botones=False)
        return True

    def _linea_de_comprobantes(self):
        self.ensure_one()
        n = self.sudo().comprobantes
        return self.env._('📎 Ya mandó %s comprobantes de este pedido.', n) if n > 1 else ''

    # ------------------------------------------------------------------
    # Los textos del aviso
    # ------------------------------------------------------------------

    def _total_a_facturar(self, orden=None):
        """Lo que se factura: todo lo de la cotización, productos y envío (con su ITBMS, si lleva). ``(total, envío)``:
        el envío aparte solo para decirlo."""
        orden = (orden or self.orden_id).sudo()
        lineas = orden.order_line.filtered(lambda ln: not ln.display_type)
        envio = lineas.filtered(lambda ln: ln._dcasa_es_envio())
        return sum(lineas.mapped('price_total')), sum(envio.mapped('price_total'))

    def _texto_de_la_venta(self):
        """«🧾 Cotización S00026: se facturan $95.00 (con el envío de $5.00).» o por qué no se sabe."""
        self.ensure_one()
        validacion = self.sudo()
        orden = validacion.orden_id
        if not orden:
            _orden, otras = self._orden_probable(validacion.conversacion_id) if validacion.conversacion_id else (
                None, self.env['sale.order'])
            if otras:
                return self.env._('🧾 Tiene varias cotizaciones o ventas abiertas (%(n)s): dile a Brian «el pago de … '
                                  'está bien» con la que pagó.', n=', '.join(otras.mapped('name')))
            return self.env._('🧾 No encontré una cotización abierta de esta clienta: ármala y dile a Brian «el pago '
                              'de … está bien».')
        total, envio = self._total_a_facturar(orden)
        tipo = self.env._('Venta') if orden.state == 'sale' else self.env._('Cotización')
        if envio:
            return self.env._('🧾 %(tipo)s %(n)s: se facturan %(total)s (con el envío de %(envio)s).',
                              tipo=tipo, n=orden.name, total=moneda(total), envio=moneda(envio))
        return self.env._('🧾 %(tipo)s %(n)s: se facturan %(total)s.', tipo=tipo, n=orden.name, total=moneda(total))

    def _texto_para_el_aviso(self):
        """Lo que se agrega al aviso de Telegram: la venta y qué hacen los botones."""
        self.ensure_one()
        hacer = self.env._('¿Entró el pago? «✅ Pago correcto» confirma, factura, registra el pago y le manda el '
                           'comprobante; «❌ No llegó» le pide revisarlo. (Solo Caja o Gerencia.)') \
            if self.sudo().orden_id else self.env._('«❌ No llegó» le pide revisarlo. (Solo Caja o Gerencia.)')
        return armar(self._texto_de_la_venta(), self._linea_de_comprobantes(), hacer)

    def _botones(self):
        """La fila de botones de pago (Telegram)."""
        self.ensure_one()
        fila = []
        if self.sudo().orden_id:
            fila.append({'text': self.env._('✅ Pago correcto'), 'callback_data': f'juan:p:{self.id}'})
        fila.append({'text': self.env._('❌ No llegó'), 'callback_data': f'juan:n:{self.id}'})
        return [fila]

    # ------------------------------------------------------------------
    # Telegram: anotar dónde salió y contestar en el mismo aviso
    # ------------------------------------------------------------------

    def _salidas(self):
        try:
            return json.loads(self.sudo().telegram or '[]')
        except ValueError:
            return []

    def _anotar_salida(self, chat_id, salio, texto, botones):
        self.ensure_one()
        mensaje_id = (salio or {}).get('message_id') if isinstance(salio, dict) else None
        if not mensaje_id:
            return
        salidas = self._salidas()
        salidas.append({'chat': str(chat_id), 'id': mensaje_id, 'texto': texto, 'botones': botones or []})
        self.sudo().telegram = json.dumps(salidas, ensure_ascii=False)

    def _con_botones_de_pago(self):
        """¿Algún aviso de Telegram lleva «✅ Pago correcto» (le llegó a quien valida)?"""
        return any(str(b.get('callback_data') or '').startswith('juan:p:')
                   for salida in self._salidas() for fila in salida.get('botones') or () for b in fila)

    def _editar_telegram(self, agregado, quitar_botones=True, nuevos_botones=None, en_vez_de_pago=None):
        """Agrega ``agregado`` al texto de cada aviso que salió (y quita sus botones de pago). Con ``en_vez_de_pago``
        (un botón), ese va donde estaba «✅ Pago correcto», solo en los avisos que lo tenían. Nunca falla."""
        self.ensure_one()
        salidas = self._salidas()
        if not salidas:
            return 0
        Enlace = self.env['brian.telegram.enlace'].sudo()
        editados = 0
        for salida in salidas:
            botones = salida.get('botones') or []
            if quitar_botones:
                botones = [fila for fila in botones if not any(
                    str(b.get('callback_data') or '').startswith((*BOTONES_DE_PAGO, 'juan:d:')) for b in fila)]
            elif en_vez_de_pago:
                botones = [[en_vez_de_pago if str(b.get('callback_data') or '').startswith('juan:p:') else b
                            for b in fila] for fila in botones]
            if nuevos_botones is not None:
                botones = nuevos_botones
            texto = armar(salida.get('texto') or '', '', agregado) if agregado else salida.get('texto') or ''
            try:
                with self.env.cr.savepoint():
                    hecho = Enlace._api('editMessageText', {
                        'chat_id': salida['chat'], 'message_id': salida['id'], 'text': texto[:MAX_TELEGRAM],
                        'disable_web_page_preview': True, 'reply_markup': {'inline_keyboard': botones}})
                    editados += 1 if hecho else 0
            except Exception:   # noqa: BLE001 — contestar en el aviso es un extra: lo hecho ya quedó
                _logger.exception('Juan: no se pudo editar el aviso de pago %s', self.id)
        return editados

    def _reponer_botones(self, chat_id, mensaje_id):
        """Si al tocar no se pudo hacer nada (permiso, falta un dato), el botón vuelve a ese aviso."""
        self.ensure_one()
        for salida in self._salidas():
            if salida.get('chat') == str(chat_id) and salida.get('id') == mensaje_id:
                self.env['brian.telegram.enlace'].sudo()._api('editMessageReplyMarkup', {
                    'chat_id': salida['chat'], 'message_id': salida['id'],
                    'reply_markup': {'inline_keyboard': salida.get('botones') or []}})

    # ------------------------------------------------------------------
    # Resolver (lo llaman Telegram, la pantalla y Brian, como la persona)
    # ------------------------------------------------------------------

    def _exigir_permiso(self):
        if not self.env.su and not puede_validar(self.env.user):
            raise AccessError(self.env._(
                'Validar un pago es facturar y cobrar: lo hace Caja o Gerencia. Pídeselo a ellas.'))

    def _bloquear(self):
        """Nadie más la resuelve mientras tanto (un doble toque espera y luego ve que ya está resuelta)."""
        self.ensure_one()
        self.env.cr.execute('SELECT id FROM dcasa_pago_validacion WHERE id = %s FOR UPDATE', [self.id])
        self.invalidate_recordset()

    def _ya_resuelta(self):
        validacion = self.sudo()
        quien = validacion.resuelta_por.name or self.env._('alguien del equipo')
        estado = dict(ESTADOS).get(validacion.estado, validacion.estado)
        return {'ok': True, 'repetido': True, 'estado': validacion.estado,
                'texto': self.env._('Ese comprobante ya lo resolvió %(quien)s («%(estado)s»): no repetí nada.',
                                    quien=quien, estado=estado)}

    def _resolver(self, accion, origen, forma_pago=None, monto=None, reemplazo=None):
        """``accion``: ``pagado`` o ``no_llego``. Corre como la persona. Devuelve ``{ok, texto, estado, …}``; lo que no
        se puede hacer sale como ``UserError``/``AccessError`` y no cambia nada. ``reemplazo``: la venta que la persona
        dijo, con nombre, que es la que reemplazó a la cotización cancelada (``_pago_correcto``)."""
        self.ensure_one()
        self._exigir_permiso()
        self._bloquear()
        if self.sudo().estado != 'pendiente':
            return self._ya_resuelta()
        if accion == 'pagado':
            return self._pago_correcto(origen, forma_pago=forma_pago, monto=monto, reemplazo=reemplazo)
        if accion == 'no_llego':
            return self._no_llego(origen)
        raise UserError(self.env._('No sé qué hacer con «%s».', accion))

    def _cerrar(self, estado, origen, resultado, **valores):
        """Lo deja resuelto, contesta en el aviso (Telegram y pantalla) y, si nadie la estaba atendiendo, la
        conversación vuelve al asistente."""
        self.ensure_one()
        validacion = self.sudo()
        validacion.write({'estado': estado, 'resuelta_por': self.env.user.id, 'resuelta_el': fields.Datetime.now(),
                          'origen': origen, 'resultado': resultado, **valores})
        validacion._editar_telegram(resultado)
        conv = validacion.conversacion_id
        if conv:
            conv._notificar_panel('mensaje', conv._aviso(resultado[:2000]))
            if conv.traspaso_sin_atender_desde and conv.estado == 'humano':
                conv._devolver(self.env.user, self.env._(
                    'Una persona ya resolvió su comprobante de pago («%s»). No vuelvas a pedirlo.',
                    dict(ESTADOS)[estado]))

    # ------------------------------------------------------------------
    # ✅ Pago correcto
    # ------------------------------------------------------------------

    def _por_que_no_la_reemplaza(self, orden):
        """``''`` si ``orden`` puede ser la que reemplazó a la cotización cancelada de este comprobante; si no, por qué
        (para decirlo). Puede si la cotización del comprobante está cancelada y ``orden`` es de la misma clienta, se
        creó DESPUÉS de la cancelada y a más tardar ``PLAZO_REEMPLAZO`` después del comprobante, y sigue por cobrar.
        No mira el total: eso lo decide quien la sigue."""
        self.ensure_one()
        validacion = self.sudo()
        vieja = validacion.orden_id
        orden = orden.sudo().exists() if orden else self.env['sale.order']
        if not orden:
            return self.env._('esa venta ya no existe')
        if not vieja:
            return self.env._('el comprobante no tiene venta')
        if vieja.state != 'cancel':
            return self.env._('el comprobante es de %s, que no está cancelada', vieja.name)
        if orden.id <= vieja.id:
            return self.env._('%(n)s no se creó después de %(vieja)s', n=orden.name, vieja=vieja.name)
        if orden.partner_id.commercial_partner_id != vieja.partner_id.commercial_partner_id:
            return self.env._('%s es de otra clienta', orden.name)
        if orden.create_date > validacion.create_date + PLAZO_REEMPLAZO:
            return self.env._('%s se creó más de un día después del comprobante', orden.name)
        if not orden._dcasa_por_cobrar():
            return self.env._('%s ya no está abierta (se canceló o ya está facturada y cobrada)', orden.name)
        return ''

    def _la_que_la_reemplazo(self, monto=None):
        """Si la cotización del aviso se canceló (el asistente la cambió por otra: otra talla, otro producto), ¿cuál la
        reemplazó y se puede seguir sola? ``(nueva, sigue)``; ``nueva`` vacía si no hay ninguna. Nunca escribe nada.

        Producción, 2026-12-10: S00065 cancelada y S00066 nueva; «Pago correcto» no pudo y nadie mandó el comprobante.
        Pero la venta por cobrar de la clienta puede ser OTRA compra sin pagar: solo es candidata la que pasa
        ``_por_que_no_la_reemplaza`` y solo se sigue sola si es por el MISMO total (o por el monto que dijo la persona).
        Si no cuadra, «Pago correcto» nunca la cobra, por más veces que se toque (un doble toque, un aviso repetido de
        Telegram o Caja y Gerencia a la vez): hay que aceptarla con su nombre (``reemplazo`` en ``_resolver``)."""
        self.ensure_one()
        validacion = self.sudo()
        Orden = self.env['sale.order'].sudo()
        vieja = validacion.orden_id
        if not vieja or vieja.state != 'cancel' or not validacion.conversacion_id:
            return Orden, False
        nueva, _otras = self._orden_probable(validacion.conversacion_id)
        if not nueva or self._por_que_no_la_reemplaza(nueva):
            return Orden, False
        total = self._total_a_facturar(nueva)[0]
        moneda_nueva = nueva.currency_id
        cuadra = not moneda_nueva.compare_amounts(total, self._total_a_facturar(vieja)[0]) or (
            monto is not None and not moneda_nueva.compare_amounts(monto, total))
        return nueva, bool(cuadra)

    def _boton_reemplazo(self, nueva):
        """«✅ Sí, es de S00066»: acepta ESA venta (lleva su número), no la que haya cuando se toque."""
        self.ensure_one()
        return {'text': self.env._('✅ Sí, es de %s', nueva.name), 'callback_data': f'juan:r:{self.id}:{nueva.id}'}

    def _texto_de_la_que_no_cuadra(self, nueva, monto=None):
        """Lo que se dice cuando la que parece reemplazar a la cancelada no cuadra: no se valida nada."""
        self.ensure_one()
        vieja = self.sudo().orden_id
        dicho = self.env._(' ni con los %s que dijiste', moneda(monto)) if monto is not None else ''
        total = moneda(self._total_a_facturar(nueva)[0])
        if self._con_botones_de_pago():
            como = self.env._('Si el pago es de %(n)s, toca «✅ Sí, es de %(n)s» en el aviso de Telegram o pídele a '
                              'Brian «el pago de %(n)s está bien»: así se factura y se cobra %(n)s por %(total)s. '
                              '«✅ Pago correcto» sola no la cobra.', n=nueva.name, total=total)
        else:
            como = self.env._('Si el pago es de %(n)s, pídele a Brian «el pago de %(n)s está bien»: así se factura y '
                              'se cobra %(n)s por %(total)s. «✅ Pago correcto» sola no la cobra.', n=nueva.name,
                              total=total)
        return armar(
            self.env._('⚠️ No validé nada: %(vieja)s se canceló y la que parece reemplazarla, %(nueva)s, es por '
                       '%(total)s; no cuadra con los %(antes)s de %(vieja)s%(dicho)s.',
                       vieja=vieja.name, nueva=nueva.name, total=total,
                       antes=moneda(self._total_a_facturar(vieja)[0]), dicho=dicho),
            como)

    def _proponer_la_que_la_reemplazo(self, nueva, monto=None):
        """La que parece reemplazar a la cancelada no cuadra: no se toca la contabilidad. Se dice en el aviso
        (Telegram, con «✅ Sí, es de S00066» donde estaba «✅ Pago correcto», y la pantalla) y el comprobante sigue
        esperando. No anota nada: aceptarla es siempre con su número."""
        self.ensure_one()
        validacion = self.sudo()
        texto = self._texto_de_la_que_no_cuadra(nueva, monto)
        validacion._editar_telegram(texto, quitar_botones=False, en_vez_de_pago=self._boton_reemplazo(nueva))
        conv = validacion.conversacion_id
        if conv:
            conv._notificar_panel('mensaje', conv._aviso(texto[:2000]))
        return {'ok': False, 'estado': 'pendiente', 'texto': texto, 'venta': validacion.orden_id.name,
                'propuesta': nueva.name}

    def _pago_correcto(self, origen, forma_pago=None, monto=None, reemplazo=None):
        """``reemplazo``: la venta que la persona aceptó con su número («✅ Sí, es de S00066» o Brian con
        ``venta=S00066``) en lugar de la cotización cancelada del comprobante. Se vuelve a revisar aquí, ya con el
        comprobante bloqueado: si ya no puede ser la que la reemplazó, no se hace nada."""
        self.ensure_one()
        vieja = self.sudo().orden_id
        if reemplazo and reemplazo != vieja:
            por_que = self._por_que_no_la_reemplaza(reemplazo)
            if por_que:
                raise UserError(self.env._(
                    'No validé nada: %(n)s no puede ser la que reemplazó a %(vieja)s (%(por_que)s).',
                    n=reemplazo.sudo().exists().name or '—', vieja=vieja.name or '—', por_que=por_que))
            nueva, sigue = reemplazo.sudo(), True
        else:
            nueva, sigue = self._la_que_la_reemplazo(monto)
            if nueva and not sigue:
                return self._proponer_la_que_la_reemplazo(nueva, monto)
        lineas = []
        orden = (nueva if sigue else vieja).with_env(self.env)
        if not orden:
            raise UserError(self._texto_de_la_venta())
        with self.env.cr.savepoint():
            if sigue:
                # Aquí dentro: si algo falla al facturar o cobrar, el comprobante sigue con la cancelada (como estaba).
                self.sudo().write({'orden_id': nueva.id})
                lineas.append(self.env._('• %(vieja)s se había cancelado: validé la que la reemplazó, %(nueva)s.',
                                         vieja=vieja.name, nueva=nueva.name))
            factura, pasos = self._facturar_y_cobrar(orden, forma_pago)
        if pasos == 'ya_pagada':
            # Ya la facturó y cobró una persona por otro lado: no se repite nada, pero si la clienta todavía no tiene
            # su comprobante por WhatsApp, sale ahora (antes no salía nunca por este camino).
            extra = ''
            if factura.sudo().dcasa_comprobante_wa != 'enviado':
                conv = self.sudo().conversacion_id or factura._dcasa_conversacion_para_comprobante(orden)
                if conv and factura._dcasa_comprobante_ya_en_el_chat(conv):
                    factura._dcasa_comprobante_wa_marcar('enviado', self.env._('ya se lo habían mandado por el chat'))
                else:
                    whatsapp, por_que = self._mandar_por_whatsapp(factura, orden)
                    extra = (self.env._(' Le mandé su comprobante por WhatsApp.') if whatsapp
                             else self.env._(' No se mandó por WhatsApp: %s.', por_que))
            extra += ''.join(' ' + linea.removeprefix('• ') for linea in self._pagar_solo_al_motorizado(orden))
            resultado = self.env._('ℹ️ %(n)s ya estaba facturada y pagada (%(f)s): no repetí nada. Lo vio %(quien)s.',
                                   n=orden.name, f=factura.name, quien=self.env.user.name) + extra
            self._cerrar('pagado', origen, resultado, factura_id=factura.id, correo='no_aplica')
            return {'ok': True, 'repetido': True, 'estado': 'pagado', 'texto': resultado, 'factura': factura.name,
                    'venta': orden.name}
        lineas.extend(pasos)
        if monto is not None and factura.currency_id.compare_amounts(monto, factura.amount_total):
            lineas.append(self.env._('⚠️ Dijiste %(dicho)s; se registró %(total)s, el total de la factura (productos '
                                     'y envío).', dicho=moneda(monto), total=moneda(factura.amount_total)))
        whatsapp, por_que = self._mandar_por_whatsapp(factura, orden)
        lineas.append(self._linea_del_whatsapp(factura, whatsapp, por_que))
        correo, motivo_correo = self._mandar_correo(factura)
        lineas.append(self._linea_del_correo(correo, motivo_correo))
        lineas.append(self.env._('• La entrega quedó creada y la mercancía apartada: Bodega la valida al despacharla.'))
        lineas.extend(self._pagar_solo_al_motorizado(orden))
        resultado = armar(self.env._('✅ Pago correcto — lo validó %s.', self.env.user.name), *lineas)
        orden.message_post(body=escape(resultado), subtype_xmlid='mail.mt_note')
        self._cerrar('pagado', origen, resultado, factura_id=factura.id, correo=correo)
        return {'ok': True, 'estado': 'pagado', 'texto': resultado, 'venta': orden.name, 'factura': factura.name,
                'total': moneda(factura.amount_total), 'whatsapp': whatsapp, 'correo': correo}

    def _pagar_solo_al_motorizado(self, orden):
        """«Pagar solo al motorizado» (``dcasa_envios``, el dueño, 2026-12-14): si la entrega ya había salido antes de
        validar el pago, se le paga ya el envío al motorizado (lo que pase de segundo lo paga). Apagado, nada. Devuelve
        las líneas para el resumen (ninguna si nada). Nunca tumba «Pago correcto»: ya se facturó y cobró."""
        try:
            with self.env.cr.savepoint():
                linea = self.env['dcasa.envio.motorizado']._pagar_solo_tras_el_cobro(orden)
        except Exception:  # noqa: BLE001
            _logger.warning('Pago correcto: no se pudo pagar solo el envío al motorizado de %s.', orden.name,
                            exc_info=True)
            return []
        return [linea] if linea else []

    def _facturar_y_cobrar(self, orden, forma_pago=None):
        """Confirma, factura (productos y envío), publica y cobra, como la persona. Nunca valida la entrega. Devuelve
        ``(factura, pasos)``; con la venta ya pagada, ``(factura, 'ya_pagada')`` sin tocar nada."""
        self.env.cr.execute('SELECT id FROM sale_order WHERE id = %s FOR UPDATE', [orden.id])
        orden.invalidate_recordset()
        if orden.state == 'cancel':
            raise UserError(self.env._(
                'La cotización %s está cancelada: ábrela de nuevo («Establecer como cotización») y vuelve a validar el '
                'pago.', orden.name))
        # El dinero ya entró: ni la falta de correo ni lo apartado para otros pedidos frenan esta venta.
        sin_correo = orden.with_context(**{CLAVE_CORREO_OPCIONAL: _CORREO_OPCIONAL, CLAVE_YA_PAGADA: YA_PAGADA})
        pasos = []
        facturas = orden.invoice_ids.filtered(lambda m: m.move_type == 'out_invoice' and m.state != 'cancel')
        if facturas:
            factura = self._factura_existente(orden, facturas)
            if factura.currency_id.is_zero(factura.amount_residual):
                return factura, 'ya_pagada'
            pasos.append(self.env._('• %(n)s ya estaba facturada (%(f)s): no hice otra factura.', n=orden.name,
                                    f=factura.name))
        else:
            self._exigir_sin_factura_suelta(orden)
            if orden.state in COTIZACION:
                sin_correo.action_confirm()
                pasos.append(self.env._('• Venta %s confirmada.', orden.name))
            else:
                pasos.append(self.env._('• %s ya estaba confirmada.', orden.name))
            factura = sin_correo._create_invoices()
            if not factura:
                raise UserError(self.env._('%s no tiene productos por facturar.', orden.name))
            factura.with_context(**{CLAVE_CORREO_OPCIONAL: _CORREO_OPCIONAL}).action_post()
            _total, monto_envio = self._total_a_facturar(orden)
            pasos.append(self.env._('• Factura %(f)s por %(total)s, publicada%(envio)s.', f=factura.name,
                                    total=moneda(factura.amount_total),
                                    envio=self.env._(' (con el envío de %s)', moneda(monto_envio))
                                    if monto_envio else ''))
        diario = self._diario(forma_pago)
        pago = factura.amount_residual
        asistente = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create({
                'amount': pago, 'journal_id': diario.id, 'payment_date': fields.Date.context_today(self)})
        asistente._create_payments()
        pasos.append(self.env._('• Pago de %(monto)s por %(diario)s registrado.', monto=moneda(pago),
                                diario=diario.name))
        return factura, pasos

    def _factura_existente(self, orden, facturas):
        """La factura (ya hecha desde la venta) que falta cobrar; lo raro se deja para una persona."""
        if facturas.filtered(lambda m: m.state == 'draft'):
            raise UserError(self.env._(
                '%(n)s ya tiene una factura en borrador (%(f)s): revísala y publícala o cancélala. No toqué nada.',
                n=orden.name, f=', '.join(facturas.filtered(lambda m: m.state == 'draft').mapped('display_name'))))
        pendientes = facturas.filtered(lambda m: not m.currency_id.is_zero(m.amount_residual))
        if orden.order_line.filtered(lambda ln: ln.invoice_status == 'to invoice' and not ln.display_type):
            raise UserError(self.env._(
                '%s está facturada solo en parte: revísala en Ventas. No toqué nada.', orden.name))
        if len(pendientes) > 1:
            raise UserError(self.env._(
                '%(n)s tiene varias facturas sin cobrar (%(f)s): regístralo en cada una. No toqué nada.',
                n=orden.name, f=', '.join(pendientes.mapped('name'))))
        return pendientes or facturas.sorted('id')[-1:]

    def _exigir_sin_factura_suelta(self, orden):
        """Si la clienta ya tiene una factura SUELTA (sin venta) por lo mismo, no se hace otra (limpieza 1.10).

        Cuenta la suelta sin cobrar (borrador o publicada con saldo), sea de cuando sea, y la ya cobrada si es de estos
        días (``VENTANA_SUELTA`` antes de la cotización, o después): quien compra lo mismo cada mes (pañitos, pañales)
        no queda frenada por la factura del mes pasado. «Lo mismo» es el total con el envío o sin él: las sueltas de
        antes del 2026-12-08 se hacían sin el envío (S00027)."""
        total, envio = self._total_a_facturar(orden)
        moneda_orden = orden.currency_id
        desde = (orden.create_date or fields.Datetime.now()) - VENTANA_SUELTA
        sueltas = self.env['account.move'].search([
            ('move_type', '=', 'out_invoice'), ('state', 'in', ('draft', 'posted')),
            ('commercial_partner_id', '=', orden.partner_id.commercial_partner_id.id),
            '|', '|', ('state', '=', 'draft'), ('payment_state', 'in', ('not_paid', 'partial')),
            ('create_date', '>=', desde)])
        montos = {total, total - envio}
        iguales = sueltas.filtered(lambda m: any(not moneda_orden.compare_amounts(m.amount_total, monto)
                                                 for monto in montos) and not m.line_ids.sale_line_ids)
        if iguales:
            raise UserError(self.env._(
                '%(cliente)s ya tiene una factura suelta (sin venta) por %(total)s: %(f)s. No hice otra ni toqué la '
                'contabilidad: avísale a Gerencia para ordenarla.',
                cliente=orden.partner_id.commercial_partner_id.display_name, total=moneda(total),
                f=', '.join(iguales.mapped('display_name'))))

    def _diario(self, forma_pago=None):
        """El diario del pago: el que se diga (como en ``registrar_pago``) o Yappy."""
        try:
            return self.env['brian.herramientas']._b_diario_pago(forma_pago or DIARIO_POR_DEFECTO)
        except BrianError as error:
            raise UserError(str(error)) from error

    def _mandar_por_whatsapp(self, factura, orden):
        """El PDF de la factura («Comprobante de pago») por el mismo chat, a nombre del asistente
        (``account.move._dcasa_mandar_comprobante_por_whatsapp``, comprobante_whatsapp.py). Queda «por enviar» y sale
        al confirmarse la transacción. ``(salió, por qué no)``; nunca deshace lo contable."""
        conv = self.sudo().conversacion_id or factura._dcasa_conversacion_para_comprobante(orden)
        return factura._dcasa_mandar_comprobante_por_whatsapp(conv, orden)

    def _mandar_correo(self, factura):
        """``(estado, motivo)`` del correo de la factura. Aquí no hay correo a clientes: lo pone ``dcasa_correo``."""
        return 'no_aplica', ''

    def _linea_del_whatsapp(self, factura, whatsapp, por_que):
        if whatsapp:
            return self.env._('• Comprobante enviado por WhatsApp en el mismo chat.')
        if factura._dcasa_fe_retenido():
            return self.env._('• El comprobante sale solo por WhatsApp en unos minutos, cuando la DGI autorice la '
                              'factura electrónica (con su CUFE y su QR).')
        return self.env._('• No se mandó por WhatsApp: %s. Mándalo tú desde la factura.', por_que)

    def _linea_del_correo(self, correo, motivo):
        if correo == 'enviado':
            return self.env._('• Por correo: también se le manda.')
        if correo == 'falta':
            return self.env._('• Por correo: su ficha no tiene correo; si lo da después, se le manda solo.')
        if correo in ('apagado', 'fallo'):
            return self.env._('• Por correo: no se mandó (%s).', (motivo or '').rstrip('.'))
        return ''

    # ------------------------------------------------------------------
    # ❌ No llegó
    # ------------------------------------------------------------------

    def _texto_no_llego(self):
        return self.env._(
            'Gracias por enviarnos su comprobante. Revisamos y todavía no nos aparece el pago. ¿Nos ayuda a revisarlo '
            'en su app y, si ya salió, a enviarnos de nuevo el comprobante por aquí? En cuanto lo veamos, lo '
            'validamos.')

    def _no_llego(self, origen):
        self.ensure_one()
        conv = self.sudo().conversacion_id
        if not conv:
            raise UserError(self.env._('No encuentro la conversación de este comprobante: no hay a quién escribirle.'))
        if conv.partner_id.dcasa_no_contactar:
            escrito = self.env._('no se le escribió porque pidió que no la contacten')
        elif not conv._dcasa_puede_escribir_ya():
            escrito = self.env._('no se le pudo escribir (el asistente está apagado en ese canal o pasó la ventana de '
                                 '24 horas): escríbele tú')
        else:
            conv._dcasa_escribir_como_asistente(self._texto_no_llego())
            escrito = self.env._('%s le escribió que todavía no vemos el pago y le pidió revisarlo o reenviar el '
                                 'comprobante', conv._asistente(inicio=True))
        resultado = armar(self.env._('❌ No llegó — lo vio %s.', self.env.user.name),
                          f'• {escrito}.', self.env._('• No se facturó nada.'))
        if self.sudo().orden_id:
            self.sudo().orden_id.with_env(self.env).message_post(body=escape(resultado), subtype_xmlid='mail.mt_note')
        self._cerrar('no_llego', origen, resultado)
        return {'ok': True, 'estado': 'no_llego', 'texto': resultado}

    # ------------------------------------------------------------------
    # Para Brian y el MCP: por venta o por conversación
    # ------------------------------------------------------------------

    @api.model
    def _para(self, orden=None, conv=None):
        """El comprobante por validar de esa venta o conversación (el que espera o uno nuevo, para que todo quede en
        un solo lugar). Corre con sudo lo que es de la conversación; la persona ya pasó ``_exigir_permiso``.

        Si el que espera es de una cotización cancelada y ``orden`` puede ser la que la reemplazó
        (``_por_que_no_la_reemplaza``), devuelve ese, tal cual: quien lo resuelve pasa ``orden`` como ``reemplazo``
        (Brian con ``venta=S00066``) y solo entonces, al facturar, el comprobante cambia de venta."""
        Validacion = self.sudo()
        if orden:
            pendiente = Validacion.search([('orden_id', '=', orden.id), ('estado', '=', 'pendiente')], limit=1)
            if pendiente:
                return pendiente.with_env(self.env)
            conv = conv or self.env['dcasa.conversacion']._de_la_venta(orden)
            if conv:
                pendiente = Validacion.search([('conversacion_id', '=', conv.id), ('estado', '=', 'pendiente')],
                                              limit=1)
                if pendiente:
                    vieja = pendiente.orden_id
                    if vieja and vieja != orden:
                        if vieja.state != 'cancel':
                            raise UserError(self.env._(
                                'El comprobante que espera en esa conversación es de %(otra)s, no de %(n)s: revísalo.',
                                otra=vieja.name, n=orden.name))
                        por_que = pendiente._por_que_no_la_reemplaza(orden)
                        if por_que:
                            raise UserError(self.env._(
                                'El comprobante que espera en esa conversación es de %(otra)s, que se canceló, y '
                                '%(n)s no puede ser la que la reemplazó: %(por_que)s. No validé nada: revísalo.',
                                otra=vieja.name, n=orden.name, por_que=por_que))
                        return pendiente.with_env(self.env)
                    pendiente.orden_id = orden
                    return pendiente.with_env(self.env)
            return Validacion.create({'conversacion_id': conv.id if conv else False,
                                      'partner_id': orden.partner_id.id, 'orden_id': orden.id}).with_env(self.env)
        if conv:
            validacion, _nueva = self._abrir(conv)
            return validacion.with_env(self.env)
        raise UserError(self.env._('Dime la venta («S00026») o el número de la conversación.'))


class DcasaConversacionPago(models.Model):
    _inherit = 'dcasa.conversacion'

    validacion_pago_ids = fields.One2many('dcasa.pago.validacion', 'conversacion_id', 'Comprobantes por validar',
                                          readonly=True)

    def _validacion_pendiente(self):
        self.ensure_one()
        return self.env['dcasa.pago.validacion'].sudo().search(
            [('conversacion_id', '=', self.id), ('estado', '=', 'pendiente')], limit=1)

    def _ultima_validacion(self):
        self.ensure_one()
        return self.env['dcasa.pago.validacion'].sudo().search(
            [('conversacion_id', '=', self.id)], order='id desc', limit=1)

    def _compra_en_marcha(self):
        """Con un comprobante recibido no toca seguimiento, salvo que el equipo haya dicho que ese pago no llegó."""
        if super()._compra_en_marcha():
            return True
        ultima = self._ultima_validacion()
        if ultima:
            return ultima.estado != 'no_llego'
        etiqueta = self.env.ref('dcasa_conversaciones.etiqueta_comprobante', raise_if_not_found=False)
        return bool(etiqueta) and etiqueta in self.sudo().etiqueta_ids

    def _ultimo_mensaje_con_archivo(self):
        """El mensaje de la clienta que trajo el comprobante (el último con archivos, de este rato)."""
        self.ensure_one()
        return self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', self.id), ('autor', '=', 'cliente'), ('adjunto_ids', '!=', False),
            ('create_date', '>=', fields.Datetime.now() - RECIENTE)], order='ts desc, id desc', limit=1)

    @api.model
    def _de_la_venta(self, orden):
        """La conversación de esa venta: la del enlace de pago que se le dio o la más reciente de la clienta."""
        Conversacion = self.sudo()
        conv = Conversacion.search([('pago_enlace_orden_id', '=', orden.id)], order='id desc', limit=1)
        if conv:
            return conv
        cliente = orden.sudo().partner_id.commercial_partner_id
        if not cliente:
            return Conversacion
        return Conversacion.search([('partner_id', 'child_of', cliente.id)], order='ultima_actividad desc, id desc',
                                   limit=1)

    # -- El traspaso con el comprobante -----------------------------------------------------------------------

    def _pasar_a_vendedora(self, motivo, urgencia='normal'):
        if len(self) != 1 or not es_motivo_de_comprobante(motivo):
            return super()._pasar_a_vendedora(motivo, urgencia)
        mensaje = self._ultimo_mensaje_con_archivo()
        pendiente = self._validacion_pendiente()
        if pendiente:
            return self._sumar_al_comprobante_que_espera(pendiente, mensaje, urgencia)
        validacion, _nueva = self.env['dcasa.pago.validacion']._abrir(self, mensaje)
        con_validacion = self.with_context(**{CLAVE_VALIDACION: validacion})
        resultado = super(DcasaConversacionPago, con_validacion)._pasar_a_vendedora(motivo, urgencia)
        self._poner_aviso_del_comprobante(validacion)
        return resultado

    def _poner_aviso_del_comprobante(self, validacion):
        """El aviso con los botones en el hilo, y el de Telegram a quien valida."""
        aviso = self._aviso(armar(self.env._('🧾 Comprobante de pago por validar.'), validacion._texto_de_la_venta()))
        aviso.with_context(**{CLAVE_SISTEMA: True}).sudo().write({'validacion_pago_id': validacion.id})
        validacion.sudo().aviso_id = aviso
        self._notificar_panel('mensaje', aviso)
        self._avisar_a_quien_valida(validacion)

    def _abrir_comprobante(self, mensaje):
        validacion, nueva = self.env['dcasa.pago.validacion']._abrir(self, mensaje)
        if nueva:
            self._poner_aviso_del_comprobante(validacion)

    def _avisar_a_quien_valida(self, validacion):
        """Si el aviso del traspaso le llegó solo a quien no valida (la vendedora de turno), Caja y Gerencia con
        Telegram (de la lista de avisos de Ajustes, si la hay) reciben uno corto con los botones. De noche, con «De
        noche nadie recibe clientes», nada (quedan la pantalla y Brian)."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        if ajustes.reparto_nadie_de_noche and not H.dentro_de_horario(ahora, ajustes.horario()):
            return 0
        ya = {salida.get('chat') for salida in validacion._salidas()}
        dominio = [('activo', '=', True)]
        if ajustes.usuarios_aviso_ids:
            dominio.append(('user_id', 'in', ajustes.usuarios_aviso_ids.ids))
        Enlace = self.env['brian.telegram.enlace'].sudo()
        quienes = Enlace.search(dominio, limit=20).filtered(
            lambda e: str(e.chat_id) not in ya and puede_validar(e.user_id))[:10]
        cliente = self.partner_id.display_name or self.id_externo
        texto = armar(self.env._('🧾 Comprobante de pago por validar: %(c)s (conversación n.º %(n)s).', c=cliente,
                                 n=self.id), validacion._texto_para_el_aviso())
        enviados = 0
        for enlace in quienes:
            try:
                with self.env.cr.savepoint():
                    salio = Enlace._enviar(enlace.chat_id, texto, botones=validacion._botones())
            except Exception:   # noqa: BLE001 — un aviso es un extra: el comprobante ya espera en la pantalla
                _logger.exception('Juan: no se pudo avisar del comprobante %s', validacion.id)
                continue
            if salio:
                enviados += 1
                enlace._anotar_aviso(texto, self._referencia_para_brian())
                validacion._anotar_salida(enlace.chat_id, salio, texto, validacion._botones())
        return enviados

    def _sumar_al_comprobante_que_espera(self, validacion, mensaje, urgencia):
        """3.9: ya hay un comprobante sin resolver: este se suma a ese aviso (sin otro aviso ni otra tarea). El
        asistente calla y la clienta recibe la misma respuesta de siempre."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        horario = ajustes.horario()
        if self._controla_bot():
            self._poner_en_humano(cuando='pasar')
        conv = self.sudo()
        if not conv.traspaso_sin_atender_desde:
            conv.write({'traspaso_sin_atender_desde': ahora})
        if not validacion._sumar_comprobante(mensaje):
            self._aviso(self.env._(
                'El asistente volvió a pasar el comprobante: ya espera validación en el mismo aviso.'))
        self._notificar_panel('estado')
        return self._respuesta_del_traspaso(ahora, horario, H.dentro_de_horario(ahora, horario), urgencia == 'alta')

    def _texto_traspaso(self, motivo, urgente, para_ella, misma=False, sin_nadie=False, cuando=None, de_noche=False):
        texto = super()._texto_traspaso(motivo, urgente, para_ella, misma=misma, sin_nadie=sin_nadie, cuando=cuando,
                                        de_noche=de_noche)
        validacion = self._validacion_del_contexto()
        return armar(texto, '', validacion._texto_para_el_aviso()) if validacion else texto

    def _validacion_del_contexto(self):
        validacion = self.env.context.get(CLAVE_VALIDACION)
        if isinstance(validacion, models.BaseModel) and validacion._name == 'dcasa.pago.validacion':
            return validacion
        return None

    def _botones_del_aviso(self, enlace, botones):
        botones = super()._botones_del_aviso(enlace, botones)
        validacion = self._validacion_del_contexto()
        try:
            if validacion and puede_validar(enlace.sudo().user_id):
                return validacion._botones() + list(botones or [])
        except Exception:   # noqa: BLE001 — el aviso sale igual, sin los botones de pago (quedan la pantalla y Brian)
            _logger.exception('Juan: no se pudieron poner los botones de pago al aviso de %s', self.id)
        return botones

    def _aviso_salio(self, enlace, salio, texto, botones):
        super()._aviso_salio(enlace, salio, texto, botones)
        validacion = self._validacion_del_contexto()
        de_este_cliente = len(self) == 1 and any(
            b.get('callback_data') == f'juan:t:{self.id}' for fila in botones or () for b in fila)
        if validacion and de_este_cliente:
            try:
                with self.env.cr.savepoint():
                    validacion._anotar_salida(enlace.chat_id, salio, texto, botones)
            except Exception:   # noqa: BLE001 — el aviso ya salió; solo no se podrá contestar en él
                _logger.exception('Juan: no se pudo anotar el aviso de pago %s', validacion.id)

    # -- Los archivos: otro comprobante se suma al que espera (3.9) -------------------------------------------

    def _que_avisar_de_los_archivos(self, archivos, motivos, ajustes, mensaje):
        que, adjunto, diario = super()._que_avisar_de_los_archivos(archivos, motivos, ajustes, mensaje)
        if que == 'comprobante' and self._validacion_pendiente():
            return None, None, False
        return que, adjunto, diario

    def _avisar_archivos_del_cliente(self, adjuntos, mensaje=None):
        resultado = super()._avisar_archivos_del_cliente(adjuntos, mensaje)
        if mensaje and any(a.get('clase') == 'comprobante' for a in adjuntos or ()):
            try:
                with self.env.cr.savepoint():
                    pendiente = self._validacion_pendiente()
                    if pendiente:
                        pendiente._sumar_comprobante(mensaje)
                    elif self.sudo().estado != 'bot' and self._ultima_validacion().estado == 'quitado':
                        # Se quitó de la lista y la atiende una persona (el asistente no la va a pasar): vuelve a salir.
                        self._abrir_comprobante(mensaje)
            except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
                raise   # chocó con otra petición: Odoo repite esta entera (si se tragara, el comprobante se perdería)
            except Exception:   # noqa: BLE001 — nunca rompe el registro del mensaje
                _logger.exception('Juan: no se pudo sumar el comprobante a la conversación %s', self.id)
        return resultado

    # -- La pantalla: los dos botones en el aviso ---------------------------------------------------------------

    @api.model
    def resolver_pago(self, conversacion_id, validacion_id, accion):
        """«✅ Pago correcto» o «❌ No llegó» en el aviso del hilo. Tocar ES la confirmación; corre como quien toca."""
        conv = self._para_panel(conversacion_id)
        if accion not in ('pagado', 'no_llego'):
            raise UserError(self.env._('Eso no es una respuesta al comprobante.'))
        if not isinstance(validacion_id, int) or isinstance(validacion_id, bool):
            raise UserError(self.env._('Falta el comprobante.'))
        validacion = self.env['dcasa.pago.validacion'].sudo().browse(validacion_id).exists()
        if not validacion or validacion.conversacion_id != conv:
            raise UserError(self.env._('Ese comprobante ya no está en esta conversación.'))
        resultado = validacion.with_env(self.env)._resolver(accion, 'panel')
        return {**resultado, 'conversacion': conv._resumen_panel()}


class DcasaMensajePago(models.Model):
    _inherit = 'dcasa.mensaje'

    validacion_pago_id = fields.Many2one('dcasa.pago.validacion', 'Comprobante por validar', readonly=True,
                                         ondelete='set null', index='btree_not_null')

    def _como_dict(self):
        datos = super()._como_dict()
        validacion = self.sudo().validacion_pago_id
        if self.tipo == 'aviso' and validacion:
            datos['validacion_pago'] = {
                'id': validacion.id, 'estado': validacion.estado, 'comprobantes': validacion.comprobantes,
                'puede': puede_validar(self.env.user), 'pagar': bool(validacion.orden_id),
                'resultado': validacion.resultado or '',
            }
        return datos


class SaleOrderPago(models.Model):
    _inherit = 'sale.order'

    dcasa_validacion_pago_ids = fields.One2many('dcasa.pago.validacion', 'orden_id', 'Comprobantes de pago',
                                                readonly=True)

    @api.model
    def _dcasa_dominio_por_cobrar(self, partner):
        """Cotizaciones abiertas, o ventas con algo por facturar o con su factura (hecha desde la venta) sin cobrar,
        de esa clienta."""
        sin_cobrar = [('move_id.move_type', '=', 'out_invoice'), ('parent_state', '=', 'posted'),
                      ('move_id.payment_state', 'in', ('not_paid', 'partial'))]
        return [('partner_id', 'child_of', partner.commercial_partner_id.id),
                '|', ('state', 'in', COTIZACION),
                '&', ('state', '=', 'sale'),
                '|', ('invoice_status', '=', 'to invoice'),
                ('order_line', 'any', [('invoice_lines', 'any', sin_cobrar)])]

    def _dcasa_por_cobrar(self):
        self.ensure_one()
        orden = self.sudo()
        return bool(orden.search_count([('id', '=', orden.id)] + orden._dcasa_dominio_por_cobrar(orden.partner_id),
                                       limit=1))

    @api.model
    def _dcasa_dominio_vencidas(self):
        """Una cotización con un comprobante esperando validación no se cancela sola: la clienta ya pagó."""
        return super()._dcasa_dominio_vencidas() + [
            ('dcasa_validacion_pago_ids', 'not any', [('estado', '=', 'pendiente')])]


class ResPartnerCorreoOpcional(models.Model):
    _inherit = 'res.partner'

    @api.model
    def _dcasa_contacto_del_documento(self, partner_documento, sin_correo=None):
        """«Pago correcto» (1.7): el correo nunca frena la venta ni la factura; el celular, sí."""
        if self.env.context.get(CLAVE_CORREO_OPCIONAL) is _CORREO_OPCIONAL:
            sin_correo = True
        return super()._dcasa_contacto_del_documento(partner_documento, sin_correo=sin_correo)


class BrianTelegramEnlacePago(models.Model):
    _inherit = 'brian.telegram.enlace'

    def _procesar_callback(self, callback, update_id=None):
        """«✅ Pago correcto» / «❌ No llegó» / «✅ Sí, es de S00066» del aviso, con la misma seguridad que los demás
        botones de Juan."""
        dato = str(callback.get('data') or '')
        coincide = CALLBACK_PAGO.fullmatch(dato)
        reemplazo = CALLBACK_REEMPLAZO.fullmatch(dato)
        if not coincide and not reemplazo:
            return super()._procesar_callback(callback, update_id)
        mensaje = callback.get('message') or {}
        chat = mensaje.get('chat') or {}
        chat_id = str(chat.get('id') or '')
        self._api('answerCallbackQuery', {'callback_query_id': callback.get('id')})
        if chat.get('type') != 'private' or str((callback.get('from') or {}).get('id')) != chat_id:
            return False
        enlace = self._enlace_vigente(chat_id)   # un usuario desactivado ya no valida nada
        if not enlace:
            return False
        mensaje_id = mensaje.get('message_id')
        if mensaje_id:
            # Se quitan los botones de pago de ese aviso en cuanto se tocan: un doble toque no repite nada.
            quedan = [fila for fila in ((mensaje.get('reply_markup') or {}).get('inline_keyboard') or [])
                      if isinstance(fila, list) and fila and all(isinstance(b, dict) for b in fila)
                      and not any(str(b.get('callback_data') or '').startswith(BOTONES_DE_PAGO) for b in fila)]
            self._api('editMessageReplyMarkup', {'chat_id': chat_id, 'message_id': mensaje_id,
                                                 'reply_markup': {'inline_keyboard': quedan}})
        if reemplazo:
            return enlace._resolver_pago_desde_telegram(int(reemplazo.group(1)), 'pagado', mensaje_id,
                                                        orden_id=int(reemplazo.group(2)))
        accion = 'pagado' if coincide.group(1) == 'p' else 'no_llego'
        return enlace._resolver_pago_desde_telegram(int(coincide.group(2)), accion, mensaje_id)

    def _resolver_pago_desde_telegram(self, validacion_id, accion, mensaje_id=None, orden_id=None):
        """``orden_id``: la venta de «✅ Sí, es de S00066» (la que se acepta en lugar de la cotización cancelada)."""
        self.ensure_one()
        yo = self._como_usuario()
        validacion = yo.env['dcasa.pago.validacion'].browse(validacion_id)
        if not validacion.sudo().exists():
            return self._enviar(self.chat_id, self.env._('Ese comprobante ya no existe.'))
        reemplazo = yo.env['sale.order'].browse(orden_id) if orden_id else None
        try:
            resultado = validacion._resolver(accion, 'telegram', reemplazo=reemplazo)
        except (UserError, AccessError, ValidationError) as error:
            validacion.sudo()._reponer_botones(self.chat_id, mensaje_id)
            return self._enviar(self.chat_id, self.env._('No se hizo nada: %s', error.args[0] if error.args else error))
        respondido = any(s.get('chat') == str(self.chat_id) and s.get('id') == mensaje_id
                         for s in validacion.sudo()._salidas())
        if resultado.get('repetido') or not respondido:
            return self._enviar(self.chat_id, resultado['texto'])
        return True
