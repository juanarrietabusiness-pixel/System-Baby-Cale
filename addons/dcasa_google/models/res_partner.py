"""La ficha: lo que ve y puede hacer el equipo con el Google de un cliente (``Socio`` › Google).

* **Vincular Google** (Ventas): genera un código de 6 números para el cliente que no tiene correo (o cuyo correo no
  sirve). La tienda es 100 % en línea: la vendedora se lo manda por WhatsApp AL CELULAR DE LA FICHA, nunca a otro
  número. Con él y su celular, el cliente liga su Google desde su teléfono. Queda anotado quién lo generó. Si «Solo
  Gerencia da el código» está encendido (Ajustes generales › Google Authentication), solo lo genera Gerencia.
* **Quitar Google** (solo Gerencia): lo desliga si el cliente perdió esa cuenta o se la robaron.

Los dos son botones de la ficha: el grupo se exige aquí, en el servidor, ANTES de cualquier ``sudo()``.
"""
from odoo import api, fields, models
from odoo.addons.dcasa_socios.models import reglas as RS
from odoo.addons.dcasa_socios.models.res_partner import GRUPO_GERENTE, GRUPO_VENDEDORA
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.tools import str2bool

from . import reglas as R
from .google import tapar

PARAM_SOLO_GERENCIA = 'dcasa_google.solo_gerencia'


class ResPartner(models.Model):
    _inherit = 'res.partner'

    dcasa_google_vinculo_ids = fields.One2many('dcasa.google.vinculo', 'partner_id', string='Google: lo que pasó',
                                               groups='sales_team.group_sale_salesman')
    dcasa_google_estado = fields.Char(string='Google', compute='_compute_dcasa_google_estado',
                                      groups='sales_team.group_sale_salesman')
    dcasa_google_ligado = fields.Boolean(string='Tiene Google ligado', compute='_compute_dcasa_google_estado',
                                         groups='sales_team.group_sale_salesman')

    dcasa_google_listo = fields.Boolean(string='Google está encendido', compute='_compute_dcasa_google_listo',
                                        groups='sales_team.group_sale_salesman')

    def _compute_dcasa_google_listo(self):
        self.dcasa_google_listo = self.env['auth.oauth.provider']._dcasa_google_listo()

    @api.depends('user_ids.oauth_uid', 'user_ids.oauth_provider_id')
    def _compute_dcasa_google_estado(self):
        proveedor = self.env['auth.oauth.provider']._dcasa_google()
        for partner in self:
            if not partner.id:   # un contacto nuevo que todavía no se guarda
                partner.dcasa_google_ligado = False
                partner.dcasa_google_estado = self.env._('Sin Google')
                continue
            ultimo = self.env['dcasa.google.vinculo'].sudo().search(
                [('partner_id', '=', partner.id), ('accion', 'in', ('ligar', 'cambiar', 'crear'))], limit=1)
            ligado = partner.sudo().user_ids.filtered(lambda u: u.oauth_uid and u.oauth_provider_id == proveedor)
            partner.dcasa_google_ligado = bool(ligado)
            if ligado:
                partner.dcasa_google_estado = self.env._('Ligado a %s', tapar(ultimo.google_correo or '')) \
                    if ultimo and ultimo.google_correo else self.env._('Ligado')
            else:
                partner.dcasa_google_estado = self.env._('Sin Google')

    def _dcasa_reclamar_exige_codigo(self):
        """Una ficha con un Google ligado no se reclama solo con el celular en ``/socios/registro``: hace falta el
        código de socio de su factura (si no lo tiene, escribe por WhatsApp). Sin esto, quien «ocupó»
        un celular que nadie había registrado (con su Google y el celular escrito en Mi cuenta) seguiría entrando a la
        ficha después de que la dueña del celular la reclamara con su PIN."""
        self.ensure_one()
        if super()._dcasa_reclamar_exige_codigo():
            return True
        ficha = self.commercial_partner_id.sudo().with_context(active_test=False)
        return any(usuario.oauth_uid for usuario in ficha.user_ids)

    @api.model
    def _dcasa_google_quien_da_acceso(self):
        """El grupo que puede generar el código: Ventas, o solo Gerencia si ese interruptor está encendido."""
        valor = self.env['ir.config_parameter'].sudo().get_param(PARAM_SOLO_GERENCIA) or 'False'
        solo_gerencia = str2bool(valor, False)
        return GRUPO_GERENTE if solo_gerencia else GRUPO_VENDEDORA

    def action_dcasa_google_codigo(self):
        """Botón «Vincular Google»: genera el código para mandárselo al cliente. Sale en pantalla, una vez."""
        self.ensure_one()
        grupo = self._dcasa_google_quien_da_acceso()
        if not self.env.su and not (self.env.user._is_internal() and self.env.user.has_group(grupo)):
            raise AccessError(self.env._('No tienes permiso para vincular Google. Es del equipo de Ventas.')
                              if grupo == GRUPO_VENDEDORA else self.env._(
                                  'Eso solo lo hace Gerencia. Pídeselo y queda anotado a su nombre.'))
        ficha = self.commercial_partner_id
        codigo, proposito = self.env['dcasa.google']._codigo_de_mostrador(ficha, self.env.user)
        # Quien puso ese PIN sigue entrando después de ligar: si no fue esta persona, hay que cambiarlo. Sale aunque el
        # correo esté comprobado: quien ocupó un celular ajeno puede comprobar SU propio correo.
        con_pin = self.env._(' OJO: esta ficha ya tiene un PIN. Pregúntale si ese PIN lo '
                             'puso ella; si no, Gerencia lo reinicia antes de mandar el código.') \
            if ficha.sudo().dcasa_reclamada else ''
        que = 'CAMBIAR el Google' if proposito == 'cambiar' else 'ligar su Google'
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'title': self.env._('Código para %s: %s', que, R.codigo_fmt(codigo)),
                'message': self.env._(
                    'Mándaselo por WhatsApp a %(nombre)s, solo al celular de su ficha (%(celular)s): nunca a otro '
                    'número. Vale %(min)s minutos y sirve una sola vez. Entra a Mi cuenta con Google, abre «¿Ya '
                    'compraste antes?» y escribe su celular y este código. El código no vuelve a salir en ninguna '
                    'pantalla.', nombre=ficha.name or '', min=R.MINUTOS_CODIGO,
                    celular=RS.celular_fmt(ficha.dcasa_celular or R.celular_del_programa(ficha.phone))) + con_pin,
                'sticky': True, 'type': 'warning',
            },
        }

    def action_dcasa_google_quitar(self):
        """Botón «Quitar Google» (solo Gerencia): desliga el Google de la ficha. El usuario y la ficha se quedan."""
        self.ensure_one()
        if not self.env.su and not (self.env.user._is_internal() and self.env.user.has_group(GRUPO_GERENTE)):
            raise AccessError(self.env._('Eso solo lo hace Gerencia. Pídeselo y queda anotado a su nombre.'))
        ip = request.httprequest.remote_addr if request else ''
        self.env['dcasa.google']._quitar(self.commercial_partner_id, ip or '', '', actor=self.env.user)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': self.env._('Google quitado'), 'type': 'success',
                           'message': self.env._('Esa cuenta ya no entra con Google. Entra con su celular y su PIN, '
                                                 'como antes.')}}
