"""Lo que pasa en los chats y en las ventas se ve en la Zona al momento. Nada de aquí hace fallar un mensaje ni una
venta: si algo falla queda en el registro y la siguiente pasada lo pone al día."""
import logging

from odoo import models
from odoo.exceptions import ConcurrencyError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from . import reglas as R

_logger = logging.getLogger(__name__)


class ConversacionZona(models.Model):
    _inherit = 'dcasa.conversacion'

    def _despues_de_mensaje(self, mensaje):
        resultado = super()._despues_de_mensaje(mensaje)
        if mensaje.autor in ('cliente', 'vendedora'):
            try:
                with self.env.cr.savepoint():
                    self._za_anotar_mensaje(mensaje)
            except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
                raise
            except Exception:   # noqa: BLE001 — la Zona nunca tumba un mensaje
                _logger.exception('Zona de Ataque: no se pudo anotar el mensaje %s.', mensaje.id)
        return resultado

    def _za_anotar_mensaje(self, mensaje):
        caso = self.env['dcasa.za.caso']._vivo_de(self.partner_id)
        if not caso or mensaje.ts < caso.create_date.replace(microsecond=0):
            return
        valores = {} if caso.conversacion_id else {'conversacion_id': self.id}
        if mensaje.autor == 'cliente':
            if not caso.contesto_el or caso.ultimo_contacto and caso.contesto_el < caso.ultimo_contacto:
                caso._anotar('contesto')
            valores.update({'contesto_el': mensaje.ts, 'estado': R.ABIERTO, 'volver_el': False})
        else:
            quien = mensaje.usuario_id
            valores.update({'contactos': caso.contactos + 1, 'ultimo_contacto': mensaje.ts})
            if quien and not caso.persona_id:
                valores['persona_id'] = quien.id
            if caso.estado == R.VOLVER and caso.volver_el and caso.volver_el <= mensaje.ts:
                valores.update({'estado': R.ABIERTO, 'volver_el': False})
            caso._anotar('escribio', usuario=quien)
        caso.write(valores)


class SaleOrderZona(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        resultado = super().action_confirm()
        for orden in self.filtered(lambda o: o.state == 'sale'):
            try:
                with self.env.cr.savepoint():
                    self.env['dcasa.za.caso']._vivo_de(orden.partner_id)._compro(orden.sudo())
            except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
                raise
            except Exception:   # noqa: BLE001 — la Zona nunca tumba una venta
                _logger.exception('Zona de Ataque: no se pudo cerrar el caso de la venta %s.', orden.id)
        return resultado
