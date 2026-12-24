"""Envíos › Tablero de entregas: cómo van todas las entregas a domicilio, en columnas, de un vistazo (así en el origen,
2026-12-15; docs/CHOFERES.md › «Tablero de entregas»).

Es una **foto** (``dcasa.chofer.tablero``): una fila por salida de bodega a domicilio que hay que seguir, con su columna
(``etapa``, ``motor/tablero.py``) y lo que muestra la tarjeta, ya guardado. Así el tablero se pinta con una sola
lectura y las cuentas de cada columna salen de un solo ``GROUP BY``, aunque haya cientos de pedidos. La foto no decide
nada: lo que manda son las entregas y su libro.

* **Se pone al día sola**: cada vez que una entrega cambia (cualquier fila nueva del libro, ``models/tablero_ganchos``),
  cada 5 minutos con el cron de la sincronía, al abrir el tablero (a lo más una vez por minuto) y con «Actualizar».
* Además de las entregas de los choferes trae los pedidos **pagados completos a domicilio que nadie ha mandado**
  todavía (sin entrega del chofer): los de la tienda web que nadie coordinó salen aquí, en «Por mandar al chofer».
* Nadie la escribe por RPC (el ACL es solo de lectura); un fallo al ponerla al día nunca frena un cambio de una entrega.
"""
import logging
import time
from datetime import datetime
from datetime import time as hora

import pytz

from odoo import api, fields, models
from odoo.addons.dcasa_barras.models.bodega import LIMITE_BUSQUEDA, dominio_pendientes
from odoo.addons.dcasa_base import DCASA_TZ

from ..motor import reglas
from ..motor import tablero as motor
from .entrega import exigir_asignador, exigir_mandador, por_transportista
from .reprogramar import exigir_recibidor, hoy_panama

_logger = logging.getLogger(__name__)

SEGUNDOS_ENTRE_FOTOS = 60
_ULTIMA_FOTO = {}           # base de datos → instante (time.monotonic) de la última foto completa

ABIERTOS = ('pendiente', 'disponible', 'tomada', 'no_estuvo')
FALTAS = {
    'listo': 'Listo para mandar',
    'listo_bodega': 'Listo en bodega: mándalo al chofer',
    'apartando': 'Bodega lo está apartando',
    'esperando_bodega': 'Mandado: esperando a Bodega',
    'hoy_toca': 'Hoy toca: mándalo al chofer',
    'llamar': 'Llama a la clienta y reprograma',
    'recibir': 'Bodega: confirma que lo recibiste',
}


def inicio_de_hoy_utc(hoy):
    """El comienzo del día ``hoy`` de Panamá, en UTC sin zona (como guarda Odoo)."""
    local = pytz.timezone(DCASA_TZ).localize(datetime.combine(hoy, hora.min))
    return local.astimezone(pytz.utc).replace(tzinfo=None)


def dia_panama(momento):
    if not momento:
        return None
    return pytz.utc.localize(momento).astimezone(pytz.timezone(DCASA_TZ)).date()


