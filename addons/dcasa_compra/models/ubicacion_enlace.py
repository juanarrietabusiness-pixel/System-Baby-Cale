"""La página del mapa (``/u/<secreto>``) abierta desde la compra: al confirmar vuelve sola, el pedido va a ESA casa y el
envío y el total quedan al día antes de pagar."""
import logging

from odoo import fields, models
from odoo.addons.dcasa_ubicacion.models.zona import UbicacionInvalida
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class UbicacionEnlaceDeLaCompra(models.Model):
    _inherit = 'dcasa.ubicacion.enlace'

    dcasa_compra_id = fields.Many2one('dcasa.compra.enlace', 'Desde la página de su compra', readonly=True,
                                      ondelete='set null', index='btree_not_null')

    def _url_de_vuelta(self):
        """Al terminar vuelve a revisar su compra, no a la página del pedido."""
        compra = self.sudo().dcasa_compra_id
        return compra._ruta() if compra else super()._url_de_vuelta()

    def _vuelve_sola(self):
        return self._url_de_vuelta() if self.sudo().dcasa_compra_id else super()._vuelve_sola()

    def _confirmar(self, lat, lon, origen, **opciones):
        compra = self.sudo().dcasa_compra_id
        if not compra:
            return super()._confirmar(lat, lon, origen, **opciones)
        compra._bajo_candado()
        if compra._situacion() != 'abierto':
            raise UbicacionInvalida(self.env._('Su pedido ya no se puede cambiar aquí: escríbanos por el chat.'),
                                    'cerrado')
        if compra._envio_de_una_persona():
            raise UbicacionInvalida(self.env._('El precio de su envío lo acordó con la tienda: escríbanos por el chat '
                                               'para cambiar la dirección.'), 'cerrado')
        try:
            with self.env.cr.savepoint():
                antes = compra.orden_id.amount_total
                compra.orden_id._dcasa_compra_envio_dicho_si_falta()
                compra._llevar_a(self.sudo().partner_id)
                zona = super()._confirmar(lat, lon, origen, **opciones)
                compra._casa_marcada(antes)
        except UbicacionInvalida:
            raise
        except UserError as error:
            _logger.warning('Compra: la casa del enlace %s no se pudo poner en el pedido: %s', compra.id, error)
            raise UbicacionInvalida(self.env._('No pudimos poner esa dirección en su pedido: escríbanos por el chat.'),
                                    'cerrado') from None
        return zona
