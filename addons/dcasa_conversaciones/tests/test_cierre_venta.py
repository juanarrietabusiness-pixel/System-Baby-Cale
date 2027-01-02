"""Cerrar la venta sin papeles (pedido del jefe, 2026-12-04), de punta a punta en Odoo:

* 1.1 La clienta recibe un resumen corto (productos, envío, total y, con el envío, el enlace de Yappy), no el PDF;
  el PDF solo si lo pide. Un pedido, una cotización: si cambia lo que lleva, se actualiza la misma.
* 1.8 Las cotizaciones del asistente se cancelan solas a los 5 días; su último día sale UN último aviso con el total y
  el enlace, de usted y sin presión. Retenida si la clienta mandó un archivo después de los datos de pago.
* 3.6 Pedidos para la quincena: se anota la fecha, ese día se le escribe y no se cancela hasta 2 días después.

El enlace es inventado (el de la tienda lo pone Gerencia en producción); los nombres, también."""
import base64
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..models import adjuntos as A
from ..models import horario as H
from ..models.ajustes import COTIZACION_DIAS_ABIERTA, COTIZACION_DIAS_TRAS_FECHA_PAGO
from ..models.cierre_cotizacion import MAX_DIAS_FECHA_DE_PAGO, proxima_vez
from ..models.sale_origen import hoy_en_panama
from .test_envios_juan import EnviosJuanCase
from .test_pago_yappy import ENLACE

PRESION = r'urgente|apúr|corr[ae]\b|remate|se agota|hoy mismo|antes de que|se cancela|último día|ultima oportunidad'
TUTEO = r'\b(tú|tienes|puedes|paga|envíanos|tu|te)\b'


class CierreCase(EnviosJuanCase):

    def setUp(self):
        super().setUp()
        self.ajustes.enlace_pago_yappy = ENLACE
        # Las pruebas corren a cualquier hora: el horario laboral y el Worker se fijan aquí.
        self.horario = self.startPatcher(patch.object(H, 'dentro_de_horario', return_value=True))
        self.startPatcher(patch.object(type(self.env['dcasa.juan.cliente']), 'configurado', return_value=True))
        self.callada()

    def callada(self):
        """La clienta no está escribiendo ahora mismo (si no, el aviso espera)."""
        self.conv.sudo().ultimo_mensaje_cliente = fields.Datetime.now() - timedelta(hours=3)

    def archivo(self):
        captura = A.validar_lista([{'tipo': 'imagen', 'nombre': 'captura.jpg', 'mime': 'image/jpeg',
                                    'base64': base64.b64encode(b'\xff\xd8\xff\xe0jpeg').decode()}])
        self.registrar(None, id_externo=self.conv.id_externo, ts=fields.Datetime.now(), adjuntos=captura)
        self.callada()

    def pedido_completo(self):
        """La compra con el envío sumado: confirmó el resumen y ya tiene el total y el enlace."""
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.costa)
        self.assertEqual(self.pedir_pago()['enlace'], ENLACE)
        (orden,) = self.ordenes()
        return orden

    def vencer(self, orden, dias=0, horas=24):
        """Su «válida hasta» fue hace ``dias`` días (0: hoy es su último día) y nadie la tocó en ``horas`` horas."""
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE sale_order SET validity_date = %s, write_date = now() at time zone 'UTC' - %s * interval '1 hour' "
            "WHERE id = %s", [hoy_en_panama() - timedelta(days=dias), horas, orden.id])
        orden.invalidate_recordset(['validity_date', 'write_date'])

    def llega_el_dia(self, orden, dias_despues=0, horas=24):
        """La fecha de pago acordada llegó hace ``dias_despues`` días (y su «válida hasta» se corre igual)."""
        self.env.flush_all()
        dia = hoy_en_panama() - timedelta(days=dias_despues)
        self.env.cr.execute(
            "UPDATE sale_order SET dcasa_fecha_pago_acordada = %s, validity_date = %s, "
            "write_date = now() at time zone 'UTC' - %s * interval '1 hour' WHERE id = %s",
            [dia, dia + timedelta(days=COTIZACION_DIAS_TRAS_FECHA_PAGO), horas, orden.id])
        orden.invalidate_recordset(['dcasa_fecha_pago_acordada', 'validity_date', 'write_date'])

    def cron(self):
        return self.env['sale.order']._cron_dcasa_cancelar_vencidas()

    def del_asistente(self, *palabras):
        return self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot' and m.origen == 'odoo'
                                              and all(p in (m.texto or '') for p in palabras))

    def avisos(self, marca):
        return self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and marca in (m.texto or ''))

    @staticmethod
    def notas(orden):
        return ' '.join(str(m.body or '') for m in orden.message_ids)

    def anotar(self, dias=None, **argumentos):
        if dias is not None:
            argumentos['fecha'] = (hoy_en_panama() + timedelta(days=dias)).isoformat()
        return self.salida('anotar_fecha_de_pago', argumentos)


