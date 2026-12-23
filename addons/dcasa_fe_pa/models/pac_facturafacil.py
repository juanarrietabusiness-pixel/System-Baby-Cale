"""Adaptador del PAC Factura Fácil (Factura Fácil, S.A., Panamá): su API REST ``/detailed/``.

Factura Fácil no recibe el rFE en XML: recibe un JSON propio, lo firma con el certificado de la empresa (la firma
electrónica que se saca en su activación), lo manda a la DGI y contesta en la misma llamada con el CUFE, el QR, el
protocolo y el PDF oficial (CAFE). Este adaptador traduce la factura de Odoo a ese JSON (desde el mismo dict neutro que
arma el XML: ``account.move._l10n_pa_fe_datos``) y su respuesta a la forma fija de ``pac.py``.

Fuentes (consultadas el 2026-12-18): el swagger del ambiente de pruebas (https://qa-api.facturafacil.com.pa/swagger/) y
su repositorio público de ejemplos (https://github.com/Factura-Facil/ejemplos, ``detailed/CONTEXT.md`` y
``detailed/respuestas/``). Lo que no dicen esas fuentes está marcado «por confirmar con Factura Fácil» en
docs/FACTURA_ELECTRONICA.md.

Decisiones:

* **Número fiscal propio** (``fd_number`` = el número DGI de 10 dígitos que ya lleva Odoo, sin huecos). Así un
  reintento tras un corte de red no emite dos veces: Factura Fácil contesta ``duplicated`` con el original. Si ese
  original no es esta factura (otro total: el número lo usó otra caja), se rechaza con el motivo, nunca se adopta.
* **Sin el correo de la clienta** en el JSON: si lo lleva, Factura Fácil le manda su propio correo. El correo sale por
  Resend (``dcasa_correo``) con la marca de la tienda. Se enciende con el parámetro ``dcasa_fe_pa.facturafacil_correo``.
* **Los montos se calculan como los calcula la API** (en ``Decimal``, ITBMS redondeado a 2 decimales por línea, mitad
  hacia arriba). Si el total no da el mismo que la factura de Odoo, no se envía: se marca rechazado con el motivo.
* **Credenciales solo del entorno** (secretos del Worker en Cloudflare, nunca en git ni en la base):
  ``FACTURAFACIL_COMPANY``, ``FACTURAFACIL_API_KEY`` y, opcional, ``FACTURAFACIL_BRANCH``. ``FACTURAFACIL_URL``
  (opcional, no secreta) cambia la dirección; por defecto, la del ambiente de la empresa (pruebas o producción).
"""
import json
import logging
import os
import time
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import requests

from odoo import fields, models

from . import catalogos as C
from . import pac as P

_logger = logging.getLogger(__name__)

ENV_EMPRESA = 'FACTURAFACIL_COMPANY'
ENV_SUCURSAL = 'FACTURAFACIL_BRANCH'
ENV_CLAVE = 'FACTURAFACIL_API_KEY'
ENV_URL = 'FACTURAFACIL_URL'
PARAM_CORREO = 'dcasa_fe_pa.facturafacil_correo'
# El dominio «backend-qa-api» que llega en el correo de credenciales está deprecado (README de su repositorio).
URLS = {'2': 'https://qa-api.facturafacil.com.pa', '1': 'https://api.facturafacil.com.pa'}
RUTA_EMITIR = '/api/pac/reception_fe/detailed/'
RUTA_EVENTO = '/api/pac/event/issue/'
RUTA_CAFE = '/api/pac/reception_fe/{id}/download_cafe/'
RUTA_XML = '/api/pac/reception_fe/{id}/download_xml/'
TIEMPO = (10, 60)   # conectar, leer (la DGI puede tardar)
# 429/503: «otra emisión en curso en esta caja». Si pide esperar poco, se reintenta una vez aquí mismo; si no, la cola.
ESPERA_MAXIMA_EN_LINEA = 5
# Lo pesado de la respuesta (XML firmado, SOAP, imagen del QR) no se guarda en el histórico.
CLAVES_PESADAS = ('xml', 'service_response', 'qr_image_b64')

