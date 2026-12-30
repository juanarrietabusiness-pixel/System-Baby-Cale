"""«Enviar de todas formas»: la excepción de Gerencia para una venta que va a un lugar vetado, con su nota."""
from odoo import api, fields, models


class EnvioExcepcion(models.TransientModel):
    _name = 'dcasa.envio.excepcion'
    _description = 'Enviar una venta a un lugar vetado'

    orden_id = fields.Many2one('sale.order', 'Venta', required=True, readonly=True, ondelete='cascade')
    lugar = fields.Char('Lugar', compute='_compute_lugar')
    nota = fields.Char('Nota', required=True)

    @api.depends('orden_id')
    def _compute_lugar(self):
        for ventana in self:
            ventana.lugar = ventana.orden_id._dcasa_lugar_vetado() if ventana.orden_id else False

    def action_confirmar(self):
        self.ensure_one()
        self.orden_id._dcasa_poner_excepcion(self.nota)
        return {'type': 'ir.actions.act_window_close'}
