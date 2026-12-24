"""Dónde se engancha el aviso push a lo que ya existe, sin tocar ``entrega.py``.

**El gancho está en el libro.** Toda entrega que queda ``disponible`` pasa por ``dcasa.chofer.evento._asentar``: lo
escribe ``_crear_de`` (nace disponible), ``_transicion('disponible', …)`` (quedó lista, la soltaron o Gerencia la volvió
a ofrecer) y por tanto ``_soltar`` y ``_reofrecer``. Aquí se hereda ``_asentar``: cuando el libro anota un paso HACIA
«disponible» (y no uno de «disponible» a «disponible», como el aviso a Bodega), se encola un aviso en la misma
transacción (``dcasa.chofer.push.cola._encolar_oferta``, que nunca hace fallar el cambio). Así cada oferta nueva da
exactamente un aviso y cualquier camino futuro que pase por ``_transicion`` queda cubierto.
"""
from odoo import api, fields, models


class DcasaChoferEventoPush(models.Model):
    _inherit = 'dcasa.chofer.evento'

    @api.model
    def _asentar(self, entrega, tipo, **datos):
        evento = super()._asentar(entrega, tipo, **datos)
        if datos.get('a') == 'disponible' and datos.get('de') != 'disponible':
            # Si la soltó un chofer, a ese chofer no se le avisa de lo que acaba de dejar.
            quien_solto = datos.get('chofer') if tipo == 'libera' else None
            self.env['dcasa.chofer.push.cola']._encolar_oferta(entrega, excluir=quien_solto)
        return evento


class DcasaChoferPushFicha(models.Model):
    _inherit = 'dcasa.chofer'

    avisos_celulares = fields.Integer('Celulares con avisos', compute='_compute_avisos_celulares',
                                      help='En cuántos celulares activó los avisos de pedidos nuevos (Avisos, dentro '
                                           'de /choferes). Solo el número: nada de los celulares se ve aquí.')

    def _compute_avisos_celulares(self):
        grupos = self.env['dcasa.chofer.push'].sudo()._read_group(
            [('chofer_id', 'in', self.ids)], ['chofer_id'], ['__count'])
        cuentas = {chofer.id: cuantos for chofer, cuantos in grupos}
        for chofer in self:
            chofer.avisos_celulares = cuentas.get(chofer.id, 0)
