"""La casa en el mapa ANTES de pagar (pedido del dueño, 2026-12-30: «prefiero que el bot le mande el link de dirección
al cliente antes de que se cierre una venta, porque así cerramos esa brecha de inexactitud […] y así los choferes tienen
la dirección precisa»). Antes el enlace de pago salía primero y la ubicación se pedía después: quien ya pagó no
contesta, y la mitad de las ventas quedaba sin punto para el chofer.

* ``enlace_de_pago``, ``datos_de_transferencia`` y ``pagar_con_tarjeta``, con el resumen ya confirmado, devuelven
  ``falta_ubicacion`` (con el enlace del mapa en la frase) si el pedido lo lleva el motorizado y la clienta todavía no
  dio en este chat un punto confiable. Lo exige el servidor, no la memoria del modelo.
* **Nunca se pierde una venta por esto**: se le pide como mucho ``MAX_VECES`` veces, y si dice que no puede o no quiere
  (``sin_ubicacion=true``) se le cobra igual; al equipo le queda el aviso de pedírsela antes de despachar.
* No se le pide a lo que va por la agencia (Ferguson) ni a lo que se retira en la tienda.
* Al marcar su casa, si el total no cambia, le sale de una vez con qué pagar (sin confirmar otra vez lo mismo); si
  cambia el envío, el total nuevo y la pregunta.
* Se apaga en Ajustes de Juan, «Pedir la ubicación antes de cobrar» (encendido de fábrica).
"""
import hashlib
import json
import logging

from odoo import api, fields, models
from odoo.addons.dcasa_envios.motor.texto import dinero

from ..motor import geo

_logger = logging.getLogger(__name__)

MAX_VECES = 2


