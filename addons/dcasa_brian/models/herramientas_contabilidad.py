"""Herramientas de contabilidad: reportes, facturas, pagos, conciliación y cierre de mes.

Las cifras las calcula Odoo (``dcasa.reporte.contable`` y ``dcasa.conciliacion``); aquí solo
se compactan para el chat. Una factura publicada o pagada NUNCA se edita desde Brian: se
corrige con nota de crédito, y eso lo hace una persona.
"""
from datetime import timedelta

from odoo import Command, api, models
from odoo.addons.dcasa_base.models.cobros import COBRAN

from . import herramientas_comun as c
from .registro import BrianError, herramienta

FACTURACION = ('account.group_account_invoice',)
# Registrar cobros: Caja, Gerencia, contabilidad o administrador (decisión de la gerencia A5, «el cobro solo en Caja»).
QUIEN_COBRA = ('account.group_account_invoice', tuple(COBRAN))
LECTOR_CONTABLE = ('account.group_account_readonly',)
CONTADOR = ('account.group_account_user',)
PARAM_FACTURA = {'type': 'string', 'description': 'Número («INV/2026/00012»), borrador («#45») o cliente/proveedor.'}
PARAM_PRODUCTO = {'type': 'string', 'description': 'Producto (nombre o código). En facturas de proveedor puede ser '
                                                    'un concepto libre, p. ej. «Flete de septiembre».'}
PARAM_CANTIDAD = {'type': 'number', 'description': 'Cantidad. Por defecto 1.'}
PARAM_PRECIO = {'type': 'number', 'description': 'Precio unitario. Si no lo das, el del producto.'}
REPORTES = ['estado_resultados', 'balance_general', 'flujo_efectivo', 'balance_comprobacion', 'libro_mayor', 'itbms',
            'analitica']
GERENCIA_CONTABLE = ('account.group_account_manager',)
COMPARAR = ('periodo_anterior', 'anio_anterior')
COMPARABLES = ('estado_resultados', 'balance_general', 'flujo_efectivo')
CAMPOS_FACTURA = {'fecha': 'invoice_date', 'vencimiento': 'invoice_date_due', 'referencia': 'ref',
                  'tercero': 'partner_id'}


