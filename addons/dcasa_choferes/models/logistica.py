"""Dónde va cada pedido a domicilio, la verdad para todos (así en el origen, 19 dic 2026).

El caso: una venta pagada, con la casa de la clienta confirmada en el mapa, que Gerencia validó en bodega al facturar
(para que «Entregas pendientes» no se alargue). El sistema la daba por «entregada», «Mandar al chofer» fallaba y nadie
sabía si el chofer la había recogido. Lo que se aprobó (docs/CHOFERES.md › «Listo en bodega y la escalera»):

* **Validar la salida = «Listo en bodega»** (el ajuste ``listo_en_bodega``, encendido): la entrega del chofer sigue
  abierta (``entrega.py``) y «Mandar al chofer» funciona aunque la salida ya esté validada (``mandar.py``).
* **«Entregado» lo marca el chofer** (con foto si quiere). Si no lo hizo, Gerencia o quien reparte lo marcan
  **a mano** (``_marcar_a_mano``; la nota es opcional): queda en el libro y se ve «marcado a mano por X».
* **«Ya voy en camino»** (``_salir``): el chofer lo toca al salir; antes de eso el pedido está «Con el chofer».
* **La escalera** Pagado → Listo en bodega → Con el chofer → En camino → Entregado (``motor/trazabilidad.py``) en la
  venta, en la franja de quien reparte, en «Entregas pendientes» y en Mi cuenta (con palabras de la clienta y nada del
  chofer).
* **Quién la ve**: quien reparte, Gerencia, administradores y la jefatura de Inventario; las vendedoras
  solo con
  «Las vendedoras ven y organizan envíos» encendido (apagado de fábrica).

Nada de esto toca inventario, facturas ni pagos.
"""
import base64
import logging

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_ubicacion.motor import geo
from odoo.exceptions import AccessError, UserError

from ..motor import reglas
from ..motor import tablero as motor_tablero
from ..motor import trazabilidad as traza
from .entrega import (
    EntregaNoDisponible,
    exigir_asignador,
    origen_del_panel,
    por_transportista,
    puede_asignar,
    puede_mandar,
    ve_envios,
)

_logger = logging.getLogger(__name__)



