"""LAS reglas para sacar un enlace de pago en línea, en un solo lugar: las usan Conversaciones y Brian.

El enlace es la página del pedido de Odoo (``/my/orders/<id>?access_token=…``): la clienta entra sin crear cuenta y paga
el TOTAL (nunca un abono) con lo que la tienda tenga encendido (Yappy, tarjeta). Al entrar el pago completo, Odoo
confirma la venta sola, como en la tienda en línea, y no hay captura que revisar.

Para eso la tienda necesita una pasarela encendida (Yappy directo o Tilopay). Mientras no la tenga, el mismo botón da el
enlace fijo de Yappy Comercial de Ajustes de Juan con el total exacto, igual que el asistente: la clienta escribe el
monto y manda la captura, que se revisa en «Pagos por validar»."""
from odoo import api, models
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.exceptions import UserError
from odoo.fields import Date

from .sale_order import COTIZACION, ESTADOS_CON_ENLACE, dia_y_hora, en_panama

# Lo que abre directo la ventana de pagar en la página del pedido (``sale_sidebar.js``).
ABRIR_EL_PAGO = '&allow_payment=yes'
# Los proveedores de Odoo que no cobran solos.
MANUALES = ('custom', 'none')
# Cómo se le dice a la clienta cada pasarela. La de tarjeta no cobra a quien no tiene correo en su ficha.
PASARELA_YAPPY, PASARELA_TARJETA = 'yappy', 'tilopay'


