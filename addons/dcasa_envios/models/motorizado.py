"""El envío no es venta y se le paga al motorizado por entrega (el dueño, 2026-12-08).

* **Los ajustes** (de la empresa, vacíos de fábrica; los cambian Gerencia y contabilidad desde Envíos › Ajustes del
  motorizado o con ``cambiar_ajustes_del_motorizado``): la **cuenta de los envíos por pagar al motorizado** (solo una
  cuenta de pasivo; el número lo escoge la contadora: PENDIENTE), el **contacto del motorizado** y el **diario con que
  se le paga**. Con la cuenta vacía, el envío se factura como siempre (como venta).
* **La factura** sigue llevando el envío (la clienta paga productos y envío), pero con la cuenta puesta sus líneas
  (las de ``_dcasa_es_envio``: el envío y, si la hay, la línea de la promoción) van a esa cuenta de pasivo y no a
  ventas (``_prepare_invoice_line``). El estado de resultados ya no lo cuenta como venta.
* **Pagar al motorizado:** cuando Bodega valida la salida de una entrega cuya venta llevó envío a esa cuenta, con los
  tres ajustes puestos, queda un **envío por pagar** (``dcasa.envio.motorizado``) por lo que la factura le acreditó a
  la cuenta. Nunca hace fallar la entrega. Lo confirma una persona de contabilidad o Gerencia: botón «Pagar al
  motorizado» en la pantalla, o «Permitir» en Telegram (una acción sensible de Brian, ``pagar_envio_al_motorizado``).
  Al confirmar se hacen la factura del proveedor al motorizado (una línea contra la misma cuenta de pasivo, que queda
  en cero) y su pago con el diario de los ajustes, como esa persona y sin ``sudo`` en la contabilidad.
* **Una sola vez por venta:** un envío por pagar por venta (índice único; una entrega en dos partes no paga dos
  veces) y la fila se bloquea antes de pagar: dos toques a la vez no duplican nada.
"""
import logging

from odoo import Command, api, fields, models
from odoo.addons.dcasa_brian.models.herramientas_comun import moneda
from odoo.addons.dcasa_invoice.models import lineas as lineas_factura
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

# Gerencia (lo implica) y contabilidad.
GRUPO_PAGA = 'account.group_account_user'
# Solo pasivo: «por pagar» (``liability_payable``) no, porque Odoo usa esa cuenta para el saldo del proveedor.
TIPOS_PASIVO = ('liability_current', 'liability_non_current')
TIPOS_DIARIO = ('bank', 'cash')
ESTADOS = [('por_pagar', 'Por pagar'), ('pagado', 'Pagado')]
# A cuántas personas (con Telegram vinculado) les llega el aviso con «Permitir».
MAX_AVISOS = 10
HERRAMIENTA = 'pagar_envio_al_motorizado'
AYUDA_CUENTA = ('Cuenta de pasivo donde va el envío de cada factura: lo que la clienta paga por el envío se le debe al '
                'motorizado, no es venta. Vacía, el envío se factura como venta, como siempre. El número lo escoge la '
                'contadora.')
AYUDA_MOTORIZADO = 'A nombre de quién sale la factura del proveedor cuando se le paga un envío.'
AYUDA_DIARIO = 'Banco o efectivo con que se le paga el envío al motorizado.'


def puede_pagar(usuario):
    return bool(usuario.has_group(GRUPO_PAGA))


