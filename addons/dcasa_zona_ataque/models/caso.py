"""Un caso de la Zona de Ataque: una clienta con una venta a medias. Lo escribe solo el servidor."""
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

from . import reglas as R

_logger = logging.getLogger(__name__)

EVENTOS = [('entro', 'Entró'), ('tomo', 'La tomó'), ('solto', 'La soltó'), ('escribio', 'Le escribieron'),
           ('contesto', 'Contestó'), ('nota', 'Nota'), ('volver', 'Volver a escribir'), ('gano', 'Compró'),
           ('perdio', 'No va a comprar'), ('cerro', 'Ya no hacía falta'), ('reabrio', 'Volvió a la lista')]
DIAS_DE_GESTION = 30


class ZonaCaso(models.Model):
    _name = 'dcasa.za.caso'
    _description = 'Zona de Ataque: venta a medias'
    _order = 'id desc'
    _rec_name = 'partner_id'

    partner_id = fields.Many2one('res.partner', 'Clienta', required=True, readonly=True, index=True,
                                 ondelete='cascade')
    conversacion_id = fields.Many2one('dcasa.conversacion', 'Chat', readonly=True, ondelete='set null',
                                      index='btree_not_null')
    lead_id = fields.Many2one('crm.lead', 'Oportunidad', readonly=True, ondelete='set null', index='btree_not_null')
    orden_id = fields.Many2one('sale.order', 'Cotización', readonly=True, ondelete='set null', index='btree_not_null')
    motivo = fields.Selection(R.MOTIVOS, 'Por qué está aquí', required=True, readonly=True)
    estado = fields.Selection(R.ESTADOS, 'Estado', default=R.ABIERTO, required=True, readonly=True, index=True)
    persona_id = fields.Many2one('res.users', 'La lleva', readonly=True, ondelete='set null', index=True)
    desde = fields.Datetime('Sin moverse desde', required=True, readonly=True,
                            help='Lo que la clienta compró antes de esta fecha no cierra este caso.')
    volver_el = fields.Datetime('Volver a escribirle', readonly=True)
    contactos = fields.Integer('Veces que se le escribió', readonly=True)
    ultimo_contacto = fields.Datetime('Último mensaje del equipo', readonly=True)
    contesto_el = fields.Datetime('Contestó', readonly=True, help='Escribió después de entrar a la lista.')
    perdida = fields.Selection(R.MOTIVOS_DE_PERDIDA, 'Por qué no compra', readonly=True)
    cerrado_el = fields.Datetime('Salió de la lista', readonly=True, index='btree_not_null')
    venta_id = fields.Many2one('sale.order', 'Con qué compró', readonly=True, ondelete='set null')
    recuperada = fields.Boolean('Recuperada', readonly=True,
                                help='Compró y una persona le había escrito desde la Zona en los 30 días de antes.')
    evento_ids = fields.One2many('dcasa.za.evento', 'caso_id', 'Historia', readonly=True)

    _uno_vivo_por_clienta = models.UniqueIndex(
        "(partner_id) WHERE estado IN ('abierto', 'volver')", 'Esa clienta ya está en la Zona de Ataque.')

    @api.private
    def _anotar(self, tipo, texto=None, usuario=None):
        self.env['dcasa.za.evento'].sudo().create([
            {'caso_id': caso.id, 'tipo': tipo, 'texto': texto or False,
             'usuario_id': usuario.id if usuario else False} for caso in self])

    @api.private
    def _cerrar(self, estado, tipo, texto=None, usuario=None, **valores):
        """Saca el caso de la lista. Lo que ya estaba cerrado no se vuelve a cerrar."""
        vivos = self.sudo().filtered(lambda caso: caso.estado in R.VIVOS)
        vivos.write({'estado': estado, 'cerrado_el': fields.Datetime.now(), 'volver_el': False, **valores})
        vivos._anotar(tipo, texto, usuario)
        return vivos

    @api.private
    def _compro(self, venta):
        """Compró: sale de la lista. Es una venta recuperada solo si alguien del equipo le escribió antes de comprar."""
        for caso in self.sudo().filtered(lambda c: c.estado in R.VIVOS):
            cuando = venta.date_order or fields.Datetime.now()
            recuperada = bool(caso.contactos and caso.ultimo_contacto
                              and (cuando - caso.ultimo_contacto).days < DIAS_DE_GESTION)
            caso._cerrar(R.GANADO, 'gano', self.env._('Compró: %s.', venta.name), venta_id=venta.id,
                         recuperada=recuperada)

    @api.private
    @api.model
    def _vivo_de(self, partner):
        cliente = partner.sudo()._dcasa_titular() if partner else partner
        return self.sudo().search([('partner_id', '=', cliente.id), ('estado', 'in', R.VIVOS)], limit=1) \
            if cliente else self.sudo().browse()


class ZonaEvento(models.Model):
    _name = 'dcasa.za.evento'
    _description = 'Zona de Ataque: historia'
    _order = 'id desc'

    caso_id = fields.Many2one('dcasa.za.caso', required=True, readonly=True, index=True, ondelete='cascade')
    tipo = fields.Selection(EVENTOS, 'Qué pasó', required=True, readonly=True)
    texto = fields.Text('Detalle', readonly=True)
    usuario_id = fields.Many2one('res.users', 'Quién', readonly=True, ondelete='set null')

    def write(self, vals):
        raise UserError(self.env._('La historia de la Zona de Ataque no se cambia.'))
