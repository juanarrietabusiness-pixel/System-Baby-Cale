"""Una cotización por pedido y nada se cobra sin que la clienta lo confirme (decisión del dueño, 2026-12-24).

Pasó con S00065 y S00066 (la misma compra, cambió de talla S a RN) y con S00170 y S00171: dos cotizaciones de un solo
pedido y comprobantes que no cuadraban. Las reglas que comparten las herramientas del asistente:

* **Confirmar antes de cobrar.** El resumen (producto, talla, envío y total) va primero; el enlace de pago, los datos
  para transferir o el de tarjeta salen solo si la clienta contestó DESPUÉS de ver ese mismo resumen. Se guarda la
  huella del resumen y el último mensaje de la clienta de ese momento: si cambia un producto, el envío o el total, la
  huella cambia y hay que confirmar otra vez. Lo exige el servidor, no la memoria del modelo.
* **Pagada, no se toca.** Con un pago en línea en marcha o hecho, una factura o un comprobante por validar
  (``_dcasa_cobro_en_marcha``), el asistente no la cambia, no la vuelve a cobrar ni arma otra en silencio: un cambio
  lo resuelve una persona; una compra aparte se cotiza con ``compra_aparte=true``. Una foto o un archivo, solo, ya no
  cuenta como pago: la cotización se sigue corrigiendo.
* **Corregir y cobrar no se cruzan.** Quien corrige y quien cobra apartan la cotización (``_dcasa_apartar_cotizacion``):
  el segundo repite su petición y ve lo que hizo el primero (2026-12-26).
* **Un premio no cambia lo que ya se está pagando.** «Cobrar premio» (``dcasa_socios``) mira lo mismo antes de rebajar
  el total, y el premio que ya está puesto no vence, no se quita ni se cancela hasta que ese pago termine (2026-12-27).
* **La de una persona es de esa persona.** Si el equipo ya le armó una cotización en esa conversación, el asistente no
  arma otra al lado.
"""
import hashlib
import json
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import UserError

from .herramientas_juan_envios import A_VENDEDORA
from .herramientas_juan_pago import INSTRUCCION_PAGO, NUNCA_CONFIRMES, OTRAS_FORMAS
from .sale_origen import PAGOS_EN_CURSO, hoy_en_panama

# Hasta cuándo una compra confirmada y sin entregar es «la de ahora» (un cambio es de esa compra, no de otra).
COMPRA_RECIENTE = timedelta(days=7)
PREGUNTA_PARA_CONFIRMAR = '¿Me confirma que todo está correcto (producto, talla, envío y total) para darle el pago?'
PIDE_LA_CONFIRMACION = (' Al final del mismo mensaje pregúntale si todo está correcto («pregunta_para_confirmar»). '
                        'Todavía no des ningún enlace ni datos de pago: cuando diga que sí, llama a enlace_de_pago.')
# La clienta ya dijo que compra y el pedido está entero: el total y con qué pagar van juntos (decisión del dueño,
# 2027-01-01).
COBRA_DE_UNA_VEZ = (' La clienta ya dijo que quiere comprar y el pedido está completo: no le pidas otra confirmación. '
                    'Llama ahora mismo a enlace_de_pago y, en este mismo mensaje, mándale el resumen con el total y lo '
                    'que devuelva para pagar.')


