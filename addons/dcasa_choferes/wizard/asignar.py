"""«Asignar a un chofer»: Gerencia o quien reparte escoge quién lleva una entrega."""
from odoo import fields, models
from odoo.exceptions import UserError

from ..models.entrega import exigir_asignador


class DcasaChoferAsignar(models.TransientModel):
    _name = 'dcasa.chofer.asignar'
    _description = 'Asignar una entrega a un chofer'

    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega', required=True, readonly=True)
    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', required=True, domain=[('estado', '=', 'activo')])
    nota = fields.Char('Nota (opcional)', help='Se queda en el libro de la entrega.')

    def action_asignar(self):
        exigir_asignador(self.env)
        self.ensure_one()
        if not self.chofer_id:
            raise UserError(self.env._('Escoge el chofer.'))
        self.entrega_id._asignar(self.chofer_id, self.nota or '')
        return {'type': 'ir.actions.act_window_close'}
