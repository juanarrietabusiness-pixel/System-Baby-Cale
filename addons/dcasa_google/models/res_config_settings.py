"""Ajustes › Ajustes generales › «Google Authentication»: además del ID de cliente que ya trae Odoo, el secreto. El
secreto no vuelve a la pantalla una vez guardado (solo se dice que está guardado)."""
from odoo import api, fields, models

from .res_partner import PARAM_SOLO_GERENCIA


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dcasa_google_client_secret = fields.Char(string='Secreto del cliente')
    dcasa_google_secreto_guardado = fields.Boolean(string='Secreto guardado', readonly=True)
    dcasa_google_uri_de_vuelta = fields.Char(string='URI de redireccionamiento autorizado', readonly=True)

    dcasa_google_solo_gerencia = fields.Boolean(
        string='Solo Gerencia da el código', config_parameter=PARAM_SOLO_GERENCIA,
        help='Encendido, el botón «Vincular Google» de la ficha solo lo usa Gerencia; apagado, también Ventas.')

    @api.model
    def get_values(self):
        valores = super().get_values()
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        valores.update(
            dcasa_google_client_secret=False,   # nunca se devuelve a la pantalla
            dcasa_google_secreto_guardado=bool(proveedor and (proveedor.dcasa_client_secret or '').strip()),
            dcasa_google_uri_de_vuelta=self.env['dcasa.google']._url_de_vuelta())
        return valores

    def set_values(self):
        super().set_values()
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        secreto = (self.dcasa_google_client_secret or '').strip()
        if proveedor and secreto:
            proveedor.write({'dcasa_client_secret': secreto})
        if self.dcasa_google_client_secret:
            # El registro transitorio de los ajustes no se queda con el secreto en claro hasta que lo limpie Odoo.
            self.dcasa_google_client_secret = False
