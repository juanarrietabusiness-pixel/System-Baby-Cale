"""«📦 Por despachar» del menú de Telegram (``dcasa_conversaciones/models/telegram_menu.py``): un botón por venta que va
a domicilio con la página del motorizado, la misma del QR del comprobante (Waze, Google Maps, llamar y «Avisar que
llegué»). Así quien despacha se la reenvía al motorizado sin abrir Odoo (el dueño, 2026-12-09)."""
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class BrianTelegramEnlaceRuta(models.Model):
    _inherit = 'brian.telegram.enlace'

    @api.model
    def _menu_boton_de_ruta(self, pedido):
        """El botón con la página del motorizado de la venta ``pedido`` (su número), o ``None`` si no va a domicilio,
        no tiene a dónde o no se encuentra. Quien lo pide ya ve las entregas por despachar (Bodega); la página es la
        misma que va impresa en el comprobante."""
        orden = self.env['sale.order'].sudo().search(
            [('name', '=', pedido), ('company_id', 'in', self.env.companies.ids)], limit=1)
        if not orden:
            return None
        try:
            with self.env.cr.savepoint():
                entrega = orden._dcasa_entrega_motorizado()
        except Exception:  # noqa: BLE001 — sin el botón, la lista sale igual
            _logger.exception('Telegram: no se pudo armar la página del motorizado de %s', pedido)
            return None
        url = entrega.sudo()._url() if entrega else ''
        if not url.startswith('https://'):
            return None     # Telegram no acepta un botón http (y en producción siempre es https)
        return {'text': '📍', 'url': url}
