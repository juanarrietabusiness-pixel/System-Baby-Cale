"""El enlace de pago vence y no cobra lo agotado (de D'CASA, 2026-12-22; en Baby Caleb desde el 2026-12-23).

Una cotización no aparta la mercancía: si la clienta paga horas después con un enlace viejo, puede pagar algo que ya se
vendió. Las dos reglas, en un solo lugar:

1. **El enlace vence.** Al sacarlo (Conversaciones › «Enlace de pago», Brian, o Ventas › ⚙ › «Generar un enlace de
   pago») la venta guarda hasta cuándo vale: ahora + las horas de Ajustes de Juan. La página del pedido dice cuánto
   queda; pasada la hora ya no deja pagar. Sacarlo otra vez da otras horas completas. Una venta a la que nunca se le
   sacó un enlace no vence: la tienda en línea, la cotización por correo y el enlace de tarjeta que da el asistente
   siguen igual.
2. **No se cobra lo agotado.** Antes de abrir el pago de una COTIZACIÓN con enlace se mira, producto por producto, lo
   libre en bodega (existencias − lo apartado para otros pedidos). Si algo ya no alcanza, el pago no se abre: la clienta
   lee qué se agotó, y a quien la atiende (o a Gerencia) le llega el aviso: nota y tarea en la venta, y Telegram.

Ninguna de las dos toca un pago que ya empezó: solo deciden si se abre uno nuevo.
"""
import logging
from collections import defaultdict
from datetime import timedelta

import pytz

from odoo import SUPERUSER_ID, api, fields, models
from odoo.tools import float_compare

_logger = logging.getLogger(__name__)

ZONA_PANAMA = pytz.timezone('America/Panama')
# Mientras la clienta reintenta pagar lo agotado, al equipo le llega UN aviso en este rato (no uno por clic).
AVISO_AGOTADO_CADA = timedelta(hours=2)
ESTADOS_CON_ENLACE = ('draft', 'sent', 'sale')
COTIZACION = ('draft', 'sent')
SOLO_EL_SISTEMA = 'base.group_system'


def en_panama(momento):
    return pytz.utc.localize(momento).astimezone(ZONA_PANAMA)


def hora_bonita(momento):
    """``2026-12-22 23:15:00`` (UTC, como lo guarda Odoo) → «11:15 p. m.» en Panamá."""
    local = en_panama(momento)
    hora = local.hour % 12 or 12
    return f"{hora}:{local.minute:02d} {'a. m.' if local.hour < 12 else 'p. m.'}"


def dia_y_hora(momento, ahora=None):
    """«hoy a las 6:15 p. m.», «mañana a las 2:00 a. m.» o «el 24/12/2026 a las 9:00 a. m.», en Panamá."""
    ahora = ahora or fields.Datetime.now()
    dia, hoy = en_panama(momento).date(), en_panama(ahora).date()
    if dia == hoy:
        cuando = 'hoy'
    elif dia == hoy + timedelta(days=1):
        cuando = 'mañana'
    elif dia == hoy - timedelta(days=1):
        cuando = 'ayer'
    else:
        cuando = f'el {dia:%d/%m/%Y}'
    return f'{cuando} a las {hora_bonita(momento)}'


