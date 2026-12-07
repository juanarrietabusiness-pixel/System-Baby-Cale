"""Brian y los agentes de IA (Grok Bot, Muse, Claude u otros) que entran por el MCP: ver cómo van, pausarlos y
reanudarlos (el «botón rojo», también en la pantalla Agentes de IA).

Nunca un agente: ninguna de estas lleva ``agentes=True``, y un agente no puede reanudarse a sí mismo. Ver y pausar:
Gerencia y administradores. Pausar corta todo lo que ESCRIBE un agente al instante (las consultas siguen). Reanudar es
solo de Gerencia y es sensible: queda «por confirmar» y la permite una persona. Ver ``agentes.py`` y
docs/AGENTES_IA.md.
"""
from odoo import api, models

from . import herramientas_comun as c
from .agentes import GERENCIA_O_ADMIN, SOLO_GERENCIA
from .registro import BrianError, herramienta

GERENCIA_O_ADMINISTRACION = (GERENCIA_O_ADMIN,)
GERENCIA = (SOLO_GERENCIA,)
MAX_PENDIENTES = 20


class BrianHerramientasAgentes(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_usuarios_agente(self):
        """Los usuarios agente activos (con sudo: es para Gerencia y administradores)."""
        Agentes = self.env['brian.agentes']
        grupos = [g.id for g in (self.env.ref(x, raise_if_not_found=False) for x in Agentes.grupos_agente())
                  if g and g._name == 'res.groups']
        if not grupos:
            return self.env['res.users']
        return self.env['res.users'].sudo().search([('all_group_ids', 'in', grupos), ('share', '=', False)])

    @herramienta(
        nombre='estado_de_agentes',
        descripcion='Cómo van los agentes de IA que entran por el MCP: si están pausados, quiénes son (usuarios '
                    'agente), cuántas herramientas tienen abiertas y qué acciones sensibles suyas esperan a una '
                    'persona.',
        nivel='lectura', categoria='usuarios', grupos=GERENCIA_O_ADMINISTRACION,
        ejemplos=['¿los agentes están pausados?', '¿qué acciones de los agentes esperan mi permiso?'],
    )
    def _h_estado_de_agentes(self):
        Agentes = self.env['brian.agentes']
        abiertas = [nombre for nombre, spec in self._todas().items()
                    if (spec.get('agentes') or nombre in Agentes.nombres_para_agentes())
                    and not Agentes.motivo_bloqueo(spec)]
        pendientes = self.env['brian.accion'].sudo().search(
            [('agente', '=', True), ('estado', '=', 'por_confirmar')], order='id desc', limit=MAX_PENDIENTES)
        return {
            'pausados': Agentes.pausados(),
            'agentes': sorted(self._b_usuarios_agente().mapped('name')),
            'herramientas_abiertas': len(abiertas),
            'esperan_a_una_persona': [{
                'accion_id': a.id, 'agente': a.create_uid.name, 'herramienta': a.herramienta,
                'resumen': (a.resumen or '')[:300], 'cuando': c.fecha(a.create_date)} for a in pendientes],
            'siempre_bloqueado': 'confirmar pagos, dar descuentos por encima del tope, borrar o editar el historial '
                                 '(facturas, conversaciones, mensajes y libros) y escribirle a quien pidió «No '
                                 'contactar»: ni lo ven ni lo corren, aunque sus grupos se lo dieran.',
        }

    @herramienta(
        nombre='pausar_agentes',
        descripcion='Pausa a TODOS los agentes de IA: dejan de poder escribir o cambiar nada al instante (las '
                    'consultas siguen). Es el freno de emergencia; reanudarlos es de Gerencia y pide permiso.',
        nivel='construccion', categoria='usuarios', grupos=GERENCIA_O_ADMINISTRACION,
        ejemplos=['pausa a los agentes', 'frena a los agentes de IA'],
    )
    def _h_pausar_agentes(self):
        self.env['brian.agentes'].poner_pausa(True)
        return {'mensaje': 'Listo: los agentes de IA están pausados. No pueden escribir ni cambiar nada; sus '
                           'consultas siguen. Para reanudarlos, «reanudar_agentes» (pide tu permiso).',
                'pausados': True}

    @herramienta(
        nombre='reanudar_agentes',
        descripcion='Reanuda a los agentes de IA después de una pausa: vuelven a poder escribir lo que su lista '
                    'permite. Solo Gerencia; necesita tu permiso.',
        nivel='sensible', categoria='usuarios', grupos=GERENCIA,
        ejemplos=['reanuda a los agentes', 'ya pueden volver a trabajar los agentes'],
    )
    def _h_reanudar_agentes(self):
        if not self.env['brian.agentes'].pausados():
            raise BrianError('Los agentes no estaban pausados.')
        self.env['brian.agentes'].poner_pausa(False)
        return {'mensaje': 'Listo: los agentes de IA volvieron a trabajar.', 'pausados': False}