class BrianHerramientasContabilidad(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    @api.model
    def _b_sin_venta_por_facturar(self, partner):
        """Una factura de cliente no se hace SUELTA si la clienta tiene una cotización abierta o una venta por
        facturar (1.6, el jefe, 2026-12-04: así nacieron las facturas repetidas): se factura desde la venta."""
        Orden = self.env['sale.order'].sudo()   # solo para ver si existe: se dicen los números y nada más
        abiertas = Orden.search([
            ('partner_id', 'child_of', partner.commercial_partner_id.id),
            '|', ('state', 'in', ('draft', 'sent')), '&', ('state', '=', 'sale'), ('invoice_status', '=', 'to invoice'),
        ], order='id desc', limit=5)
        if not abiertas:
            return
        numeros = ', '.join(abiertas.mapped('name'))
        if 'validar_pago_y_facturar' in self._todas():
            siguiente = (f'Si ya pagó, dime «el pago de {abiertas[0].name} está bien» (validar_pago_y_facturar con '
                         f'venta={abiertas[0].name}): la factura sale desde la venta, con el envío, y queda cobrada.')
        else:
            siguiente = 'Factúrala desde la venta.'
        raise BrianError(f'{partner.display_name} tiene una cotización o venta abierta ({numeros}): no hice una '
                         f'factura suelta, para no duplicarla. {siguiente}')

    @api.model
    def _b_resumen_factura(self, factura):
        return {
            'factura': self._b_numero_factura(factura),
            'tipo': self._b_tipo_factura(factura),
            'tercero': factura.partner_id.display_name or '',
            'estado': self._b_estado_factura(factura),
            'fecha': c.fecha(factura.invoice_date),
            'vence': c.fecha(factura.invoice_date_due),
            'lineas': [{
                'concepto': linea.product_id.display_name or linea.name or '',
                'cantidad': c.cantidad(linea.quantity),
                'precio': c.moneda(linea.price_unit),
                'total': c.moneda(linea.price_total),
            } for linea in factura.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product')][:c.MAX_FILAS],
            'subtotal': c.moneda(factura.amount_untaxed),
            'itbms': c.moneda(factura.amount_tax),
            'total': c.moneda(factura.amount_total),
            'pendiente': c.moneda(factura.amount_residual),
            **self._b_abono(factura),
            **({'origen': self._b_origen(factura)} if factura.move_type in ('out_invoice', 'out_refund') else {}),
        }

    @api.model
    def _b_abono(self, factura):
        """Una factura de cliente en abono: lo pagado, lo que falta y hasta cuándo, de ``_dcasa_estado_abono`` (la
        misma fuente del papel de ABONO, las Condiciones, «Mi cuenta» y los correos). Las demás: nada."""
        if factura.move_type != 'out_invoice' or not factura._dcasa_es_abono():
            return {}
        estado = factura._dcasa_estado_abono()
        abono = {'inicio': c.fecha(estado['inicio']), 'pagado': c.moneda(estado['pagado']),
                 'saldo': c.moneda(estado['saldo'])}
        if estado['vence']:
            abono['vence'] = c.fecha(estado['vence'])
            abono['vencido'] = estado['vencido']
        return {'abono': abono}

    @api.model
    def _b_valores_linea(self, factura, producto, cantidad, precio):
        if cantidad is not None and cantidad <= 0:
            raise BrianError('La cantidad tiene que ser mayor que cero.')
        if precio is not None and precio < 0:
            raise BrianError('El precio no puede ser negativo.')
        valores = {'quantity': cantidad or 1}
        proveedor = factura.move_type in ('in_invoice', 'in_refund') if factura else False
        texto = str(producto or '').strip()
        hay = self.env['product.product'].search_count(
            ['|', '|', ('default_code', '=ilike', texto), ('barcode', '=ilike', texto),
             ('display_name', 'ilike', texto)], limit=1)
        if hay or not proveedor:
            valores['product_id'] = self._b_producto(texto).id
        else:
            if precio is None:
                raise BrianError(f'«{texto}» no es un producto del catálogo: para un concepto libre dime el precio.')
            valores['name'] = texto
        if precio is not None:
            valores['price_unit'] = precio
        return valores

    @api.model
    def _b_diario_pago(self, texto):
        dominio = [('type', 'in', ('bank', 'cash')), ('company_id', 'in', self.env.companies.ids)]
        diarios = self.env['account.journal'].search(dominio)
        if texto:
            return self._b_resolver('account.journal', texto, 'forma de pago', exactos=('code', 'name'),
                                    dominio=dominio)
        if len(diarios) == 1:
            return diarios
        raise BrianError('¿Con qué se pagó? Opciones: ' + '; '.join(diarios.mapped('name')) + '.')

    @api.model
    def _b_movimiento_banco(self, texto):
        texto = str(texto or '').strip()
        Linea = self.env['account.bank.statement.line']
        encontrados = Linea.search([('move_id.name', '=ilike', texto)], limit=2)
        if len(encontrados) == 1:
            return encontrados
        return self._b_resolver(
            'account.bank.statement.line', texto, 'movimiento bancario', dominio=[('is_reconciled', '=', False)],
            buscar=['|', ('payment_ref', 'ilike', texto), ('partner_id', 'ilike', texto)],
            describir=lambda ln: f'{ln.move_id.name} — {c.fecha(ln.date)} — {ln.payment_ref or ""} — '
                                 f'{c.moneda(ln.amount)}')

    # ------------------------------------------------------------------
    # Reportes
    # ------------------------------------------------------------------

    @herramienta(
        nombre='reporte_contable',
        descripcion='Reportes contables: estado de resultados, balance general, balance de comprobación, libro mayor '
                    'de una cuenta, resumen de ITBMS (lo del periodo y el acumulado por pagar o saldo a favor) o '
                    'rentabilidad analítica.',
        parametros={
            'reporte': {'type': 'string', 'enum': REPORTES, 'description': 'Cuál reporte.'},
            'periodo': c.PARAM_PERIODO, 'desde': c.PARAM_DESDE, 'hasta': c.PARAM_HASTA,
            'cuenta': {'type': 'string', 'description': 'Solo para libro_mayor: código o nombre de la cuenta, '
                                                        'p. ej. «Caja» o «101».'},
        },
        requeridos=['reporte'],
        nivel='lectura', categoria='contabilidad', grupos=LECTOR_CONTABLE,
        ejemplos=['utilidad del mes pasado → estado_resultados, mes_pasado', 'ITBMS a pagar este mes → itbms',
                  '¿cuánto ITBMS debo en total? → itbms (el acumulado va a la fecha final)'],
    )
    def _h_reporte_contable(self, reporte, periodo=None, desde=None, hasta=None, cuenta=None):
        return self._b_reporte(reporte, periodo, desde, hasta, cuenta=cuenta)

    @herramienta(
        nombre='comparar_periodos',
        descripcion='Estado de resultados, balance general o flujo de efectivo de un periodo al lado del periodo '
                    'anterior o del mismo periodo del año pasado, con la variación.',
        parametros={
            'reporte': {'type': 'string', 'enum': list(COMPARABLES), 'description': 'Cuál reporte.'},
            'contra': {'type': 'string', 'enum': list(COMPARAR),
                       'description': 'periodo_anterior (por defecto) o anio_anterior.'},
            'periodo': c.PARAM_PERIODO, 'desde': c.PARAM_DESDE, 'hasta': c.PARAM_HASTA,
        },
        requeridos=['reporte'],
        nivel='lectura', categoria='contabilidad', grupos=LECTOR_CONTABLE,
        ejemplos=['¿vendí más que el mes pasado? → estado_resultados, este_mes',
                  'septiembre contra septiembre del año pasado → anio_anterior'],
    )
    def _h_comparar_periodos(self, reporte, contra='periodo_anterior', periodo=None, desde=None, hasta=None):
        if reporte not in COMPARABLES:
            raise BrianError(f'Solo se comparan: {", ".join(COMPARABLES)}.')
        if contra not in COMPARAR:
            raise BrianError(f'Compara contra: {", ".join(COMPARAR)}.')
        return self._b_reporte(reporte, periodo, desde, hasta, comparar=contra)

    @api.model
    def _b_reporte(self, reporte, periodo=None, desde=None, hasta=None, cuenta=None, comparar=None):
        if reporte not in REPORTES:
            raise BrianError(f'Reporte desconocido. Usa uno de: {", ".join(REPORTES)}.')
        inicio, fin, etiqueta = self._b_rango(periodo, desde, hasta)
        cuenta_ids = None
        if reporte == 'libro_mayor':
            if not cuenta:
                raise BrianError('Para el libro mayor dime la cuenta (código o nombre), p. ej. «Caja».')
            cuenta_ids = self._b_resolver('account.account', cuenta, 'cuenta', exactos=('code',),
                                          dominio=[('company_ids', 'in', self.env.company.ids)]).ids
        datos = self.env['dcasa.reporte.contable'].obtener(reporte, desde=str(inicio), hasta=str(fin),
                                                           cuenta_ids=cuenta_ids, comparar=comparar)
        salida = {'reporte': datos['titulo'], 'periodo': f'{etiqueta} ({c.fecha(datos["desde"])} al '
                                                         f'{c.fecha(datos["hasta"])})'}
        salida.update(getattr(self, f'_b_compactar_{reporte}')(datos))
        if datos.get('comparado'):
            salida['comparado_con'] = (f'{datos["comparado"]["etiqueta"]} ({c.fecha(datos["comparado"]["desde"])} '
                                       f'al {c.fecha(datos["comparado"]["hasta"])})')
            salida['variaciones'] = [{
                'seccion': s['titulo'], 'actual': c.moneda(s['total']), 'comparado': c.moneda(s['comparado']),
                'variacion': c.moneda(s['variacion']),
                'variacion_pct': f'{s["variacion_pct"]} %' if s['variacion_pct'] is not None else 'sin base',
            } for s in datos['secciones']]
        return salida

    def _b_compactar_flujo_efectivo(self, datos):
        r = datos['resumen']
        return {
            'actividades': [{'actividad': s['titulo'], 'total': c.moneda(s['total']),
                             'principales': [{'concepto': self._b_cuenta_txt(f), 'monto': c.moneda(f['monto'])}
                                             for f in sorted(s['filas'], key=lambda f: -abs(f['monto']))[:5]]}
                            for s in datos['secciones']],
            'efectivo_inicial': c.moneda(r['efectivo_inicial']), 'variacion': c.moneda(r['variacion']),
            'efectivo_final': c.moneda(r['efectivo_final']),
            'cuadra': 'sí' if datos['cuadra'] else 'NO: revisar borradores',
        }

    # ------------------------------------------------------------------
    # Resumen para la dueña y antigüedad de saldos
    # ------------------------------------------------------------------

    @herramienta(
        nombre='resumen_contable',
        descripcion='Resumen del negocio: cuánto ganaste (utilidad y ventas contra el periodo anterior), dinero en '
                    'bancos y caja, cuánto te deben, cuánto debes e ITBMS (del periodo y el acumulado por pagar o '
                    'saldo a favor a la fecha final).',
        parametros={'periodo': c.PARAM_PERIODO, 'desde': c.PARAM_DESDE, 'hasta': c.PARAM_HASTA},
        nivel='lectura', categoria='contabilidad', grupos=LECTOR_CONTABLE,
        ejemplos=['¿cuánto gané este mes? → este_mes', '¿cuánta plata hay en el banco?',
                  '¿cuánto ITBMS tengo por pagar este mes?',
                  '¿cuánto ITBMS debo en total? → itbms_acumulado'],
    )
    def _h_resumen_contable(self, periodo=None, desde=None, hasta=None):
        inicio, fin, etiqueta = self._b_rango(periodo, desde, hasta)
        datos = self.env['dcasa.reporte.contable'].obtener('resumen', desde=str(inicio), hasta=str(fin))
        tarjetas = {t['clave']: t for t in datos['tarjetas']}

        def con_comparacion(clave):
            t = tarjetas[clave]
            pct = f'{t["variacion_pct"]:+} %' if t['variacion_pct'] is not None else 'sin base para comparar'
            cifra = {'monto': c.moneda(t['valor']), 'periodo_anterior': c.moneda(t['comparado']), 'cambio': pct}
            # Utilidad con el costo de ventas en cero: Brian no la presenta como ganancia.
            return {**cifra, 'aviso': t['aviso']} if t.get('aviso') else cifra

        return {
            'periodo': f'{etiqueta} ({c.fecha(datos["desde"])} al {c.fecha(datos["hasta"])})',
            'comparado_con': f'{c.fecha(datos["periodo_comparado"]["desde"])} al '
                             f'{c.fecha(datos["periodo_comparado"]["hasta"])}',
            'utilidad': con_comparacion('utilidad'),
            'ventas': con_comparacion('ventas'),
            'dinero_en_bancos_y_caja': c.moneda(tarjetas['bancos']['valor']),
            'bancos': [{'banco': b['nombre'], 'saldo': c.moneda(b['saldo']), 'por_conciliar': b['por_conciliar']}
                       for b in datos['bancos']],
            'te_deben': c.moneda(tarjetas['por_cobrar']['valor']),
            'te_deben_vencido': c.moneda(tarjetas['por_cobrar']['vencido']),
            'a_favor_de_clientes': c.moneda(tarjetas['por_cobrar']['a_favor']),
            'debes_a_proveedores': c.moneda(tarjetas['por_pagar']['valor']),
            'itbms': f'{tarjetas["itbms"]["titulo"]}: {c.moneda(tarjetas["itbms"]["valor"])} (ventas '
                     f'{c.moneda(tarjetas["itbms"]["debito"])} − compras {c.moneda(tarjetas["itbms"]["credito"])})',
            **self._b_itbms_acumulado(tarjetas['itbms']['acumulado'], tarjetas['itbms']['acumulado_al']),
            'quien_debe_mas': [{'cliente': d['nombre'], 'total': c.moneda(d['total']),
                                'vencido': c.moneda(d['vencido'])} for d in datos['deudores']],
            'alertas': [a['texto'] for a in datos['alertas']],
            'cerrado_hasta': c.fecha(datos['bloqueado_hasta']) if datos['bloqueado_hasta'] else 'ningún mes cerrado',
            'nota': 'Cifras de asientos publicados. «itbms» es solo lo del periodo (ventas − compras); '
                    '«itbms_acumulado» es lo que se debe en total a esa fecha (meses anteriores y pagos a la DGI '
                    'incluidos). El ITBMS es un resumen: confírmalo con el contador.',
        }

    @herramienta(
        nombre='antiguedad_saldos',
        descripcion='Quién te debe (o a quién debes) y desde hace cuánto: por cliente o proveedor, en tramos de '
                    'días vencidos (por vencer, 1-30, 31-60, 61-90, 91-120, más de 120).',
        parametros={
            'tipo': {'type': 'string', 'enum': ['por_cobrar', 'por_pagar'], 'description': 'Por defecto por_cobrar.'},
            'fecha': {'type': 'string', 'description': 'Fecha de corte dd/mm/aaaa. Por defecto hoy.'},
            'limite': c.PARAM_LIMITE,
        },
        nivel='lectura', categoria='contabilidad', grupos=LECTOR_CONTABLE,
        ejemplos=['¿quién me debe? → por_cobrar', '¿a qué proveedores les debo hace más de 60 días? → por_pagar'],
    )
    def _h_antiguedad_saldos(self, tipo='por_cobrar', fecha=None, limite=10):
        if tipo not in ('por_cobrar', 'por_pagar'):
            raise BrianError('El tipo es «por_cobrar» o «por_pagar».')
        corte = c.leer_fecha(fecha, 'fecha de corte', self._b_hoy()) or self._b_hoy()
        datos = self.env['dcasa.reporte.contable'].obtener(tipo, hasta=str(corte))
        nombres = {t['clave']: t['nombre'] for t in datos['tramos']}
        t = datos['totales']
        return {
            'tipo': 'te deben (por cobrar)' if tipo == 'por_cobrar' else 'debes (por pagar)',
            'al': c.fecha(corte),
            'total': c.moneda(t['total']), 'vencido': c.moneda(t['vencido']), 'a_favor': c.moneda(t['a_favor']),
            'por_tramo': {nombres[k]: c.moneda(t[k]) for k in nombres if t[k]},
            'terceros': len(datos['filas']),
            'detalle': [{
                'tercero': f['nombre'], 'telefono': f['telefono'], 'total': c.moneda(f['total']),
                'vencido': c.moneda(f['vencido']),
                'tramos': {nombres[k]: c.moneda(v) for k, v in f['tramos'].items() if v},
                'documentos': [f'{d["documento"]} vence {c.fecha(d["vence"])} — {c.moneda(d["monto"])}'
                               for d in f['documentos'][:5]],
            } for f in datos['filas'][:c.limite(limite)]],
        }

    @staticmethod
    def _b_cuenta_txt(fila):
        return f'{fila["codigo"]} {fila["nombre"]}'.strip()

    def _b_compactar_estado_resultados(self, datos):
        r = datos['resumen']
        return {
            'secciones': [{'seccion': s['titulo'], 'total': c.moneda(s['total']),
                           'cuentas': [{'cuenta': self._b_cuenta_txt(f), 'monto': c.moneda(f['monto'])}
                                       for f in s['filas'][:5]]}
                          for s in datos['secciones'] if s['filas']],
            'utilidad_bruta': c.moneda(r['utilidad_bruta']),
            'utilidad_operativa': c.moneda(r['utilidad_operativa']),
            'utilidad_neta': c.moneda(r['utilidad_neta']),
            'margen_bruto': f'{r["margen_bruto"]} %' if r['margen_bruto'] is not None else 'sin ventas',
            **({'aviso': r['aviso_costo']} if r.get('aviso_costo') else {}),
        }

    def _b_compactar_balance_general(self, datos):
        t = datos['totales']
        return {
            'secciones': [{'seccion': s['titulo'], 'total': c.moneda(s['total'])} for s in datos['secciones']],
            'activo': c.moneda(t['activo']), 'pasivo': c.moneda(t['pasivo']),
            'patrimonio': c.moneda(t['patrimonio']), 'pasivo_y_patrimonio': c.moneda(t['pasivo_y_patrimonio']),
            'cuadra': 'sí' if datos['cuadra'] else 'NO: revisar',
        }

    def _b_compactar_balance_comprobacion(self, datos):
        filas = datos['filas']
        return {
            'cuentas': len(filas),
            'filas': [{'cuenta': self._b_cuenta_txt(f), 'inicial': c.moneda(f['inicial']), 'debe': c.moneda(f['debe']),
                       'haber': c.moneda(f['haber']), 'final': c.moneda(f['final'])} for f in filas[:c.MAX_FILAS]],
            'mostradas': min(len(filas), c.MAX_FILAS),
            'totales': {k: c.moneda(v) for k, v in datos['totales'].items()},
            'cuadra': 'sí' if datos['cuadra'] else 'NO: revisar',
        }

    def _b_compactar_libro_mayor(self, datos):
        cuentas = []
        for cuenta in datos['cuentas']:
            lineas = cuenta['lineas']
            cuentas.append({
                'cuenta': self._b_cuenta_txt(cuenta), 'saldo_inicial': c.moneda(cuenta['inicial']),
                'debe': c.moneda(cuenta['debe']), 'haber': c.moneda(cuenta['haber']),
                'saldo_final': c.moneda(cuenta['final']), 'movimientos': len(lineas),
                'ultimos': [{'fecha': c.fecha(ln['fecha']), 'asiento': ln['asiento'], 'tercero': ln['tercero'],
                             'concepto': ln['concepto'][:60], 'debe': c.moneda(ln['debe']),
                             'haber': c.moneda(ln['haber']), 'saldo': c.moneda(ln['saldo'])}
                            for ln in lineas[-c.MAX_FILAS:]],
            })
        return {'cuentas': cuentas}

    @staticmethod
    def _b_itbms_acumulado(acumulado, al):
        """El ITBMS acumulado A LA FECHA (saldo de las cuentas de ITBMS, como el balance general), dicho claro.

        «Acumulado por pagar al 14/10/2026: $298.90» o «Saldo a favor al 14/10/2026: $12.00»: incluye meses anteriores
        y lo que ya se pagó a la DGI. No es lo del periodo (ventas − compras), que va aparte.
        """
        etiqueta = 'Saldo a favor' if acumulado < 0 else 'Acumulado por pagar'
        return {
            'itbms_acumulado': f'{etiqueta} al {c.fecha(al)}: {c.moneda(abs(acumulado))}',
            'itbms_acumulado_por_pagar': c.moneda(max(acumulado, 0.0)),
            'itbms_saldo_a_favor': c.moneda(max(-acumulado, 0.0)),
        }

    def _b_compactar_itbms(self, datos):
        r = datos['resumen']
        return {
            'impuestos': [{'impuesto': f['nombre'], 'tipo': f['tipo'], 'base': c.moneda(f['base']),
                           'itbms': c.moneda(f['impuesto'])} for f in datos['filas']],
            'debito_fiscal_ventas': c.moneda(r['debito_fiscal']),
            'credito_fiscal_compras': c.moneda(r['credito_fiscal']),
            'a_pagar': c.moneda(r['a_pagar']),
            'a_pagar_es_del_periodo': 'solo ventas − compras del periodo; el total que se debe está en itbms_acumulado',
            **self._b_itbms_acumulado(r['acumulado'], r['al']),
            'cuentas_de_itbms': [{'cuenta': self._b_cuenta_txt(f), 'saldo_acumulado': c.moneda(f['saldo'])}
                                 for f in datos.get('cuentas', [])[:c.MAX_FILAS]],
        }

    def _b_compactar_analitica(self, datos):
        return {'cuentas': [{'plan': f['plan'], 'cuenta': f['nombre'], 'ingresos': c.moneda(f['ingresos']),
                             'costos': c.moneda(f['costos']), 'margen': c.moneda(f['margen'])}
                            for f in datos['filas'][:c.MAX_FILAS]]}

    # ------------------------------------------------------------------
    # Facturas: lectura
    # ------------------------------------------------------------------

    @herramienta(
        nombre='facturas_pendientes',
        descripcion='Facturas por cobrar (de clientes) o por pagar (a proveedores) que siguen abiertas.',
        parametros={
            'tipo': {'type': 'string', 'enum': ['por_cobrar', 'por_pagar'], 'description': 'Por defecto por_cobrar.'},
            'solo_vencidas': {'type': 'boolean', 'description': 'true = solo las vencidas. Por defecto false.'},
            'tercero': {'type': 'string', 'description': 'Filtrar por cliente o proveedor. Opcional.'},
            'limite': c.PARAM_LIMITE,
        },
        nivel='lectura', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['¿qué facturas debemos a proveedores? → por_pagar', 'facturas vencidas de clientes'],
    )
    def _h_facturas_pendientes(self, tipo='por_cobrar', solo_vencidas=False, tercero=None, limite=10):
        dominio = [('move_type', '=', 'in_invoice' if tipo == 'por_pagar' else 'out_invoice'),
                   ('state', '=', 'posted'), ('payment_state', 'in', ('not_paid', 'partial'))]
        if solo_vencidas:
            dominio.append(('invoice_date_due', '<', self._b_hoy()))
        if tercero:
            dominio.append(('commercial_partner_id', '=', self._b_contacto(tercero, 'tercero').id))
        Move = self.env['account.move']
        facturas = Move.search(dominio, order='invoice_date_due, id')
        hoy = self._b_hoy()
        resultado = {
            'tipo': 'por pagar' if tipo == 'por_pagar' else 'por cobrar',
            'facturas_abiertas': len(facturas),
            'total_pendiente': c.moneda(sum(facturas.mapped('amount_residual'))),
            'facturas': [{
                'factura': f.name, 'tercero': f.partner_id.display_name, 'fecha': c.fecha(f.invoice_date),
                'vence': c.fecha(f.invoice_date_due), 'total': c.moneda(f.amount_total),
                'pendiente': c.moneda(f.amount_residual),
                'vencida': bool(f.invoice_date_due and f.invoice_date_due < hoy),
                **self._b_abono(f),
            } for f in facturas[:c.limite(limite)]],
        }
        if nota := c.alcance(self.env):
            resultado['alcance'] = nota
        return resultado

    @herramienta(
        nombre='ver_factura',
        descripcion='Detalle de una factura de cliente o proveedor: estado, líneas, ITBMS, total y lo pendiente.',
        parametros={'factura': PARAM_FACTURA}, requeridos=['factura'],
        nivel='lectura', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['ver INV/2026/00012'],
    )
    def _h_ver_factura(self, factura):
        return self._b_resumen_factura(self._b_factura(factura))

    # ------------------------------------------------------------------
    # Facturas: construcción (solo en borrador)
    # ------------------------------------------------------------------

    @herramienta(
        nombre='crear_factura',
        descripcion='Crea una factura EN BORRADOR, de cliente o de proveedor, con una primera línea. '
                    'Más líneas con agregar_linea_factura; publicarla es aparte. De cliente con una cotización o '
                    'venta abierta no la crea: eso se factura desde la venta.',
        parametros={
            'tipo': {'type': 'string', 'enum': ['cliente', 'proveedor'], 'description': 'De cliente o de proveedor.'},
            'tercero': {'type': 'string', 'description': 'Cliente o proveedor (nombre, celular o RUC).'},
            'producto': PARAM_PRODUCTO, 'cantidad': PARAM_CANTIDAD, 'precio': PARAM_PRECIO,
        },
        requeridos=['tipo', 'tercero', 'producto'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['factura de proveedor de Distribuidora XYZ por «Transporte» $80'],
    )
    def _h_crear_factura(self, tipo, tercero, producto, cantidad=1, precio=None):
        if tipo not in ('cliente', 'proveedor'):
            raise BrianError('El tipo es «cliente» o «proveedor».')
        partner = self._b_contacto(tercero, 'proveedor' if tipo == 'proveedor' else 'cliente')
        if tipo == 'cliente':
            self._b_sin_venta_por_facturar(partner)
        tipo_mov = 'in_invoice' if tipo == 'proveedor' else 'out_invoice'
        valores = self._b_valores_linea(self.env['account.move'].new({'move_type': tipo_mov}), producto,
                                        cantidad, precio)
        factura = self.env['account.move'].create({
            'move_type': tipo_mov, 'partner_id': partner.id, 'invoice_date': self._b_hoy(),
            'invoice_line_ids': [Command.create(valores)],
        })
        return {'mensaje': f'Factura creada en borrador ({self._b_numero_factura(factura)}). Revísala y publícala '
                           'cuando esté lista.', **self._b_resumen_factura(factura)}

    @herramienta(
        nombre='agregar_linea_factura',
        descripcion='Agrega una línea a una factura que está en borrador, con su descuento % si lo lleva.',
        parametros={'factura': PARAM_FACTURA, 'producto': PARAM_PRODUCTO, 'cantidad': PARAM_CANTIDAD,
                    'precio': PARAM_PRECIO,
                    'descuento': {'type': 'number', 'description': 'Descuento de la línea en % (0 a 100).'}},
        requeridos=['factura', 'producto'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['agrega 2 SIL-010 a la factura #45', 'agrega 1 SIL-010 con 10 % de descuento a la #45'],
    )
    def _h_agregar_linea_factura(self, factura, producto, cantidad=1, precio=None, descuento=None):
        movimiento = self._b_factura(factura)
        self._b_exigir_factura_borrador(movimiento)
        valores = self._b_valores_linea(movimiento, producto, cantidad, precio)
        if descuento:
            if not 0 < descuento < 100:
                raise BrianError('El descuento de la línea es un % mayor que 0 y menor que 100.')
            valores['discount'] = descuento
        movimiento.write({'invoice_line_ids': [Command.create(valores)]})
        return {'mensaje': 'Línea agregada.', **self._b_resumen_factura(movimiento)}

    @herramienta(
        nombre='agregar_descuento_global',
        descripcion='Agrega un descuento global (un monto en balboas sobre toda la factura) a una factura de venta en '
                    'borrador: queda como una línea negativa con el impuesto de las demás.',
        parametros={
            'factura': PARAM_FACTURA,
            'monto': {'type': 'number', 'description': 'Monto del descuento en balboas, en positivo.'},
            'concepto': {'type': 'string', 'description': 'Texto de la línea. Por defecto «Descuento».'},
        },
        requeridos=['factura', 'monto'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['descuéntale 5 balboas a toda la factura #45 → monto=5'],
    )
    def _h_agregar_descuento_global(self, factura, monto, concepto=None):
        movimiento = self._b_factura(factura, dominio=[('move_type', '=', 'out_invoice')])
        self._b_exigir_factura_borrador(movimiento)
        lineas = movimiento.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product' and ln.price_subtotal > 0)
        if not lineas:
            raise BrianError('La factura no tiene líneas: agrega los productos antes del descuento.')
        if not monto or monto <= 0:
            raise BrianError('El descuento es un monto mayor que cero.')
        if movimiento.currency_id.compare_amounts(monto, sum(lineas.mapped('price_subtotal'))) >= 0:
            raise BrianError('El descuento no puede ser igual o mayor que lo vendido.')
        impuestos = {ln.tax_ids for ln in lineas}
        if len(impuestos) > 1:
            raise BrianError('Las líneas llevan impuestos distintos: el descuento global se pone a mano, uno por '
                             'cada impuesto.')
        movimiento.write({'invoice_line_ids': [Command.create({
            'name': ' '.join(str(concepto or '').split()) or 'Descuento', 'quantity': 1, 'price_unit': -monto,
            'tax_ids': [Command.set(impuestos.pop().ids)]})]})
        return {'mensaje': 'Descuento global agregado.', **self._b_resumen_factura(movimiento)}

    @herramienta(
        nombre='crear_nota_de_credito',
        descripcion='Crea en borrador la nota de crédito por el total de una factura de venta publicada (devolución '
                    'o rebaja después de facturar). Se ajusta con quitar_linea_factura y se publica con '
                    'publicar_factura.',
        parametros={
            'factura': PARAM_FACTURA,
            'motivo': {'type': 'string', 'description': 'Por qué se hace (sale en la nota), p. ej. «Devolución».'},
        },
        requeridos=['factura', 'motivo'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['nota de crédito de la INV/2026/00012 por devolución → motivo=Devolución del producto'],
    )
    def _h_crear_nota_de_credito(self, factura, motivo):
        movimiento = self._b_factura(factura, dominio=[('move_type', '=', 'out_invoice')])
        if movimiento.state != 'posted':
            raise BrianError(f'{self._b_numero_factura(movimiento)} no está publicada: la nota de crédito es de una '
                             'factura publicada (un borrador se corrige o se borra).')
        motivo = ' '.join(str(motivo or '').split())
        if len(motivo) < 5:
            raise BrianError('Dime el motivo de la nota de crédito (al menos 5 letras).')
        # Un reintento (mala señal, el agente repite la orden) no debe dejar dos notas por el total: cada una sería un
        # documento fiscal más, cobrado por el PAC.
        previas = movimiento.reversal_move_ids.filtered(lambda m: m.state != 'cancel')
        if previas:
            numeros = ', '.join(self._b_numero_factura(m) for m in previas)
            raise BrianError(f'{movimiento.name} ya tiene nota de crédito: {numeros}. Revisa esa antes de hacer otra.')
        asistente = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=movimiento.ids).create({
                'move_ids': [Command.set(movimiento.ids)], 'reason': motivo, 'journal_id': movimiento.journal_id.id})
        nota = self.env['account.move'].browse(asistente.refund_moves()['res_id'])
        return {'mensaje': f'Nota de crédito en borrador (#{nota.id}) de {movimiento.name}: revísala y publícala '
                           'con publicar_factura.', **self._b_resumen_factura(nota)}

    @herramienta(
        nombre='quitar_linea_factura',
        descripcion='Quita una línea (por producto o concepto) de una factura en borrador.',
        parametros={'factura': PARAM_FACTURA, 'producto': PARAM_PRODUCTO},
        requeridos=['factura', 'producto'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['quita el flete de la factura #45'],
    )
    def _h_quitar_linea_factura(self, factura, producto):
        movimiento = self._b_factura(factura)
        self._b_exigir_factura_borrador(movimiento)
        texto = c.normalizar_texto(producto)
        lineas = movimiento.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product')
        coinciden = lineas.filtered(lambda ln: texto in c.normalizar_texto(ln.product_id.display_name or ln.name))
        if len(coinciden) != 1:
            conceptos = '; '.join(ln.product_id.display_name or ln.name or '' for ln in lineas)
            raise BrianError(('Varias líneas coinciden' if coinciden else f'No hay una línea con «{producto}»')
                             + f'. La factura lleva: {conceptos}.')
        movimiento.write({'invoice_line_ids': [Command.delete(coinciden.id)]})
        return {'mensaje': 'Línea quitada.', **self._b_resumen_factura(movimiento)}

    @herramienta(
        nombre='editar_factura',
        descripcion='Cambia la fecha, el vencimiento, la referencia o el cliente/proveedor de una factura EN '
                    'BORRADOR. Una factura publicada o pagada no se edita.',
        parametros={
            'factura': PARAM_FACTURA,
            'campo': {'type': 'string', 'enum': list(CAMPOS_FACTURA), 'description': 'Qué cambiar.'},
            'valor': {'type': 'string', 'description': 'Nuevo valor: fecha dd/mm/aaaa, texto o nombre del tercero.'},
        },
        requeridos=['factura', 'campo', 'valor'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['la factura #45 vence el 15/10/2026 → campo=vencimiento'],
    )
    def _h_editar_factura(self, factura, campo, valor):
        if campo not in CAMPOS_FACTURA:
            raise BrianError(f'Solo puedo cambiar: {", ".join(CAMPOS_FACTURA)}.')
        movimiento = self._b_factura(factura)
        self._b_exigir_factura_borrador(movimiento)
        if campo in ('fecha', 'vencimiento'):
            nuevo = c.leer_fecha(valor, campo)
            if campo == 'vencimiento':
                movimiento.invoice_payment_term_id = False
        elif campo == 'tercero':
            nuevo = self._b_contacto(valor, 'tercero').id
        else:
            nuevo = (valor or '').strip() or False
        movimiento.write({CAMPOS_FACTURA[campo]: nuevo})
        return {'mensaje': f'Actualicé {campo}.', **self._b_resumen_factura(movimiento)}

    # ------------------------------------------------------------------
    # Facturas y pagos: sensibles
    # ------------------------------------------------------------------

    @herramienta(
        nombre='publicar_factura',
        descripcion='Publica (valida) una factura en borrador: le da número y la registra en la contabilidad.',
        parametros={'factura': PARAM_FACTURA}, requeridos=['factura'],
        nivel='sensible', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['publica la factura #45'],
    )
    def _h_publicar_factura(self, factura):
        movimiento = self._b_factura(factura)
        if movimiento.state != 'draft':
            raise BrianError(f'{self._b_numero_factura(movimiento)} ya está {self._b_estado_factura(movimiento)}.')
        if not movimiento.invoice_line_ids.filtered(lambda ln: ln.display_type == 'product'):
            raise BrianError('La factura no tiene líneas: agrega al menos una antes de publicarla.')
        movimiento.action_post()
        return {'mensaje': f'Factura {movimiento.name} publicada.', **self._b_resumen_factura(movimiento)}

    @herramienta(
        nombre='registrar_pago',
        descripcion='Registra un cobro o pago de una factura publicada (total o parcial) con su forma de pago. El '
                    'primer abono de un cliente es al menos la mitad del total (si es menos, solo Gerencia).',
        parametros={
            'factura': PARAM_FACTURA,
            'monto': {'type': 'number', 'description': 'Monto pagado. Si no lo das, el saldo pendiente completo.'},
            'forma_pago': {'type': 'string', 'description': 'Diario: «Efectivo», «Yappy», «Tarjeta», «Tafi», '
                                                           '«Crediviva», banco…'},
            'fecha': {'type': 'string', 'description': 'Fecha del pago dd/mm/aaaa. Por defecto hoy.'},
        },
        requeridos=['factura'],
        nivel='sensible', categoria='contabilidad', grupos=QUIEN_COBRA,
        ejemplos=['Ana pagó INV/2026/00012 por Yappy',
                  'Tafi financió la compra de Ana, INV/2026/00013 → forma_pago=Tafi'],
    )
    def _h_registrar_pago(self, factura, monto=None, forma_pago=None, fecha=None):
        if not self.env.user._dcasa_puede_cobrar():  # la herramienta ni sale; esto es por si acaso
            raise BrianError(self.env._('Los cobros los registra Caja. Pídele a Caja (o a Gerencia) que cobre esta '
                                        'factura.'))
        movimiento = self._b_factura(factura)
        if movimiento.state != 'posted':
            raise BrianError(f'{self._b_numero_factura(movimiento)} está {self._b_estado_factura(movimiento)}: '
                             'solo se pagan facturas publicadas.')
        pendiente = movimiento.amount_residual
        if movimiento.currency_id.is_zero(pendiente):
            raise BrianError(f'{movimiento.name} ya está pagada.')
        monto = pendiente if monto is None else monto
        if monto <= 0 or movimiento.currency_id.compare_amounts(monto, pendiente) > 0:
            raise BrianError(f'El monto tiene que ser mayor que cero y hasta {c.moneda(pendiente)} (lo pendiente).')
        diario = self._b_diario_pago(forma_pago)
        asistente = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=movimiento.ids).create({
                'amount': monto, 'journal_id': diario.id,
                'payment_date': c.leer_fecha(fecha, 'fecha del pago', self._b_hoy()) or self._b_hoy(),
            })
        asistente._create_payments()
        return {'mensaje': f'Pago de {c.moneda(monto)} por {diario.name} registrado en {movimiento.name}.',
                'estado': self._b_estado_factura(movimiento), 'pendiente': c.moneda(movimiento.amount_residual)}

    # ------------------------------------------------------------------
    # Conciliación bancaria
    # ------------------------------------------------------------------

    @herramienta(
        nombre='movimientos_por_conciliar',
        descripcion='Lo que falta por conciliar en el banco (o Yappy, caja): movimientos del extracto, con la '
                    'sugerencia de factura o pago cuando hay una clara, y cobros o pagos ya registrados en facturas '
                    'que todavía esperan su movimiento (cuántos y de cuánto).',
        parametros={'banco': {'type': 'string', 'description': 'Nombre del banco o diario. Opcional: todos.'},
                    'limite': c.PARAM_LIMITE},
        nivel='lectura', categoria='contabilidad', grupos=CONTADOR,
        ejemplos=['¿qué falta conciliar en el banco?', '¿hay cobros en efectivo sin cruzar?'],
    )
    def _h_movimientos_por_conciliar(self, banco=None, limite=10):
        Conciliacion = self.env['dcasa.conciliacion']
        diarios = Conciliacion.diarios()
        if banco:
            elegido = self._b_diario_pago(banco)
            diarios = [d for d in diarios if d['id'] == elegido.id]
        dominio = [('journal_id', 'in', [d['id'] for d in diarios]), ('is_reconciled', '=', False)]
        Linea = self.env['account.bank.statement.line']
        lineas = Linea.search(dominio, order='date desc, id desc', limit=c.limite(limite))
        filas = []
        for linea in lineas:
            sugeridos = [x for x in Conciliacion.candidatos(linea.id) if x['sugerido']]
            filas.append({
                'movimiento': linea.move_id.name, 'banco': linea.journal_id.name, 'fecha': c.fecha(linea.date),
                'concepto': linea.payment_ref or '', 'monto': c.moneda(linea.amount),
                'sugerencia': (f'{sugeridos[0]["asiento"]} — {sugeridos[0]["tercero"]} — '
                               f'{c.moneda(sugeridos[0]["pendiente"])}') if len(sugeridos) == 1 else '',
            })
        return {'por_conciliar': sum(d['pendientes'] for d in diarios),
                'por_banco': [{'banco': d['nombre'], 'pendientes': d['pendientes'],
                               'cobros_y_pagos_sin_cruzar': d['pagos_sin_cruzar']} for d in diarios],
                'movimientos': filas,
                **self._b_pagos_sin_cruzar(diarios, limite)}

    def _b_pagos_sin_cruzar(self, diarios, limite):
        """Los cobros y pagos registrados con «Registrar pago» que esperan su movimiento, por la misma regla que la
        tarjeta «Todo conciliado», el cierre de mes y la pestaña «Cobros y pagos sin movimiento» de la Conciliación
        (``account.payment._dcasa_esperan_su_movimiento``). Cuántos y de cuánto; se cruzan en esa pestaña."""
        pagos = self.env['account.payment']._dcasa_esperan_su_movimiento(
            diarios=self.env['account.journal'].browse([d['id'] for d in diarios]))
        Conciliacion = self.env['dcasa.conciliacion']
        pares = [(p, Conciliacion._pago_fila(p)) for p in pagos.sorted(lambda p: (p.date, p.id), reverse=True)]
        cobros = [f for _p, f in pares if f['tipo'] == 'cobro']
        salidas = [f for _p, f in pares if f['tipo'] == 'pago']
        resultado = {
            'cobros_sin_cruzar': {'cantidad': len(cobros), 'monto': c.moneda(sum(f['monto'] for f in cobros))},
            'pagos_sin_cruzar': {'cantidad': len(salidas), 'monto': c.moneda(-sum(f['monto'] for f in salidas))},
            'cobros_y_pagos': [{
                'banco': p.journal_id.name, 'tipo': f['tipo'], 'fecha': c.fecha(f['fecha']),
                'documento': f['documento'], 'tercero': f['tercero'], 'factura': f['facturas'],
                'monto': c.moneda(abs(f['monto']))} for p, f in pares[:c.limite(limite)]],
        }
        if pares:
            resultado['como_cruzarlos'] = ('Facturación › Conciliación bancaria › pestaña «Cobros y pagos sin '
                                           'movimiento» (un clic crea el movimiento de la caja o el banco y lo cruza).')
        return resultado

    @herramienta(
        nombre='conciliar_movimiento',
        descripcion='Concilia un movimiento del banco con una factura o pago abierto. Sin «con», usa la sugerencia '
                    'si hay una sola clara.',
        parametros={
            'movimiento': {'type': 'string', 'description': 'Número del movimiento («BNK1/2026/00012») o su concepto.'},
            'con': {'type': 'string', 'description': 'Factura o pago que lo explica, p. ej. «INV/2026/00012». '
                                                     'Opcional.'},
        },
        requeridos=['movimiento'],
        nivel='sensible', categoria='contabilidad', grupos=CONTADOR,
        ejemplos=['concilia BNK1/2026/00012 con INV/2026/00012'],
    )
    def _h_conciliar_movimiento(self, movimiento, con=None):
        linea = self._b_movimiento_banco(movimiento)
        if linea.is_reconciled:
            raise BrianError(f'{linea.move_id.name} ya está conciliado.')
        Conciliacion = self.env['dcasa.conciliacion']
        candidatos = Conciliacion.candidatos(linea.id, busqueda=con or None)
        if con:
            texto = c.normalizar_texto(con)
            elegidos = [x for x in candidatos if texto == c.normalizar_texto(x['asiento'])] or candidatos
        else:
            elegidos = [x for x in candidatos if x['sugerido']]
        if len(elegidos) != 1:
            opciones = '; '.join(f'{x["asiento"]} — {x["tercero"]} — {c.moneda(x["pendiente"])}'
                                 for x in candidatos[:5]) or 'ninguna factura o pago abierto coincide'
            raise BrianError(f'No hay una única coincidencia clara para {linea.move_id.name} '
                             f'({c.moneda(linea.amount)}). Opciones: {opciones}. Dime con cuál conciliarlo.')
        elegido = elegidos[0]
        resultado = Conciliacion.conciliar(linea.id, apunte_ids=[elegido['id']])
        return {'mensaje': f'{linea.move_id.name} conciliado con {elegido["asiento"]}.' if resultado['conciliado']
                else f'{linea.move_id.name} quedó conciliado en parte con {elegido["asiento"]}; el resto sigue '
                     'pendiente.', 'conciliado_completo': resultado['conciliado']}

    # ------------------------------------------------------------------
    # Cierre de mes
    # ------------------------------------------------------------------

    @herramienta(
        nombre='guia_cierre_mes',
        descripcion='Lista de chequeo del cierre de mes con datos reales: conciliación bancaria, borradores, '
                    'ventas por facturar, cobros vencidos, ITBMS del mes y si el balance cuadra.',
        parametros={'mes': {'type': 'string', 'description': 'Mes a cerrar «mm/aaaa», p. ej. «09/2026». '
                                                            'Por defecto el mes pasado.'}},
        nivel='lectura', categoria='contabilidad', grupos=CONTADOR,
        ejemplos=['¿qué me falta para cerrar septiembre? → mes=09/2026'],
    )
    def _h_guia_cierre_mes(self, mes=None):
        if mes:
            try:
                numero, anio = (int(x) for x in mes.replace('-', '/').split('/'))
                inicio = self._b_hoy().replace(year=anio, month=numero, day=1)
            except ValueError as error:
                raise BrianError('Escribe el mes como mm/aaaa, p. ej. 09/2026.') from error
        else:
            inicio = (self._b_hoy().replace(day=1) - timedelta(days=1)).replace(day=1)
        fin = (inicio + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        Move = self.env['account.move']
        pasos = []

        def paso(tarea, pendientes, detalle, como):
            pasos.append({'paso': len(pasos) + 1, 'tarea': tarea,
                          'estado': 'pendiente' if pendientes else 'listo', 'detalle': detalle,
                          **({'como': como} if pendientes else {})})

        # Misma fuente que el cierre de mes y la tarjeta «Todo conciliado»: movimientos del extracto sin conciliar Y
        # cobros/pagos registrados que esperan su movimiento (ver ``dcasa.cierre.mes._bancos_por_cruzar``).
        bancos = self.env['dcasa.cierre.mes']._bancos_por_cruzar(fin)
        paso('Conciliar bancos, Yappy y caja', bancos['pendientes'], bancos['detalle'],
             'movimientos_por_conciliar y conciliar_movimiento para los movimientos del extracto; los cobros y pagos '
             'sin cruzar se cruzan en Facturación › Conciliación bancaria › «Cobros y pagos sin movimiento».')
        for tipo, nombre in (('out_invoice', 'Facturas de cliente en borrador'),
                             ('in_invoice', 'Facturas de proveedor en borrador')):
            borradores = Move.search_count([('move_type', '=', tipo), ('state', '=', 'draft'),
                                            '|', ('invoice_date', '=', False), ('invoice_date', '<=', fin)])
            paso(nombre, borradores, c.plural(borradores, 'borrador', 'borradores'),
                 'Revísalas y publícalas (publicar_factura) o elimínalas desde Contabilidad.')
        asientos = Move.search_count([('move_type', '=', 'entry'), ('state', '=', 'draft'), ('date', '<=', fin)])
        paso('Asientos manuales en borrador', asientos, c.plural(asientos, 'asiento'),
             'Publícalos o descártalos desde Contabilidad › Asientos.')
        if self.env['sale.order'].has_access('read'):
            d_inicio, d_fin = self._b_limites(inicio, fin)
            por_facturar = self.env['sale.order'].search_count(
                [('invoice_status', '=', 'to invoice'), ('date_order', '<', d_fin)])
            paso('Ventas confirmadas por facturar', por_facturar, c.plural(por_facturar, 'venta'),
                 'Factúralas desde Ventas › Por facturar.')
        vencidas = Move.search([('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
                                ('payment_state', 'in', ('not_paid', 'partial')), ('invoice_date_due', '<=', fin)])
        paso('Revisar cobros vencidos', len(vencidas),
             f'{c.plural(len(vencidas), "factura")} por {c.moneda(sum(vencidas.mapped("amount_residual")))}',
             'clientes_que_deben; gestiona el cobro o registra los pagos recibidos.')
        Reporte = self.env['dcasa.reporte.contable']
        itbms = Reporte.itbms(desde=inicio, hasta=fin)['resumen']
        pasos.append({'paso': len(pasos) + 1, 'tarea': 'Declarar ITBMS del mes', 'estado': 'revisar',
                      'detalle': f'Débito {c.moneda(itbms["debito_fiscal"])} − crédito '
                                 f'{c.moneda(itbms["credito_fiscal"])} = a pagar {c.moneda(itbms["a_pagar"])}',
                      'como': 'reporte_contable con reporte=itbms para el detalle.'})
        balance = Reporte.balance_general(hasta=fin)
        paso('Balance general cuadra', not balance['cuadra'],
             'Activo = pasivo + patrimonio' if balance['cuadra'] else 'El balance NO cuadra',
             'Revisa el balance de comprobación con tu contador.')
        bloqueo = self.env.company.fiscalyear_lock_date
        return {'mes': f'{inicio.month:02d}/{inicio.year}', 'desde': c.fecha(inicio), 'hasta': c.fecha(fin),
                'pendientes': sum(1 for p in pasos if p['estado'] == 'pendiente'), 'pasos': pasos,
                'mes_cerrado': 'sí' if bloqueo and bloqueo >= fin else 'no',
                'contabilidad_cerrada_hasta': c.fecha(bloqueo) if bloqueo else 'ningún mes cerrado'}

    @api.model
    def _b_mes(self, mes):
        """«mm/aaaa» → primer día del mes; sin mes, el mes pasado."""
        if not mes:
            return (self._b_hoy().replace(day=1) - timedelta(days=1)).replace(day=1)
        try:
            numero, anio = (int(x) for x in mes.replace('-', '/').split('/'))
            return self._b_hoy().replace(year=anio, month=numero, day=1)
        except ValueError as error:
            raise BrianError('Escribe el mes como mm/aaaa, p. ej. 09/2026.') from error

    @herramienta(
        nombre='cerrar_mes',
        descripcion='Cierra un mes contable: revisa la lista de chequeo y, si todo está listo, fija la fecha de '
                    'bloqueo para que nadie cambie ese mes. Opcionalmente bloquea también el ITBMS ya declarado.',
        parametros={
            'mes': {'type': 'string', 'description': 'Mes a cerrar «mm/aaaa». Por defecto el mes pasado.'},
            'bloquear_itbms': {'type': 'boolean', 'description': 'true si la declaración de ITBMS del mes ya se '
                                                                 'presentó. Por defecto false.'},
        },
        nivel='sensible', categoria='contabilidad', grupos=GERENCIA_CONTABLE,
        ejemplos=['cierra septiembre → mes=09/2026'],
    )
    def _h_cerrar_mes(self, mes=None, bloquear_itbms=False):
        inicio = self._b_mes(mes)
        Cierre = self.env['dcasa.cierre.mes']
        cierre = Cierre.search([('company_id', '=', self.env.company.id), ('mes', '=', inicio)], limit=1)
        if cierre.estado == 'cerrado':
            raise BrianError(f'{cierre.name} ya está cerrado.')
        cierre = cierre or Cierre.create({'mes': inicio})
        cierre.bloquear_itbms = bool(bloquear_itbms)
        cierre.action_revisar()
        faltan = cierre.paso_ids.filtered(lambda p: p.bloquea and p.estado == 'pendiente')
        if faltan:
            raise BrianError(f'No puedo cerrar {cierre.name} todavía. Falta: '
                             + '; '.join(f'{p.name} ({p.detalle})' for p in faltan) + '.')
        cierre.action_cerrar()
        return {'mensaje': f'{cierre.name} cerrado: nadie puede publicar ni cambiar asientos hasta el '
                           f'{c.fecha(cierre.fecha_fin)}' + (' (ITBMS incluido)' if cierre.bloquear_itbms else '')
                           + '. Para reabrirlo: Facturación › Cierre de mes, con el motivo.',
                'avisos': [f'{p.name}: {p.detalle}' for p in cierre.paso_ids if p.estado == 'aviso'],
                'abrir': {'modelo': 'dcasa.cierre.mes', 'res_id': cierre.id, 'titulo': cierre.name}}

