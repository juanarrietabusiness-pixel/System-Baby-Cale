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
* **«Pagar solo al motorizado»** (el dueño, 2026-12-14: «que se haga solo cuando se valide, que se pueda apagar»):
  un interruptor de la empresa, apagado de fábrica. Lo enciende alguien que puede pagar (Gerencia o contabilidad) y
  queda a su nombre (``dcasa_motorizado_auto_por``, desde ``dcasa_motorizado_auto_desde``). Encendido, al validar la
  entrega se corre la misma acción sensible ya confirmada, como esa persona y por el canal «sistema» (queda en la
  bitácora de Brian como hecha), sin tarjetas de Telegram. Si algo falla (esa persona ya no puede pagar, falta el
  diario, el periodo está cerrado…), llegan las tarjetas de siempre y queda la nota del porqué; la entrega nunca falla.
  Si la entrega salió antes de «Pago correcto» (la factura aún no existía), lo paga «Pago correcto» al terminar
  (``_pagar_solo_tras_el_cobro``, lo llama ``dcasa_conversaciones``): se paga con lo que pase de segundo.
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
AYUDA_AUTO = ('Encendido, cuando Bodega valida la entrega se le paga solo al motorizado (la factura del proveedor y su '
              'pago), sin pedir permiso por Telegram, a nombre de quien lo encendió. Si algo falla, llega el aviso de '
              'siempre por Telegram. Apagado de fábrica.')
