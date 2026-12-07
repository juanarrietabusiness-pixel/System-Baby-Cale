"""La pantalla «Agentes de IA» y sus asistentes: crear un agente, renovar una llave y mostrar la llave UNA sola vez.

* ``brian.agente.ia.panel`` (transitorio): la pantalla. Se abre con ``action_abrir`` (menú Brian › Agentes de IA, solo
  Gerencia y administración); trae el estado de la pausa, los agentes, los últimos movimientos y las instrucciones de
  conexión. Pausar es de Gerencia y administración; reanudar, solo de Gerencia.
* ``brian.agente.ia.crear`` y ``brian.agente.ia.renovar`` (transitorios): piden el nombre, el tipo y hasta cuándo
  vale la llave, y la generan.
* ``brian.agente.ia.llave`` (**abstracto**): la llave llega a su formulario por el contexto de la acción
  (``default_llave``), como en el asistente de llaves de Odoo. Un modelo abstracto no tiene tabla: la llave no queda
  guardada en ninguna parte, ni se puede leer después por RPC.
"""
import json

from odoo import api, fields, models
from odoo.exceptions import UserError

from .agente_ia import (
    MAX_NOMBRE,
    MOVIMIENTOS_A_LA_VISTA,
    RUTA_MCP,
    TIPOS_DE_AGENTE,
    vence_a_datetime,
    vence_por_omision,
)
from .herramientas_comun import fecha

NOMBRE_EN_EL_CLIENTE = 'brian'
LLAVE_DE_EJEMPLO = 'PEGA_AQUI_LA_LLAVE'     # no es un secreto: el lugar donde va la llave en los ejemplos