class JuanAjustesAntesDePagar(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    ubicacion_antes_de_pagar = fields.Boolean(
        'Pedir la ubicación antes de cobrar', default=True, tracking=True,
        help='Cuando la clienta confirma su pedido a domicilio, el asistente le manda primero el enlace para marcar su '
             'casa en el mapa y después el enlace de pago. Si no puede o no quiere marcarla, le cobra igual y le avisa '
             'al equipo. No aplica a lo que va por la agencia ni a retiro en tienda.')


class SaleOrderAntesDePagar(models.Model):
    _inherit = 'sale.order'

    dcasa_ubic_pago_veces = fields.Integer('Veces que se le pidió la casa antes de cobrar', readonly=True, copy=False)
    dcasa_ubic_pago_mensaje = fields.Integer('Último mensaje al pedirle la casa', readonly=True, copy=False)
    dcasa_ubic_pago_huella = fields.Char('Pedido confirmado al pedirle la casa', readonly=True, copy=False)
    dcasa_ubic_pago_sin = fields.Boolean('Se le cobra sin la casa en el mapa', readonly=True, copy=False)

    def _dcasa_ubic_huella_sin_lugar(self):
        """Lo que confirmó la clienta sin el nombre del lugar del envío: productos, cantidades, montos y total. Marcar
        la casa puede cambiar «Envío a Costa del Este» por el PH de al lado al mismo precio: eso no se confirma otra
        vez."""
        self.ensure_one()
        orden = self.sudo()
        lineas = sorted([0 if linea._dcasa_es_envio() else linea.product_id.id, linea.combo_item_id.id or 0,
                         round(linea.product_uom_qty, 3), round(linea.price_total, 2)]
                        for linea in orden.order_line if not linea.display_type)
        return hashlib.sha256(json.dumps([lineas, round(orden.amount_total, 2)]).encode()).hexdigest()[:32]

    def _dcasa_ubic_la_lleva_el_motorizado(self):
        """¿El motorizado la lleva hasta la casa? No si va por la agencia ni si se retira."""
        self.ensure_one()
        orden = self.sudo()
        return orden._dcasa_va_a_domicilio() and not any(orden.order_line.mapped('dcasa_envio_agencia'))

    def _dcasa_ubic_entregar_en(self, destino):
        """La entrega de esta cotización va a la casa que marcó (la de su mamá, un regalo), no siempre a la suya."""
        self.ensure_one()
        orden, destino = self.sudo(), destino.sudo()
        if orden.partner_shipping_id != destino and destino.commercial_partner_id == \
                orden.partner_id.commercial_partner_id and orden.state in ('draft', 'sent') and not orden.locked:
            orden.partner_shipping_id = destino


class BrianHerramientasAntesDePagar(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _j_ubicacion_lista(self, conv, destino):
        return bool(destino and destino._dcasa_ubic_confiable() and conv._dcasa_ubic_punto_de_este_chat(destino))

    @api.model
    def _j_mismo_pedido_con_su_casa(self, conv, orden):
        """Ya había confirmado este pedido y, al marcar su casa, solo cambió el nombre del lugar (el mismo total): su
        confirmación sigue valiendo."""
        orden = orden.sudo()
        if orden.dcasa_ubic_pago_huella and not self._j_resumen_confirmado(conv, orden) \
                and orden.dcasa_ubic_pago_huella == orden._dcasa_ubic_huella_sin_lugar():
            orden.dcasa_resumen_huella = orden._dcasa_huella_del_resumen()

    @api.model
    def _j_falta_confirmar(self, conv, orden, herramienta):
        self._j_mismo_pedido_con_su_casa(conv, orden)
        falta = super()._j_falta_confirmar(conv, orden, herramienta)
        return falta or self._j_falta_ubicacion(conv, orden, herramienta)

    @api.model
    def _j_falta_ubicacion(self, conv, orden, herramienta):
        """``None`` si ya se puede cobrar; si no, el enlace del mapa para mandárselo antes (y nada con qué pagar)."""
        orden, conv = orden.sudo(), conv.sudo()
        if not self.env['dcasa.juan.ajustes'].obtener().ubicacion_antes_de_pagar or not conv.partner_id \
                or orden.dcasa_ubic_pago_sin or not orden._dcasa_ubic_la_lleva_el_motorizado():
            return None
        destino = conv._dcasa_ubic_destino()
        if self._j_ubicacion_lista(conv, destino):
            orden._dcasa_ubic_entregar_en(destino)
            return None
        contesto = conv.ultimo_cliente_msg_id > orden.dcasa_ubic_pago_mensaje
        if orden.dcasa_ubic_pago_veces and contesto and (
                self.env.context.get('juan_sin_ubicacion') or orden.dcasa_ubic_pago_veces >= MAX_VECES):
            orden.dcasa_ubic_pago_sin = True
            conv._aviso(self.env._('📍 Se le pidió marcar su casa en el mapa y no la marcó: el asistente le cobra '
                                   '%s igual. Pídanle la ubicación antes de despachar.', orden.name))
            return None
        if not orden.dcasa_ubic_pago_veces or contesto:
            orden.write({'dcasa_ubic_pago_veces': orden.dcasa_ubic_pago_veces + 1,
                         'dcasa_ubic_pago_mensaje': conv.ultimo_cliente_msg_id,
                         'dcasa_ubic_pago_huella': orden._dcasa_ubic_huella_sin_lugar()})
        return self._j_pedir_la_casa(conv, orden, destino, herramienta)

    @api.model
    def _j_pedir_la_casa(self, conv, orden, destino, herramienta):
        despues = (f'Cuando la marque o la comparta, llama a {herramienta} y dale con qué pagar en ese mismo mensaje. '
                   f'Si dice que no puede o que no quiere, no insistas: llama a {herramienta} con sin_ubicacion=true.')
        if destino._dcasa_ubic_confiable():
            donde = destino._dcasa_ubic_donde() or self.env._('la ubicación que nos dio la vez pasada')
            return {
                'estado': 'confirmar_ubicacion', 'cotizacion': orden.name, 'ubicacion_guardada': donde,
                'frase_para_el_cliente': f'📍 ¿Se lo llevamos a {donde}, como la vez pasada?',
                'instruccion': 'Antes de cobrarle, confirma a dónde se lo llevamos: mándale la frase y todavía ningún '
                               'enlace ni dato de pago. Si dice que sí, llama a cotizar_envio sin lugar con '
                               f'confirmada=true y enseguida a {herramienta}. Si dice que no, llama a '
                               'enlace_de_ubicacion y mándale su frase. ' + despues,
            }
        mapa = self._juan_enlace_de_ubicacion(para_otra_casa=destino != conv.partner_id)
        pasos = mapa['frase_para_el_cliente'].split('\n', 1)[1]
        datos = {
            'estado': 'falta_ubicacion', 'cotizacion': orden.name,
            'frase_para_el_cliente': '📍 Antes del pago, marque su casa para llevárselo exacto:\n' + pasos,
            'instruccion': 'Ya confirmó su pedido; antes de cobrarle falta su casa en el mapa, para el motorizado. '
                           'Mándale la frase tal cual (no cambies el enlace ni los pasos) y todavía ningún enlace ni '
                           'dato de pago. También sirve que comparta su ubicación con el clip o pegue un enlace de '
                           'Google Maps. ' + despues,
        }
        return datos


class UbicacionEnlaceAntesDePagar(models.Model):
    _inherit = 'dcasa.ubicacion.enlace'

    def _texto_para_la_clienta(self, zona):
        """Si solo faltaba su casa para cobrarle, el mensaje que recibe al marcarla ya trae con qué pagar."""
        try:
            with self.env.cr.savepoint():
                texto = self._texto_con_el_pago(zona)
        except Exception:   # noqa: BLE001 — el punto ya quedó: sale el mensaje de siempre y Juan le cobra al contestar
            _logger.exception('Ubicación: no se pudo preparar el cobro tras marcar el punto (enlace %s)', self.id)
            texto = None
        return texto or super()._texto_para_la_clienta(zona)

    def _texto_con_el_pago(self, zona):
        self.ensure_one()
        conv = self.conversacion_id.sudo()
        if not conv or self.orden_id:
            return None
        Herramientas = self.env['brian.herramientas'].sudo().with_context(juan_conversacion_id=conv.id)
        orden = Herramientas._j_abiertas_por_cobrar(conv).filtered('dcasa_ubic_pago_veces')
        destino = self.partner_id.sudo()
        if len(orden) != 1 or not Herramientas._j_ubicacion_lista(conv, destino):
            return None
        orden._dcasa_ubic_entregar_en(destino)
        orden._dcasa_apartar_cotizacion()   # el envío puede cambiar el total: que no se cruce con su pago
        if orden._dcasa_envio_por_ubicacion() and not orden._dcasa_ubic_no_recalcular():
            orden._dcasa_ubic_envio_al_punto()
        donde, casa = geo.donde(zona), geo.texto_corto(destino.dcasa_referencia, 80)
        recibido = (self.env._('✅ ¡Listo! Ya tenemos su casa: %s.', donde) if donde
                    else self.env._('✅ ¡Listo! Ya tenemos su casa.'))
        if casa:
            recibido += ' ' + self.env._('🏠 %s.', casa.rstrip('.'))
        Herramientas._j_mismo_pedido_con_su_casa(conv, orden)
        if not Herramientas._j_resumen_confirmado(conv, orden):
            Herramientas._j_resumen_dado(conv, orden)
            return recibido + '\n' + self.env._(
                '🚚 El envío hasta ahí es %(envio)s y el total de su pedido queda en %(total)s. ¿Está bien para '
                'pasarle el pago?', envio=dinero(orden._dcasa_ubic_monto_envio()), total=dinero(orden.amount_total))
        if not Herramientas._j_hay_como_cobrar():
            return None
        cobro = Herramientas._j_dar_cobro(conv, orden, Herramientas._j_cobro(conv, orden))
        return recibido + '\n' + cobro['frase_para_el_cliente'] if cobro.get('estado') == 'listo' else None
