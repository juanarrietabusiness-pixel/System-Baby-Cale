"""La entrega de un pedido a domicilio para un chofer (docs/CHOFERES.md).

Una fila por **salida de bodega a domicilio** (una venta con dos salidas tiene dos). Su estado dice dónde va:

* ``pendiente``: va a domicilio, pero la salida todavía no está lista o el pedido no está pagado completo. No se ve.
* ``disponible``: **la salida de bodega está lista y el pedido pagado completo** (así en el origen, 2026-12-10; el
  mismo criterio del panel de Bodega: ``dcasa.bodega``). Los choferes la ven (zona, kilómetros y qué lleva, sin
  dinero) y uno la toma; Gerencia o quien reparte también pueden asignarla. Bodega puede despachar
  sin chofer: entonces queda ``cancelada`` («ya no hace falta»).
* ``tomada``: un chofer la tiene; solo él ve la dirección, el teléfono y las rutas.
* ``entregada``, ``no_estuvo``, ``devuelta``: cómo salió el viaje, con nota y foto. «Se devolvió» avisa a Bodega y a
  Gerencia y **no toca inventario ni dinero**: Bodega corrige a mano lo que haga falta.

**Todo cambio de estado pasa por** :meth:`_transicion`: un ``UPDATE … WHERE estado = <el de antes>`` (compara y cambia
en un solo paso: dos choferes no toman la misma entrega aunque pidan a la vez, ni dos personas la cambian a la vez) y
su fila en el libro (``dcasa.chofer.evento``, que nadie edita). Nadie escribe ``estado`` ni ``chofer_id`` por RPC: el
ACL de este modelo es solo de lectura.
"""
import logging
import secrets
import time
from datetime import timedelta

import psycopg2
from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_barras.models.bodega import LIMITE_BUSQUEDA, dominio_pendientes
from odoo.addons.dcasa_envios.motor.tarjeta import url_ruta
from odoo.addons.dcasa_invoice.models.entrega_facil import texto_cantidad
from odoo.addons.dcasa_ubicacion.controllers.publico import buscar_en_google_maps
from odoo.addons.dcasa_ubicacion.motor import casa
from odoo.exceptions import AccessError, ConcurrencyError, UserError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from ..motor import reglas, ruta

_logger = logging.getLogger(__name__)

GRUPO_ZONA = 'dcasa_choferes.group_reparte'
# Los avisos de «pedido sin tomar» que una sola pasada del cron manda a lo más (el resto sale en la siguiente).
MAX_AVISOS_SIN_TOMAR = 50
# Cada cuánto, a lo más, una petición de un chofer vuelve a mirar qué pedidos están listos (el cron lo hace cada 5 min).
SEGUNDOS_ENTRE_SINCRONIAS = 60
_ULTIMA_SINCRONIA = {}      # base de datos → instante (time.monotonic) de la última vez
# «Listo en bodega»: las salidas validadas de los últimos tantos días se siguen ofreciendo a los choferes (y se pueden
# mandar). Más viejas, no: un pedido validado hace un mes ya se entregó o se resolvió a mano.
DIAS_LISTO_EN_BODEGA = 30


class EntregaNoDisponible(UserError):
    """La entrega ya no está como la persona la vio (otro chofer la tomó, Gerencia la soltó…)."""


class TopeDePedidos(UserError):
    """El chofer ya lleva todos los pedidos que puede llevar a la vez (el tope de Envíos › Ajustes de los choferes)."""


GRUPO_VENDEDORA = 'sales_team.group_sale_salesman'


def por_transportista(salida, pedido):
    """¿Va por un transportista de afuera (Ferguson, donde la clienta lo retira en su sucursal, o Uno Express)? Ahí
    validar la salida es dárselo al transportista: no hay chofer que marque «Entregado»."""
    metodo = salida.carrier_id or pedido.carrier_id
    return bool(metodo and any(marca in metodo._fields and metodo[marca]
                               for marca in ('dcasa_ferguson', 'dcasa_uno_express')))


def puede_asignar(env):
    """Gerencia, administradores y quien reparte (y el servidor): quienes asignan, sueltan y vuelven a
    ofrecer una entrega. Una vendedora no."""
    return env.su or env.user._dcasa_es_gerencia() or env.user.has_group(GRUPO_ZONA)


def vendedoras_organizan(env):
    """¿Está encendido «Las vendedoras ven y organizan envíos» y quien mira es del equipo de ventas?"""
    return env.user.has_group(GRUPO_VENDEDORA) and env['dcasa.chofer.ajustes']._vendedoras_ven_envios_vigente()


def ve_envios(env):
    """¿Ve dónde va cada envío (Pagado → Listo en bodega → Con el chofer → En camino → Entregado)? Quien reparte,
    Gerencia,
    los administradores y la jefatura de Inventario; las vendedoras solo con su ajuste encendido (apagado
    de fábrica: así en el origen, 19 dic 2026)."""
    usuario = env.user
    return (puede_asignar(env) or usuario.has_group('base.group_system')
            or usuario.has_group('stock.group_stock_manager') or vendedoras_organizan(env))


def puede_mandar(env):
    """Quien toca «Mandar al chofer»: quienes asignan y, con su ajuste encendido, las vendedoras."""
    return puede_asignar(env) or vendedoras_organizan(env)


def exigir_mandador(env):
    if not puede_mandar(env):
        raise AccessError(env._('Mandar un pedido al chofer es de Gerencia y de quien reparte.'))


def exigir_asignador(env):
    if not puede_asignar(env):
        raise AccessError(env._('Asignar o soltar la entrega de un chofer es de Gerencia y de quien reparte de '
                                'Ataque.'))


def origen_del_panel(env):
    """``gerencia`` o ``zona``: de dónde viene quien actúa desde el panel."""
    return 'gerencia' if env.su or env.user._dcasa_es_gerencia() else 'zona'