def url_del_mcp(env):
    """La dirección del MCP de ESTA instalación (``web.base.url`` + ``/brian/mcp``)."""
    base = (env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')
    return f'{base}{RUTA_MCP}'


class AgenteIaPanel(models.TransientModel):
    _name = 'brian.agente.ia.panel'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'Pantalla de los agentes de IA'

    pausados = fields.Boolean('Agentes pausados', compute='_compute_panel')
    url_mcp = fields.Char('Dirección del MCP', compute='_compute_panel')
    comando_claude = fields.Char('Comando para Claude Code', compute='_compute_panel')
    ejemplo_json = fields.Text('Ejemplo de configuración', compute='_compute_panel')
    agente_ids = fields.Many2many('brian.agente.ia', 'brian_agente_ia_panel_activos_rel', compute='_compute_agentes',
                                  string='Agentes')
    desactivado_ids = fields.Many2many('brian.agente.ia', 'brian_agente_ia_panel_desactivados_rel',
                                       compute='_compute_agentes', string='Desactivados')
    hay_agentes = fields.Boolean(compute='_compute_agentes')
    hay_desactivados = fields.Boolean(compute='_compute_agentes')
    evento_ids = fields.Many2many('brian.agente.ia.evento', 'brian_agente_ia_panel_eventos_rel',
                                  compute='_compute_agentes', string='Últimos movimientos')

    @api.depends_context('uid')
    def _compute_display_name(self):
        for panel in self:
            panel.display_name = self.env._('Agentes de IA')

    @api.depends_context('uid')
    def _compute_panel(self):
        pausados = self.env['brian.agentes'].pausados()
        url = url_del_mcp(self.env)
        encabezado = f'Authorization: Bearer {LLAVE_DE_EJEMPLO}'
        ejemplo = json.dumps({'mcpServers': {NOMBRE_EN_EL_CLIENTE: {
            'type': 'http', 'url': url, 'headers': {'Authorization': f'Bearer {LLAVE_DE_EJEMPLO}'}}}}, indent=2)
        for panel in self:
            panel.pausados = pausados
            panel.url_mcp = url
            panel.comando_claude = (f'claude mcp add --transport http {NOMBRE_EN_EL_CLIENTE} {url} '
                                    f'--header "{encabezado}"')
            panel.ejemplo_json = ejemplo

    @api.depends_context('uid')
    def _compute_agentes(self):
        Ficha = self.env['brian.agente.ia']
        activos, desactivados = Ficha._activos(), Ficha._desactivados()
        movimientos = self.env['brian.agente.ia.evento'].search([], limit=MOVIMIENTOS_A_LA_VISTA)
        for panel in self:
            panel.agente_ids = activos
            panel.desactivado_ids = desactivados
            panel.hay_agentes = bool(activos)
            panel.hay_desactivados = bool(desactivados)
            panel.evento_ids = movimientos

    @api.model
    def action_abrir(self):
        """Menú Brian › Agentes de IA. Solo Gerencia y administración (y nunca un agente): el menú ya no se les ve, y
        esto lo comprueba otra vez en el servidor antes de tocar nada."""
        self._exigir_jefe()
        self.env['brian.agente.ia']._sincronizar()
        panel = self.create({})
        return {'type': 'ir.actions.act_window', 'name': self.env._('Agentes de IA'), 'res_model': self._name,
                'res_id': panel.id, 'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}

    def action_crear_agente(self):
        self._exigir_jefe()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Crear agente'),
                'res_model': 'brian.agente.ia.crear', 'view_mode': 'form', 'views': [(False, 'form')],
                'target': 'new'}

    def action_pausar(self):
        """El freno de emergencia: lo que ESCRIBE un agente se rechaza al instante; las consultas siguen."""
        self._exigir_jefe()
        Agentes = self.env['brian.agentes']
        if not Agentes.pausados():
            Agentes.poner_pausa(True)
            self.env['brian.agente.ia.evento']._anotar(
                'pausa', detalle=self.env._('Todos los agentes quedaron pausados: solo pueden consultar.'))

    def action_reanudar(self):
        """Reanudar es solo de Gerencia (es lo sensible: los agentes vuelven a escribir)."""
        self._exigir_jefe(solo_gerencia=True)
        Agentes = self.env['brian.agentes']
        if Agentes.pausados():
            Agentes.poner_pausa(False)
            self.env['brian.agente.ia.evento']._anotar(
                'reanudacion', detalle=self.env._('Los agentes volvieron a trabajar.'))


class AgenteIaCrear(models.TransientModel):
    _name = 'brian.agente.ia.crear'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'Crear un agente de IA y su llave'

    nombre = fields.Char('Nombre del agente', required=True,
                         help='Cómo lo vas a reconocer: «Grok Bot», «Muse», «Claude de Ventas»…')
    tipo = fields.Selection(TIPOS_DE_AGENTE, 'Tipo de agente', required=True, default='gerencia')
    vence = fields.Date('La llave vale hasta', required=True, default=lambda self: vence_por_omision(),
                        help='Como máximo un año. Cuando venza, el agente deja de entrar y se le renueva la llave.')

    def _nombre_limpio(self):
        nombre = ' '.join((self.nombre or '').split())
        if len(nombre) < 2:
            raise UserError(self.env._('Ponle un nombre al agente (por ejemplo «Grok Bot»).'))
        if len(nombre) > MAX_NOMBRE:
            raise UserError(self.env._('El nombre del agente es muy largo: máximo %s letras.', MAX_NOMBRE))
        repetido = self.env['brian.agente.ia'].search([('name', '=ilike', nombre)]).filtered(lambda f: f.user_id.active)
        if repetido:
            raise UserError(self.env._('Ya hay un agente que se llama «%s». Ponle otro nombre para no confundirlos.',
                                       nombre))
        return nombre

    def action_crear(self):
        """Crea el usuario técnico del agente y UNA llave de alcance «brian». Devuelve la ventana que la muestra una
        sola vez: la llave viaja en el contexto de esa acción y no se guarda en ningún lado."""
        self.ensure_one()
        self._exigir_jefe()
        nombre = self._nombre_limpio()
        tipo, dia = self.tipo, self.vence
        vence = vence_a_datetime(self.env, dia)
        Ficha = self.env['brian.agente.ia']
        usuario = Ficha._crear_usuario(nombre, tipo)
        llave = Ficha._generar_llave(usuario, self.env._('Llave de %s', nombre), vence)
        ficha = Ficha.sudo().create({'user_id': usuario.id})
        etiqueta = dict(self._fields['tipo'].selection)[tipo]
        detalle = self.env._('%s. Usuario %s. La llave vence el %s.', etiqueta, usuario.login, fecha(dia))
        self.env['brian.agente.ia.evento']._anotar('creado', ficha, detalle)
        self.unlink()
        return self.env['brian.agente.ia.llave']._mostrar(nombre, llave, dia)


class AgenteIaRenovar(models.TransientModel):
    _name = 'brian.agente.ia.renovar'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'Renovar la llave de un agente de IA'

    agente_id = fields.Many2one('brian.agente.ia', 'Agente', required=True, readonly=True, ondelete='cascade')
    vence = fields.Date('La llave nueva vale hasta', required=True, default=lambda self: vence_por_omision(),
                        help='Como máximo un año. La llave de ahora deja de servir en cuanto se crea la nueva.')

    def action_renovar(self):
        """Crea la llave nueva y revoca las viejas (todo o nada). La llave nueva se muestra una sola vez."""
        self.ensure_one()
        self._exigir_jefe()
        agente, dia = self.agente_id, self.vence
        llave = agente._renovar(dia)
        self.unlink()
        return self.env['brian.agente.ia.llave']._mostrar(agente.name, llave, dia)


class AgenteIaLlave(models.AbstractModel):
    """La llave recién creada: SOLO existe en el contexto de la acción que la muestra (sin tabla, sin ``create``)."""
    _name = 'brian.agente.ia.llave'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'La llave de un agente de IA (se ve una sola vez)'

    id = fields.Id()    # el formulario de un modelo abstracto necesita el campo ``id`` para el ``onchange``
    llave = fields.Char('Llave', readonly=True)
    agente = fields.Char('Agente', readonly=True)
    vence_texto = fields.Char('Vale hasta', readonly=True)
    url = fields.Char('Dirección del MCP', readonly=True)

    @api.model
    def _mostrar(self, nombre, llave, dia):
        """La acción que abre el formulario con la llave. Privado: solo lo llaman los asistentes, ya comprobados."""
        return {'type': 'ir.actions.act_window', 'name': self.env._('Llave de %s', nombre), 'res_model': self._name,
                'views': [(False, 'form')], 'target': 'new',
                'context': {'default_llave': llave, 'default_agente': nombre, 'default_vence_texto': fecha(dia),
                            'default_url': url_del_mcp(self.env)}}
