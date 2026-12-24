"""«Mandar al chofer»: quien reparte o Gerencia manda un pedido listo y pagado a los choferes (así en el origen,
2026-12-11).

Hoy solo hay tres choferes y quien reparte (Hillary) cierra la venta, valida el pago, **manda el pedido al
chofer** y le avisa por WhatsApp. Por eso, de fábrica (Envíos › Ajustes de los choferes › «Qué pedidos ven los
choferes»), un pedido listo NO aparece solo en la lista del chofer: aparece cuando alguien lo manda con el botón «Mandar
al chofer» (en el caso de la clienta, en quien reparte, y en la venta). Con el modo «Todos los listos y pagados» todo
queda como era.

* ``_revisar_orden(orden)``: mira SIN cambiar nada qué se puede mandar de esa venta y, si algo falta, lo dice en
  palabras sencillas (no está confirmada, es de retiro en tienda, el pago no está completo, la salida de bodega no está
  lista, no hay chofer con PIN).
* ``_mandar_orden(orden, usuario)``: manda lo que está listo (crea la entrega o la pasa a «disponible», con su fila
  en el libro) y, si hay UN solo chofer con ficha activa y PIN y el ajuste lo deja, se la asigna a él. Es idempotente
  (dos toques no repiten nada) y todo queda en un savepoint: si algo falla a medias, no queda nada a medias. Nunca
  toca inventario, dinero, facturas ni pagos.
* ``_avisos_whatsapp(entregas)``: el enlace «Avisar a <nombre> por WhatsApp» (el celular de la ficha y un texto FIJO:
  solo el número de la entrega y la zona; nada de la clienta, ni dinero, ni dirección). El sistema NO envía nada por sí
  solo: la persona toca el enlace y manda el mensaje ella misma.

Solo cuentan los choferes con ficha activa **y PIN puesto** (``_choferes_que_cuentan``): quien todavía no tiene PIN
no puede entrar a su pantalla, así que no se le manda nada.
"""
import logging
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_barras.models.bodega import dominio_pendientes
from odoo.addons.dcasa_ubicacion.motor import casa
from odoo.exceptions import UserError

from ..motor import reglas
from .entrega import DIAS_LISTO_EN_BODEGA, exigir_asignador, exigir_mandador, origen_del_panel, puede_asignar

_logger = logging.getLogger(__name__)

SIN_CHOFER = ('No hay un chofer con ficha activa y PIN puesto. Gerencia lo da de alta en Envíos › Choferes y le da su '
              'PIN.')
NO_CONFIRMADA = 'La venta todavía no está confirmada.'
SIN_SALIDA = ('Esta venta no tiene una salida de bodega pendiente: o ya salió, o todavía no se arma. Si falta, '
              'confírmala en ventas.')
RETIRO = 'Esta venta es para retirar: no va con chofer.'
SIN_DEFINIR = 'La venta no dice si es a domicilio o para retirar: ponle su método de entrega.'
SIN_PAGO = 'El pago todavía no está validado: Caja lo tiene que validar antes de mandarlo.'
SOLO_ABONO = 'Solo hay un abono: el pedido tiene que estar pagado completo para mandarlo.'
MAX_ORDENES_DEL_CASO = 6


def _texto_de_faltas(faltas):
    return 'No se puede mandar todavía. ' + ' '.join(faltas)