class SaleOrderCobroDelPedido(models.Model):
    _inherit = 'sale.order'

    dcasa_resumen_huella = fields.Char(
        'Resumen que vio la clienta', copy=False, readonly=True,
        help='La huella de los productos, el envío y el total que el asistente le mostró a la clienta para confirmar.')
    dcasa_resumen_mensaje = fields.Integer(
        'Último mensaje de la clienta al ver el resumen', copy=False, readonly=True,
        help='Solo se le da cómo pagar si escribió después de ver ese resumen.')

    @api.private
    def _dcasa_huella_del_resumen(self):
        """Cambia si cambia lo que la clienta confirmó: un producto, una cantidad, un monto o a dónde va el envío."""
        self.ensure_one()
        orden = self.sudo()
        lineas = sorted(
            [linea.product_id.id, linea.combo_item_id.id or 0, round(linea.product_uom_qty, 3),
             round(linea.price_total, 2), linea.name or '' if linea._dcasa_es_envio() else '']
            for linea in orden.order_line if not linea.display_type)
        return hashlib.sha256(json.dumps([lineas, round(orden.amount_total, 2)]).encode()).hexdigest()[:32]

    @api.private
    def _dcasa_apartar_cotizacion(self):
        """Que corregir la cotización y cobrarla no pasen a la vez sin verse. Lo llaman los dos lados: el asistente
        antes de cambiarla, y el pago en línea y el comprobante al nacer. «Toca» la fila (un ``UPDATE`` que no cambia
        nada): el segundo espera al primero y PostgreSQL le contesta «no pude serializar»; Odoo repite su petición
        entera con una foto nueva, que ya ve lo que hizo el otro. Un ``SELECT … FOR UPDATE`` no sirve: Odoo corre en
        REPEATABLE READ y quien esperó seguiría mirando la foto vieja."""
        abiertas = self.sudo().filtered(lambda orden: orden.state in ('draft', 'sent'))
        if abiertas:
            self.env.cr.execute('UPDATE sale_order SET write_date = write_date WHERE id IN %s', [tuple(abiertas.ids)])

    @staticmethod
    def _dcasa_cobro_abriendose(tx):
        """Yappy: la orden ya está guardada y se está llamando a Yappy; la transacción sigue en borrador hasta que
        contesta (``dcasa_pago_yappy``). El botón se abre con el total de ese momento."""
        return tx.state == 'draft' and 'dcasa_yappy_orden' in tx._fields and bool(tx.dcasa_yappy_orden)

    @api.private
    def _dcasa_cobro_en_marcha(self):
        """``'pagada'``, ``'en_proceso'`` (un pago en línea abierto), ``'comprobante'`` (uno por validar) o ``''``."""
        self.ensure_one()
        orden = self.sudo()
        estados = set(orden.transaction_ids.mapped('state')) & set(PAGOS_EN_CURSO)
        if estados & {'authorized', 'done'} or orden.order_line.invoice_lines.move_id.filtered(
                lambda factura: factura.state != 'cancel'):
            return 'pagada'
        if estados or orden.transaction_ids.filtered(self._dcasa_cobro_abriendose):
            return 'en_proceso'
        if orden.dcasa_validacion_pago_ids.filtered(lambda validacion: validacion.estado == 'pendiente'):
            return 'comprobante'
        return ''

    @api.private
    def _dcasa_exigir_premio_libre(self):
        """Con un pago abierto o hecho, o un comprobante por validar, un premio no se pone ni se quita: la clienta
        habría pagado otro monto."""
        self._dcasa_apartar_cotizacion()
        for orden in self:
            marcha = orden._dcasa_cobro_en_marcha()
            if marcha:
                razon = {
                    'pagada': self.env._('ya está pagada o facturada'),
                    'en_proceso': self.env._('tiene un pago en línea abierto que todavía no termina'),
                    'comprobante': self.env._('tiene un comprobante de pago por validar'),
                }[marcha]
                raise UserError(self.env._(
                    'La venta %(venta)s %(razon)s: mover un premio ahora le cambiaría el total. Los puntos y el código '
                    'siguen como estaban.', venta=orden.name, razon=razon))

    def _dcasa_usar_puntos_web(self, premio=None, puntos=None):
        # Antes de pedir el canje: después, los puntos ya estarían reservados aunque el premio no entre al carrito.
        self._dcasa_exigir_premio_libre()
        return super()._dcasa_usar_puntos_web(premio=premio, puntos=puntos)

    def _dcasa_limpiar_premios_web(self):
        """Mirar el carrito no le cambia el total a lo que se está pagando."""
        self.ensure_one()
        if self._dcasa_lineas_premio() and self._dcasa_cobro_en_marcha():
            return None
        return super()._dcasa_limpiar_premios_web()


class SaleOrderLineCobroDelPedido(models.Model):
    _inherit = 'sale.order.line'

    def unlink(self):
        """En el mostrador, quitar a mano la línea del premio no pasa por el canje (lo vio D'CASA). Solo frena
        un premio vigente: el que ya venció hay que poder quitarlo, o la venta pagada no se confirmaría nunca."""
        self.filtered(lambda linea: linea.dcasa_canje_id.sudo().estado == 'solicitado'
                      ).order_id._dcasa_exigir_premio_libre()
        return super().unlink()


