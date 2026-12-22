"""Factura electrónica (DGI) para Brian y el MCP («Todo lleva MCP», pedido del dueño, 2026-12-22).

* ``estado_factura_electronica`` (lectura): cómo van los envíos al PAC y qué pide atención.
* ``ver_factura_electronica`` (lectura): cómo está configurada y qué le falta para emitir.
* ``cambiar_factura_electronica`` (SENSIBLE: la confirma una persona): encenderla o apagarla, pruebas o producción,
  persona natural o jurídica, el punto de facturación de Odoo y las líneas sin impuesto como exentas.
* ``poner_ubicacion_dgi`` y ``poner_forma_de_pago_dgi`` (construcción): los datos fiscales del emisor y de cada diario.
* ``poner_datos_fiscales_cliente`` y ``poner_codigo_cpbs`` (construcción): cómo va cada cliente (contribuyente,
  consumidor final, gobierno o extranjero) y el CPBS de un producto, para los escenarios que pide el PAC.
* ``enviar_a_la_dgi_ahora`` (construcción): el botón «Enviar a la DGI ahora» de una factura.
* ``anular_factura_electronica`` (SENSIBLE): anular ante la DGI una factura autorizada (la operación no ocurrió).

Las credenciales del PAC nunca pasan por aquí: viven en los secretos del Worker; solo se dice si están o no.
Si ``dcasa_fe_pa`` no está instalado, cada herramienta lo dice.
"""
import os

from odoo import api, models

from . import herramientas_comun as c
from .registro import BrianError, herramienta

FACTURACION = ('account.group_account_invoice',)
AJUSTES_FISCALES = (('account.group_account_manager', 'base.group_system'),)
MODELO = 'dcasa.fe.documento'
NO_INSTALADA = 'La factura electrónica (módulo dcasa_fe_pa) no está instalada.'
AMBIENTES = {'pruebas': '2', 'produccion': '1'}
TIPOS = {'natural': '1', 'juridica': '2'}
RECEPTORES = {'contribuyente': '01', 'consumidor_final': '02', 'gobierno': '03', 'extranjero': '04'}
# Los secretos que lee el adaptador de Factura Fácil (addons/dcasa_fe_pa/models/pac_facturafacil.py).
SECRETOS_FACTURAFACIL = ('FACTURAFACIL_COMPANY', 'FACTURAFACIL_API_KEY')


