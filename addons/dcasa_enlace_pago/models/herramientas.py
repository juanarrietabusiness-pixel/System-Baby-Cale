"""El enlace de pago en línea por Brian y el MCP: ``sacar_enlace_de_pago_en_linea`` lo saca (para que la persona lo
copie y lo mande); mandarlo por el chat se hace en Conversaciones. Y el enlace de tarjeta que da el asistente
(``pagar_con_tarjeta``): si a esa venta ya se le había sacado un enlace con reloj, el reloj arranca otra vez, para no
darle a la clienta uno vencido."""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import UserError

from .sale_order import dia_y_hora


class BrianHerramientasEnlacePago(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @herramienta(
        nombre='sacar_enlace_de_pago_en_linea',
        descripcion='Saca el enlace para que el cliente pague el total de su cotización en la página (Yappy o '
                    'tarjeta), sin crear cuenta. Vale unas horas. No se lo manda a nadie: te lo doy para copiarlo.',
        parametros={'cotizacion': {'type': 'string', 'description': 'El número de la cotización, como S00042.'}},
        requeridos=['cotizacion'], nivel='construccion', categoria='ventas',
        grupos=('sales_team.group_sale_salesman',),
        ejemplos=['dame el enlace para que pague la S00042 → cotizacion=S00042'],
    )
    def _h_sacar_enlace_de_pago_en_linea(self, cotizacion):
        numero = str(cotizacion or '').strip().upper()
        orden = self.env['sale.order'].search([('name', '=', numero)], limit=1) if numero else None
        if not orden:
            raise BrianError(f'No encuentro la cotización «{numero[:20]}».')
        Reglas = self.env['dcasa.enlace.pago']
        try:
            enlace = Reglas._url(orden)
        except UserError as error:
            raise BrianError(error.args[0]) from None
        orden.sudo().message_post(body=self.env._('%s sacó el enlace de pago en línea con Brian.', self.env.user.name),
                                  subtype_xmlid='mail.mt_note')
        return {'cotizacion': orden.name, 'enlace': enlace, 'total': round(orden.amount_total, 2),
                'vale_hasta': dia_y_hora(orden.sudo().dcasa_enlace_vence), 'avisos': Reglas._avisos(orden),
                'mensaje_para_la_clienta': Reglas._texto(orden, enlace)}

    @api.model
    def _j_enlace_del_portal(self, orden):
        if orden.sudo().dcasa_enlace_vence:
            orden._dcasa_marcar_enlace()
        return super()._j_enlace_del_portal(orden)
