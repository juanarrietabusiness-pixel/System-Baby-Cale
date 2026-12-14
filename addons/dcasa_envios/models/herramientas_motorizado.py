"""Brian, el MCP y Telegram con el pago de envíos al motorizado (el dueño, 2026-12-08; ver ``motorizado.py``).

* ``envios_por_pagar`` (lectura): lo que se le debe al motorizado, venta por venta.
* ``pagar_envio_al_motorizado`` (sensible): la factura del proveedor y su pago. Es la misma acción que el botón de la
  pantalla y que «Permitir» en el aviso de Telegram que llega al despachar.
* ``ver_ajustes_del_motorizado`` (lectura) y ``cambiar_ajustes_del_motorizado`` (sensible): los tres ajustes de la
  empresa y «Pagar solo al motorizado» (``pagar_solo``: quién lo encendió y desde cuándo; al encenderlo por aquí queda
  a nombre de quien lo pide).

Solo para Gerencia y contabilidad (``account.group_account_user``). Corren como la persona: la contabilidad sin
``sudo``; la venta y la entrega se buscan con ``sudo`` solo para saber de cuál se habla (se dicen sus números).
"""
from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.herramientas_comun import fecha, moneda
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError, UserError

from .motorizado import ESTADOS, GRUPO_PAGA, TIPOS_DIARIO, TIPOS_PASIVO, puede_pagar

QUIEN_PAGA = (GRUPO_PAGA,)
MAX_FILAS = 50
PARAM_ENTREGA = {'type': 'string', 'description': 'La entrega (WH/OUT/00012) o la venta (S00026).'}
SIN_PERMISO = 'Pagarle al motorizado y sus ajustes son de contabilidad: lo hacen Gerencia o contabilidad.'


