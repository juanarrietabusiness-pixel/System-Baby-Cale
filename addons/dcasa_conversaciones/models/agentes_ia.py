"""Lo que un agente de IA (Grok Bot, Muse, Claude…, que entra por el MCP de Brian) nunca hace en las conversaciones,
cerrado en el SERVIDOR y no solo en la herramienta (docs/AGENTES_IA.md):

* **No le escribe a quien pidió «No contactar»** (``res.partner.dcasa_no_contactar``), por ningún canal ni camino:
  responder, mandar la cotización, la factura, una foto o el enlace de pago. El freno está en el único lugar por donde
  pasa todo mensaje que sale (``dcasa.mensaje.create``), así que una herramienta nueva no se lo puede saltar. Las notas
  internas y los avisos del hilo (no salen al cliente) siguen. Una persona del equipo no cambia: si el cliente le
  escribe, le contesta como siempre.
"""
from odoo import api, models
from odoo.exceptions import UserError


def mensaje_no_contactar(env, nombre):
    return env._('%s pidió que no le escribamos («No contactar»): un agente de IA no le escribe por ningún canal. Si '
                 'hace falta, que lo atienda una persona.', nombre or env._('Este cliente'))


class DcasaMensajeAgentes(models.Model):
    _inherit = 'dcasa.mensaje'

    @api.model_create_multi
    def create(self, vals_list):
        salen = [v for v in vals_list if v.get('direccion') == 'saliente' and v.get('tipo', 'mensaje') == 'mensaje'
                 and v.get('conversacion_id')]
        # ``env.user`` es quien hizo el pedido aunque se cree con sudo (``_crear_si_no_existe``).
        if salen and self.env.user._brian_es_agente():
            conversaciones = self.env['dcasa.conversacion'].sudo().browse({v['conversacion_id'] for v in salen})
            for conversacion in conversaciones:
                if conversacion.partner_id.dcasa_no_contactar:
                    raise UserError(mensaje_no_contactar(self.env, conversacion.partner_id.name))
        return super().create(vals_list)
