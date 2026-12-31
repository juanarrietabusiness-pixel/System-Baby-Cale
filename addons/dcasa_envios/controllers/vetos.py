"""A dónde no enviamos, en las páginas donde se paga (``models/venta_veto.py``).

* ``/shop/payment``: con una dirección vetada, el aviso en vez de las formas de pago. El retiro en tienda, si existe,
  sigue ahí: se escoge en el paso de la entrega.
* ``/my/orders/<id>/transaction``: la puerta del pago de una cotización por su enlace. El aviso en la página lo pinta
  ``views/portal_templates.xml``. Un pago ya empezado no pasa por aquí.
"""
from odoo import http
from odoo.addons.sale.controllers.portal import CustomerPortal, PaymentPortal
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.exceptions import AccessError, MissingError, ValidationError
from odoo.http import request


class TiendaVetos(WebsiteSale):

    def _get_shop_payment_errors(self, order):
        errores = super()._get_shop_payment_errors(order)
        nombre = order.sudo()._dcasa_lugar_vetado()
        if nombre:
            hay_retiro = any(not metodo.dcasa_por_cotizar for metodo in order.sudo()._get_delivery_methods())
            errores.append((
                request.env._('Por ahora no enviamos a %s', nombre),
                request.env._('Vuelva a la entrega para poner otra dirección o retirar en la tienda.') if hay_retiro
                else request.env._('Vuelva a la entrega para poner otra dirección, o escríbanos por WhatsApp.')))
        return errores


class PortalPedidoVetos(CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, report_type=None, access_token=None, message=False, download=False,
                          payment_amount=None, amount_selection=None, **kw):
        if payment_amount:                                  # con un monto en el enlace, Odoo ofrecería pagar igual
            try:
                if self._document_check_access('sale.order', order_id, access_token=access_token)._dcasa_lugar_vetado():
                    payment_amount = None
            except (AccessError, MissingError):
                pass                                        # Odoo contesta como siempre
        return super().portal_order_page(
            order_id, report_type=report_type, access_token=access_token, message=message, download=download,
            payment_amount=payment_amount, amount_selection=amount_selection, **kw)


class PagoPedidoVetos(PaymentPortal):

    @http.route()
    def portal_order_transaction(self, order_id, access_token, **kwargs):
        try:
            orden = self._document_check_access('sale.order', order_id, access_token=access_token)
        except (AccessError, MissingError):
            orden = None                                    # Odoo contesta como siempre
        mensaje = orden._dcasa_mensaje_vetado() if orden else ''
        if mensaje:
            raise ValidationError(mensaje)
        return super().portal_order_transaction(order_id, access_token, **kwargs)