class PaymentTransactionCobroDelPedido(models.Model):
    _inherit = 'payment.transaction'

    @api.model_create_multi
    def create(self, vals_list):
        """El pago en línea de una cotización del asistente la aparta (``_dcasa_apartar_cotizacion``). Los pedidos de la
        tienda no: nadie los corrige por el chat. Las que llevan un premio, sí, sean de quien sean: el código puede
        vencer en ese mismo momento. Y con un premio ya vencido no se abre un cobro: la venta no se podría confirmar
        después de pagada."""
        transacciones = super().create(vals_list)
        asistente = self.env.ref('dcasa_conversaciones.user_juan', raise_if_not_found=False)
        ordenes = transacciones.sudo().sale_order_ids
        con_premio = ordenes.filtered(lambda orden: orden.state in ('draft', 'sent') and orden._dcasa_lineas_premio())
        (con_premio | ordenes.filtered(
            lambda orden: asistente and orden.create_uid.id == asistente.id))._dcasa_apartar_cotizacion()
        for orden in transacciones.sudo().filtered(lambda tx: tx.state == 'draft').sale_order_ids & con_premio:
            caduco = orden._dcasa_lineas_premio().dcasa_canje_id.filtered(lambda canje: canje.estado != 'solicitado')
            if caduco:
                raise UserError(self.env._(
                    'El premio %(codigo)s ya no vale (venció o se canceló) y el total va a cambiar. Vuelve a abrir el '
                    'carrito, o escríbenos para corregir la cotización, antes de pagar.', codigo=caduco[0].codigo))
        return transacciones


class DcasaCanjeCobroDelPedido(models.Model):
    _inherit = 'dcasa.canje'

    def _aplicar_en_venta(self, order):
        """Pasa por aquí el mostrador («Cobrar premio») y el carrito de la web."""
        order._dcasa_exigir_premio_libre()
        return super()._aplicar_en_venta(order)

    def _dcasa_ventas_abiertas(self):
        """Las ventas sin confirmar que llevan puesto alguno de estos premios."""
        return self.env['sale.order.line'].sudo().search([
            ('dcasa_canje_id', 'in', self.ids), ('order_id.state', 'in', ('draft', 'sent'))]).order_id

    def _cerrar(self, estado, motivo, autor, desde=('solicitado',)):
        """Un código no vence mientras se paga la venta que lo lleva: al confirmarla se entrega; si el pago se cae,
        vence en la pasada siguiente. Cancelarlo a mano (la tienda o el socio) se rechaza. Al cancelar el pedido
        entero también se cierran los entregados, y eso no se frena."""
        if desde == ('solicitado',):
            abiertos = self.filtered(lambda canje: canje.sudo().estado == 'solicitado')
            ventas = abiertos._dcasa_ventas_abiertas()
            if estado == 'vencido':
                ventas._dcasa_apartar_cotizacion()
                self -= ventas.filtered(lambda orden: orden._dcasa_cobro_en_marcha()).order_line.dcasa_canje_id
            else:
                ventas._dcasa_exigir_premio_libre()
        return super()._cerrar(estado, motivo, autor, desde=desde)


