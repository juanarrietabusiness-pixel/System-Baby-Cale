"""El pago en línea con «Factura automática»: Odoo no manda la factura por su cuenta cuando D'CASA tiene su correo
(si no, al cliente le llegarían dos: la de Odoo y la de D'CASA «al pagar»)."""
from unittest.mock import patch

from odoo.addons.sale.models.payment_transaction import PaymentTransaction as TxDeVenta
from odoo.tests import tagged

from .common import CorreoCase


@tagged('post_install', '-at_install')
class TestPagoEnLinea(CorreoCase):

    def test_sin_clave_odoo_manda_la_factura_como_siempre(self):
        with patch.object(TxDeVenta, '_send_invoice', autospec=True) as nativo:
            self.env['payment.transaction']._send_invoice()
        nativo.assert_called_once()

    def test_con_clave_la_manda_solo_el_correo_de_dcasa(self):
        for encendido in (False, True):
            with self.subTest(encendido=encendido):
                self.con_clave()
                if encendido:
                    self.encender()
                with patch.object(TxDeVenta, '_send_invoice', autospec=True) as nativo:
                    self.env['payment.transaction']._send_invoice()
                nativo.assert_not_called()
