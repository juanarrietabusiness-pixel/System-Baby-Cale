"""Lugares a donde no enviamos (Envíos › Lugares a donde no enviamos; pedido del dueño, 2026-12-30): «no quiero poner
en el código vetar tal lugar, quiero que se habilite la opción de vetar ciertos lugares en las tarifas de envíos».

* Gerencia y los administradores vetan una provincia, un distrito, un corregimiento o un lugar puntual (una barriada,
  una isla). Todo el equipo puede verlos. Un veto no se borra: se apaga (queda quién y cuándo en su historial).
* ``alcance``: «No enviamos de ninguna forma» o «A domicilio no, por la agencia sí».
* **Una sola fuente de verdad.** La lista «A donde no enviamos» de Ajustes de Juan y la herramienta
  ``cambiar_envio_por_agencia`` leen y escriben ESTOS registros (``_lista`` y ``_poner_lista``).
* Quién lo hace cumplir: la tarjeta del lugar (sin precio), la cotización (``sale.order._dcasa_lugar_vetado``), la
  tienda, el enlace del mapa y el asistente. Cómo se reconoce un lugar: ``motor/vetos.py``.
* Un agente de IA no cambia vetos, ni con permiso: lo decide una persona.
"""
from lxml import etree

from odoo import api, fields, models, tools
from odoo.exceptions import AccessError, UserError, ValidationError

from ..motor import vetos
from .lugar import es_gerencia

NIVELES = [('provincia', 'Una provincia entera'), ('distrito', 'Un distrito entero'),
           ('corregimiento', 'Un corregimiento'), ('lugar', 'Un lugar puntual (barriada, isla…)')]
ALCANCES = [('todo', 'No enviamos de ninguna forma'), ('domicilio', 'A domicilio no, por la agencia sí')]
MAX_NOMBRE = 60
CAMPOS_QUE_CUENTAN = ('name', 'alias', 'nivel', 'alcance', 'corr', 'dist', 'prov', 'lugar_id', 'active')
_CONOCIDOS = {}         # base de datos → (Indice, Conocidos): se rehace cuando cambia la tabla de lugares


def limpio(texto):
    return ' '.join(str(texto or '').split())