DOS = Decimal('0.01')
SEIS = Decimal('0.000001')
TASAS = {'00': Decimal('0'), '01': Decimal('0.07'), '02': Decimal('0.10'), '03': Decimal('0.15')}
DESCRIPCION_99_MIN, DESCRIPCION_99_MAX = 10, 100


def d2(valor):
    return Decimal(str(valor or 0)).quantize(DOS, rounding=ROUND_HALF_UP)


def d6(valor):
    return Decimal(str(valor or 0)).quantize(SEIS, rounding=ROUND_HALF_UP)


def texto(valor):
    """Decimal → '12.50' / '0.123456' sin ceros de más a la derecha más allá de 2 decimales."""
    valor = Decimal(valor)
    if valor == valor.quantize(DOS):
        return str(valor.quantize(DOS))
    return format(valor.normalize(), 'f')


def nombre_comparable(valor):
    """«Ana  Gómez, S.A.» y «ANA GOMEZ SA» son el mismo cliente: sin tildes, signos ni mayúsculas. (Un reintento tras
    un corte de red no se debe tomar por «otro cliente» porque el PAC guardó el nombre en mayúsculas o sin tildes.)"""
    sin_tildes = unicodedata.normalize('NFKD', str(valor or '')).encode('ascii', 'ignore').decode()
    sin_puntos = sin_tildes.replace('.', '').replace("'", '')   # «S.A.» = «SA»
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in sin_puntos).split()).casefold()


def a_utc(iso):
    """'2026-11-27T10:30:02-05:00' → datetime UTC naive (como lo guarda Odoo). None si no se entiende."""
    try:
        momento = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if momento.tzinfo is None:
        return momento
    return momento.astimezone(UTC).replace(tzinfo=None)


class ResCompanyFacturaFacil(models.Model):
    _inherit = 'res.company'

    l10n_pa_fe_adaptador = fields.Selection(selection_add=[('facturafacil', 'Factura Fácil')],
                                            ondelete={'facturafacil': 'set null'})