class DcasaChoferEntrega(models.Model):
    _name = 'dcasa.chofer.entrega'
    _description = 'Entrega a domicilio para un chofer'
    _order = 'id desc'

    name = fields.Char('Entrega', required=True, readonly=True, copy=False, index=True,
                       default=lambda self: self.env['ir.sequence'].sudo().next_by_code('dcasa.chofer.entrega') or '/')
    # Lo que lleva la dirección de la entrega para el chofer: al azar y sin orden, así no se adivina de una a otra.
    codigo = fields.Char('Código en /choferes', required=True, readonly=True, copy=False, index=True,
                         default=lambda self: secrets.token_urlsafe(9))
    picking_id = fields.Many2one('stock.picking', 'Salida de bodega', required=True, readonly=True, index=True,
                                 ondelete='restrict')
    order_id = fields.Many2one('sale.order', 'Venta', required=True, readonly=True, index=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', 'Empresa', required=True, readonly=True, index=True)
    estado = fields.Selection(reglas.ESTADOS, required=True, readonly=True, default='pendiente', index=True,
                              copy=False)
    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', readonly=True, copy=False, ondelete='restrict',
                                index='btree_not_null')
    tomada_el = fields.Datetime('Tomada el', readonly=True, copy=False)
    disponible_desde = fields.Datetime(
        'Disponible desde', readonly=True, copy=False, index='btree_not_null',
        help='Desde cuándo está disponible (se reinicia si la sueltan o vuelve a quedar lista): con esto se sabe '
             'cuánto lleva sin que nadie la tome.')
    sin_tomar_avisada_el = fields.Datetime(
        'Se avisó a Bodega el', readonly=True, copy=False, index='btree_not_null',
        help='Nadie la tomó a tiempo y se avisó a Bodega y a Gerencia. Se avisa una sola vez por oferta: si la '
             'sueltan o la vuelven a ofrecer, el contador empieza de nuevo.')
    cerrada_el = fields.Datetime('Cerrada el', readonly=True, copy=False, index='btree_not_null')
    intento = fields.Integer('Intento', default=1, readonly=True, copy=False,
                             help='Cuántas veces se ha ofrecido esta entrega (sube al volver a ofrecerla tras un «no '
                                  'estuvo en casa»).')
    evento_ids = fields.One2many('dcasa.chofer.evento', 'entrega_id', string='Libro de la entrega', readonly=True)
    cliente_id = fields.Many2one('res.partner', related='order_id.partner_id', string='Cliente')
    zona = fields.Char('Zona', compute='_compute_vista')
    km = fields.Float('Km desde la bodega', compute='_compute_vista')
    productos = fields.Text('Qué lleva', compute='_compute_vista')
    fecha_prometida = fields.Char('Fecha prometida', compute='_compute_vista')
    ultima_nota = fields.Text('Última nota', compute='_compute_ultima_nota')
    en_camino_el = fields.Datetime(
        'Va en camino desde', readonly=True, copy=False,
        help='Cuándo el chofer tocó «Ya voy en camino» (antes de eso el pedido está «Con el chofer»).')
    entregada_a_mano_por_id = fields.Many2one(
        'res.users', 'Marcada entregada a mano por', readonly=True, copy=False, ondelete='set null',
        help='El chofer no la marcó: Gerencia o quien reparte dijeron «Entregado» a mano, con una nota.')

    _una_por_salida = models.Constraint('UNIQUE(picking_id)', 'Esa salida de bodega ya tiene su entrega.')
    _codigo_unico = models.Constraint('UNIQUE(codigo)', 'Ese código ya existe.')
    _chofer_si_tomada = models.Constraint(
        "CHECK(estado <> 'tomada' OR chofer_id IS NOT NULL)", 'Una entrega tomada tiene su chofer.')

    # ------------------------------------------------------------------------
    # Lo que ve el panel
    # ------------------------------------------------------------------------

    def _destino(self):
        """El contacto de entrega de la venta (con ``sudo``)."""
        self.ensure_one()
        orden = self.order_id.sudo()
        return orden.partner_shipping_id or orden.partner_id

    def _zona_txt(self):
        """«Barrio Colón, La Chorrera»: la zona, nunca la dirección exacta (lo que ve el chofer antes de tomarla)."""
        destino = self._destino()
        return destino._dcasa_ubic_donde() or destino.city or ''

    def _km_valor(self):
        return self._destino().dcasa_ubic_lugar_id.km or 0.0

    def _ruta_zona_url(self):
        """El enlace de Google Maps de la bodega al **centro de la zona** (el punto del catálogo de lugares de envío),
        o ``''``. Nunca el punto de la casa: es lo único de ruta que se enseña antes de tomar el pedido."""
        lugar = self._destino().dcasa_ubic_lugar_id
        punto = reglas.punto_de_zona(lugar.lat, lugar.lon, lugar.tipo) if lugar else ''
        salida = self._punto_de_salida()
        return url_ruta(punto, salida) if punto else ''

    def _punto_de_salida(self):
        """De dónde salen los pedidos: el punto de salida de la tarifa de envíos (``''`` si no está puesto)."""
        # Una sola lectura por transacción: la lista del chofer lo pide una vez por cada pedido.
        cache = self.env.cr.cache
        if 'dcasa_choferes.punto_de_salida' not in cache:
            cache['dcasa_choferes.punto_de_salida'] = self.env['dcasa.envio.tarifa'].sudo()._vigente().origen or ''
        return cache['dcasa_choferes.punto_de_salida']

    def _clave_de_cercania(self):
        """Con qué se ordena en la lista del chofer: lo más cerca de la bodega primero y la misma zona junta (la misma
        zona y los mismos km que ya ve el chofer; ``motor/reglas.py::clave_de_cercania``). El empate lo desempata el
        orden de llegada."""
        self.ensure_one()
        return reglas.clave_de_cercania(self._km_valor(), self._zona_txt(), self.id)

    def _llegada(self):
        """Desde cuándo está el pedido en la lista (cuando quedó disponible; si no se sabe, cuando se creó)."""
        self.ensure_one()
        return self.disponible_desde or self.create_date

    def _clave_de_orden(self, orden):
        """La llave de la lista del chofer según el ajuste «Orden de la lista» (``motor/reglas.py::clave_de_orden``):
        por cercanía (de fábrica), el más antiguo primero o el más lejos primero. Usa solo lo que el chofer ya ve."""
        self.ensure_one()
        return reglas.clave_de_orden(orden, self._km_valor(), self._zona_txt(), self._llegada(), self.id)

    def _llego_txt(self):
        """«llegó hace 5 min»: cuánto lleva el pedido en la lista (vacío si no se sabe)."""
        self.ensure_one()
        llegada = self._llegada()
        return reglas.llego_hace((fields.Datetime.now() - llegada).total_seconds()) if llegada else ''

    def _piezas_txt(self):
        """«3 piezas»: cuántas piezas lleva la salida (las mismas líneas que ve el chofer; sin precios)."""
        self.ensure_one()
        picking = self.picking_id.sudo()
        return reglas.piezas_txt([m.product_uom_qty for m in picking.move_ids
                                  if m.state != 'cancel' and m.product_uom_qty > 0])

    def _lineas_de_productos(self):
        """``[{'nombre', 'cantidad'}]`` de lo que lleva la salida (sin precios): lo mismo que la tarjeta de Bodega."""
        self.ensure_one()
        picking = self.picking_id.sudo()
        movimientos = picking.move_ids.filtered(lambda m: m.state != 'cancel' and m.product_uom_qty > 0)
        por_producto = {}
        for movimiento in movimientos:
            clave = (movimiento.product_id.id, movimiento.product_uom.id)
            linea = por_producto.setdefault(clave, {
                'nombre': movimiento.product_id.with_context(display_default_code=False).display_name or '',
                'cantidad': 0.0})
            linea['cantidad'] += movimiento.product_uom_qty
        return [{'nombre': linea['nombre'], 'cantidad': texto_cantidad(linea['cantidad'])}
                for linea in por_producto.values()]

    def _fecha_prometida_txt(self):
        """La fecha que se le prometió a la clienta («12/12/2026»), o ``''`` si nadie prometió ninguna."""
        self.ensure_one()
        fecha, tipo = self.env['dcasa.bodega'].sudo()._fecha(self.picking_id.sudo(), self.order_id.sudo())
        return fecha.strftime('%d/%m/%Y') if fecha and tipo == 'prometida' else ''

    @api.depends('picking_id', 'order_id')
    def _compute_vista(self):
        for entrega in self:
            lineas = entrega._lineas_de_productos() if entrega.picking_id else []
            entrega.zona = entrega._zona_txt() if entrega.order_id else ''
            entrega.km = entrega._km_valor() if entrega.order_id else 0.0
            entrega.productos = '\n'.join(f"{linea['cantidad']} × {linea['nombre']}" for linea in lineas)
            entrega.fecha_prometida = entrega._fecha_prometida_txt() if entrega.picking_id else ''

    def _compute_ultima_nota(self):
        for entrega in self:
            entrega.ultima_nota = next((e.nota for e in reversed(entrega.evento_ids) if e.nota), '')

    # ------------------------------------------------------------------------
    # Lo que ve el chofer (la lista blanca de ``motor/reglas.py``)
    # ------------------------------------------------------------------------

    def _pago_del_viaje(self):
        """Lo que se le paga al chofer por este viaje, para su pantalla (``reglas.pago_limpio``). Aquí, nada: lo llena
        ``dcasa_choferes_cuentas`` con el envío que cobró la venta, y solo si Gerencia encendió que el chofer lo vea."""
        return {}

    def _con_pago(self, datos):
        """Suma la clave ``pago`` si hay algo que decir. Un error al calcularla nunca tumba la pantalla del chofer:
        queda en el registro y la página sale sin esa línea."""
        try:
            pago = reglas.pago_limpio(self._pago_del_viaje())
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise
        except Exception:  # noqa: BLE001 - el pago es un dato de más: el pedido se muestra igual
            _logger.exception('Choferes: no se pudo calcular el pago del viaje %s.', self.name)
            pago = None
        if pago:
            datos['pago'] = pago
        return datos

    def _envios_por_pagar_encendidos(self):
        """¿La empresa de esta entrega lleva los envíos por pagar al chofer? (La cuenta de ``dcasa_envios`` puesta.)"""
        self.ensure_one()
        return bool(self.sudo().company_id.dcasa_envio_cuenta_pasivo_id)

    def _vista_disponible(self):
        """La vista previa que ve cualquier chofer: número, zona, kilómetros, qué lleva, la fecha prometida, si pasa por
        peaje y la ruta hasta el centro de la zona. Nunca dirección, teléfono, nombre, precios ni la venta."""
        self.ensure_one()
        datos = {
            'codigo': self.codigo, 'numero': self.name, 'zona': self._zona_txt(),
            'km': reglas.km_txt(self._km_valor()), 'productos': self._lineas_de_productos(),
            'fecha': self._fecha_prometida_txt(), 'llego': self._llego_txt(), 'piezas': self._piezas_txt(),
            # De la ZONA (el catálogo de lugares de envío), no de la clienta: si el camino pasa por peaje y la ruta de
            # la tienda al centro del barrio.
            'peaje': bool(self._destino().dcasa_ubic_lugar_id.peaje), 'ruta_zona': self._ruta_zona_url(),
        }
        return reglas.recortar(self._con_pago(datos), reglas.CLAVES_DISPONIBLE)

    def _vista_tomada(self):
        """Lo que ve el chofer que la tomó: lo anterior más a dónde llevarla y a quién avisarle. Reutiliza la página del
        QR del comprobante (``dcasa.ubicacion.entrega``): la misma dirección, referencia, quién recibe y rutas."""
        self.ensure_one()
        datos = self._vista_disponible()
        orden = self.order_id.sudo()
        destino = self._destino()
        qr = self.env['dcasa.ubicacion.entrega']
        try:
            with self.env.cr.savepoint():
                qr = orden._dcasa_entrega_motorizado()
        except Exception:  # noqa: BLE001 - la página del chofer se arma aunque el QR no se pueda armar
            _logger.warning('Choferes: no se pudo armar la entrega del QR de %s.', orden.name, exc_info=True)
        ficha = qr._para_el_motorizado() if qr else {**destino._dcasa_ubic_resumen(), 'nombre': '', 'telefono': '',
                                                 'telefono_tel': '', 'nota': ''}
        nombre = (destino.name or orden.partner_id.name or '').strip()
        pila = nombre.split()[0] if nombre else ''
        telefono = destino.phone or orden.partner_id.phone or ''
        tienda = orden.company_id.name or ''
        respaldo = casa.telefono_de_respaldo(ficha['telefono_respaldo'])
        if respaldo and casa.mismo_telefono(respaldo['guardar'], telefono):
            respaldo = None
        punto = bool(ficha['tiene_punto'])
        datos.update({
            'cliente': pila,
            'direccion': ficha['direccion'] or ficha['direccion_mapa'],
            # La del mapa también, si es otra (la escrita manda; la del mapa ayuda a ubicarse).
            'direccion_mapa': ficha['direccion_mapa'] if ficha['direccion'] and ficha['direccion_mapa']
            and ficha['direccion_mapa'] != ficha['direccion'] else '',
            'en_camino': bool(self.en_camino_el),
            'referencia': ficha['referencia'],
            'recibe': ficha['recibe'],
            'nota_venta': ficha['nota'],
            'telefono': telefono,
            'telefono_tel': casa.tel(telefono),
            # El mensaje no lleva el número de la venta: el chofer no lo ve en ningún lado.
            'avisar_llegue': casa.enlace_whatsapp(casa.numero_whatsapp(telefono), self._texto_llegue(tienda, pila)),
            'respaldo': respaldo['guardar'] if respaldo else '',
            'respaldo_tel': respaldo['tel'] if respaldo else '',
            'respaldo_whatsapp': casa.enlace_whatsapp(respaldo['wa'], self._texto_llegue(tienda, de=pila))
            if respaldo else '',
            'waze': ficha['enlaces']['waze'] if punto else '',
            'google': ficha['enlaces']['google'] if punto else '',
            'tiene_punto': punto,
            'confiable': punto and bool(ficha['confiable']),
            'origen_punto': ficha['origen'] if punto else '',
            'sin_punto': '' if punto else buscar_en_google_maps(ficha),
            'foto_casa': bool(ficha['tiene_foto_fachada']),
            'tomada_el': fields.Datetime.to_string(self.tomada_el) if self.tomada_el else '',
            'tomada_hace': reglas.hace_txt((fields.Datetime.now() - self.tomada_el).total_seconds())
            if self.tomada_el else '',
        })
        return reglas.recortar(datos, reglas.CLAVES_TOMADA)

    def _texto_llegue(self, tienda, nombre='', de=''):
        saludo = self.env._('Hola %s', nombre) if nombre else self.env._('Hola')
        if de:
            return self.env._('%(saludo)s, soy el chofer de %(tienda)s. Ya llegué con un pedido de %(de)s 📦',
                              saludo=saludo, tienda=tienda, de=de)
        return self.env._('%(saludo)s, soy el chofer de %(tienda)s. Ya llegué con su pedido 📦', saludo=saludo,
                          tienda=tienda)

    def _vista_historial(self):
        """Lo que se le deja ver de un viaje que ya cerró: el número, la zona y cómo salió (sin dirección ni
        teléfono)."""
        self.ensure_one()
        cuando = self.cerrada_el or self.write_date
        datos = {'codigo': self.codigo, 'numero': self.name, 'zona': self._zona_txt(), 'estado': self.estado,
                 'estado_texto': reglas.NOMBRES.get(self.estado, ''),
                 'cuando': fields.Datetime.to_string(cuando) if cuando else ''}
        return reglas.recortar(self._con_pago(datos), reglas.CLAVES_HISTORIAL)

    def _fachada_jpeg(self):
        """Los bytes de la foto de la casa (solo la ve quien la tomó: el controlador lo comprueba)."""
        self.ensure_one()
        return self._destino()._dcasa_fachada_jpeg()

    # ------------------------------------------------------------------------
    # El único camino de un estado a otro
    # ------------------------------------------------------------------------

    def _transicion(self, a, de, *, tipo, origen, chofer_de=None, chofer_a=None, usuario=None, nota='', foto=None,
                    aviso=''):
        """Pasa de ``de`` a ``a`` (con ``chofer_de`` como chofer de antes y ``chofer_a`` como el de después) y lo
        anota en el libro. Compara y cambia en un solo ``UPDATE``: si la entrega ya no está como se creía (otro chofer
        la tomó, Gerencia la soltó…) no cambia nada y dice ``EntregaNoDisponible`` con ``aviso``."""
        self.ensure_one()
        if not reglas.puede_pasar(de, a, tipo=tipo):
            raise UserError(self.env._('Una entrega no puede pasar de «%(de)s» a «%(a)s».',
                                       de=reglas.NOMBRES.get(de, de), a=reglas.NOMBRES.get(a, a)))
        self.flush_recordset(['estado', 'chofer_id'])
        self.env.cr.execute(
            """UPDATE dcasa_chofer_entrega
                  SET estado = %s, chofer_id = %s, write_uid = %s, write_date = (NOW() AT TIME ZONE 'UTC')
                WHERE id = %s AND estado = %s AND chofer_id IS NOT DISTINCT FROM %s""",
            [a, chofer_a.id if chofer_a else None, self.env.uid, self.id, de, chofer_de.id if chofer_de else None])
        if self.env.cr.rowcount != 1:
            self.invalidate_recordset(['estado', 'chofer_id'])
            raise EntregaNoDisponible(aviso or self.env._('Esta entrega ya cambió: vuelve a mirar la lista.'))
        self.invalidate_recordset(['estado', 'chofer_id'])
        ahora = fields.Datetime.now()
        marcas = {}
        if de in reglas.FINALES and a not in reglas.FINALES:
            marcas['cerrada_el'] = False        # se volvió a mandar lo que se había cerrado («Listo en bodega»)
        if a == 'tomada':
            marcas['tomada_el'] = ahora
            marcas['en_camino_el'] = False      # un chofer nuevo (o el mismo otra vez): todavía no sale
        elif a in reglas.FINALES:
            marcas['cerrada_el'] = ahora
        elif a == 'disponible':
            # Cada oferta nueva (quedó lista, la soltaron o Gerencia la volvió a ofrecer) cuenta de cero: el reloj de
            # «sin tomar» arranca ahora y el aviso de la oferta anterior ya no vale (se avisa una vez por oferta).
            marcas['disponible_desde'] = ahora
            marcas['sin_tomar_avisada_el'] = False
            if de == 'tomada':
                marcas['tomada_el'] = False
                marcas['en_camino_el'] = False
        elif a == 'pendiente' and de == 'tomada':
            marcas['en_camino_el'] = False
        if marcas:
            self.sudo().write(marcas)
        self.env['dcasa.chofer.evento']._asentar(
            self, tipo, de=de, a=a, origen=origen, chofer=chofer_a or chofer_de, usuario=usuario, nota=nota, foto=foto)
        return True

    # ------------------------------------------------------------------------
    # Lo que hace el chofer (las llama el controlador, ya sabiendo quién es)
    # ------------------------------------------------------------------------

    def _chofer_activo(self, chofer):
        """El chofer (con ``sudo``) si su cuenta sirve; si no, corta con el mismo aviso de siempre."""
        chofer = chofer.sudo()
        if not chofer or not chofer.active or chofer.estado != 'activo':
            raise AccessError(self.env._('Tu cuenta no está activa. Habla con Baby Caleb.'))
        return chofer

    @api.model
    def _lleva_ahora(self, chofer):
        """Cuántos pedidos tiene tomados el chofer (los que lleva y todavía no cierra)."""
        return self.sudo().search_count([('chofer_id', '=', chofer.id), ('estado', '=', 'tomada')])

    @api.model
    def _exigir_cupo(self, chofer, cuantas=1):
        """Corta con ``TopeDePedidos`` si tomar ``cuantas`` más le pasa del tope de pedidos a la vez (Envíos › Ajustes
        de los choferes; 0 = sin tope: no pasa nada, ni se bloquea nada). Con tope, antes de contar se «apuesta» la
        ficha del chofer (un ``UPDATE`` sin cambios): si toca dos veces a la vez o entra desde dos teléfonos, la segunda
        se repite entera cuando la primera termina y cuenta bien, así nadie se pasa del tope por apurado. Solo vale
        para lo que el chofer toma por su cuenta: Gerencia y quien reparte, al asignar, deciden con su cabeza."""
        tope = self.env['dcasa.chofer.ajustes']._tope_pedidos_vigente()
        if not reglas.hay_tope(tope):
            return
        # UPDATE y no «SELECT … FOR UPDATE»: Odoo corre en REPEATABLE READ y la «foto» de la petición se toma en su
        # primera consulta, antes de esperar este candado. Con «FOR UPDATE» la segunda petición esperaba, pero al
        # despertar contaba con la foto vieja (sin lo que la primera acababa de tomar) y las dos pasaban del tope
        # (medido: 2 pedidos con tope 1). Con un UPDATE de la fila (sin cambiar nada) Postgres le contesta a la segunda
        # «could not serialize access» y Odoo repite la petición entera con una foto nueva, que sí cuenta bien.
        self.env.cr.execute('UPDATE dcasa_chofer SET id = id WHERE id = %s', [chofer.id])
        lleva = self._lleva_ahora(chofer)
        if not reglas.cabe(tope, lleva, cuantas):
            raise TopeDePedidos(reglas.mensaje_tope(tope, lleva, cuantas))

    def _tomar(self, chofer, nota=''):
        """El chofer toma la entrega. Una sola persona la gana: la segunda ve «Ya la tomó otro chofer». Si ya llevaba
        todo lo que puede llevar a la vez, no la toma (``TopeDePedidos``)."""
        self.ensure_one()
        entrega, chofer = self.sudo(), self._chofer_activo(chofer)
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no está disponible.'))
        self._exigir_cupo(chofer)
        entrega._transicion(
            'tomada', 'disponible', tipo='toma', origen='chofer', chofer_a=chofer, nota=nota,
            aviso=self.env._('Ya la tomó otro chofer. Mira la lista: puede haber más pedidos.'))
        return True

    def _tomar_varias(self, chofer):
        """El chofer toma **varias entregas juntas** (``self``): un viaje por lote. Cada una pasa por su propia
        transición y deja su propia línea en el libro (cada pedido sigue con su estado y su libro). Si el tope no deja
        tomar todas, no toma ninguna y dice cuántas caben. Las que otro chofer ganó mientras tanto no frenan a las
        demás. Devuelve ``(tomadas, perdidas)``; si no tomó ninguna, ``EntregaNoDisponible``."""
        entregas, chofer = self.sudo(), self._chofer_activo(chofer)
        vivas = entregas.browse()
        for entrega in entregas:
            if not entrega._ya_no_hace_falta():
                vivas |= entrega
        if not vivas:
            raise EntregaNoDisponible(self.env._('Esos pedidos ya no están disponibles. Mira la lista.'))
        self._exigir_cupo(chofer, len(vivas))
        nota = self.env._('Tomó %s pedidos a la vez.', len(entregas)) if len(entregas) > 1 else ''
        tomadas = entregas.browse()
        for entrega in vivas:
            try:
                with self.env.cr.savepoint():
                    entrega._transicion('tomada', 'disponible', tipo='toma', origen='chofer', chofer_a=chofer,
                                        nota=nota, aviso=self.env._('Ya la tomó otro chofer.'))
                tomadas |= entrega
            except EntregaNoDisponible:
                continue
        if not tomadas:
            raise EntregaNoDisponible(self.env._('Ya los tomó otro chofer. Mira la lista: puede haber más pedidos.'))
        return tomadas, entregas - tomadas

    def _dejar(self, chofer, motivo=''):
        """El chofer **deja** un pedido que había tomado: vuelve a «disponible» para que lo tome otro (o Gerencia y la
        Zona se lo asignen). Pide un motivo corto y queda en el libro con su nombre. Pasa por ``_soltar`` (el mismo
        camino que el botón «Soltar» del panel), así que es una oferta nueva como cualquier otra: el reloj de «pedido
        sin tomar» empieza de cero y se avisa una sola vez en esa oferta. Dejarlo dos veces (doble toque) no repite
        nada: la segunda ve que ya no lo lleva."""
        self.ensure_one()
        entrega, chofer = self.sudo(), self._chofer_activo(chofer)
        problema = reglas.problema_de_motivo(motivo)
        if problema:
            raise UserError(problema)
        entrega.invalidate_recordset(['estado', 'chofer_id'])
        if entrega.estado != 'tomada' or entrega.chofer_id != chofer:
            raise EntregaNoDisponible(self.env._('Este pedido ya no lo llevas tú o ya lo dejaste. Mira tu lista.'))
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no hace falta (se canceló).'))
        entrega._soltar(self.env._('El chofer lo dejó. Motivo: %s', reglas.motivo_limpio(motivo)), origen='chofer')
        return True

    def _ruta_sugerida(self):
        """Las entregas de ``self`` (las que lleva un chofer) en el orden sugerido de paradas: ver ``motor/ruta.py``.
        Solo sugiere, con los puntos que ya tenemos y la distancia en línea recta; las que no tienen punto en el mapa
        van al final. Devuelve un recordset en ese orden. No agrega ningún dato al chofer: solo ordena."""
        origen = ruta.punto_de_texto(self._punto_de_salida())
        paradas = [{'id': entrega.id, 'punto': entrega._destino()._dcasa_ubic_punto(), 'km': entrega._km_valor(),
                    'zona': entrega._zona_txt(), 'desempate': entrega.id} for entrega in self.sudo()]
        por_id = {entrega.id: entrega for entrega in self.sudo()}
        return self.sudo().browse([por_id[i].id for i in ruta.ordenar_paradas(paradas, origen)])

    def _regresa_a_la_tienda(self):
        """¿Un chofer la dejó cuando ya había salido y Bodega todavía no la recibe? (``models/disponibilidad.py``.)"""
        return bool(self._fields.get('regresa_a_tienda_el') and self.regresa_a_tienda_el)

    def _ya_no_hace_falta(self):
        """¿La salida o la venta se cancelaron? (Si es así se cierra la entrega y no se toma.)"""
        self.ensure_one()
        picking, orden = self.picking_id.sudo(), self.order_id.sudo()
        if picking.state == 'cancel' or orden.state == 'cancel':
            de = self.estado
            if reglas.puede_pasar(de, 'cancelada'):
                self._transicion('cancelada', de, tipo='cancela', origen='sistema', chofer_de=self.chofer_id,
                                 chofer_a=self.chofer_id, nota=self.env._('Se canceló la salida o la venta.'))
            return True
        return False

    def _marcar(self, chofer, resultado, nota='', foto=None):
        """El chofer que la lleva dice cómo salió: ``entregada``, ``no_estuvo`` o ``devuelta``, con nota
        (obligatoria si no
        se entregó) y foto opcional (los bytes tal cual llegaron: se limpian aquí, sin EXIF). Si la foto no sirve, no se
        cambia nada. Marcar dos veces no repite nada: la segunda ve que ya está."""
        self.ensure_one()
        entrega, chofer = self.sudo(), chofer.sudo()
        problema = reglas.problema_de_nota(resultado, nota)
        if problema:
            raise UserError(problema)
        jpeg = casa.procesar_foto(foto) if foto else None     # FotoInvalida (UserError) antes de cambiar nada
        if not chofer or not chofer.active or chofer.estado != 'activo':
            raise AccessError(self.env._('Tu cuenta no está activa. Habla con Baby Caleb.'))
        tipo = {'entregada': 'entrega', 'no_estuvo': 'no_estuvo', 'devuelta': 'devuelve'}[resultado]
        entrega._transicion(
            resultado, 'tomada', tipo=tipo, origen='chofer', chofer_de=chofer, chofer_a=chofer, nota=nota, foto=jpeg,
            aviso=self.env._('Esta entrega ya no la llevas tú o ya la marcaste. Mira tu lista.'))
        entrega._anotar_en_la_venta(reglas.RESULTADOS[resultado]['texto'], chofer.name, nota)
        if resultado == 'devuelta':
            entrega._avisar_devuelta(chofer.name, nota)
        return True

    # ------------------------------------------------------------------------
    # Lo que hacen Gerencia y quien reparte (botones del panel)
    # ------------------------------------------------------------------------

    def _asignar(self, chofer, nota=''):
        """Le da la entrega a ``chofer`` (disponible o ya tomada por otro). Quien actúa se comprueba en el botón."""
        self.ensure_one()
        exigir_asignador(self.env)
        entrega, chofer = self.sudo(), chofer.sudo()
        if not chofer or not chofer.active or chofer.estado != 'activo':
            raise UserError(self.env._('Ese chofer no está activo: no se le puede asignar nada.'))
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no hace falta (se canceló).'))
        if entrega.estado not in ('disponible', 'tomada'):
            raise UserError(self.env._('Solo se asigna una entrega disponible o que ya lleva un chofer.'))
        if entrega.chofer_id == chofer and entrega.estado == 'tomada':
            raise UserError(self.env._('%s ya lleva esta entrega.', chofer.name))
        entrega._transicion(
            'tomada', entrega.estado, tipo='asigna', origen=origen_del_panel(self.env), chofer_de=entrega.chofer_id,
            chofer_a=chofer, usuario=self.env.user, nota=nota,
            aviso=self.env._('Esta entrega cambió mientras la asignabas: vuelve a mirarla.'))
        return True

    def _soltar(self, nota='', origen=None, usuario=None):
        """La entrega vuelve a estar disponible y el chofer deja de verla."""
        self.ensure_one()
        entrega = self.sudo()
        entrega._transicion(
            'disponible', 'tomada', tipo='libera', origen=origen or origen_del_panel(self.env),
            chofer_de=entrega.chofer_id, chofer_a=None, usuario=usuario or (self.env.user if origen is None else None),
            nota=nota, aviso=self.env._('Esta entrega ya no está tomada: vuelve a mirarla.'))
        return True

    def _reofrecer(self, nota=''):
        """Tras un «no estuvo en casa», Gerencia decide ofrecerla otra vez (otro intento)."""
        self.ensure_one()
        exigir_asignador(self.env)
        entrega = self.sudo()
        entrega._transicion(
            'disponible', 'no_estuvo', tipo='reofrece', origen=origen_del_panel(self.env), chofer_de=entrega.chofer_id,
            chofer_a=None, usuario=self.env.user, nota=nota,
            aviso=self.env._('Esta entrega ya no está en «No estuvo en casa»: vuelve a mirarla.'))
        entrega.write({'intento': entrega.intento + 1, 'cerrada_el': False})
        return True

    def action_asignar(self):
        """Botón «Asignar a un chofer»: abre la ventana para escoger quién."""
        exigir_asignador(self.env)
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': self.env._('Asignar %s', self.name),
                'res_model': 'dcasa.chofer.asignar', 'view_mode': 'form', 'target': 'new',
                'context': {'default_entrega_id': self.id}}

    def action_liberar(self):
        """Botón «Soltar»: la entrega vuelve a estar disponible para todos."""
        exigir_asignador(self.env)
        for entrega in self:
            entrega._soltar(self.env._('La soltó %s desde el panel.', self.env.user.name))
        return True

    def action_reofrecer(self):
        """Botón «Volver a ofrecer»: tras un «no estuvo en casa», otro intento."""
        exigir_asignador(self.env)
        for entrega in self:
            entrega._reofrecer(self.env._('Gerencia o quien reparte la volvió a ofrecer (%s).', self.env.user.name))
        return True

    def action_actualizar(self):
        """Botón «Actualizar» de la lista: mira qué pedidos ya están listos. Corre con los permisos del servidor, pero
        solo si quien lo toca puede ver estas entregas."""
        self.check_access('read')
        self.env['dcasa.chofer.entrega']._sincronizar()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    # ------------------------------------------------------------------------
    # Avisos y notas
    # ------------------------------------------------------------------------

    def _anotar_en_la_venta(self, resultado, chofer, nota):
        """Una nota interna en la venta de cómo salió el viaje (quien la lea ve quién y qué dijo)."""
        self.ensure_one()
        texto = self.env._('🚚 %(entrega)s: %(resultado)s por %(chofer)s.', entrega=self.name, resultado=resultado,
                           chofer=chofer)
        if nota:
            texto += ' ' + self.env._('Nota: %s', reglas.nota_limpia(nota))
        try:
            with self.env.cr.savepoint():
                self.order_id.sudo().message_post(
                    body=Markup('<p>%s</p>') % escape(texto), subtype_xmlid='mail.mt_note', message_type='comment',
                    author_id=self.env.ref('base.partner_root').id)
        except Exception:  # noqa: BLE001 - la nota es un extra: nunca desmarca el viaje
            _logger.warning('Choferes: no se pudo anotar el viaje de %s en la venta.', self.name, exc_info=True)

    def _quienes_reciben_la_devolucion(self):
        """Gerencia y los administradores de Inventario (la jefatura de Bodega): usuarios internos y activos."""
        grupos = self.env.ref('dcasa_base.group_gerencia') | self.env.ref('stock.group_stock_manager')
        return self.env['res.users'].sudo().search(
            [('all_group_ids', 'in', grupos.ids), ('share', '=', False)], limit=20)

    def _avisar_devuelta(self, chofer, nota):
        """«Se devolvió»: avisa a Bodega y a Gerencia (un mensaje en la salida, con su bandeja, y una tarea para cada
        quien). NO mueve inventario ni dinero: Bodega recibe la mercancía y corrige a mano; Gerencia decide lo del
        viaje y lo del pedido. Nunca hace fallar el viaje marcado."""
        self.ensure_one()
        picking = self.picking_id.sudo()
        resumen = self.env._('El pedido de %(entrega)s se devolvió (lo llevaba %(chofer)s).', entrega=self.name,
                             chofer=chofer)
        detalle = self.env._('Nota del chofer: %s', reglas.nota_limpia(nota))
        try:
            with self.env.cr.savepoint():
                destinatarios = self._quienes_reciben_la_devolucion()
                picking.message_post(
                    body=Markup('<p>🔁 <b>%s</b><br/>%s<br/>%s</p>') % (
                        escape(resumen), escape(detalle),
                        escape(self.env._('Bodega: cuando llegue la mercancía, corrígela a mano. Gerencia: decide '
                                          'qué pasa con el viaje y con el pedido. Esto no movió inventario ni '
                                          'dinero.'))),
                    partner_ids=destinatarios.partner_id.ids, subtype_xmlid='mail.mt_note', message_type='comment',
                    author_id=self.env.ref('base.partner_root').id)
                for usuario in destinatarios:
                    picking.with_context(mail_activity_quick_update=True).activity_schedule(
                        'mail.mail_activity_data_todo', user_id=usuario.id,
                        summary=self.env._('Se devolvió un pedido (%s)', self.name)[:200],
                        note=Markup('<p>%s</p>') % escape(f'{resumen} {detalle}'))
        except Exception:  # noqa: BLE001
            _logger.exception('Choferes: no se pudo avisar la devolución de %s a Bodega y Gerencia.', self.name)

    # ------------------------------------------------------------------------
    # «Pedido sin tomar»: el aviso a Bodega
    # ------------------------------------------------------------------------

    def _reclamar_aviso_sin_tomar(self):
        """Marca, en un solo ``UPDATE``, que a esta entrega ya se le avisó a Bodega: solo gana quien la encuentra
        todavía disponible y sin aviso (si un chofer la acaba de tomar, o dos cron corren a la vez, el segundo no
        avisa). Devuelve si ganó."""
        self.ensure_one()
        self.flush_recordset(['estado', 'sin_tomar_avisada_el'])
        self.env.cr.execute(
            """UPDATE dcasa_chofer_entrega
                  SET sin_tomar_avisada_el = (NOW() AT TIME ZONE 'UTC')
                WHERE id = %s AND estado = 'disponible' AND sin_tomar_avisada_el IS NULL""", [self.id])
        self.invalidate_recordset(['sin_tomar_avisada_el'])
        return self.env.cr.rowcount == 1

    def _avisar_sin_tomar_a_bodega(self, minutos):
        """El mensaje en la salida de bodega, con su bandeja para Gerencia y la jefatura de Inventario (los mismos que
        reciben «se devolvió»), y la línea en el libro. Sin dinero, sin dirección exacta y sin teléfono: solo el
        número, la zona y qué hacer. No mueve nada."""
        self.ensure_one()
        picking = self.picking_id.sudo()
        zona = self._zona_txt()
        resumen = self.env._('Nadie ha tomado el pedido %(entrega)s%(zona)s en %(minutos)s minutos.',
                             entrega=self.name, zona=f' ({zona})' if zona else '', minutos=minutos)
        consejo = self.env._('Sigue disponible para los choferes. Bodega puede despacharlo sin chofer, o Gerencia y la '
                             'Zona pueden asignarlo en Envíos › Entregas de los choferes.')
        destinatarios = self._quienes_reciben_la_devolucion()
        picking.message_post(
            body=Markup('<p>⏱ <b>%s</b><br/>%s</p>') % (escape(resumen), escape(consejo)),
            partner_ids=destinatarios.partner_id.ids, subtype_xmlid='mail.mt_note', message_type='comment',
            author_id=self.env.ref('base.partner_root').id)
        self.env['dcasa.chofer.evento']._asentar(
            self, 'sin_tomar', de='disponible', a='disponible', origen='sistema',
            nota=self.env._('Se avisó a Bodega y a Gerencia: nadie la tomó en %s minutos.', minutos))

    @api.model
    def _avisar_sin_tomar(self):
        """Avisa a Bodega **una sola vez por oferta** de cada entrega que lleva más de N minutos disponible sin que
        nadie la tome (N sale de ``dcasa.chofer.ajustes``: 20 de fábrica y 0 lo apaga). Una oferta nueva (la suelta
        alguien o Gerencia la vuelve a ofrecer) empieza de cero y puede avisar otra vez. No avisa lo que ya tomaron,
        cancelaron o despacharon sin chofer, ni lo que ya avisó en esta oferta. Un fallo de un aviso no deja a los
        demás sin su turno ni hace fallar nada: se revierte ese solo aviso y se reintenta en la siguiente pasada.
        Devuelve las entregas avisadas."""
        Entrega = self.sudo()
        avisadas = Entrega.browse()
        minutos = self.env['dcasa.chofer.ajustes']._minutos_sin_tomar_vigentes()
        if not reglas.minutos_sin_tomar_validos(minutos) or minutos <= 0:
            return avisadas
        limite = fields.Datetime.now() - timedelta(minutes=minutos)
        candidatas = Entrega.search([
            ('estado', '=', 'disponible'), ('sin_tomar_avisada_el', '=', False),
            ('disponible_desde', '!=', False), ('disponible_desde', '<=', limite)], order='disponible_desde, id',
            limit=MAX_AVISOS_SIN_TOMAR)
        for entrega in candidatas:
            try:
                with self.env.cr.savepoint():
                    salida = entrega.picking_id
                    if entrega._ya_no_hace_falta() or salida.state == 'cancel' or (
                            salida.state == 'done' and not entrega._ya_salio_antes()
                            and not entrega._listo_en_bodega()):
                        continue                        # ya no hay a quién avisar (la sincronía la cierra)
                    if not entrega._reclamar_aviso_sin_tomar():
                        continue                        # la acaban de tomar, o ya se avisó
                    entrega._avisar_sin_tomar_a_bodega(minutos)
                avisadas |= entrega
            except Exception:  # noqa: BLE001 - un aviso que falla no frena a los demás ni al cron
                _logger.exception('Choferes: no se pudo avisar a Bodega que nadie toma %s.', entrega.name)
        return avisadas

    # ------------------------------------------------------------------------
    # Qué pedidos están listos (la sincronía)
    # ------------------------------------------------------------------------

    @api.model
    def _salidas_listas(self):
        """Las salidas a domicilio que ya pueden salir: el mismo criterio del panel de Bodega (salida lista con todo
        apartado, envío a domicilio y pedido pagado COMPLETO). Con ``sudo``: se calcula igual para cualquiera.

        Con «Listo en bodega» encendido (así en el origen, 19 dic 2026) también cuentan las salidas que Bodega ya
        VALIDÓ (validar es «Listo en bodega», no «Entregado»), desde que se encendió y de los últimos
        ``DIAS_LISTO_EN_BODEGA`` días, menos las de un transportista (Ferguson: validar es dárselo a él). Y una venta
        sin método de entrega cuenta si alguien ya la mandó al chofer a propósito (``mandada_el``)."""
        Bodega = self.env['dcasa.bodega'].sudo()
        pendientes = self.env['stock.picking'].sudo().search(
            dominio_pendientes(), order='scheduled_date asc, id asc', limit=LIMITE_BUSQUEDA)
        todas = pendientes | self._salidas_hechas_recientes()
        pedidos = todas.sale_id
        if not pedidos:
            return todas.browse()
        pagos = Bodega._pagos_de_pedidos(pedidos)
        flete = Bodega._productos_flete(pedidos.order_line.product_id)
        mandadas = set(self.sudo().search(
            [('picking_id', 'in', todas.ids), ('mandada_el', '!=', False)]).picking_id.ids)

        def lista(salida):
            pedido = salida.sale_id
            if not pedido or pagos.get(pedido.id) != 'pagada':
                return False
            if salida.state != 'done' and Bodega._estado(Bodega._movimientos(salida)) != 'lista':
                return False
            como = Bodega._como(salida, pedido, flete)
            if salida.state == 'done' and (como != 'envio' or por_transportista(salida, pedido)) \
                    and salida.id not in mandadas:
                return False
            return como == 'envio' or (como == 'sin_definir' and salida.id in mandadas)
        return todas.filtered(lista)

    @api.model
    def _salidas_hechas_recientes(self, dias=None, desde=None):
        """Las salidas a clientes ya validadas (``done``) que cuentan como «Listo en bodega»: desde que se encendió el
        ajuste (o desde ``desde``) y de los últimos ``dias`` días. Vacío con el ajuste apagado."""
        encendido, encendido_desde = self.env['dcasa.chofer.ajustes']._listo_en_bodega_vigente()
        Picking = self.env['stock.picking'].sudo()
        if not encendido:
            return Picking.browse()
        limite = fields.Datetime.now() - timedelta(days=dias or DIAS_LISTO_EN_BODEGA)
        corte = desde if desde is not None else encendido_desde
        if corte and corte > limite:
            limite = corte
        return Picking.search([
            ('picking_type_code', '=', 'outgoing'), ('state', '=', 'done'), ('location_dest_id.usage', '=', 'customer'),
            ('sale_id', '!=', False), ('date_done', '>=', limite)], order='date_done asc, id asc',
            limit=LIMITE_BUSQUEDA)

    def _listo_en_bodega(self):
        """¿Su salida validada quiere decir «Listo en bodega» (y no «entregado»)? Con el ajuste encendido y si no va
        por un transportista (Ferguson)."""
        self.ensure_one()
        encendido, _desde = self.env['dcasa.chofer.ajustes']._listo_en_bodega_vigente()
        return encendido and not por_transportista(self.picking_id.sudo(), self.order_id.sudo())

    @api.model
    def _crear_de(self, salida):
        """La entrega de esa salida (la crea ``disponible`` si no existe; si dos procesos la crean a la vez, queda
        una)."""
        try:
            with self.env.cr.savepoint():
                entrega = self.sudo().create({
                    'picking_id': salida.id, 'order_id': salida.sale_id.id, 'company_id': salida.company_id.id,
                    'estado': 'disponible', 'disponible_desde': fields.Datetime.now()})
        except psycopg2.IntegrityError:
            return self.sudo().search([('picking_id', '=', salida.id)], limit=1)
        self.env['dcasa.chofer.evento']._asentar(entrega, 'ofrece', de=False, a='disponible', origen='sistema')
        return entrega

    @api.model
    def _sincronizar(self):
        """Pone al día los estados con lo que pasa en bodega y en caja: lo que ya está listo y pagado queda
        ``disponible``; lo que dejó de estarlo vuelve a ``pendiente``; y lo que Bodega despachó sin chofer o se
        canceló queda ``cancelada`` («ya no hace falta»). Una entrega ``tomada`` no se toca salvo que se cancele.
        Nunca falla."""
        try:
            with self.env.cr.savepoint():
                self._sincronizar_en_serio()
        except Exception:  # noqa: BLE001 - la lista del chofer sale igual con lo que había
            _logger.exception('Choferes: no se pudo poner al día qué pedidos están listos.')
            return False
        return True

    @api.model
    def _sincronizar_en_serio(self):
        Entrega = self.sudo()
        # «Solo los que manda quien reparte o Gerencia» (de fábrica): lo listo NO se ofrece solo; solo lo que ya se
        # mandó
        # (``mandada_el``) vuelve a ofrecerse por sí mismo si dejó de estar listo y volvió a estarlo.
        solo_lo_que_se_manda = self.env['dcasa.chofer.ajustes']._modo_ofrecer_vigente() == reglas.MODO_ZONA
        listas = self._salidas_listas()
        existentes = Entrega.search([('picking_id', 'in', listas.ids)])
        por_salida = {entrega.picking_id.id: entrega for entrega in existentes}
        for salida in listas:
            entrega = por_salida.get(salida.id)
            if not entrega:
                if not solo_lo_que_se_manda:
                    Entrega._crear_de(salida)
            elif entrega.estado == 'pendiente' and (not solo_lo_que_se_manda or entrega.mandada_el) \
                    and not entrega._reprogramada_a_futuro() and not entrega._regresa_a_la_tienda():
                # (Lo reprogramado para otro día no se ofrece antes de ese día: la clienta no estará.)
                entrega._transicion('disponible', 'pendiente', tipo='ofrece', origen='sistema')
        # Lo que ya no está listo.
        abiertas = Entrega.search([('estado', 'in', ('pendiente', 'disponible', 'tomada')),
                                   ('picking_id', 'not in', listas.ids)])
        for entrega in abiertas:
            salida, orden = entrega.picking_id, entrega.order_id
            if salida.state == 'done' and orden.state != 'cancel' and (
                    entrega._ya_salio_antes() or entrega._listo_en_bodega()):
                # Bodega validó la salida cuando se la dio al chofer y el viaje no se pudo hacer (se volvió a ofrecer o
                # se reprogramó), o validar es «Listo en bodega» (así en el origen, 19 dic 2026): no es «la despachó
                # sin chofer» ni «dejó de estar lista». Se queda como está: el chofer marca «Entregado».
                continue
            if salida.state == 'cancel' or orden.state == 'cancel':
                entrega._transicion('cancelada', entrega.estado, tipo='cancela', origen='sistema',
                                    chofer_de=entrega.chofer_id, chofer_a=entrega.chofer_id,
                                    nota=self.env._('Se canceló la salida o la venta.'))
            elif salida.state == 'done' and entrega.estado != 'tomada':
                entrega._transicion('cancelada', entrega.estado, tipo='cancela', origen='sistema',
                                    nota=self.env._('Bodega la despachó sin chofer.'))
            elif entrega.estado == 'disponible':
                entrega._transicion('pendiente', 'disponible', tipo='espera', origen='sistema')

    @api.model
    def _sincronizar_si_hace_falta(self, cada=SEGUNDOS_ENTRE_SINCRONIAS):
        """Como ``_sincronizar``, pero no más de una vez cada ``cada`` segundos en este proceso (la lista de cada chofer
        la pide seguido). Devuelve si la hizo."""
        ahora, base = time.monotonic(), self.env.cr.dbname
        if ahora - _ULTIMA_SINCRONIA.get(base, -1e9) < cada:
            return False
        _ULTIMA_SINCRONIA[base] = ahora
        return self._sincronizar()

    @api.model
    def _cron_sincronizar(self):
        """El cron (cada 5 minutos): pone al día qué está listo y, con eso al día, avisa a Bodega de lo que nadie toma.
        Si la sincronía no pudo, no avisa (podría avisar de algo que Bodega ya despachó)."""
        listo = self._sincronizar()
        _ULTIMA_SINCRONIA[self.env.cr.dbname] = time.monotonic()
        if listo:
            self._avisar_sin_tomar()
