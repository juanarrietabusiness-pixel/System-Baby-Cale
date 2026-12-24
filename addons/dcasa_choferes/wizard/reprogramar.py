"""«Reprogramar»: la clienta no estará en casa, pidió otro día o no contestó. Gerencia o quien reparte anota el
día acordado (y, si quiere, la hora) y el motivo. Ver ``models/reprogramar.py``."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.entrega import exigir_asignador
from ..models.reprogramar import hoy_panama
from ..motor import tablero as motor_tablero


class DcasaChoferReprogramar(models.TransientModel):
    _name = 'dcasa.chofer.reprogramar'
    _description = 'Reprogramar una entrega a domicilio'

    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega', readonly=True)
    picking_id = fields.Many2one('stock.picking', 'Salida de bodega', readonly=True)
    estado = fields.Selection(related='entrega_id.estado')
    chofer_id = fields.Many2one(related='entrega_id.chofer_id')
    fecha = fields.Date('Día acordado con la clienta', required=True,
                        default=lambda self: hoy_panama(self.env) + timedelta(days=1))
    franja = fields.Char('Hora (opcional)', size=motor_tablero.MAX_FRANJA,
                         help='La hora o la franja que acordaste, en tus palabras (por ejemplo: «de 2 a 5 de la '
                              'tarde»).')
    motivo = fields.Selection(motor_tablero.MOTIVOS, 'Motivo', required=True, default='no_estara')
    nota = fields.Char('Nota (opcional)', help='Se queda en el libro de la entrega.')

    @api.model
    def default_get(self, campos):
        valores = super().default_get(campos)
        entrega = self.env['dcasa.chofer.entrega'].browse(valores.get('entrega_id') or [])
        if entrega and entrega.reprogramada_para and 'fecha' in campos:
            hoy = hoy_panama(self.env)
            valores['fecha'] = max(entrega.reprogramada_para, hoy)
        if self.env.context.get('dcasa_reprogramar_hoy') and 'fecha' in campos:
            # Arrastrado a «Por mandar» en el tablero: para hoy (con el motivo que ya tenía, si lo tenía).
            valores['fecha'] = hoy_panama(self.env)
            if entrega.reprogramada_motivo and 'motivo' in campos:
                valores['motivo'] = entrega.reprogramada_motivo
        return valores

    def action_reprogramar(self):
        exigir_asignador(self.env)
        self.ensure_one()
        if not self.entrega_id and not self.picking_id:
            raise UserError(self.env._('No sé qué pedido reprogramar.'))
        Entrega = self.env['dcasa.chofer.entrega']
        if self.entrega_id:
            self.entrega_id.check_access('read')
            chofer = self.entrega_id._reprogramar(self.fecha, self.motivo, self.franja or '', self.nota or '')
            entrega = self.entrega_id
        else:
            self.picking_id.check_access('read')
            chofer = Entrega._crear_reprogramada(self.picking_id, self.fecha, self.motivo, self.franja or '',
                                                 self.nota or '')
            entrega = Entrega.search([('picking_id', '=', self.picking_id.id)], limit=1)
        para = motor_tablero.para_txt(self.fecha, self.franja or '')
        mensaje = self.env._('Listo: %(para)s. Queda en «La clienta no estaba / reprogramar» y ese día vuelve a «Por '
                             'mandar al chofer».', para=para) if self.fecha > hoy_panama(self.env) else \
            self.env._('Listo: %s. Ya está en «Por mandar al chofer»: mándalo cuando toque.', para)
        avisos = []
        if chofer:
            mensaje += ' ' + self.env._('%s ya no lo ve en su lista.', chofer.name)
            enlace = entrega._enlace_reprogramada(chofer)
            if enlace:
                avisos.append({'chofer': chofer.name, 'enlace': enlace})
        return self.env['dcasa.chofer.tablero']._notificar(
            self.env._('Reprogramado'), {'mensaje': mensaje, 'avisos': avisos})
