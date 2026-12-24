"""Reprogramar una entrega, recibir en bodega lo devuelto y volver a mandar lo reprogramado (tablero de entregas,
2026-12-15; docs/CHOFERES.md › «Tablero de entregas»).

* **Reprogramar** (``_reprogramar``): la clienta dijo que no estará, pidió otro día o no contestó. Se anota el día
  acordado, una franja de hora opcional y el motivo; la entrega vuelve a «esperando» (``pendiente``) por el único camino
  de siempre (``_transicion``, con ``tipo='reprograma'``: los pasos de ``reglas.TRANSICIONES_REPROGRAMAR`` solo valen
  así) y queda su fila en el libro. Si un chofer la llevaba, la suelta: deja de ver la dirección y el teléfono, como
  con «Soltar», pero **sin ofrecérsela a los demás** (la clienta no estará). Desde «no estuvo en casa» cuenta un intento
  más, como «Volver a ofrecer». No se ofrece a los choferes antes del día acordado: ese día vuelve a «Por mandar».
* **Recibido en bodega** (``_recibir_en_bodega``): Bodega dice que ya tiene lo que se devolvió (quién y cuándo, con su
  fila en el libro). **No mueve inventario ni dinero**: «se devolvió» solo avisa (así en el origen) y Bodega sigue
  corrigiendo a mano.
* **Volver a mandar** (``_mandar_entrega``): manda al chofer una entrega que espera (por ejemplo, la reprogramada cuyo
  día llegó), con las mismas reglas y el mismo libro que «Mandar al chofer».

Nada de esto toca pagos, facturas ni inventario. Todo pasa por ``exigir_asignador`` (Gerencia, administradores y la
persona de quien reparte) salvo recibir en bodega (Gerencia, administradores y la jefatura de Inventario).
"""
import logging

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_base import DCASA_TZ
from odoo.addons.dcasa_ubicacion.motor import casa
from odoo.exceptions import AccessError, UserError

from ..motor import reglas
from ..motor import tablero as motor_tablero
from .entrega import EntregaNoDisponible, exigir_asignador, origen_del_panel
from .mandar import SIN_CHOFER, _texto_de_faltas

_logger = logging.getLogger(__name__)

GRUPOS_BODEGA = ('dcasa_base.group_gerencia', 'base.group_system', 'stock.group_stock_manager')


def puede_recibir(env):
    """Quién dice «Recibido en bodega»: Gerencia, administradores y la jefatura de Inventario (los mismos que reciben
    el aviso de «se devolvió»)."""
    return env.su or env.user._dcasa_es_gerencia() or any(env.user.has_group(g) for g in GRUPOS_BODEGA)


def exigir_recibidor(env):
    if not puede_recibir(env):
        raise AccessError(env._('Decir que Bodega recibió lo devuelto es de Gerencia y de la jefatura de Inventario.'))


def hoy_panama(env):
    return fields.Date.context_today(env['dcasa.chofer.entrega'].with_context(tz=DCASA_TZ))


