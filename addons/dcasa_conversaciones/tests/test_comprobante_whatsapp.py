"""El comprobante de pago por WhatsApp también cuando el pago no pasó por «✅ Pago correcto» (el dueño, 2026-12-10:
«desde el último despliegue el bot no está enviando facturas»).

Producción, 2026-12-10: la clienta pagó la cotización S00065, el asistente la cambió por S00066 (otra talla) y el aviso
del comprobante se quedó pegado a la cancelada. El equipo facturó y cobró a mano y la clienta nunca recibió su
comprobante. Lo que NO debe pasar: que se quede sin comprobante, que le llegue dos veces, o que le llegue el de una
factura vieja o importada. Datos inventados.
"""
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..models import adjuntos as A
from ..models import comprobante_whatsapp as CW
from ..models.comprobante_whatsapp import CLAVE_DESDE, MAX_INTENTOS
from ..models.mensaje import CLAVE_SISTEMA
from ..models.sale_origen import hoy_en_panama
from .test_cotizacion_automatica import PDF_DE_PRUEBA
from .test_pago_validacion import PagoCase

LOG_COMPROBANTE = 'odoo.addons.dcasa_conversaciones.models.comprobante_whatsapp'
LOG_CONVERSACION = 'odoo.addons.dcasa_conversaciones.models.conversacion'
RUTA_RETENIDO = 'odoo.addons.dcasa_invoice.models.account_move.AccountMove._dcasa_fe_retenido'


class ComprobanteCase(PagoCase):

    def setUp(self):
        super().setUp()
        self.Factura = self.env['account.move']

    # -- armar el caso -----------------------------------------------------------------------------------------

    def facturar_y_cobrar_a_mano(self, orden, cobrar=True):
        """Lo que hace una persona sin «Pago correcto»: confirma, factura, publica y registra el pago."""
        orden = orden.sudo()
        if orden.state in ('draft', 'sent'):
            orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        if cobrar:
            self.cobrar(factura)
        return factura

    def cobrar(self, factura):
        diario = self.env['account.journal'].sudo().search([('type', 'in', ('bank', 'cash'))], limit=1)
        self.env['account.payment.register'].sudo().with_context(
            active_model='account.move', active_ids=factura.ids).create({'journal_id': diario.id})._create_payments()
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))

    def hace(self, registros, minutos):
        """Se crearon hace ``minutos`` (de la hora de verdad: la de la transacción de la prueba puede ser de antes)."""
        if registros:
            self.env.cr.execute(f'UPDATE {registros._table} SET create_date = %s WHERE id IN %s',
                                [fields.Datetime.now() - timedelta(minutes=minutos), tuple(registros.ids)])
            registros.invalidate_recordset(['create_date'])

    def hace_rato(self, factura, minutos=5):
        """La factura se creó y se cobró hace unos minutos (el mantenimiento le da 2, desde el pago, a la persona que
        la manda a mano)."""
        self.hace(factura, minutos)
        self.pagada_hace(factura, minutos)

    def pagada_hace(self, factura, minutos):
        """El pago (su conciliación y el pago mismo) entró hace unos minutos."""
        por_cobrar = factura.sudo().line_ids.filtered(lambda ln: ln.account_id.account_type == 'asset_receivable')
        self.hace(por_cobrar.matched_debit_ids | por_cobrar.matched_credit_ids, minutos)
        self.hace(factura.sudo().matched_payment_ids, minutos)

    def desde_ayer(self):
        self.env['ir.config_parameter'].sudo().set_param(
            CLAVE_DESDE, fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=1)))

    def comprobantes(self, conv=None):
        return self.mensajes_del_bot(conv).filtered(
            lambda m: m.adjunto_ids and 'comprobante de pago' in (m.texto or ''))


