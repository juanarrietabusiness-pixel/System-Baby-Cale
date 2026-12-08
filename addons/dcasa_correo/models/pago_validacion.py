"""«Pago correcto» y el correo (pedido del jefe, 2026-12-04, puntos 1.3 e y 1.7). Hereda; no edita dcasa_conversaciones.

* Al validar el pago, la factura sale por correo **solo** si la ficha tiene un correo bien escrito y el correo a
  clientes está encendido. Si el pago ya la encoló (``al_pagar``), no se encola otra. Si no se puede, se dice por qué
  y nada se deshace: el correo es opcional y nunca frena.
* Si la clienta da su correo **después** (en su ficha, por el asistente o por Brian), se le manda la factura de ese
  pago, una sola vez (el comprobante queda «Se manda por correo» o «No se pudo mandar»).
"""
import logging

from odoo import models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class DcasaPagoValidacionCorreo(models.Model):
    _inherit = 'dcasa.pago.validacion'

    def _mandar_correo(self, factura):
        correo = self.env['dcasa.correo']
        motivo = correo._motivo_apagado()
        if motivo:
            return 'apagado', motivo
        if not correo._destino(factura):
            return 'falta', ''
        Envio = self.env['dcasa.correo.envio'].sudo()
        if Envio.search_count([('move_id', '=', factura.id), ('tipo', 'in', ('factura', 'abono')),
                               ('estado', 'in', ('pendiente', 'enviado'))], limit=1):
            return 'enviado', ''   # lo encoló el pago (al_pagar): uno solo
        try:
            with self.env.cr.savepoint():
                factura._dcasa_correo_enviar_factura()
        except UserError as error:
            return 'fallo', str(error.args[0] if error.args else error)
        return 'enviado', ''

    def _correo_tardio(self):
        """La clienta ya tiene correo: la factura de cada pago validado que quedó sin correo, una sola vez."""
        correo = self.env['dcasa.correo']
        enviados = 0
        for validacion in self.sudo():
            factura = validacion.factura_id
            if not factura or factura.state != 'posted' or not correo._destino(factura):
                continue
            validacion.correo = 'enviado'   # una sola vez, salga o no
            try:
                with self.env.cr.savepoint():
                    factura._dcasa_correo_enviar_factura()
                    enviados += 1
            except UserError:
                validacion.correo = 'fallo'
        return enviados


class ResPartnerCorreoTardio(models.Model):
    _inherit = 'res.partner'

    def write(self, vals):
        resultado = super().write(vals)
        if vals.get('email'):
            self._dcasa_correo_de_pagos_validados()
        return resultado

    def _dcasa_correo_de_pagos_validados(self):
        """Nunca falla: guardar la ficha es lo que importa."""
        # Lo pendiente de quien llama se escribe AFUERA del try (como Camila, docs/CAMILA.md): un error suyo no se
        # traga. cr.flush() y no env.flush_all(): también corre sus precommit, que el savepoint correría adentro.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                if not self.env['dcasa.correo'].sudo()._activo_para_clientes():
                    return 0
                pendientes = self.env['dcasa.pago.validacion'].sudo().search([
                    ('estado', '=', 'pagado'), ('correo', '=', 'falta'),
                    ('partner_id', 'child_of', self.commercial_partner_id.ids)], limit=20)
                return pendientes._correo_tardio() if pendientes else 0
        except Exception:   # noqa: BLE001 — el correo nunca hace fallar el guardado de la ficha
            _logger.exception('DCASA_CORREO no se pudo mandar la factura de un pago validado al recibir el correo')
            return 0
