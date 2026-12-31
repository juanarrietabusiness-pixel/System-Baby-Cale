"""La casa en el mapa ANTES de pagar (pedido del dueño, 2026-12-30: «prefiero que el bot le mande el link de dirección
al cliente antes de que se cierre una venta, porque así cerramos esa brecha de inexactitud […] y así los choferes tienen
la dirección precisa»). Antes el enlace de pago salía primero y la ubicación se pedía después: quien ya pagó no
contesta, y la mitad de las ventas quedaba sin punto para el chofer.

* ``enlace_de_pago``, ``datos_de_transferencia`` y ``pagar_con_tarjeta``, con el resumen ya confirmado, devuelven
  ``falta_ubicacion`` (con el enlace del mapa en la frase) si el pedido lo lleva el motorizado y la clienta todavía no
  dio en este chat un punto confiable. Lo exige el servidor, no la memoria del modelo.
* **Sin su casa en el mapa el asistente no cobra** (el dueño, 2026-12-30: «sin eso no puede enviar link de pago»). Para
  no perder la venta, si dice que no puede (``sin_ubicacion=true``) o se le pidió ``MAX_VECES`` veces, la ayuda una
  persona del equipo; en cuanto haya punto, el asistente cobra. Tampoco salen antes los datos para transferencia, ni
  el enlace en el último aviso de una cotización por vencer.
* No se le pide a lo que va por la agencia (Ferguson) ni a lo que se retira en la tienda.
* Al marcar su casa, si el total no cambia, le sale de una vez con qué pagar (sin confirmar otra vez lo mismo); si
  cambia el envío, el total nuevo y la pregunta.
* El envío que se cobra es el de su casa: si la marca en otro lugar que el cotizado, se rehace y confirma el total
  nuevo; si ese lugar no tiene precio, no se le da con qué pagar y el precio lo pone una persona.
* Se apaga en Ajustes de Juan, «Pedir la ubicación antes de cobrar» (encendido de fábrica).
"""
import hashlib
import json
import logging

from odoo import api, fields, models
from odoo.addons.dcasa_conversaciones.models.herramientas_juan_envios import A_VENDEDORA
from odoo.addons.dcasa_envios.motor.texto import dinero

from ..motor import geo

_logger = logging.getLogger(__name__)

MAX_VECES = 3


class JuanAjustesAntesDePagar(models.Model):
    _inherit = 'dcasa.juan.ajustes'

    ubicacion_antes_de_pagar = fields.Boolean(
        'Pedir la ubicación antes de cobrar', default=True, tracking=True,
        help='Cuando la clienta confirma su pedido a domicilio, el asistente le manda primero el enlace para marcar su '
             'casa en el mapa; sin eso no le da con qué pagar. Si no puede marcarla, la pasa a una persona del '
             'equipo. No aplica a lo que va por la agencia ni a retiro en tienda.')


