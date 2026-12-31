"""La venta que va a un lugar a donde no enviamos (``models/veto.py``): quién lo hace cumplir y la excepción.

``sale.order._dcasa_lugar_vetado()`` es la única pregunta que hacen las demás partes (la tienda, el enlace de pago, la
página del pedido, el asistente): el nombre del lugar vetado para la entrega de AHORA, o ``''``.

* **Retiro en tienda**: nunca hay veto. **Por la agencia**: solo cuenta «de ninguna forma», y manda el destino de la
  agencia. **A domicilio** (o sin forma de entrega escogida): cualquier veto que alcance el punto del mapa de la
  dirección de entrega, el lugar de la tabla con que se puso el envío o, si no hay ninguno de los dos, la dirección
  escrita.
* **Lo ya pagado no se toca**: con la venta confirmada, o con un pago en marcha o hecho, siempre ``''``.
* **La excepción** (Gerencia o un administrador, con nota): vale para ESA venta y para ESOS vetos. Si después cambia la
  dirección a otro lugar vetado, vuelve a frenar.
"""
import re

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..motor import vetos
from .lugar import es_gerencia
from .venta import ESTADOS_EDITABLES

CON_PAGO = ('pending', 'authorized', 'done')
RE_LUGAR = re.compile(r'^Envío a domicilio: (.+)$')
RE_DESTINO = re.compile(r'\(para (.+)\)\s*$')
CAMPOS_EXCEPCION = {'dcasa_veto_excepcion_ids', 'dcasa_veto_excepcion_por', 'dcasa_veto_excepcion_el',
                    'dcasa_veto_excepcion_nota'}


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.private
    def _dcasa_envio_donde(self):
        """Dónde queda esta dirección: ``{'texto', 'dist', 'prov'}`` con lo escrito. Con un punto en el mapa
        (``dcasa_ubicacion``), su zona: ``{'punto': True, 'nombre', 'corr', 'dist', 'prov', 'lugar_id'}``."""
        self.ensure_one()
        partes = (self.street, self.street2, self.city, self.state_id.name)
        return {'texto': ', '.join(p for p in partes if p), 'dist': self.city or '', 'prov': self.state_id.name or ''}

    @api.private
    def _dcasa_envio_vetos(self):
        """Los vetos que alcanzan a esta dirección (``dcasa.envio.veto``)."""
        self.ensure_one()
        Veto = self.env['dcasa.envio.veto']
        if not Veto._activos():
            return []
        donde = self.sudo()._dcasa_envio_donde()
        if donde.get('punto'):
            return Veto._de_un_lugar(donde)
        encontrados = Veto._de_un_texto(donde['texto'], estricto=True, dist=donde['dist'], prov=donde['prov'])
        prov = vetos.clave(donde['prov'])
        if prov:        # con la provincia puesta en la dirección, manda ella: «frente a Colón» no es Colón
            activos = {v['id']: v for v in Veto._activos()}
            encontrados = [v for v in encontrados if v['nivel'] != vetos.PROVINCIA
                           and (not v['prov'] or vetos.clave(v['prov']) == prov)]
            encontrados += [v for v in activos.values()
                            if v['nivel'] == vetos.PROVINCIA and vetos.clave(v['nombre']) == prov]
        return vetos.ordenar(encontrados)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    dcasa_veto_txt = fields.Char('A donde no enviamos', compute='_compute_dcasa_veto_txt')
    dcasa_veto_excepcion_ids = fields.Many2many(
        'dcasa.envio.veto', 'dcasa_venta_veto_excepcion_rel', 'orden_id', 'veto_id', 'Excepción: se envía aunque',
        readonly=True, copy=False, context={'active_test': False}, groups='base.group_user')
    dcasa_veto_excepcion_por = fields.Many2one('res.users', 'Autorizó la excepción', readonly=True, copy=False,
                                               groups='base.group_user')
    dcasa_veto_excepcion_el = fields.Datetime('Excepción autorizada el', readonly=True, copy=False,
                                              groups='base.group_user')
    dcasa_veto_excepcion_nota = fields.Char('Nota de la excepción', readonly=True, copy=False, groups='base.group_user')

    @api.depends('state', 'carrier_id', 'partner_shipping_id', 'order_line.dcasa_envio_lugar_id',
                 'order_line.dcasa_envio_agencia', 'order_line.is_delivery', 'dcasa_veto_excepcion_ids')
    def _compute_dcasa_veto_txt(self):
        for orden in self:
            orden.dcasa_veto_txt = orden._dcasa_lugar_vetado() or False

    def _dcasa_escribe_la_excepcion(self, vals):
        if not self.env.su and any(vals.get(campo) for campo in CAMPOS_EXCEPCION):
            raise AccessError(self.env._('La excepción de envío la pone Gerencia con el botón «Enviar de todas formas» '
                                         'de la venta.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._dcasa_escribe_la_excepcion(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._dcasa_escribe_la_excepcion(vals)
        return super().write(vals)

    # --- ¿Va a un lugar vetado? ---------------------------------------------------------------------------------------
    def _dcasa_lugar_vetado(self):
        """El nombre del lugar a donde esta venta va y no se envía, o ``''`` si se puede enviar (ver arriba)."""
        self.ensure_one()
        encontrados = self._dcasa_vetos_de_la_entrega()
        return encontrados[0]['nombre'] if encontrados else ''

    @api.private
    def _dcasa_vetos_de_la_entrega(self):
        self.ensure_one()
        Veto = self.env['dcasa.envio.veto']
        if not Veto._activos():
            return []
        orden = self.sudo()
        if orden.state not in ESTADOS_EDITABLES or orden.transaction_ids.filtered(lambda t: t.state in CON_PAGO):
            return []
        lineas = orden._dcasa_envio_lineas()
        if orden._dcasa_va_a_retiro(lineas):
            return []
        por_agencia = lineas.filtered('dcasa_envio_agencia')[:1]
        if por_agencia:
            destino = RE_DESTINO.search((por_agencia.name or '').split('\n')[0])
            encontrados = Veto._de_un_texto(destino.group(1), estricto=True) if destino \
                else orden.partner_shipping_id._dcasa_envio_vetos() if orden.partner_shipping_id else []
            return self._dcasa_vetos_sin_excepcion([v for v in encontrados if v['alcance'] == vetos.TODO])
        encontrados, dicho = [], False
        for linea in lineas:
            lugar, escrito = linea.dcasa_envio_lugar_id, RE_LUGAR.match((linea.name or '').split('\n')[0])
            if lugar:
                encontrados += Veto._de_un_lugar(lugar._como_motor(), lugar.id)
            elif escrito:                       # el que puso una persona con el nombre del lugar
                encontrados += Veto._de_un_texto(escrito.group(1), estricto=True)
            dicho = dicho or bool(lugar or escrito)
        direccion = orden.partner_shipping_id
        if direccion and (not dicho or direccion._dcasa_envio_donde().get('punto')):
            encontrados += direccion._dcasa_envio_vetos()
        return self._dcasa_vetos_sin_excepcion(encontrados)

    @api.private
    def _dcasa_vetos_del_lugar(self, lugar):
        """Los vetos que impiden llevar ESTA venta a domicilio a un lugar de la tabla (sin su excepción)."""
        return self._dcasa_vetos_sin_excepcion(
            self.env['dcasa.envio.veto']._de_un_lugar(lugar._como_motor(), lugar.id))

    @api.private
    def _dcasa_vetos_del_texto(self, texto, por_agencia=False):
        """Lo mismo, a un lugar escrito. ``por_agencia``: solo cuentan los de «ninguna forma»."""
        return self._dcasa_vetos_sin_excepcion([
            v for v in self.env['dcasa.envio.veto']._de_un_texto(texto, estricto=True)
            if v['alcance'] == vetos.TODO or not por_agencia])

    @api.private
    def _dcasa_va_a_retiro(self, lineas):
        """¿La clienta lo retira en la tienda? Un método de entrega que no es el de domicilio y que no cobra nada."""
        self.ensure_one()
        return bool(self.carrier_id and not self.carrier_id.dcasa_por_cotizar
                    and not any(linea.price_unit for linea in lineas))

    @api.private
    def _dcasa_sin_domicilio(self):
        """El lugar vetado de la dirección de entrega, escoja lo que escoja (la tienda y «Agregar envío» no
        ofrecen ahí el domicilio), o vacío."""
        self.ensure_one()
        if self.state not in ESTADOS_EDITABLES or not self.partner_shipping_id:
            return ''
        frenan = self._dcasa_vetos_sin_excepcion(self.partner_shipping_id._dcasa_envio_vetos())
        return frenan[0]['nombre'] if frenan else ''

    @api.private
    def _dcasa_vetos_sin_excepcion(self, encontrados):
        """Los vetos que siguen frenando a esta venta: sin los que Gerencia ya dejó pasar en ella, y sin repetir."""
        self.ensure_one()
        con_excepcion = set(self.sudo().dcasa_veto_excepcion_ids.ids)
        return vetos.ordenar({v['id']: v for v in encontrados if v['id'] not in con_excepcion}.values())

    @api.private
    def _dcasa_mensaje_vetado(self):
        """Lo que lee la clienta si no se le puede llevar, o ``''``. De usted, corto y sin el motivo."""
        nombre = self._dcasa_lugar_vetado()
        if not nombre:
            return ''
        return self.env._('Por ahora no enviamos a %s. Elija otra dirección o escríbanos por WhatsApp y le ayudamos. '
                          'No se le cobró nada.', nombre)

    # --- Las puertas --------------------------------------------------------------------------------------------------
    def _dcasa_envio_poner(self, lugar, precio):
        if self.state in ESTADOS_EDITABLES and self._dcasa_vetos_del_lugar(lugar):
            return {'puesto': False, 'motivo': 'vetado'}
        return super()._dcasa_envio_poner(lugar, precio)

    def _dcasa_envio_agencia_poner(self, agencia, destino, precio):
        if self.state in ESTADOS_EDITABLES and self._dcasa_vetos_del_texto(destino, por_agencia=True):
            return {'puesto': False, 'motivo': 'vetado'}
        return super()._dcasa_envio_agencia_poner(agencia, destino, precio)

    def _has_to_be_paid(self):
        """Override de ``sale``: la página del pedido no ofrece pagar un envío a donde no enviamos."""
        return super()._has_to_be_paid() and not self._dcasa_lugar_vetado()

    def _has_to_be_signed(self):
        """Override de ``sale``: ni firmarlo. Si no, sin nada que pagar, la firma confirmaría la venta sin cobrar."""
        return super()._has_to_be_signed() and not self._dcasa_lugar_vetado()

    def _check_cart_is_ready_to_be_paid(self):
        """La última puerta de la tienda antes de cobrar (la llama Odoo al pulsar «Pagar»)."""
        resultado = super()._check_cart_is_ready_to_be_paid()
        for orden in self:
            mensaje = orden._dcasa_mensaje_vetado()
            if mensaje:
                raise ValidationError(mensaje)
        return resultado

    # --- La excepción de Gerencia -------------------------------------------------------------------------------------
    def action_dcasa_envio_excepcion(self):
        """«Enviar de todas formas»: abre la ventana que pide la nota."""
        self.ensure_one()
        self._dcasa_exigir_excepcion()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Enviar de todas formas'), 'target': 'new',
                'res_model': 'dcasa.envio.excepcion', 'view_mode': 'form', 'context': {'default_orden_id': self.id}}

    @api.private
    def _dcasa_exigir_excepcion(self):
        if self.env.user._brian_es_agente() or not es_gerencia(self.env):
            raise AccessError(self.env._('Solo una persona de Gerencia o un administrador puede enviar a un lugar a '
                                         'donde no enviamos.'))
        self.check_access('write')

    @api.private
    def _dcasa_poner_excepcion(self, nota):
        """Deja pasar ESTA venta por los vetos que hoy la frenan, con quién, cuándo y por qué en su historial."""
        self.ensure_one()
        self._dcasa_exigir_excepcion()
        nota = ' '.join(str(nota or '').split())
        if not nota:
            raise UserError(self.env._('Escriba por qué se hace la excepción.'))
        encontrados = self._dcasa_vetos_de_la_entrega()
        if not encontrados:
            raise UserError(self.env._('Esta venta no va a un lugar vetado: no hace falta una excepción.'))
        self.sudo().write({
            'dcasa_veto_excepcion_ids': [fields.Command.link(v['id']) for v in encontrados],
            'dcasa_veto_excepcion_por': self.env.uid, 'dcasa_veto_excepcion_el': fields.Datetime.now(),
            'dcasa_veto_excepcion_nota': nota})
        self.message_post(body=self.env._(
            'Excepción de envío: %(quien)s autorizó enviar esta venta a %(lugar)s, a donde no enviamos. Nota: %(nota)s',
            quien=self.env.user.name, lugar=', '.join(v['nombre'] for v in encontrados), nota=nota),
            subtype_xmlid='mail.mt_note')


class DeliveryCarrier(models.Model):
    _inherit = 'delivery.carrier'

    def fixed_rate_shipment(self, order):
        """El envío a domicilio a una dirección vetada no tiene precio: la tienda no lo deja escoger y dice por qué."""
        resultado = super().fixed_rate_shipment(order)
        frenado = order._dcasa_sin_domicilio() if resultado.get('success') and self.dcasa_por_cotizar else ''
        if frenado:
            return {'success': False, 'price': 0.0, 'warning_message': False,
                    'error_message': self.env._('Por ahora no llevamos a domicilio a %s.', frenado)}
        return resultado


class ChooseDeliveryCarrier(models.TransientModel):
    _inherit = 'choose.delivery.carrier'

    def button_confirm(self):
        """«Agregar envío» de la cotización: a un lugar vetado no se pone el envío a domicilio."""
        frenado = self.order_id._dcasa_sin_domicilio() if self.carrier_id.dcasa_por_cotizar else ''
        if frenado:
            raise UserError(self.env._(
                'No enviamos a domicilio a %s. Cambie la dirección o el método de entrega. Gerencia puede hacer '
                'una excepción en la venta («Enviar de todas formas»).', frenado))
        return super().button_confirm()