class ResCompanyMotorizado(models.Model):
    _inherit = 'res.company'

    dcasa_envio_cuenta_pasivo_id = fields.Many2one(
        'account.account', 'Cuenta de los envíos por pagar al motorizado',
        domain=[('account_type', 'in', TIPOS_PASIVO)], ondelete='restrict', help=AYUDA_CUENTA)
    dcasa_motorizado_id = fields.Many2one('res.partner', 'Contacto del motorizado', ondelete='restrict',
                                          help=AYUDA_MOTORIZADO)
    dcasa_motorizado_diario_id = fields.Many2one(
        'account.journal', 'Diario con que se le paga', domain=[('type', 'in', TIPOS_DIARIO)], ondelete='restrict',
        help=AYUDA_DIARIO)

    @api.constrains('dcasa_envio_cuenta_pasivo_id', 'dcasa_motorizado_diario_id')
    def _dcasa_motorizado_revisar(self):
        for empresa in self:
            cuenta = empresa.dcasa_envio_cuenta_pasivo_id
            if cuenta and cuenta.account_type not in TIPOS_PASIVO:
                raise ValidationError(self.env._(
                    'La cuenta de los envíos por pagar al motorizado tiene que ser de pasivo (corriente o no '
                    'corriente): %s no lo es.', cuenta.display_name))
            diario = empresa.dcasa_motorizado_diario_id
            if diario and diario.type not in TIPOS_DIARIO:
                raise ValidationError(self.env._(
                    'El diario con que se le paga al motorizado tiene que ser de banco o de efectivo: %s no lo es.',
                    diario.display_name))

    def _dcasa_motorizado_faltan(self):
        """Los nombres de los ajustes que faltan para pagarle al motorizado (vacío: están los tres)."""
        self.ensure_one()
        empresa = self.sudo()
        nombres = {'dcasa_envio_cuenta_pasivo_id': 'la cuenta de los envíos por pagar',
                   'dcasa_motorizado_id': 'el contacto del motorizado',
                   'dcasa_motorizado_diario_id': 'el diario con que se le paga'}
        return [texto for campo, texto in nombres.items() if not empresa[campo]]

    def _dcasa_motorizado_poner(self, cuenta, motorizado, diario):
        """Escribe los tres ajustes (quien llama ya comprobó el permiso: escribir en la empresa es de administradores,
        por eso el ``sudo``) y deja la nota de quién los cambió en la ficha de la empresa."""
        self.ensure_one()
        antes = self._dcasa_motorizado_texto()
        self.sudo().write({'dcasa_envio_cuenta_pasivo_id': cuenta.id or False,
                           'dcasa_motorizado_id': motorizado.id or False,
                           'dcasa_motorizado_diario_id': diario.id or False})
        despues = self._dcasa_motorizado_texto()
        if antes != despues:
            self.partner_id.sudo().message_post(
                body=self.env._('Ajustes del motorizado cambiados por %(quien)s. Antes: %(antes)s. Ahora: %(ahora)s.',
                                quien=self.env.user.name, antes=antes, ahora=despues),
                subtype_xmlid='mail.mt_note')
        return despues

    def _dcasa_motorizado_texto(self):
        empresa = self.sudo()
        return '; '.join((
            self.env._('cuenta: %s', empresa.dcasa_envio_cuenta_pasivo_id.display_name or self.env._('vacía')),
            self.env._('motorizado: %s', empresa.dcasa_motorizado_id.display_name or self.env._('vacío')),
            self.env._('diario: %s', empresa.dcasa_motorizado_diario_id.display_name or self.env._('vacío'))))


class SaleOrderLineMotorizado(models.Model):
    _inherit = 'sale.order.line'

    def _prepare_invoice_line(self, **optional_values):
        """Con la cuenta puesta, el envío de la factura va al pasivo «envíos por pagar al motorizado», no a ventas."""
        valores = super()._prepare_invoice_line(**optional_values)
        if not self.display_type and valores.get('display_type', 'product') == 'product' and self._dcasa_es_envio():
            cuenta = self.order_id.company_id.sudo().dcasa_envio_cuenta_pasivo_id
            if cuenta:
                valores['account_id'] = cuenta.id
        return valores


class DcasaTableroEnvios(models.AbstractModel):
    """El Inicio, Brian y Telegram muestran los productos y los envíos por separado (el dueño, 2026-12-09)."""
    _inherit = 'dcasa.tablero'

    @api.model
    def _lineas_de_envio(self, lineas):
        """Además del método de entrega: el envío por zona, el de agencia, la promoción del envío y el producto de
        flete (``_dcasa_es_envio``), también en una factura hecha a mano sin venta."""
        de_flete = lineas_factura.productos_de_flete(lineas.product_id | lineas.sale_line_ids.product_id)

        def es(linea):
            if linea.product_id in de_flete:
                return True
            return any(venta._dcasa_es_envio(de_flete) for venta in linea.sale_line_ids)
        return lineas.filtered(es)

    @api.model
    def _lineas_de_venta_de_envio(self, lineas):
        de_flete = lineas_factura.productos_de_flete(lineas.product_id)
        return lineas.filtered(lambda linea: linea._dcasa_es_envio(de_flete))

    @api.model
    def _fuera_de_ingresos(self, ids):
        """Lo que cada factura mandó a la cuenta de los envíos por pagar (no a ingresos), con su signo."""
        cuentas = self.env.companies.sudo().dcasa_envio_cuenta_pasivo_id
        if not ids or not cuentas:
            return {}
        grupos = self.env['account.move.line'].sudo()._read_group(
            [('move_id', 'in', list(ids)), ('account_id', 'in', cuentas.ids), ('display_type', '=', 'product')],
            ['move_id'], ['balance:sum'])
        return {asiento.id: -(saldo or 0.0) for asiento, saldo in grupos}


