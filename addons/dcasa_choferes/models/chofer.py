"""La ficha del chofer: quién es y con qué entra a ``/choferes`` (su celular y un PIN). NO es un usuario de Odoo.

Un chofer no tiene correo, ni clave, ni permisos en el panel: solo esta ficha y una sesión de ``/choferes``. Eso deja
fuera, por construcción, todo lo que el panel enseña (facturas, chats, ventas, el saldo de nadie): el chofer solo
llega a las rutas de ``controllers/main.py``, que solo devuelven lo de ``motor/reglas.py``.

El PIN sigue el patrón de ``/socios`` (``dcasa_socios``): seis números, derivados con PBKDF2-SHA256 y una sal por
ficha, a los que antes se les antepone la pimienta ``DCASA_PIN_PEPPER`` (una variable de entorno que vive fuera de la
base y que **no se rota nunca**: cambiarla dejaría a todos sin poder entrar). El PIN no se guarda en claro. Gerencia
le dicta uno temporal («Dar un PIN nuevo») y el chofer elige el suyo al entrar. Cinco fallos seguidos lo bloquean 15
minutos; diez, un día (los mismos escalones de los socios). Suspenderlo corta su sesión en la siguiente petición.
"""
import hashlib
import logging
import secrets

from odoo import api, fields, models
from odoo.addons.dcasa_socios.models import reglas as R
from odoo.addons.dcasa_socios.models.res_partner import PIN_CRYPT
from odoo.exceptions import AccessError, ConcurrencyError, ValidationError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from ..motor import reglas

_logger = logging.getLogger(__name__)

ESTADOS_CHOFER = [('activo', 'Activo'), ('suspendido', 'Suspendido')]
# Lo que solo escribe el sistema (el login y los botones de Gerencia, con sudo): ni a mano ni por RPC.
SOLO_EL_SISTEMA = frozenset({'pin_hash', 'pin_cambiado_en', 'pin_temporal', 'intentos_fallidos', 'bloqueado_hasta',
                             'ultimo_fallo_en', 'estado'})


def exigir_gerencia(env):
    """Corta antes de cualquier ``sudo()`` si quien llama no es Gerencia ni administrador (el superusuario pasa)."""
    if not env.su and not env.user._dcasa_es_gerencia():
        raise AccessError(env._('Dar de alta a un chofer, cambiarle el PIN o suspenderlo es de Gerencia.'))


