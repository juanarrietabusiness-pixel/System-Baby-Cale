"""Registro de acciones de Brian (auditoría).

Cada herramienta que Brian ejecuta —o intenta ejecutar— deja un registro con el usuario,
el canal, los argumentos, el resultado y el estado. El registro es INMUTABLE para las
personas: nadie lo edita ni lo borra (ni siquiera un administrador desde la interfaz);
solo el sistema cambia el estado mediante ``marcar``.
"""
import json

from odoo import api, fields, models
from odoo.addons.base.models.ir_model import MODULE_UNINSTALL_FLAG
from odoo.exceptions import AccessError

MAX_RESULTADO = 20000

ESTADOS = [
    ('pendiente', 'En curso'),
    ('hecha', 'Hecha'),
    ('error', 'Error'),
    ('bloqueada', 'Bloqueada por la política'),
    ('por_confirmar', 'Por confirmar'),
    ('rechazada', 'Rechazada'),
]

# «sistema»: la preparó el propio sistema para que una persona la confirme por Telegram (p. ej. pagarle un envío al
# motorizado al despachar, dcasa_envios); se confirma con «Permitir» igual que una del MCP.
CANALES = [('chat', 'Chat del panel'), ('telegram', 'Telegram'), ('mcp', 'MCP'), ('sistema', 'Aviso del sistema')]

_CLAVE_SISTEMA = 'brian_accion_sistema'


def _json(valor, limite=None):
    texto = json.dumps(valor, ensure_ascii=False, default=str)
    if limite and len(texto) > limite:
        texto = texto[:limite] + '… [truncado]'
    return texto