class SaleOrderAntesDePagar(models.Model):
    _inherit = 'sale.order'

    dcasa_ubic_pago_veces = fields.Integer('Veces que se le pidió la casa antes de cobrar', readonly=True, copy=False)
    dcasa_ubic_pago_mensaje = fields.Integer('Último mensaje al pedirle la casa', readonly=True, copy=False)
    dcasa_ubic_pago_huella = fields.Char('Pedido confirmado al pedirle la casa', readonly=True, copy=False)
    dcasa_ubic_pago_ayuda = fields.Boolean('El equipo la ayuda con su casa en el mapa', readonly=True, copy=False)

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
        return orden._dcasa_va_a_domicilio() and not orden._dcasa_envio_agencia_de()

    def _dcasa_ubic_punto_para_esta_venta(self, destino):
        """¿Esa dirección tiene un punto confiable puesto DESPUÉS de armar esta cotización? Entonces es para esta venta,
        aunque pague días después."""
        self.ensure_one()
        return bool(destino and destino._dcasa_ubic_confiable() and destino.dcasa_ubic_fecha
                    and destino.dcasa_ubic_fecha >= self.create_date.replace(microsecond=0))

    def _dcasa_falta_antes_de_cobrar(self, conv):
        """El último aviso de una cotización por vencer tampoco lleva el enlace de pago sin su casa en el mapa."""
        orden = self.sudo()
        if self.env['dcasa.juan.ajustes'].sudo().obtener().ubicacion_antes_de_pagar and conv \
                and orden._dcasa_ubic_la_lleva_el_motorizado():
            destino = conv.sudo()._dcasa_ubic_destino()
            if not self.env['brian.herramientas']._j_ubicacion_lista(conv.sudo(), destino, orden) \
                    or orden._dcasa_ubic_envio_de_otro_lugar():
                return True
        return super()._dcasa_falta_antes_de_cobrar(conv)

    def _dcasa_ubic_aviso_sin_precio(self, cotizado):
        """Lo que lee el equipo cuando la casa marcada no tiene precio y el envío es de otro lugar."""
        self.ensure_one()
        destino = (self.partner_shipping_id or self.partner_id).sudo()
        return self.env._(
            '🚚 La casa que marcó para su pedido %(n)s (%(casa)s) no tiene precio en la tabla y el envío de la '
            'cotización es a %(otro)s: el asistente no le da con qué pagar. Escriban en la cotización el precio del '
            'envío hasta su casa.', n=self.name, casa=destino._dcasa_ubic_donde() or self.env._('sin zona en la tabla'),
            otro=cotizado.name)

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
    def _j_ubicacion_lista(self, conv, destino, orden):
        return bool(destino and destino._dcasa_ubic_confiable() and (
            conv._dcasa_ubic_punto_de_este_chat(destino) or orden._dcasa_ubic_punto_para_esta_venta(destino)))

    @api.model
    def _j_transferencia_solo_con_pedido(self):
        return self.env['dcasa.juan.ajustes'].obtener().ubicacion_antes_de_pagar \
            or super()._j_transferencia_solo_con_pedido()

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
        falta = super()._j_falta_confirmar(conv, orden, herramienta) \
            or self._j_falta_ubicacion(conv, orden, herramienta)
        # Con su casa ya en el mapa: si ahí no enviamos, no se le da con qué pagar.
        vetado = '' if falta else orden.sudo()._dcasa_lugar_vetado()
        return dict(self._j_envio_no_enviamos(vetado), motivo='vetado') if vetado else falta

    @api.model
    def _j_falta_ubicacion(self, conv, orden, herramienta):
        """``None`` si ya se puede cobrar; si no, el enlace del mapa para mandárselo antes (y nada con qué pagar)."""
        orden, conv = orden.sudo(), conv.sudo()
        if not self.env['dcasa.juan.ajustes'].obtener().ubicacion_antes_de_pagar or not conv.partner_id \
                or not orden._dcasa_ubic_la_lleva_el_motorizado():
            return None
        destino = conv._dcasa_ubic_destino()
        if self._j_ubicacion_lista(conv, destino, orden):
            return self._j_envio_a_su_casa(conv, orden, destino, herramienta)
        contesto = conv.ultimo_cliente_msg_id > orden.dcasa_ubic_pago_mensaje
        if orden.dcasa_ubic_pago_veces and contesto and (
                self.env.context.get('juan_sin_ubicacion') or orden.dcasa_ubic_pago_veces >= MAX_VECES):
            if not orden.dcasa_ubic_pago_ayuda:
                orden.dcasa_ubic_pago_ayuda = True
                conv._aviso(self.env._('📍 Ya confirmó su pedido %s, pero no pudo marcar su casa en el mapa. Ayúdenle '
                                       'a poner el punto: sin eso el asistente no le da con qué pagar.', orden.name))
            return {
                'estado': 'ayuda_con_la_ubicacion', 'cotizacion': orden.name,
                'instruccion': 'No le des ningún enlace ni dato de pago: falta su casa en el mapa y una persona del '
                               'equipo la ayuda a ponerla. ' + A_VENDEDORA,
            }
        if not orden.dcasa_ubic_pago_veces or contesto:
            orden.write({'dcasa_ubic_pago_veces': orden.dcasa_ubic_pago_veces + 1,
                         'dcasa_ubic_pago_mensaje': conv.ultimo_cliente_msg_id,
                         'dcasa_ubic_pago_huella': orden._dcasa_ubic_huella_sin_lugar()})
        return self._j_pedir_la_casa(conv, orden, destino, herramienta)

    @api.model
    def _j_envio_a_su_casa(self, conv, orden, destino, herramienta):
        """Con su casa ya en el mapa: el pedido va ahí y el envío sale de ahí. ``None`` si se puede cobrar; si no, el
        resumen con el total nuevo para que lo confirme, o que el precio lo pone una persona."""
        orden._dcasa_ubic_entregar_en(destino)
        sin_precio = self._j_envio_por_confirmar(conv, orden)
        if sin_precio:
            return sin_precio
        antes = orden._dcasa_ubic_huella_sin_lugar()
        if not orden._dcasa_ubic_envio_a_su_casa():
            return None
        if antes == orden._dcasa_ubic_huella_sin_lugar():       # solo cambió el nombre del lugar: ya lo confirmó
            orden.dcasa_resumen_huella = orden._dcasa_huella_del_resumen()
            return None
        falta = super()._j_falta_confirmar(conv, orden, herramienta)
        if falta:
            falta['instruccion'] += (' El total cambió porque el envío ahora es hasta la casa que marcó. Si dice que '
                                     'se lo llevemos a otra dirección, llama a enlace_de_ubicacion y mándale su frase.')
        return falta

    @api.model
    def _j_envio_por_confirmar(self, conv, orden):
        """Su casa quedó en un lugar sin precio y el envío de la cotización es de otro: nada con qué pagar, el precio lo
        pone una persona. ``None`` si no es el caso."""
        orden = orden.sudo()
        cotizado = orden._dcasa_ubic_envio_de_otro_lugar()
        if not cotizado:
            return None
        texto = orden._dcasa_ubic_aviso_sin_precio(cotizado)
        if not self.env['dcasa.mensaje'].sudo().search_count(
                [('conversacion_id', '=', conv.id), ('tipo', '=', 'aviso'), ('texto', '=', texto)], limit=1):
            conv.sudo()._aviso(texto)
        return self._j_envio_lo_pone_una_persona(orden)

    @api.model
    def _j_envio_lo_pone_una_persona(self, orden):
        return {
            'estado': 'envio_por_confirmar', 'cotizacion': orden.name,
            'frase_para_el_cliente': '🚚 El costo del envío hasta su casa se lo confirma una persona del equipo en un '
                                     'momento.',
            'instruccion': 'No le des ningún enlace, dato de pago ni total: su casa quedó en un lugar sin precio de '
                           'envío y lo pone una persona. Mándale la frase. ' + A_VENDEDORA,
        }

    @api.model
    def _j_pedir_la_casa(self, conv, orden, destino, herramienta):
        despues = (f'Cuando la marque o la comparta, llama a {herramienta} y dale con qué pagar en ese mismo mensaje. '
                   f'Si dice que no puede o que no quiere, no insistas: llama a {herramienta} con sin_ubicacion=true '
                   'y la ayuda una persona. Sin su casa en el mapa nunca le des con qué pagar.')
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
        if len(orden) != 1 or not Herramientas._j_ubicacion_lista(conv, destino, orden):
            return None
        orden._dcasa_ubic_entregar_en(destino)
        orden._dcasa_apartar_cotizacion()   # el envío puede cambiar el total: que no se cruce con su pago
        if orden._dcasa_envio_por_ubicacion() and not orden._dcasa_ubic_no_recalcular():
            orden._dcasa_ubic_envio_al_punto()
        if Herramientas._j_envio_por_confirmar(conv, orden):
            conv._pasar_a_vendedora(orden._dcasa_ubic_aviso_sin_precio(orden._dcasa_ubic_envio_de_otro_lugar()))
            return None                     # el mensaje de siempre ya dice que el costo se lo confirmamos
        if orden._dcasa_lugar_vetado():
            return None                     # el mensaje de siempre ya dice que ahí no enviamos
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
