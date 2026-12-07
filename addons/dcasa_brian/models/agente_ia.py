"""Pantalla «Agentes de IA»: crear, ver y quitar agentes y sus llaves (pedido del dueño, 2026-12-07).

El dueño quiere usar agentes autónomos (Grok Bot, Muse, Claude u otros) dentro de la plataforma, con un perfil de
agente de gerencia o administración, y que **las llaves de los agentes las creen y quiten Gerencia y administración**.
Esta pantalla es la única forma de hacerlo sin tocar la base de datos. Ver docs/AGENTES_IA.md.

Reglas (las comprueba el SERVIDOR en cada método público; por RPC cualquiera podría llamarlos):

* Solo **Gerencia o administración** crean agentes, renuevan o quitan llaves y desactivan agentes. **Un agente nunca**:
  ni las suyas ni las de otro, aunque su usuario también tenga los grupos de Gerencia o de administración
  (``_exigir_jefe``). Reanudar a los agentes pausados es solo de Gerencia (``solo_gerencia``).
* La llave es **de alcance ``brian``** (``res.users.apikeys._generate('brian', ...)``): una llave global abriría toda la
  API de Odoo con los permisos del agente y el MCP la rechaza (``controllers/mcp.py``).
* La llave se muestra **una sola vez** (``brian.agente.ia.llave``: un modelo abstracto que la recibe por el contexto de
  la acción, igual que el asistente de llaves de Odoo). Nunca se escribe en un campo, en el chatter, en el registro de
  acciones, en los movimientos ni en un log: ``res.users.apikeys`` guarda solo su huella.
* Cada cosa que se hace queda en un libro que nadie edita ni borra (``brian.agente.ia.evento``): quién, cuándo y qué,
  sin secretos.
* «Desactivar» archiva el usuario y quita sus llaves; no se borra nada: la bitácora de Brian conserva lo que hizo.
"""
import functools
import re
import unicodedata
from datetime import datetime, time, timedelta

import pytz
from psycopg2 import IntegrityError

from odoo import SUPERUSER_ID, Command, api, fields, models
from odoo.addons.base.models.ir_model import MODULE_UNINSTALL_FLAG
from odoo.exceptions import AccessError, UserError

from .agentes import GRUPO_AGENTE
from .herramientas_comun import ZONA_PANAMA, fecha, hoy_en_panama

GERENCIA = 'sales_team.group_sale_manager'
ADMINISTRACION = 'base.group_system'
GRUPO_GERENCIA = 'dcasa_base.group_gerencia'

ALCANCE_LLAVE = 'brian'                 # la única llave que el MCP acepta de un agente
DIAS_POR_OMISION = 30                   # lo que vale una llave si no se dice otra cosa
DIAS_MAXIMO = 365                       # y lo máximo: un año
DOMINIO_TECNICO = 'agentes.invalid'     # ``.invalid`` está reservado: nunca es un correo de verdad
RUTA_MCP = '/brian/mcp'
MAX_NOMBRE = 60
MOVIMIENTOS_A_LA_VISTA = 15

TIPOS_DE_AGENTE = [
    ('gerencia', 'Agente de gerencia o administración'),
]
TIPOS_DE_FICHA = [*TIPOS_DE_AGENTE, ('basico', 'Agente de IA')]

TIPOS_DE_MOVIMIENTO = [
    ('creado', 'Agente creado'),
    ('renovada', 'Llave renovada'),
    ('quitada', 'Llave quitada'),
    ('desactivado', 'Agente desactivado'),
    ('pausa', 'Agentes pausados'),
    ('reanudacion', 'Agentes reanudados'),
]

_CLAVE_SISTEMA = 'brian_agente_ia_sistema'


def grupos_del_tipo(env, tipo):
    """Los grupos de Odoo de cada tipo de agente (uno que no exista no estorba).

    * Gerencia o administración: el grupo de agente de Brian (el que ya usa ``brian.agentes``) y el rol Gerencia. Lo
      que un agente nunca hace (confirmar pagos, descuentos por encima del tope, tocar el historial, escribirle a quien
      pidió «No contactar») lo cierra el servidor aunque tenga ese rol (``agentes.py``)."""
    xmlids = {'gerencia': (GRUPO_AGENTE, GRUPO_GERENCIA)}.get(tipo)
    if not xmlids:
        raise UserError(env._('Escoge el tipo de agente.'))
    grupos = env.ref('base.group_user')
    for xmlid in xmlids:
        grupo = env.ref(xmlid, raise_if_not_found=False)
        if grupo and grupo._name == 'res.groups':
            grupos |= grupo
    return grupos


