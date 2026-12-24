"""La página del pedido y su pago, con el reloj del enlace (``models/sale_order.py``).

* ``/my/orders/<id>``: con el enlace vencido, una venta confirmada que llega con ``payment_amount`` tampoco ofrece
  pagar (la cotización ya no lo ofrece por ``_has_to_be_paid``). El aviso con el tiempo que queda, o con «venció», lo
  pinta la plantilla (``views/portal_templates.xml``).
* ``/my/orders/<id>/transaction``: la puerta del pago. Con el enlace vencido, algo agotado, un pago que ya entró
  o un total que cambió después de abrir la página, no se abre, y la clienta lee por qué en palabras sencillas.
"""
from odoo import http
from odoo.addons.sale.controllers.portal import CustomerPortal, PaymentPortal
from odoo.exceptions import AccessError, MissingError, ValidationError


def _orden_con_acceso(portal, order_id, access_token):
    """La venta si quien pregunta tiene acceso (su sesión o el ``access_token``); si no, ``None`` y Odoo decide."""
    try:
        return portal._document_check_access('sale.order', order_id, access_token=access_token)
    except (AccessError, MissingError):
        return None


def _monto(valor):
    """El monto que manda la página, o ``None`` si no es un número (Odoo decide)."""
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


class PortalPedidoEnlacePago(CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, report_type=None, access_token=None, message=False, download=False,
                          payment_amount=None, amount_selection=None, **kw):
        if payment_amount:
            orden = _orden_con_acceso(self, order_id, access_token)
            if orden and orden._dcasa_enlace_vencido():
                payment_amount = None
        return super().portal_order_page(
            order_id, report_type=report_type, access_token=access_token, message=message, download=download,
            payment_amount=payment_amount, amount_selection=amount_selection, **kw)


class PagoPedidoEnlacePago(PaymentPortal):

    @http.route()
    def portal_order_transaction(self, order_id, access_token, **kwargs):
        orden = _orden_con_acceso(self, order_id, access_token)
        if orden:
            mensaje = orden._dcasa_enlace_puede_abrir_pago(_monto(kwargs.get('amount')))
            if mensaje:
                raise ValidationError(mensaje)
        return super().portal_order_transaction(order_id, access_token, **kwargs)