class DcasaChofer(models.Model):
    _name = 'dcasa.chofer'
    _description = 'Chofer (entra con celular y PIN, sin usuario de Odoo)'
    _inherit = ['mail.thread']
    _order = 'name, id'
    _rec_name = 'name'

    name = fields.Char('Nombre', required=True, tracking=True)
    celular = fields.Char('Celular', required=True, copy=False, index=True, tracking=True,
                          help='Ocho dígitos de Panamá. Es con lo que entra a /choferes, junto con su PIN: un celular, '
                               'un chofer.')
    estado = fields.Selection(ESTADOS_CHOFER, string='Estado', default='activo', required=True, readonly=True,
                              copy=False, tracking=True)
    active = fields.Boolean(default=True)
    pin_hash = fields.Char(copy=False, groups='base.group_system')
    pin_cambiado_en = fields.Datetime(readonly=True, copy=False)
    pin_temporal = fields.Boolean(readonly=True, copy=False,
                                  help='Gerencia le dictó un PIN: el chofer elige uno nuevo al entrar.')
    intentos_fallidos = fields.Integer(readonly=True, copy=False)
    bloqueado_hasta = fields.Datetime('Bloqueado hasta', readonly=True, copy=False)
    ultimo_fallo_en = fields.Datetime(readonly=True, copy=False)
    tiene_pin = fields.Boolean('Ya tiene PIN', compute='_compute_tiene_pin')
    entrega_ids = fields.One2many('dcasa.chofer.entrega', 'chofer_id', string='Entregas')
    tomadas = fields.Integer('Pedidos que lleva ahora', compute='_compute_tomadas')
    # Cómo prefiere ver «Disponibles» en su celular (lo escoge él en su pantalla; vacío = lo de entrada: en lista y
    # con el orden que puso Gerencia). No es un permiso ni cambia QUÉ ve: solo cómo se acomoda.
    vista_lista = fields.Char('Vista que prefiere', readonly=True, copy=False)
    orden_propio = fields.Char('Orden que prefiere', readonly=True, copy=False)

    _celular_unico = models.Constraint('UNIQUE(celular)', 'Ese celular ya es de otro chofer: un celular, un chofer.')

    # ------------------------------------------------------------------------
    # Cómputos y validaciones
    # ------------------------------------------------------------------------

    def _compute_tiene_pin(self):
        for chofer, con_pin in zip(self, self.sudo().mapped(lambda c: bool(c.pin_hash)), strict=True):
            chofer.tiene_pin = con_pin

    def _compute_tomadas(self):
        grupos = self.env['dcasa.chofer.entrega'].sudo()._read_group(
            [('chofer_id', 'in', self.ids), ('estado', '=', 'tomada')], ['chofer_id'], ['__count'])
        cuentas = {chofer.id: cuantas for chofer, cuantas in grupos}
        for chofer in self:
            chofer.tomadas = cuentas.get(chofer.id, 0)

    @api.constrains('celular')
    def _check_celular(self):
        for chofer in self:
            if not R.celular_valido(chofer.celular):
                raise ValidationError(self.env._('Ese celular no parece de Panamá. Son 8 números, como 6000-1234.'))

    @api.model
    def _normalizar(self, vals):
        if 'celular' in vals:
            # Lo que no se puede leer como celular se deja tal cual: la validación lo rechaza con su mensaje.
            vals['celular'] = (R.celular_normal(vals['celular']) or vals['celular']) if vals['celular'] else False
        if 'name' in vals and isinstance(vals['name'], str):
            vals['name'] = ' '.join(vals['name'].split())

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._normalizar(vals)
            if not self.env.su and SOLO_EL_SISTEMA.intersection(vals):
                raise AccessError(self.env._('El PIN, el candado y el estado de un chofer no se escriben a mano: '
                                             'usa los botones de su ficha.'))
        primero = not self.sudo().with_context(active_test=False).search_count([], limit=1)
        choferes = super().create(vals_list)
        if primero and choferes:
            # Con el primer chofer empieza «Listo en bodega»: lo que ya se despachó antes no se ofrece como pendiente.
            self.env['dcasa.chofer.ajustes'].sudo().search([], order='id', limit=1).listo_en_bodega_desde = \
                fields.Datetime.now()
        return choferes

    def write(self, vals):
        self._normalizar(vals)
        if not self.env.su and SOLO_EL_SISTEMA.intersection(vals):
            raise AccessError(self.env._('El PIN, el candado y el estado de un chofer no se escriben a mano: '
                                         'usa los botones de su ficha.'))
        return super().write(vals)

    def _preferencias(self, vista=None, orden=None):
        """``(vista, orden)`` con que este chofer ve «Disponibles». Si llega una elección nueva que sirve (la tocó en
        su pantalla), se guarda en su ficha para la próxima vez y en sus otros celulares; lo que no sirve se ignora."""
        self.ensure_one()
        chofer = self.sudo()
        cambios = {}
        if vista in dict(reglas.VISTAS_DEL_CHOFER) and vista != reglas.vista_del_chofer(chofer.vista_lista):
            cambios['vista_lista'] = vista
        if orden in dict(reglas.ORDENES_DEL_CHOFER) and orden != reglas.eleccion_de_orden(chofer.orden_propio):
            cambios['orden_propio'] = orden
        if cambios:
            chofer.with_context(tracking_disable=True).write(cambios)
        return reglas.vista_del_chofer(chofer.vista_lista), reglas.eleccion_de_orden(chofer.orden_propio)

    # ------------------------------------------------------------------------
    # Entrar
    # ------------------------------------------------------------------------

    @api.model
    def _por_celular(self, celular):
        """El chofer de ese celular (con ``sudo``; archivados también) o vacío."""
        normal = R.celular_normal(celular if isinstance(celular, str) else '')
        if not R.celular_valido(normal):
            return self.browse()
        return self.sudo().with_context(active_test=False).search([('celular', '=', normal)], limit=1)

    def _pimienta(self):
        return self.env['res.partner']._dcasa_pimienta()

    def _guardar_pin(self, pin, temporal=False):
        """Guarda el PIN (derivado, con la pimienta) y limpia el candado. El PIN nunca se guarda en claro."""
        self.ensure_one()
        self.sudo().write({
            'pin_hash': PIN_CRYPT.hash(pin + self._pimienta()),
            'pin_cambiado_en': fields.Datetime.now(),
            'pin_temporal': temporal,
            'intentos_fallidos': 0,
            'bloqueado_hasta': False,
            'ultimo_fallo_en': False,
        })

    def _pin_correcto(self, pin):
        self.ensure_one()
        guardado = self.sudo().pin_hash
        return bool(guardado) and isinstance(pin, str) and PIN_CRYPT.verify(pin + self._pimienta(), guardado)

    @api.model
    def _pin_de_mentira(self):
        """Gasta lo mismo que comprobar un PIN de verdad (el celular no existe, no tiene PIN o está bloqueado): así no
        se sabe quién es chofer midiendo cuánto tarda la respuesta."""
        PIN_CRYPT.dummy_verify()

    def _bloqueado(self):
        self.ensure_one()
        return R.sigue_bloqueada(self.sudo().bloqueado_hasta, fields.Datetime.now())

    def _registrar_fallo(self, ahora=None):
        """Un PIN equivocado (la cuenta de fallos se borra sola tras un día sin fallar:
        ``reglas.fallos_que_cuentan``)."""
        self.ensure_one()
        ficha = self.sudo()
        ahora = ahora or fields.Datetime.now()
        de_antes = R.fallos_que_cuentan(ficha.intentos_fallidos, ficha.ultimo_fallo_en, ficha.bloqueado_hasta, ahora)
        fallos = de_antes + 1
        ficha.write({
            'intentos_fallidos': fallos,
            'ultimo_fallo_en': ahora,
            'bloqueado_hasta': R.bloqueo_tras(fallos, ahora) or (ficha.bloqueado_hasta if de_antes else False),
        })

    def _desbloquear(self):
        self.sudo().write({'intentos_fallidos': 0, 'bloqueado_hasta': False, 'ultimo_fallo_en': False})

    def _huella(self):
        """Lo que guarda la sesión: si el PIN cambia, las sesiones viejas dejan de valer. Sale del hash guardado (que
        trae su sal y cambia con cada PIN nuevo, aunque dos cambios caigan en el mismo segundo); la sesión no guarda
        el hash, solo un resumen corto."""
        self.ensure_one()
        return hashlib.sha256((self.sudo().pin_hash or '').encode()).hexdigest()[:20]

    def _puede_entrar(self):
        """¿Su ficha sirve para tener sesión? Activa, no archivada y con PIN."""
        self.ensure_one()
        ficha = self.sudo()
        return bool(ficha.active and ficha.estado == 'activo' and ficha.pin_hash)

    # ------------------------------------------------------------------------
    # Botones de Gerencia
    # ------------------------------------------------------------------------

    def _rastro(self, texto):
        """Una nota interna en la ficha, a nombre de quien hizo la acción (nunca el PIN)."""
        self.ensure_one()
        self.sudo().message_post(body=texto, message_type='comment', subtype_xmlid='mail.mt_note',
                                 author_id=self.env.user.partner_id.id)

    def action_reiniciar_pin(self):
        """Gerencia le dicta un PIN temporal; el chofer elige uno nuevo al entrar. Solo Gerencia: con el PIN y el
        celular cualquiera entra a ``/choferes`` como ese chofer."""
        exigir_gerencia(self.env)
        self.ensure_one()
        while True:
            temporal = ''.join(secrets.choice('0123456789') for _ in range(R.LARGO_PIN))
            if not R.problema_del_pin(temporal, self.celular or ''):
                break
        self._guardar_pin(temporal, temporal=True)
        self._rastro(self.env._('PIN reiniciado por %s: el chofer elige uno nuevo al entrar.', self.env.user.name))
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': self.env._('PIN temporal: %s', temporal), 'sticky': True, 'type': 'warning',
                       'message': self.env._('Díctaselo al chofer. Entra en /choferes con su celular y este PIN, y '
                                             'ahí elige el suyo.')}}

    def action_desbloquear(self):
        exigir_gerencia(self.env)
        for chofer in self:
            chofer._desbloquear()
            chofer._rastro(self.env._('Cuenta desbloqueada por %s.', self.env.user.name))
        return True

    def action_suspender(self):
        """Suspende al chofer: su sesión deja de valer en la siguiente petición y los pedidos que llevaba vuelven a
        estar disponibles (con su nota en el libro de cada uno)."""
        exigir_gerencia(self.env)
        for chofer in self:
            chofer.sudo().write({'estado': 'suspendido'})
            soltados = chofer._soltar_lo_que_lleva(self.env._('Se suspendió al chofer (%s).', self.env.user.name))
            chofer._rastro(self.env._('Chofer suspendido por %(quien)s. Pedidos que vuelven a estar disponibles: '
                                      '%(cuantos)s.', quien=self.env.user.name, cuantos=len(soltados)))
        return True

    def action_activar(self):
        exigir_gerencia(self.env)
        for chofer in self:
            chofer.sudo().write({'estado': 'activo'})
            chofer._rastro(self.env._('Chofer reactivado por %s.', self.env.user.name))
        return True

    def _soltar_lo_que_lleva(self, motivo):
        """Los pedidos que lleva (tomados) vuelven a estar disponibles: nadie queda con un pedido que no puede ver."""
        self.ensure_one()
        tomadas = self.env['dcasa.chofer.entrega'].sudo().search(
            [('chofer_id', '=', self.id), ('estado', '=', 'tomada')])
        for entrega in tomadas:
            entrega._soltar(motivo, origen='sistema')
        return tomadas

    def _pago_de_la_semana(self):
        """Lo que el chofer lee arriba de su Historial: cuánto tiene por cobrar y cuánto ya se le pagó esta semana.
        Aquí, nada: lo llena ``dcasa_choferes_cuentas`` (y solo si Gerencia encendió que el chofer lo vea)."""
        return {}

    def _pago_de_la_semana_seguro(self):
        """Lo mismo, para la página: un error al calcularlo no tumba el Historial (queda en el registro)."""
        try:
            return self._pago_de_la_semana()
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise
        except Exception:  # noqa: BLE001 - el total es un dato de más: el historial se muestra igual
            _logger.exception('Choferes: no se pudo calcular el pago de la semana de la ficha %s.', self.id)
            return {}

    def action_ver_entregas(self):
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': self.env._('Entregas de %s', self.name),
                'res_model': 'dcasa.chofer.entrega', 'view_mode': 'list,form',
                'domain': [('chofer_id', '=', self.id)]}