@tagged('post_install', '-at_install')
class TestComprobantePorWhatsapp(ComprobanteCase):

    # -- «Pago correcto» ----------------------------------------------------------------------------------------

    def test_la_cotizacion_cancelada_y_reemplazada_se_valida_en_la_nueva(self):
        vieja = self.cotizacion(envio=False)
        validacion = self.traspaso()
        self.assertEqual(validacion.orden_id, vieja)
        vieja.sudo()._action_cancel()
        self.cotizar({'codigo': 'ZZ-SOFA'})     # el asistente arma la que la reemplaza (otra talla, mismo total)
        nueva = self.ordenes()[-1]
        self.assertNotEqual(nueva, vieja)
        self.assertIn(nueva.state, ('draft', 'sent'))
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertIn(f'{vieja.name} se había cancelado: validé la que la reemplazó, {nueva.name}', r['texto'])
        self.assertEqual(validacion.orden_id, nueva)
        self.assertEqual(nueva.state, 'sale')
        self.assertEqual(vieja.state, 'cancel', 'la cancelada no revive')
        (factura,) = self.facturas(nueva)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(len(self.comprobantes()), 1)

    def test_si_ya_la_cobraron_a_mano_pago_correcto_le_manda_el_comprobante(self):
        orden = self.cotizacion(envio=False)
        validacion = self.traspaso()
        factura = self.facturar_y_cobrar_a_mano(orden)
        self.assertFalse(self.comprobantes(), 'a mano no salía nada')
        r = self.tocar(validacion)
        self.assertTrue(r['repetido'])
        self.assertIn('no repetí nada', r['texto'])
        self.assertIn('Le mandé su comprobante por WhatsApp', r['texto'])
        self.assertEqual(len(self.facturas(orden)), 1, 'no hizo otra factura')
        self.assertEqual(len(self.facturas(orden).matched_payment_ids), 1, 'ni otro cobro')
        self.assertEqual(len(self.comprobantes()), 1)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_pago_correcto_marca_la_factura_y_el_mantenimiento_no_la_repite(self):
        self.configurar_worker()
        self.desde_ayer()
        self.cotizacion(envio=False)
        validacion = self.traspaso()
        self.assertTrue(self.tocar(validacion)['ok'])
        self.hace_rato(validacion.factura_id)
        self.assertEqual(validacion.factura_id.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertEqual(len(self.comprobantes()), 1, 'un solo comprobante')

    # -- El mantenimiento ---------------------------------------------------------------------------------------

    def test_el_mantenimiento_manda_el_comprobante_de_una_factura_cobrada_a_mano(self):
        self.configurar_worker()
        self.desde_ayer()
        orden = self.cotizacion(envio=False)
        factura = self.facturar_y_cobrar_a_mano(orden)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'le da 2 minutos a la persona')
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        (mensaje,) = self.comprobantes()
        self.assertIn(f'comprobante de pago del pedido {orden.name}', mensaje.texto)
        self.assertEqual(mensaje.adjunto_ids.mimetype, 'application/pdf')
        self.assertEqual(mensaje.estado_envio, 'por_enviar')
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        # También por Brian y el MCP.
        self.assertEqual(self.env['brian.herramientas'].sudo()._b_resumen_factura(factura)['comprobante_por_whatsapp'],
                         'enviado')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'una sola vez')
        self.assertEqual(len(self.comprobantes()), 1)

    # -- La factura electrónica de la DGI (dcasa_fe_pa) ---------------------------------------------------------

    def test_pago_correcto_espera_la_autorizacion_de_la_dgi_y_el_mantenimiento_lo_manda(self):
        """Con la FE encendida, «Pago correcto» no manda el comprobante sin CUFE: lo deja al mantenimiento, que lo
        manda cuando la DGI la autoriza (una sola vez y sin marcarla «No se pudo» mientras espera)."""
        self.configurar_worker()
        self.desde_ayer()
        self.cotizacion(envio=False)
        validacion = self.traspaso()
        with patch(RUTA_RETENIDO, return_value=True):
            r = self.tocar(validacion)
            self.assertTrue(r['ok'], r)
            self.assertIn('sale solo por WhatsApp en unos minutos, cuando la DGI autorice', r['texto'])
            factura = validacion.factura_id
            self.assertFalse(factura.dcasa_comprobante_wa)
            self.hace_rato(factura)
            self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
            self.assertFalse(factura.dcasa_comprobante_wa, 'esperar no es «No se pudo»')
            self.assertFalse(self.comprobantes())
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        self.assertEqual(len(self.comprobantes()), 1)

    def test_la_primera_vuelta_solo_anota_desde_cuando(self):
        self.configurar_worker()
        Param = self.env['ir.config_parameter'].sudo()
        Param.set_param(CLAVE_DESDE, False)
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertTrue(Param.get_param(CLAVE_DESDE), 'anotó desde cuándo')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0,
                         'una factura de antes de esto nunca le escribe a nadie')
        self.assertFalse(self.comprobantes())

    def test_una_factura_de_fecha_vieja_no_le_escribe_a_nadie(self):
        # Una importación del historial crea facturas hoy, pero con su fecha de entonces.
        self.configurar_worker()
        self.desde_ayer()
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        # Publicada, Odoo no deja cambiarle la fecha: se pone directo, como la dejaría la importación.
        self.env.cr.execute('UPDATE account_move SET invoice_date = %s WHERE id = %s',
                            [fields.Date.context_today(factura) - timedelta(days=30), factura.id])
        factura.invalidate_recordset(['invoice_date'])
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())

    def test_un_texto_que_solo_nombra_la_factura_no_es_su_comprobante(self):
        # Revisión del 2026-12-10: decir el número no le manda el documento; solo cuenta el PDF que salió.
        self.configurar_worker()
        self.desde_ayer()
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        mensaje = self.conv._dcasa_escribir_como_asistente(f'Le envío el documento de su compra: Comprobante de '
                                                           f'pago {factura.name}.')
        self.hace_rato(factura)
        self.hace(mensaje, 1)                                      # después del pago
        self.assertFalse(factura._dcasa_comprobante_ya_en_el_chat(self.conv))
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        (comprobante,) = self.comprobantes()
        self.assertEqual(comprobante.adjunto_ids.mimetype, 'application/pdf')
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_a_quien_pidio_no_contactar_no_se_le_escribe(self):
        self.configurar_worker()
        self.desde_ayer()
        orden = self.cotizacion(envio=False)
        factura = self.facturar_y_cobrar_a_mano(orden)
        orden.partner_id.sudo().dcasa_no_contactar = True
        self.hace_rato(factura)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertFalse(self.comprobantes())
        self.assertEqual(factura.dcasa_comprobante_wa, 'no_se_pudo')
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'no lo vuelve a intentar')
        self.assertTrue(self.env['brian.herramientas'].sudo()._b_resumen_factura(factura)[
            'comprobante_por_whatsapp'].startswith('no se pudo: '), 'Brian y el MCP dicen por qué')