class BrianHerramientasMotorizado(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    @api.model
    def _b_envio_motorizado(self, texto, crear=False):
        """El envío por pagar de la entrega o la venta que se dijo. Sin crear: solo revisa que se pueda pagar (lanza
        ``BrianError`` con el porqué) y devuelve el registro si ya existe. ``crear``: si falta, lo prepara (sin aviso).
        """
        texto = str(texto or '').strip()
        if not texto:
            raise BrianError('Dime la entrega (WH/OUT/00012) o la venta (S00026).')
        empresas = self.env.companies.ids
        entrega = self.env['stock.picking'].sudo().search([
            ('name', '=ilike', texto), ('picking_type_code', '=', 'outgoing'), ('company_id', 'in', empresas)],
            limit=2)
        orden = entrega.sale_id if len(entrega) == 1 else self.env['sale.order'].sudo().search(
            [('name', '=ilike', texto), ('company_id', 'in', empresas)], limit=2)
        if len(orden) != 1:
            raise BrianError(f'No encontré la entrega ni la venta «{texto}». Dime el número exacto (WH/OUT/00012 o '
                             'S00026).')
        Motorizado = self.env['dcasa.envio.motorizado']
        registro = Motorizado.sudo().search([('orden_id', '=', orden.id)], limit=1)
        if registro:
            return registro
        salidas = orden.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state == 'done')
        if not salidas:
            raise BrianError(f'{orden.name} todavía no sale de bodega: el envío se le paga al motorizado cuando Bodega '
                             'valida la entrega.')
        faltan = orden.company_id._dcasa_motorizado_faltan()
        if faltan:
            raise BrianError('Faltan los ajustes del motorizado: ' + ', '.join(faltan) + '. Ponlos en Envíos › '
                             'Ajustes del motorizado (o con cambiar_ajustes_del_motorizado).')
        if Motorizado._monto_de_la_venta(orden) <= 0:
            raise BrianError(f'La factura de {orden.name} no llevó envío a la cuenta de los envíos por pagar al '
                             'motorizado: no hay nada que pagarle por aquí. Si se facturó antes de poner la cuenta, '
                             'su envío quedó como venta: eso lo decide la contadora.')
        if not crear:
            return Motorizado.sudo()
        return Motorizado._preparar_de_la_entrega(salidas.sorted('date_done')[-1:], avisar=False)

    @api.model
    def _b_ajustes_motorizado_pedidos(self, cuenta=None, motorizado=None, diario=None, vaciar=False):
        """``(cuenta, motorizado, diario)`` como quedarían: lo que no se dice se queda como está."""
        empresa = self.env.company.sudo()
        if vaciar:
            if cuenta or motorizado or diario:
                raise BrianError('O vacías los ajustes o los cambias, las dos cosas a la vez no.')
            return (self.env['account.account'], self.env['res.partner'], self.env['account.journal'])
        if not (cuenta or motorizado or diario):
            raise BrianError('Dime qué cambiar: la cuenta, el motorizado, el diario, pagar_solo (true o false) o '
                             'vaciar=true.')
        nueva_cuenta = empresa.dcasa_envio_cuenta_pasivo_id.sudo(False)
        if cuenta:
            nueva_cuenta = self._b_resolver('account.account', cuenta, 'cuenta', exactos=('code',))
            if nueva_cuenta.account_type not in TIPOS_PASIVO:
                raise BrianError(f'{nueva_cuenta.display_name} no es una cuenta de pasivo (corriente o no corriente): '
                                 'los envíos por pagar al motorizado van a una de pasivo.')
        nuevo_motorizado = empresa.dcasa_motorizado_id.sudo(False)
        if motorizado:
            nuevo_motorizado = self._b_contacto(motorizado, 'motorizado')
        nuevo_diario = empresa.dcasa_motorizado_diario_id.sudo(False)
        if diario:
            nuevo_diario = self._b_resolver('account.journal', diario, 'diario', exactos=('code', 'name'), dominio=[
                ('type', 'in', TIPOS_DIARIO), ('company_id', 'in', self.env.companies.ids)])
        return nueva_cuenta, nuevo_motorizado, nuevo_diario

    @api.model
    def _b_ajustes_motorizado(self):
        empresa = self.env.company.sudo()
        faltan = empresa._dcasa_motorizado_faltan()
        return {
            'cuenta': empresa.dcasa_envio_cuenta_pasivo_id.display_name or 'vacía (PENDIENTE: la escoge la contadora)',
            'motorizado': empresa.dcasa_motorizado_id.display_name or 'vacío',
            'diario': empresa.dcasa_motorizado_diario_id.display_name or 'vacío',
            'envio_en_la_factura': ('va a la cuenta de los envíos por pagar (no es venta)'
                                    if empresa.dcasa_envio_cuenta_pasivo_id else
                                    'se factura como venta (falta la cuenta)'),
            'pago_al_despachar': ('se prepara al validar la entrega' if not faltan else
                                  'no se prepara: falta ' + ', '.join(faltan)),
            **self._b_pagar_solo_motorizado(empresa),
        }

    @api.model
    def _b_pagar_solo_motorizado(self, empresa):
        """«Pagar solo al motorizado»: si está encendido, quién lo autorizó y desde cuándo (y si esa persona ya no
        puede pagar, que llegan las tarjetas de siempre)."""
        datos = {'pagar_solo': bool(empresa.dcasa_motorizado_auto),
                 'pagar_solo_estado': empresa._dcasa_motorizado_auto_texto()}
        if empresa.dcasa_motorizado_auto:
            desde = empresa.dcasa_motorizado_auto_desde
            datos.update(pagar_solo_autorizado_por=empresa.dcasa_motorizado_auto_por.name or '',
                         pagar_solo_desde=fields.Datetime.context_timestamp(self, desde).strftime('%d/%m/%Y %H:%M')
                         if desde else '')
            por_que = empresa._dcasa_motorizado_por_que_no_paga_solo(empresa.dcasa_motorizado_auto_por)
            if por_que:
                datos['pagar_solo_aviso'] = (f'No se está pagando solo: {por_que}. Llegan las tarjetas de Telegram '
                                             'de siempre. Apágalo y vuélvelo a encender para que quede a otro nombre.')
        return datos

    @api.model
    def _b_cambia_ajustes_motorizado(self, argumentos):
        """¿Pide cambiar los tres ajustes (o vaciarlos)? Si no pide nada de eso ni ``pagar_solo``, también (para
        que ``_b_ajustes_motorizado_pedidos`` diga qué falta)."""
        if argumentos.get('pagar_solo') is not None and not isinstance(argumentos['pagar_solo'], bool):
            raise BrianError('pagar_solo es true (se le paga solo al validar la entrega) o false (se pide permiso).')
        if any(argumentos.get(clave) for clave in ('cuenta', 'motorizado', 'diario', 'vaciar')):
            return True
        return argumentos.get('pagar_solo') is None

    # ------------------------------------------------------------------
    # Herramientas
    # ------------------------------------------------------------------

    @herramienta(
        nombre='envios_por_pagar',
        descripcion='Lo que se le debe al motorizado: cada venta ya despachada cuyo envío falta pagarle, con su '
                    'entrega, clienta y monto. Con todos=true, también los ya pagados.',
        parametros={'todos': {'type': 'boolean', 'description': 'También los ya pagados (los últimos 50).'}},
        nivel='lectura', categoria='contabilidad', grupos=QUIEN_PAGA,
        ejemplos=['¿cuánto le debemos al motorizado? → envios_por_pagar()'],
    )
    def _h_envios_por_pagar(self, todos=False):
        Motorizado = self.env['dcasa.envio.motorizado']   # como la persona: el ACL la deja leer (contabilidad)
        por_pagar = Motorizado.search([('estado', '=', 'por_pagar')])
        registros = Motorizado.search([] if todos else [('estado', '=', 'por_pagar')], limit=MAX_FILAS)
        estados = dict(ESTADOS)
        filas = []
        for registro in registros.sudo():   # ya leídos con su permiso; sudo solo para los números de venta y entrega
            fila = {'venta': registro.orden_id.name, 'entrega': registro.entrega_id.name or '',
                    'clienta': registro.cliente_id.display_name or '', 'monto': moneda(registro.monto),
                    'estado': estados[registro.estado]}
            if registro.estado == 'pagado':
                fila.update(factura=registro.factura_id.name or '', pagado_por=registro.pagado_por.name or '',
                            pagado_el=fecha(registro.pagado_el))
            filas.append(fila)
        return {'por_pagar': len(por_pagar), 'total_por_pagar': moneda(sum(por_pagar.mapped('monto'))),
                'envios': filas, 'ajustes': self._b_ajustes_motorizado()}

    @herramienta(
        nombre='pagar_envio_al_motorizado',
        descripcion='Le paga al motorizado el envío de una venta ya despachada: hace la factura del proveedor contra '
                    'la cuenta de envíos por pagar y su pago con el diario de los ajustes. Una sola vez por venta.',
        parametros={'entrega': PARAM_ENTREGA}, requeridos=['entrega'],
        nivel='sensible', categoria='contabilidad', grupos=QUIEN_PAGA,
        ejemplos=['págale al motorizado el envío de S00026 → pagar_envio_al_motorizado(entrega=S00026)'],
    )
    def _h_pagar_envio_al_motorizado(self, entrega):
        if not puede_pagar(self.env.user):
            raise BrianError(SIN_PERMISO)
        registro = self._b_envio_motorizado(entrega, crear=True)
        if not registro:
            raise BrianError(f'No pude preparar el envío por pagar de «{entrega}»: revisa la venta y los ajustes.')
        try:
            resultado = self.env['dcasa.envio.motorizado'].browse(registro.id)._pagar()
        except (UserError, AccessError) as error:
            raise BrianError(error.args[0] if error.args else str(error)) from error
        return {'mensaje': resultado['mensaje'], 'venta': registro.orden_id.name, 'repetido': resultado['repetido'],
                'factura': resultado.get('factura') or registro.factura_id.name, 'monto': moneda(registro.monto)}

    @herramienta(
        nombre='ver_ajustes_del_motorizado',
        descripcion='Los ajustes del pago de envíos al motorizado: la cuenta de pasivo de los envíos por pagar, el '
                    'contacto del motorizado, el diario de pago y si se le paga solo al validar la entrega '
                    '(pagar_solo: quién lo encendió y desde cuándo).',
        nivel='lectura', categoria='contabilidad', grupos=QUIEN_PAGA,
        ejemplos=['¿a qué cuenta va el envío? → ver_ajustes_del_motorizado()'],
    )
    def _h_ver_ajustes_del_motorizado(self):
        return self._b_ajustes_motorizado()

    @herramienta(
        nombre='cambiar_ajustes_del_motorizado',
        descripcion='Cambia los ajustes del pago de envíos al motorizado: la cuenta de pasivo (código), el contacto, '
                    'el diario de pago y pagar_solo (pagarle solo al validar la entrega, sin pedir permiso, a nombre '
                    'de quien lo enciende). vaciar=true vacía los tres primeros.',
        parametros={
            'cuenta': {'type': 'string', 'description': 'Código o nombre de la cuenta de pasivo.'},
            'motorizado': {'type': 'string', 'description': 'Nombre o celular del contacto del motorizado.'},
            'diario': {'type': 'string', 'description': 'Banco o efectivo con que se le paga.'},
            'vaciar': {'type': 'boolean', 'description': 'Deja los tres vacíos (el envío vuelve a ser venta).'},
            'pagar_solo': {'type': 'boolean', 'description': 'true: se le paga solo al validar la entrega, a tu '
                                                             'nombre. false: se vuelve a pedir permiso por Telegram.'},
        },
        nivel='sensible', categoria='contabilidad', grupos=QUIEN_PAGA,
        ejemplos=['la cuenta de los envíos del motorizado es la 2190 → cambiar_ajustes_del_motorizado(cuenta=2190)',
                  'que se le pague solo al motorizado al despachar → cambiar_ajustes_del_motorizado(pagar_solo=true)'],
    )
    def _h_cambiar_ajustes_del_motorizado(self, cuenta=None, motorizado=None, diario=None, vaciar=False,
                                          pagar_solo=None):
        if not puede_pagar(self.env.user):
            raise BrianError(SIN_PERMISO)
        argumentos = {'cuenta': cuenta, 'motorizado': motorizado, 'diario': diario, 'vaciar': vaciar,
                      'pagar_solo': pagar_solo}
        mensajes = []
        if self._b_cambia_ajustes_motorizado(argumentos):
            nuevos = self._b_ajustes_motorizado_pedidos(cuenta, motorizado, diario, vaciar)
            texto = self.env.company._dcasa_motorizado_poner(*nuevos)
            mensajes.append(f'Ajustes del motorizado guardados: {texto}.')
        if pagar_solo is not None:
            try:
                texto = self.env.company._dcasa_motorizado_poner_auto(pagar_solo)
            except AccessError as error:
                raise BrianError(error.args[0] if error.args else str(error)) from error
            mensajes.append(f'Pagar solo al motorizado: {texto}.')
        return {'mensaje': ' '.join(mensajes), **self._b_ajustes_motorizado()}


