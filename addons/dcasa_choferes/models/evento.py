"""El libro de una entrega del chofer: cada cambio, con quién y cuándo, y no se edita ni se borra.

Cada vez que una entrega cambia de estado (queda disponible, la toma un chofer, Gerencia se la asigna o se la quita,
se entrega, la clienta no estuvo, se devolvió…) el sistema escribe una fila aquí, con la hora del SERVIDOR, quién lo
hizo (el chofer o la persona del panel), la nota y, si la hay, la foto. Corregir no es editar: es otro cambio con su
nota. Ni siquiera con ``sudo()`` se puede modificar o borrar una fila (como el libro de puntos de los socios).
"""
import base64

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..motor import reglas

TIPOS = [
    ('ofrece', 'Quedó disponible'),
    ('espera', 'Dejó de estar lista'),
    ('toma', 'La tomó un chofer'),
    ('asigna', 'Se la asignaron a un chofer'),
    ('libera', 'La soltaron'),
    ('entrega', 'Entregada'),
    ('no_estuvo', 'La clienta no estuvo en casa'),
    ('devuelve', 'Se devolvió'),
    ('reofrece', 'Se volvió a ofrecer'),
    ('cancela', 'Ya no hace falta'),
    ('sin_tomar', 'Nadie la tomó: se avisó a Bodega'),
    ('manda', 'Quien reparte o Gerencia la mandó al chofer'),
    ('reprograma', 'Se reprogramó con la clienta'),
    ('recibe_bodega', 'Bodega recibió lo devuelto'),
    # «Listo en bodega» (19 dic 2026): se vuelve a mandar lo que se había cerrado al validar la salida, el chofer avisa
    # que ya va en camino y, si el chofer no lo marcó, Gerencia o quien reparte lo marcan entregado a mano.
    ('reabre', 'Lista en bodega: se mandó otra vez'),
    ('en_camino', 'El chofer va en camino'),
    ('entrega_mano', 'Entregada: marcada a mano'),
    # Tablero de entregas (20 dic 2026): Gerencia quita de la lista de los choferes lo mandado que nadie tomó.
    ('retira', 'Gerencia la quitó de la lista de los choferes'),
    # Deshacer «Entregado» (20 dic 2026): Gerencia corrige un «Entregado» marcado por error; la fila «Entregada» queda.
    ('deshace', 'Se deshizo la entrega'),
    # Disponibilidad (23 dic 2026): el chofer dejó un pedido con el que ya había salido; lo regresa a la bodega.
    ('regresa', 'El chofer lo regresa a la bodega'),
]
ORIGENES = [('chofer', 'El chofer'), ('gerencia', 'Gerencia'), ('zona', 'Quien reparte'), ('sistema', 'El sistema'),
            ('bodega', 'Bodega'), ('tienda', 'Ventas de la tienda')]


class DcasaChoferEvento(models.Model):
    _name = 'dcasa.chofer.evento'
    _description = 'Libro de una entrega del chofer (no se edita)'
    _order = 'id'

    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega', required=True, readonly=True, index=True,
                                 ondelete='restrict')
    tipo = fields.Selection(TIPOS, required=True, readonly=True, index=True)
    de_estado = fields.Selection(reglas.ESTADOS, 'Estado de antes', readonly=True)
    a_estado = fields.Selection(reglas.ESTADOS, 'Estado de ahora', readonly=True)
    ocurrido_en = fields.Datetime('Cuándo', required=True, readonly=True, default=fields.Datetime.now, index=True,
                                  help='La hora del servidor.')
    origen = fields.Selection(ORIGENES, 'Quién lo hizo', required=True, readonly=True)
    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', readonly=True, ondelete='restrict', index='btree_not_null')
    usuario_id = fields.Many2one('res.users', 'Persona del panel', readonly=True, ondelete='restrict',
                                 help='Quien lo hizo desde el panel (Gerencia o quien reparte).')
    nota = fields.Text('Nota', readonly=True)
    foto = fields.Binary('Foto', attachment=True, readonly=True, copy=False, groups='stock.group_stock_user')

    @api.model
    def _asentar(self, entrega, tipo, *, de, a, origen, chofer=None, usuario=None, nota='', foto=None):
        """Escribe una fila (único camino al libro). ``foto``: los bytes de un JPEG ya limpio (sin EXIF)."""
        valores = {
            'entrega_id': entrega.id, 'tipo': tipo, 'de_estado': de or False, 'a_estado': a or False,
            'origen': origen, 'chofer_id': chofer.id if chofer else False,
            'usuario_id': usuario.id if usuario else False, 'nota': reglas.nota_limpia(nota) or False,
        }
        if foto:
            valores['foto'] = base64.b64encode(foto)
        return self.sudo().create(valores)

    def write(self, vals):
        raise UserError(self.env._('El libro de la entrega no se edita: una corrección es otro cambio con su nota.'))

    def unlink(self):
        raise UserError(self.env._('El libro de la entrega no se borra: una corrección es otro cambio con su nota.'))
