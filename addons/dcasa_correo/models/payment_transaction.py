"""El pago en línea (Tilopay, Yappy) con la «Factura automática» de Odoo encendida: un solo correo.

Con «Factura automática» (Ventas › Ajustes), Odoo factura el pedido pagado, cruza el cobro con la factura y además la
manda él mismo por correo (``_send_invoice``). Ese cruce ya dispara el correo de D'CASA «al pagar» (el gancho del pago,
``account_move_line.py``), con su plantilla, su PDF con el saldo de hoy y su registro en «Correos a clientes». Si Odoo
también la mandara, al cliente le llegarían dos. Con la clave de Resend puesta, el que manda es el de D'CASA (y sigue
sus interruptores: correo a clientes y «al pagar»); sin la clave todo es nativo, como antes.
"""
from odoo import models


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _send_invoice(self):
        if self.env['dcasa.correo'].sudo()._hay_clave():
            return None
        return super()._send_invoice()