def cuanto_falta(segundos):
    """«7 h 42 min», «25 min» o «menos de 1 min»."""
    minutos = int(max(segundos, 0) // 60)
    if minutos < 1:
        return 'menos de 1 min'
    horas, minutos = divmod(minutos, 60)
    return f'{horas} h {minutos} min' if horas else f'{minutos} min'


class SaleOrderEnlaceVigencia(models.Model):
    _inherit = 'sale.order'

    dcasa_enlace_vence = fields.Datetime(
        'El enlace de pago vence', readonly=True, copy=False,
        help='Hasta cuándo se puede pagar con el último enlace de pago que se sacó de esta venta. Lo pone el sistema '
             'al sacar el enlace (las horas salen de Ajustes de Juan). Vacío: nunca se sacó un enlace y la venta '
             'no vence por esto.')
    dcasa_enlace_agotado_aviso = fields.Datetime(
        'Último aviso de «se agotó» al pagar', readonly=True, copy=False, groups=SOLO_EL_SISTEMA)

    # ------------------------------------------------------------------
    # 1. El vencimiento
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_marcar_enlace(self):
        """Arranca el reloj del enlace: vale desde ahora y por las horas de Ajustes. Devuelve hasta cuándo."""
        vence = self.env['dcasa.juan.ajustes'].obtener()._enlace_linea_vence()
        self.sudo().write({'dcasa_enlace_vence': vence})
        return vence

    @api.private
    def _dcasa_enlace_vencido(self):
        """¿Esta venta tiene un enlace de pago y ya pasó su hora? Solo cuenta mientras quede algo por cobrar."""
        self.ensure_one()
        orden = self.sudo()
        return bool(
            orden.dcasa_enlace_vence and orden.state in ESTADOS_CON_ENLACE
            and fields.Datetime.now() >= orden.dcasa_enlace_vence
            and orden.currency_id.compare_amounts(orden.amount_paid, orden.amount_total) < 0)

    @api.private
    def _dcasa_enlace_reloj(self):
        """Lo que pinta la página del pedido: ``None`` (sin enlace) o ``{'vencido', 'vence', 'texto', 'segundos'}``."""
        self.ensure_one()
        orden = self.sudo()
        if not orden.dcasa_enlace_vence or orden.state not in ESTADOS_CON_ENLACE \
                or orden.currency_id.compare_amounts(orden.amount_paid, orden.amount_total) >= 0:
            return None
        ahora = fields.Datetime.now()
        segundos = (orden.dcasa_enlace_vence - ahora).total_seconds()
        return {
            'vencido': segundos <= 0,
            'vence': dia_y_hora(orden.dcasa_enlace_vence, ahora),
            'falta': cuanto_falta(segundos),
            'segundos': max(int(segundos), 0),
        }

    def _has_to_be_paid(self):
        """Override de ``sale``: con el enlace vencido, la página ya no ofrece pagar («Pagar ahora» ni la ventana)."""
        return super()._has_to_be_paid() and not self._dcasa_enlace_vencido()

    # ------------------------------------------------------------------
    # 2. Lo agotado
    # ------------------------------------------------------------------

    @api.private
    def _dcasa_enlace_agotados(self):
        """Los productos de esta COTIZACIÓN que ya no alcanzan en bodega: ``[(producto, pide, libres)]``. Cuenta lo
        libre (existencias − lo apartado para pedidos confirmados), sumando las líneas del mismo producto en su unidad.
        Una venta confirmada no se revisa (lo suyo ya está apartado), ni un producto que no controla inventario."""
        self.ensure_one()
        orden = self.sudo()
        if orden.state not in COTIZACION:
            return []
        pedido = defaultdict(float)
        for linea in orden.order_line:
            producto = linea.product_id
            if linea.display_type or not producto or not producto.is_storable or linea.product_uom_qty <= 0:
                continue
            unidad = linea.product_uom_id or producto.uom_id
            pedido[producto] += unidad._compute_quantity(linea.product_uom_qty, producto.uom_id)
        faltan = []
        for producto, pide in pedido.items():
            libres = max(producto.with_company(orden.company_id).free_qty, 0.0)
            if float_compare(pide, libres, precision_rounding=producto.uom_id.rounding) > 0:
                faltan.append((producto, pide, libres))
        return faltan

    @api.private
    def _dcasa_enlace_frenar_agotados(self):
        """Lo que se agotó de esta venta, si por eso no se debe cobrar en línea (y deja el aviso hecho)."""
        self.ensure_one()
        if not self.sudo().dcasa_enlace_vence or \
                not self.env['dcasa.juan.ajustes'].obtener().enlace_linea_frenar_agotados:
            return []
        faltan = self._dcasa_enlace_agotados()
        if faltan:
            self._dcasa_enlace_avisar_agotado(faltan)
        return faltan

    @api.private
    def _dcasa_enlace_quien_atiende(self):
        """A quién se le avisa: la vendedora de la venta (si es una persona activa del equipo), si no Gerencia."""
        self.ensure_one()
        vendedora = self.sudo().user_id
        if vendedora and vendedora.active and not vendedora.share:
            return vendedora
        grupo = self.env.ref('dcasa_base.group_gerencia', raise_if_not_found=False)
        if not grupo:
            return self.env['res.users']
        return self.env['res.users'].sudo().search(
            [('all_group_ids', 'in', grupo.ids), ('share', '=', False), ('active', '=', True)]).filtered(
            lambda u: not u._is_superuser() and not u._brian_es_agente())

    @api.private
    def _dcasa_enlace_avisar_agotado(self, faltan):
        """El aviso de «la clienta quiso pagar y se agotó». Va con su PROPIA conexión a la base: el intento de pago
        se deshace (no se abre), pero el aviso tiene que quedar. Uno cada ``AVISO_AGOTADO_CADA`` por venta. Nunca
        falla: si no se puede avisar, queda en el registro del servidor."""
        self.ensure_one()
        orden_id = self.id
        productos = [(producto.display_name, pide, libres) for producto, pide, libres in faltan]
        # Lo pendiente de esta petición, a la base antes de abrir la otra conexión (que solo ve lo escrito).
        self.env.flush_all()
        try:
            with self.env.registry.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, {})
                orden = env['sale.order'].browse(orden_id).exists()
                if not orden:
                    return
                orden._dcasa_enlace_escribir_aviso(productos)
        except Exception:   # noqa: BLE001 — el aviso nunca cambia lo que ve el cliente
            _logger.warning('Enlace de pago: no se pudo avisar que %s tiene productos agotados.', self.name,
                            exc_info=True)

    @api.private
    def _dcasa_enlace_escribir_aviso(self, productos):
        """La nota, la tarea y el Telegram de «se agotó», con la conexión que ya tiene esta venta."""
        self.ensure_one()
        orden, env = self.sudo(), self.env
        ahora = fields.Datetime.now()
        if orden.dcasa_enlace_agotado_aviso and ahora - orden.dcasa_enlace_agotado_aviso < AVISO_AGOTADO_CADA:
            return
        orden.dcasa_enlace_agotado_aviso = ahora
        lista = '\n'.join(f'• {nombre}: pide {pide:g}, quedan {libres:g}' for nombre, pide, libres in productos)
        texto = env._(
            '🔴 %(cliente)s quiso pagar %(pedido)s con el enlace, pero se agotó:\n%(lista)s\nNo se le cobró '
            'nada. Escríbele hoy con otra opción.',
            cliente=orden.partner_id.display_name or '-', pedido=orden.name, lista=lista)
        orden.message_post(body=texto, message_type='comment', subtype_xmlid='mail.mt_note')
        personas = orden._dcasa_enlace_quien_atiende()
        if personas:
            orden.activity_schedule(
                'mail.mail_activity_data_todo', user_id=personas[0].id,
                summary=env._('La clienta quiso pagar algo agotado'), note=texto)
            for enlace in env['brian.telegram.enlace'].search([
                    ('activo', '=', True), ('user_id', 'in', personas.ids)]):
                enlace._enviar(enlace.chat_id, texto)

    @api.private
    def _dcasa_enlace_mensaje_agotado(self, faltan):
        """Lo que lee el cliente cuando no se abre el pago por algo agotado."""
        nombres = ', '.join(producto.display_name for producto, _pide, _libres in faltan)
        return self.env._(
            'Lo sentimos: %(productos)s se agotó después de que le mandamos este enlace, así que no podemos '
            'cobrárselo. No se le cobró nada. Nuestro equipo ya está avisado y le escribe para ofrecerle otra opción.',
            productos=nombres)

    @api.private
    def _dcasa_enlace_mensaje_vencido(self):
        return self.env._(
            'Este enlace de pago venció (%(cuando)s). Escríbanos y le mandamos uno nuevo. No se le cobró nada.',
            cuando=dia_y_hora(self.sudo().dcasa_enlace_vence))

    @api.private
    def _dcasa_enlace_ya_cobrada(self):
        """Por qué no se cobra otra vez (o ``None``): ya entró el pago, o hay un comprobante por validar."""
        self.ensure_one()
        orden = self.sudo()
        pagado = orden.currency_id.compare_amounts(orden.amount_total, 0) > 0 and \
            orden.currency_id.compare_amounts(orden.amount_paid, orden.amount_total) >= 0
        facturas = orden.invoice_ids.filtered(lambda f: f.move_type == 'out_invoice' and f.state == 'posted')
        if pagado or orden.transaction_ids.filtered(lambda tx: tx.state in ('authorized', 'done')) or (
                facturas and all(f.payment_state in ('paid', 'in_payment') for f in facturas)
                and orden.invoice_status != 'to invoice'):
            return self.env._('El pedido %s ya está pagado. No se le cobró otra vez.', orden.name)
        if facturas.filtered(lambda f: f.payment_state in ('partial', 'paid', 'in_payment')):
            # Caja ya le registró una parte (también un anticipo con su propia factura, ya pagada entera): el enlace
            # cobra el total, y sería cobrarle esa parte dos veces.
            return self.env._('El pedido %s ya tiene un pago registrado. Escríbanos y le decimos cuánto le falta. No '
                              'se le cobró nada.', orden.name)
        if orden.dcasa_validacion_pago_ids.filtered(lambda v: v.estado == 'pendiente'):
            return self.env._('Ya recibimos su comprobante del pedido %s y lo estamos revisando. No se le cobró otra '
                              'vez.', orden.name)
        return None

    @api.private
    def _dcasa_enlace_puede_abrir_pago(self, monto=None):
        """La puerta del pago en línea de esta venta: ``None`` si se puede abrir, o el mensaje para el cliente.
        ``monto``: lo que la página abierta quiere cobrar; si la cotización cambió después, no se cobra lo viejo."""
        self.ensure_one()
        orden = self.sudo()
        if orden.state == 'cancel':
            return self.env._('El pedido %s se canceló. Escríbanos y le ayudamos. No se le cobró nada.', orden.name)
        cobrada = self._dcasa_enlace_ya_cobrada()
        if cobrada:
            return cobrada
        if self._dcasa_enlace_vencido():
            return self._dcasa_enlace_mensaje_vencido()
        if monto is not None and orden.dcasa_enlace_vence and orden.state in COTIZACION and \
                orden.currency_id.compare_amounts(monto, orden.amount_total):
            return self.env._('Su pedido %s cambió después de abrir esta página. Vuelva a cargarla para ver el total '
                              'nuevo. No se le cobró nada.', orden.name)
        faltan = self._dcasa_enlace_frenar_agotados()
        if faltan:
            return self._dcasa_enlace_mensaje_agotado(faltan)
        return None


