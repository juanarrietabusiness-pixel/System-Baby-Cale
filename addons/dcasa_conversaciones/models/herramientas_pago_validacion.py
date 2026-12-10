"""«Facturar en un toque» por Brian, Telegram y el MCP (pedido del jefe, 2026-12-04, punto 1.5).

* ``validar_pago_y_facturar`` (sensible): «el pago de S00026 está bien», «valida el pago de S00026», «ya pagó la de la
  conversación 27». Hace lo mismo que el botón «✅ Pago correcto» del aviso (``pago_validacion.py``).
* ``pago_no_llego`` (sensible): lo mismo que «❌ No llegó».
* ``confirmar_venta`` (de Brian) no confirma una cotización del asistente sin pago (el dueño, 2026-12-08: solo «Pago
  correcto» confirma las ventas del asistente): responde que el pago se valida con ``validar_pago_y_facturar`` y lo
  propone. Las demás cotizaciones (de una vendedora o de la web) siguen como antes.

Las dos piden UNA confirmación (la tarjeta «¿Lo hago?» dice qué venta, cuánto se factura y, si el monto que se dijo no
es el total, lo dice claro) y solo las ven quienes facturan y cobran. Corren como la persona, sin ``sudo`` en la
contabilidad.
"""
from odoo import api, models
from odoo.addons.dcasa_brian.models.herramientas_comun import moneda
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError, UserError

from .pago_validacion import puede_validar, tiene_pago

# Quién: equipo de ventas, Facturación y alguien que cobra (Caja, Gerencia, contabilidad o administrador).
QUIEN_VALIDA = ('sales_team.group_sale_salesman', 'account.group_account_invoice',
                ('dcasa_base.group_caja', 'account.group_account_user', 'account.group_account_manager',
                 'base.group_system'))
PARAM_VENTA = {'type': 'string', 'description': 'Número de la venta o cotización, p. ej. «S00026».'}
PARAM_CONVERSACION = {'type': 'integer', 'description': 'Número de la conversación (si no se sabe la venta).'}