def vence_a_datetime(env, dia):
    """La fecha escogida → el instante en que vence la llave: el final de ESE día en Panamá (UTC sin zona, como lo
    guarda Odoo). Desde hoy y hasta un año; fuera de eso, un mensaje claro."""
    hoy = hoy_en_panama()
    if not dia:
        raise UserError(env._('Pon hasta qué día vale la llave.'))
    if dia < hoy:
        raise UserError(env._('La llave no puede vencer antes de hoy.'))
    if dia > hoy + timedelta(days=DIAS_MAXIMO):
        raise UserError(env._('Una llave vale, como máximo, un año: hasta el %s.',
                              fecha(hoy + timedelta(days=DIAS_MAXIMO))))
    fin_del_dia = pytz.timezone(ZONA_PANAMA).localize(datetime.combine(dia, time(23, 59, 59)))
    return fin_del_dia.astimezone(pytz.utc).replace(tzinfo=None)


def inicio_de_hoy_utc():
    """Las 12 de la noche de hoy en Panamá, en UTC (el servidor guarda las fechas en UTC)."""
    inicio = pytz.timezone(ZONA_PANAMA).localize(datetime.combine(hoy_en_panama(), time.min))
    return inicio.astimezone(pytz.utc).replace(tzinfo=None)


def en_panama(momento):
    """Un instante guardado en UTC (sin zona) → la hora de Panamá."""
    return pytz.utc.localize(momento).astimezone(pytz.timezone(ZONA_PANAMA))


def vence_por_omision():
    return hoy_en_panama() + timedelta(days=DIAS_POR_OMISION)


def _sin_tildes(texto):
    return unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()


class AgenteIaAcceso(models.AbstractModel):
    """Quién maneja a los agentes: la regla que comparten la ficha, el libro, la pantalla y los asistentes."""
    _name = 'brian.agente.ia.acceso'
    _description = 'Quién maneja a los agentes de IA'

    @api.model
    def _exigir_jefe(self, solo_gerencia=False):
        """Gerencia o un administrador, y **nunca un agente** (aunque su usuario tenga esos grupos). Se mira al usuario
        de verdad (``self.env.user``), no el modo ``sudo``: un ``sudo()`` no abre la puerta."""
        usuario = self.env.user
        if usuario.id == SUPERUSER_ID:
            return usuario
        if usuario._brian_es_agente():
            raise AccessError(self.env._(
                'Un agente de IA no crea ni quita agentes ni llaves: eso lo hace una persona de Gerencia o un '
                'administrador.'))
        permitidos = (GERENCIA,) if solo_gerencia else (GERENCIA, ADMINISTRACION)
        if not any(usuario.has_group(grupo) for grupo in permitidos):
            raise AccessError(self.env._('Solo Gerencia puede reanudar a los agentes de IA.') if solo_gerencia
                              else self.env._('Solo Gerencia o un administrador manejan a los agentes de IA.'))
        return usuario

    def _check_access(self, operation):
        """Un agente no ve ni toca nada de esto, ni con los grupos de Gerencia (ACL y reglas ya limitan a los demás)."""
        if not self.env.su and self.env.user._brian_es_agente():
            return self, functools.partial(
                AccessError, self.env._('Un agente de IA no ve ni maneja a los agentes: eso es de Gerencia y '
                                        'administración.'))
        return super()._check_access(operation)