@tagged('post_install', '-at_install')
class TestResumenYUnaCotizacionPorPedido(CierreCase):
    """1.1: el resumen en vez del PDF y una cotización por pedido."""

    def test_el_resumen_va_sin_pdf_con_cada_producto_y_el_total_de_odoo(self):
        datos = self.cotizar({'codigo': 'ZZ-SOFA', 'cantidad': 2}, {'codigo': 'ZZ-CAMA'})
        (orden,) = self.ordenes()
        self.assertNotIn('documento', datos)
        self.pdf.assert_not_called()
        self.assertEqual(orden.state, 'sent', 'el resumen es la cotización enviada')
        resumen = datos['resumen_para_el_cliente']
        self.assertTrue(resumen.startswith(f'Su pedido {orden.name}:'), resumen)
        for linea in datos['cotizacion']['lineas']:
            self.assertIn(f'{linea["cantidad"]} × {linea["producto"]}: {linea["subtotal_texto"]}', resumen)
        self.assertIn(f'ITBMS: {datos["cotizacion"]["itbms_texto"]}', resumen)
        self.assertTrue(resumen.endswith(f'Total sin el envío: {datos["cotizacion"]["total_texto"]}'), resumen)
        self.assertNotIn('pago', datos, 'sin el envío todavía no va el enlace')
        self.assertIn('cotizar_envio', datos['instruccion'])
        self.assertIn('con_pdf=true', datos['instruccion'])
        self.assertNotIn('adjunto', datos['nota'])
        self.assertTrue(self.avisos('le manda el resumen'))

    def test_con_el_envio_el_resumen_trae_el_envio_y_el_total_y_al_confirmar_el_enlace(self):
        orden = self.pedido_completo()
        datos = self.salida('agregar_envio', {'lugar_id': self.costa.id})   # lo mismo otra vez: ya estaba
        resumen = datos['resumen_para_el_cliente']
        self.assertIn('• ', resumen)
        for linea in datos['cotizacion']['envio']['lineas']:
            self.assertIn(f'{linea["descripcion"]}: {linea["monto_texto"]}', resumen)
        total = datos['cotizacion']['total_texto']
        self.assertIn(f'Total: {total}', resumen)
        self.assertNotIn('pago', datos, 'el enlace sale después de que confirma')
        pago = self.salida('enlace_de_pago', {})
        self.assertEqual((pago['estado'], pago['enlace'], pago['total']),
                         ('listo', ENLACE, round(orden.amount_total, 2)))
        self.assertIn(ENLACE, pago['frase_para_el_cliente'])
        self.assertIn(pago['total_texto'], pago['frase_para_el_cliente'])
        self.assertIn('captura del comprobante', pago['frase_para_el_cliente'])
        self.assertNotIn('documento', datos)
        self.assertIn('Ya confirmó este mismo pedido', datos['instruccion'])
        conv = self.conv
        self.assertEqual((conv.pago_enlace_orden_id, conv.pago_enlace_total, conv.pago_enlace_url),
                         (orden, pago['total_texto'], ENLACE))
        self.assertTrue(conv.recordatorio_pago_en, 'el mismo recordatorio de siempre')
        self.assertTrue(orden.dcasa_pago_pedido_el)
        self.assertTrue(self.avisos('💳'))
        # Volver a cotizar lo mismo: la misma cotización, y no hay que confirmar otra vez.
        otra = self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertTrue(otra['reutilizada'])
        self.assertEqual(self.salida('enlace_de_pago', {})['enlace'], ENLACE)

    def test_el_pdf_solo_si_lo_pide(self):
        datos = self.cotizar({'codigo': 'ZZ-SOFA'}, con_pdf=True)
        self.assertTrue(datos['documento']['url'])
        self.assertIn('va adjunto', datos['nota'])
        self.assertTrue(datos['resumen_para_el_cliente'])

    def test_un_cambio_de_pedido_actualiza_la_misma_cotizacion_y_conserva_el_envio(self):
        orden = self.pedido_completo()
        numero = orden.name
        con_promocion = orden.order_line.filtered('dcasa_promocion_envio_id')
        self.assertTrue(con_promocion, 'el sofá de $800 pasa del mínimo: envío con promoción')
        # Ahora solo la mesa ($90): misma cotización, el envío se queda y la promoción ya no vale.
        datos = self.cotizar({'codigo': 'ZZ-MESA'})
        self.assertEqual((datos['actualizada'], datos['reutilizada']), (True, False))
        self.assertEqual(datos['cotizacion']['numero'], numero)
        self.assertEqual(len(self.ordenes()), 1, 'una cotización por pedido')
        productos = orden.order_line.filtered(lambda linea: not linea.display_type and not linea._dcasa_es_envio())
        self.assertEqual(productos.product_id, self.mesa.product_variant_id)
        self.assertTrue(orden.order_line.filtered('dcasa_envio_lugar_id'), 'el envío sumado se queda')
        self.assertFalse(orden.order_line.filtered('dcasa_promocion_envio_id'))
        self.assertIn('MISMA', datos['instruccion'])
        self.assertIn('actualizó', self.notas(orden))
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'falta_confirmar', 'cambió: que lo confirme')
        self.assertEqual(self.pedir_pago()['total'], datos['cotizacion']['total'], 'con el total nuevo')
        # De vuelta al sofá y la mesa: la compra vuelve a pasar del mínimo y la promoción vuelve.
        datos = self.cotizar({'codigo': 'ZZ-SOFA', 'cantidad': 2}, {'codigo': 'ZZ-MESA'})
        self.assertTrue(datos['actualizada'])
        self.assertEqual(len(self.ordenes()), 1)
        self.assertTrue(orden.order_line.filtered('dcasa_promocion_envio_id'))
        sofas = orden.order_line.filtered(lambda linea: linea.product_id == self.sofa.product_variant_id)
        self.assertEqual(sorted(sofas.mapped('product_uom_qty')), [2.0])
        self.assertGreaterEqual(orden.validity_date, hoy_en_panama() + timedelta(days=COTIZACION_DIAS_ABIERTA))

    def test_la_que_ajusto_una_persona_no_se_cambia_ni_se_duplica(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        orden.order_line[:1].with_user(self.vendedora).sudo().write({'name': 'Con la nota de la vendedora'})
        datos = self.cotizar({'codigo': 'ZZ-MESA'})
        self.assertEqual((datos['creada'], datos['motivo']), (False, 'cotizacion_de_una_persona'))
        self.assertIn(orden.name, datos['mensaje'])
        self.assertIn('pasar_a_vendedora', datos['mensaje'])
        self.assertEqual(len(self.ordenes()), 1)
        self.assertEqual(orden.order_line.product_id, self.sofa.product_variant_id)

    def test_un_archivo_despues_del_enlace_no_abre_otra_cotizacion(self):
        """S00065 y S00066 (2026-12-24): una foto, sola, no es un pago."""
        orden = self.pedido_completo()
        self.archivo()
        self.assertTrue(self.cotizar({'codigo': 'ZZ-MESA'})['actualizada'])
        self.assertEqual(self.ordenes(), orden)

    def test_la_que_ya_esta_en_pago_no_se_toca_y_otra_compra_va_en_otra(self):
        orden = self.pedido_completo()
        lineas = orden.order_line.mapped(lambda linea: (linea.product_id.id, linea.product_uom_qty))
        self.env['dcasa.pago.validacion'].sudo().create({
            'conversacion_id': self.conv.id, 'partner_id': orden.partner_id.id, 'orden_id': orden.id})
        frenada = self.cotizar({'codigo': 'ZZ-MESA'})
        self.assertEqual((frenada['creada'], frenada['motivo'], frenada['estado']),
                         (False, 'ya_pago', 'comprobante_por_validar'))
        self.assertIn('compra_aparte=true', frenada['instruccion'])
        self.assertEqual(self.ordenes(), orden, 'ni la cambia ni arma otra en silencio')
        datos = self.cotizar({'codigo': 'ZZ-MESA'}, aparte=True)
        self.assertTrue(datos['creada'])
        self.assertFalse(datos['actualizada'])
        self.assertNotEqual(datos['cotizacion']['numero'], orden.name)
        self.assertEqual(len(self.ordenes()), 2)
        self.assertEqual(orden.order_line.mapped(lambda linea: (linea.product_id.id, linea.product_uom_qty)), lineas)


@tagged('post_install', '-at_install')
class TestUltimoAvisoYCancelacion(CierreCase):
    """1.8: a los 5 días, con UN último aviso antes."""

    def test_de_fabrica_5_dias_y_2_despues_de_la_fecha_de_pago(self):
        self.assertEqual((self.ajustes.cotizacion_dias_abierta, self.ajustes.cotizacion_dias_tras_fecha_pago),
                         (5, 2))
        self.assertEqual((COTIZACION_DIAS_ABIERTA, COTIZACION_DIAS_TRAS_FECHA_PAGO), (5, 2))
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        for campo in ('cotizacion_dias_abierta', 'cotizacion_dias_tras_fecha_pago'):
            self.assertIn(f'name="{campo}"', vista.arch)
            self.assertTrue(self.ajustes._fields[campo].tracking, 'cada cambio queda en el historial')
        self.assertIn('5', self.ajustes._fields['cotizacion_dias_abierta'].help)
        for malo in (-1, 16):
            with self.subTest(dias=malo), self.assertRaises(ValidationError):
                self.ajustes.cotizacion_dias_tras_fecha_pago = malo

    def test_su_ultimo_dia_sale_un_aviso_con_el_total_y_el_enlace_y_despues_se_cancela(self):
        orden = self.pedido_completo()
        total = dinero(orden.amount_total)      # el mismo formato que enlace_de_pago
        self.vencer(orden, dias=0)      # hoy es su último día
        self.assertEqual(self.cron(), 0, 'todavía no se cancela')
        (aviso,) = self.del_asistente(ENLACE)[-1:]
        texto = aviso.texto
        for dato in (orden.name, total, ENLACE, 'captura del comprobante', 'por si todavía lo desea'):
            self.assertIn(dato, texto)
        self.assertNotRegex(texto.lower(), PRESION)
        self.assertNotRegex(texto.lower(), TUTEO, 'de usted, siempre')
        self.assertEqual(aviso.estado_envio, 'por_enviar', 'sale con el cron de los envíos, como el asistente')
        self.assertEqual(orden.dcasa_aviso_cierre, 'enviado')
        self.assertTrue(self.avisos('📩'))
        self.assertFalse(self.conv.recordatorio_pago_en, 'sin otro recordatorio encima')
        self.assertIn(orden.state, ('draft', 'sent'))
        antes = len(self.del_asistente(ENLACE))
        self.cron()
        self.assertEqual(len(self.del_asistente(ENLACE)), antes, 'uno por cotización')
        # Al día siguiente (y tocada hace más de 12 h) se cancela sola, con su nota.
        self.vencer(orden, dias=1)
        self.assertEqual(self.cron(), 1)
        self.assertEqual(orden.state, 'cancel')
        self.assertIn('último aviso', self.notas(orden))

    def test_si_no_se_puede_avisar_todavia_espera_y_al_pasar_el_margen_se_cancela_sin_aviso(self):
        orden = self.pedido_completo()
        self.horario.return_value = False       # fuera del horario laboral
        self.vencer(orden, dias=1)
        self.cron()
        self.assertIn(orden.state, ('draft', 'sent'), 'le toca su aviso: no se cancela antes')
        self.assertFalse(self.del_asistente(orden.name))
        self.vencer(orden, dias=2)
        self.cron()
        self.assertEqual(orden.state, 'cancel')
        self.assertIn('no se pudo a tiempo', self.notas(orden))
        self.assertFalse(self.del_asistente(orden.name), 'tarde ya no se le escribe')

    def test_si_mando_un_archivo_despues_del_enlace_queda_retenida(self):
        orden = self.pedido_completo()
        self.archivo()
        self.vencer(orden, dias=3)
        self.assertEqual(self.cron(), 0)
        self.assertIn(orden.state, ('draft', 'sent'), 'puede estar pagada: no se cancela sola')
        self.assertEqual(orden.dcasa_aviso_cierre, 'retenida')
        self.assertTrue(self.avisos('🧾'))
        self.assertFalse(self.del_asistente('por si todavía lo desea'))
        datos = self.env['brian.herramientas'].with_user(self.gerente).ejecutar('cotizaciones_que_vencen', {})
        self.assertNotIn(orden.name, [c['numero'] for c in datos['datos']['cotizaciones']])

    def test_si_se_la_paso_a_una_vendedora_se_cancela_sin_aviso_con_el_motivo(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.salida('pasar_a_vendedora', {'motivo': 'Pregunta por un apartado'})
        self.vencer(orden, dias=0)
        self.cron()
        self.assertFalse(self.del_asistente(orden.name))
        self.vencer(orden, dias=1)
        self.assertEqual(self.cron(), 1)
        self.assertIn('Sin último aviso', self.notas(orden))
        self.assertIn('vendedora', self.notas(orden))

    def test_la_cotizacion_vieja_del_mismo_pedido_no_recibe_aviso(self):
        """S00022 y S00025: dos cotizaciones del asistente del mismo pedido. La vieja se cancela sin escribirle."""
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (vieja,) = self.ordenes()
        nueva = vieja.with_user(self.juan).sudo().copy({'origin': vieja.origin})
        self.vencer(vieja, dias=0)
        self.cron()
        self.assertFalse(self.del_asistente(vieja.name))
        self.vencer(vieja, dias=1)
        self.cron()
        self.assertEqual(vieja.state, 'cancel')
        self.assertIn('más nueva', self.notas(vieja))
        self.assertIn(nueva.state, ('draft', 'sent'))

    def test_la_de_una_vendedora_y_la_de_la_web_no_reciben_aviso(self):
        de_vendedora = self.cotizacion_de_una_vendedora('ZZ-MESA')
        self.vencer(de_vendedora, dias=0)
        self.cron()
        self.assertFalse(self.del_asistente(de_vendedora.name))
        self.assertFalse(de_vendedora.dcasa_aviso_cierre)


@tagged('post_install', '-at_install')
class TestElSeguimientoLlevaSuPedido(CierreCase):
    """Examen de Caleb (2027-01): el seguimiento llegaba sin su pedido («¿quiere que le preparemos su pedido?» a quien
    ya lo tenía armado). Ahora Odoo le manda al Worker el resumen de su cotización abierta, con sus propias cifras."""

    def test_sin_cotizacion_no_hay_pedido(self):
        self.assertEqual(self.conv._pedido_para_el_seguimiento(), {})

    def test_sin_el_envio_van_los_productos_sin_total(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        datos = self.conv._pedido_para_el_seguimiento()
        pedido = datos['texto']
        codigo = orden.order_line.product_id.product_tmpl_id.dcasa_codigo_publico
        self.assertTrue(codigo)
        self.assertEqual(datos['codigos'], [codigo], 'los códigos de sus productos: el Worker mira qué hay hoy')
        self.assertIn(orden.name, pedido)
        self.assertIn('1 × ', pedido)
        self.assertIn('todavía no hay total', pedido)
        self.assertNotIn('$', pedido, 'sin el envío no es el total: ninguna cifra')

    def test_con_el_envio_va_el_resumen_con_su_total(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sumar(self.costa)
        (orden,) = self.ordenes()
        pedido = self.conv._pedido_para_el_seguimiento()['texto']
        self.assertIn(f'Total: {dinero(orden.amount_total)}', pedido)
        self.assertIn('Todavía no se le ha dado con qué pagar', pedido)
        self.pedir_pago()
        self.assertIn('Ya se le dio con qué pagar', self.conv._pedido_para_el_seguimiento()['texto'])

    def test_la_de_una_persona_no_va(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.env.flush_all()
        self.env.cr.execute("UPDATE sale_order SET dcasa_origen = 'vendedora' WHERE id = %s", [orden.id])
        orden.invalidate_recordset(['dcasa_origen'])
        self.assertEqual(self.conv._pedido_para_el_seguimiento(), {})

    def test_el_pedido_viaja_al_worker(self):
        with patch.object(type(self.env['dcasa.juan.cliente']), '_llamar', return_value={'ok': True}) as llamada:
            self.env['dcasa.juan.cliente'].pedir_seguimiento(
                1, 'whatsapp_qr', '1', 1, pedido={'texto': 'Su pedido S1:\nTotal: $1.00', 'codigos': ['ZZ-SOFA']})
            contexto = llamada.call_args.args[2]['contexto']
            self.assertEqual((contexto['pedido'], contexto['pedido_codigos']),
                             ('Su pedido S1:\nTotal: $1.00', ['ZZ-SOFA']))
            self.env['dcasa.juan.cliente'].pedir_seguimiento(1, 'whatsapp_qr', '1', 1)
            self.assertNotIn('pedido', llamada.call_args.args[2]['contexto'])


@tagged('post_install', '-at_install')
class TestPedidoParaLaQuincena(CierreCase):
    """3.6: anotar la fecha, escribirle ese día y no cancelar antes."""

    def test_anota_la_fecha_y_no_se_cancela_antes(self):
        orden = self.pedido_completo()
        self.assertTrue(self.conv.recordatorio_pago_en)
        datos = self.anotar(dias=10)
        dia = hoy_en_panama() + timedelta(days=10)
        self.assertEqual((datos['estado'], datos['cotizacion'], datos['fecha']), ('anotada', orden.name,
                                                                               dia.isoformat()))
        self.assertEqual(orden.dcasa_fecha_pago_acordada, dia)
        self.assertEqual(orden.validity_date, dia + timedelta(days=COTIZACION_DIAS_TRAS_FECHA_PAGO))
        self.assertIn(datos['fecha_texto'], datos['frase_para_el_cliente'])
        self.assertIn(datos['total_texto'], datos['frase_para_el_cliente'])
        self.assertIn('pagado desde ya', datos['frase_para_el_cliente'], 'le ofrece pagar ya o ese día')
        self.assertNotRegex(datos['frase_para_el_cliente'].lower(), TUTEO)
        self.assertFalse(self.conv.recordatorio_pago_en, 'no le recuerda el pago antes de su fecha')
        self.assertTrue(self.avisos('📅'))
        # Otra vez el enlace antes de la fecha: tampoco hay recordatorio de los 75 minutos.
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'listo')
        self.assertFalse(self.conv.recordatorio_pago_en)
        # Pasan 6 días (más de los 5 de siempre): no se cancela ni se le escribe antes de su fecha.
        self.env.cr.execute("UPDATE sale_order SET create_date = create_date - interval '6 days', write_date = "
                            "write_date - interval '6 days' WHERE id = %s", [orden.id])
        self.env.invalidate_all()
        self.assertEqual(self.cron(), 0)
        self.assertIn(orden.state, ('draft', 'sent'))
        self.assertFalse(self.del_asistente('Como quedamos'))

    def test_ese_dia_le_escribe_con_el_total_y_el_enlace_y_dos_dias_despues_vence(self):
        orden = self.pedido_completo()
        self.anotar(dias=3)
        self.llega_el_dia(orden)
        self.assertEqual(self.cron(), 0)
        (mensaje,) = self.del_asistente('Como quedamos')
        for dato in (orden.name, self.conv.pago_enlace_total, ENLACE):
            self.assertIn(dato, mensaje.texto)
        self.assertNotRegex(mensaje.texto.lower(), PRESION)
        self.assertNotRegex(mensaje.texto.lower(), TUTEO)
        self.assertEqual(orden.dcasa_aviso_cierre, 'enviado')
        self.cron()
        self.assertEqual(len(self.del_asistente('Como quedamos')), 1, 'una sola vez')
        self.llega_el_dia(orden, dias_despues=COTIZACION_DIAS_TRAS_FECHA_PAGO)
        self.cron()
        self.assertIn(orden.state, ('draft', 'sent'), 'su último día válido: todavía no')
        self.llega_el_dia(orden, dias_despues=COTIZACION_DIAS_TRAS_FECHA_PAGO + 1)
        self.assertEqual(self.cron(), 1)
        self.assertEqual(orden.state, 'cancel')

    def test_con_los_dias_en_0_no_se_cancela_pero_ese_dia_igual_le_escribe(self):
        self.ajustes.cotizacion_dias_abierta = 0
        orden = self.pedido_completo()
        self.anotar(dias=3)
        self.llega_el_dia(orden)
        self.assertEqual(self.cron(), 0)
        self.assertTrue(self.del_asistente('Como quedamos'))

    def test_fechas_que_no_se_anotan(self):
        orden = self.pedido_completo()
        self.assertEqual(self.anotar(dias=0)['estado'], 'no_es_futura')
        self.assertEqual(self.anotar(dias=-2)['estado'], 'no_es_futura')
        self.assertEqual(self.anotar(dias=MAX_DIAS_FECHA_DE_PAGO + 1)['estado'], 'muy_lejos')
        self.assertIn('AAAA-MM-DD', self.error('anotar_fecha_de_pago', {'fecha': 'un día de estos'}))
        self.assertFalse(orden.dcasa_fecha_pago_acordada)
        self.assertEqual(self.anotar(fecha=(hoy_en_panama() + timedelta(days=5)).strftime('%d/%m/%Y'))['estado'],
                         'anotada', 'también DD/MM/AAAA')

    def test_el_dia_con_el_anio_mal_es_la_proxima_vez_que_cae(self):
        """Examen de Caleb (2027-01): «pago el 8 de enero» y el asistente anotó el 8 de enero de un año que ya pasó; la
        herramienta le contestaba «ya pasó» y él se lo repetía a la clienta. Ahora es la próxima vez que cae ese día."""
        orden = self.pedido_completo()
        dia = hoy_en_panama() + timedelta(days=9)
        try:
            el_anio_pasado = dia.replace(year=dia.year - 2)
        except ValueError:   # 29 de febrero
            el_anio_pasado = dia.replace(year=dia.year - 2, day=28)
            dia = dia.replace(day=28)
        datos = self.anotar(fecha=el_anio_pasado.isoformat())
        self.assertEqual((datos['estado'], datos['fecha']), ('anotada', dia.isoformat()))
        self.assertEqual(orden.dcasa_fecha_pago_acordada, dia)

    def test_proxima_vez(self):
        hoy, tope = date(2026, 12, 30), 31
        self.assertEqual(proxima_vez(date(2025, 1, 8), hoy, tope), date(2027, 1, 8), 'el año mal: el próximo 8')
        self.assertEqual(proxima_vez(date(2026, 1, 8), hoy, tope), date(2027, 1, 8))
        self.assertEqual(proxima_vez(date(2027, 1, 8), hoy, tope), date(2027, 1, 8), 'una fecha futura no se toca')
        self.assertEqual(proxima_vez(hoy, hoy, tope), hoy, 'hoy es hoy')
        self.assertEqual(proxima_vez(date(2026, 6, 15), hoy, tope), date(2026, 6, 15), 'muy lejos: se deja como llegó')
        self.assertEqual(proxima_vez(date(2024, 2, 29), date(2027, 2, 20), tope), date(2024, 2, 29))

    def test_sin_cotizacion_o_de_una_vendedora(self):
        self.assertEqual(self.anotar(dias=5)['estado'], 'anotada_sin_cotizacion')
        self.assertEqual(self.conv.escribirle_el, hoy_en_panama() + timedelta(days=5))
        de_vendedora = self.cotizacion_de_una_vendedora('ZZ-MESA')
        datos = self.anotar(dias=5)
        self.assertEqual(datos['estado'], 'de_una_persona')
        self.assertFalse(de_vendedora.dcasa_fecha_pago_acordada)
        self.assertTrue(self.avisos('📅'), 'queda anotado en el hilo para el equipo')


@tagged('post_install', '-at_install')
class TestCierrePorBrian(CierreCase):
    """Todo lleva MCP: ver y cambiar la fecha de pago, y los días de la cancelación."""

    def brian(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {})

    def test_las_herramientas_y_sus_permisos(self):
        de_gerencia = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        de_vendedora = {h['name'] for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertEqual(de_gerencia['ver_fecha_de_pago']['nivel'], 'lectura')
        self.assertEqual(de_gerencia['cambiar_fecha_de_pago']['nivel'], 'construccion')
        self.assertEqual(de_gerencia['cambiar_dias_de_cotizacion']['nivel'], 'sensible', 'cambia lo que reciben')
        self.assertIn('ver_fecha_de_pago', de_vendedora)
        self.assertNotIn('cambiar_dias_de_cotizacion', de_vendedora, 'los días los cambia Gerencia')

    def test_cambiar_los_dias_queda_en_ajustes(self):
        propuesta = self.brian(self.gerente, 'cambiar_dias_de_cotizacion', {'dias': 7, 'dias_tras_fecha_de_pago': 3})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        for dato in ('5 → 7', '2 → 3', 'último mensaje'):
            self.assertIn(dato, propuesta['resumen'], 'la tarjeta «¿Lo hago?» muestra lo de ahora y lo nuevo')
        self.assertEqual(self.ajustes.cotizacion_dias_abierta, 5, 'sin confirmar, no cambia nada')
        hecho = self.env['brian.herramientas'].with_user(self.gerente).confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_dias_de_cotizacion'))
        self.assertEqual((self.ajustes.cotizacion_dias_abierta, self.ajustes.cotizacion_dias_tras_fecha_pago), (7, 3))
        self.assertEqual(hecho['datos']['dias_que_queda_abierta'], 7)
        for malo in ({'dias': 61}, {'dias_tras_fecha_de_pago': 16}, {'dias': True}, {}):
            with self.subTest(argumentos=malo):
                self.assertFalse(self.brian(self.gerente, 'cambiar_dias_de_cotizacion', malo)['ok'])
        self.assertFalse(self.brian(self.vendedora, 'cambiar_dias_de_cotizacion', {'dias': 1})['ok'])
        self.assertEqual(self.ajustes.cotizacion_dias_abierta, 7)

    def test_ver_cambiar_y_quitar_la_fecha_de_pago(self):
        orden = self.pedido_completo()
        self.anotar(dias=10)
        visto = self.brian(self.gerente, 'ver_fecha_de_pago')
        self.assertTrue(visto['ok'], visto)
        fila = next(c for c in visto['datos']['cotizaciones'] if c['numero'] == orden.name)
        dia = hoy_en_panama() + timedelta(days=10)
        self.assertEqual(fila['fecha_de_pago'], dia.strftime('%d/%m/%Y'))
        nuevo = hoy_en_panama() + timedelta(days=20)
        hecho = self.brian(self.gerente, 'cambiar_fecha_de_pago', {'cotizacion': orden.name.lower(),
                                                                   'fecha': nuevo.isoformat()})
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(orden.dcasa_fecha_pago_acordada, nuevo)
        self.assertEqual(orden.validity_date, nuevo + timedelta(days=COTIZACION_DIAS_TRAS_FECHA_PAGO))
        hecho = self.brian(self.gerente, 'cambiar_fecha_de_pago', {'cotizacion': orden.name, 'quitar': True})
        self.assertTrue(hecho['ok'], hecho)
        self.assertFalse(orden.dcasa_fecha_pago_acordada)
        self.assertEqual(orden.validity_date, hoy_en_panama() + timedelta(days=COTIZACION_DIAS_ABIERTA))
        for malo in ({'cotizacion': orden.name, 'fecha': 'ayer'},
                     {'cotizacion': orden.name, 'fecha': hoy_en_panama().isoformat()},
                     {'cotizacion': 'S99999', 'fecha': nuevo.isoformat()}):
            with self.subTest(argumentos=malo):
                self.assertFalse(self.brian(self.gerente, 'cambiar_fecha_de_pago', malo)['ok'])
        de_vendedora = self.cotizacion_de_una_vendedora('ZZ-MESA')
        self.assertFalse(self.brian(self.gerente, 'cambiar_fecha_de_pago', {
            'cotizacion': de_vendedora.name, 'fecha': nuevo.isoformat()})['ok'], 'solo las del asistente')