class BrianPoliticaMotorizado(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_pagar_envio_al_motorizado(self, argumentos):
        """Quien paga es contabilidad o Gerencia; la venta salió de bodega, hay ajustes y envío; no está pagado."""
        if not puede_pagar(self.env.user):
            raise BrianError(SIN_PERMISO)
        registro = self.env['brian.herramientas']._b_envio_motorizado(argumentos.get('entrega'))
        if registro.estado == 'pagado':
            raise BrianError(f'El envío de {registro.orden_id.name} ya se le pagó al motorizado '
                             f'({registro.factura_id.name}, lo pagó {registro.pagado_por.name}): no hago otro pago.')

    def _resumir_pagar_envio_al_motorizado(self, argumentos):
        Herramientas = self.env['brian.herramientas']
        Motorizado = self.env['dcasa.envio.motorizado']
        registro = Herramientas._b_envio_motorizado(argumentos.get('entrega'))
        if registro:
            orden, entrega, monto = registro.orden_id, registro.entrega_id, registro.monto
        else:
            texto = str(argumentos.get('entrega') or '').strip()
            entrega = self.env['stock.picking'].sudo().search([('name', '=ilike', texto)], limit=1)
            orden = entrega.sale_id or self.env['sale.order'].sudo().search([('name', '=ilike', texto)], limit=1)
            monto = Motorizado._monto_de_la_venta(orden)
        ajustes = orden.company_id.sudo()
        return '\n'.join((
            f'Pagarle al motorizado el envío de {orden.name}'
            + (f' (entrega {entrega.name}' if entrega else ' (') + f', clienta {orden.partner_id.display_name}).',
            f'• Factura del proveedor a {ajustes.dcasa_motorizado_id.display_name} por {moneda(monto)}, contra la '
            f'cuenta {ajustes.dcasa_envio_cuenta_pasivo_id.display_name}.',
            f'• Pago de {moneda(monto)} por {ajustes.dcasa_motorizado_diario_id.display_name}.',
            '• Una sola vez: si ya se pagó, no se repite.'))

    def _verificar_cambiar_ajustes_del_motorizado(self, argumentos):
        if not puede_pagar(self.env.user):
            raise BrianError(SIN_PERMISO)
        Herramientas = self.env['brian.herramientas']
        if Herramientas._b_cambia_ajustes_motorizado(argumentos):
            Herramientas._b_ajustes_motorizado_pedidos(
                argumentos.get('cuenta'), argumentos.get('motorizado'), argumentos.get('diario'),
                bool(argumentos.get('vaciar')))
        if argumentos.get('pagar_solo'):
            por_que = self.env.company._dcasa_motorizado_por_que_no_paga_solo(self.env.user)
            if por_que:
                raise BrianError(f'No se puede encender «Pagar solo al motorizado» a tu nombre: {por_que}.')

    def _resumir_cambiar_ajustes_del_motorizado(self, argumentos):
        Herramientas = self.env['brian.herramientas']
        empresa = self.env.company
        lineas = ['Cambiar los ajustes del pago de envíos al motorizado.']
        if Herramientas._b_cambia_ajustes_motorizado(argumentos):
            cuenta, motorizado, diario = Herramientas._b_ajustes_motorizado_pedidos(
                argumentos.get('cuenta'), argumentos.get('motorizado'), argumentos.get('diario'),
                bool(argumentos.get('vaciar')))
            lineas += [f'• Antes: {empresa._dcasa_motorizado_texto()}.',
                       f'• Ahora: cuenta: {cuenta.display_name or "vacía"}; '
                       f'motorizado: {motorizado.display_name or "vacío"}; diario: {diario.display_name or "vacío"}.']
            if not cuenta:
                lineas.append('• Con la cuenta vacía, el envío vuelve a facturarse como venta.')
        pagar_solo = argumentos.get('pagar_solo')
        if pagar_solo is not None:
            lineas.append(f'• Pagar solo al motorizado, antes: {empresa._dcasa_motorizado_auto_texto()}.')
            lineas.append(
                f'• Pagar solo al motorizado, ahora: encendido a nombre de {self.env.user.name}: al validar la '
                'entrega se hacen solas la factura del proveedor y su pago, sin pedir permiso por Telegram.'
                if pagar_solo else
                '• Pagar solo al motorizado, ahora: apagado: al validar la entrega se vuelve a pedir permiso por '
                'Telegram.')
        return '\n'.join(lineas)