class DcasaEnlacePago(models.AbstractModel):
    _name = 'dcasa.enlace.pago'
    _description = 'Reglas del enlace de pago en línea'

    @api.private
    @api.model
    def _ordenes(self, partner, limite=10):
        """Las ventas de esa clienta que se pueden cobrar en línea, como las ve quien pregunta (sin sudo)."""
        if not partner:
            return self.env['sale.order']
        ordenes = self.env['sale.order'].search([
            ('partner_id', 'child_of', partner.sudo().commercial_partner_id.id),
            ('state', 'in', ESTADOS_CON_ENLACE), ('amount_total', '>', 0)],
            order='write_date desc, id desc', limit=limite)
        return ordenes.filtered(lambda orden: not self._por_que_no(orden))

    @api.private
    @api.model
    def _por_que_no(self, orden):
        """Por qué a esta venta no se le saca enlace, o ``''``."""
        orden = orden.sudo()
        if orden.state not in ESTADOS_CON_ENLACE:
            return self.env._('la venta %s está cancelada', orden.name)
        if orden.currency_id.compare_amounts(orden.amount_total, 0) <= 0:
            return self.env._('la venta %s no tiene nada que cobrar', orden.name)
        if self._pagos_que_lo_frenan(orden):
            return self.env._('la venta %s ya tiene un pago en línea', orden.name)
        if orden.invoice_ids.filtered(lambda f: f.state == 'posted' and f.move_type == 'out_invoice'):
            return self.env._('la venta %s ya está facturada: se cobra con su factura', orden.name)
        if orden.dcasa_validacion_pago_ids.filtered(lambda v: v.estado == 'pendiente'):
            return self.env._('la clienta ya mandó un comprobante de %s: primero valídelo', orden.name)
        if orden.state != 'sale' and orden.validity_date and orden.validity_date < Date.context_today(orden):
            return self.env._('la cotización %s ya venció: hay que hacerla otra vez', orden.name)
        vetado = self._lugar_que_lo_frena(orden)
        if vetado:
            return self.env._('%(venta)s va a %(lugar)s, a donde no enviamos. Cambie la entrega o, si sí se va a '
                              'llevar, Gerencia toca «Enviar de todas formas» en la venta',
                              venta=orden.name, lugar=vetado)
        return ''

    @api.private
    @api.model
    def _pagos_que_lo_frenan(self, orden):
        """Los pagos en línea por los que no se saca otro enlace."""
        return orden.transaction_ids.filtered(lambda t: t.state in ('pending', 'authorized', 'done'))

    @api.private
    @api.model
    def _lugar_que_lo_frena(self, orden):
        """El lugar vetado por el que no se saca el enlace, o ``''``."""
        return orden._dcasa_lugar_vetado()

    @api.private
    @api.model
    def _formas_de_pago(self, orden):
        """Las pasarelas que la clienta (sin sesión) va a poder usar para pagar esta venta. Las formas manuales (la
        transferencia, el «Yappy» que pide el número) no cuentan: ahí nadie cobra en línea."""
        return self._pasarelas(orden).mapped('name')

    @api.private
    @api.model
    def _pasarelas(self, orden):
        orden = orden.sudo()
        proveedores = self.env['payment.provider'].with_user(self.env.ref('base.public_user')).sudo()
        proveedores = proveedores._get_compatible_providers(
            orden.company_id.id, orden.partner_id.id, orden.amount_total, currency_id=orden.currency_id.id,
            sale_order_id=orden.id)
        return proveedores.filtered(lambda p: p.code not in MANUALES)

    @api.private
    @api.model
    def _como_cobra(self, orden):
        """``'en_linea'`` (hay pasarela para esta venta), ``'yappy'`` (el enlace fijo de Ajustes de Juan) o ``''``."""
        if self._formas_de_pago(orden):
            return 'en_linea'
        return 'yappy' if self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy() else ''

    @api.private
    @api.model
    def _hay_como_cobrar(self):
        """Si el botón tiene algo que dar: una pasarela publicada o el enlace fijo de Yappy."""
        return bool(self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy() or self.env[
            'payment.provider'].sudo().search_count([
                ('state', '!=', 'disabled'), ('is_published', '=', True), ('code', 'not in', MANUALES)], limit=1))

    @api.private
    @api.model
    def _avisos(self, orden):
        """Lo que hay que mirar antes de mandarlo y no lo frena."""
        orden = orden.sudo()
        avisos = self._avisos_de_sus_datos(orden)
        agotados = orden._dcasa_enlace_agotados()
        if agotados:
            avisos.append(self.env._('Ya no alcanza en bodega: %s. Consígalo o cambie la cotización antes de cobrar.',
                                     ', '.join(producto.display_name for producto, _p, _l in agotados)))
        return avisos

    @api.private
    @api.model
    def _avisos_de_sus_datos(self, orden):
        """Lo que le falta a la venta o a la ficha y la página del pedido no pide (``dcasa_compra`` sí lo pide)."""
        avisos = []
        if not orden.order_line.filtered(lambda linea: not linea.display_type and linea._dcasa_es_envio()):
            avisos.append(self.env._('La cotización no lleva el envío: el enlace cobra %s, sin envío.',
                                     dinero(orden.amount_total)))
        if not (orden.partner_id.email or '').strip() and self._como_cobra(orden) == 'en_linea':
            avisos.append(self.env._('La clienta no tiene correo guardado: para pagar con tarjeta hace falta.'))
        return avisos

    @api.private
    @api.model
    def _exigir_enlace(self, orden):
        """``UserError`` si a esta venta no se le puede sacar un enlace para pagar en línea."""
        porque = self._por_que_no(orden)
        if porque:
            raise UserError(self.env._('No se sacó el enlace de pago: %s.', porque))
        if not self._formas_de_pago(orden):
            raise UserError(self.env._('No se sacó el enlace de pago: la tienda no tiene encendida ninguna forma de '
                                       'pago en línea. Gerencia las enciende en Sitio web › Proveedores de pago.'))

    @api.private
    @api.model
    def _se_paga_completa(self, orden):
        """La cotización se paga entera, sin firma: nunca un abono."""
        valores = {'require_payment': True, 'require_signature': False, 'prepayment_percent': 1.0}
        if any(orden[campo] != valor for campo, valor in valores.items()):
            orden.write(valores)

    @api.private
    @api.model
    def _url(self, orden):
        """Deja ESA venta lista para pagarse completa sin firma ni sesión, arranca su reloj y devuelve el enlace."""
        self._exigir_enlace(orden)
        orden = orden.sudo()
        orden._dcasa_marcar_enlace()
        extra = ABRIR_EL_PAGO
        if orden.state in ('draft', 'sent'):
            self._se_paga_completa(orden)
            if not orden._has_to_be_paid():
                raise UserError(self.env._('No se pudo dejar %s lista para pagarse en línea: no se sacó el enlace.',
                                           orden.name))
        else:   # confirmada sin pago: Odoo cobra lo que diga el enlace (el total)
            extra += f'&payment_amount={orden.amount_total:.2f}'
        return orden.get_base_url().rstrip('/') + orden.get_portal_url(query_string=extra)

    @api.private
    @api.model
    def _enlace_y_texto(self, orden):
        """``(modo, enlace, mensaje para la clienta)`` según cómo cobre la tienda."""
        if self._como_cobra(orden) != 'yappy':
            enlace = self._url(orden)
            return 'en_linea', enlace, self._texto(orden, enlace)
        porque = self._por_que_no(orden)
        if porque:
            raise UserError(self.env._('No se sacó el enlace de pago: %s.', porque))
        enlace = self.env['dcasa.juan.ajustes'].obtener()._enlace_pago_yappy()
        # La misma frase que da el asistente (``enlace_de_pago``): el total y el enlace salen de Odoo.
        return 'yappy', enlace, self.env._(
            'El total de su pedido (%(pedido)s) es %(total)s. Para pagar con Yappy, abra este enlace: %(enlace)s, '
            'ponga exactamente %(total)s y, al terminar, envíenos por aquí la captura del comprobante.',
            pedido=orden.sudo().name, total=dinero(orden.sudo().amount_total), enlace=enlace)

    @api.private
    @api.model
    def _texto(self, orden, enlace):
        """El mensaje para la clienta: el total y hasta cuándo vale salen de Odoo."""
        orden = orden.sudo()
        con_envio = orden.order_line.filtered(lambda linea: not linea.display_type and linea._dcasa_es_envio())
        return self.env._(
            'Aquí puede pagar en línea su pedido %(pedido)s, sin crear cuenta:\n%(enlace)s\n\nEl total es %(total)s'
            '%(envio)s. El enlace vale hasta %(vence)s.', pedido=orden.name, enlace=enlace,
            total=dinero(orden.amount_total), envio=self.env._(' (con el envío)') if con_envio else '',
            vence=dia_y_hora(orden.dcasa_enlace_vence))

    # ------------------------------------------------------------------
    # El asistente (decisión del dueño, 2026-12-24): el enlace propio en vez del fijo de Yappy
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def _asistente_en_linea(self, orden):
        """¿A esta cotización el asistente le da su enlace propio? (el interruptor de Ajustes y una pasarela que la
        pueda cobrar)"""
        return bool(self.env['dcasa.juan.ajustes'].obtener().enlace_linea_asistente and self._pasarelas(orden))

    @api.private
    @api.model
    def _agotados_que_frenan(self, orden):
        """Lo que se agotó de esta cotización, si por eso no se cobra en línea (Ajustes de Juan)."""
        if not self.env['dcasa.juan.ajustes'].obtener().enlace_linea_frenar_agotados:
            return []
        return orden._dcasa_enlace_agotados()

    @api.private
    @api.model
    def _enlace_del_asistente(self, orden):
        """El enlace propio con sus horas completas (el mismo enlace de siempre: solo arranca otra vez el reloj). La
        cotización queda válida al menos hasta que venza: Odoo no cobra una vencida."""
        orden = orden.sudo()
        hasta = en_panama(self.env['dcasa.juan.ajustes'].obtener()._enlace_linea_vence()).date()
        if orden.state in COTIZACION and orden.validity_date and orden.validity_date < hasta:
            orden.validity_date = hasta
        return self._url(orden)

    @api.private
    @api.model
    def _como_paga(self, orden):
        """«con Yappy o tarjeta», según lo que esta clienta de verdad puede usar en la página."""
        codigos = set(self._pasarelas(orden).mapped('code'))
        formas = [self.env._('Yappy')] if PASARELA_YAPPY in codigos else []
        if PASARELA_TARJETA in codigos and not self._falta_correo_para_tarjeta(orden):
            formas.append(self.env._('tarjeta'))
        return self.env._(' con %s', self.env._(' o ').join(formas)) if formas else ''

    @api.private
    @api.model
    def _falta_correo_para_tarjeta(self, orden):
        orden = orden.sudo()
        return not ((orden.partner_invoice_id or orden.partner_id).email or '').strip()