class DcasaChoferEntregaLogistica(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    # ------------------------------------------------------------------------
    # El chofer: «Ya voy en camino»
    # ------------------------------------------------------------------------

    def _salir(self, chofer):
        """El chofer que la lleva avisa que ya sale con ella («Ya voy en camino»). No cambia el estado (sigue
        ``tomada``): solo marca desde cuándo va en camino y lo anota en el libro. Dos toques, una sola marca."""
        self.ensure_one()
        entrega, chofer = self.sudo(), self._chofer_activo(chofer)
        entrega.invalidate_recordset(['estado', 'chofer_id', 'en_camino_el'])
        if entrega.estado != 'tomada' or entrega.chofer_id != chofer:
            raise EntregaNoDisponible(self.env._('Este pedido ya no lo llevas tú. Mira tu lista.'))
        if entrega.en_camino_el:
            return False
        self.env.cr.execute(
            """UPDATE dcasa_chofer_entrega SET en_camino_el = (NOW() AT TIME ZONE 'UTC')
                WHERE id = %s AND estado = 'tomada' AND chofer_id = %s AND en_camino_el IS NULL""",
            [entrega.id, chofer.id])
        gano = self.env.cr.rowcount == 1
        entrega.invalidate_recordset(['en_camino_el'])
        if gano:
            self.env['dcasa.chofer.evento']._asentar(entrega, 'en_camino', de='tomada', a='tomada', origen='chofer',
                                                    chofer=chofer)
        return gano

    # ------------------------------------------------------------------------
    # Gerencia o quien reparte: «Entregado» a mano
    # ------------------------------------------------------------------------

    def _marcar_a_mano(self, nota='', usuario=None):
        """El chofer no la marcó: Gerencia o quien reparte dicen «Entregado» a mano (la nota es opcional; queda
        siempre quién y cuándo).
        Solo si la salida de bodega ya se validó (la mercancía salió de verdad del inventario: aquí no se mueve
        nada). Queda en el libro como «Entregada: marcada a mano», con quién; la venta recibe una nota interna."""
        self.ensure_one()
        exigir_asignador(self.env)
        usuario = usuario or self.env.user
        nota = reglas.nota_limpia(nota or '')     # opcional (el dueño, 19 dic 2026: «con la simple acción basta»)
        entrega = self.sudo()
        if entrega.picking_id.state != 'done':
            raise UserError(self.env._('Primero Bodega tiene que validar la salida %s (Listo en bodega).',
                                       entrega.picking_id.name))
        if entrega.estado == 'entregada':
            raise UserError(self.env._('%s ya está entregada.', entrega.name))
        if not reglas.puede_pasar(entrega.estado, 'entregada', tipo=reglas.TIPO_ENTREGA_MANO):
            raise UserError(self.env._('%(numero)s está «%(estado)s»: no se puede marcar entregada.',
                                       numero=entrega.name, estado=reglas.NOMBRES.get(entrega.estado, '')))
        entrega._transicion(
            'entregada', entrega.estado, tipo=reglas.TIPO_ENTREGA_MANO, origen=origen_del_panel(self.env),
            chofer_de=entrega.chofer_id, chofer_a=entrega.chofer_id, usuario=usuario,
            nota=self.env._('Marcada a mano por %(quien)s: %(nota)s', quien=usuario.name, nota=nota) if nota
            else self.env._('Marcada a mano por %s.', usuario.name),
            aviso=self.env._('Esta entrega cambió mientras la marcabas: vuelve a mirarla.'))
        entrega.write({'entregada_a_mano_por_id': usuario.id})
        entrega._anotar_en_la_venta(self.env._('Entregado (marcado a mano)'), usuario.name, nota)
        return True

    # ------------------------------------------------------------------------
    # Lo que se cuenta
    # ------------------------------------------------------------------------

    def _como_traza(self):
        """``{'estado', 'en_camino', 'reprogramada'}``: lo que ``motor/trazabilidad.paso`` necesita de la entrega."""
        self.ensure_one()
        return {'estado': self.estado, 'en_camino': bool(self.en_camino_el),
                'reprogramada': bool(self.reprogramada_para)}


class SaleOrderLogistica(models.Model):
    _inherit = 'sale.order'

    dcasa_logistica_visible = fields.Boolean(compute='_compute_dcasa_logistica')
    dcasa_logistica_paso = fields.Selection(traza.PASOS, 'Dónde va el envío', compute='_compute_dcasa_logistica')
    dcasa_logistica_texto = fields.Char('Envío', compute='_compute_dcasa_logistica')
    dcasa_logistica_html = fields.Html('Dibujo del envío', compute='_compute_dcasa_logistica', sanitize=False)
    dcasa_puede_mandar = fields.Boolean(compute='_compute_dcasa_logistica')
    dcasa_puede_marcar_a_mano = fields.Boolean(compute='_compute_dcasa_logistica')

    # ------------------------------------------------------------------------
    # La cuenta (una sola, para la venta, quien reparte, el panel y Mi cuenta)
    # ------------------------------------------------------------------------

    def _dcasa_logistica(self):
        """Dónde va el envío de esta venta, o ``None`` si no hay nada que contar (sin salida de bodega, retiro en la
        tienda o un transportista sin entrega del chofer). ``{'clave', 'texto', 'pasos', 'chofer', 'a_mano_por',
        'entrega', 'sin_metodo', 'cerrada_el'}``. Con ``sudo``: quien llama decide quién lo ve. Solo lee."""
        self.ensure_one()
        orden = self.sudo()
        if orden.state not in ('sale', 'done'):
            return None
        salidas = orden.picking_ids.filtered(
            lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel'
            and p.location_dest_id.usage == 'customer')
        if not salidas:
            return None
        Entrega = self.env['dcasa.chofer.entrega'].sudo()
        entregas = Entrega.search([('order_id', '=', orden.id), ('estado', '!=', 'cancelada')], order='id desc')
        entrega = entregas[:1]
        Bodega = self.env['dcasa.bodega'].sudo()
        flete = Bodega._productos_flete(orden.order_line.product_id)
        comos = {Bodega._como(salida, orden, flete) for salida in salidas}
        sin_metodo = comos == {'sin_definir'}
        if not entrega:
            if 'envio' not in comos and not sin_metodo:
                return None                                     # retiro en la tienda
            if 'envio' in comos and all(por_transportista(s, orden) for s in salidas):
                return None                                     # Ferguson: lo retira en su sucursal
        encendido, _desde = self.env['dcasa.chofer.ajustes']._listo_en_bodega_vigente()
        hecha = all(salida.state == 'done' for salida in salidas)
        if hecha and not entrega and not encendido:
            return None                                         # como era: validar la salida era entregar
        pagado = Bodega._pagos_de_pedidos(orden)[orden.id] == 'pagada'
        clave = traza.paso(pagado=pagado, salida='hecha' if hecha else 'pendiente',
                           entrega=entrega._como_traza() if entrega else None)
        if clave is None:
            return None
        para = motor_tablero.para_txt(entrega.reprogramada_para, entrega.reprogramada_franja or '') \
            if entrega and entrega.reprogramada_para else ''
        a_mano = entrega.entregada_a_mano_por_id.name if entrega and entrega.estado == 'entregada' else ''
        texto = traza.texto_equipo(clave, chofer=entrega.chofer_id.name if entrega else '', a_mano_por=a_mano or '',
                                   para=para)
        return {'clave': clave, 'texto': texto, 'pasos': traza.escalera(clave),
                'chofer': entrega.chofer_id.name or '' if entrega else '', 'a_mano_por': a_mano or '',
                'entrega': entrega, 'sin_metodo': sin_metodo and not entrega,
                'cerrada_el': entrega.cerrada_el if entrega and entrega.estado == 'entregada' else False}

    def _dcasa_logistica_cliente(self):
        """Lo que Mi cuenta le dice a la clienta (``dcasa_mi_cuenta`` lo llama si este módulo está): ``{'clave',
        'titulo', 'texto', 'pasos', 'cerrada_el'}`` o ``None``. Nunca el nombre ni el teléfono del chofer, ni quién lo
        marcó a mano, ni el número de la entrega. ``None`` con «Listo en bodega» apagado (Mi cuenta cuenta como
        siempre)."""
        self.ensure_one()
        encendido, _desde = self.env['dcasa.chofer.ajustes']._listo_en_bodega_vigente()
        if not encendido:
            return None
        datos = self._dcasa_logistica()
        if not datos:
            return None
        titulo, texto = traza.texto_cliente(datos['clave'])
        pasos = [{'clave': paso['clave'], 'nombre': traza.CLIENTE[paso['clave']][0]
                  if paso['estado'] != 'problema' else traza.CLIENTE[datos['clave']][0], 'estado': paso['estado']}
                 for paso in datos['pasos']]
        return {'clave': datos['clave'], 'titulo': titulo, 'texto': texto, 'pasos': pasos,
                'cerrada_el': datos['cerrada_el']}

    @api.depends('state')
    @api.depends_context('uid')
    def _compute_dcasa_logistica(self):
        ve = ve_envios(self.env)
        manda = puede_mandar(self.env)
        a_mano = puede_asignar(self.env)
        for orden in self:
            datos = None
            if ve and orden.id:
                try:
                    with self.env.cr.savepoint():
                        datos = orden._dcasa_logistica()
                except Exception:  # noqa: BLE001 - la venta se ve igual sin la escalera
                    _logger.warning('Venta: no se pudo contar dónde va el envío de %s.', orden.id, exc_info=True)
            orden.dcasa_logistica_visible = bool(datos)
            orden.dcasa_logistica_paso = datos['clave'] if datos else False
            orden.dcasa_logistica_texto = datos['texto'] if datos else False
            orden.dcasa_logistica_html = self._dcasa_logistica_pintar(datos) if datos else False
            orden.dcasa_puede_mandar = bool(datos) and manda and datos['clave'] in (
                traza.PAGADO, traza.LISTO, traza.REPROGRAMADA)
            orden.dcasa_puede_marcar_a_mano = bool(datos) and a_mano and datos['clave'] in (
                traza.LISTO, traza.MANDADO, traza.CON_CHOFER, traza.EN_CAMINO, traza.NO_ESTUVO, traza.REPROGRAMADA)

    @api.model
    def _dcasa_logistica_pintar(self, datos):
        """La escalera en HTML (todo escapado; sin estilos en línea: ``static/src/logistica/logistica.scss``)."""
        pasos = Markup('').join(
            Markup('<li class="o_dc_logis_paso o_dc_logis_%s"><span class="o_dc_logis_punto"></span>'
                   '<span class="o_dc_logis_nombre">%s</span></li>') % (paso['estado'], paso['nombre'])
            for paso in datos['pasos'])
        aviso = ''
        if datos.get('sin_metodo'):
            aviso = Markup('<p class="o_dc_logis_aviso">%s</p>') % self.env._(
                'La venta no dice si es envío o retiro. Si va a domicilio y la casa está confirmada en el mapa, '
                '«Mandar al chofer» la manda igual.')
        return Markup('<div class="o_dc_logis" data-paso="%s"><p class="o_dc_logis_texto">%s</p>'
                      '<ol class="o_dc_logis_escalera">%s</ol>%s</div>') % (
            datos['clave'], escape(datos['texto']), pasos, aviso)

    def action_dcasa_entregado_a_mano(self):
        """Botón «Marcar entregado a mano» de la venta: la ventana con la nota (opcional)."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': self.env._('Marcar entregado a mano'),
                'res_model': 'dcasa.chofer.entregado.mano', 'view_mode': 'form', 'target': 'new',
                'context': {'default_order_id': self.id}}

    def _dcasa_marcar_entregado_a_mano(self, nota='', usuario=None):
        """Marca entregadas a mano las entregas abiertas de esta venta (creando la del chofer si el pedido nunca se
        mandó y la salida ya está validada). Devuelve las entregas marcadas."""
        exigir_asignador(self.env)
        self.ensure_one()
        orden = self.sudo()
        Entrega = self.env['dcasa.chofer.entrega']
        salidas = orden.picking_ids.filtered(
            lambda p: p.picking_type_code == 'outgoing' and p.state == 'done'
            and p.location_dest_id.usage == 'customer')
        if not salidas:
            raise UserError(self.env._('Primero Bodega tiene que validar la salida de esta venta (Listo en bodega).'))
        marcadas = Entrega.browse()
        for salida in salidas:
            entrega = Entrega.sudo().search([('picking_id', '=', salida.id)], limit=1)
            if entrega.estado in ('entregada', 'devuelta'):
                continue
            if not entrega:
                entrega = Entrega.sudo().create({
                    'picking_id': salida.id, 'order_id': orden.id, 'company_id': salida.company_id.id,
                    'estado': 'pendiente'})
                self.env['dcasa.chofer.evento']._asentar(
                    entrega, 'ofrece', de=False, a='pendiente', origen=origen_del_panel(self.env),
                    usuario=usuario or self.env.user, nota=self.env._('Nunca se mandó al chofer.'))
            elif entrega.estado == 'cancelada':
                continue
            entrega.with_env(self.env)._marcar_a_mano(nota, usuario=usuario)
            marcadas |= entrega
        if not marcadas:
            raise UserError(self.env._('No hay nada por marcar: lo de esta venta ya está entregado o se devolvió.'))
        return marcadas


class DcasaChoferEntregadoMano(models.TransientModel):
    _name = 'dcasa.chofer.entregado.mano'
    _description = 'Marcar entregado a mano (el chofer no lo marcó)'

    order_id = fields.Many2one('sale.order', 'Venta', required=True, readonly=True)
    nota = fields.Text('Nota (si quieres)',
                       help='Opcional. Por ejemplo: «la clienta confirmó por WhatsApp que lo recibió». Quién lo marcó '
                            'y cuándo quedan en el libro de la entrega siempre.')

    def action_marcar(self):
        exigir_asignador(self.env)
        self.ensure_one()
        marcadas = self.order_id._dcasa_marcar_entregado_a_mano(self.nota, usuario=self.env.user)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': self.env._('Entregado'), 'type': 'success',
            'message': self.env._('Listo: %s quedó entregado, marcado a mano por ti.',
                                  ', '.join(marcadas.mapped('name'))),
            'next': {'type': 'ir.actions.act_window_close'}}}


class ResConfigSettingsLogistica(models.TransientModel):
    _inherit = 'res.config.settings'

    dcasa_vendedoras_ven_envios = fields.Boolean(
        'Las vendedoras ven y organizan envíos',
        help='Apagado de fábrica. Encendido: las vendedoras ven dónde va cada envío (en la venta y en '
             '«Entregas pendientes») y usan «Mandar al chofer», como quien reparte.')

    @api.model
    def get_values(self):
        valores = super().get_values()
        valores['dcasa_vendedoras_ven_envios'] = self.env['dcasa.chofer.ajustes']._vendedoras_ven_envios_vigente()
        return valores

    def set_values(self):
        super().set_values()
        Ajustes = self.env['dcasa.chofer.ajustes']
        for ajustes in self:
            if ajustes.dcasa_vendedoras_ven_envios != Ajustes._vendedoras_ven_envios_vigente():
                if not (self.env.user._dcasa_es_gerencia() or self.env.user.has_group('base.group_system')):
                    raise AccessError(self.env._('Solo Gerencia y los administradores cambian este ajuste.'))
                ficha = Ajustes.sudo().search([], order='id', limit=1)
                if ficha:
                    ficha.vendedoras_ven_envios = ajustes.dcasa_vendedoras_ven_envios


class StockPickingNotaDireccion(models.Model):
    _inherit = 'stock.picking'

    def _dcasa_entrega_para_el_qr(self):
        """También la venta sin método de entrega que alguien mandó al chofer a propósito tiene su página del chofer."""
        entrega = super()._dcasa_entrega_para_el_qr()
        if entrega or self.picking_type_code != 'outgoing' or not self.sale_id:
            return entrega
        if self.env['dcasa.chofer.entrega'].sudo().search_count(
                [('picking_id', '=', self.id), ('estado', '!=', 'cancelada')], limit=1):
            return self.env['dcasa.ubicacion.entrega']._de_la_venta(self.sale_id, crear=False)
        return entrega

    def _dcasa_nota_direccion(self):
        """La dirección completa para la nota de entrega (la lleva el chofer), o ``None`` si esta salida no va a
        domicilio: zona, dirección escrita, la del mapa, cómo reconocer el sitio, quién recibe y el teléfono de
        respaldo; y, SOLO si el punto está confirmado y es confiable, los enlaces de Google Maps y Waze y el QR que abre
        Google Maps en ese punto. Sin punto confiable: «Sin punto: pídelo a la clienta». No escribe nada (el PDF se arma
        en una transacción de solo lectura). Mientras no haya ningún chofer registrado, ``None``: la nota de entrega que
        aprobó el dueño sale igual que siempre (Baby Caleb, 2026-12-24)."""
        self.ensure_one()
        if not self.env['dcasa.chofer'].sudo().search_count([], limit=1):
            return None
        salida = self.sudo()
        orden = salida.sale_id
        if salida.picking_type_code != 'outgoing' or not orden or orden.state == 'cancel':
            return None
        Bodega = self.env['dcasa.bodega'].sudo()
        como = Bodega._como(salida, orden, Bodega._productos_flete(orden.order_line.product_id))
        tiene_entrega = bool(self.env['dcasa.chofer.entrega'].sudo().search_count(
            [('picking_id', '=', salida.id), ('estado', '!=', 'cancelada')], limit=1))
        destino = orden.partner_shipping_id or orden.partner_id
        confiable = destino._dcasa_ubic_confiable()
        if not tiene_entrega:
            if como == 'retiro' or (como == 'envio' and por_transportista(salida, orden)):
                return None
            if como == 'sin_definir' and not confiable:
                return None
        resumen = destino._dcasa_ubic_resumen()
        datos = {
            'zona': (resumen['zona'] or '').replace(' · ', ', '),
            'direccion': resumen['direccion'],
            'direccion_mapa': resumen['direccion_mapa'] if resumen['direccion_mapa'] != resumen['direccion'] else '',
            'referencia': resumen['referencia'], 'recibe': resumen['recibe'],
            'respaldo': resumen['telefono_respaldo'], 'confiable': confiable,
            'google': '', 'waze': '', 'qr_google': '',
        }
        if confiable:
            enlaces = geo.enlaces(*destino._dcasa_ubic_punto())
            datos.update(google=enlaces['google'], waze=enlaces['waze'], qr_google=self._dcasa_qr(enlaces['google']))
        return datos

    @api.model
    def _dcasa_qr(self, texto):
        png = self.env['ir.actions.report'].barcode('QR', texto, width=240, height=240, quiet=0, barLevel='M')
        return 'data:image/png;base64,' + base64.b64encode(png).decode()