class AgenteIaEvento(models.Model):
    """El libro de la pantalla: quién hizo qué y cuándo. Nadie lo edita ni lo borra; sin secretos."""
    _name = 'brian.agente.ia.evento'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'Movimiento de los agentes de IA'
    _order = 'id desc'

    agente_id = fields.Many2one('brian.agente.ia', 'Agente', readonly=True, index=True, ondelete='set null')
    agente_nombre = fields.Char('Nombre del agente', readonly=True,
                                help='El nombre que tenía cuando pasó, por si después cambia o se quita.')
    tipo = fields.Selection(TIPOS_DE_MOVIMIENTO, 'Qué pasó', required=True, readonly=True, index=True)
    detalle = fields.Char('Detalle', readonly=True)

    @api.depends('tipo', 'agente_nombre')
    def _compute_display_name(self):
        etiquetas = dict(self._fields['tipo'].selection)
        for evento in self:
            evento.display_name = ' · '.join(filter(None, [etiquetas.get(evento.tipo), evento.agente_nombre]))

    @api.model
    def _anotar(self, tipo, agente=None, detalle=''):
        """Una línea del libro. Corre con ``sudo`` (nadie la escribe por RPC) pero a nombre de quien la hizo."""
        return self.sudo().with_context(**{_CLAVE_SISTEMA: True}).create({
            'tipo': tipo,
            'agente_id': agente.id if agente else False,
            'agente_nombre': agente.name if agente else False,
            'detalle': detalle,
        })

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get(_CLAVE_SISTEMA):
            raise AccessError(self.env._('El libro de los agentes de IA solo lo escribe el sistema.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(self.env._('El libro de los agentes de IA no se puede editar.'))

    def unlink(self):
        if self.env.context.get(MODULE_UNINSTALL_FLAG):
            return super().unlink()
        raise AccessError(self.env._('El libro de los agentes de IA no se puede borrar.'))


class AgenteIa(models.Model):
    """La ficha de un usuario agente: se crea con la pantalla (o sola, al abrirla, si alguien le dio el grupo de agente
    a mano). Todo lo que muestra se calcula al momento, así que nunca queda desactualizado."""
    _name = 'brian.agente.ia'
    _inherit = ['brian.agente.ia.acceso']
    _description = 'Agente de IA'
    _order = 'name, id'

    _user_unico = models.Constraint('UNIQUE(user_id)', 'Ese usuario ya tiene su ficha de agente.')

    user_id = fields.Many2one('res.users', 'Usuario del agente', required=True, ondelete='restrict', index=True,
                              readonly=True)
    name = fields.Char('Nombre', related='user_id.name', store=True, readonly=True)
    login = fields.Char('Correo técnico', related='user_id.login', readonly=True,
                        help='No es un correo de verdad: es el nombre con el que el sistema reconoce al agente.')
    user_activo = fields.Boolean('Activo', related='user_id.active', readonly=True)
    tipo = fields.Selection(TIPOS_DE_FICHA, 'Tipo', compute='_compute_tipo')
    estado_llave = fields.Selection(
        [('vigente', 'Con llave'), ('sin_llave', 'Sin llave'), ('global', 'Solo una llave global')],
        'Llave', compute='_compute_llaves')
    llaves_vigentes = fields.Integer('Llaves del MCP vigentes', compute='_compute_llaves')
    llaves_globales = fields.Integer('Llaves globales (no sirven)', compute='_compute_llaves')
    llave_vence = fields.Datetime('La llave vence', compute='_compute_llaves')
    llave_vence_dia = fields.Date('La llave vence', compute='_compute_llaves',
                                  help='El día (hora de Panamá) en que vence la llave: vale hasta el final de ese día.')
    ultima_accion = fields.Datetime('Última acción', compute='_compute_uso')
    acciones_hoy = fields.Integer('Acciones de hoy', compute='_compute_uso')
    esperan_confirmacion = fields.Integer('Esperan permiso', compute='_compute_uso')
    evento_ids = fields.One2many('brian.agente.ia.evento', 'agente_id', 'Movimientos', readonly=True)

    # ------------------------------------------------------------------
    # Lo que se ve (todo calculado al momento; nada se guarda de la llave)
    # ------------------------------------------------------------------

    @api.depends('user_id')
    def _compute_tipo(self):
        for ficha in self:
            usuario = ficha.user_id.sudo()
            if any(usuario.has_group(grupo) for grupo in (GERENCIA, ADMINISTRACION)):
                ficha.tipo = 'gerencia'
            else:
                ficha.tipo = 'basico'

    @api.depends('user_id')
    def _compute_llaves(self):
        ahora = fields.Datetime.now()
        llaves = self.env['res.users.apikeys'].sudo().search([('user_id', 'in', self.user_id.ids)])
        vigentes_de = {}
        for llave in llaves.filtered(lambda k: not k.expiration_date or k.expiration_date >= ahora):
            vigentes_de[llave.user_id.id] = vigentes_de.get(llave.user_id.id, llaves.browse()) | llave
        for ficha in self:
            vigentes = vigentes_de.get(ficha.user_id.id, llaves.browse())
            del_mcp = vigentes.filtered(lambda k: k.scope == ALCANCE_LLAVE)
            vencimientos = del_mcp.mapped('expiration_date')
            ficha.llaves_vigentes = len(del_mcp)
            ficha.llaves_globales = len(vigentes) - len(del_mcp)
            # Una llave sin vencimiento (la creó alguien a mano) deja la fecha vacía: la pantalla lo dice.
            ficha.llave_vence = max(vencimientos) if vencimientos and all(vencimientos) else False
            ficha.llave_vence_dia = en_panama(ficha.llave_vence).date() if ficha.llave_vence else False
            ficha.estado_llave = 'vigente' if del_mcp else ('global' if vigentes else 'sin_llave')

    @api.depends('user_id')
    def _compute_uso(self):
        Accion = self.env['brian.accion'].sudo()
        usuarios = self.user_id.ids
        ultimas = {u.id: cuando for u, cuando in Accion._read_group(
            [('usuario_id', 'in', usuarios)], ['usuario_id'], ['create_date:max'])}
        hoy = {u.id: n for u, n in Accion._read_group(
            [('usuario_id', 'in', usuarios), ('create_date', '>=', inicio_de_hoy_utc())], ['usuario_id'], ['__count'])}
        esperan = {u.id: n for u, n in Accion._read_group(
            [('usuario_id', 'in', usuarios), ('estado', '=', 'por_confirmar')], ['usuario_id'], ['__count'])}
        for ficha in self:
            ficha.ultima_accion = ultimas.get(ficha.user_id.id) or False
            ficha.acciones_hoy = hoy.get(ficha.user_id.id, 0)
            ficha.esperan_confirmacion = esperan.get(ficha.user_id.id, 0)

    # ------------------------------------------------------------------
    # Las fichas siguen a los usuarios agente
    # ------------------------------------------------------------------

    @api.model
    def _sincronizar(self):
        """Una ficha por cada usuario agente activo (si alguien le dio el grupo de agente a mano no se pierde de vista).
        Lo hace el sistema con ``sudo``: se llama ya comprobado que quien abre la pantalla es de Gerencia o
        administración."""
        grupos = self.env['res.groups']
        for xmlid in self.env['brian.agentes'].grupos_agente():
            grupo = self.env.ref(xmlid, raise_if_not_found=False)
            if grupo and grupo._name == 'res.groups':
                grupos |= grupo
        if not grupos:
            return self.browse()
        usuarios = self.env['res.users'].sudo().search([('all_group_ids', 'in', grupos.ids), ('share', '=', False)])
        con_ficha = self.sudo().with_context(active_test=False).search([('user_id', 'in', usuarios.ids)]).user_id
        for usuario in usuarios - con_ficha:
            try:
                with self.env.cr.savepoint():
                    self.sudo().create({'user_id': usuario.id})
            except IntegrityError:   # otra persona abrió la pantalla al mismo tiempo y ya la creó
                continue
        return self.sudo().search([('user_id', 'in', usuarios.ids)])

    @api.model
    def _activos(self):
        """Los agentes de ahora: usuario activo y todavía en un grupo de agente."""
        return self.search([]).filtered(lambda f: f.user_id.active and f.user_id.sudo()._brian_es_agente())

    @api.model
    def _desactivados(self):
        return self.search([]).filtered(lambda f: not f.user_id.active)

    # ------------------------------------------------------------------
    # Crear el usuario técnico del agente y generar llaves (privado: lo usan los asistentes ya comprobados)
    # ------------------------------------------------------------------

    @api.model
    def _login_libre(self, nombre):
        base = re.sub(r'[^a-z0-9]+', '-', _sin_tildes(nombre).lower()).strip('-')[:40] or 'agente'
        Usuarios = self.env['res.users'].sudo().with_context(active_test=False)
        candidato, n = f'agente-{base}@{DOMINIO_TECNICO}', 1
        while Usuarios.search_count([('login', '=', candidato)]):
            n += 1
            candidato = f'agente-{base}-{n}@{DOMINIO_TECNICO}'
        return candidato

    @api.model
    def _crear_usuario(self, nombre, tipo):
        """El usuario interno técnico: sin acceso a la web (sin contraseña), sin correo de verdad, con los grupos de su
        tipo y los avisos dentro de Odoo. Con ``sudo``, pero a nombre de quien lo crea."""
        grupos = grupos_del_tipo(self.env, tipo)
        contexto = {'no_reset_password': True, 'tracking_disable': True, 'mail_create_nolog': True,
                    'mail_create_nosubscribe': True, 'mail_notrack': True}
        usuario = self.env['res.users'].sudo().with_context(**contexto).create({
            'name': nombre,
            'login': self._login_libre(nombre),
            'group_ids': [Command.set(grupos.ids)],
            'notification_type': 'inbox',
            'tz': ZONA_PANAMA,
        })
        return usuario

    @api.model
    def _generar_llave(self, usuario, nombre_de_la_llave, vence):
        """La llave del agente, de alcance ``brian``. Devuelve el texto de la llave: quien llama lo muestra una sola
        vez y no lo guarda en ningún lado."""
        return self.env['res.users.apikeys'].with_user(usuario).sudo()._generate(
            ALCANCE_LLAVE, nombre_de_la_llave, vence)

    def _quitar_llaves(self):
        """Quita TODAS las llaves del agente (también las globales, que de todos modos el MCP no acepta). Devuelve
        cuántas."""
        self.ensure_one()
        llaves = self.env['res.users.apikeys'].sudo().search([('user_id', '=', self.user_id.id)])
        total = len(llaves)
        llaves._remove()
        return total

    def _proteger(self):
        """Ni el administrador principal, ni OdooBot, ni uno mismo, ni (salvo otro administrador) un administrador."""
        self.ensure_one()
        usuario = self.user_id.sudo()
        protegidos = self.env['res.users']
        for xmlid in ('base.user_admin', 'base.user_root'):
            protegidos |= self.env.ref(xmlid, raise_if_not_found=False) or self.env['res.users']
        if usuario in protegidos:
            raise UserError(self.env._('Al administrador principal no lo toco: ni su acceso ni sus llaves. Si hace '
                                       'falta, lo cambia una persona desde Ajustes.'))
        if usuario == self.env.user:
            raise UserError(self.env._('No puedes cambiar tu propio usuario desde aquí. Pídeselo a otra persona.'))
        if usuario.has_group(ADMINISTRACION) and not self.env.user.has_group(ADMINISTRACION):
            raise UserError(self.env._('%s es administrador: solo otro administrador puede cambiar su llave.',
                                       usuario.name))
        return usuario

    def _usuario_para_llave(self):
        """El usuario al que se le puede dar o quitar una llave: activo y todavía agente."""
        usuario = self._proteger()
        if not usuario.active:
            raise UserError(self.env._('%s está desactivado: ya no tiene llaves.', usuario.name))
        if not usuario._brian_es_agente():
            raise UserError(self.env._('%s ya no es un agente de IA.', usuario.name))
        return usuario

    def _renovar(self, dia):
        """Llave nueva y se van las viejas, todo o nada. ``dia``: hasta cuándo vale. Devuelve la llave nueva (quien
        llama la muestra una sola vez)."""
        self.ensure_one()
        vence = vence_a_datetime(self.env, dia)
        usuario = self._usuario_para_llave()
        viejas = self.env['res.users.apikeys'].sudo().search([('user_id', '=', usuario.id)])
        total = len(viejas)
        llave = self._generar_llave(
            usuario, self.env._('Llave de %s (renovada el %s)', self.name, fecha(hoy_en_panama())), vence)
        viejas._remove()
        self.env['brian.agente.ia.evento']._anotar(
            'renovada', self, self.env._('Llave nueva, vence el %s. Se quitaron %s llaves anteriores.',
                                         fecha(dia), total))
        return llave

    # ------------------------------------------------------------------
    # Los botones de cada agente
    # ------------------------------------------------------------------

    def action_ver(self):
        """Al tocar la tarjeta de un agente: su ficha, solo para mirar (con los botones de abajo)."""
        self.ensure_one()
        self._exigir_jefe()
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'views': [(self.env.ref('dcasa_brian.vista_agente_ia_form').id, 'form')],
                'target': 'new'}

    def action_renovar_llave(self):
        """Abre el asistente que pide hasta cuándo vale la llave nueva."""
        self.ensure_one()
        self._exigir_jefe()
        self._usuario_para_llave()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Renovar la llave de %s', self.name),
                'res_model': 'brian.agente.ia.renovar', 'view_mode': 'form', 'target': 'new',
                'context': {'default_agente_id': self.id}}

    def action_quitar_llaves(self):
        """«Quitar llave»: el agente deja de poder entrar al instante. El usuario sigue (para el historial)."""
        self.ensure_one()
        self._exigir_jefe()
        usuario = self._proteger()
        total = self._quitar_llaves()
        self.env['brian.agente.ia.evento']._anotar(
            'quitada', self, self.env._('Se quitaron %s llaves.', total))
        mensaje = (self.env._('Listo: %s ya no puede entrar. Se quitó su llave.', usuario.name) if total
                   else self.env._('%s no tenía llaves.', usuario.name))
        return self._aviso(mensaje)

    def action_desactivar(self):
        """«Desactivar agente»: se archiva el usuario y se quitan sus llaves. No se borra: queda lo que hizo."""
        self.ensure_one()
        self._exigir_jefe()
        usuario = self._proteger()
        total = self._quitar_llaves()
        usuario.write({'active': False})
        self.env['brian.agente.ia.evento']._anotar(
            'desactivado', self, self.env._('Usuario archivado. Se quitaron %s llaves.', total))
        return self._aviso(self.env._('Listo: %s quedó desactivado. Su historial se conserva.', usuario.name))

    def _aviso(self, mensaje):
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': self.env._('Agentes de IA'), 'message': mensaje, 'type': 'success', 'sticky': False,
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}
