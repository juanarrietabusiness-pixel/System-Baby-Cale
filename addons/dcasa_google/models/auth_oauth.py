"""El proveedor «Google» que Odoo ya trae (``auth_oauth.provider_google``): de él salen si está encendido, el ID de
cliente y —aquí— el secreto. De fábrica queda APAGADO y sin ID: el botón «Entrar con Google» no aparece hasta que el
dueño pone sus credenciales (docs/MI_CUENTA_GOOGLE.md)."""
from odoo import api, fields, models


class AuthOauthProvider(models.Model):
    _inherit = 'auth.oauth.provider'

    # Solo lo ve y lo cambia un administrador; nunca sale en una exportación ni en una pantalla del portal.
    dcasa_client_secret = fields.Char(
        string='Secreto del cliente', groups='base.group_system', copy=False, prefetch=False,
        help='El «secreto» que da Google Cloud junto al ID de cliente. Solo se usa en el servidor, para cambiar el '
             'código de Google por los datos de la persona.')

    @api.model
    def _dcasa_google(self):
        proveedor = self.env.ref('auth_oauth.provider_google', raise_if_not_found=False)
        return proveedor.sudo() if proveedor else self.browse()

    @api.model
    def _dcasa_google_listo(self):
        """¿Se puede entrar con Google hoy? Encendido, con ID de cliente y con secreto. Sin los tres, el botón no
        sale."""
        proveedor = self._dcasa_google()
        return bool(proveedor and proveedor.enabled and (proveedor.client_id or '').strip()
                    and (proveedor.dcasa_client_secret or '').strip())

    @api.model
    def _dcasa_apagar_los_de_fabrica(self):
        """«Odoo.com» viene ENCENDIDO de fábrica en ``auth_oauth``: en la tienda nadie entra por ahí. Se apaga (y
        Facebook,
        por si alguien lo encendió). El de Google no se toca: su encendido es del dueño."""
        for xmlid in ('auth_oauth.provider_openerp', 'auth_oauth.provider_facebook'):
            proveedor = self.env.ref(xmlid, raise_if_not_found=False)
            if proveedor and proveedor.enabled:
                proveedor.sudo().write({'enabled': False})