class DcasaEnvioMotorizado(models.Model):
    _name = 'dcasa.envio.motorizado'
    _description = 'Envío por pagar al motorizado'
    _order = 'estado desc, id desc'

    name = fields.Char('Envío', required=True, readonly=True)
    orden_id = fields.Many2one('sale.order', 'Venta', required=True, readonly=True, index=True, ondelete='restrict')
    entrega_id = fields.Many2one('stock.picking', 'Entrega', readonly=True, ondelete='set null')
    cliente_id = fields.Many2one(related='orden_id.partner_id', string='Clienta')
    company_id = fields.Many2one('res.company', 'Empresa', required=True, readonly=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    monto = fields.Monetary('Monto', readonly=True,
                            help='Lo que la factura de la venta llevó a la cuenta de los envíos por pagar.')
    estado = fields.Selection(ESTADOS, default='por_pagar', required=True, readonly=True, index=True)
    factura_id = fields.Many2one('account.move', 'Factura del motorizado', readonly=True, ondelete='restrict')
    pago_id = fields.Many2one('account.payment', 'Pago', readonly=True, ondelete='restrict')
    pagado_por = fields.Many2one('res.users', 'Lo pagó', readonly=True)
    pagado_el = fields.Datetime('Pagado el', readonly=True)
    # Las acciones de Brian que se mandaron por Telegram con «Permitir» (para cerrarlas cuando alguien paga).
    avisos = fields.Json(readonly=True, groups='base.group_system')

    _un_pago_por_venta = models.UniqueIndex('(orden_id)', 'El envío de esa venta ya está para pagarle al motorizado.')

    # ------------------------------------------------------------------
    # Preparar (al validar la salida)
    # ------------------------------------------------------------------

    @api.model
    def _monto_de_la_venta(self, orden):
        """Lo que las facturas publicadas de la venta acreditaron a la cuenta de los envíos por pagar (en las líneas de
        envío; una nota de crédito lo resta). Solo facturas de cliente: ``out_invoice``/``out_refund``."""
        orden = orden.sudo()
        cuenta = orden.company_id.dcasa_envio_cuenta_pasivo_id
        if not cuenta:
            return 0.0
        facturas = orden.invoice_ids.filtered(
            lambda m: m.move_type in ('out_invoice', 'out_refund') and m.state == 'posted')
        lineas = facturas.line_ids.filtered(
            lambda ln: ln.account_id == cuenta and any(sl._dcasa_es_envio() for sl in ln.sale_line_ids))
        return orden.company_id.currency_id.round(-sum(lineas.mapped('balance')))

    @api.model
    def _preparar_de_la_entrega(self, entrega, avisar=True):
        """El envío por pagar de la venta de esta entrega (ya despachada), si falta. Devuelve el registro o nada."""
        entrega = entrega.sudo()
        orden = entrega.sale_id
        if not orden or entrega.picking_type_code != 'outgoing' or entrega.state != 'done':
            return self.browse()
        empresa = orden.company_id
        if empresa._dcasa_motorizado_faltan():
            return self.browse()
        if self.sudo().search_count([('orden_id', '=', orden.id)], limit=1):
            return self.browse()
        monto = self._monto_de_la_venta(orden)
        if monto <= 0:
            return self.browse()
        registro = self.sudo().create({
            'name': self.env._('Envío de %(venta)s (%(entrega)s)', venta=orden.name, entrega=entrega.name),
            'orden_id': orden.id, 'entrega_id': entrega.id, 'company_id': empresa.id, 'monto': monto})
        if avisar:
            registro._avisar()
        return registro

    def _quien_paga_por_telegram(self):
        """Quienes pueden pagar y tienen Telegram vinculado (personas, no agentes de IA)."""
        enlaces = self.env['brian.telegram.enlace'].sudo().search([('activo', '=', True)], order='id')
        personas = self.env['res.users']
        for enlace in enlaces:
            usuario = enlace.user_id
            if (usuario.active and usuario not in personas and puede_pagar(usuario)
                    and not usuario._brian_es_agente() and self.company_id in usuario.company_ids):
                personas |= usuario
        return personas[:MAX_AVISOS]

    def _avisar(self):
        """A cada quien puede pagar, por Telegram: la tarjeta de la acción sensible con «Permitir» y «Rechazar». La
        prepara Brian como esa persona (``canal='sistema'``); un aviso que falla no deshace nada."""
        self.ensure_one()
        Enlace = self.env['brian.telegram.enlace'].sudo()
        acciones = []
        for persona in self._quien_paga_por_telegram():
            try:
                with self.env.cr.savepoint():
                    respuesta = self.env['brian.herramientas'].with_user(persona).ejecutar(
                        HERRAMIENTA, {'entrega': self.entrega_id.name or self.orden_id.name}, canal='sistema')
                if not respuesta.get('requiere_confirmacion'):
                    continue
                acciones.append(respuesta['accion_id'])
                texto = self.env._(
                    '🛵 Bodega despachó %(entrega)s. Falta pagarle el envío al motorizado:\n\n%(resumen)s',
                    entrega=self.entrega_id.name or self.orden_id.name, resumen=respuesta['resumen'])
                for enlace in Enlace.search([('user_id', '=', persona.id), ('activo', '=', True)]):
                    Enlace._enviar(enlace.chat_id, texto, botones=Enlace._botones(respuesta['accion_id']))
            except Exception:  # noqa: BLE001 — un aviso nunca tumba la entrega
                _logger.warning('Envíos: no se pudo avisar del pago al motorizado de %s.', self.orden_id.name,
                                exc_info=True)
        self.sudo().avisos = acciones
        return acciones

    # ------------------------------------------------------------------
    # Pagar (como la persona)
    # ------------------------------------------------------------------

    def _pagar(self):
        """Factura del proveedor al motorizado y su pago, como la persona (contabilidad o Gerencia), sin ``sudo`` en
        la contabilidad. Una sola vez: la fila se bloquea y, si ya estaba pagado, no se repite nada."""
        self.ensure_one()
        if not puede_pagar(self.env.user):
            raise AccessError(self.env._('Pagarle al motorizado es contabilidad: lo hacen Gerencia o contabilidad.'))
        self.env.cr.execute('SELECT id FROM dcasa_envio_motorizado WHERE id = %s FOR UPDATE', [self.id])
        self.invalidate_recordset()
        registro = self.sudo()
        orden = registro.orden_id
        if registro.estado == 'pagado':
            return {'repetido': True, 'mensaje': self.env._(
                'El envío de %(venta)s ya se le pagó al motorizado (%(factura)s, lo pagó %(quien)s): no hice otro '
                'pago.', venta=orden.name, factura=registro.factura_id.name, quien=registro.pagado_por.name)}
        empresa = registro.company_id
        faltan = empresa._dcasa_motorizado_faltan()
        if faltan:
            raise UserError(self.env._('Faltan los ajustes del motorizado: %s. Ponlos en Envíos › Ajustes del '
                                       'motorizado.', ', '.join(faltan)))
        ajustes = empresa.sudo()
        cuenta, motorizado, diario = (ajustes.dcasa_envio_cuenta_pasivo_id, ajustes.dcasa_motorizado_id,
                                      ajustes.dcasa_motorizado_diario_id)
        hoy = fields.Date.context_today(self)
        referencia = self.env._('Envío %s', orden.name)
        Movimiento = self.env['account.move'].with_company(empresa)
        factura = Movimiento.create({
            'move_type': 'in_invoice', 'partner_id': motorizado.id, 'invoice_date': hoy, 'ref': referencia,
            'invoice_origin': orden.name,
            'invoice_line_ids': [Command.create({
                'name': self.env._('Envío de %(venta)s (%(entrega)s)', venta=orden.name,
                                   entrega=registro.entrega_id.name or '—'),
                'account_id': cuenta.id, 'quantity': 1, 'price_unit': registro.monto, 'tax_ids': [Command.clear()]})],
        })
        factura.action_post()
        pagos = self.env['account.payment.register'].with_company(empresa).with_context(
            active_model='account.move', active_ids=factura.ids).create({
                'journal_id': diario.id, 'payment_date': hoy, 'amount': factura.amount_residual})._create_payments()
        registro.write({'estado': 'pagado', 'factura_id': factura.id, 'pago_id': pagos[:1].id,
                        'pagado_por': self.env.uid, 'pagado_el': fields.Datetime.now()})
        self._cerrar_avisos()
        nota = self.env._('🛵 Envío pagado al motorizado (%(motorizado)s): %(monto)s por %(diario)s, factura '
                          '%(factura)s. Lo pagó %(quien)s.', motorizado=motorizado.display_name,
                          monto=moneda(registro.monto), diario=diario.name, factura=factura.name,
                          quien=self.env.user.name)
        orden.message_post(body=nota, subtype_xmlid='mail.mt_note')
        if registro.entrega_id:
            registro.entrega_id.message_post(body=nota, subtype_xmlid='mail.mt_note')
        return {'repetido': False, 'mensaje': nota, 'factura': factura.name, 'pago': pagos[:1].name,
                'monto': moneda(registro.monto)}

    def _cerrar_avisos(self):
        """Las tarjetas «Permitir» que les llegaron a los demás quedan cerradas: ya se pagó."""
        ids = [i for i in (self.sudo().avisos or []) if isinstance(i, int)]
        pendientes = self.env['brian.accion'].sudo().browse(ids).exists().filtered(
            lambda a: a.estado == 'por_confirmar' and a.create_uid != self.env.user)
        if pendientes:
            pendientes.marcar('rechazada', error=self.env._('Ya lo pagó %s.', self.env.user.name))

    # ------------------------------------------------------------------
    # El botón de la pantalla
    # ------------------------------------------------------------------

    def action_pagar(self):
        """«Pagar al motorizado» (con su pregunta de confirmación en la vista): la misma acción sensible que por
        Telegram o por Brian, ya confirmada por quien toca, y en la bitácora de Brian."""
        self.ensure_one()
        if not puede_pagar(self.env.user):
            raise AccessError(self.env._('Pagarle al motorizado es contabilidad: lo hacen Gerencia o contabilidad.'))
        self.check_access('read')
        respuesta = self.env['brian.herramientas'].ejecutar(
            HERRAMIENTA, {'entrega': self.entrega_id.name or self.orden_id.name}, canal='chat', confirmado=True)
        if not respuesta.get('ok'):
            raise UserError(respuesta.get('error') or self.env._('No se pudo pagar.'))
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success', 'message': respuesta['datos'].get('mensaje'), 'sticky': False,
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}