class BrianHerramientasCobroDelPedido(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Confirmar antes de cobrar
    # ------------------------------------------------------------------

    @api.model
    def _j_resumen_confirmado(self, conv, orden):
        """¿La clienta escribió después de ver ESTE resumen (los mismos productos, envío y total)?"""
        orden = orden.sudo()
        return bool(orden.dcasa_resumen_huella and orden.dcasa_resumen_huella == orden._dcasa_huella_del_resumen()
                    and conv.sudo().ultimo_cliente_msg_id > orden.dcasa_resumen_mensaje)

    @api.model
    def _j_resumen_dado(self, conv, orden):
        """Anota que se le mostró este resumen. El mismo resumen otra vez no pide confirmar de nuevo."""
        orden = orden.sudo()
        huella = orden._dcasa_huella_del_resumen()
        if orden.dcasa_resumen_huella != huella:
            orden.write({'dcasa_resumen_huella': huella,
                         'dcasa_resumen_mensaje': conv.sudo().ultimo_cliente_msg_id})

    @api.model
    def _j_pedir_confirmacion(self, conv, orden, respuesta):
        """En la respuesta con el resumen y el envío ya sumado: que le pregunte si está bien antes de cobrar."""
        self._j_resumen_dado(conv, orden)
        if not orden.sudo()._dcasa_envio_lineas():
            return
        if self._j_resumen_confirmado(conv, orden):
            respuesta['instruccion'] += ' Ya confirmó este mismo pedido: si quiere pagar, llama a enlace_de_pago.'
            return
        if self._j_quiere_comprar():
            respuesta['instruccion'] += COBRA_DE_UNA_VEZ
            return
        respuesta['pregunta_para_confirmar'] = PREGUNTA_PARA_CONFIRMAR
        respuesta['instruccion'] += PIDE_LA_CONFIRMACION

    @api.model
    def _j_quiere_comprar(self):
        """El Worker leyó en lo que escribió la clienta que ya dijo que sí, que pidió pagar o que compra
        (``permisoDeCobro``, en ``juan/src/dcasa/enlaces.ts``). Entonces no se le pide confirmar el resumen antes: el
        total y con qué pagar van en el mismo mensaje (decisión del dueño, 2027-01-01). Sigue haciendo falta el pedido
        entero, con su envío, y la casa en el mapa cuando va con motorizado; y el Worker no deja pasar un enlace cuyo
        total no sea el que ella vio."""
        return self.env.context.get('juan_quiere_comprar') is True

    @api.model
    def _j_falta_confirmar(self, conv, orden, herramienta):
        """``None`` si ya confirmó este resumen o ya dijo que compra; si no, el resumen para que lo confirme (y nada
        con qué pagar)."""
        if self._j_resumen_confirmado(conv, orden):
            return None
        if self._j_quiere_comprar():
            self._j_resumen_dado(conv, orden)
            return None
        self._j_resumen_dado(conv, orden)
        datos = self._j_cotizacion_como_dict(orden)
        return {
            'estado': 'falta_confirmar', 'cotizacion': orden.name,
            'resumen_para_el_cliente': self._j_resumen_de_cotizacion(datos),
            'pregunta_para_confirmar': PREGUNTA_PARA_CONFIRMAR,
            'respaldo_envio': self._j_respaldo_de_la_cotizacion(orden),
            'instruccion': 'Todavía no ha confirmado este pedido con su envío y su total: no des ningún enlace ni '
                           'datos de pago. Mándale el resumen («resumen_para_el_cliente») tal cual y pregúntale si '
                           f'todo está correcto. Cuando diga que sí, llama a {herramienta}.',
        }

    # ------------------------------------------------------------------
    # Lo que ya se pagó
    # ------------------------------------------------------------------

    @api.model
    def _j_abiertas_por_cobrar(self, conv, limite=None):
        """Las cotizaciones abiertas de esta conversación que se pueden cambiar y cobrar (sin un pago en marcha)."""
        abiertas = self._j_cotizaciones_de_la_conversacion(conv).filtered(
            lambda orden: not orden._dcasa_cobro_en_marcha())
        return abiertas[:limite] if limite else abiertas

    @api.model
    def _j_compra_de_ahora(self, conv):
        """La compra que esta clienta ya pagó (o confirmó) hace poco por esta conversación y no se le ha entregado."""
        cobrandose = self._j_cotizaciones_de_la_conversacion(conv).filtered(
            lambda orden: orden._dcasa_cobro_en_marcha())[:1]
        if cobrandose:
            return cobrandose
        desde = fields.Datetime.now() - COMPRA_RECIENTE
        return self._j_cotizaciones_de_la_conversacion(conv, estados=('sale',)).filtered(
            lambda orden: orden.date_order and orden.date_order >= desde
            and orden['delivery_status' if 'delivery_status' in orden._fields else 'state'] != 'full')[:1]

    @api.model
    def _j_ya_pago(self, orden):
        """Lo que hace el asistente con una compra que ya se pagó o se está pagando: ni la cambia ni la cobra."""
        orden = orden.sudo()
        marcha = orden._dcasa_cobro_en_marcha()
        cambios = ('Si quiere cambiar algo de esa compra (talla, producto o envío), no lo cambies ni armes otra '
                   'cotización: lo resuelve una persona del equipo. ' + A_VENDEDORA + ' Si lo que quiere es una compra '
                   'APARTE, además de esa, pregúntaselo y, si dice que sí, llama a cotizar con compra_aparte=true.')
        if marcha == 'en_proceso':
            return {'estado': 'pago_en_proceso', 'cotizacion': orden.name,
                    'instruccion': f'El pedido {orden.name} tiene un pago en línea abierto que todavía no termina: no '
                                   'des otro enlace. Dile que termine de aprobarlo en la página del enlace que ya '
                                   'tiene. Si dice que no puede o que se le cayó, lo revisa una persona. ' + cambios}
        if marcha == 'comprobante':
            return {'estado': 'comprobante_por_validar', 'cotizacion': orden.name,
                    'instruccion': f'El comprobante del pedido {orden.name} ya lo tiene el equipo y lo está validando: '
                                   'no des otro enlace ni le pidas pagar otra vez, y no digas que ya quedó pagado. '
                                   + cambios}
        datos = {'estado': 'ya_pago', 'cotizacion': orden.name}
        if marcha == 'pagada' and orden.transaction_ids.filtered(lambda tx: tx.state in ('authorized', 'done')):
            datos['frase_para_el_cliente'] = (f'¡Muchas gracias! El pago de su pedido {orden.name} ya nos llegó. El '
                                              'equipo coordina el despacho.')
        datos['instruccion'] = (f'El pedido {orden.name} ya está confirmado: no des ningún enlace, dato de cuenta ni '
                                'total, y nunca le pidas pagar otra vez. ' + cambios)
        return datos

    @api.model
    def _j_cotizacion_de_una_persona(self, conv):
        """Una cotización abierta y vigente que el equipo le armó en esta conversación (no la del asistente ni un
        carrito de la web): la sigue esa persona, el asistente no arma otra al lado."""
        sistema = {self.env.uid, SUPERUSER_ID, self.env.ref('base.user_root').id}
        hoy = hoy_en_panama()
        return self._j_abiertas_por_cobrar(conv).filtered(
            lambda orden: orden.create_uid.id not in sistema and not orden.website_id
            and (not orden.validity_date or orden.validity_date >= hoy))[:1]

    # ------------------------------------------------------------------
    # Con qué paga (``dcasa_enlace_pago`` da el enlace propio de la cotización)
    # ------------------------------------------------------------------

    @api.model
    def _j_hay_como_cobrar(self):
        return bool(self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy())

    @api.model
    def _j_cobro_en_linea(self, conv, orden):
        """El enlace propio de ESTA cotización, si la tienda cobra en línea (``dcasa_enlace_pago``). Aquí, ninguno."""
        return None

    @api.model
    def _j_falta_para_la_tarjeta(self, conv, orden):
        """Lo que le falta para pagar con tarjeta (``dcasa_enlace_pago``: el correo), o ``None``."""
        return None

    @api.model
    def _j_cobro(self, conv, orden):
        """``{'modo', 'enlace', 'frase', 'instruccion', 'aviso'}`` para que la clienta pague ESTA cotización, o
        ``{'no': respuesta}``. Aquí, el enlace fijo de Yappy de Ajustes de Juan: ella escribe el monto y manda la
        captura."""
        en_linea = self._j_cobro_en_linea(conv, orden)
        if en_linea:
            return en_linea
        enlace = self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy()
        if not enlace:
            return {'no': self._j_sin_enlace()}
        total = self._j_total_texto(orden)
        return {
            'modo': 'yappy', 'enlace': enlace,
            'frase': (f'El total de su pedido ({orden.name}) es {total}. Para pagar con Yappy, abra este enlace: '
                      f'{enlace}, ponga exactamente {total} y, al terminar, envíenos por aquí la captura del '
                      'comprobante.'),
            'instruccion': INSTRUCCION_PAGO + ' Puedes acortar la frase, sin cambiar el total ni el enlace.'
                           + OTRAS_FORMAS + NUNCA_CONFIRMES,
            'aviso': self.env._('💳 El asistente le dio el enlace de pago de Yappy por %(total)s (cotización %(n)s). '
                                'Falta la captura del comprobante.', total=total, n=orden.name),
        }

    @api.model
    def _j_sin_enlace(self):
        return {
            'estado': 'sin_enlace',
            'instruccion': 'Todavía no hay un enlace de pago configurado: no des ningún enlace de pago. Si pide '
                           'pagar por transferencia, llama a datos_de_transferencia; si no, el cobro lo hace una '
                           'vendedora. ' + A_VENDEDORA,
        }
