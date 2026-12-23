"""El adaptador de Factura Fácil, sin salir a internet: las respuestas son las de su repositorio público de ejemplos
(github.com/Factura-Facil/ejemplos, ``detailed/respuestas/``), con el número y el total de cada factura de prueba."""
import json
import os
from datetime import timedelta
from unittest.mock import patch

import requests

from odoo import fields
from odoo.addons.dcasa_fe_pa.models import pac_facturafacil as FF
from odoo.tests import tagged

from .common import FeComun

CREDENCIALES = {FF.ENV_EMPRESA: 'empresa-de-prueba', FF.ENV_CLAVE: 'clave-de-prueba', FF.ENV_SUCURSAL: 'sucursal'}
CUFE = 'FE0120000155555555-2-2020-0000012026112700000000010010121234567898'


class Respuesta:
    def __init__(self, estado, datos=None, cabeceras=None, contenido=b''):
        self.status_code, self._datos, self.headers, self.content = estado, datos, cabeceras or {}, contenido

    def json(self):
        if self._datos is None:
            raise ValueError('sin JSON')
        return self._datos


def autorizado(numero='0000000001'):
    return {
        'rejected': False, 'duplicated': False, 'original': None, 'cufe': CUFE,
        'qr_code_data': f'https://dgi-fep.mef.gob.pa/Consultas/FacturasPorQR?chFE={CUFE}&iAmb=2&digestValue=x&jwt=y',
        'qr_image_b64': 'data:image/png;base64,AAAA', 'xml': '<SOAP-ENV:Envelope>…</SOAP-ENV:Envelope>',
        'authorization_number': '0000155555555-2-202000000000000000001052',
        'process_date': '2026-11-27T10:30:02-05:00', 'document_number': numero,
        'document_uuid': '3f1c2b7e-9a4d-4c8e-b1f2-7d6e5a4b3c21',
        'pdf_url': 'https://qa-api.facturafacil.com.pa/api/pac/reception_fe/3f1c2b7e/download_cafe/?cufe=' + CUFE,
        'messages': [{'code': '0260', 'message': 'Autorizado el uso de la FE', 'path': '', 'type': 'N'}],
    }


