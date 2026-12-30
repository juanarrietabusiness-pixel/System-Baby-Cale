"""Cierra la puerta de OAuth que trae Odoo (que crea usuarios solo y deja pasar cualquier dirección de regreso) y deja
lo mínimo que necesita el flujo de la tienda (``models/google.py``): quién puede entrar con Google y la llave de
sesión."""
import secrets

from odoo import api, models
from odoo.exceptions import AccessDenied


class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        """La entrada de Odoo (``/auth_oauth/signin``, que además está cerrada en el controlador) nunca entra ni crea a
        nadie en la tienda: todo pasa por ``/mi-cuenta/google`` (``dcasa.google``)."""
        raise AccessDenied()

    def _dcasa_google_apto(self):
        """¿Puede esta cuenta entrar o ligarse con Google? SOLO un usuario del portal (de la tienda): nunca uno del
        equipo, aunque tenga el mismo correo o alguien le haya escrito un ``oauth_uid`` a mano."""
        self.ensure_one()
        usuario = self.sudo()
        return bool(usuario.active and usuario.share and not usuario._is_internal() and not usuario._is_public()
                    and usuario.partner_id.active)

    def _dcasa_google_llave(self):
        """La llave de sesión de un usuario ya comprobado con Google: un valor al azar que solo vive en la base
        (nunca el
        token de Google) y con el que ``auth_oauth`` deja abrir la sesión. Cambiarla cierra las otras sesiones de la
        cuenta, como hace Odoo con cada entrada por OAuth. Devuelve la credencial para ``session.authenticate``."""
        self.ensure_one()
        usuario = self.sudo()
        llave = secrets.token_urlsafe(32)
        usuario.write({'oauth_access_token': llave})
        return {'type': 'oauth_token', 'login': usuario.login, 'token': llave}