class DcasaChoferTablero(models.Model):
    _name = 'dcasa.chofer.tablero'
    _description = 'Tablero de entregas (foto de cómo van)'
    _order = 'desde asc, id asc'
    _rec_name = 'pedido'

    picking_id = fields.Many2one('stock.picking', 'Salida de bodega', required=True, readonly=True, index=True,
                                 ondelete='cascade')
    order_id = fields.Many2one('sale.order', 'Venta', readonly=True, index=True, ondelete='cascade')
    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega del chofer', readonly=True,
                                 index='btree_not_null', ondelete='cascade')
    company_id = fields.Many2one('res.company', 'Empresa', readonly=True, index=True)
    etapa = fields.Selection(motor.ETAPAS, 'Columna', required=True, readonly=True, index=True, group_expand=True)
    estado = fields.Selection(reglas.ESTADOS, 'Estado de la entrega', readonly=True,
                              help='Vacío: el pedido todavía no tiene entrega del chofer.')
    pedido = fields.Char('Pedido', readonly=True)
    entrega_nombre = fields.Char('Entrega', readonly=True)
    cliente = fields.Char('Cliente', readonly=True, help='Solo el nombre de pila.')
    zona = fields.Char('Zona', readonly=True)
    monto = fields.Monetary('Monto', currency_field='currency_id', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', readonly=True, index='btree_not_null')
    chofer = fields.Char('Nombre del chofer', readonly=True)
    desde = fields.Datetime('Desde', readonly=True, help='Desde cuándo está en esta columna.')
    dia = fields.Date('Día', readonly=True, index=True,
                      help='El día que se acordó con la clienta si se reprogramó; si no, el día en que llegó a esta '
                           'columna (hora de Panamá).')
    web = fields.Boolean('De la tienda web', readonly=True)
    metodo = fields.Char('Método de entrega', readonly=True)
    reprogramada_para = fields.Date('Reprogramada para', readonly=True)
    franja = fields.Char('Hora acordada', readonly=True)
    falta = fields.Char('Qué toca', readonly=True)
    intento = fields.Integer('Intento', readonly=True)
    avisada = fields.Boolean('Se avisó a Bodega que nadie la toma', readonly=True)
    tiempo_txt = fields.Char('Tiempo', compute='_compute_tiempo')
    alerta = fields.Boolean('En rojo', compute='_compute_tiempo')
    para_txt = fields.Char('Para cuándo', compute='_compute_tiempo')

    _una_por_salida = models.Constraint('UNIQUE(picking_id)', 'Esa salida ya está en el tablero.')

    @api.depends('desde', 'etapa', 'reprogramada_para', 'franja')
    @api.depends_context('uid')
    def _compute_tiempo(self):
        ahora = fields.Datetime.now()
        hoy = hoy_panama(self.env)
        minutos = self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes()
        for fila in self:
            segundos = (ahora - fila.desde).total_seconds() if fila.desde else None
            fila.tiempo_txt = motor.tiempo_txt(segundos) if segundos is not None else ''
            fila.para_txt = (motor.para_txt(fila.reprogramada_para, fila.franja or '')
                             if fila.etapa != 'entregada_hoy' else '')
            fila.alerta = motor.en_alerta(
                fila.etapa, segundos, minutos,
                para_hoy_o_antes=bool(fila.reprogramada_para and fila.reprogramada_para <= hoy))

    # ------------------------------------------------------------------------
    # La foto: qué fila va y con qué
    # ------------------------------------------------------------------------

    @api.model
    def _valores_de_entregas(self, entregas, hoy):
        """``{id de la salida: valores}`` de esas entregas (las que no van en el tablero, con ``None``)."""
        entregas = entregas.sudo()
        if not entregas:
            return {}
        ultimo = {entrega.id: cuando for entrega, cuando in self.env['dcasa.chofer.evento'].sudo()._read_group(
            [('entrega_id', 'in', entregas.ids)], ['entrega_id'], ['ocurrido_en:max'])}
        valores = {}
        for entrega in entregas:
            columna = motor.etapa(entrega.estado, hoy=hoy, reprogramada_para=entrega.reprogramada_para,
                                  recibida=bool(entrega.recibida_en_bodega_el),
                                  regresa=entrega._regresa_a_la_tienda(),
                                  cerrada_dia=dia_panama(entrega.cerrada_el))
            if columna is None:
                valores[entrega.picking_id.id] = None
                continue
            desde = {'disponible': entrega.disponible_desde, 'tomada': entrega.tomada_el}.get(
                entrega.estado) or (entrega.cerrada_el if entrega.estado in reglas.FINALES else None) or \
                ultimo.get(entrega.id) or entrega.create_date
            if entrega.estado == 'no_estuvo':
                falta = FALTAS['llamar']
            elif entrega.estado == 'devuelta' or columna == 'devuelta':
                falta = FALTAS['recibir']
            elif entrega.estado == 'pendiente' and columna == 'por_mandar':
                falta = FALTAS['hoy_toca'] if entrega.reprogramada_para else (
                    FALTAS['esperando_bodega'] if entrega.mandada_el else FALTAS['listo'])
            else:
                falta = False
            fila = self._valores_de_la_venta(entrega.picking_id, entrega.order_id)
            fila.update({
                'entrega_id': entrega.id, 'etapa': columna, 'estado': entrega.estado,
                'entrega_nombre': entrega.name, 'zona': entrega._zona_txt() or False,
                'chofer_id': entrega.chofer_id.id or False, 'chofer': entrega.chofer_id.name or False,
                'desde': desde, 'falta': falta, 'intento': entrega.intento,
                'reprogramada_para': entrega.reprogramada_para or False,
                'franja': entrega.reprogramada_franja or False,
                'avisada': bool(entrega.sin_tomar_avisada_el),
                'dia': (entrega.reprogramada_para if entrega.reprogramada_para and columna in (
                    'por_mandar', 'reprogramar') else dia_panama(desde)) or False,
            })
            valores[entrega.picking_id.id] = fila
        return valores

    @api.model
    def _valores_de_la_venta(self, salida, pedido):
        """Lo de la tarjeta que sale de la venta: número, nombre de pila, monto, si es de la web y el método."""
        pedido = pedido.sudo()
        destino = pedido.partner_shipping_id or pedido.partner_id
        metodo = salida.sudo().carrier_id or pedido.carrier_id
        return {
            'picking_id': salida.id, 'order_id': pedido.id or False, 'company_id': salida.company_id.id,
            'pedido': pedido.name or salida.name,
            'cliente': motor.nombre_de_pila(destino.name or pedido.partner_id.name) or False,
            'monto': pedido.amount_total, 'currency_id': pedido.currency_id.id or False,
            'web': bool('website_id' in pedido._fields and pedido.website_id),
            'metodo': metodo.name or False,
        }

    @api.model
    def _valores_sin_entrega(self, hoy):
        """``{id de la salida: valores}`` de los pedidos pagados completos a domicilio que todavía no tienen entrega del
        chofer (nadie los ha mandado): la columna «Por mandar al chofer». Con las mismas cuentas del panel de Bodega."""
        Bodega = self.env['dcasa.bodega'].sudo()
        pendientes = self.env['stock.picking'].sudo().search(
            dominio_pendientes() + [('sale_id', '!=', False)], order='scheduled_date asc, id asc',
            limit=LIMITE_BUSQUEDA)
        # «Listo en bodega» (19 dic 2026): lo que Bodega ya validó y nadie mandó también espera al chofer.
        pendientes |= self.env['dcasa.chofer.entrega']._salidas_hechas_recientes()
        con_entrega = set(self.env['dcasa.chofer.entrega'].sudo().search(
            [('picking_id', 'in', pendientes.ids)]).picking_id.ids)
        salidas = pendientes.filtered(lambda s: s.id not in con_entrega and s.sale_id.state == 'sale')
        if not salidas:
            return {}
        pedidos = salidas.sale_id
        pagos = Bodega._pagos_de_pedidos(pedidos)
        flete = Bodega._productos_flete(pedidos.order_line.product_id)
        Entrega = self.env['dcasa.chofer.entrega'].sudo()
        valores = {}
        for salida in salidas:
            pedido = salida.sale_id
            if pagos.get(pedido.id) != 'pagada' or Bodega._como(salida, pedido, flete) != 'envio':
                continue
            if salida.state == 'done' and por_transportista(salida, pedido):
                continue                    # Ferguson: validar es dárselo al transportista
            lista = salida.state == 'done' or Bodega._estado(Bodega._movimientos(salida)) == 'lista'
            desde = pedido.date_order or salida.create_date
            fila = self._valores_de_la_venta(salida, pedido)
            # La zona, con la misma cuenta que ve el chofer (sin entrega todavía: se arma con una en memoria).
            zona = Entrega.new({'picking_id': salida.id, 'order_id': pedido.id})._zona_txt()
            fila.update({
                'entrega_id': False, 'etapa': 'por_mandar', 'estado': False, 'entrega_nombre': False,
                'zona': zona or False, 'chofer_id': False, 'chofer': False, 'desde': desde,
                'falta': (FALTAS['listo_bodega'] if salida.state == 'done' else FALTAS['listo']) if lista
                else FALTAS['apartando'], 'intento': 0,
                'reprogramada_para': False, 'franja': False, 'avisada': False, 'dia': dia_panama(desde) or False,
            })
            valores[salida.id] = fila
        return valores

    @staticmethod
    def _cambios(fila, valores):
        """Solo lo que cambió (así una foto que no cambia nada no escribe nada)."""
        cambios = {}
        for nombre, valor in valores.items():
            campo = fila._fields[nombre]
            actual = fila[nombre]
            if campo.type == 'many2one':
                actual = actual.id
            if (actual or False) != (valor or False):
                cambios[nombre] = valor
        return cambios

    @api.model
    def _guardar(self, valores, filas):
        """Pone ``filas`` (las de la foto que se miran) como dicen ``valores``: cambia lo que cambió, borra lo que ya no
        va y crea lo nuevo."""
        Tablero = self.sudo()
        for fila in filas:
            nuevos = valores.pop(fila.picking_id.id, None)
            if nuevos is None:
                fila.unlink()
                continue
            cambios = self._cambios(fila, nuevos)
            if cambios:
                fila.write(cambios)
        nuevas = [fila for fila in valores.values() if fila]
        if nuevas:
            Tablero.create(nuevas)

    @api.model
    def _refrescar(self):
        """La foto completa: todas las entregas que van en el tablero y los pedidos pagados que nadie ha mandado. Nunca
        falla (devuelve si pudo)."""
        try:
            with self.env.cr.savepoint():
                hoy = hoy_panama(self.env)
                Entrega = self.env['dcasa.chofer.entrega'].sudo()
                entregas = Entrega.search([
                    '|', '|', ('estado', 'in', ABIERTOS),
                    '&', ('estado', '=', 'devuelta'), ('recibida_en_bodega_el', '=', False),
                    '&', ('estado', '=', 'entregada'), ('cerrada_el', '>=', inicio_de_hoy_utc(hoy))])
                valores = self._valores_de_entregas(entregas, hoy)
                valores.update(self._valores_sin_entrega(hoy))
                self._guardar(valores, self.sudo().search([]))
        except Exception:  # noqa: BLE001 - el tablero es una foto: si falla, se queda la de antes
            _logger.exception('Choferes: no se pudo poner al día el tablero de entregas.')
            return False
        _ULTIMA_FOTO[self.env.cr.dbname] = time.monotonic()
        return True

    @api.model
    def _refrescar_si_hace_falta(self, cada=SEGUNDOS_ENTRE_FOTOS):
        if time.monotonic() - _ULTIMA_FOTO.get(self.env.cr.dbname, -1e9) < cada:
            return False
        return self._refrescar()

    @api.model
    def _refrescar_entregas(self, entregas):
        """Solo la fila de esas entregas (lo que llama el gancho del libro en cada cambio)."""
        entregas = entregas.sudo().exists()
        if not entregas:
            return
        valores = self._valores_de_entregas(entregas, hoy_panama(self.env))
        self._guardar(valores, self.sudo().search([('picking_id', 'in', entregas.picking_id.ids)]))

    # ------------------------------------------------------------------------
    # Lo que se abre y los botones de la tarjeta
    # ------------------------------------------------------------------------

    @api.model
    def _accion_tablero(self):
        """El menú: pone al día la foto (a lo más una vez por minuto) y abre el tablero."""
        self.check_access('read')
        self._refrescar_si_hace_falta()
        return self.env['ir.actions.act_window']._for_xml_id('dcasa_choferes.accion_tablero_entregas')

    def action_actualizar(self):
        """Botón «Actualizar»: mira qué pedidos ya están listos y pone al día el tablero ahora mismo."""
        self.check_access('read')
        self.env['dcasa.chofer.entrega']._sincronizar()
        self._refrescar()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def action_abrir(self):
        """Tocar la tarjeta: abre la entrega con su libro; si todavía no tiene entrega del chofer, la venta (o, para
        quien no ve ventas, la salida de bodega)."""
        self.ensure_one()
        self.check_access('read')
        if self.entrega_id:
            return {'type': 'ir.actions.act_window', 'res_model': 'dcasa.chofer.entrega', 'res_id': self.entrega_id.id,
                    'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}
        if self.order_id and self.order_id.has_access('read'):
            return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.order_id.id,
                    'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': self.picking_id.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}

    def action_mandar(self):
        """«Mandar al chofer» desde la tarjeta: lo mismo que el botón de la venta o de quien reparte (o, si la entrega
        espera
        porque se reprogramó, lo manda de nuevo)."""
        exigir_mandador(self.env)
        self.ensure_one()
        self.check_access('read')
        Entrega = self.env['dcasa.chofer.entrega']
        if self.entrega_id:
            resultado = self.entrega_id._mandar_entrega(self.env.user)
        else:
            resultado = Entrega._mandar_orden(self.order_id, self.env.user)
        return self._notificar(self.env._('Mandar al chofer'), resultado)

    def action_reprogramar(self):
        """«Reprogramar» desde la tarjeta: la ventana del día acordado con la clienta."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        if self.entrega_id:
            return self.entrega_id.action_reprogramar()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Reprogramar %s', self.pedido),
                'res_model': 'dcasa.chofer.reprogramar', 'view_mode': 'form', 'target': 'new',
                'context': {'default_picking_id': self.picking_id.id}}

    def action_recibido_en_bodega(self):
        """«Recibido en bodega» desde la tarjeta de un pedido devuelto."""
        exigir_recibidor(self.env)
        self.ensure_one()
        self.check_access('read')
        self.entrega_id.action_recibido_en_bodega()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    @api.model
    def _notificar(self, titulo, resultado):
        """La notificación de «Mandar al chofer» con los enlaces de WhatsApp (no envían nada solos) y recarga."""
        enlaces = [{'label': self.env._('Avisar a %s por WhatsApp', aviso['chofer']), 'url': aviso['enlace']}
                   for aviso in resultado.get('avisos') or []]
        # (La clienta arma el mensaje con «%s» por enlace: sin enlaces lo deja tal cual; con ellos, «%%» es un «%».)
        mensaje = resultado['mensaje']
        if enlaces:
            mensaje = mensaje.replace('%', '%%') + ''.join(' %s' for _ in enlaces)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': titulo, 'message': mensaje, 'links': enlaces, 'sticky': bool(enlaces),
                           'type': 'success', 'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}