@tagged('post_install', '-at_install')
class TestFacturaFacil(FeComun):

    def setUp(self):
        super().setUp()
        self.company.write({'l10n_pa_fe_activo': True, 'l10n_pa_fe_adaptador': 'facturafacil'})
        self.enviados = []
        self.respuestas = []
        entorno = patch.dict(os.environ, CREDENCIALES)
        entorno.start()
        self.addCleanup(entorno.stop)
        Pac = type(self.env['dcasa.fe.pac.facturafacil'])
        http = patch.object(Pac, '_ff_http', autospec=True, side_effect=self._http)
        http.start()
        self.addCleanup(http.stop)
        dormir = patch.object(FF.time, 'sleep')
        dormir.start()
        self.addCleanup(dormir.stop)

    def _http(self, _pac, metodo, url, credenciales, **kwargs):
        self.enviados.append({'metodo': metodo, 'url': url, 'credenciales': credenciales, **kwargs})
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def _emitir(self, *respuestas, cliente=None, **valores):
        self.respuestas.extend(respuestas)
        factura = self._factura(cliente, **valores)
        doc = factura.l10n_pa_fe_documento_ids
        doc._procesar()
        return factura, doc

    # ------------------------------------------------------------------
    # El JSON que sale
    # ------------------------------------------------------------------

    def test_el_json_de_un_consumidor_final(self):
        _factura, doc = self._emitir(Respuesta(201, autorizado()))
        envio = self.enviados[0]
        self.assertEqual(envio['metodo'], 'POST')
        self.assertEqual(envio['url'], 'https://qa-api.facturafacil.com.pa/api/pac/reception_fe/detailed/')
        self.assertEqual(envio['credenciales']['empresa'], 'empresa-de-prueba')
        cuerpo = envio['json']
        self.assertEqual(cuerpo['header']['environment'], '2')
        self.assertEqual(cuerpo['header']['pos'], '001')
        self.assertRegex(cuerpo['header']['issue_date'], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$')
        documento = cuerpo['document']
        self.assertEqual(documento['fd_number'], int(doc.numero), 'Número fiscal propio: reintentar es seguro')
        self.assertEqual(documento['type'], '01')
        self.assertEqual(documento['receptor'], {'type': '02', 'name': 'Ana Gómez'},
                         'Sin correo: el correo sale por Resend')
        item = documento['items'][0]
        self.assertEqual((item['line'], item['quantity'], item['price'], item['discount']),
                         (1, '1.00', '158.02', '0.00'))
        self.assertEqual(item['taxes'], [{'type': '01', 'code': '01', 'amount': '11.06'}])
        self.assertEqual(item['internal_code'], '1062010735N')
        self.assertEqual(documento['payments'], [{'type': '02', 'amount': '169.08'}])
        self.assertEqual(documento['payment_term'], 1)
        self.assertNotIn('referred', documento)

    def test_contribuyente_lleva_ruc_dv_y_ubicacion(self):
        self._emitir(Respuesta(201, autorizado()), cliente=self.contribuyente)
        receptor = self.enviados[0]['json']['document']['receptor']
        self.assertEqual(receptor['type'], '01')
        self.assertEqual((receptor['ruc'], receptor['ruc_type'], receptor['dv']), ('8-NT-1-12345', '2', '45'))
        self.assertEqual(receptor['location'], '8-8-8')
        self.assertTrue(receptor['address'])
        self.assertNotIn('email', receptor)

    def test_el_correo_de_factura_facil_solo_si_se_enciende(self):
        self.env['ir.config_parameter'].sudo().set_param(FF.PARAM_CORREO, '1')
        self._emitir(Respuesta(201, autorizado()), cliente=self.contribuyente)
        self.assertEqual(self.enviados[0]['json']['document']['receptor']['email'], 'compras@example.com')

    def test_descuento_por_unidad_en_balboas(self):
        self.respuestas.append(Respuesta(201, autorizado()))
        factura = self._factura(publicar=False)
        factura.invoice_line_ids.discount = 10
        factura.action_post()
        factura.l10n_pa_fe_documento_ids._procesar()
        documento = self.enviados[0]['json']['document']
        item = documento['items'][0]
        self.assertEqual((item['price'], item['discount']), ('158.02', '15.802'))
        self.assertEqual(documento['payments'][0]['amount'], f'{factura.amount_total:.2f}')

    # ------------------------------------------------------------------
    # Lo que contesta
    # ------------------------------------------------------------------

    def test_autorizado_guarda_cufe_qr_protocolo_y_cafe(self):
        factura, doc = self._emitir(Respuesta(201, autorizado()))
        self.assertEqual(doc.estado, 'autorizado')
        self.assertEqual(doc.cufe, CUFE, 'Manda el CUFE del PAC')
        self.assertIn('FacturasPorQR', doc.qr)
        self.assertEqual(doc.protocolo, '0000155555555-2-202000000000000000001052')
        self.assertEqual(doc.pac_id, '3f1c2b7e-9a4d-4c8e-b1f2-7d6e5a4b3c21')
        self.assertIn('download_cafe', doc.cafe_url)
        self.assertEqual(doc.fecha_autorizacion, fields.Datetime.to_datetime('2026-11-27 15:30:02'))
        historia = doc.intento_ids.filtered(lambda i: i.operacion == 'enviar')
        self.assertNotIn('Envelope', historia.respuesta, 'Lo pesado no se guarda en el histórico')
        self.assertNotIn('clave-de-prueba', historia.respuesta + (historia.mensaje or ''))
        self.assertIn(CUFE, self._render(factura))

    def test_rechazado_por_la_dgi(self):
        rechazo = {'rejected': True, 'cufe': CUFE, 'document_number': '0000000001', 'messages': [
            {'code': '2056', 'message': 'Valor total del ítem inválido', 'path': 'gItem.gPrecios.dValTotItem',
             'type': 'R'}]}
        _factura, doc = self._emitir(Respuesta(201, rechazo))
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('2056 Valor total del ítem inválido (gItem.gPrecios.dValTotItem)', doc.error)

    def test_error_de_validacion_400(self):
        validacion = {'rejected': True, 'messages': [{'code': '400', 'type': 'R', 'message':
                      'document->receptor->dv->El dígito verificador es requerido'}]}
        _factura, doc = self._emitir(Respuesta(400, validacion))
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('dígito verificador', doc.error)

    def _original(self, **cambios):
        original = autorizado()
        ahora = (fields.Datetime.now() - timedelta(hours=5)).strftime('%Y-%m-%dT%H:%M:%S-05:00')
        original.update({'total': '169.08', 'customer_name': 'Ana Gómez', 'process_date': ahora, **cambios})
        return original

    def test_duplicado_de_otro_cliente_o_de_antes_no_se_adopta(self):
        """Peor caso: otra caja usó el mismo punto y número con el mismo total. Solo se adopta si también es el mismo
        cliente y no es de antes de esta factura."""
        for cambios, motivo in (({'customer_name': 'Beto Ruiz'}, 'a nombre de Beto Ruiz'),
                                ({'process_date': '2026-01-02T10:00:00-05:00'}, 'antes que esta factura')):
            _factura, doc = self._emitir(Respuesta(201, {'rejected': True, 'duplicated': True,
                                                         'original': self._original(**cambios)}))
            self.assertEqual(doc.estado, 'rechazado')
            self.assertIn(motivo, doc.error)

    def test_la_rebaja_va_como_descuento_en_el_json(self):
        self.respuestas.append(Respuesta(201, autorizado()))
        factura = self._factura(precio=10.0, publicar=False)
        factura.write({'invoice_line_ids': [(0, 0, {'product_id': self.cama.id, 'name': 'Premio Socios',
                                                    'quantity': 1, 'price_unit': -4.0})]})
        factura.action_post()
        doc = factura.l10n_pa_fe_documento_ids
        doc._procesar()
        documento = self.enviados[0]['json']['document']
        self.assertEqual(len(documento['items']), 1)
        item = documento['items'][0]
        self.assertEqual((item['price'], item['discount']), ('10.00', '4.00'))
        self.assertEqual(item['taxes'][0]['amount'], '0.42')
        self.assertEqual(documento['payments'], [{'type': '02', 'amount': '6.42'}])
        self.assertEqual(doc.estado, 'autorizado')

    def test_duplicado_del_mismo_documento_se_adopta(self):
        original = self._original()
        _factura, doc = self._emitir(Respuesta(201, {'rejected': True, 'duplicated': True, 'original': original}))
        self.assertEqual((doc.estado, doc.cufe), ('autorizado', CUFE))

    def test_duplicado_con_el_nombre_como_lo_guardo_el_pac_se_adopta(self):
        """Reintento tras un corte de red: el PAC contesta «duplicado» con el nombre en mayúsculas y sin tildes."""
        self.assertEqual(FF.nombre_comparable('Ana  Gómez, S.A.'), FF.nombre_comparable('ANA GOMEZ SA'))
        original = self._original(customer_name='ANA GOMEZ')
        _factura, doc = self._emitir(Respuesta(201, {'rejected': True, 'duplicated': True, 'original': original}))
        self.assertEqual(doc.estado, 'autorizado')

    def test_duplicado_de_otro_documento_no_se_adopta(self):
        original = autorizado()
        original.update(total='5.35')
        _factura, doc = self._emitir(Respuesta(201, {'rejected': True, 'duplicated': True, 'original': original}))
        self.assertEqual(doc.estado, 'rechazado')
        self.assertIn('ya lo usó otro documento', doc.error)

    def test_caja_ocupada_reintenta_una_vez(self):
        _factura, doc = self._emitir(Respuesta(429, {'retry_after': 2}, {'Retry-After': '2'}),
                                     Respuesta(201, autorizado()))
        self.assertEqual(len(self.enviados), 2)
        self.assertEqual(doc.estado, 'autorizado')

    def test_caja_ocupada_mucho_tiempo_queda_para_la_cola(self):
        _factura, doc = self._emitir(Respuesta(503, {'retry_after': 30}))
        self.assertEqual((doc.estado, doc.intentos), ('por_enviar', 1))
        self.assertIn('ocupada', doc.error)

    def test_sin_conexion_queda_para_la_cola(self):
        _factura, doc = self._emitir(requests.ConnectTimeout('sin internet'))
        self.assertEqual((doc.estado, doc.intentos), ('por_enviar', 1))
        self.assertGreater(doc.proximo_intento, fields.Datetime.now())

    def test_sin_credenciales_no_sale_nada(self):
        with patch.dict(os.environ, {FF.ENV_EMPRESA: '', FF.ENV_CLAVE: ''}):
            _factura, doc = self._emitir()
        self.assertFalse(self.enviados)
        self.assertEqual(doc.estado, 'por_enviar')
        self.assertIn(FF.ENV_CLAVE, doc.error)

    def test_credenciales_malas(self):
        _factura, doc = self._emitir(Respuesta(401, {'detail': 'Credenciales inválidas'}))
        self.assertEqual(doc.estado, 'por_enviar')
        self.assertIn('credenciales', doc.error)

    def test_el_403_dice_el_motivo_de_factura_facil(self):
        """Factura Fácil manda el motivo en ``detail`` (verificado en QA el 2026-12-23): el aviso lo muestra."""
        detalle = 'La llave de API no es válida para el ambiente de desarrollo'
        _factura, doc = self._emitir(Respuesta(403, {'detail': detalle}))
        self.assertEqual(doc.estado, 'por_enviar')
        self.assertIn(detalle, doc.error)
        self.assertNotIn('clave-de-prueba', doc.error)

    def test_produccion_va_a_la_api_de_produccion(self):
        self.company.l10n_pa_fe_ambiente = '1'
        _factura, _doc = self._emitir(Respuesta(201, autorizado()))
        self.assertTrue(self.enviados[0]['url'].startswith('https://api.facturafacil.com.pa/'))
        self.assertEqual(self.enviados[0]['json']['header']['environment'], '1')

    # ------------------------------------------------------------------
    # Anular, descargar y la nota de crédito
    # ------------------------------------------------------------------

    def test_anular(self):
        _factura, doc = self._emitir(Respuesta(201, autorizado()))
        self.respuestas.append(Respuesta(201, {'rejected': False, 'auth_date': '2026-11-28T09:00:00-05:00',
                                               'message': 'Evento registrado'}))
        doc._anular_en_pac('La clienta no recibió el pedido y se devolvió el dinero')
        self.assertEqual(doc.estado, 'anulado')
        envio = self.enviados[-1]
        self.assertTrue(envio['url'].endswith('/api/pac/event/issue/'))
        self.assertEqual((envio['json']['type'], envio['json']['cufe']), ('AN', CUFE))

    def test_descargar_cafe(self):
        _factura, doc = self._emitir(Respuesta(201, autorizado()))
        self.respuestas.append(Respuesta(200, contenido=b'%PDF-1.4 cafe'))
        pdf = self.env['dcasa.fe.pac.facturafacil']._descargar(doc, 'cafe')
        self.assertEqual(pdf, b'%PDF-1.4 cafe')
        self.assertIn(doc.pac_id, self.enviados[-1]['url'])
        self.assertEqual(self.enviados[-1]['params'], {'cufe': CUFE})

    def test_nota_de_credito_referencia_el_cufe(self):
        factura, _doc = self._emitir(Respuesta(201, autorizado()))
        nota = factura._reverse_moves([{'invoice_date': fields.Date.today()}])
        self.respuestas.append(Respuesta(201, autorizado()))
        nota.action_post()
        nota.l10n_pa_fe_documento_ids._procesar()
        documento = self.enviados[-1]['json']['document']
        self.assertEqual(documento['type'], '04')
        self.assertEqual(documento['referred']['fd_number'], CUFE)
        self.assertRegex(documento['referred']['fd_date'], r'^\d{4}-\d\d-\d\d$')

    # ------------------------------------------------------------------
    # El comprobante espera la autorización
    # ------------------------------------------------------------------

    def test_el_comprobante_espera_la_autorizacion(self):
        self.respuestas.append(Respuesta(201, autorizado()))
        factura = self._factura()
        self.assertTrue(factura._dcasa_fe_retenido(), 'Sin autorizar, el comprobante espera')
        factura.l10n_pa_fe_documento_ids._procesar()
        self.assertFalse(factura._dcasa_fe_retenido(), 'Autorizada, sale con su CUFE')

    def test_el_comprobante_no_espera_para_siempre(self):
        factura = self._factura()
        self.env['ir.config_parameter'].sudo().set_param('dcasa_fe_pa.minutos_espera_comprobante', '0')
        doc = factura.l10n_pa_fe_documento_ids
        doc.env.cr.execute('UPDATE dcasa_fe_documento SET create_date = %s WHERE id = %s',
                           (fields.Datetime.now() - timedelta(minutes=1), doc.id))
        doc.invalidate_recordset(['create_date'])
        self.assertFalse(factura._dcasa_fe_retenido())

    def test_con_la_fe_apagada_nada_espera(self):
        self.company.l10n_pa_fe_activo = False
        factura = self._factura()
        self.assertFalse(factura._dcasa_fe_retenido())
        self.assertFalse(self.enviados)

    def test_en_contingencia_no_se_imprime_un_cufe_que_no_es_el_de_la_dgi(self):
        """Peor caso: Factura Fácil caída horas y el documento pasa a contingencia. El CUFE que armó Odoo no es el que
        pondrá Factura Fácil: el comprobante sale sin bloque fiscal, nunca con un CUFE falso."""
        self.company.l10n_pa_fe_reintentos = 1
        factura, doc = self._emitir(requests.ConnectTimeout('sin internet'))
        self.assertEqual(doc.estado, 'contingencia')
        self.assertTrue(doc.cufe)
        self.assertFalse(factura._l10n_pa_fe_impreso())
        self.assertNotIn(doc.cufe, self._render(factura))

    def test_el_json_no_lleva_claves(self):
        self._emitir(Respuesta(201, autorizado()))
        self.assertNotIn('clave-de-prueba', json.dumps(self.enviados[0]['json']))