class DcasaChoferEntregaReprogramar(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    reprogramada_para = fields.Date(
        'Reprogramada para', readonly=True, copy=False, index='btree_not_null',
        help='El día que se acordó con la clienta. Antes de ese día no se ofrece a los choferes.')
    reprogramada_franja = fields.Char('Hora acordada', readonly=True, copy=False,
                                      help='La franja de hora que se acordó con la clienta, si se acordó una.')
    reprogramada_motivo = fields.Selection(motor_tablero.MOTIVOS, 'Por qué se reprogramó', readonly=True, copy=False)
    recibida_en_bodega_el = fields.Datetime('Bodega la recibió el', readonly=True, copy=False,
                                            help='Cuándo dijo Bodega que ya tiene lo que se devolvió.')
    recibida_por_id = fields.Many2one('res.users', 'La recibió', readonly=True, copy=False, ondelete='set null')
    para_txt = fields.Char('Para cuándo', compute='_compute_para_txt')

    @api.depends('reprogramada_para', 'reprogramada_franja')
    def _compute_para_txt(self):
        for entrega in self:
            entrega.para_txt = motor_tablero.para_txt(entrega.reprogramada_para, entrega.reprogramada_franja or '')

    # ------------------------------------------------------------------------
    # Ayudas para la sincronía y el tablero
    # ------------------------------------------------------------------------

    def _reprogramada_a_futuro(self):
        self.ensure_one()
        return motor_tablero.reprogramada_a_futuro(self.reprogramada_para, hoy_panama(self.env))

    def _ya_salio_antes(self):
        """¿Un chofer ya la llevó alguna vez? (Bodega valida la salida al dársela al chofer: si después no se pudo
        entregar, la salida «hecha» no quiere decir que Bodega la despachó sin chofer.)"""
        self.ensure_one()
        return bool(self.env['dcasa.chofer.evento'].sudo().search_count(
            [('entrega_id', '=', self.id), ('tipo', 'in', ('toma', 'asigna'))], limit=1))

    # ------------------------------------------------------------------------
    # Reprogramar
    # ------------------------------------------------------------------------

    def _reprogramar(self, fecha, motivo, franja='', nota='', usuario=None):
        """La clienta acordó otro día: la entrega vuelve a «esperando» con ese día (y la franja y el motivo), con su
        fila en el libro. Si un chofer la llevaba, la suelta sin ofrecérsela a los demás. Devuelve el chofer que la
        llevaba (vacío si nadie)."""
        self.ensure_one()
        exigir_asignador(self.env)
        usuario = usuario or self.env.user
        problema = motor_tablero.problema_de_reprogramar(fecha, motivo, hoy_panama(self.env), nota)
        if problema:
            raise UserError(problema)
        entrega = self.sudo()
        entrega.invalidate_recordset(['estado', 'chofer_id'])
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no hace falta (se canceló).'))
        de, chofer = entrega.estado, entrega.chofer_id
        if de not in motor_tablero.REPROGRAMABLES:
            raise UserError(self.env._('Esta entrega ya cerró (%s): no se reprograma.', reglas.NOMBRES.get(de, de)))
        franja = motor_tablero.franja_limpia(franja)
        texto = self.env._('%(para)s. Motivo: %(motivo)s.', para=motor_tablero.para_txt(fecha, franja),
                           motivo=motor_tablero.NOMBRES_MOTIVO[motivo])
        if reglas.nota_limpia(nota):
            texto += ' ' + reglas.nota_limpia(nota)
        if chofer:
            texto += ' ' + self.env._('Lo llevaba %s: ya no lo ve.', chofer.name)
        valores = {'reprogramada_para': fecha, 'reprogramada_franja': franja or False,
                   'reprogramada_motivo': motivo, 'tomada_el': False,
                   # Lo que se mande de nuevo se marca otra vez (en «solo lo que manda quien reparte» no se ofrece
                   # solo).
                   'mandada_el': False, 'mandada_por_id': False}
        if de == 'no_estuvo':
            valores.update({'intento': entrega.intento + 1, 'cerrada_el': False})
        with self.env.cr.savepoint():
            # Primero los datos del día (el tablero los lee al anotar en el libro) y después el cambio de estado, que
            # compara y cambia en un solo UPDATE: si alguien la cambió a la vez, no queda nada a medias.
            entrega.write(valores)
            entrega._transicion(
                'pendiente', de, tipo=reglas.TIPO_REPROGRAMA, origen=origen_del_panel(self.env), chofer_de=chofer,
                chofer_a=None, usuario=usuario, nota=texto,
                aviso=self.env._('Esta entrega cambió mientras la reprogramabas: vuelve a mirarla.'))
        entrega._anotar_reprogramada(texto)
        return chofer

    def _anotar_reprogramada(self, texto):
        """Una nota interna en la venta (quien abra la venta ve que se reprogramó y para cuándo)."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                self.order_id.sudo().message_post(
                    body=Markup('<p>%s</p>') % escape(self.env._('📅 %(entrega)s se reprogramó. %(texto)s',
                                                                 entrega=self.name, texto=texto)),
                    subtype_xmlid='mail.mt_note', message_type='comment',
                    author_id=self.env.ref('base.partner_root').id)
        except Exception:  # noqa: BLE001 - la nota es un extra
            _logger.warning('Choferes: no se pudo anotar en la venta que %s se reprogramó.', self.name, exc_info=True)

    def _enlace_reprogramada(self, chofer):
        """El enlace de WhatsApp para avisarle al chofer que ya no lleve el pedido (texto fijo: su nombre, el número de
        la entrega y el día; nada de la clienta). ``''`` si su celular no sirve. No envía nada."""
        self.ensure_one()
        numero = casa.numero_whatsapp(chofer.sudo().celular) if chofer else ''
        if not numero:
            return ''
        texto = motor_tablero.texto_reprogramada_chofer(
            chofer.name, self.name, motor_tablero.para_txt(self.reprogramada_para))
        return casa.enlace_whatsapp(numero, texto)

    @api.model
    def _crear_reprogramada(self, salida, fecha, motivo, franja='', nota='', usuario=None):
        """Un pedido pagado a domicilio que todavía no tenía entrega del chofer y la clienta ya pidió otro día: se crea
        su entrega en «esperando» con el día acordado (y su fila en el libro)."""
        exigir_asignador(self.env)
        usuario = usuario or self.env.user
        problema = motor_tablero.problema_de_reprogramar(fecha, motivo, hoy_panama(self.env), nota)
        if problema:
            raise UserError(problema)
        salida = salida.sudo()
        if not salida.sale_id or salida.state in ('done', 'cancel'):
            raise UserError(self.env._('Esa salida de bodega ya no está pendiente.'))
        Entrega = self.sudo()
        entrega = Entrega.search([('picking_id', '=', salida.id)], limit=1)
        if entrega:
            return entrega.with_env(self.env)._reprogramar(fecha, motivo, franja, nota, usuario)
        franja = motor_tablero.franja_limpia(franja)
        texto = self.env._('%(para)s. Motivo: %(motivo)s.', para=motor_tablero.para_txt(fecha, franja),
                           motivo=motor_tablero.NOMBRES_MOTIVO[motivo])
        if reglas.nota_limpia(nota):
            texto += ' ' + reglas.nota_limpia(nota)
        with self.env.cr.savepoint():
            entrega = Entrega.create({
                'picking_id': salida.id, 'order_id': salida.sale_id.id, 'company_id': salida.company_id.id,
                'estado': 'pendiente', 'reprogramada_para': fecha, 'reprogramada_franja': franja or False,
                'reprogramada_motivo': motivo})
            self.env['dcasa.chofer.evento']._asentar(
                entrega, reglas.TIPO_REPROGRAMA, de=False, a='pendiente', origen=origen_del_panel(self.env),
                usuario=usuario, nota=texto)
        entrega._anotar_reprogramada(texto)
        return self.env['dcasa.chofer']

    def action_reprogramar(self):
        """Botón «Reprogramar»: abre la ventana para anotar el día acordado con la clienta."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': self.env._('Reprogramar %s', self.name),
                'res_model': 'dcasa.chofer.reprogramar', 'view_mode': 'form', 'target': 'new',
                'context': {'default_entrega_id': self.id, 'default_picking_id': self.picking_id.id}}

    # ------------------------------------------------------------------------
    # Recibido en bodega
    # ------------------------------------------------------------------------

    def _recibir_en_bodega(self, nota='', usuario=None):
        """Bodega dice que ya tiene lo que se devolvió: quién y cuándo, con su fila en el libro. Compara y marca en un
        solo ``UPDATE`` (dos toques no repiten nada). No mueve inventario ni dinero."""
        self.ensure_one()
        exigir_recibidor(self.env)
        usuario = usuario or self.env.user
        entrega = self.sudo()
        entrega.flush_recordset(['estado', 'recibida_en_bodega_el'])
        self.env.cr.execute(
            """UPDATE dcasa_chofer_entrega
                  SET recibida_en_bodega_el = (NOW() AT TIME ZONE 'UTC'), recibida_por_id = %s
                WHERE id = %s AND estado = 'devuelta' AND recibida_en_bodega_el IS NULL""", [usuario.id, entrega.id])
        if self.env.cr.rowcount != 1:
            entrega.invalidate_recordset(['estado', 'recibida_en_bodega_el', 'recibida_por_id'])
            if entrega.estado != 'devuelta':
                raise UserError(self.env._('Solo se recibe en bodega un pedido que se devolvió.'))
            raise EntregaNoDisponible(self.env._('Ya estaba recibido en bodega (lo marcó %s).',
                                                 entrega.recibida_por_id.name or ''))
        entrega.invalidate_recordset(['recibida_en_bodega_el', 'recibida_por_id'])
        texto = self.env._('Lo recibió %s en bodega. No se movió inventario ni dinero: lo que haga falta se corrige '
                           'a mano.', usuario.name)
        if reglas.nota_limpia(nota):
            texto += ' ' + reglas.nota_limpia(nota)
        self.env['dcasa.chofer.evento']._asentar(
            entrega, 'recibe_bodega', de='devuelta', a='devuelta',
            origen='gerencia' if self.env.su or self.env.user._dcasa_es_gerencia() else 'bodega', usuario=usuario,
            nota=texto)
        return True

    def action_recibido_en_bodega(self):
        """Botón «Recibido en bodega» de una entrega que se devolvió."""
        exigir_recibidor(self.env)
        for entrega in self:
            entrega.check_access('read')
            entrega._recibir_en_bodega()
        return True

    # ------------------------------------------------------------------------
    # Volver a mandar lo que espera (lo reprogramado)
    # ------------------------------------------------------------------------

    def _mandar_entrega(self, usuario=None):
        """Manda al chofer UNA entrega que espera (``pendiente``), por ejemplo la reprogramada cuyo día llegó. Si la
        salida de bodega todavía no salió, exige lo mismo que «Mandar al chofer» (pagado completo y salida lista); si
        ya salió una vez con un chofer, no hace falta (la mercancía ya está preparada). Con un solo chofer con PIN (y el
        ajuste), se la asigna a él. Devuelve el resultado de «Mandar al chofer» (``mensaje``, ``avisos``)."""
        self.ensure_one()
        exigir_asignador(self.env)
        usuario = usuario or self.env.user
        entrega = self.sudo()
        entrega.invalidate_recordset(['estado', 'chofer_id'])
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no hace falta (se canceló).'))
        if entrega.estado != 'pendiente':
            raise UserError(self.env._('Esta entrega ya está con los choferes o ya cerró (%s).',
                                       reglas.NOMBRES.get(entrega.estado, entrega.estado)))
        Entrega = self.env['dcasa.chofer.entrega']
        if entrega.picking_id.state != 'done':
            revision = Entrega._revisar_orden(entrega.order_id)
            if entrega.picking_id not in revision['mandables']:
                raise UserError(_texto_de_faltas(revision['faltas'] or [self.env._(
                    'La salida de bodega %s todavía no está lista.', entrega.picking_id.name)]))
        choferes = Entrega._choferes_que_cuentan()
        if not choferes:
            raise UserError(_texto_de_faltas([SIN_CHOFER]))
        unico = choferes if len(choferes) == 1 and self.env['dcasa.chofer.ajustes']._asigna_si_hay_uno_vigente() \
            else choferes.browse()
        origen = origen_del_panel(self.env)
        with self.env.cr.savepoint():
            entrega._transicion('disponible', 'pendiente', tipo='ofrece', origen=origen, usuario=usuario,
                                aviso=self.env._('Esta entrega cambió mientras la mandabas: vuelve a mirarla.'))
            entrega.write({'mandada_el': fields.Datetime.now(), 'mandada_por_id': usuario.id})
            self.env['dcasa.chofer.evento']._asentar(
                entrega, 'manda', de='disponible', a='disponible', origen=origen, usuario=usuario,
                nota=self.env._('La mandó %s.', usuario.name))
        asignadas = Entrega.browse()
        if unico:
            try:
                with self.env.cr.savepoint():
                    self.with_env(self.env)._asignar(unico, nota=self.env._(
                        'Se la mandó %(quien)s a %(chofer)s.', quien=usuario.name, chofer=unico.name))
                asignadas |= entrega
            except UserError:
                _logger.info('Choferes: %s no se pudo asignar a %s al mandarla; queda ofrecida.', entrega.name,
                             unico.name, exc_info=True)
        entrega.invalidate_recordset()
        resultado = {'mandadas': [Entrega._mandada_como_dict(entrega)], 'ya_estaban': [], 'faltas': [],
                     'avisos': Entrega._avisos_whatsapp(entrega, choferes)}
        resultado['mensaje'] = Entrega._mensaje_de_mandar(resultado)
        Entrega._anotar_que_se_mando(entrega.order_id, entrega, usuario)
        return resultado

    def action_mandar_de_nuevo(self):
        """Botón «Mandar al chofer» de una entrega que espera (la reprogramada)."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        resultado = self._mandar_entrega(self.env.user)
        return self.env['dcasa.chofer.tablero']._notificar(self.env._('Mandar al chofer'), resultado)
