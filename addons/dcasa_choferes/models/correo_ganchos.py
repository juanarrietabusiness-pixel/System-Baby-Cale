"""Dónde se engancha el aviso por correo «va en camino» a lo que ya existe, sin tocar ``entrega.py``.

Como el aviso push (``push_ganchos.py``), el gancho está **en el libro**: toda entrega que pasa a «tomada» (la toma un
chofer, un lote, o Gerencia o quien reparte se la asignan) escribe su fila en ``dcasa.chofer.evento._asentar``. Aquí se
hereda: cuando el libro anota un paso HACIA «tomada» (y no uno de «tomada» a «tomada», que es solo cambiar de chofer),
se encola un correo en la misma transacción (``dcasa.correo.envio._encolar_en_camino``, que nunca hace fallar el
cambio). Así cada entrega da un solo aviso y cualquier camino futuro que pase por ``_transicion`` queda cubierto.
"""
from odoo import api, models

from ..motor import reglas


class DcasaChoferEventoCorreo(models.Model):
    _inherit = 'dcasa.chofer.evento'

    @api.model
    def _asentar(self, entrega, tipo, **datos):
        evento = super()._asentar(entrega, tipo, **datos)
        # Deshacer un «Entregado» (vuelve a «En camino») no es salir otra vez: no se le avisa de nuevo a la clienta.
        if datos.get('a') == 'tomada' and datos.get('de') != 'tomada' and tipo != reglas.TIPO_DESHACE:
            self.env['dcasa.correo.envio']._encolar_en_camino(entrega)
        return evento