class StockPickingMotorizado(models.Model):
    _inherit = 'stock.picking'

    def _action_done(self):
        """Al validar la salida, queda el envío por pagar al motorizado (si hay ajustes y envío). Nunca hace fallar la
        entrega: va en su propio savepoint y un error solo queda en el registro."""
        resultado = super()._action_done()
        for entrega in self.filtered(lambda p: p.state == 'done' and p.picking_type_code == 'outgoing'
                                     and p.sale_id):
            try:
                with self.env.cr.savepoint():
                    self.env['dcasa.envio.motorizado']._preparar_de_la_entrega(entrega)
            except Exception:  # noqa: BLE001
                _logger.warning('Envíos: no se pudo preparar el pago al motorizado de %s.', entrega.name,
                                exc_info=True)
        return resultado


class DcasaEnvioMotorizadoAjustes(models.TransientModel):
    """Envíos › Ajustes del motorizado: los tres ajustes de la empresa (Gerencia y contabilidad)."""
    _name = 'dcasa.envio.motorizado.ajustes'
    _description = 'Ajustes del pago de envíos al motorizado'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    cuenta_id = fields.Many2one(
        'account.account', 'Cuenta de los envíos por pagar al motorizado',
        domain=[('account_type', 'in', TIPOS_PASIVO)],
        default=lambda self: self.env.company.sudo().dcasa_envio_cuenta_pasivo_id,
        help=AYUDA_CUENTA)
    motorizado_id = fields.Many2one(
        'res.partner', 'Contacto del motorizado', default=lambda self: self.env.company.sudo().dcasa_motorizado_id,
        help=AYUDA_MOTORIZADO)
    diario_id = fields.Many2one(
        'account.journal', 'Diario con que se le paga', domain=[('type', 'in', TIPOS_DIARIO)],
        default=lambda self: self.env.company.sudo().dcasa_motorizado_diario_id,
        help=AYUDA_DIARIO)

    def action_guardar(self):
        """Guarda los tres ajustes en la empresa. Exige contabilidad o Gerencia ANTES del ``sudo`` (escribir en la
        empresa es de administradores) y deja la nota de quién lo cambió en la ficha de la empresa."""
        self.ensure_one()
        if not puede_pagar(self.env.user):
            raise AccessError(self.env._('Los ajustes del motorizado los cambian Gerencia o contabilidad.'))
        empresa = self.env.company
        if self.company_id != empresa:
            raise AccessError(self.env._('Solo se cambian los ajustes de la empresa en que estás.'))
        empresa._dcasa_motorizado_poner(self.cuenta_id, self.motorizado_id, self.diario_id)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success', 'message': self.env._('Ajustes del motorizado guardados.'), 'sticky': False,
            'next': {'type': 'ir.actions.act_window_close'}}}