class EnvioVeto(models.Model):
    _name = 'dcasa.envio.veto'
    _description = 'Lugar a donde no enviamos'
    _inherit = ['mail.thread']
    _order = 'id'

    name = fields.Char('Lugar', required=True, tracking=True,
                       help='Como lo dice la gente: «Darién», «Chepo», «Isla Grande». Da igual con o sin tildes.')
    nivel = fields.Selection(NIVELES, 'Qué se veta', required=True, default='lugar', tracking=True)
    lugar_id = fields.Many2one(
        'dcasa.envio.lugar', 'Buscarlo en la tabla', ondelete='set null',
        help='Escoja un lugar de la tabla y se llenan solos el nombre, el corregimiento, el distrito y la provincia.')
    alias = fields.Text('Otros nombres', tracking=True, help='Como también lo dicen, uno por renglón.')
    corr = fields.Char('Corregimiento', tracking=True)
    dist = fields.Char('Distrito', tracking=True,
                       help='Dónde queda. Sirve para no confundirlo con otro lugar que se llame igual.')
    prov = fields.Char('Provincia', tracking=True)
    alcance = fields.Selection(ALCANCES, 'Cómo queda', required=True, default='todo', tracking=True)
    motivo = fields.Char('Motivo (interno)', tracking=True, help='Solo lo ve el equipo. A la clienta nunca se le dice.')
    active = fields.Boolean('Vetado', default=True, tracking=True, help='Apagado: ya se envía ahí como siempre.')
    donde_txt = fields.Char('Dónde queda', compute='_compute_donde_txt')
    alcanza_txt = fields.Char('En la tabla de lugares', compute='_compute_alcanza_txt')

    @api.depends('corr', 'dist', 'prov', 'nivel')
    def _compute_donde_txt(self):
        for veto in self:
            partes = {'provincia': (), 'distrito': (veto.prov,), 'corregimiento': (veto.dist, veto.prov)}.get(
                veto.nivel, (veto.corr, veto.dist, veto.prov))
            veto.donde_txt = ', '.join(p for p in partes if p) or False

    @api.depends('name', 'alias', 'nivel', 'corr', 'dist', 'prov', 'lugar_id')
    def _compute_alcanza_txt(self):
        """Lo que el veto alcanza en la tabla: para que quien lo pone vea si lo escribió bien."""
        indice, ids = self.env['dcasa.envio.lugar'].sudo()._indice()
        for veto in self:
            if not veto.name or not veto.nivel:
                veto.alcanza_txt = False
                continue
            cuantos = sum(1 for lugar, ident in zip(indice.lugares, ids, strict=True)
                          if vetos.de_un_lugar(dict(lugar, lugar_id=ident), [veto._como_motor()]))
            if cuantos:
                veto.alcanza_txt = self.env._('Alcanza %s de los lugares de la tabla.', cuantos) if cuantos > 1 \
                    else self.env._('Alcanza 1 lugar de la tabla.')
            else:
                veto.alcanza_txt = self.env._('No está en la tabla: se reconoce cuando la clienta lo escriba así.')

    @api.onchange('lugar_id', 'nivel')
    def _onchange_lugar(self):
        if self.lugar_id:
            self.update({c: v for c, v in self._valores_del_lugar(self.lugar_id, self.nivel).items()
                         if c != 'lugar_id'})

    @api.constrains('name', 'nivel', 'corr', 'dist', 'prov')
    def _check_nombre(self):
        for veto in self:
            if not vetos.clave(veto.name) or len(veto.name) > MAX_NOMBRE:
                raise ValidationError(self.env._('Escriba el nombre del lugar (hasta %s letras).', MAX_NOMBRE))

    @api.constrains(*CAMPOS_QUE_CUENTAN)
    def _check_repetido(self):
        for veto in self.filtered('active'):
            igual = self._iguales(veto) - veto
            if igual:
                raise ValidationError(self.env._('«%s» ya está en la lista: cámbielo ahí.', igual[0].name))

    def _iguales(self, veto, inactivos=False):
        """Los vetos del mismo nivel, nombre y zona que ``veto`` (un registro o sus valores)."""
        def llave(v):
            return tuple(vetos.clave(v[c]) if c != 'nivel' else v[c] for c in ('nivel', 'name', 'corr', 'dist', 'prov'))
        buscado = llave(veto)
        return self.sudo().with_context(active_test=not inactivos).search([]).filtered(lambda v: llave(v) == buscado)

    # --- Quién puede qué ----------------------------------------------------------------------------------------------
    @api.model
    def _exigir_persona_de_gerencia(self):
        if self.env.su:
            return
        if self.env.user._brian_es_agente():
            raise AccessError(self.env._('A dónde no enviamos lo decide una persona, no un agente de IA.'))
        if not es_gerencia(self.env):
            raise AccessError(self.env._('Solo Gerencia y los administradores cambian a dónde no enviamos.'))

    @api.model
    def get_view(self, view_id=None, view_type='form', **options):
        """A quien no es Gerencia no se le ofrece «Nuevo», editar ni borrar."""
        resultado = super().get_view(view_id, view_type, **options)
        if view_type in ('list', 'form', 'kanban') and not es_gerencia(self.env):
            nodo = etree.fromstring(resultado['arch'])
            for atributo in ('create', 'edit', 'delete'):
                nodo.set(atributo, '0')
            resultado = dict(resultado, arch=etree.tostring(nodo, encoding='unicode'))
        return resultado

    @api.model_create_multi
    def create(self, vals_list):
        self._exigir_persona_de_gerencia()
        registros = super().create([self._completar(vals) for vals in vals_list])
        self._al_dia()
        return registros

    def write(self, vals):
        if set(vals) & {*CAMPOS_QUE_CUENTAN, 'motivo'}:
            self._exigir_persona_de_gerencia()
        if 'name' in vals:
            vals = dict(vals, name=limpio(vals['name']))
        resultado = super().write(vals)
        if set(vals) & set(CAMPOS_QUE_CUENTAN):
            self._al_dia()
        return resultado

    def unlink(self):
        raise UserError(self.env._('Un veto no se borra: apáguelo, y queda quién lo puso y quién lo quitó.'))

    @api.model
    def _al_dia(self):
        self.env.registry.clear_cache()
        self.env['dcasa.envio.lugar'].invalidate_model(['veto_txt', 'precio_envio', 'precio_envio_txt', 'tarifa_base',
                                                        'cargos_txt', 'cotizar_aparte'], flush=False)

    def action_quitar(self):
        """«Ya enviamos aquí»."""
        self.write({'active': False})
        return True

    def action_poner(self):
        """«Volver a vetar»."""
        self.write({'active': True})
        return True

    # --- Alta ---------------------------------------------------------------------------------------------------------
    @api.model
    def _valores_del_lugar(self, lugar, nivel=None):
        """Los valores de un veto para un lugar de la tabla (o para su distrito o su provincia, según ``nivel``)."""
        nivel = nivel or ('corregimiento' if lugar.tipo == 'corregimiento' else 'lugar')
        corr = lugar.corr or (lugar.name if lugar.tipo == 'corregimiento' else '')
        base = {'nivel': nivel, 'lugar_id': lugar.id, 'corr': False, 'dist': False, 'prov': lugar.prov or False,
                'alias': False}
        if nivel == 'provincia':
            return dict(base, name=lugar.prov or '', prov=False)
        if nivel == 'distrito':
            return dict(base, name=lugar.dist or '')
        if nivel == 'corregimiento':
            return dict(base, name=corr or '', dist=lugar.dist or False)
        return dict(base, name=lugar.name, corr=corr or False, dist=lugar.dist or False, alias=lugar.alias or False)

    @api.model
    def _completar(self, vals):
        """El nombre como está en la tabla y, si allí solo hay uno así, su distrito y su provincia."""
        vals = dict(vals, name=limpio(vals.get('name') or self.env.context.get('default_name')))
        nivel, llave = vals.get('nivel') or 'lugar', vetos.clave(vals['name'])
        if nivel == 'provincia':
            vals.update(corr=False, dist=False, prov=False)
            propio = next((p for p in vetos.PROVINCIAS if vetos.clave(p) == llave), None)
            return dict(vals, name=propio or vals['name'])
        if nivel == 'lugar' or vals.get('lugar_id') or vals.get('dist') or vals.get('prov'):
            return vals
        campo = {'distrito': 'dist', 'corregimiento': 'corr'}[nivel]
        indice, _ids = self.env['dcasa.envio.lugar'].sudo()._indice()
        zonas = {(lugar[campo], lugar['dist'], lugar['prov']) for lugar in indice.lugares
                 if vetos.clave(lugar[campo]) == llave}
        if len(zonas) == 1:
            nombre, dist, prov = zonas.pop()
            vals.update(name=nombre, prov=prov or False, dist=dist if nivel == 'corregimiento' else False)
        return vals

    @api.model
    def _vetar(self, valores):
        """Pone un veto con esos valores: si ya había uno igual (apagado o con otro alcance), ese mismo."""
        valores = self._completar(dict(valores, alcance=valores.get('alcance') or 'todo'))
        igual = self._iguales({'corr': False, 'dist': False, 'prov': False, 'nivel': 'lugar', **valores},
                              inactivos=True)[:1]
        if not igual:
            return self.create(valores)
        cambios = {c: v for c, v in (('active', True), ('alcance', valores['alcance']),
                                     ('motivo', valores.get('motivo') or igual.motivo)) if igual[c] != v}
        igual = igual.with_env(self.env)
        if cambios:
            igual.write(cambios)
        return igual

    # --- Lo que leen los demás ----------------------------------------------------------------------------------------
    def _como_motor(self):
        self.ensure_one()
        return {'id': self._origin.id or 0, 'nombre': self.name or '', 'nivel': self.nivel, 'alcance': self.alcance,
                'alias': tuple(a.strip() for a in (self.alias or '').splitlines() if a.strip()),
                'corr': self.corr or '', 'dist': self.dist or '', 'prov': self.prov or '',
                'lugar_id': self.lugar_id.id if self.nivel == 'lugar' else False}

    @api.model
    @tools.ormcache()
    def _activos(self):
        """Los vetos vigentes con la forma del motor (se recuerdan hasta que alguno cambie). Nunca los apagados, aunque
        quien pregunte esté mirando lo archivado."""
        return tuple(veto._como_motor() for veto in self.sudo().with_context(active_test=True).search([]))

    @api.model
    def _conocidos(self):
        indice, _ids = self.env['dcasa.envio.lugar'].sudo()._indice()
        guardado = _CONOCIDOS.get(self.env.cr.dbname)
        if not guardado or guardado[0] is not indice:
            guardado = _CONOCIDOS[self.env.cr.dbname] = (indice, vetos.Conocidos(indice.lugares))
        return guardado[1]

    @api.model
    def _de_un_lugar(self, donde, lugar_id=None):
        """Los vetos que alcanzan a un lugar con su zona conocida (``motor/vetos.py``, ``de_un_lugar``)."""
        activos = self._activos()
        return vetos.de_un_lugar(dict(donde, lugar_id=lugar_id or donde.get('lugar_id')), activos) if activos else []

    @api.model
    def _de_un_texto(self, texto, estricto=False, dist='', prov=''):
        """Los vetos que nombra un texto (``motor/vetos.py``, ``de_un_texto``)."""
        activos = self._activos()
        return vetos.de_un_texto(texto, activos, self._conocidos(), estricto, dist, prov) if activos else []

    @staticmethod
    def _corto(encontrados):
        """Lo que viaja con la tarjeta de un lugar: ``{'nombre', 'alcance'}`` del veto que manda, o ``None``. Sin el
        motivo, que es interno."""
        return {'nombre': encontrados[0]['nombre'], 'alcance': encontrados[0]['alcance']} if encontrados else None

    # --- La lista de texto de Ajustes de Juan -------------------------------------------------------------------------
    @api.model
    def _lista(self):
        """Los nombres de los lugares a donde no se envía de ninguna forma, sin repetir."""
        nombres = {}
        for veto in self._activos():
            if veto['alcance'] == vetos.TODO:
                nombres.setdefault(vetos.clave(veto['nombre']), veto['nombre'])
        return list(nombres.values())

    @api.model
    def _nivel_del_nombre(self, nombre):
        """Qué es un nombre escrito a secas: una provincia, un distrito o un corregimiento de la tabla, o un lugar."""
        llave, conocidos = vetos.clave(nombre), self._conocidos()
        if llave in conocidos.provincias:
            return 'provincia'
        return 'distrito' if llave in conocidos.distritos else \
            'corregimiento' if len(conocidos.corregimientos.get(llave) or ()) == 1 else 'lugar'

    @api.model
    def _poner_lista(self, nombres):
        """Deja como «de ninguna forma» exactamente esos nombres: enciende o crea los que falten y apaga los que
        sobren. Los de «por la agencia sí» que no se nombran se quedan como están."""
        pedidos = {vetos.clave(n): limpio(n) for n in nombres if vetos.clave(n)}
        todos = self.with_context(active_test=False).search([])
        todos.filtered(lambda v: v.active and v.alcance == 'todo' and vetos.clave(v.name) not in pedidos).write(
            {'active': False})
        for llave, nombre in pedidos.items():
            suyos = todos.filtered(lambda v, llave=llave: vetos.clave(v.name) == llave)
            if suyos.filtered(lambda v: v.active and v.alcance == 'todo'):
                continue
            cual = suyos.filtered('active') or suyos[-1:]
            if cual:
                cual.write({'active': True, 'alcance': 'todo'})
            else:
                self.create({'name': nombre, 'nivel': self._nivel_del_nombre(nombre), 'alcance': 'todo'})
        return True