class BrianAccion(models.Model):
    _name = 'brian.accion'
    _description = 'Acción de Brian'
    _order = 'id desc'
    _rec_name = 'herramienta'

    herramienta = fields.Char(required=True, readonly=True, index=True)
    nivel = fields.Selection(
        [('lectura', 'Lectura'), ('construccion', 'Construcción'), ('sensible', 'Sensible')],
        readonly=True)
    categoria = fields.Char(readonly=True)
    canal = fields.Selection(CANALES, default='chat', required=True, readonly=True, index=True)
    argumentos = fields.Text(readonly=True)
    resultado = fields.Text(readonly=True)
    error = fields.Text(readonly=True)
    resumen = fields.Text(readonly=True, help='Lo que se le mostró al usuario para confirmar.')
    estado = fields.Selection(ESTADOS, default='pendiente', required=True, readonly=True, index=True)
    conversacion_id = fields.Many2one('brian.conversacion', readonly=True, index=True, ondelete='set null')
    usuario_id = fields.Many2one('res.users', related='create_uid', string='Usuario', store=True, index=True)
    fecha_cierre = fields.Datetime('Terminó', readonly=True)
    duracion_ms = fields.Integer('Duración (ms)', readonly=True, help='Lo que tardó la herramienta en correr.')
    privado = fields.Boolean(
        'Con datos privados', readonly=True,
        help='Herramienta con coordenadas, enlaces secretos o teléfonos: al cerrarse, la auditoría los guarda tapados.')
    con_adjuntos = fields.Boolean(
        'Turno con adjuntos', readonly=True,
        help='Se pidió en un mensaje que traía archivos o fotos (contenido de terceros).')
    agente = fields.Boolean(
        'De un agente de IA', readonly=True, index='btree_not_null',
        help='La pidió un usuario agente (un agente de IA por el MCP): sus acciones sensibles las confirma una '
             'persona.')
    confirmado_por = fields.Many2one(
        'res.users', 'Permitida por', readonly=True, copy=False, ondelete='set null',
        help='La persona (de Gerencia o un administrador) que permitió la acción sensible de '
             'un agente. Solo la escribe el sistema, al confirmar.')

    # ------------------------------------------------------------------
    # API del sistema (usada por registro.py). Privada: escribe con sudo, así que por RPC
    # cualquiera falsificaría la auditoría.
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def registrar(self, spec, argumentos, canal='chat', conversacion=None):
        """Crea el registro (estado «pendiente») a nombre del usuario actual."""
        if isinstance(conversacion, models.BaseModel):
            conversacion = conversacion.id
        valores = {
            'herramienta': spec['nombre'],
            'nivel': spec.get('nivel'),
            'categoria': spec.get('categoria'),
            'canal': canal if canal in dict(CANALES) else 'chat',
            'argumentos': _json(argumentos or {}),
            'estado': 'pendiente',
            'conversacion_id': conversacion or False,
            'con_adjuntos': bool(self.env.context.get('brian_turno_con_adjuntos')),
            'privado': bool(spec.get('privado')),
            'agente': bool(self.env.user._brian_es_agente()),
        }
        # sudo conserva el uid: create_uid queda como el usuario que conversa.
        return self.sudo().with_context(**{_CLAVE_SISTEMA: True}).create(valores).sudo(False)

    @api.private
    def marcar(self, estado, error=None, resultado=None, resumen=None, duracion_ms=None, confirmado_por=None):
        """Cambia el estado de la acción (solo el sistema)."""
        valores = {'estado': estado}
        if confirmado_por is not None:
            valores['confirmado_por'] = confirmado_por
        if duracion_ms is not None:
            valores['duracion_ms'] = duracion_ms
        if error is not None:
            valores['error'] = str(error)[:MAX_RESULTADO]
        if resultado is not None:
            valores['resultado'] = _json(resultado, MAX_RESULTADO)
        if resumen is not None:
            valores['resumen'] = resumen
        if estado in ('hecha', 'error', 'bloqueada', 'rechazada'):
            valores['fecha_cierre'] = fields.Datetime.now()
        # En sudo, como el resto de la escritura: quien conversa (el usuario técnico de Juan, por ejemplo) no puede
        # leer la auditoría, y ``privado`` se lee aquí.
        for accion in self.sudo():
            propios = dict(valores)
            if accion.privado:
                propios.update(accion._tapado(propios, cerrada=estado in ('hecha', 'error', 'bloqueada', 'rechazada')))
            accion.with_context(**{_CLAVE_SISTEMA: True}).write(propios)
        return True

    def _tapado(self, valores, cerrada):
        """Lo privado, tapado: el resultado, el error y el resumen siempre; los argumentos al cerrarse (antes hacen
        falta enteros para correr la acción confirmada)."""
        from .registro import tapar

        propios = {}
        if valores.get('resultado'):
            propios['resultado'] = _json(tapar(json.loads(valores['resultado'])), MAX_RESULTADO) \
                if valores['resultado'].startswith(('{', '[')) and not valores['resultado'].endswith('[truncado]') \
                else tapar(valores['resultado'])
        for campo in ('error', 'resumen'):
            if valores.get(campo):
                propios[campo] = tapar(valores[campo])
        if cerrada and self.argumentos:
            try:
                propios['argumentos'] = _json(tapar(json.loads(self.argumentos)))
            except ValueError:
                propios['argumentos'] = tapar(self.argumentos)
        return propios

    # ------------------------------------------------------------------
    # Inmutabilidad
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get(_CLAVE_SISTEMA):
            raise AccessError(self.env._('El registro de acciones de Brian solo lo escribe el sistema.'))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get(_CLAVE_SISTEMA):
            raise AccessError(self.env._('El registro de acciones de Brian no se puede editar.'))
        return super().write(vals)

    def unlink(self):
        if self.env.context.get(MODULE_UNINSTALL_FLAG):
            return super().unlink()
        raise AccessError(self.env._('El registro de acciones de Brian no se puede borrar.'))

    # ------------------------------------------------------------------
    # Para la interfaz
    # ------------------------------------------------------------------

    def argumentos_dict(self):
        self.ensure_one()
        try:
            return json.loads(self.argumentos or '{}')
        except ValueError:
            return {}

    # ------------------------------------------------------------------
    # Las acciones sensibles de un agente las decide una persona (botones del registro)
    # ------------------------------------------------------------------

    def action_permitir_de_agente(self):
        """«Permitir» la acción sensible que propuso un agente de IA: la corre como el agente y queda
        ``confirmado_por``. Lo comprueba el servidor (``confirmar_de_agente``): solo una persona de Gerencia o un
        administrador, y nunca el propio agente."""
        self.ensure_one()
        self.check_access('read')
        resultado = self.env['brian.herramientas'].confirmar_de_agente(self.id)
        return self._aviso_de_decision(resultado, self.env._('Listo: la acción se hizo.'))

    def action_rechazar_de_agente(self):
        """«Rechazar» la acción sensible de un agente: no se hace nada y queda dicho quién la rechazó."""
        self.ensure_one()
        self.check_access('read')
        resultado = self.env['brian.herramientas'].rechazar_de_agente(self.id)
        return self._aviso_de_decision(resultado, self.env._('Listo: la acción se rechazó, no se hizo nada.'))

    def _aviso_de_decision(self, resultado, bien):
        ok = bool(resultado.get('ok'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': self.env._('Acción de un agente'),
            'message': bien if ok else (resultado.get('error') or self.env._('No se pudo.')),
            'type': 'success' if ok else 'warning', 'sticky': not ok,
            'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}
