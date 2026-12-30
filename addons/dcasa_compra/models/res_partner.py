from odoo import fields, models


class ResPartnerDeUnaCompra(models.Model):
    _inherit = 'res.partner'

    dcasa_correo_de_compra = fields.Boolean(
        'Correo para un solo pedido', readonly=True, copy=False,
        help='La clienta pidió que la factura de UN pedido le llegue a otro correo. La factura sale a su nombre; el '
             'correo de su ficha no cambió.')

    def _get_complete_name(self):
        """La factura dice el nombre de la clienta, no «Ana Pérez, Ana Pérez»."""
        if self.dcasa_correo_de_compra and self.parent_id:
            return (self.sudo().parent_id.name or '').strip()
        return super()._get_complete_name()