class BrianHerramientasPagoValidacion(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_validacion_pedida(self, venta=None, conversacion=None):
        """El comprobante por validar de la venta o de la conversación que se dijo (``BrianError`` si no se encuentra).
        ``(validación, reemplazo)``: ``reemplazo`` es la venta que se dijo cuando el comprobante espera con otra, la
        cotización cancelada que esa reemplazó (``_para``); si no, vacía."""
        if not venta and not conversacion:
            raise BrianError('Dime la venta («S00026») o el número de la conversación.')
        orden = self.env['sale.order']
        conv = self.env['dcasa.conversacion']
        if venta:
            orden = self._b_venta(venta)
        if conversacion:
            conv = self.env['dcasa.conversacion'].sudo().browse(int(conversacion)).exists()
            if not conv:
                raise BrianError(f'No existe la conversación n.º {conversacion}.')
        try:
            validacion = self.env['dcasa.pago.validacion']._para(orden=orden or None, conv=conv or None)
        except UserError as error:
            raise BrianError(error.args[0]) from error
        reemplazo = orden if orden and orden != validacion.sudo().orden_id else self.env['sale.order']
        return validacion, reemplazo

    @herramienta(
        nombre='validar_pago_y_facturar',
        descripcion='El pago de una venta llegó: la confirma, la factura con el envío, registra el pago (Yappy si no '
                    'dices otra forma) y le manda a la clienta el comprobante por WhatsApp. No despacha. Por venta '
                    '(S00026) o por número de conversación.',
        parametros={
            'venta': PARAM_VENTA, 'conversacion': PARAM_CONVERSACION,
            'forma_pago': {'type': 'string', 'description': 'Diario del pago si no fue Yappy: «Efectivo», '
                                                           '«Tarjeta», banco…'},
            'monto': {'type': 'number', 'description': 'Lo que dijo que pagó (opcional): si no es el total, la '
                                                      'tarjeta lo avisa.'},
        },
        nivel='sensible', categoria='ventas', grupos=QUIEN_VALIDA,
        ejemplos=['el pago de S00026 está bien → validar_pago_y_facturar(venta=S00026)',
                  'ya pagó la de la conversación 27 → validar_pago_y_facturar(conversacion=27)'],
    )
    def _h_validar_pago_y_facturar(self, venta=None, conversacion=None, forma_pago=None, monto=None):
        validacion, reemplazo = self._b_validacion_pedida(venta, conversacion)
        try:
            resultado = validacion._resolver('pagado', 'brian', forma_pago=forma_pago, monto=monto,
                                             reemplazo=reemplazo or None)
        except (UserError, AccessError) as error:
            raise BrianError(error.args[0] if error.args else str(error)) from error
        return {'mensaje': resultado['texto'], 'estado': resultado.get('estado'), 'venta': resultado.get('venta'),
                'factura': resultado.get('factura'), 'whatsapp': resultado.get('whatsapp'),
                'correo': resultado.get('correo')}

    @herramienta(
        nombre='pago_no_llego',
        descripcion='El pago de un comprobante no aparece: el asistente le escribe a la clienta, de usted, que todavía '
                    'no lo vemos y le pide revisarlo o reenviar el comprobante. No factura nada.',
        parametros={'venta': PARAM_VENTA, 'conversacion': PARAM_CONVERSACION},
        nivel='sensible', categoria='ventas', grupos=QUIEN_VALIDA,
        ejemplos=['el pago de S00026 no llegó → pago_no_llego(venta=S00026)'],
    )
    def _h_pago_no_llego(self, venta=None, conversacion=None):
        validacion, _reemplazo = self._b_validacion_pedida(venta, conversacion)
        try:
            resultado = validacion._resolver('no_llego', 'brian')
        except (UserError, AccessError) as error:
            raise BrianError(error.args[0] if error.args else str(error)) from error
        return {'mensaje': resultado['texto'], 'estado': resultado.get('estado')}


class BrianPoliticaPagoValidacion(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_pago_pedido(self, argumentos):
        """Que se sepa de qué venta o conversación se habla y que quien pide pueda facturar y cobrar."""
        if not puede_validar(self.env.user):
            raise BrianError('Validar un pago es facturar y cobrar: lo hace Caja o Gerencia.')
        if not argumentos.get('venta') and not argumentos.get('conversacion'):
            raise BrianError('Dime la venta («S00026») o el número de la conversación.')
        monto = argumentos.get('monto')
        if monto is not None and (not isinstance(monto, (int, float)) or isinstance(monto, bool) or monto <= 0):
            raise BrianError('El monto tiene que ser un número mayor que cero.')
        # Lo que no existe no llega ni a la tarjeta «¿Lo hago?».
        if argumentos.get('venta'):
            self.env['brian.herramientas']._b_venta(argumentos['venta'])
        if argumentos.get('conversacion') and not self.env['dcasa.conversacion'].sudo().browse(
                int(argumentos['conversacion'])).exists():
            raise BrianError(f"No existe la conversación n.º {argumentos['conversacion']}.")

    def _verificar_validar_pago_y_facturar(self, argumentos):
        self._verificar_pago_pedido(argumentos)

    def _verificar_pago_no_llego(self, argumentos):
        self._verificar_pago_pedido(argumentos)

    def _resumen_de_la_venta(self, argumentos):
        """``(orden, conversación)`` de lo que se pide, para la tarjeta (sin crear nada)."""
        Herramientas = self.env['brian.herramientas']
        orden = Herramientas._b_venta(argumentos['venta']) if argumentos.get('venta') else self.env['sale.order']
        conv = self.env['dcasa.conversacion'].sudo()
        if argumentos.get('conversacion'):
            conv = conv.browse(int(argumentos['conversacion'])).exists()
            if not orden and conv:
                pendiente = conv._validacion_pendiente()
                orden = pendiente.orden_id if pendiente else self.env['dcasa.pago.validacion']._orden_probable(conv)[0]
        elif orden:
            conv = self.env['dcasa.conversacion']._de_la_venta(orden)
        return orden.sudo(), conv

    def _validacion_de_la_cancelada(self, orden, conv):
        """El comprobante que espera con esa venta (la misma búsqueda que ``_para``, sin crear nada)."""
        Validacion = self.env['dcasa.pago.validacion'].sudo()
        pendiente = Validacion.search([('orden_id', '=', orden.id), ('estado', '=', 'pendiente')], limit=1)
        if not pendiente and conv:
            pendiente = conv._validacion_pendiente()
        return pendiente if pendiente.orden_id == orden else Validacion

    def _resumir_validar_pago_y_facturar(self, argumentos):
        """La tarjeta: qué venta, cuánto se factura (productos y envío), con qué se registra y, si el monto dicho no es
        el total, el aviso claro. Si la venta se canceló, la que la reemplazó (la que se validaría) o, si no cuadra,
        que no se validará nada y cómo aceptarla con su número; con ese número, que se valida esa en lugar de la
        cancelada (la venta y el total que se cobran)."""
        orden, conv = self._resumen_de_la_venta(argumentos)
        if not orden:
            return None
        antes = []
        Validacion = self.env['dcasa.pago.validacion']
        if orden.state == 'cancel':
            validacion = self._validacion_de_la_cancelada(orden, conv)
            if validacion:
                monto = argumentos.get('monto')
                monto = monto if isinstance(monto, (int, float)) and not isinstance(monto, bool) else None
                nueva, sigue = validacion._la_que_la_reemplazo(monto)
                if nueva and not sigue:
                    total_nueva = moneda(Validacion._total_a_facturar(nueva)[0])
                    dicho = f' ni con los {moneda(monto)} que dijiste' if monto is not None else ''
                    return '\n'.join([
                        f'⚠️ {orden.name} se canceló y la que parece reemplazarla, {nueva.name}, es por '
                        f'{total_nueva}: no cuadra con los {moneda(Validacion._total_a_facturar(orden)[0])} de '
                        f'{orden.name}{dicho}.',
                        '• Al confirmar NO se factura ni se cobra nada: se anota en el aviso del comprobante, que '
                        'sigue esperando.',
                        f'• Si el pago es de {nueva.name}, pide «el pago de {nueva.name} está bien» '
                        f'(validar_pago_y_facturar con venta={nueva.name}): entonces se factura y se cobra '
                        f'{nueva.name} por {total_nueva}.'])
                if nueva:
                    antes.append(f'{orden.name} se canceló: se valida la que la reemplazó, {nueva.name}.')
                    orden = nueva
        elif argumentos.get('venta') and conv:
            # La venta dicha con su número, en lugar de la cotización cancelada del comprobante que espera.
            pendiente = Validacion.sudo().search([('orden_id', '=', orden.id), ('estado', '=', 'pendiente')], limit=1)
            pendiente = pendiente or conv._validacion_pendiente()
            vieja = pendiente.orden_id
            if vieja and vieja != orden:
                por_que = pendiente._por_que_no_la_reemplaza(orden) if vieja.state == 'cancel' else ''
                if vieja.state != 'cancel' or por_que:
                    return '\n'.join([
                        f'⚠️ El comprobante que espera en su conversación es de {vieja.name}'
                        + (f', que se canceló, y {orden.name} no puede ser la que la reemplazó: {por_que}.'
                           if por_que else f', no de {orden.name}.'),
                        '• Al confirmar NO se factura ni se cobra nada: revísalo.'])
                antes.append(f'El comprobante que espera era de {vieja.name}, que se canceló: se valida {orden.name} '
                             'en su lugar.')
        total, envio = self.env['dcasa.pago.validacion']._total_a_facturar(orden)
        forma = argumentos.get('forma_pago') or 'Yappy'
        lineas = antes + [f'Validar el pago de {orden.name} ({orden.partner_id.display_name}).',
                  '• Confirmar la venta si es cotización, facturarla desde la venta y publicar la factura.',
                  f'• Se facturan {moneda(total)}' + (f' (con el envío de {moneda(envio)}).' if envio else '.'),
                  f'• Registrar el pago de {moneda(total)} por {forma}.',
                  '• Mandarle el comprobante por WhatsApp' + (' en su conversación.' if conv else
                                                             ' (no encontré su conversación: no saldrá).'),
                  '• La salida de bodega no se toca: la valida Bodega al despachar.']
        monto = argumentos.get('monto')
        if isinstance(monto, (int, float)) and orden.currency_id.compare_amounts(monto, total):
            lineas.append(f'⚠️ Dijiste {moneda(monto)}, pero el total a facturar es {moneda(total)}: se registrará '
                          f'{moneda(total)}. Si no cuadra, no lo confirmes y revísalo.')
        return '\n'.join(lineas)

    def _resumir_pago_no_llego(self, argumentos):
        orden, conv = self._resumen_de_la_venta(argumentos)
        quien = conv.partner_id.display_name if conv else (orden.partner_id.display_name if orden else '—')
        venta = f' de {orden.name}' if orden else ''
        return (f'Decirle a {quien} que el pago{venta} todavía no aparece y pedirle que lo revise o reenvíe el '
                'comprobante (lo escribe el asistente, de usted). No se factura nada.')

    # ------------------------------------------------------------------
    # confirmar_venta: las del asistente solo se confirman con el pago
    # ------------------------------------------------------------------

    def _verificar_confirmar_venta(self, argumentos):
        """Una cotización del asistente (``dcasa_origen = 'chatbot'``) sin pago no se confirma a mano: la confirma
        «Pago correcto» (o el cobro en línea de Yappy o Tilopay, que confirma solo). Lo demás, como siempre."""
        verificar = getattr(super(), '_verificar_confirmar_venta', None)
        if verificar:
            verificar(argumentos)
        venta = argumentos.get('venta')
        if not venta:
            return
        try:
            orden = self.env['brian.herramientas']._b_venta(venta)
        except BrianError:
            return   # lo que no existe lo dice la herramienta misma
        orden = orden.sudo()
        if orden.state not in ('draft', 'sent') or orden.dcasa_origen != 'chatbot' or tiene_pago(orden):
            return
        raise BrianError(
            f'{orden.name} es una cotización del asistente y todavía no tiene pago: no la confirmo a mano. Las ventas '
            f'del asistente se confirman al validar el pago: «el pago de {orden.name} está bien» '
            f'(validar_pago_y_facturar con venta={orden.name}) la confirma, la factura y registra el cobro.')