@tagged('post_install', '-at_install')
class TestLaQueReemplazaALaCancelada(ComprobanteCase):
    """Revisiones del 2026-12-10: «Pago correcto» con la cotización cancelada NO valida cualquier venta abierta de la
    clienta. Sigue sola solo la que la reemplazó (misma clienta, de después, de hasta un día después del comprobante y
    abierta) y por el mismo total. Si el total no cuadra no cobra nada por más veces que se toque (un doble toque, un
    aviso de Telegram repetido, Caja y Gerencia a la vez): se acepta solo con su número, «✅ Sí, es de S…» en Telegram
    o Brian con ``venta=S…``."""

    def cancelada_y_otra(self, codigo='ZZ-MESA'):
        vieja = self.cotizacion(envio=False)                       # sofá: $856.00
        validacion = self.traspaso()
        vieja.sudo()._action_cancel()
        self.cotizar({'codigo': codigo})
        nueva = self.ordenes()[-1]
        self.assertNotEqual(nueva, vieja)
        return validacion, vieja, nueva

    def sin_mirar_la_de_una_persona(self):
        """Dos abiertas como antes del 2026-12-24: hoy el asistente no arma otra al lado de la de una persona."""
        return patch.object(type(self.env['brian.herramientas']), '_j_cotizacion_de_una_persona',
                            lambda herramientas, conv: herramientas.env['sale.order'])

    def aviso_de_caja(self, validacion):
        return next(s for s in validacion._salidas() if s['chat'] == '5551001')

    def sin_cobrar_nada(self, validacion, vieja, *ordenes):
        self.assertEqual((validacion.estado, validacion.orden_id), ('pendiente', vieja), 'sigue con la cancelada')
        for orden in ordenes:
            self.assertIn(orden.state, ('draft', 'sent'), 'no se confirmó nada')
            self.assertFalse(self.facturas(orden), 'ni se facturó ni se cobró')
        self.assertFalse(self.comprobantes())

    def test_otra_venta_por_otro_total_no_se_cobra_por_mas_que_se_toque(self):
        validacion, vieja, nueva = self.cancelada_y_otra()          # mesa: otro total
        salida = self.aviso_de_caja(validacion)
        self.api.reset_mock()
        r = self.tocar(validacion)
        self.assertFalse(r['ok'], r)
        self.assertEqual(r['estado'], 'pendiente')
        for frase in (f'No validé nada: {vieja.name} se canceló', f'{nueva.name}, es por $96.30',
                      'no cuadra con los $856.00', f'toca «✅ Sí, es de {nueva.name}» en el aviso de Telegram',
                      f'«el pago de {nueva.name} está bien»', f'se factura y se cobra {nueva.name} por $96.30',
                      '«✅ Pago correcto» sola no la cobra'):
            self.assertIn(frase, r['texto'])
        self.sin_cobrar_nada(validacion, vieja, nueva)
        # En el aviso de quien cobra, «✅ Sí, es de S…» (con el comprobante y ESA venta) va donde estaba «✅ Pago
        # correcto»; en el de la vendedora, que no cobra, no hay botones de pago.
        editados = [c for c in self.api.call_args_list if c.args[0] == 'editMessageText']
        self.assertEqual(len(editados), 2)
        self.assertTrue(all('No validé nada' in c.args[1]['text'] for c in editados))
        (a_caja,) = [c for c in editados if c.args[1]['chat_id'] == '5551001']
        teclado = str(a_caja.args[1]['reply_markup'])
        self.assertIn(f"'✅ Sí, es de {nueva.name}'", teclado)
        self.assertIn(f'juan:r:{validacion.id}:{nueva.id}', teclado)
        self.assertNotIn(f'juan:p:{validacion.id}', teclado)
        self.assertIn(f'juan:n:{validacion.id}', teclado, '«❌ No llegó» sigue')
        self.assertIn('No validé nada', self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso')
                      .sorted('id')[-1].texto)
        # El doble toque, el mismo «✅ Pago correcto» de Telegram dos veces y Brian sin decir la venta: nada.
        self.assertFalse(self.tocar(validacion)['ok'])
        for _vez in range(2):
            self.Enlace._procesar_update(self.pulsar(f'juan:p:{validacion.id}', message_id=salida['id'],
                                                     teclado=salida['botones']))
        Brian = self.env['brian.herramientas'].with_user(self.caja)
        hecho = Brian.confirmar(Brian.ejecutar('validar_pago_y_facturar', {'conversacion': self.conv.id},
                                               canal='mcp')['accion_id'])
        self.assertEqual(hecho['datos']['estado'], 'pendiente', hecho)
        self.sin_cobrar_nada(validacion, vieja, nueva)

    def test_desde_telegram_si_es_de_la_nueva_se_cobra_esa_una_sola_vez(self):
        validacion, vieja, nueva = self.cancelada_y_otra()
        salida = self.aviso_de_caja(validacion)
        self.tocar(validacion)                                     # el aviso dice cuál y trae su botón
        self.api.reset_mock()
        self.enviar.reset_mock()
        dato = f'juan:r:{validacion.id}:{nueva.id}'
        self.Enlace._procesar_update(self.pulsar(dato, message_id=salida['id'],
                                                 teclado=[[validacion._boton_reemplazo(nueva)]]))
        self.assertEqual((validacion.estado, validacion.origen, validacion.orden_id), ('pagado', 'telegram', nueva))
        self.assertIn(f'{vieja.name} se había cancelado: validé la que la reemplazó, {nueva.name}',
                      validacion.resultado)
        (factura,) = self.facturas(nueva)
        self.assertAlmostEqual(factura.amount_total, 96.30, places=2)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(vieja.state, 'cancel', 'la cancelada no revive')
        self.assertEqual(len(self.comprobantes()), 1)
        quitar = [c for c in self.api.call_args_list if c.args[0] == 'editMessageReplyMarkup']
        self.assertNotIn('juan:r:', str(quitar[0].args[1]['reply_markup']), 'el botón se quita al tocarlo')
        self.assertFalse(self.avisos_a('5551001'), 'contesta editando el aviso')
        # Tocado otra vez (Telegram tardó en quitarlo o repitió el aviso): ya está pagado, no cobra otra vez.
        self.Enlace._procesar_update(self.pulsar(dato, message_id=salida['id']))
        self.assertIn('no repetí nada', self.avisos_a('5551001')[-1].args[1])
        self.assertEqual(len(self.facturas(nueva)), 1)
        self.assertEqual(len(self.facturas(nueva).matched_payment_ids), 1, 'un solo cobro')
        self.assertEqual(len(self.comprobantes()), 1)

    def test_el_boton_no_cobra_una_venta_que_no_la_reemplaza(self):
        antes = self.cotizacion_de_una_vendedora('ZZ-MESA')        # de la misma clienta, pero ya estaba
        self.startPatcher(self.sin_mirar_la_de_una_persona())
        vieja = self.cotizacion(envio=False)
        validacion = self.traspaso()
        validacion.sudo().orden_id = vieja                         # con dos abiertas, el aviso no sabía cuál
        vieja.sudo()._action_cancel()
        self.cotizar({'codigo': 'ZZ-MESA'})
        nueva = self.ordenes()[-1]
        self.assertNotIn(nueva, antes | vieja)
        otra_clienta = self.env['res.partner'].sudo().create({'name': 'Clienta Distinta Inventada'})
        ajena = self.env['sale.order'].sudo().create({'partner_id': otra_clienta.id, 'order_line': [(0, 0, {
            'product_id': nueva.order_line.product_id[:1].id, 'product_uom_qty': 1})]})
        casos = [(antes.id, f'{antes.name} no se creó después de {vieja.name}'),
                 (ajena.id, f'{ajena.name} es de otra clienta'),
                 (ajena.id + 1000, 'esa venta ya no existe')]
        for orden_id, por_que in casos:
            self.Enlace._procesar_update(self.pulsar(f'juan:r:{validacion.id}:{orden_id}'))
            respuesta = self.avisos_a('5551001')[-1].args[1]
            self.assertTrue(respuesta.startswith('No se hizo nada: No validé nada'), respuesta)
            self.assertIn(por_que, respuesta)
        nueva.sudo()._action_cancel()                              # la que sí la reemplazaba, cancelada después
        self.Enlace._procesar_update(self.pulsar(f'juan:r:{validacion.id}:{nueva.id}'))
        self.assertIn(f'{nueva.name} ya no está abierta', self.avisos_a('5551001')[-1].args[1])
        self.sin_cobrar_nada(validacion, vieja, antes, ajena)
        self.assertFalse(self.facturas(nueva))

    def test_una_de_mas_de_un_dia_despues_del_comprobante_no_la_reemplaza(self):
        validacion, vieja, nueva = self.cancelada_y_otra('ZZ-SOFA')  # mismo total: dentro del día la seguiría
        self.env.cr.execute('UPDATE dcasa_pago_validacion SET create_date = %s WHERE id = %s',
                            [nueva.create_date - timedelta(hours=25), validacion.id])
        validacion.invalidate_recordset(['create_date'])
        self.assertFalse(validacion._la_que_la_reemplazo()[0])
        with self.assertRaisesRegex(UserError, 'está cancelada'):
            self.tocar(validacion)
        # Ni con su número: por el botón ni por Brian.
        salida = self.aviso_de_caja(validacion)
        self.Enlace._procesar_update(self.pulsar(f'juan:r:{validacion.id}:{nueva.id}', message_id=salida['id']))
        self.assertIn('se creó más de un día después del comprobante', self.avisos_a('5551001')[-1].args[1])
        Brian = self.env['brian.herramientas'].with_user(self.caja)
        respuesta = Brian.ejecutar('validar_pago_y_facturar', {'venta': nueva.name}, canal='mcp')
        for frase in (f'es de {vieja.name}, que se canceló, y {nueva.name} no puede ser la que la reemplazó',
                      'más de un día después del comprobante', 'Al confirmar NO se factura ni se cobra nada'):
            self.assertIn(frase, respuesta['resumen'])
        hecho = Brian.confirmar(respuesta['accion_id'])
        self.assertFalse(hecho['ok'], hecho)
        self.assertIn('más de un día después del comprobante', hecho['error'])
        self.sin_cobrar_nada(validacion, vieja, nueva)

    def test_si_falla_al_cobrar_no_queda_nada_a_medias(self):
        validacion, vieja, nueva = self.cancelada_y_otra('ZZ-SOFA')  # mismo total: la sigue
        Asistente = type(self.env['account.payment.register'])
        with patch.object(Asistente, '_create_payments', side_effect=UserError('El banco no contestó.')), \
                self.assertRaisesRegex(UserError, 'El banco no contestó'):
            self.tocar(validacion)
        # Ya había confirmado la venta y publicado la factura: todo eso se deshizo.
        self.sin_cobrar_nada(validacion, vieja, nueva)
        cliente = nueva.partner_id.commercial_partner_id
        self.assertFalse(self.env['account.move'].sudo().search([
            ('commercial_partner_id', '=', cliente.id), ('move_type', '=', 'out_invoice')]), 'ni una en borrador')
        self.assertFalse(self.env['account.payment'].sudo().search([('partner_id', 'child_of', cliente.id)]))
        # Arreglado el problema, se valida bien y una sola vez.
        r = self.tocar(validacion)
        self.assertTrue(r['ok'], r)
        self.assertEqual((validacion.estado, validacion.orden_id), ('pagado', nueva))
        self.assertEqual(len(self.facturas(nueva)), 1)

    def test_una_venta_de_antes_de_la_cancelada_no_la_reemplaza(self):
        antes = self.cotizacion_de_una_vendedora('ZZ-SOFA')         # mismo total, pero ya estaba
        self.startPatcher(self.sin_mirar_la_de_una_persona())
        vieja = self.cotizacion(envio=False)
        validacion = self.traspaso()
        validacion.sudo().orden_id = vieja                         # con dos abiertas, el aviso no sabía cuál
        vieja.sudo()._action_cancel()
        self.assertEqual(self.env['dcasa.pago.validacion']._orden_probable(self.conv)[0], antes)
        with self.assertRaisesRegex(UserError, 'está cancelada'):
            self.tocar(validacion)
        self.assertIn(antes.state, ('draft', 'sent'))
        self.assertFalse(self.facturas(antes))

    def test_por_brian_sin_decir_la_nueva_no_la_cobra_salvo_que_cuadre_el_monto(self):
        validacion, vieja, nueva = self.cancelada_y_otra()
        Brian = self.env['brian.herramientas'].with_user(self.caja)
        # Sin monto: la tarjeta dice que no cuadra, que no se hará nada y cómo aceptarla; confirmada, no factura.
        for _vez in range(2):
            respuesta = Brian.ejecutar('validar_pago_y_facturar', {'venta': vieja.name}, canal='mcp')
            self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
            for frase in (f'{vieja.name} se canceló y la que parece reemplazarla, {nueva.name}',
                          'Al confirmar NO se factura ni se cobra nada',
                          f'pide «el pago de {nueva.name} está bien» (validar_pago_y_facturar con venta={nueva.name})',
                          f'se factura y se cobra {nueva.name} por $96.30'):
                self.assertIn(frase, respuesta['resumen'])
            hecho = Brian.confirmar(respuesta['accion_id'])
            self.assertIn('No validé nada', hecho['datos']['mensaje'])
            self.assertEqual(hecho['datos']['estado'], 'pendiente')
            self.sin_cobrar_nada(validacion, vieja, nueva)
        # Con el monto que dijo (el total de la nueva) la sigue, y la tarjeta la nombra.
        respuesta = Brian.ejecutar('validar_pago_y_facturar',
                                   {'conversacion': self.conv.id, 'monto': nueva.amount_total}, canal='mcp')
        self.assertIn(f'{vieja.name} se canceló: se valida la que la reemplazó, {nueva.name}.', respuesta['resumen'])
        self.assertIn(f'Validar el pago de {nueva.name}', respuesta['resumen'])
        hecho = Brian.confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(hecho['datos']['venta'], nueva.name)
        self.assertEqual((validacion.estado, validacion.origen, validacion.orden_id), ('pagado', 'brian', nueva))
        self.assertEqual(len(self.facturas(nueva)), 1)

    def test_por_brian_nombrando_la_nueva_se_cobra_esa_y_la_tarjeta_lo_dice(self):
        validacion, vieja, nueva = self.cancelada_y_otra()          # otro total: solo con su número
        Brian = self.env['brian.herramientas'].with_user(self.caja)
        respuesta = Brian.ejecutar('validar_pago_y_facturar', {'venta': nueva.name}, canal='mcp')
        self.assertTrue(respuesta['requiere_confirmacion'], respuesta)
        for frase in (f'El comprobante que espera era de {vieja.name}, que se canceló: se valida {nueva.name} en su '
                      'lugar.', f'Validar el pago de {nueva.name}', '• Se facturan $96.30.',
                      '• Registrar el pago de $96.30 por Yappy.'):
            self.assertIn(frase, respuesta['resumen'])
        self.assertEqual(validacion.estado, 'pendiente', 'la tarjeta no hace nada')
        hecho = Brian.confirmar(respuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(hecho['datos']['venta'], nueva.name)
        self.assertEqual((validacion.estado, validacion.origen, validacion.orden_id), ('pagado', 'brian', nueva))
        (factura,) = self.facturas(nueva)
        self.assertAlmostEqual(factura.amount_total, 96.30, places=2)
        self.assertEqual(len(self.comprobantes()), 1)
        self.assertEqual(vieja.state, 'cancel')


@tagged('post_install', '-at_install')
class TestComprobanteDespuesDelPago(ComprobanteCase):
    """Revisión del 2026-12-10: cuenta como «ya lo tiene» solo lo que salió DESPUÉS del pago, la espera es desde el
    último pago y un error se reintenta pocas veces sin tapar a las demás facturas."""

    def setUp(self):
        super().setUp()
        self.configurar_worker()
        self.desde_ayer()

    def pdf_en_el_chat(self, factura):
        """Una persona le mandó el PDF de la factura por el chat (a mano, por la pantalla o por Brian)."""
        mensaje = self.conv._dcasa_escribir_como_asistente('Aquí tiene su documento.')
        adjunto = self.env['ir.attachment'].sudo().create({
            'name': A.nombre_seguro(f'Comprobante de pago {factura.name}.pdf'), 'raw': b'%PDF-1.4 prueba',
            'mimetype': 'application/pdf', 'res_model': 'dcasa.mensaje', 'res_id': mensaje.id})
        mensaje.with_context(**{CLAVE_SISTEMA: True}).sudo().write({'adjunto_ids': [(4, adjunto.id)]})
        return mensaje

    def test_la_copia_de_la_factura_sin_pagar_no_cuenta_como_su_comprobante(self):
        orden = self.cotizacion(envio=False)
        factura = self.facturar_y_cobrar_a_mano(orden, cobrar=False)
        copia = self.conv._dcasa_escribir_como_asistente(f'Le envío su factura {factura.name}.')
        self.cobrar(factura)
        self.hace(factura, 20)
        self.hace(copia, 10)                                       # se la mandaron sin pagar
        self.pagada_hace(factura, 5)                               # y pagó después
        self.assertFalse(factura._dcasa_comprobante_ya_en_el_chat(self.conv))
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        (mensaje,) = self.comprobantes()
        self.assertIn(f'comprobante de pago del pedido {orden.name}', mensaje.texto)

    def test_el_pdf_con_su_numero_despues_del_pago_si_cuenta(self):
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        mensaje = self.pdf_en_el_chat(factura)
        self.assertEqual(mensaje.estado_envio, 'por_enviar')
        self.assertTrue(factura._dcasa_comprobante_ya_en_el_chat(self.conv))
        self.hace_rato(factura)
        self.hace(mensaje, 1)                                      # después del pago
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')
        self.assertFalse(self.comprobantes())

    def test_un_pdf_que_no_se_pudo_enviar_no_cuenta(self):
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        mensaje = self.pdf_en_el_chat(factura)
        mensaje.with_context(**{CLAVE_SISTEMA: True}).sudo().write({
            'estado_envio': 'fallido', 'error_envio': 'El número no tiene WhatsApp (dato inventado).'})
        self.hace_rato(factura)
        self.hace(mensaje, 1)                                      # después del pago, pero no le llegó
        self.assertFalse(factura._dcasa_comprobante_ya_en_el_chat(self.conv))
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        self.assertEqual(len(self.comprobantes()), 1)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_ayer_y_hoy_son_los_de_panama(self):
        # Las 10:30 p. m. del 10 en Panamá ya son el 11 en UTC.
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 11, 3, 30)):
            self.assertEqual(hoy_en_panama(), date(2026, 12, 10))
        # El mantenimiento cuenta «ayer» con el día de Panamá, no con la zona del usuario que lo corre.
        panama = date(2026, 11, 20)                                # lejos de la fecha de la máquina
        de_ayer = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.cotizar({'codigo': 'ZZ-MESA'}, aparte=True)
        de_antier = self.facturar_y_cobrar_a_mano(self.ordenes()[-1])
        for factura, dia in ((de_ayer, panama - timedelta(days=1)), (de_antier, panama - timedelta(days=2))):
            self.env.cr.execute('UPDATE account_move SET invoice_date = %s WHERE id = %s', [dia, factura.id])
            factura.invalidate_recordset(['invoice_date'])
            self.hace_rato(factura)
        en_otra_zona = self.Factura.with_context(tz='Pacific/Kiritimati')
        with patch.object(CW, 'hoy_en_panama', return_value=panama):
            self.assertEqual(en_otra_zona._dcasa_cron_comprobantes_por_whatsapp(), 1)
        self.assertEqual(de_ayer.dcasa_comprobante_wa, 'enviado')
        self.assertFalse(de_antier.dcasa_comprobante_wa, 'la de antier ya no es nueva')

    def test_la_espera_cuenta_desde_el_ultimo_pago(self):
        factura = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.hace(factura, 30)
        self.pagada_hace(factura, 0)                               # factura de hace rato, cobrada ahora
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0, 'le da 2 minutos a la persona')
        self.assertFalse(factura.dcasa_comprobante_wa)
        self.pagada_hace(factura, 5)
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1)
        self.assertEqual(factura.dcasa_comprobante_wa, 'enviado')

    def test_un_error_se_reintenta_pocas_veces_y_no_tapa_a_las_demas(self):
        mala = self.facturar_y_cobrar_a_mano(self.cotizacion(envio=False))
        self.cotizar({'codigo': 'ZZ-MESA'}, aparte=True)
        buena = self.facturar_y_cobrar_a_mano(self.ordenes()[-1])
        self.hace_rato(mala)
        self.hace_rato(buena)

        def armar_pdf(*argumentos, **nombrados):
            ids = nombrados.get('res_ids') or (argumentos[1] if len(argumentos) > 1 else [])
            if mala.id in ids:
                raise RuntimeError('el servidor de PDF no contestó')
            return PDF_DE_PRUEBA
        self.pdf.side_effect = armar_pdf
        with mute_logger(LOG_COMPROBANTE):
            self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 1, 'la buena sale igual')
            self.assertEqual(buena.dcasa_comprobante_wa, 'enviado')
            for intento in range(1, MAX_INTENTOS):
                self.assertFalse(mala.dcasa_comprobante_wa, 'un error se vuelve a intentar')
                self.assertEqual(mala.dcasa_comprobante_wa_intentos, intento)
                self.assertIn('el servidor de PDF no contestó', mala.dcasa_comprobante_wa_motivo)
                self.assertTrue(self.env['brian.herramientas'].sudo()._b_resumen_factura(mala)[
                    'comprobante_por_whatsapp'].startswith('todavía no; se reintenta solo: '), 'Brian y el MCP')
                self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertEqual(mala.dcasa_comprobante_wa, 'no_se_pudo', 'al tercer intento se rinde')
        self.assertEqual(mala.dcasa_comprobante_wa_intentos, MAX_INTENTOS)
        self.assertIn('RuntimeError: el servidor de PDF no contestó', mala.dcasa_comprobante_wa_motivo)
        self.assertIn('el servidor de PDF no contestó', mala.message_ids[0].body)
        llamadas = self.pdf.call_count
        self.assertEqual(self.Factura._dcasa_cron_comprobantes_por_whatsapp(), 0)
        self.assertEqual(self.pdf.call_count, llamadas, 'ya no lo intenta')
        self.assertEqual(len(self.comprobantes()), 1, 'solo el de la buena')

    def test_si_fallan_los_comprobantes_el_mantenimiento_sigue(self):
        Mensaje = type(self.env['dcasa.mensaje'])
        programados = MagicMock(return_value=0)
        with patch.object(type(self.Factura), '_dcasa_cron_comprobantes_por_whatsapp',
                          side_effect=RuntimeError('algo raro'), autospec=True), \
                patch.object(Mensaje, '_cron_enviar_programados', programados), mute_logger(LOG_CONVERSACION):
            self.env['dcasa.conversacion']._cron_mantenimiento()
        programados.assert_called_once()
