"""Factura histórica y la dueña de la factura (solo lo suyo, 2026-10-16).

Quien solo ve lo suyo (la Vendedora, ``res.users._dcasa_solo_lo_suyo``) queda siempre como vendedora
(``invoice_user_id``) de la factura, nota o recibo de cliente que crea a mano. Si no, Odoo pondría a la vendedora de
la ficha del cliente y la creación fallaría por permisos. Las facturas que salen de un pedido se crean con ``sudo`` y
llevan la vendedora del pedido; la nota de crédito copia la vendedora de la factura. Caja y contabilidad no cambian.
"""
from odoo import api, fields, models

CLIENTE = ('out_invoice', 'out_refund', 'out_receipt')


class AccountMove(models.Model):
    _inherit = 'account.move'

    dcasa_historica = fields.Boolean(
        'Cargada del sistema anterior', readonly=True, copy=False,
        help='Factura o nota que viene de la carga única de la contabilidad anterior (dcasa_migracion). Es historia: '
             'no se manda a la DGI, no da puntos de Socios y no cambia las páginas de la tienda.')

    def _compute_invoice_default_sale_person(self):
        # El cálculo corre con sudo (campo guardado): se pregunta por la persona, no por el modo sudo.
        tomar = self.browse()
        if self.env.user._dcasa_solo_lo_suyo():
            tomar = self.filtered(lambda m: m.is_sale_document(include_receipts=True) and m.partner_id
                                  and not (m._origin.id and m.invoice_user_id))
        super()._compute_invoice_default_sale_person()
        for move in tomar:
            move.invoice_user_id = self.env.user

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and self.env.user._dcasa_solo_lo_suyo():
            por_defecto = self.env.context.get('default_move_type')
            vals_list = [dict(vals, invoice_user_id=self.env.uid)
                         if vals.get('move_type', por_defecto) in CLIENTE else vals for vals in vals_list]
        return super().create(vals_list)

    def _dcasa_envio_firmado(self):
        """``{move_id: monto}``: lo que suman las líneas de **envío** de estas facturas y notas de crédito de cliente,
        sin ITBMS, en la moneda de la compañía y con el signo del documento (como ``amount_untaxed_signed``: en una
        nota de crédito, negativo). Solo trae los documentos que tienen envío.

        El dueño (2026-12-10): las ventas no se inflan con el delivery; el envío es del motorizado, no es venta. Una
        línea es de envío si viene de una línea de la venta con ``is_delivery`` (módulo ``delivery``; sin él no hay
        envío que restar): el mismo criterio que ``dcasa.tablero._lineas_de_envio`` (``dcasa_interfaz``). Un envío
        gratis por promoción (la misma línea en negativo) se compensa en la suma. Para quien cuenta ventas (bono por
        meta, comisión de vendedores, el valor que se manda a Meta): ``amount_untaxed_signed - envío``."""
        if not self.ids or 'is_delivery' not in self.env['sale.order.line']._fields:
            return {}
        self.env['account.move.line'].flush_model(['move_id', 'balance', 'display_type', 'sale_line_ids'])
        self.env['sale.order.line'].flush_model(['is_delivery'])
        self.env.cr.execute("""
            SELECT l.move_id, SUM(-l.balance)
              FROM account_move_line l
             WHERE l.move_id IN %s AND l.display_type = 'product'
               AND EXISTS (SELECT 1 FROM sale_order_line_invoice_rel r
                             JOIN sale_order_line s ON s.id = r.order_line_id
                            WHERE r.invoice_line_id = l.id AND s.is_delivery)
          GROUP BY l.move_id""", [tuple(self.ids)])
        redondear = self.env.company.currency_id.round
        return {move_id: redondear(monto or 0.0) for move_id, monto in self.env.cr.fetchall()}

    def _dcasa_sin_envio_firmado(self):
        """``{move_id: monto}``: ``amount_untaxed_signed`` de cada documento sin el envío (``_dcasa_envio_firmado``)."""
        envio = self._dcasa_envio_firmado()
        return {move.id: move.amount_untaxed_signed - envio.get(move.id, 0.0) for move in self}