class PaymentLinkWizardVigencia(models.TransientModel):
    """Ventas › una cotización › ⚙ › «Generar un enlace de pago» (el de Odoo): también arranca el reloj, y la ventana
    dice hasta cuándo vale."""
    _inherit = 'payment.link.wizard'

    dcasa_vence_texto = fields.Char('Vigencia del enlace', compute='_compute_dcasa_vence_texto')

    @api.model
    def default_get(self, fields_list):
        valores = super().default_get(fields_list)
        if valores.get('res_model') == 'sale.order' and valores.get('res_id'):
            orden = self.env['sale.order'].browse(valores['res_id']).exists()
            if orden and orden.state in ESTADOS_CON_ENLACE:
                # Marcar escribe como sistema: antes, que quien lo pide pueda sacar enlaces y ver esta venta.
                self.check_access('create')
                orden.check_access('read')
                orden._dcasa_marcar_enlace()
        return valores

    @api.depends('res_model', 'res_id')
    def _compute_dcasa_vence_texto(self):
        for asistente in self:
            asistente.dcasa_vence_texto = False
            if asistente.res_model != 'sale.order' or not asistente.res_id:
                continue
            orden = self.env['sale.order'].browse(asistente.res_id).exists().sudo()
            if orden.dcasa_enlace_vence:
                asistente.dcasa_vence_texto = self.env._(
                    'Este enlace vale hasta %(cuando)s. Después la clienta ya no puede pagar con él y hay que sacarle '
                    'uno nuevo.', cuando=dia_y_hora(orden.dcasa_enlace_vence))