class DcasaFePacFacturaFacil(models.AbstractModel):
    _name = 'dcasa.fe.pac.facturafacil'
    _inherit = 'dcasa.fe.pac'
    _description = 'PAC Factura Fácil'

    def _cufe_propio(self):
        return False   # Factura Fácil arma y firma su documento: el CUFE vale solo el que devuelve al autorizar

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _ff_credenciales(self):
        return {'empresa': os.environ.get(ENV_EMPRESA, '').strip(), 'clave': os.environ.get(ENV_CLAVE, '').strip(),
                'sucursal': os.environ.get(ENV_SUCURSAL, '').strip()}

    def _ff_url(self, ambiente):
        return (os.environ.get(ENV_URL, '').strip().rstrip('/') or URLS.get(ambiente or '2', URLS['2']))

    def _ff_http(self, metodo, url, credenciales, **kwargs):
        """La única salida a internet (las pruebas la reemplazan). Las claves van en cabeceras y nunca se registran."""
        cabeceras = {'X-FF-Company': credenciales['empresa'], 'X-FF-API-Key': credenciales['clave'],
                     'Accept': 'application/json'}
        if credenciales.get('sucursal'):
            cabeceras['X-FF-Branch'] = credenciales['sucursal']
        return requests.request(metodo, url, headers=cabeceras, timeout=TIEMPO, **kwargs)

    def _ff_llamar(self, documento, metodo, ruta, **kwargs):
        """``(respuesta HTTP, None)`` o ``(None, respuesta normalizada de falla)``. 429/503 con espera corta: un
        reintento aquí mismo."""
        credenciales = self._ff_credenciales()
        if not (credenciales['empresa'] and credenciales['clave']):
            return None, {'resultado': P.ERROR_COMUNICACION, 'mensaje': self.env._(
                'Faltan las credenciales de Factura Fácil en el servidor (%(e)s y %(c)s): se pegan como secretos del '
                'Worker en Cloudflare (docs/FACTURA_ELECTRONICA.md).', e=ENV_EMPRESA, c=ENV_CLAVE)}
        url = self._ff_url(documento.ambiente or documento.company_id.l10n_pa_fe_ambiente) + ruta
        for intento in (1, 2):
            respuesta = self._ff_http(metodo, url, credenciales, **kwargs)
            if respuesta.status_code not in (429, 503):
                return respuesta, None
            espera = self._ff_espera(respuesta)
            if intento == 2 or espera > ESPERA_MAXIMA_EN_LINEA:
                return None, {'resultado': P.ERROR_COMUNICACION, 'mensaje': self.env._(
                    'Factura Fácil está ocupada con otra emisión en esta caja (HTTP %(s)s): se reintenta.',
                    s=respuesta.status_code)}
            time.sleep(espera)
        return None, {'resultado': P.ERROR_COMUNICACION, 'mensaje': 'Factura Fácil ocupada.'}

    @staticmethod
    def _ff_espera(respuesta):
        try:
            return max(0, int(respuesta.headers.get('Retry-After') or respuesta.json().get('retry_after') or 1))
        except (TypeError, ValueError, AttributeError):
            return 1

    @staticmethod
    def _ff_json(respuesta):
        try:
            datos = respuesta.json()
        except ValueError:
            return {}
        return datos if isinstance(datos, dict) else {}

    # ------------------------------------------------------------------
    # El JSON del documento
    # ------------------------------------------------------------------

    def _ff_cuerpo(self, documento):
        """``(cuerpo, total calculado, problema)``. Con problema, no se envía."""
        move = documento.move_id
        datos = move._l10n_pa_fe_datos(documento)
        items, total = self._ff_items(datos['items'])
        if abs(total - d2(move.amount_total)) > DOS / 2:
            return None, total, self.env._(
                'El total que calcularía Factura Fácil (%(ff)s) no es el de la factura (%(odoo)s). Revisa los precios, '
                'descuentos e impuestos de las líneas (el redondeo del ITBMS debe ser por línea).',
                ff=texto(total), odoo=texto(d2(move.amount_total)))
        documento_ff = {
            'fd_number': int(documento.numero),
            'type': documento.tipo_documento,
            'sale_type': '1',
            'receptor': self._ff_receptor(datos['receptor']),
            'items': items,
        }
        documento_ff.update(self._ff_pagos(datos['totales'], total))
        info = self._ff_info(move)
        if info:
            documento_ff['info'] = info
        if datos['referencias']:
            referencia = datos['referencias'][0]
            documento_ff['referred'] = {'fd_number': referencia['cufe'], 'fd_date': referencia['fecha'][:10]}
        cabecera = {
            'id': f'{move.name} #{documento.id}'[:100],
            'environment': documento.ambiente,
            'pos': documento.punto,
            'issue_date': datos['gen']['dFechaEm'][:19].replace('T', ' '),
        }
        return {'header': cabecera, 'document': documento_ff}, total, None

    def _ff_info(self, move):
        partes = [self.env._('Referencia %s', move.name)]
        if move.invoice_origin:
            partes.append(self.env._('Pedido %s', move.invoice_origin))
        return ' · '.join(partes)[:5000]

    def _ff_receptor(self, receptor):
        tipo = receptor['tipo']
        resultado = {'type': tipo, 'name': (receptor.get('nombre') or '')[:100]}
        if tipo in (C.RECEPTOR_CONTRIBUYENTE, C.RECEPTOR_GOBIERNO):
            resultado.update({
                'ruc': receptor['ruc'], 'ruc_type': receptor['tipo_ruc'], 'dv': receptor['dv'],
                'address': (receptor.get('direccion') or '')[:100],
                'location': (receptor.get('ubicacion') or {}).get('codigo') or '',
            })
        elif tipo == C.RECEPTOR_EXTRANJERO:
            resultado.update({'ruc': (receptor.get('id_extranjero') or '')[:20], 'country': receptor.get('pais')})
            if receptor.get('direccion'):
                resultado['address'] = receptor['direccion'][:100]
        elif receptor.get('ruc') and receptor.get('tipo_ruc') == '1':
            # Consumidor final con cédula (persona natural). Un RUC de empresa no se permite como consumidor final.
            resultado.update({'ruc': receptor['ruc'], 'ruc_type': '1'})
        correo = (receptor.get('correos') or [None])[0]
        if correo and self.env['ir.config_parameter'].sudo().get_param(PARAM_CORREO) in ('1', 'True', 'true'):
            resultado['email'] = correo[:100]
        return resultado

    def _ff_items(self, items):
        """Ítems con los montos de la API: ``subtotal = (precio - descuento) × cantidad``, ITBMS redondeado a 2 por
        línea. Si una línea no da el mismo total que en Odoo, va con su precio neto (sin descuento).
        ``(items, total)``."""
        resultado, total = [], Decimal('0')
        for item in items:
            tasa = TASAS[item['tasa']]
            cantidad = d6(item['cantidad'])
            precio, descuento = d6(item['precio_unitario']), d6(item['descuento_unitario'])
            if descuento >= precio:
                # Regalo: la API pide precio 0 y descuento 0, no un descuento del 100 %.
                precio, descuento = Decimal('0'), Decimal('0')
            subtotal, itbms = self._ff_montos(precio, descuento, cantidad, tasa)
            if cantidad and abs(subtotal + itbms - d2(item['valor_total'])) > DOS / 2:
                precio, descuento = d6(Decimal(str(item['precio_item'])) / cantidad), Decimal('0')
                subtotal, itbms = self._ff_montos(precio, descuento, cantidad, tasa)
            descripcion = (item['descripcion'] or '').strip() or self.env._('Producto')
            linea = {
                'line': item['secuencia'],
                'description': descripcion.ljust(2, '.')[:500],
                'quantity': texto(cantidad),
                'price': texto(precio),
                'discount': texto(descuento),
                'taxes': [{'type': '01', 'code': item['tasa'], 'amount': texto(itbms)}],
            }
            if item.get('codigo'):
                linea['internal_code'] = item['codigo'][:20]
            if item.get('cpbs'):
                linea['gns'] = item['cpbs']
            resultado.append(linea)
            total += d2(subtotal + itbms)
        return resultado, total

    @staticmethod
    def _ff_montos(precio, descuento, cantidad, tasa):
        subtotal = (precio - descuento) * cantidad
        return subtotal, (subtotal * tasa).quantize(DOS, rounding=ROUND_HALF_UP)

    def _ff_pagos(self, totales, total):
        """Formas de pago (y cuotas si es a plazo). La suma cubre el total: un centavo de redondeo va en el último."""
        pagos = []
        for forma in totales['formas_pago']:
            pago = {'type': forma['codigo'], 'amount': d2(forma['valor'])}
            if forma['codigo'] == C.FORMA_PAGO_OTRO:
                descripcion = self.env._('Otro medio de pago: %s', forma.get('descripcion') or self.env._('otro'))
                pago['description'] = descripcion.ljust(DESCRIPCION_99_MIN, '.')[:DESCRIPCION_99_MAX]
            pagos.append(pago)
        faltante = total - sum(p['amount'] for p in pagos)
        if pagos and faltante > 0:
            pagos[-1]['amount'] += faltante
        for pago in pagos:
            pago['amount'] = texto(pago['amount'])
        resultado = {'payments': pagos, 'payment_term': int(totales.get('tiempo_pago') or C.PAGO_INMEDIATO)}
        if totales.get('plazos'):
            resultado['installments'] = [{'expiration_date': plazo['fecha'][:10], 'value': texto(d2(plazo['valor']))}
                                         for plazo in totales['plazos']]
        return resultado

    # ------------------------------------------------------------------
    # Las cuatro operaciones
    # ------------------------------------------------------------------

    def _enviar(self, documento):
        cuerpo, total, problema = self._ff_cuerpo(documento)
        if problema:
            return {'resultado': P.RECHAZADO, 'mensaje': problema}
        respuesta, falla = self._ff_llamar(documento, 'POST', RUTA_EMITIR, json=cuerpo)
        if falla:
            return falla
        return self._ff_resultado(documento, respuesta, total, cuerpo['document']['receptor'])

    def _consultar(self, documento):
        # Con número fiscal propio, reenviar es seguro: si ya existía, Factura Fácil devuelve el original.
        return self._enviar(documento)

    def _anular(self, documento, motivo):
        cuerpo = {'type': 'AN', 'cufe': documento.cufe, 'reason': motivo.strip()[:500]}
        respuesta, falla = self._ff_llamar(documento, 'POST', RUTA_EVENTO, json=cuerpo)
        if falla:
            return falla
        datos = self._ff_json(respuesta)
        crudo = json.dumps({'http': respuesta.status_code, **datos}, ensure_ascii=False, default=str)[:20000]
        if respuesta.status_code in (200, 201) and datos.get('rejected') is False:
            return {'resultado': P.ANULADO, 'fecha': a_utc(datos.get('auth_date')) or fields.Datetime.now(),
                    'mensaje': datos.get('message') or self.env._('Anulación registrada en la DGI.'),
                    'respuesta': crudo}
        if respuesta.status_code >= 500:
            return {'resultado': P.ERROR_COMUNICACION, 'respuesta': crudo,
                    'mensaje': self.env._('Factura Fácil no respondió bien (HTTP %s).', respuesta.status_code)}
        return {'resultado': P.RECHAZADO, 'respuesta': crudo,
                'mensaje': datos.get('message') or self._ff_mensajes(datos) or self.env._(
                    'Factura Fácil no registró la anulación (HTTP %s).', respuesta.status_code)}

    def _descargar(self, documento, tipo):
        if not documento.pac_id:
            return None
        ruta = (RUTA_CAFE if tipo == 'cafe' else RUTA_XML).format(id=documento.pac_id)
        parametros = {'cufe': documento.cufe} if tipo == 'cafe' else {}
        respuesta, falla = self._ff_llamar(documento, 'GET', ruta, params=parametros)
        if falla or respuesta.status_code != 200:
            return None
        return respuesta.content

    # ------------------------------------------------------------------
    # La respuesta de la emisión
    # ------------------------------------------------------------------

    def _ff_resultado(self, documento, respuesta, total, receptor=None):
        estado = respuesta.status_code
        datos = self._ff_json(respuesta)
        crudo = json.dumps({'http': estado, **{k: v for k, v in datos.items() if k not in CLAVES_PESADAS}},
                           ensure_ascii=False, default=str)[:20000]
        if estado in (401, 403):
            # Factura Fácil contesta 403 por cinco motivos distintos (falta una cabecera, la empresa no es un UUID, la
            # clave tiene otro largo, la clave no es de este ambiente...), cada uno con su ``detail``: se muestra tal
            # cual, porque es lo que dice qué corregir. El Worker solo pasa los secretos al contenedor al arrancar.
            return {'resultado': P.ERROR_COMUNICACION, 'respuesta': crudo, 'mensaje': self.env._(
                'Factura Fácil no aceptó las credenciales (HTTP %(s)s): «%(d)s». Revisa los secretos FACTURAFACIL_* '
                'del Worker (las de pruebas van con el ambiente de pruebas) y reinicia el contenedor para que los lea.',
                s=estado, d=self._ff_mensajes(datos) or self.env._('sin detalle'))}
        if estado == 400:
            return {'resultado': P.RECHAZADO, 'respuesta': crudo,
                    'mensaje': self._ff_mensajes(datos) or self.env._('Factura Fácil rechazó el documento (HTTP 400).')}
        if estado not in (200, 201) or not datos:
            return {'resultado': P.ERROR_COMUNICACION, 'respuesta': crudo,
                    'mensaje': self.env._('Factura Fácil no respondió bien (HTTP %s).', estado)}
        if datos.get('duplicated'):
            return self._ff_duplicado(documento, datos, total, crudo, receptor or {})
        if datos.get('rejected') is False and datos.get('cufe'):
            return self._ff_autorizado(documento, datos, crudo)
        return {'resultado': P.RECHAZADO, 'respuesta': crudo,
                'mensaje': self._ff_mensajes(datos) or self.env._('La DGI rechazó el documento.')}

    def _ff_autorizado(self, documento, datos, crudo, mensaje=''):
        numero = str(datos.get('document_number') or '')
        if numero and numero.lstrip('0') != (documento.numero or '').lstrip('0'):
            mensaje = self.env._('Ojo: Factura Fácil lo emitió con el número %(ff)s y no con el %(odoo)s.',
                                 ff=numero, odoo=documento.numero)
        return {
            'resultado': P.AUTORIZADO, 'cufe': datos['cufe'], 'qr': datos.get('qr_code_data'),
            'protocolo': datos.get('authorization_number'),
            'fecha': a_utc(datos.get('process_date')) or fields.Datetime.now(),
            'pac_id': datos.get('document_uuid'), 'cafe_url': datos.get('pdf_url'),
            'mensaje': mensaje or self._ff_mensajes(datos) or self.env._('Autorizado el uso de la FE.'),
            'respuesta': crudo,
        }

    def _ff_duplicado(self, documento, datos, total, crudo, receptor):
        """Un reintento de este mismo documento (corte de red tras emitir) se adopta; uno que no lo es, nunca. El
        original tiene que tener CUFE, el mismo total, el mismo cliente (RUC o cédula y nombre) y no ser de antes de
        que naciera este documento: si no, ese número lo usó otra caja (otro sistema con el mismo punto)."""
        original = datos.get('original') or {}
        diferencias = self._ff_diferencias(documento, original, total, receptor)
        if diferencias:
            return {'resultado': P.RECHAZADO, 'respuesta': crudo, 'mensaje': self.env._(
                'El número fiscal %(n)s del punto %(p)s ya lo usó otro documento en Factura Fácil (%(d)s). Puede que '
                'ese punto de facturación también se use en su app o su punto de venta: usa un punto propio para Odoo.',
                n=documento.numero, p=documento.punto, d='; '.join(diferencias))}
        return self._ff_autorizado(documento, original, crudo, self.env._(
            'Ya estaba autorizado en Factura Fácil (reintento): se tomaron los datos del original.'))

    def _ff_diferencias(self, documento, original, total, receptor):
        _ = self.env._
        if not original.get('cufe'):
            return [_('sin CUFE')]
        diferencias = []
        if d2(original.get('total')) != total:
            diferencias.append(_('total %(t)s, no %(este)s', t=original.get('total') or '?', este=texto(total)))
        ruc_original, ruc = str(original.get('customer_ruc') or '').strip(), str(receptor.get('ruc') or '').strip()
        if ruc_original and ruc and ruc_original != ruc:
            diferencias.append(_('cliente %(o)s, no %(e)s', o=ruc_original, e=ruc))
        nombre_original = nombre_comparable(original.get('customer_name'))
        nombre = nombre_comparable(receptor.get('name'))
        # El PAC puede guardar el nombre cortado: basta con que uno empiece por el otro.
        parecidos = nombre.startswith(nombre_original) or nombre_original.startswith(nombre)
        if nombre_original and nombre and not parecidos:
            diferencias.append(_('a nombre de %s', original.get('customer_name')))
        emitido = a_utc(original.get('process_date'))
        if emitido and documento.create_date and emitido < documento.create_date - timedelta(days=1):
            diferencias.append(_('emitido el %s, antes que esta factura', original.get('process_date')))
        return diferencias

    @staticmethod
    def _ff_mensajes(datos):
        mensajes = datos.get('messages') or []
        partes = []
        for m in mensajes if isinstance(mensajes, list) else []:
            if not isinstance(m, dict):
                continue
            linea = ' '.join(str(m.get(c) or '').strip() for c in ('code', 'message')).strip()
            if m.get('path'):
                linea += f' ({m["path"]})'
            partes.append(linea)
        return '\n'.join(p for p in partes if p) or str(datos.get('detail') or '')