ETIQUETA_AUTO = 'Pagar solo al motorizado al validar la entrega (sin pedir permiso por Telegram)'
# En el contexto de la acción que corre «Pagar solo» (solo la pone ``_pagar_solo``; el botón la quita).
CLAVE_AUTO = 'dcasa_motorizado_pago_auto'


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
    # «Pagar solo al motorizado» (el dueño, 2026-12-14): apagado de fábrica; lo enciende Gerencia o contabilidad.
    dcasa_motorizado_auto = fields.Boolean(ETIQUETA_AUTO, default=False, help=AYUDA_AUTO)
    dcasa_motorizado_auto_por = fields.Many2one(
        'res.users', 'Pagar solo: lo autorizó', readonly=True, ondelete='set null',
        help='Quien encendió «Pagar solo al motorizado»: el pago automático se hace a su nombre.')
    dcasa_motorizado_auto_desde = fields.Datetime('Pagar solo: encendido desde', readonly=True)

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

    # -- «Pagar solo al motorizado» --------------------------------------------------------------------------

    def _dcasa_motorizado_por_que_no_paga_solo(self, usuario):
        """Por qué ``usuario`` no puede autorizar el pago automático de esta empresa (vacío: sí puede). Es la misma
        regla que pagar a mano (``puede_pagar``), y además: una persona activa (no un agente de IA) de la empresa."""
        self.ensure_one()
        if not usuario:
            return self.env._('nadie lo autorizó')
        usuario = usuario.sudo()
        if not usuario.active:
            return self.env._('%s ya no está activo', usuario.name)
        if usuario._brian_es_agente():
            return self.env._('%s es un agente de IA: lo enciende una persona', usuario.name)
        if not puede_pagar(usuario):
            return self.env._('%s ya no es de Gerencia ni de contabilidad', usuario.name)
        if self not in usuario.company_ids:
            return self.env._('%(quien)s no es de %(empresa)s', quien=usuario.name, empresa=self.name)
        return ''

    def _dcasa_motorizado_auto_texto(self):
        self.ensure_one()
        empresa = self.sudo()
        if not empresa.dcasa_motorizado_auto:
            return self.env._('apagado (al validar la entrega se pide permiso por Telegram)')
        desde = empresa.dcasa_motorizado_auto_desde
        desde = fields.Datetime.context_timestamp(self, desde).strftime('%d/%m/%Y %H:%M') if desde else '—'
        return self.env._('encendido desde %(desde)s, autorizado por %(quien)s', desde=desde,
                          quien=empresa.dcasa_motorizado_auto_por.name or '—')

    def _dcasa_motorizado_poner_auto(self, encendido):
        """Enciende o apaga «Pagar solo al motorizado» y deja la nota (antes y ahora) en la ficha de la empresa. Lo
        hace Gerencia o contabilidad (se comprueba aquí, antes del ``sudo``: escribir en la empresa es de
        administradores). Al encender queda a nombre de quien lo enciende, que tiene que poder pagar; si ya estaba
        encendido, no cambia de nombre (para eso: apagar y volver a encender)."""
        self.ensure_one()
        usuario = self.env.user
        if not puede_pagar(usuario):
            raise AccessError(self.env._('«Pagar solo al motorizado» lo encienden o apagan Gerencia o contabilidad.'))
        encendido = bool(encendido)
        empresa = self.sudo()
        if encendido == empresa.dcasa_motorizado_auto:
            return self._dcasa_motorizado_auto_texto()
        if encendido:
            por_que = self._dcasa_motorizado_por_que_no_paga_solo(usuario)
            if por_que:
                raise AccessError(self.env._('No se pudo encender «Pagar solo al motorizado»: %s.', por_que))
        antes = self._dcasa_motorizado_auto_texto()
        empresa.write({'dcasa_motorizado_auto': encendido,
                       'dcasa_motorizado_auto_por': usuario.id if encendido else False,
                       'dcasa_motorizado_auto_desde': fields.Datetime.now() if encendido else False})
        despues = self._dcasa_motorizado_auto_texto()
        self.partner_id.sudo().message_post(
            body=self.env._('«Pagar solo al motorizado» %(que)s por %(quien)s. Antes: %(antes)s. Ahora: %(ahora)s.',
                            que=self.env._('encendido') if encendido else self.env._('apagado'), quien=usuario.name,
                            antes=antes, ahora=despues),
            subtype_xmlid='mail.mt_note')
        return despues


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
    def _cuentas_fuera_de_ingresos(self):
        """La cuenta de los envíos por pagar: lo que la factura manda ahí no es venta (la lectura de los asientos la
        hace ``dcasa_interfaz``, solo sobre facturas de cliente)."""
        return super()._cuentas_fuera_de_ingresos() | self.env.companies.sudo().dcasa_envio_cuenta_pasivo_id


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
    automatico = fields.Boolean('Pagado solo', readonly=True,
                                help='Se pagó solo al validar la entrega, con «Pagar solo al motorizado» encendido.')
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
            registro._pagar_solo_o_avisar()
        return registro

    # ------------------------------------------------------------------
    # «Pagar solo al motorizado»
    # ------------------------------------------------------------------

    def _pagar_solo_o_avisar(self):
        """Encendido «Pagar solo», se paga ya; si no se puede, las tarjetas de siempre y la nota del porqué. Apagado,
        las tarjetas de siempre. Devuelve si quedó pagado."""
        self.ensure_one()
        if self.company_id.sudo().dcasa_motorizado_auto:
            pagado, por_que = self._pagar_solo()
            if pagado:
                return True
            self._anotar_que_no_se_pago_solo(por_que)
        self._avisar()
        return False

    def _pagar_solo(self):
        """La misma acción sensible que el botón y «Permitir» (``pagar_envio_al_motorizado``), ya confirmada, como
        quien encendió «Pagar solo» y por el canal «sistema»: queda en la bitácora de Brian y la contabilidad la hace
        esa persona, sin ``sudo``. En su propio savepoint. Devuelve ``(pagado, por qué no)``; nunca lanza."""
        self.ensure_one()
        registro = self.sudo()
        empresa = registro.company_id
        usuario = empresa.dcasa_motorizado_auto_por
        por_que = empresa._dcasa_motorizado_por_que_no_paga_solo(usuario)
        if por_que:
            return False, por_que
        try:
            with self.env.cr.savepoint():
                respuesta = self.env['brian.herramientas'].with_user(usuario).with_context(
                    allowed_company_ids=[empresa.id], **{CLAVE_AUTO: True}).ejecutar(
                        HERRAMIENTA, {'entrega': registro.entrega_id.name or registro.orden_id.name},
                        canal='sistema', confirmado=True)
        except Exception as error:  # noqa: BLE001 — «Pagar solo» nunca tumba la entrega ni «Pago correcto»
            _logger.warning('Envíos: no se pudo pagar solo el envío de %s.', registro.orden_id.name, exc_info=True)
            return False, self.env._('error inesperado (%s)', type(error).__name__)
        if not respuesta.get('ok'):
            return False, (respuesta.get('error') or self.env._('no se pudo pagar')).rstrip('.')
        registro.invalidate_recordset()
        return registro.estado == 'pagado', ''

    def _anotar_que_no_se_pago_solo(self, por_que):
        """La nota en la venta y en la entrega: por qué no se pagó solo y que queda por pagar. Nunca lanza."""
        self.ensure_one()
        registro = self.sudo()
        nota = self.env._(
            '🛵 No se le pudo pagar solo el envío al motorizado: %(por_que)s. Queda por pagar: lo confirma una persona '
            '(«Pagar al motorizado» en Envíos › Pagos al motorizado o «Permitir» en Telegram).', por_que=por_que)
        try:
            with self.env.cr.savepoint():
                registro.orden_id.message_post(body=nota, subtype_xmlid='mail.mt_note')
                if registro.entrega_id:
                    registro.entrega_id.message_post(body=nota, subtype_xmlid='mail.mt_note')
        except Exception:  # noqa: BLE001
            _logger.warning('Envíos: no se pudo anotar el porqué en %s.', registro.orden_id.name, exc_info=True)
        return nota

    @api.model
    def _pagar_solo_tras_el_cobro(self, orden):
        """Lo llama «Pago correcto» (``dcasa_conversaciones``) al terminar de facturar y cobrar. Si la entrega ya había
        salido (Bodega despachó antes de validar el pago: al despachar aún no había factura con envío), con «Pagar
        solo» encendido se prepara el envío por pagar, si falta, y se paga ya: se paga con lo que pase de segundo.
        Apagado no hace nada, como siempre. Devuelve la línea para el resumen de «Pago correcto» (vacía si nada)."""
        orden = orden.sudo().exists() if orden else self.env['sale.order']
        if not orden:
            return ''
        empresa = orden.company_id
        if not empresa.sudo().dcasa_motorizado_auto or empresa._dcasa_motorizado_faltan():
            return ''
        registro = self.sudo().search([('orden_id', '=', orden.id)], limit=1)
        nuevo = False
        if not registro:
            salidas = orden.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state == 'done')
            if not salidas:
                return ''   # lo paga la entrega cuando Bodega la valide
            registro = self._preparar_de_la_entrega(salidas.sorted('date_done')[-1:], avisar=False)
            if not registro:
                return ''
            nuevo = True
        if registro.estado == 'pagado':
            return ''
        pagado, por_que = registro._pagar_solo()
        if pagado:
            return self.env._('• La entrega ya había salido: el envío (%s) se le pagó solo al motorizado.',
                              moneda(registro.monto))
        registro._anotar_que_no_se_pago_solo(por_que)
        if nuevo:
            registro._avisar()
        return self.env._('• No se le pudo pagar solo el envío al motorizado (%s): queda por pagar.', por_que)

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
        automatico = bool(self.env.context.get(CLAVE_AUTO))
        registro.write({'estado': 'pagado', 'factura_id': factura.id, 'pago_id': pagos[:1].id,
                        'pagado_por': self.env.uid, 'pagado_el': fields.Datetime.now(), 'automatico': automatico})
        self._cerrar_avisos(todos=automatico)
        quien = (self.env._('el sistema (automático, autorizado por %s)', self.env.user.name) if automatico
                 else self.env.user.name)
        nota = self.env._('🛵 Envío pagado al motorizado (%(motorizado)s): %(monto)s por %(diario)s, factura '
                          '%(factura)s. Lo pagó %(quien)s.', motorizado=motorizado.display_name,
                          monto=moneda(registro.monto), diario=diario.name, factura=factura.name, quien=quien)
        orden.message_post(body=nota, subtype_xmlid='mail.mt_note')
        if registro.entrega_id:
            registro.entrega_id.message_post(body=nota, subtype_xmlid='mail.mt_note')
        return {'repetido': False, 'mensaje': nota, 'factura': factura.name, 'pago': pagos[:1].name,
                'monto': moneda(registro.monto)}

    def _cerrar_avisos(self, todos=False):
        """Las tarjetas «Permitir» que les llegaron a los demás quedan cerradas: ya se pagó. ``todos`` (lo pagó «Pagar
        solo»): también la de quien lo autorizó, que nadie tocó."""
        ids = [i for i in (self.sudo().avisos or []) if isinstance(i, int)]
        pendientes = self.env['brian.accion'].sudo().browse(ids).exists().filtered(
            lambda a: a.estado == 'por_confirmar' and (todos or a.create_uid != self.env.user))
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
        # A mano: nunca se anota como «automático» (aunque alguien mande la clave en el contexto).
        respuesta = self.env['brian.herramientas'].with_context(**{CLAVE_AUTO: False}).ejecutar(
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
    pagar_solo = fields.Boolean(ETIQUETA_AUTO, default=lambda self: self.env.company.sudo().dcasa_motorizado_auto,
                                help=AYUDA_AUTO)
    pagar_solo_estado = fields.Char('Ahora', compute='_compute_pagar_solo_estado')

    @api.depends('company_id')
    def _compute_pagar_solo_estado(self):
        for asistente in self:
            asistente.pagar_solo_estado = (asistente.company_id._dcasa_motorizado_auto_texto()
                                           if asistente.company_id else '')

    def action_guardar(self):
        """Guarda los tres ajustes y «Pagar solo» en la empresa. Exige contabilidad o Gerencia ANTES del ``sudo``
        (escribir en la empresa es de administradores) y deja la nota de quién lo cambió en la ficha de la empresa."""
        self.ensure_one()
        if not puede_pagar(self.env.user):
            raise AccessError(self.env._('Los ajustes del motorizado los cambian Gerencia o contabilidad.'))
        empresa = self.env.company
        if self.company_id != empresa:
            raise AccessError(self.env._('Solo se cambian los ajustes de la empresa en que estás.'))
        empresa._dcasa_motorizado_poner(self.cuenta_id, self.motorizado_id, self.diario_id)
        empresa._dcasa_motorizado_poner_auto(self.pagar_solo)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success', 'message': self.env._('Ajustes del motorizado guardados.'), 'sticky': False,
            'next': {'type': 'ir.actions.act_window_close'}}}

