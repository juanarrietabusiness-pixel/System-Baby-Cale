"""La factura de Odoo frente a la factura electrónica de la DGI.

* Con la FE apagada (o sin PAC) nada de esto corre: ``_l10n_pa_fe_aplica`` es False.
* Encendida: al publicar nace su ``dcasa.fe.documento`` en la cola. Si faltan datos fiscales, la factura se publica
  igual (un cobro nunca se frena por la DGI) y el documento nace «Rechazado» con la lista de lo que falta y una nota en
  la factura; con «Exigir los datos fiscales antes de publicar» (``l10n_pa_fe_exigir_datos``) no se publica.
* Una factura con documento enviado, autorizado o en contingencia no vuelve a borrador ni
  se cancela en Odoo: se anula ante la DGI o se corrige con nota de crédito.
"""
import base64
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from markupsafe import Markup

from odoo import fields, models
from odoo.addons.dcasa_invoice.models import formato
from odoo.exceptions import UserError

from . import catalogos as C

TIPOS_FE = ('out_invoice', 'out_refund')
# Panamá no tiene horario de verano: UTC-5 todo el año.
OFFSET_PANAMA = timedelta(hours=-5)
TOLERANCIA = 0.005
# Documentos que existen ante la DGI (o van camino de existir): la factura ya no se toca.
VIVOS = ('por_enviar', 'enviado', 'autorizado', 'contingencia')
# Cuánto espera el comprobante a la clienta la autorización de la DGI antes de salir sin el bloque fiscal.
PARAM_ESPERA_COMPROBANTE = 'dcasa_fe_pa.minutos_espera_comprobante'
ESPERA_COMPROBANTE = 30
# Probar en PRODUCCIÓN con las credenciales de PRUEBAS de Factura Fácil (decisión del dueño, 2026-12-22): ahí solo van
# a la DGI de pruebas las facturas de clientes de prueba (nombre que empieza así). Las ventas de verdad siguen como si
# la FE estuviera apagada, para que ninguna clienta reciba un comprobante con un CUFE de pruebas.
PREFIJO_CLIENTE_PRUEBA = 'ZZ'


