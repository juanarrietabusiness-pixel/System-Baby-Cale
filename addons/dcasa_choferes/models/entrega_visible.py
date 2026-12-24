"""La entrega a domicilio del último pedido de una clienta, SOLO LECTURA, para la gente del panel (así en el origen,
2026-12-11): en la venta.

Las palabras son las de Mi cuenta (``motor/entrega_visible.py``): preparando / en camino / entregada / no pudimos
entregarla. **Nunca** el nombre, el teléfono ni la foto del chofer, ni las notas del libro, ni el número o el código de
la entrega: del chofer solo se lee el estado, el intento y cuándo se cerró. Es una lectura con ``sudo`` y una lista
blanca de claves; no cambia nada y un error aquí NUNCA tumba la pantalla (queda una advertencia y se ve como antes).
"""
import logging

from odoo import api, fields, models
from odoo.addons.dcasa_conversaciones.models import horario as H

from ..motor import entrega_visible as motor

_logger = logging.getLogger(__name__)



class DcasaChoferEntregaVisible(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    @api.model
    def _visible_de_ordenes(self, ordenes):
        """``{orden.id: resumen}`` de las entregas a domicilio de estas ventas (``resumen`` según
        ``motor.entrega_visible.resumir``; las ventas sin entrega que cuente no salen). UNA sola búsqueda para todas.
        Solo lectura, con ``sudo``: quien llama decide quién lo ve."""
        if not ordenes:
            return {}
        horario = self.env['dcasa.juan.ajustes'].obtener().horario()

        def fecha(momento):
            return motor.fecha_corta(H.a_local(momento, horario).date())
        entregas = self.sudo().search(
            [('order_id', 'in', ordenes.ids), ('estado', 'in', list(motor.ESTADOS_QUE_CUENTAN))], order='id')
        por_orden = {}
        for entrega in entregas:
            por_orden.setdefault(entrega.order_id.id, []).append({
                'estado': entrega.estado, 'intento': entrega.intento, 'cerrada_el': entrega.cerrada_el})
        salida = {}
        for orden_id, partes in por_orden.items():
            resumen = motor.resumir(partes, fecha)
            if resumen:
                salida[orden_id] = resumen
        return salida


class SaleOrderEntregaVisible(models.Model):
    _inherit = 'sale.order'

    dcasa_entrega_estado = fields.Selection(
        [(motor.PREPARANDO, 'Preparando'), (motor.EN_CAMINO, 'En camino'), (motor.ENTREGADA, 'Entregada'),
         (motor.NO_PUDIMOS, 'No pudimos entregarla')],
        'Entrega a domicilio (estado)', compute='_compute_dcasa_entrega', readonly=True,
        help='Cómo va la entrega con chofer de esta venta (solo lectura; lo marca el chofer desde «Mis entregas»). '
             'Vacío si la venta no tiene entrega a domicilio con chofer.')
    dcasa_entrega_titulo = fields.Char(
        'Entrega a domicilio', compute='_compute_dcasa_entrega', readonly=True,
        help='Lo mismo que ve la clienta en Mi cuenta: «Preparando su pedido», «En camino», «Entregada» o «No pudimos '
             'entregarla». Nunca el nombre ni el teléfono del chofer.')

    @api.depends('state')
    def _compute_dcasa_entrega(self):
        resumenes = {}
        try:
            with self.env.cr.savepoint():
                resumenes = self.env['dcasa.chofer.entrega']._visible_de_ordenes(self.filtered('id'))
        except Exception:  # noqa: BLE001 - la venta se ve igual sin el dato de la entrega
            _logger.warning('Venta: no se pudo leer la entrega a domicilio.', exc_info=True)
        for orden in self:
            resumen = resumenes.get(orden.id)
            orden.dcasa_entrega_estado = resumen['estado'] if resumen else False
            titulo = resumen['titulo'] if resumen else ''
            if resumen and resumen.get('como_salio'):
                titulo = f"{titulo} ({resumen['como_salio']})"
            orden.dcasa_entrega_titulo = titulo or False
