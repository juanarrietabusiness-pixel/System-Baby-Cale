"""Dónde se engancha el tablero de entregas a lo que ya existe, sin tocar ``entrega.py``.

* **En el libro**: toda entrega que cambia deja su fila en ``dcasa.chofer.evento._asentar`` (``_transicion``, «Mandar
  al chofer», el aviso a Bodega, «Reprogramar», «Recibido en bodega»…). Aquí se hereda: después de anotar, se pone al
  día la fila de esa entrega en el tablero (``dcasa.chofer.tablero._refrescar_entregas``), en la misma transacción.
  **Nunca hace fallar el cambio**: va en un savepoint y, si falla, la foto se arregla sola en la siguiente pasada del
  cron (cada 5 minutos).
* **En el cron de la sincronía** (cada 5 minutos): al terminar, la foto completa (los pedidos pagados que nadie ha
  mandado, lo entregado que ya no es de hoy, lo reprogramado cuyo día llegó).
"""
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class DcasaChoferEventoTablero(models.Model):
    _inherit = 'dcasa.chofer.evento'

    @api.model
    def _asentar(self, entrega, tipo, **datos):
        evento = super()._asentar(entrega, tipo, **datos)
        try:
            with self.env.cr.savepoint():
                self.env['dcasa.chofer.tablero']._refrescar_entregas(entrega)
        except Exception:  # noqa: BLE001 - el tablero es una foto: nunca frena el cambio de la entrega
            _logger.warning('Choferes: no se pudo poner al día el tablero para %s.', entrega.name, exc_info=True)
        return evento


class DcasaChoferEntregaTablero(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    @api.model
    def _cron_sincronizar(self):
        resultado = super()._cron_sincronizar()
        self.env['dcasa.chofer.tablero']._refrescar()
        return resultado
