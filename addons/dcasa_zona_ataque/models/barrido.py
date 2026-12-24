"""Quién entra a la Zona de Ataque y quién sale sola (cada media hora y al tocar «Revisar ahora»)."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_conversaciones.models.conversacion import DIAS_ESPERA_A_UNA_PERSONA
from odoo.addons.dcasa_conversaciones.models.crm_reglas import CALIENTE, TIBIO
from odoo.tools import SQL

from . import reglas as R

CANDADO = 'dcasa.za.barrido'
MAX_POR_PASADA = 300
HORAS_ESPERANDO = 2
ABIERTAS = ('draft', 'sent')


class ZonaBarrido(models.Model):
    _inherit = 'dcasa.za.caso'

    @api.model
    def _cron_barrer(self):
        self._barrer()

    @api.private
    @api.model
    def _barrer(self):
        """Pone la lista al día. ``{'entraron', 'salieron'}``, o ``None`` si otra pasada está corriendo."""
        self.env.cr.execute(SQL('SELECT pg_try_advisory_xact_lock(hashtext(%s))', CANDADO))
        if not self.env.cr.fetchone()[0]:
            return None
        salieron = self._sacar()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        return {'entraron': self._meter(ajustes) if ajustes.za_activa else 0, 'salieron': salieron}

    # ------------------------------------------------------------------ quién sale

    @api.private
    @api.model
    def _sacar(self):
        salieron = 0
        for caso in self.sudo().search([('estado', 'in', R.VIVOS)]):
            venta = self._venta_desde(caso.partner_id, caso.desde)
            if venta:
                caso._compro(venta)
            else:
                motivo = caso._ya_no_hace_falta()
                if not motivo:
                    continue
                caso._cerrar(R.CERRADO, 'cerro', motivo)
            salieron += 1
        return salieron

    @api.private
    @api.model
    def _venta_desde(self, partner, desde):
        """La primera venta confirmada de la clienta desde ``desde`` (la fecha en que se confirmó)."""
        cliente = partner.sudo().commercial_partner_id
        return self.env['sale.order'].sudo().search([
            ('partner_id', 'child_of', cliente.id), ('state', '=', 'sale'), ('date_order', '>=', desde)],
            order='date_order, id', limit=1)

    @api.private
    def _ya_no_hace_falta(self):
        """Por qué este caso ya no va en la lista, o ``''``. Lo que una persona ya trabajó no se saca solo porque se
        venció la cotización: lo decide ella."""
        self.ensure_one()
        conv = self.conversacion_id
        if self.partner_id.dcasa_no_contactar or conv.partner_id.dcasa_no_contactar:
            return self.env._('Pidió que no le escribamos.')
        if conv and conv._equipo_cerro_el_pedido(self.desde):
            return self.env._('El equipo le escribió que su pedido ya salió o ya se entregó.')
        if self.estado == R.VOLVER or self.contactos:
            return ''
        if self.motivo in (R.COTIZACION, R.CARRITO):
            if self.orden_id.state not in ABIERTAS:
                return self.env._('La cotización ya no está abierta.')
        elif self.motivo == R.INTERES:
            if not self.lead_id.active or self.lead_id.won_status != 'pending':
                return self.env._('La oportunidad se cerró.')
        elif not conv or conv.ultimo_mensaje_autor != 'cliente' and not conv.traspaso_sin_atender_desde:
            return self.env._('Ya le contestaron.')
        return ''

    # ------------------------------------------------------------------ quién entra

    @api.private
    @api.model
    def _meter(self, ajustes):
        ahora = fields.Datetime.now()
        ctx = {
            'ahora': ahora, 'hasta': ahora - timedelta(hours=ajustes.za_horas),
            'atras': ahora - timedelta(days=ajustes.za_dias_atras),
            'equipo': set(self.env['res.partner'].sudo()._dcasa_contactos_del_equipo().ids),
            'vistas': set(self.sudo().search([('estado', 'in', R.VIVOS)]).partner_id.ids),
        }
        entraron = 0
        # El orden importa: una clienta entra una vez, por lo más urgente.
        for buscar in (self._esperan, self._sin_pagar, self._interesadas):
            for valores in buscar(ctx):
                self._entrar(valores)
                entraron += 1
        return entraron

    @api.private
    @api.model
    def _entrar(self, valores):
        conv = valores.get('conversacion_id') and self.env['dcasa.conversacion'].sudo().browse(
            valores['conversacion_id'])
        lleva = conv.asignada_a if conv else self.env['res.users']
        if lleva and lleva.active and not lleva.share and lleva.has_group('sales_team.group_sale_salesman'):
            valores = {**valores, 'persona_id': lleva.id}
        caso = self.sudo().create(valores)
        caso._anotar('entro', dict(R.MOTIVOS)[caso.motivo])
        return caso

    @api.private
    @api.model
    def _candidata(self, ctx, partner, desde, conv=None, sin_compras_desde=None):
        """La ficha con la que entra, o ``None``: del equipo, no quiere que le escriban, ya está en la lista, ya compró
        o mandó el pago, o alguien ya cerró su caso y no ha pasado nada nuevo."""
        cliente = partner.sudo()._dcasa_titular() if partner else partner   # también si compró en la web sin cuenta
        if not cliente or cliente.id in ctx['vistas'] or {partner.id, cliente.id} & ctx['equipo']:
            return None
        if cliente.dcasa_no_contactar or partner.dcasa_no_contactar:
            return None
        if not partner.active:
            return None   # archivada, o el visitante anónimo de la página
        anterior = self.sudo().search([('partner_id', '=', cliente.id), ('cerrado_el', '!=', False)],
                                      order='cerrado_el desc', limit=1)
        if anterior and desde <= anterior.cerrado_el:
            return None
        if self._venta_desde(cliente, sin_compras_desde or desde):
            return None
        if conv and (conv._equipo_cerro_el_pedido(desde) or self._pago_en_camino(conv)):
            return None
        ctx['vistas'].add(cliente.id)
        return cliente

    @api.private
    @api.model
    def _pago_en_camino(self, conv):
        """Mandó un comprobante y espera en «Pagos por validar»: no se le insiste."""
        return bool(self.env['dcasa.pago.validacion'].sudo().search_count(
            [('conversacion_id', '=', conv.id), ('estado', '=', 'pendiente')], limit=1))

    @api.private
    @api.model
    def _le_toca_al_asistente(self, conv):
        """¿El asistente tiene pendiente escribirle (seguimiento, recordatorio de pago o el día que ella dijo)?
        Entonces se le deja."""
        return bool(conv and (conv.seguimiento_proximo or conv.seguimiento_pedido_en or conv.escribirle_el
                              or conv.recordatorio_pago_en))

    @api.private
    @api.model
    def _chat_de(self, cliente):
        return self.env['dcasa.conversacion'].sudo().search(
            [('partner_id', 'child_of', cliente.id)], order='ultima_actividad desc, id desc', limit=1)

    @api.private
    @api.model
    def _esperan(self, ctx):
        hasta, atras = ctx['ahora'] - timedelta(hours=HORAS_ESPERANDO), \
            ctx['ahora'] - timedelta(days=DIAS_ESPERA_A_UNA_PERSONA)
        for conv in self.env['dcasa.conversacion'].sudo().search([
                '|', '&', '&', '&', ('estado', '=', 'humano'), ('ultimo_mensaje_autor', '=', 'cliente'),
                ('ultimo_mensaje_cliente', '<=', hasta), ('ultimo_mensaje_cliente', '>=', atras),
                '&', '&', ('estado', '!=', 'cerrada'), ('traspaso_sin_atender_desde', '<=', hasta),
                ('traspaso_sin_atender_desde', '>=', atras)], order='ultimo_mensaje_cliente desc',
                limit=MAX_POR_PASADA):
            desde = conv.traspaso_sin_atender_desde or conv.ultimo_mensaje_cliente
            cliente = self._candidata(ctx, conv.partner_id, desde, conv)
            if cliente:
                yield {'partner_id': cliente.id, 'conversacion_id': conv.id, 'lead_id': conv.oportunidad_id.id,
                       'orden_id': self._ultima_cotizacion(cliente).id, 'motivo': R.ESPERA, 'desde': desde}

    @api.private
    @api.model
    def _ultima_cotizacion(self, cliente):
        return self.env['sale.order'].sudo().search([
            ('partner_id', 'child_of', cliente.id), ('state', 'in', ABIERTAS), ('locked', '=', False),
            ('amount_total', '>', 0)], order='date_order desc, id desc', limit=1)

    @api.private
    @api.model
    def _sin_pagar(self, ctx):
        """Cotizaciones y carritos con algo adentro que nadie movió. No entra la que tiene un pago en marcha ni la que
        ya tiene acordado qué día se paga (ese día le escribe el asistente)."""
        hoy = R.local(ctx['ahora']).date()
        for orden in self.env['sale.order'].sudo().search([
                ('state', 'in', ABIERTAS), ('locked', '=', False), ('amount_total', '>', 0),
                ('date_order', '<=', ctx['hasta']), ('date_order', '>=', ctx['atras']),
                ('transaction_ids', 'not any', [('state', 'in', ('pending', 'authorized', 'done'))])],
                order='date_order desc, id desc', limit=MAX_POR_PASADA):
            if orden.dcasa_fecha_pago_acordada and orden.dcasa_fecha_pago_acordada >= hoy:
                continue
            conv = self._chat_de(orden.partner_id._dcasa_titular())
            if self._le_toca_al_asistente(conv) or conv and conv.ultima_actividad and \
                    conv.ultima_actividad > ctx['hasta']:
                continue   # siguen conversando
            cliente = self._candidata(ctx, orden.partner_id, orden.date_order, conv)
            if cliente:
                carrito = orden.website_id and orden.state == 'draft'
                yield {'partner_id': cliente.id, 'conversacion_id': conv.id, 'orden_id': orden.id,
                       'lead_id': (orden.opportunity_id or conv.oportunidad_id).id,
                       'motivo': R.CARRITO if carrito else R.COTIZACION, 'desde': orden.date_order}

    @api.private
    @api.model
    def _interesadas(self, ctx):
        """Mostró interés de verdad (tibia o caliente), nadie sigue conversando y no ha comprado en estos días."""
        for conv in self.env['dcasa.conversacion'].sudo().search([
                ('oportunidad_id.active', '=', True), ('oportunidad_id.won_status', '=', 'pending'),
                ('oportunidad_id.dcasa_temperatura', 'in', (TIBIO, CALIENTE)),
                ('ultimo_mensaje_cliente', '!=', False), ('seguimiento_proximo', '=', False),
                ('seguimiento_pedido_en', '=', False), ('escribirle_el', '=', False),
                ('recordatorio_pago_en', '=', False),
                ('ultima_actividad', '<=', ctx['hasta']), ('ultima_actividad', '>=', ctx['atras'])],
                order='ultima_actividad desc', limit=MAX_POR_PASADA):
            cliente = self._candidata(ctx, conv.partner_id, conv.ultimo_mensaje_cliente, conv,
                                      sin_compras_desde=ctx['atras'])
            if cliente:
                yield {'partner_id': cliente.id, 'conversacion_id': conv.id, 'lead_id': conv.oportunidad_id.id,
                       'orden_id': self._ultima_cotizacion(cliente).id, 'motivo': R.INTERES,
                       'desde': conv.ultimo_mensaje_cliente}