def fecha_dgi(momento):
    """datetime UTC (naive, como lo guarda Odoo) → '2026-10-02T09:15:00-05:00'."""
    return (momento + OFFSET_PANAMA).strftime('%Y-%m-%dT%H:%M:%S-05:00')


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _l10n_pa_fe_es_rebaja(self):
        """Línea de producto con importe negativo (premio de Socios, promoción del envío): en la FE va como descuento
        de las líneas vendidas, nunca como ítem."""
        self.ensure_one()
        return self.display_type == 'product' and self.currency_id.compare_amounts(self.price_subtotal, 0) < 0

    def _l10n_pa_fe_tasa(self):
        """Código DGI del ITBMS de la línea: el de su único impuesto. Una línea SIN impuesto (Baby Caleb no cobra
        ITBMS: ``DCASA_COBRA_ITBMS=0``) va como «00» (exento) solo si la empresa lo pidió con
        ``l10n_pa_fe_sin_impuesto_exento`` (lo decide la contadora); si no, ``None`` y el documento queda rechazado."""
        self.ensure_one()
        if len(self.tax_ids) == 1:
            return self.tax_ids._l10n_pa_fe_codigo_itbms()
        if not self.tax_ids and self.move_id.company_id.l10n_pa_fe_sin_impuesto_exento:
            return C.TASA_EXENTO
        return None


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_pa_fe_documento_ids = fields.One2many('dcasa.fe.documento', 'move_id', string='Documento electrónico')
    l10n_pa_fe_estado = fields.Selection(
        related='l10n_pa_fe_documento_ids.estado', string='Estado FE (DGI)')

    # ------------------------------------------------------------------
    # Flujo de publicación
    # ------------------------------------------------------------------

    def _l10n_pa_fe_aplica(self):
        self.ensure_one()
        # Lo cargado del sistema anterior es historia: ya se declaró allá, nunca se reenvía a la DGI.
        return (self.move_type in TIPOS_FE and self.journal_id.type == 'sale' and not self.dcasa_historica
                and self.company_id._l10n_pa_fe_operando() and self._l10n_pa_fe_cliente_admitido())

    def _l10n_pa_fe_cliente_admitido(self):
        """En el servidor de producción con el ambiente de PRUEBAS, solo los clientes de prueba
        (``PREFIJO_CLIENTE_PRUEBA``). En staging, en las pruebas automáticas y en el ambiente de producción, todos."""
        company = self.company_id
        if not company._l10n_pa_fe_solo_clientes_prueba():
            return True
        nombre = (self.partner_id.commercial_partner_id.name or '').strip().upper()
        return nombre.startswith(PREFIJO_CLIENTE_PRUEBA)

    def _post(self, soft=True):
        aplicables = self.filtered(lambda m: m._l10n_pa_fe_aplica())
        for move in aplicables.filtered(lambda m: m.company_id.l10n_pa_fe_exigir_datos):
            problemas = move._l10n_pa_fe_problemas()
            if problemas:
                raise UserError(self.env._(
                    'La factura %(factura)s no se puede emitir como factura electrónica. Falta corregir:\n- %(lista)s',
                    factura=move.name or move.partner_id.display_name, lista='\n- '.join(problemas)))
        # Sin «exigir», la factura se publica igual: el documento nace rechazado con lo que falta (``_crear_para``).
        publicados = super()._post(soft=soft)
        for move in publicados & aplicables:
            self.env['dcasa.fe.documento'].sudo()._crear_para(move)
        return publicados

    def _dcasa_fe_retenido(self):
        """El comprobante (WhatsApp y correo) espera a que la DGI autorice la factura, para que llegue con su CUFE y su
        QR. Solo con la FE operando, mientras el documento va camino de autorizarse (por enviar, enviado o en
        contingencia) y por un rato (``PARAM_ESPERA_COMPROBANTE``, 30 minutos por defecto, desde que se publicó): si el
        PAC no contesta, el comprobante sale igual, sin el bloque fiscal (el pago nunca se queda sin su comprobante).
        Rechazada (necesita que alguien la corrija), autorizada o anulada, no espera."""
        if not self._l10n_pa_fe_aplica():
            return super()._dcasa_fe_retenido()
        doc = self.sudo().l10n_pa_fe_documento_ids[:1]
        if not doc or doc.estado not in ('por_enviar', 'enviado', 'contingencia'):
            return False
        try:
            minutos = int(self.env['ir.config_parameter'].sudo().get_param(PARAM_ESPERA_COMPROBANTE)
                          or ESPERA_COMPROBANTE)
        except ValueError:
            minutos = ESPERA_COMPROBANTE
        return doc.create_date > fields.Datetime.now() - timedelta(minutes=max(minutos, 0))

    def _l10n_pa_fe_bloquea_cambios(self, estados):
        bloqueados = self.l10n_pa_fe_documento_ids.filtered(lambda d: d.estado in estados)
        if bloqueados:
            raise UserError(self.env._(
                '%s ya tiene documento electrónico ante la DGI: no vuelve a borrador ni se cancela. '
                'Corrígela con una nota de crédito o anúlala desde su documento electrónico.',
                ', '.join(bloqueados.move_id.mapped('name'))))

    def button_draft(self):
        # button_cancel de Odoo pasa por button_draft: ahí una FE anulada sí deja seguir.
        cancelando = self.env.context.get('l10n_pa_fe_cancelando')
        self.sudo()._l10n_pa_fe_bloquea_cambios(VIVOS if cancelando else VIVOS + ('anulado',))
        return super().button_draft()

    def button_cancel(self):
        # Anulada ante la DGI (la venta no ocurrió): ya se puede cancelar en Odoo.
        self.sudo()._l10n_pa_fe_bloquea_cambios(VIVOS)
        return super(AccountMove, self.with_context(l10n_pa_fe_cancelando=True)).button_cancel()

    # ------------------------------------------------------------------
    # Validaciones previas (en español, todas de una vez)
    # ------------------------------------------------------------------

    def _l10n_pa_fe_lineas(self):
        return self.invoice_line_ids.filtered(lambda line: line.display_type == 'product')

    def _l10n_pa_fe_problemas(self):
        """Lista de lo que falta para emitir; vacía si se puede."""
        self.ensure_one()
        return (self._l10n_pa_fe_problemas_emisor() + self._l10n_pa_fe_problemas_receptor()
                + self._l10n_pa_fe_problemas_lineas() + self._l10n_pa_fe_problemas_nota())

    def _l10n_pa_fe_problemas_nota(self):
        """Una nota de crédito de una factura cuya FE todavía no está autorizada (va camino: por enviar, enviada o en
        contingencia) espera: si saliera ya, iría como nota «genérica» sin referencia y la original se autorizaría
        después sin corregir. Nace rechazada con el motivo y se regenera cuando la original esté autorizada."""
        if self.move_type != 'out_refund' or not self.reversed_entry_id:
            return []
        pendientes = self.reversed_entry_id.sudo().l10n_pa_fe_documento_ids.filtered(
            lambda d: d.estado in ('por_enviar', 'enviado', 'contingencia'))
        if not pendientes:
            return []
        return [self.env._('La factura %s todavía no está autorizada por la DGI: la nota de crédito sale cuando lo '
                           'esté (usa «Enviar a la DGI ahora» en la original y luego regenera esta).',
                           self.reversed_entry_id.name)]

    def _l10n_pa_fe_problemas_emisor(self):
        company, problemas = self.company_id, []
        _ = self.env._
        if not company.vat:
            problemas.append(_('La empresa no tiene RUC.'))
        if not company.l10n_pa_dv:
            problemas.append(_('La empresa no tiene DV.'))
        if not company.street:
            problemas.append(_('La empresa no tiene dirección.'))
        if not company.partner_id._l10n_pa_fe_ubicacion():
            problemas.append(_('La empresa no tiene completa su ubicación DGI (código, corregimiento, distrito '
                               'y provincia).'))
        if not self.journal_id.l10n_pa_fe_punto:
            problemas.append(_('El diario %s no tiene punto de facturación.', self.journal_id.name))
        if self.currency_id.name != 'USD':
            problemas.append(_('La factura electrónica se emite en dólares (USD), no en %s.', self.currency_id.name))
        if self.currency_id.compare_amounts(self.amount_total, 0) <= 0:
            problemas.append(_('El total tiene que ser mayor que cero.'))
        return problemas

    def _l10n_pa_fe_problemas_receptor(self):
        _ = self.env._
        cliente = self.partner_id.commercial_partner_id
        tipo = self.partner_id._l10n_pa_fe_tipo_receptor()
        problemas = []
        if tipo in (C.RECEPTOR_CONTRIBUYENTE, C.RECEPTOR_GOBIERNO):
            if not cliente.vat:
                problemas.append(_('El cliente %s no tiene RUC.', cliente.display_name))
            if not cliente.l10n_pa_dv:
                problemas.append(_('El cliente %s no tiene DV del RUC.', cliente.display_name))
            if not cliente.street:
                problemas.append(_('El cliente %s no tiene dirección.', cliente.display_name))
            if not cliente._l10n_pa_fe_ubicacion():
                problemas.append(_('El cliente %s no tiene completa su ubicación DGI (código, corregimiento, '
                                   'distrito y provincia).', cliente.display_name))
        elif tipo == C.RECEPTOR_EXTRANJERO:
            if not cliente.vat:
                problemas.append(_('El cliente extranjero %s no tiene pasaporte o número tributario (campo RUC).',
                                   cliente.display_name))
            if not cliente.country_id:
                problemas.append(_('El cliente extranjero %s no tiene país.', cliente.display_name))
        return problemas

    def _l10n_pa_fe_problemas_lineas(self):
        _ = self.env._
        problemas = []
        gobierno = self.partner_id._l10n_pa_fe_tipo_receptor() == C.RECEPTOR_GOBIERNO
        lineas = self._l10n_pa_fe_lineas()
        if not lineas:
            problemas.append(_('La factura no tiene líneas de producto.'))
        for linea in lineas:
            nombre = linea.product_id.display_name or linea.name or '?'
            if not linea._l10n_pa_fe_tasa():
                problemas.append(_('«%s» necesita exactamente un impuesto ITBMS (0 %%, 7 %%, 10 %% o 15 %%); '
                                   'si es exento, ponle el ITBMS 0 %% exento (o, si la tienda no cobra ITBMS y la '
                                   'contadora lo confirma, marca «Líneas sin impuesto como exentas» en Ajustes).',
                                   nombre))
            if linea.quantity < 0 and not linea._l10n_pa_fe_es_rebaja():
                problemas.append(_('«%s» tiene cantidad negativa: usa el descuento %% de la línea.', nombre))
            if gobierno and not linea.product_id.product_tmpl_id.l10n_pa_cpbs and not linea._l10n_pa_fe_es_rebaja():
                problemas.append(_('«%s» no tiene código CPBS (obligatorio al facturarle al Gobierno).', nombre))
        problemas += self._l10n_pa_fe_problemas_rebajas(lineas)
        if lineas and abs(sum(lineas.mapped('price_total')) - self.amount_total) > TOLERANCIA:
            problemas.append(_('La suma de las líneas no cuadra con el total por redondeo del ITBMS: '
                               'el redondeo de impuestos debe ser «por línea».'))
        return problemas

    def _l10n_pa_fe_problemas_rebajas(self, lineas):
        """Una rebaja (premio de Socios, promoción del envío: línea con importe negativo) va como descuento de las
        líneas vendidas con su mismo ITBMS; la DGI no admite ítems negativos. Tiene que caber en ellas."""
        _ = self.env._
        problemas = []
        rebajas = lineas.filtered(lambda line: line._l10n_pa_fe_es_rebaja())

        def codigo_de(line):
            return line._l10n_pa_fe_tasa()

        for codigo in {codigo_de(line) for line in rebajas} - {None}:
            del_codigo = rebajas.filtered(lambda line, c=codigo: codigo_de(line) == c)
            vendido = sum(line.price_subtotal for line in lineas - rebajas
                          if codigo_de(line) == codigo and line.quantity > 0)
            if self.currency_id.compare_amounts(-sum(del_codigo.mapped('price_subtotal')), vendido) > 0:
                problemas.append(_('La rebaja «%(rebaja)s» es mayor que lo vendido con su mismo ITBMS (%(tasa)s): '
                                   'la factura electrónica la pone como descuento de esas líneas.',
                                   rebaja=', '.join(line.name or '?' for line in del_codigo),
                                   tasa=dict(C.TASAS_ITBMS).get(codigo, codigo)))
        return problemas

    # ------------------------------------------------------------------
    # Datos del documento (dict neutro para generador.generar_xml)
    # ------------------------------------------------------------------

    def _l10n_pa_fe_tipo_documento(self):
        """(tipo iDoc, documento al que hace referencia o vacío)."""
        self.ensure_one()
        vacio = self.env['dcasa.fe.documento']
        if self.move_type == 'out_invoice':
            return C.DOC_FACTURA, vacio
        original = self.reversed_entry_id.l10n_pa_fe_documento_ids.filtered(lambda d: d.estado == 'autorizado')
        if original:
            return C.DOC_NC_REFERENCIA, original[:1]
        return C.DOC_NC_GENERICA, vacio

    def _l10n_pa_fe_datos(self, doc):
        self.ensure_one()
        emisor = self._l10n_pa_fe_emisor()
        receptor = self._l10n_pa_fe_receptor()
        items = self._l10n_pa_fe_items(receptor['tipo'])
        gen = {
            'iAmb': doc.ambiente, 'iTpEmis': doc.tipo_emision, 'iDoc': doc.tipo_documento,
            'dNroDF': doc.numero, 'dPtoFacDF': doc.punto, 'dSeg': doc.seguridad,
            'dFechaEm': fecha_dgi(doc.fecha_emision),
            'iNatOp': C.NATURALEZA['venta'] if doc.tipo_documento == C.DOC_FACTURA else C.NATURALEZA['devolucion'],
            'iTipoOp': '1', 'iDest': '1',
            'iFormCAFE': self.company_id.l10n_pa_fe_forma_cafe, 'iEntCAFE': self.company_id.l10n_pa_fe_entrega_cafe,
            'dEnvFE': '1', 'iProGen': '1',
            'iTipoTranVenta': '1' if doc.tipo_documento == C.DOC_FACTURA else None,
            'dInfEmFE': self.env._('Documento Odoo %s', self.name),
        }
        if doc.tipo_emision == C.EMISION_CONTINGENCIA:
            gen['dFechaCont'] = fecha_dgi(doc.contingencia_inicio)
            gen['dMotCont'] = (doc.contingencia_motivo or '')[:C.MOTIVO_MAX]
        referencias = []
        if doc.referencia_id:
            referencias.append({'emisor': emisor, 'cufe': doc.referencia_id.cufe,
                                'fecha': fecha_dgi(doc.referencia_id.fecha_emision)})
        cufe = C.cufe(doc.tipo_documento, emisor['tipo_ruc'], emisor['ruc'], emisor['dv'], emisor['sucursal'],
                      doc.fecha_emision + OFFSET_PANAMA, doc.numero, doc.punto, doc.tipo_emision, doc.ambiente,
                      doc.seguridad)
        return {'version': C.VERSION_FORMATO, 'cufe': cufe, 'gen': gen, 'emisor': emisor, 'receptor': receptor,
                'referencias': referencias, 'items': items, 'totales': self._l10n_pa_fe_totales(items)}

    def _l10n_pa_fe_emisor(self):
        company = self.company_id
        direccion = ', '.join(p for p in (company.street, company.street2, company.city) if p)
        return {
            'tipo_ruc': company.l10n_pa_fe_tipo_ruc, 'ruc': company.vat.strip(), 'dv': company.l10n_pa_dv.zfill(2),
            'nombre': company.name[:200], 'sucursal': company.l10n_pa_fe_sucursal or '0000',
            'coordenadas': company.l10n_pa_fe_coordenadas, 'direccion': direccion[:100],
            'ubicacion': company.partner_id._l10n_pa_fe_ubicacion(),
            'telefonos': [formato.telefono_fmt(company.phone)] if company.phone else [],
            'correos': [company.email] if company.email else [],
        }

    def _l10n_pa_fe_receptor(self):
        cliente = self.partner_id.commercial_partner_id
        tipo = self.partner_id._l10n_pa_fe_tipo_receptor()
        receptor = {
            'tipo': tipo, 'nombre': (cliente.name or '')[:200] or None,
            'direccion': ', '.join(p for p in (cliente.street, cliente.street2, cliente.city) if p)[:100] or None,
            'telefonos': [formato.telefono_fmt(cliente.phone)] if cliente.phone else [],
            'correos': [cliente.email] if cliente.email else [],
            'pais': (cliente.country_id.code or 'PA'),
        }
        if tipo == C.RECEPTOR_EXTRANJERO:
            receptor.update(id_extranjero=cliente.vat, pais_extranjero=cliente.country_id.name)
        elif cliente.vat and cliente.l10n_pa_dv:
            receptor.update(tipo_ruc=self.partner_id._l10n_pa_fe_tipo_ruc(), ruc=cliente.vat.strip(),
                            dv=cliente.l10n_pa_dv.zfill(2), ubicacion=cliente._l10n_pa_fe_ubicacion())
        return receptor

    def _l10n_pa_fe_items(self, tipo_receptor):
        """Los ítems del documento: las líneas vendidas (las de cantidad 0 no van) con las rebajas ya repartidas como
        descuento (``_l10n_pa_fe_repartir_rebajas``)."""
        lineas = self._l10n_pa_fe_lineas()
        rebajas = lineas.filtered(lambda line: line._l10n_pa_fe_es_rebaja())
        items = []
        for linea in lineas - rebajas:
            if not linea.quantity:
                continue
            impuesto = linea.tax_ids[:1]
            # Sin impuesto (tienda que no cobra ITBMS, ``_l10n_pa_fe_tasa``): el precio ya es el de antes de impuestos.
            unitario = impuesto.compute_all(
                linea.price_unit, currency=None, quantity=1.0, product=linea.product_id,
                partner=self.partner_id)['total_excluded'] if impuesto else linea.price_unit
            items.append({
                'linea_id': linea.id, 'producto_id': linea.product_id.id,
                'descripcion': (linea.name or linea.product_id.display_name or '')[:500],
                'codigo': (linea.product_id.default_code or '')[:20] or None,
                'cantidad': linea.quantity,
                'cpbs': linea.product_id.product_tmpl_id.l10n_pa_cpbs if tipo_receptor == C.RECEPTOR_GOBIERNO
                else None,
                'precio_unitario': unitario,
                'descuento_unitario': unitario * (linea.discount or 0.0) / 100.0,
                'precio_item': linea.price_subtotal,
                'valor_total': linea.price_total,
                'tasa': linea._l10n_pa_fe_tasa(),
                'itbms': self.currency_id.round(linea.price_total - linea.price_subtotal),
            })
        if rebajas:
            items = self._l10n_pa_fe_repartir_rebajas(items, rebajas)
        for secuencia, item in enumerate(items, start=1):
            item['secuencia'] = secuencia
        return items

    def _l10n_pa_fe_repartir_rebajas(self, items, rebajas):
        """Reparte cada rebaja como descuento de los ítems con su mismo ITBMS: primero el mismo producto (la promoción
        del envío rebaja el envío), luego los más grandes. El ITBMS de cada ítem se recalcula sobre su nueva base (2
        decimales, mitad hacia arriba, como la DGI y el PAC). Si así el ITBMS total no da el de Odoo por un centavo de
        redondeo, prueba ponerla entera en otro ítem que la aguante; si ninguno cuadra, queda el primer reparto (el
        PAC lo frena con el motivo antes de enviar)."""
        objetivo = self.currency_id.round(self.amount_tax)
        primero = None
        for orden in self._l10n_pa_fe_ordenes_de_reparto(items, rebajas):
            repartidos = [dict(item) for item in items]
            por_id = {item['linea_id']: item for item in repartidos}
            for rebaja in rebajas.sorted('price_subtotal'):
                codigo = rebaja._l10n_pa_fe_tasa()
                pendiente = Decimal(str(-rebaja.price_subtotal))
                for linea_id in orden.get(rebaja.id, []):
                    item = por_id[linea_id]
                    if item['tasa'] != codigo or pendiente <= 0:
                        continue
                    parte = min(pendiente, Decimal(str(item['precio_item'])))
                    self._l10n_pa_fe_rebajar(item, parte)
                    pendiente -= parte
            if primero is None:
                primero = repartidos
            if not self.currency_id.compare_amounts(sum(i['itbms'] for i in repartidos), objetivo):
                return repartidos
        return primero

    def _l10n_pa_fe_ordenes_de_reparto(self, items, rebajas):
        """Órdenes en que se prueban los ítems para cada rebaja: el preferido y, después, cada ítem solo."""
        preferido = {}
        for rebaja in rebajas:
            codigo = rebaja._l10n_pa_fe_tasa()
            candidatos = sorted((i for i in items if i['tasa'] == codigo),
                                key=lambda i, r=rebaja: (i['producto_id'] != r.product_id.id, -i['precio_item']))
            preferido[rebaja.id] = [i['linea_id'] for i in candidatos]
        yield preferido
        if len(rebajas) == 1:
            rebaja = rebajas
            for linea_id in preferido[rebaja.id][1:]:
                yield {rebaja.id: [linea_id] + [x for x in preferido[rebaja.id] if x != linea_id]}

    def _l10n_pa_fe_rebajar(self, item, parte):
        base = Decimal(str(item['precio_item'])) - parte
        tasa = Decimal(str(C.PORCENTAJE_POR_TASA.get(item['tasa'], 0.0))) / 100
        itbms = (base * tasa).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        item.update({
            'precio_item': float(base),
            'descuento_unitario': item['descuento_unitario'] + float(parte) / item['cantidad'],
            'itbms': float(itbms),
            'valor_total': float(base + itbms),
        })

    def _l10n_pa_fe_totales(self, items):
        total = self.amount_total
        totales = {
            'neto': self.amount_untaxed, 'itbms': self.amount_tax, 'gravado': self.amount_tax,
            'descuento': self.currency_id.round(sum(i['descuento_unitario'] * i['cantidad'] for i in items)),
            'total': total, 'recibido': total, 'vuelto': 0.0, 'nro_items': len(items),
            'total_items': sum(i['valor_total'] for i in items),
        }
        plazos = self.line_ids.filtered(lambda line: line.display_type == 'payment_term').sorted('date_maturity')
        a_plazo = self.move_type == 'out_invoice' and any(
            line.date_maturity and line.date_maturity > (self.invoice_date or fields.Date.today()) for line in plazos)
        if a_plazo:
            totales.update(tiempo_pago=C.PAGO_A_PLAZO,
                           formas_pago=[{'codigo': C.FORMA_PAGO_CREDITO, 'valor': total}],
                           plazos=[{'secuencia': n, 'fecha': fecha_dgi(fields.Datetime.to_datetime(line.date_maturity)
                                                                       - OFFSET_PANAMA),
                                    'valor': abs(line.amount_currency)} for n, line in enumerate(plazos, start=1)])
        else:
            totales.update(tiempo_pago=C.PAGO_INMEDIATO, formas_pago=self._l10n_pa_fe_formas_pago(total))
        return totales

    def _l10n_pa_fe_formas_pago(self, total):
        """Por diario de los pagos ya conciliados; lo que falte (sin pagos aún, o un abono), con la forma por defecto
        de la empresa. Si lo pagado pasa del total (no debería), todo va con la forma por defecto."""
        formas = {}
        defecto = self.company_id.l10n_pa_fe_forma_pago or '02'
        for pago in self._dcasa_pagos():
            diario = self.env['account.move'].browse(pago.get('move_id')).exists().journal_id
            codigo = diario.l10n_pa_fe_forma_pago or defecto
            clave = (codigo, diario.name if codigo == C.FORMA_PAGO_OTRO else None)
            formas[clave] = formas.get(clave, 0.0) + (pago.get('amount') or 0.0)
        pagado = sum(formas.values())
        if pagado - total > TOLERANCIA:
            formas = {}
            pagado = 0.0
        if total - pagado > TOLERANCIA:
            clave = (defecto, self.env._('Otro') if defecto == C.FORMA_PAGO_OTRO else None)
            formas[clave] = formas.get(clave, 0.0) + self.currency_id.round(total - pagado)
        return [{'codigo': codigo, 'descripcion': descripcion, 'valor': valor}
                for (codigo, descripcion), valor in formas.items() if valor > 0]

    # ------------------------------------------------------------------
    # Para la factura impresa (dcasa_invoice)
    # ------------------------------------------------------------------

    def _l10n_pa_fe_impreso(self):
        """El documento que se imprime: autorizado o, si el PAC usa el CUFE que arma Odoo, emitido en contingencia.
        Vacío si no hay: nunca se imprime un CUFE que la DGI no vaya a reconocer."""
        self.ensure_one()
        return self.sudo().l10n_pa_fe_documento_ids.filtered(
            lambda d: d.cufe and (d.estado == 'autorizado' or (d.estado == 'contingencia' and d._cufe_propio())))[:1]

    def _l10n_pa_fe_qr_src(self):
        """La imagen del QR como data URI (wkhtmltopdf no tiene que pedir nada al servidor)."""
        self.ensure_one()
        doc = self._l10n_pa_fe_impreso()
        if not doc.qr:
            return ''
        png = self.env['ir.actions.report'].barcode('QR', doc.qr, width=160, height=160)
        return Markup('data:image/png;base64,') + base64.b64encode(png).decode()

    def _l10n_pa_fe_url_consulta(self):
        self.ensure_one()
        doc = self._l10n_pa_fe_impreso()
        return f'{C.URL_CUFE.get(doc.ambiente or "1", C.URL_CUFE["1"])}{doc.cufe}' if doc else ''

    # ------------------------------------------------------------------
    # Botones
    # ------------------------------------------------------------------

    def action_l10n_pa_fe_procesar(self):
        """«Enviar a la DGI ahora»: el mismo paso que hace la cola, sin esperar al cron."""
        return self.l10n_pa_fe_documento_ids.action_procesar()