class BrianHerramientasFe(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_fe_doc(self, doc):
        return {
            'factura': doc.move_id.name or '',
            'cliente': doc.partner_id.display_name or '',
            'numero_dgi': f'{doc.punto}-{doc.numero}',
            'estado': dict(doc._fields['estado'].selection).get(doc.estado, doc.estado),
            'error': (doc.error or '')[:300],
            'en_contingencia_desde': c.fecha(doc.contingencia_inicio) if doc.contingencia_inicio else '',
        }

    @herramienta(
        nombre='estado_factura_electronica',
        descripcion='Cómo va la factura electrónica de la DGI: cuántos documentos hay por estado (autorizados, '
                    'por enviar, rechazados, en contingencia) y cuáles piden atención. Solo consulta.',
        parametros={'dias': {'type': 'integer', 'description': 'Cuántos días hacia atrás. Por defecto 30.'}},
        nivel='lectura', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['¿hay facturas rechazadas por la DGI? → estado_factura_electronica',
                  '¿cómo van los envíos al PAC? → estado_factura_electronica'],
    )
    def _h_estado_factura_electronica(self, dias=30):
        if MODELO not in self.env:
            return {'activa': False, 'mensaje': 'La factura electrónica (módulo dcasa_fe_pa) no está instalada.'}
        company = self.env.company
        resumen = self.env[MODELO]._resumen(dias=max(1, min(int(dias or 30), 366)))
        return {
            'activa': bool(company.l10n_pa_fe_activo and company.l10n_pa_fe_adaptador),
            'modo_contingencia': bool(company.l10n_pa_fe_contingencia),
            'por_estado': resumen['conteo'],
            'piden_atencion': [self._b_fe_doc(doc) for doc in resumen['atencion'][:c.MAX_FILAS]],
        }

    # ------------------------------------------------------------------
    # Configuración (ver y cambiar)
    # ------------------------------------------------------------------

    @api.model
    def _b_fe_exigir_instalada(self):
        if MODELO not in self.env:
            raise BrianError(NO_INSTALADA)

    @api.model
    def _b_fe_diarios_venta(self, company):
        return self.env['account.journal'].sudo().search([('type', '=', 'sale'), ('company_id', '=', company.id)])

    @api.model
    def _b_fe_faltantes(self, company):
        """Lo que le falta al emisor para que la DGI acepte sus documentos (lo mismo que mira cada factura)."""
        faltan = []
        if not company.vat:
            faltan.append('el RUC de la empresa (Ajustes › Empresas)')
        if not company.l10n_pa_dv:
            faltan.append('el DV del RUC de la empresa')
        if not company.street:
            faltan.append('la dirección de la empresa (poner_ubicacion_dgi)')
        if not company.partner_id._l10n_pa_fe_ubicacion():
            faltan.append('la ubicación DGI completa: código, corregimiento, distrito y provincia '
                          '(poner_ubicacion_dgi)')
        if any(not d.l10n_pa_fe_punto for d in self._b_fe_diarios_venta(company)):
            faltan.append('el punto de facturación del diario de ventas (cambiar_factura_electronica)')
        if not company.l10n_pa_fe_adaptador:
            faltan.append('el proveedor (PAC): al encenderla queda Factura Fácil')
        if company.l10n_pa_fe_adaptador == 'facturafacil' and not all(os.environ.get(n) for n in SECRETOS_FACTURAFACIL):
            faltan.append('las credenciales de Factura Fácil en los secretos del Worker (FACTURAFACIL_COMPANY y '
                          'FACTURAFACIL_API_KEY; las pega el dueño en Cloudflare, nunca en el chat)')
        return faltan

    @api.model
    def _b_fe_configuracion(self):
        company = self.env.company.sudo()
        etiqueta = dict(company._fields['l10n_pa_fe_adaptador'].selection)
        impuestos = self.env['account.tax'].sudo().search(
            [('type_tax_use', '=', 'sale'), ('company_id', '=', company.id)])
        cobros = self.env['account.journal'].sudo().search(
            [('type', 'in', ('bank', 'cash')), ('company_id', '=', company.id)])
        formas = dict(company._fields['l10n_pa_fe_forma_pago'].selection)
        return {
            'encendida': bool(company.l10n_pa_fe_activo),
            'operando': company._l10n_pa_fe_operando(),
            'pac': etiqueta.get(company.l10n_pa_fe_adaptador, '') if company.l10n_pa_fe_adaptador else '',
            'ambiente': 'pruebas' if company.l10n_pa_fe_ambiente == '2' else 'produccion',
            'credenciales_factura_facil': all(os.environ.get(n) for n in SECRETOS_FACTURAFACIL),
            'tipo_contribuyente': 'natural' if company.l10n_pa_fe_tipo_ruc == '1' else 'juridica',
            'lineas_sin_impuesto_exentas': bool(company.l10n_pa_fe_sin_impuesto_exento),
            'emisor': {
                'nombre': company.name, 'tiene_ruc': bool(company.vat), 'tiene_dv': bool(company.l10n_pa_dv),
                'direccion': company.street or '', 'sucursal': company.l10n_pa_fe_sucursal or '',
                'ubicacion_dgi': {
                    'codigo': company.l10n_pa_cod_ubicacion or '', 'corregimiento': company.l10n_pa_corregimiento or '',
                    'distrito': company.l10n_pa_distrito or '', 'provincia': company.l10n_pa_provincia or '',
                },
            },
            'diarios_de_venta': [{'diario': d.name, 'punto_de_facturacion': d.l10n_pa_fe_punto or ''}
                                 for d in self._b_fe_diarios_venta(company)],
            'formas_de_pago': [{'diario': d.name, 'forma_dgi': formas.get(d.l10n_pa_fe_forma_pago, '')
                                if d.l10n_pa_fe_forma_pago else ''} for d in cobros],
            'forma_de_pago_por_defecto': formas.get(company.l10n_pa_fe_forma_pago, ''),
            'impuestos_de_venta': [{'impuesto': t.name, 'codigo_dgi': t._l10n_pa_fe_codigo_itbms() or ''}
                                   for t in impuestos],
            # Servidor de producción con el ambiente de pruebas: solo van las facturas de clientes «ZZ…».
            'solo_clientes_de_prueba': company._l10n_pa_fe_solo_clientes_prueba(),
            'pendientes_de_otro_ambiente': self.env[MODELO].sudo().search_count([
                ('company_id', '=', company.id), ('ambiente', '!=', False),
                ('ambiente', '!=', company.l10n_pa_fe_ambiente),
                ('estado', 'in', ('por_enviar', 'enviado', 'contingencia', 'rechazado'))]),
            'falta': self._b_fe_faltantes(company),
        }

    @herramienta(
        nombre='ver_factura_electronica',
        descripcion='Cómo está configurada la factura electrónica de la DGI: encendida o no, pruebas o producción, '
                    'el PAC, si están sus credenciales, los datos fiscales del emisor y lo que falta para emitir.',
        nivel='lectura', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['¿la factura electrónica está lista? → ver_factura_electronica',
                  '¿qué falta para facturar con Factura Fácil? → ver_factura_electronica'],
    )
    def _h_ver_factura_electronica(self):
        if MODELO not in self.env:
            return {'instalada': False, 'mensaje': NO_INSTALADA}
        return {'instalada': True, **self._b_fe_configuracion()}

    @herramienta(
        nombre='cambiar_factura_electronica',
        descripcion='Enciende o apaga la factura electrónica (encendida, TODA factura de venta va a la DGI), elige '
                    'pruebas o producción, persona natural o jurídica, el punto de facturación de Odoo y las líneas '
                    'sin impuesto como exentas. Lo confirma una persona.',
        parametros={
            'encendida': {'type': 'boolean', 'description': 'true la enciende (con Factura Fácil); false la apaga.'},
            'ambiente': {'type': 'string', 'enum': list(AMBIENTES),
                         'description': '«pruebas» o «produccion» (con las credenciales de ese ambiente).'},
            'tipo_contribuyente': {'type': 'string', 'enum': list(TIPOS),
                                   'description': 'El emisor: persona «natural» o «juridica».'},
            'punto_de_facturacion': {'type': 'string',
                                     'description': '3 dígitos (001 a 999) del punto que usa Odoo, distinto del de la '
                                                    'app de Factura Fácil.'},
            'lineas_sin_impuesto_exentas': {'type': 'boolean',
                                            'description': 'true: una línea sin impuesto va como ITBMS 0 % exento '
                                                           '(lo decide la contadora).'},
        },
        nivel='sensible', categoria='contabilidad', grupos=AJUSTES_FISCALES,
        ejemplos=['enciende la factura electrónica en pruebas → encendida=true, ambiente=pruebas',
                  'apaga la factura electrónica → encendida=false',
                  'el punto de facturación de Odoo es 002 → punto_de_facturacion=002'],
    )
    def _h_cambiar_factura_electronica(self, encendida=None, ambiente=None, tipo_contribuyente=None,
                                       punto_de_facturacion=None, lineas_sin_impuesto_exentas=None):
        self._b_fe_exigir_instalada()
        company = self.env.company.sudo()
        valores = {}
        if ambiente is not None:
            if ambiente not in AMBIENTES:
                raise BrianError('«ambiente» es «pruebas» o «produccion».')
            valores['l10n_pa_fe_ambiente'] = AMBIENTES[ambiente]
        if tipo_contribuyente is not None:
            if tipo_contribuyente not in TIPOS:
                raise BrianError('«tipo_contribuyente» es «natural» o «juridica».')
            valores['l10n_pa_fe_tipo_ruc'] = TIPOS[tipo_contribuyente]
        if lineas_sin_impuesto_exentas is not None:
            valores['l10n_pa_fe_sin_impuesto_exento'] = bool(lineas_sin_impuesto_exentas)
        if encendida is not None:
            valores['l10n_pa_fe_activo'] = bool(encendida)
            if encendida and not company.l10n_pa_fe_adaptador:
                valores['l10n_pa_fe_adaptador'] = 'facturafacil'
        punto = str(punto_de_facturacion).strip() if punto_de_facturacion is not None else None
        if punto is not None and (len(punto) != 3 or not punto.isdigit() or punto == '000'):
            raise BrianError('El punto de facturación son 3 dígitos entre 001 y 999 (p. ej. 002).')
        if not valores and punto is None:
            raise BrianError('Dime qué cambiar: encendida, ambiente, tipo_contribuyente, punto_de_facturacion o '
                             'lineas_sin_impuesto_exentas.')
        if punto is not None:
            self._b_fe_diarios_venta(company).write({'l10n_pa_fe_punto': punto})
        if valores:
            company.write(valores)
        return {'cambiado': True, **self._b_fe_configuracion()}

    @herramienta(
        nombre='poner_ubicacion_dgi',
        descripcion='Pone la dirección y la ubicación DGI del emisor (código de ubicación, corregimiento, distrito y '
                    'provincia), como salen en el RUC. Solo lo que se mande; no inventes datos.',
        parametros={
            'direccion': {'type': 'string', 'description': 'Dirección del negocio, como en el RUC.'},
            'codigo': {'type': 'string', 'description': 'Código de ubicación DGI, p. ej. «8-8-8».'},
            'corregimiento': {'type': 'string', 'description': 'Corregimiento.'},
            'distrito': {'type': 'string', 'description': 'Distrito.'},
            'provincia': {'type': 'string', 'description': 'Provincia.'},
        },
        nivel='construccion', categoria='contabilidad', grupos=AJUSTES_FISCALES,
        ejemplos=['la ubicación DGI es 8-8-8, Barrio Colón, La Chorrera, Panamá Oeste → codigo=8-8-8, '
                  'corregimiento=Barrio Colón, distrito=La Chorrera, provincia=Panamá Oeste'],
    )
    def _h_poner_ubicacion_dgi(self, direccion=None, codigo=None, corregimiento=None, distrito=None, provincia=None):
        self._b_fe_exigir_instalada()
        company = self.env.company.sudo()
        campos = {'direccion': ('street', direccion), 'codigo': ('l10n_pa_cod_ubicacion', codigo),
                  'corregimiento': ('l10n_pa_corregimiento', corregimiento),
                  'distrito': ('l10n_pa_distrito', distrito), 'provincia': ('l10n_pa_provincia', provincia)}
        valores = {}
        for clave, (campo, crudo) in campos.items():
            if crudo is None:
                continue
            limpio = ' '.join(str(crudo).split())
            if not limpio:
                raise BrianError(f'«{clave}» vino vacío: manda el dato o no lo mandes.')
            valores[campo] = limpio
        if not valores:
            raise BrianError('Dime qué poner: direccion, codigo, corregimiento, distrito o provincia.')
        # La dirección y la ubicación viven en el contacto de la empresa (lo que imprime la factura).
        company.partner_id.write(valores)
        return {'cambiado': True, **self._b_fe_configuracion()}

    @herramienta(
        nombre='poner_forma_de_pago_dgi',
        descripcion='Con qué código de la DGI se informa lo cobrado por un diario de cobro (Yappy, tarjeta, '
                    'efectivo…). El código lo confirma la contadora.',
        parametros={
            'diario': {'type': 'string', 'description': 'El diario de cobro, p. ej. «Yappy» o «Tarjeta».'},
            'forma_de_pago': {'type': 'string',
                              'description': 'Código DGI de dos dígitos (p. ej. «02» efectivo, «03» tarjeta de '
                                             'crédito, «04» tarjeta de débito, «08» transferencia, «99» otro).'},
        },
        requeridos=['diario', 'forma_de_pago'],
        nivel='construccion', categoria='contabilidad', grupos=AJUSTES_FISCALES,
        ejemplos=['Yappy se informa como transferencia → diario=Yappy, forma_de_pago=08'],
    )
    def _h_poner_forma_de_pago_dgi(self, diario, forma_de_pago):
        self._b_fe_exigir_instalada()
        diario = self._b_diario_pago(diario).sudo()
        formas = dict(self.env['account.journal']._fields['l10n_pa_fe_forma_pago'].selection)
        codigo = str(forma_de_pago or '').strip()
        if codigo not in formas:
            raise BrianError('Códigos de la DGI: ' + '; '.join(f'{k} {v}' for k, v in formas.items()) + '.')
        diario.write({'l10n_pa_fe_forma_pago': codigo})
        return {'cambiado': True, 'diario': diario.name, 'forma_dgi': formas[codigo]}

    @herramienta(
        nombre='poner_datos_fiscales_cliente',
        descripcion='Pone cómo va un cliente en la factura electrónica: contribuyente, consumidor final, gobierno o '
                    'extranjero; persona natural o jurídica; su ubicación DGI y su país. El RUC y el DV van con '
                    'actualizar_cliente.',
        parametros={
            'cliente': {'type': 'string', 'description': 'Nombre, celular o RUC del cliente.'},
            'tipo_receptor': {'type': 'string', 'enum': list(RECEPTORES),
                              'description': '«contribuyente», «consumidor_final», «gobierno» o «extranjero».'},
            'tipo_contribuyente': {'type': 'string', 'enum': list(TIPOS),
                                   'description': 'Persona «natural» o «juridica».'},
            'ubicacion_dgi': {'type': 'string',
                              'description': '«código, corregimiento, distrito, provincia», p. ej. «8-8-8, Barrio '
                                             'Colón, La Chorrera, Panamá Oeste».'},
            'pais': {'type': 'string', 'description': 'Código de 2 letras del país (PA, CO, US…).'},
        },
        requeridos=['cliente'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['el cliente ZZ Prueba es del gobierno → tipo_receptor=gobierno',
                  'ZZ Turista es de Colombia → tipo_receptor=extranjero, pais=CO'],
    )
    def _h_poner_datos_fiscales_cliente(self, cliente, tipo_receptor=None, tipo_contribuyente=None,
                                        ubicacion_dgi=None, pais=None):
        self._b_fe_exigir_instalada()
        ficha = self._b_contacto(cliente).commercial_partner_id
        valores = {}
        if tipo_receptor is not None:
            if tipo_receptor not in RECEPTORES:
                raise BrianError('«tipo_receptor» es contribuyente, consumidor_final, gobierno o extranjero.')
            valores['l10n_pa_tipo_receptor'] = RECEPTORES[tipo_receptor]
        if tipo_contribuyente is not None:
            if tipo_contribuyente not in TIPOS:
                raise BrianError('«tipo_contribuyente» es «natural» o «juridica».')
            valores['l10n_pa_tipo_ruc'] = TIPOS[tipo_contribuyente]
        if ubicacion_dgi is not None:
            partes = [' '.join(p.split()) for p in str(ubicacion_dgi).split(',')]
            if len(partes) != 4 or not all(partes):
                raise BrianError('La ubicación DGI son 4 datos separados por coma: código, corregimiento, distrito, '
                                 'provincia.')
            valores.update(dict(zip(('l10n_pa_cod_ubicacion', 'l10n_pa_corregimiento', 'l10n_pa_distrito',
                                     'l10n_pa_provincia'), partes, strict=True)))
        if pais is not None:
            codigo = str(pais).strip().upper()
            pais_rec = self.env['res.country'].search([('code', '=', codigo)], limit=1)
            if not pais_rec:
                raise BrianError(f'No conozco el país «{pais}»: usa el código de 2 letras (PA, CO, US…).')
            valores['country_id'] = pais_rec.id
        if not valores:
            raise BrianError('Dime qué poner: tipo_receptor, tipo_contribuyente, ubicacion_dgi o pais.')
        ficha.write(valores)
        nombres = dict(ficha._fields['l10n_pa_tipo_receptor'].selection)
        return {'cambiado': True, 'cliente': ficha.display_name,
                'va_como': nombres.get(ficha._l10n_pa_fe_tipo_receptor(), ''),
                'tiene_ruc_y_dv': bool(ficha.vat and ficha.l10n_pa_dv),
                'ubicacion_dgi': bool(ficha._l10n_pa_fe_ubicacion()), 'pais': ficha.country_id.code or ''}

    @herramienta(
        nombre='poner_codigo_cpbs',
        descripcion='Pone el código CPBS (Codificación Panameña de Bienes y Servicios, 4 dígitos) de un producto: '
                    'la factura electrónica lo exige al facturarle al Gobierno.',
        parametros={
            'producto': {'type': 'string', 'description': 'Nombre o código del producto.'},
            'codigo': {'type': 'string', 'description': 'Código CPBS de 4 dígitos.'},
        },
        requeridos=['producto', 'codigo'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['el CPBS de los pañales es 5312 → producto=pañales, codigo=5312'],
    )
    def _h_poner_codigo_cpbs(self, producto, codigo):
        self._b_fe_exigir_instalada()
        producto = self._b_producto(producto)
        codigo = str(codigo or '').strip()
        if len(codigo) != 4 or not codigo.isdigit():
            raise BrianError('El código CPBS son 4 dígitos.')
        producto.product_tmpl_id.write({'l10n_pa_cpbs': codigo})
        return {'cambiado': True, 'producto': producto.display_name, 'cpbs': codigo}

    # ------------------------------------------------------------------
    # Una factura: enviar ahora y anular
    # ------------------------------------------------------------------

    @api.model
    def _b_fe_detalle(self, doc):
        return {
            **self._b_fe_doc(doc),
            'ambiente': 'pruebas' if doc.ambiente == '2' else ('produccion' if doc.ambiente == '1' else ''),
            'cufe': doc.cufe or '', 'protocolo': doc.protocolo or '', 'tiene_qr': bool(doc.qr),
            'cafe_del_pac': doc.cafe_url or '',
            'autorizado_el': c.fecha(doc.fecha_autorizacion) if doc.fecha_autorizacion else '',
            'anulado_el': c.fecha(doc.fecha_anulacion) if doc.fecha_anulacion else '',
        }

    @api.model
    def _b_fe_documento(self, factura):
        move = self._b_factura(factura, dominio=[('move_type', 'in', ('out_invoice', 'out_refund'))])
        doc = move.l10n_pa_fe_documento_ids[:1]
        if not doc:
            if move.state != 'posted':
                raise BrianError(f'La factura {move.name or move.id} no está publicada: se publica primero.')
            raise BrianError(f'La factura {move.name} no tiene documento electrónico: se publicó con la factura '
                             'electrónica apagada (ver_factura_electronica).')
        return doc

    @herramienta(
        nombre='enviar_a_la_dgi_ahora',
        descripcion='Manda ya a la DGI (por el PAC) la factura electrónica de una factura publicada, sin esperar a la '
                    'cola, o consulta su estado; un rechazado ya corregido se regenera. Devuelve el estado, el CUFE y '
                    'el motivo si la rechazan.',
        parametros={'factura': {'type': 'string', 'description': 'Número de la factura («INV/2026/00012»).'}},
        requeridos=['factura'],
        nivel='construccion', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['manda a la DGI la INV/2026/00012 → enviar_a_la_dgi_ahora factura=INV/2026/00012'],
    )
    def _h_enviar_a_la_dgi_ahora(self, factura):
        self._b_fe_exigir_instalada()
        doc = self._b_fe_documento(factura)
        if doc.estado in ('rechazado', 'borrador'):
            problemas = doc.move_id._l10n_pa_fe_problemas()
            if problemas:
                return {'enviado': False, 'motivo': 'Falta corregir antes de reenviar.', 'falta': problemas,
                        **self._b_fe_detalle(doc)}
            # Regenerar puede tomar el número DGI: la llamada al PAC NO va en esta misma transacción
            # (``dcasa.fe.documento._procesar``). La cola lo manda en segundos, en cuanto esto se confirme.
            doc.action_reintentar()
            return {'enviado': False, 'regenerado': True,
                    'motivo': 'Regenerado con los datos corregidos: la cola lo manda a la DGI en unos segundos. '
                              'Vuelve a consultar con esta misma herramienta.', **self._b_fe_detalle(doc)}
        if doc.estado in ('por_enviar', 'enviado', 'contingencia'):
            doc.action_procesar()
        return {'enviado': doc.estado not in ('por_enviar', 'contingencia'), **self._b_fe_detalle(doc)}

    @herramienta(
        nombre='anular_factura_electronica',
        descripcion='Anula ante la DGI la factura electrónica AUTORIZADA de una factura cuya venta no ocurrió (si la '
                    'venta ocurrió, va una nota de crédito). Lo confirma una persona.',
        parametros={
            'factura': {'type': 'string', 'description': 'Número de la factura («INV/2026/00012»).'},
            'motivo': {'type': 'string', 'description': 'Por qué se anula, de 15 a 500 letras.'},
        },
        requeridos=['factura', 'motivo'],
        nivel='sensible', categoria='contabilidad', grupos=FACTURACION,
        ejemplos=['anula la factura electrónica de la INV/2026/00012 porque fue una prueba → '
                  'motivo=Prueba de integración con el PAC'],
    )
    def _h_anular_factura_electronica(self, factura, motivo):
        self._b_fe_exigir_instalada()
        doc = self._b_fe_documento(factura)
        if doc.estado != 'autorizado':
            estado = self._b_fe_doc(doc)['estado']
            raise BrianError(f'Solo se anula una factura electrónica autorizada; esta está «{estado}».')
        asistente = self.env['dcasa.fe.anular.wizard'].create({'documento_id': doc.id, 'motivo': motivo or ''})
        try:
            asistente.action_confirmar()
        except Exception as error:  # el asistente explica en español (motivo corto, sin permiso, el PAC dijo que no)
            raise BrianError(error.args[0] if getattr(error, 'args', None) else str(error)) from None
        return {'anulada': doc.estado == 'anulado', **self._b_fe_detalle(doc)}