class DcasaChoferEntregaMandar(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    mandada_el = fields.Datetime(
        'La mandaron el', readonly=True, copy=False, index='btree_not_null',
        help='Cuándo quien reparte o Gerencia la mandó al chofer (botón «Mandar al chofer»). Con el modo «Solo los '
             'que manda quien reparte o Gerencia», solo lo mandado se ofrece a los choferes.')
    mandada_por_id = fields.Many2one('res.users', 'La mandó', readonly=True, copy=False, ondelete='set null',
                                     help='Quién tocó «Mandar al chofer».')

    # ------------------------------------------------------------------------
    # Quiénes cuentan y qué se puede mandar
    # ------------------------------------------------------------------------

    @api.model
    def _choferes_que_cuentan(self):
        """Los choferes con ficha activa, sin suspender y con PIN puesto (con ``sudo``). Quien no tiene PIN todavía no
        puede entrar a su pantalla: no cuenta."""
        return self.env['dcasa.chofer'].sudo().search(
            [('active', '=', True), ('estado', '=', 'activo'), ('pin_hash', '!=', False)], order='name, id')

    @api.model
    def _revisar_orden(self, orden):
        """Mira, sin cambiar nada, qué se puede mandar de esta venta. Devuelve ``{'orden', 'faltas', 'mandables',
        'ya', 'a_domicilio'}``:

        * ``mandables``: salidas de bodega listas, a domicilio y de un pedido pagado completo que todavía no están con
          los choferes (sin entrega, o con una que espera);
        * ``ya``: entregas que ya están con los choferes (disponibles o tomadas);
        * ``faltas``: lo que falta, en palabras sencillas (no repite lo mismo);
        * ``a_domicilio``: ``False`` si la venta es de retiro en tienda (no va con chofer), ``None`` si no se sabe.
        """
        orden = orden.sudo()
        Entrega, Picking, Bodega = self.sudo(), self.env['stock.picking'].sudo(), self.env['dcasa.bodega'].sudo()
        entregas = Entrega.search([('order_id', '=', orden.id)])
        revision = {'orden': orden, 'faltas': [], 'mandables': Picking.browse(),
                    'ya': entregas.filtered(lambda e: e.estado in ('disponible', 'tomada')), 'a_domicilio': None}
        faltas = revision['faltas']
        if orden.state not in ('sale', 'done'):
            faltas.append(NO_CONFIRMADA)
            return revision
        salidas = Picking.search(dominio_pendientes() + [('sale_id', '=', orden.id)], order='id')
        # «Listo en bodega» (19 dic 2026): una salida ya validada también se manda, mientras la clienta no la reciba.
        salidas |= self._salidas_validadas_de(orden, entregas)
        if not salidas:
            if not revision['ya']:
                faltas.append(SIN_SALIDA)
            return revision
        pago = Bodega._pagos_de_pedidos(orden)[orden.id]
        flete = Bodega._productos_flete(orden.order_line.product_id)
        por_salida = {entrega.picking_id.id: entrega for entrega in entregas}
        mandables = Picking.browse()
        for salida in salidas:
            como = Bodega._como(salida, orden, flete)
            if como == 'sin_definir' and self._se_puede_mandar_sin_metodo(orden):
                # Sin método de entrega pero con la casa confirmada en el mapa: quien manda decide que va a
                # domicilio; queda dicho en el libro y en la venta.
                como = 'envio'
                revision['sin_metodo'] = True
            if como == 'envio':
                revision['a_domicilio'] = True
            elif como == 'retiro' and revision['a_domicilio'] is None:
                revision['a_domicilio'] = False
            falta = self._falta_de_la_salida(salida, como, pago, por_salida.get(salida.id))
            if falta is None:
                mandables |= salida
            elif falta and falta not in faltas:
                faltas.append(falta)
        revision['mandables'] = mandables
        return revision

    @api.model
    def _falta_de_la_salida(self, salida, como, pago, entrega):
        """Qué le falta a UNA salida para mandarse: ``None`` si se puede mandar, ``''`` si ya está con los choferes
        (nada que decir) o el texto de lo que falta, en palabras sencillas."""
        if como != 'envio':
            return RETIRO if como == 'retiro' else SIN_DEFINIR
        if entrega and entrega.estado in ('disponible', 'tomada'):
            return ''
        if pago != 'pagada':
            return SOLO_ABONO if pago == 'abono' else SIN_PAGO
        Bodega = self.env['dcasa.bodega'].sudo()
        if salida.state != 'done' and Bodega._estado(Bodega._movimientos(salida)) != 'lista':
            return self.env._('La salida de bodega %s todavía no está lista: Bodega tiene que apartar todo.',
                              salida.name)
        if entrega and entrega.estado == 'cancelada' and self._se_puede_reabrir(entrega):
            return None
        if entrega and entrega.estado != 'pendiente':
            # Cerrada de otra manera (no estuvo en casa, se devolvió, ya no hacía falta): no se manda otra vez sola.
            return self.env._(
                '%(numero)s ya tuvo un viaje (%(estado)s): para ofrecerla otra vez usa «Volver a ofrecer» en Envíos › '
                'Entregas de los choferes.', numero=entrega.name, estado=reglas.NOMBRES.get(entrega.estado, ''))
        return None

    @api.model
    def _salidas_validadas_de(self, orden, entregas):
        """Las salidas YA validadas de esa venta que todavía se pueden mandar al chofer («Listo en bodega»): de los
        últimos ``DIAS_LISTO_EN_BODEGA`` días (sin importar desde cuándo está encendido: aquí lo decide una persona) y
        sin una entrega ya entregada o devuelta. Vacío con el ajuste apagado."""
        Picking = self.env['stock.picking'].sudo()
        encendido, _desde = self.env['dcasa.chofer.ajustes']._listo_en_bodega_vigente()
        if not encendido:
            return Picking.browse()
        limite = fields.Datetime.now() - timedelta(days=DIAS_LISTO_EN_BODEGA)
        cerradas = set(entregas.filtered(lambda e: e.estado in ('entregada', 'devuelta', 'no_estuvo')).picking_id.ids)
        salidas = Picking.search([
            ('sale_id', '=', orden.id), ('picking_type_code', '=', 'outgoing'), ('state', '=', 'done'),
            ('location_dest_id.usage', '=', 'customer'), ('date_done', '>=', limite)], order='id')
        return salidas.filtered(lambda s: s.id not in cerradas)

    @api.model
    def _se_puede_mandar_sin_metodo(self, orden):
        """Una venta sin método de entrega ni línea de envío se puede mandar al chofer si su dirección de entrega tiene
        el punto CONFIRMADO en el mapa (quien la manda decide que va a domicilio)."""
        destino = (orden.partner_shipping_id or orden.partner_id).sudo()
        return bool(destino) and destino._dcasa_ubic_confiable()

    def _se_puede_reabrir(self, entrega):
        """¿Una entrega «ya no hace falta» se puede volver a ofrecer? Solo si se cerró porque Bodega validó la salida
        (no porque se canceló la salida o la venta) y validar es «Listo en bodega»."""
        entrega = entrega.sudo()
        return (entrega.estado == 'cancelada' and entrega.picking_id.state == 'done'
                and entrega.order_id.state != 'cancel' and entrega._listo_en_bodega())

    # ------------------------------------------------------------------------
    # Mandar
    # ------------------------------------------------------------------------

    @api.model
    def _mandar_orden(self, orden, usuario=None):
        """Manda al chofer lo que está listo de esa venta. Quien actúa se comprueba aquí (Gerencia, administradores o la
        persona de quien reparte). Devuelve ``{'mandadas', 'ya_estaban', 'faltas', 'avisos', 'mensaje'}``; si no se
        puede
        mandar nada y nada estaba ya con los choferes, ``UserError`` con lo que falta. Idempotente."""
        exigir_mandador(self.env)
        usuario = usuario or self.env.user
        revision = self._revisar_orden(orden)
        choferes = self._choferes_que_cuentan()
        faltas = list(revision['faltas'])
        if not choferes and (revision['mandables'] or not revision['ya']):
            faltas.append(SIN_CHOFER)
        if (not revision['mandables'] or not choferes) and not revision['ya']:
            raise UserError(_texto_de_faltas(faltas or [SIN_SALIDA]))
        origen = origen_del_panel(self.env) if puede_asignar(self.env) else 'tienda'
        # Con un solo chofer con PIN se le asigna directo… si está «Disponible». Si dijo «No estoy», el pedido queda
        # ofrecido en la lista y Gerencia recibe el aviso de «nadie disponible» (23 dic 2026).
        unico = choferes if len(choferes) == 1 and choferes.disponible \
            and self.env['dcasa.chofer.ajustes']._asigna_si_hay_uno_vigente() else choferes.browse()
        try:
            with self.env.cr.savepoint():
                entregas, nuevas, asignadas = self._ofrecer_y_asignar(revision, choferes, unico, usuario, origen)
        except UserError:
            raise
        except Exception as error:  # noqa: BLE001 - un error raro no deja nada a medias ni se muestra como código
            _logger.exception('Choferes: no se pudo mandar al chofer la venta %s.', orden.name)
            raise UserError(self.env._('No pude mandar el pedido al chofer. No se cambió nada: vuelve a intentarlo o '
                                       'avísale a Gerencia.')) from error
        entregas.invalidate_recordset()
        ahora_mandadas = nuevas | asignadas
        resultado = {
            'mandadas': [self._mandada_como_dict(e) for e in ahora_mandadas],
            'ya_estaban': [self._mandada_como_dict(e) for e in revision['ya'] - ahora_mandadas],
            'faltas': faltas,
            'avisos': self._avisos_whatsapp(entregas, choferes),
        }
        resultado['mensaje'] = self._mensaje_de_mandar(resultado)
        self._anotar_que_se_mando(orden, ahora_mandadas, usuario)
        if ahora_mandadas:
            # La página del chofer (el QR de la nota de entrega), también para la venta sin método que se mandó a
            # propósito. Un extra: nunca deshace lo mandado.
            try:
                with self.env.cr.savepoint():
                    self.env['dcasa.ubicacion.entrega']._de_la_venta(orden)
            except Exception:  # noqa: BLE001
                _logger.warning('Choferes: no se pudo armar la página del chofer de %s.', orden.name, exc_info=True)
        return resultado

    @api.model
    def _ofrecer_salida(self, salida, origen, usuario, sin_metodo=False):
        """Pone una salida lista en la lista de los choferes: crea su entrega, la pasa de «esperando» a «disponible» o
        vuelve a mandar la que se cerró al validar la salida («Listo en bodega»). Devuelve la entrega."""
        Entrega = self.sudo()
        entrega = Entrega.search([('picking_id', '=', salida.id)], limit=1)
        if not entrega:
            entrega = Entrega._crear_de(salida)
        elif entrega.estado == 'pendiente':
            entrega._transicion('disponible', 'pendiente', tipo='ofrece', origen=origen, usuario=usuario)
        elif entrega.estado == 'cancelada' and self._se_puede_reabrir(entrega):
            entrega._transicion('disponible', 'cancelada', tipo=reglas.TIPO_REABRE, origen=origen,
                                usuario=usuario, nota=self.env._('Lista en bodega: se mandó otra vez.'))
        if entrega.estado in ('disponible', 'tomada') and sin_metodo:
            self.env['dcasa.chofer.evento']._asentar(
                entrega, 'manda', de=entrega.estado, a=entrega.estado, origen=origen, usuario=usuario,
                nota=self.env._('La venta no tenía método de entrega: %s la mandó a domicilio (la casa está '
                                'confirmada en el mapa).', usuario.name))
        return entrega

    @api.model
    def _ofrecer_y_asignar(self, revision, choferes, unico, usuario, origen):
        """Lo que se hace de verdad al mandar (dentro del savepoint de ``_mandar_orden``): crea o pasa a «disponible»
        cada salida lista, marca quién la mandó (con su fila en el libro) y, con un solo chofer, se la asigna. Devuelve
        ``(entregas, nuevas, asignadas)``."""
        Entrega, ahora = self.sudo(), fields.Datetime.now()
        entregas = Entrega.browse()
        if choferes:
            for salida in revision['mandables']:
                entrega = self._ofrecer_salida(salida, origen, usuario, sin_metodo=revision.get('sin_metodo'))
                if entrega.estado in ('disponible', 'tomada'):
                    entregas |= entrega
        # Lo que ya estaba con los choferes también cuenta como mandado (queda la marca de quién lo mandó).
        entregas |= revision['ya']
        for entrega in entregas.filtered(lambda e: not e.mandada_el):
            entrega.write({'mandada_el': ahora, 'mandada_por_id': usuario.id})
            self.env['dcasa.chofer.evento']._asentar(
                entrega, 'manda', de=entrega.estado, a=entrega.estado, origen=origen, usuario=usuario,
                nota=self.env._('La mandó %s.', usuario.name))
        asignadas = Entrega.browse()
        if unico:
            for entrega in entregas.filtered(lambda e: e.estado == 'disponible'):
                try:
                    with self.env.cr.savepoint():
                        nota = self.env._('Se la mandó %(quien)s a %(chofer)s.', quien=usuario.name, chofer=unico.name)
                        if puede_asignar(self.env):
                            # (con quien llama, no con sudo: el origen del libro es «quien reparte» o «Gerencia»)
                            entrega.with_env(self.env)._asignar(unico, nota=nota)
                        else:
                            # Una vendedora (con su ajuste encendido) manda: se asigna en su nombre.
                            entrega.sudo()._transicion(
                                'tomada', 'disponible', tipo='asigna', origen='tienda', chofer_a=unico,
                                usuario=usuario, nota=nota)
                    asignadas |= entrega
                except UserError:
                    _logger.info('Choferes: %s no se pudo asignar a %s al mandarla; queda ofrecida.', entrega.name,
                                 unico.name, exc_info=True)
        return entregas, entregas - revision['ya'], asignadas

    @api.model
    def _mandada_como_dict(self, entrega):
        """Lo mínimo de una entrega mandada para la pantalla de quien reparte (sin cliente, sin dinero)."""
        return {'numero': entrega.name, 'estado': entrega.estado,
                'estado_texto': reglas.NOMBRES.get(entrega.estado, ''), 'chofer': entrega.chofer_id.name or '',
                'zona': entrega._zona_txt()}

    @api.model
    def _mensaje_de_mandar(self, resultado):
        """La frase que ve quien mandó: qué quedó y con quién."""
        partes = [self.env._('Listo.') if resultado['mandadas'] else self.env._('Ya estaba mandada.')]
        for entrega in resultado['mandadas']:
            if entrega['estado'] == 'tomada' and entrega['chofer']:
                partes.append(self.env._('%(numero)s quedó con %(chofer)s.', numero=entrega['numero'],
                                         chofer=entrega['chofer']))
            else:
                partes.append(self.env._('%s está en la lista de los choferes (nadie la ha tomado todavía).',
                                         entrega['numero']))
        for entrega in resultado['ya_estaban']:
            if entrega['estado'] == 'tomada' and entrega['chofer']:
                partes.append(self.env._('%(numero)s ya estaba con %(chofer)s.', numero=entrega['numero'],
                                         chofer=entrega['chofer']))
            else:
                partes.append(self.env._('%s ya estaba en la lista de los choferes.', entrega['numero']))
        if resultado['avisos']:
            partes.append(self.env._('Avísale por WhatsApp con el enlace.'))
        return ' '.join(partes)

    @api.model
    def _anotar_que_se_mando(self, orden, entregas, usuario):
        """Una nota interna en la venta (quién la mandó y a quién); un error aquí nunca deshace lo mandado."""
        if not entregas:
            return
        try:
            with self.env.cr.savepoint():
                orden.sudo().message_post(
                    body=Markup('<p>%s</p>') % escape(self.env._(
                        '🚚 %(entregas)s: la mandó %(quien)s a los choferes.',
                        entregas=', '.join(entregas.mapped('name')), quien=usuario.name)),
                    subtype_xmlid='mail.mt_note', message_type='comment',
                    author_id=self.env.ref('base.partner_root').id)
        except Exception:  # noqa: BLE001 - la nota es un extra
            _logger.warning('Choferes: no se pudo anotar en la venta %s que se mandó al chofer.', orden.name,
                            exc_info=True)

    # ------------------------------------------------------------------------
    # El aviso por WhatsApp (solo un enlace: no envía nada)
    # ------------------------------------------------------------------------

    def _enlace_whatsapp_de(self, chofer, entregas):
        """``https://api.whatsapp.com/send?phone=…&text=…`` con el texto FIJO del aviso, o ``''`` si el celular de la
        ficha no sirve para WhatsApp. Solo el nombre de pila del chofer, el número de la entrega y la zona."""
        numero = casa.numero_whatsapp(chofer.sudo().celular)
        if not numero or not entregas:
            return ''
        texto = reglas.texto_aviso_chofer(chofer.name, entregas.mapped('name'), entregas[:1]._zona_txt())
        return casa.enlace_whatsapp(numero, texto)

    @api.model
    def _avisos_whatsapp(self, entregas, choferes=None):
        """``[{'chofer', 'enlace', 'numeros'}]``: un enlace «Avisar a <nombre> por WhatsApp» por chofer. A quien ya
        lleva un pedido, el aviso de ese pedido; a los pedidos que solo están ofrecidos, un aviso para cada chofer
        con ficha activa y PIN (que decida la persona a quién escribirle)."""
        entregas = entregas.sudo().filtered(lambda e: e.estado in ('disponible', 'tomada'))
        if not entregas:
            return []
        choferes = self._choferes_que_cuentan() if choferes is None else choferes
        por_chofer = {}
        for entrega in entregas:
            destinatarios = entrega.chofer_id if entrega.estado == 'tomada' else choferes
            for chofer in destinatarios:
                por_chofer.setdefault(chofer, self.browse())
                por_chofer[chofer] |= entrega
        avisos = []
        for chofer, suyas in por_chofer.items():
            enlace = self._enlace_whatsapp_de(chofer, suyas.sorted('id'))
            if enlace:
                avisos.append({'chofer': chofer.name, 'enlace': enlace, 'numeros': suyas.sorted('id').mapped('name')})
        return avisos

    def action_avisar_whatsapp(self):
        """Botón «Avisar al chofer por WhatsApp» de la entrega: abre el enlace con el mensaje ya escrito. No envía nada:
        quien toca el botón manda el mensaje desde su WhatsApp."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        entrega = self.sudo()
        if entrega.estado not in ('disponible', 'tomada') or not entrega.chofer_id:
            raise UserError(self.env._('Solo se avisa a un chofer cuando ya lleva el pedido. Si todavía no lo lleva '
                                       'nadie, avisa desde «Mandar al chofer».'))
        enlace = self._enlace_whatsapp_de(entrega.chofer_id, entrega)
        if not enlace:
            raise UserError(self.env._('El celular de %s no sirve para WhatsApp: corrígelo en su ficha (Envíos › '
                                       'Choferes).', entrega.chofer_id.name))
        return {'type': 'ir.actions.act_url', 'url': enlace, 'target': 'new'}


class SaleOrderMandarAlChofer(models.Model):
    _inherit = 'sale.order'

    def action_dcasa_mandar_al_chofer(self):
        """Botón «Mandar al chofer» de la venta: lo manda quien reparte o Gerencia (y, con su ajuste encendido,
        una vendedora; se comprueba en el servidor). Dice qué quedó o qué falta, en palabras sencillas."""
        exigir_mandador(self.env)
        self.ensure_one()
        resultado = self.env['dcasa.chofer.entrega']._mandar_orden(self, self.env.user)
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': self.env._('Mandar al chofer'), 'message': resultado['mensaje'], 'sticky': True,
                           'type': 'success'}}
