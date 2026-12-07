"""Lo que un agente de IA (Grok Bot, Muse, Claude…, que entra por el MCP de Brian) nunca hace en las conversaciones,
cerrado en el SERVIDOR y no solo en la herramienta (docs/AGENTES_IA.md):

* **No le escribe a quien pidió «No contactar»** (``res.partner.dcasa_no_contactar``), por ningún canal ni camino:
  responder, mandar la cotización, la factura, una foto o el enlace de pago. El freno está en el único lugar por donde
  pasa todo mensaje que sale (``dcasa.mensaje.create``), así que una herramienta nueva no se lo puede saltar. Las notas
  internas y los avisos del hilo (no salen al cliente) siguen. Una persona del equipo no cambia: si el cliente le
  escribe, le contesta como siempre.

Y lo que escribe queda dicho: el mensaje que sale por una herramienta de los agentes (``brian_conversaciones.py``) lleva
la marca ``dcasa_brian_ia`` («Escrito por una IA»). Se pone al CREARLO (con ``CONTEXTO_IA`` en el contexto), no después:
el historial no se edita, y si el Worker ya había registrado su eco del mismo mensaje, el eco se la lleva.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError

from .mensaje import CLAVE_SISTEMA

# En el contexto: el mensaje que sale ahora lo escribió una IA (un agente, o Brian a pedido de alguien) por el MCP.
CONTEXTO_IA = 'dcasa_brian_ia'


def mensaje_no_contactar(env, nombre):
    return env._('%s pidió que no le escribamos («No contactar»): un agente de IA no le escribe por ningún canal. Si '
                 'hace falta, que lo atienda una persona.', nombre or env._('Este cliente'))


class DcasaMensajeAgentes(models.Model):
    _inherit = 'dcasa.mensaje'

    dcasa_brian_ia = fields.Boolean(
        'Escrito por una IA', readonly=True, copy=False,
        help='Lo escribió un agente de IA (o Brian) por el MCP, con una de las herramientas de las conversaciones. El '
             'autor es el usuario dueño de la llave; esta marca dice que no lo tecleó una persona.')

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
        if self.env.context.get(CONTEXTO_IA):
            for valores in salen:
                valores['dcasa_brian_ia'] = True
        return super().create(vals_list)

    def _marcar_enviado_sin_partes(self, id_externo):
        """Si el Worker ya había registrado su eco de este mensaje, el eco es el que queda: se lleva la marca de IA."""
        de_ia = self.sudo().dcasa_brian_ia
        mensaje = super()._marcar_enviado_sin_partes(id_externo)
        if de_ia and mensaje.exists() and not mensaje.sudo().dcasa_brian_ia:
            mensaje.with_context(**{CLAVE_SISTEMA: True}).sudo().write({'dcasa_brian_ia': True})
        return mensaje
