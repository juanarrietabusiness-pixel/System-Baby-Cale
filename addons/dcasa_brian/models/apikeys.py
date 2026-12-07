"""Las llaves de API de un agente de IA: SOLO con alcance «brian» (``/brian/mcp``).

Una llave global (sin alcance) en el usuario de un agente abre TODA la API de Odoo con los permisos de ese usuario:
``/json/2/<modelo>/<método>``, xmlrpc y ``/web/dataset/call_kw``. El agente se saltaría la lista de herramientas
permitidas, el botón rojo y lo que el dueño dejó siempre bloqueado (confirmar pagos, borrar el historial). El MCP ya la
rechaza (``controllers/mcp.py``); aquí se cierra lo demás:

* **no se puede crear**: ``_generate`` rechaza una llave que no sea de alcance «brian» para un usuario agente;
* **si ya existe una, no sirve**: ``_check_credentials`` (por donde pasan ``/json/2``, xmlrpc y el resto de las
  comprobaciones de llave de Odoo) la trata como inválida para un usuario agente. Las llaves de los demás usuarios no
  cambian, ni la comprobación del propio MCP (``brian`` y ``brian_solo_las_globales``, con la que detecta las globales).

``dcasa_brian.agentes_llave_global`` en verdadero lo permite (no se recomienda; apagado de fábrica).
"""
import logging

from odoo import models
from odoo.exceptions import AccessError
from odoo.tools import str2bool

_logger = logging.getLogger(__name__)

PARAM_LLAVE_GLOBAL = 'dcasa_brian.agentes_llave_global'
ALCANCE_DE_BRIAN = 'brian'
# Los alcances con los que el MCP mira una llave: no se tocan (el segundo solo coincide con las llaves globales).
ALCANCES_DEL_MCP = frozenset({ALCANCE_DE_BRIAN, 'brian_solo_las_globales'})
MENSAJE_LLAVE_GLOBAL = ('La llave de un agente de IA tiene que ser con alcance «brian»: una llave global abriría toda '
                        'la API de Odoo con los permisos del agente. Créala desde Brian › Agentes de IA.')


class ResUsersApikeysBrian(models.Model):
    _inherit = 'res.users.apikeys'

    def _brian_llave_global_permitida(self):
        valor = self.env['ir.config_parameter'].sudo().get_param(PARAM_LLAVE_GLOBAL) or 'False'
        return str2bool(valor, default=False)

    def _brian_dueno_de_la_llave_es_agente(self, uid):
        """¿El dueño de la llave es un agente de IA? Se mira con un entorno ya a nombre de ese usuario: en el
        ``bearer`` de ``/json/2`` la petición todavía no tiene usuario (``env.uid`` vacío) y, con la caché de grupos en
        frío, calcular los grupos escribe un campo calculado que exige el usuario de origen de la transacción
        (``default_env``); sin esto la llave de CUALQUIER usuario fallaba con «Access Denied» la primera vez.
        ``request.update_env`` fija el mismo usuario justo después, así que no cambia a quién se le hace la petición."""
        return self.env['res.users'].with_user(uid).sudo().browse(uid)._brian_es_agente()

    def _check_credentials(self, *, scope, key):
        uid = super()._check_credentials(scope=scope, key=key)
        if uid and scope not in ALCANCES_DEL_MCP and not self._brian_llave_global_permitida() \
                and self._brian_dueno_de_la_llave_es_agente(uid):
            _logger.warning('Brian: llave de un agente de IA rechazada fuera del MCP (usuario #%s, alcance %s).',
                            uid, scope)
            return None
        return uid

    def _generate(self, scope, name, expiration_date):
        if scope != ALCANCE_DE_BRIAN and not self._brian_llave_global_permitida() \
                and self.env.user.sudo()._brian_es_agente():
            raise AccessError(MENSAJE_LLAVE_GLOBAL)
        return super()._generate(scope, name, expiration_date)
