"""«Listo en bodega» y la escalera del envío (así en el origen, 19 dic 2026).

El caso: una venta pagada a domicilio que Gerencia validó en bodega al facturar. El sistema la daba por «entregada»,
«Mandar al chofer» decía «no tiene una salida de bodega pendiente» y nadie sabía si el chofer la había recogido. Ahora:
validar la salida es «Listo en bodega», la entrega del chofer sigue abierta, «Mandar al chofer» funciona con la salida
validada, «Entregado» lo marca el chofer (o Gerencia / quien reparte a mano, nota opcional), la escalera se ve en la
venta
(solo para quien ve los envíos: la vendedora con su ajuste) y la nota de entrega lleva la dirección
completa con el punto en Google Maps solo si está confirmado. Todo inventado (CLIENTE DE PRUEBA…)."""
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from ..motor import trazabilidad as traza
from .common import ChoferesComun


@tagged('post_install', '-at_install')
class TestListoEnBodega(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = 'zona'      # el de fábrica: solo lo que manda quien reparte o Gerencia
        self.assertTrue(self.ajustes.listo_en_bodega, 'encendido de fábrica (así en el origen)')

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def despachar(self, salida):
        """Lo que hace Gerencia al facturar: validar la salida de bodega."""
        for movimiento in salida.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        salida.move_ids.picked = True
        salida.with_context(skip_backorder=True).button_validate()
        self.assertEqual(salida.state, 'done')

    def entrega_del(self, pedido=None):
        return self.Entrega.search([('order_id', '=', (pedido or self.pedido_envio).id)])

    def un_solo_chofer(self):
        self.mario.write({'estado': 'suspendido'})

    # -- Validada y pagada a domicilio ----------------------------------------------------------------------

    def test_validar_la_salida_no_es_entregado_y_mandar_al_chofer_funciona(self):
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertFalse(self.entrega_del(), 'en modo «Zona» nadie la ofrece sola')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.LISTO, 'Listo en bodega, no entregado')
        self.un_solo_chofer()
        resultado = self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_envio)
        entrega = self.entrega_del()
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis), resultado['mensaje'])
        self.sincronizar()
        self.assertEqual(entrega.estado, 'tomada', 'la sincronía no la cierra como «despachada sin chofer»')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.CON_CHOFER)
        self.assertEqual(self.pedido_envio._dcasa_logistica()['texto'], 'Con el chofer · Luis')
        entrega._salir(self.luis)
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.EN_CAMINO)
        self.assertFalse(entrega._salir(self.luis), 'dos toques, una sola marca')
        self.assertEqual([e.tipo for e in entrega.evento_ids].count('en_camino'), 1)
        entrega._marcar(self.luis, 'entregada')
        datos = self.pedido_envio._dcasa_logistica()
        self.assertEqual(datos['clave'], traza.ENTREGADO)
        self.assertEqual([p['estado'] for p in datos['pasos']], ['hecho'] * 5)

    def test_sin_ningun_chofer_registrado_nada_cambia(self):
        """Baby Caleb, 2026-12-24: hasta que Gerencia registra al primer chofer, validar la salida es «Entregado»."""
        self.env['dcasa.chofer'].sudo().search([]).unlink()
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual(self.ajustes._listo_en_bodega_vigente(), (False, None))
        self.assertIsNone(self.pedido_envio._dcasa_logistica(), 'la venta no enseña la escalera del chofer')
        self.ajustes.listo_en_bodega_desde = '2020-01-01 00:00:00'
        self.env['dcasa.chofer'].create({'name': 'Primer Chofer', 'celular': '6555-0203'})
        self.assertTrue(self.ajustes._listo_en_bodega_vigente()[0])
        self.assertGreater(self.ajustes.listo_en_bodega_desde.year, 2020, 'lo despachado antes no se ofrece solo')

    def test_en_modo_todos_la_validada_se_ofrece_sola_y_no_se_cierra(self):
        self.ajustes.modo_ofrecer = 'todos'
        self.despachar(self.entrega_envio)
        self.sincronizar()
        entrega = self.entrega_del()
        self.assertEqual(entrega.estado, 'disponible', 'validar la salida crea la entrega del chofer')
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertEqual(self.pedido_envio._dcasa_logistica()['clave'], traza.MANDADO)

    def test_lo_que_ya_estaba_ofrecido_sigue_abierto_al_validar(self):
        self.ajustes.modo_ofrecer = 'todos'
        entrega = self.disponible()
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible', 'antes se cerraba como «Bodega la despachó sin chofer»')
        self.assertTrue(self.Entrega._avisar_sin_tomar() is not None)

    def test_apagado_es_como_antes(self):
        self.ajustes.modo_ofrecer = 'todos'
        self.ajustes.listo_en_bodega = False
        entrega = self.disponible()
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.assertIn('Bodega la despachó sin chofer', entrega.evento_ids[-1].nota)

    def test_la_cerrada_al_validar_se_vuelve_a_mandar(self):
        """Lo que se cerró como «despachada sin chofer» (con el ajuste apagado) se manda otra vez si se enciende."""
        self.ajustes.modo_ofrecer = 'todos'
        self.ajustes.listo_en_bodega = False
        entrega = self.disponible()
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.ajustes.listo_en_bodega = True
        self.Entrega.with_user(self.ger)._mandar_orden(self.pedido_envio)
        self.assertIn(entrega.estado, ('disponible', 'tomada'))
        self.assertIn('reabre', [e.tipo for e in entrega.evento_ids])
        self.assertFalse(entrega.cerrada_el)

    def test_las_validadas_antes_del_cambio_no_se_ofrecen_solas(self):
        self.ajustes.modo_ofrecer = 'todos'
        self.despachar(self.entrega_envio)
        self.env.cr.execute("UPDATE stock_picking SET date_done = NOW() - INTERVAL '2 days' WHERE id = %s",
                            [self.entrega_envio.id])
        self.entrega_envio.invalidate_recordset(['date_done'])
        self.sincronizar()
        self.assertFalse(self.entrega_del(), 'validada antes de encender «Listo en bodega»')
        # …pero una persona sí la puede mandar.
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_envio)
        self.assertTrue(self.entrega_del())

    def test_sin_metodo_con_la_casa_confirmada_se_manda(self):
        """La venta no decía «a domicilio» y no tenía línea de envío; la casa sí está confirmada."""
        self.cliente_sin.write({
            'partner_latitude': 8.9011, 'partner_longitude': -79.8011, 'dcasa_ubic_origen': 'pin',
            'dcasa_ubic_confirmada': True, 'dcasa_referencia': 'Casa azul'})
        self.despachar(self.entrega_sin)
        self.un_solo_chofer()
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_sin)
        entrega = self.entrega_del(self.pedido_sin)
        self.assertEqual(entrega.estado, 'tomada')
        self.assertTrue(any('no tenía método de entrega' in (e.nota or '') for e in entrega.evento_ids))
        self.sincronizar()
        self.assertEqual(entrega.estado, 'tomada', 'la sincronía no la devuelve por no tener método')

    def test_sin_metodo_y_sin_casa_confirmada_dice_que_falta(self):
        self.despachar(self.entrega_sin)
        with self.assertRaisesRegex(UserError, 'método de entrega'):
            self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_sin)

    # -- «Entregado» a mano -----------------------------------------------------------------------------------------

    def test_gerencia_marca_entregado_a_mano_sin_nota(self):
        """La nota es opcional (el dueño, 19 dic 2026): con la acción basta; quién y cuándo quedan siempre."""
        self.despachar(self.entrega_envio)
        marcadas = self.pedido_envio.with_user(self.ger)._dcasa_marcar_entregado_a_mano()
        self.assertEqual((marcadas.estado, marcadas.entregada_a_mano_por_id), ('entregada', self.ger))
        evento = marcadas.evento_ids[-1]
        self.assertEqual((evento.tipo, evento.usuario_id), ('entrega_mano', self.ger))
        self.assertTrue(evento.ocurrido_en)
        self.assertIn('Marcada a mano por Gerencia Choferes', evento.nota)
        self.assertEqual(self.pedido_envio._dcasa_logistica()['texto'], 'Entregado · marcado a mano por Gerencia')

    def test_gerencia_marca_entregado_a_mano_con_nota_opcional(self):
        self.despachar(self.entrega_envio)
        marcadas = self.pedido_envio.with_user(self.ger)._dcasa_marcar_entregado_a_mano(
            'La clienta confirmó por WhatsApp')
        self.assertEqual(marcadas.estado, 'entregada')
        self.assertEqual(marcadas.entregada_a_mano_por_id, self.ger)
        self.assertEqual(marcadas.evento_ids[-1].tipo, 'entrega_mano')
        self.assertIn('La clienta confirmó', marcadas.evento_ids[-1].nota)
        datos = self.pedido_envio._dcasa_logistica()
        self.assertEqual(datos['texto'], 'Entregado · marcado a mano por Gerencia')

    def test_la_zona_marca_a_mano_lo_que_lleva_un_chofer(self):
        self.despachar(self.entrega_envio)
        self.un_solo_chofer()
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_envio)
        wizard = self.env['dcasa.chofer.entregado.mano'].with_user(self.zona).create(
            {'order_id': self.pedido_envio.id})
        wizard.action_marcar()
        entrega = self.entrega_del()
        self.assertEqual((entrega.estado, entrega.entregada_a_mano_por_id), ('entregada', self.zona))

    def test_sin_validar_la_salida_no_se_marca_a_mano(self):
        with self.assertRaisesRegex(UserError, 'validar la salida'):
            self.pedido_envio.with_user(self.ger)._dcasa_marcar_entregado_a_mano('Ya lo tiene')

    def test_una_vendedora_no_marca_a_mano(self):
        self.despachar(self.entrega_envio)
        self.ajustes.vendedoras_ven_envios = True
        with self.assertRaises(AccessError):
            self.pedido_envio.with_user(self.vend)._dcasa_marcar_entregado_a_mano('Ya lo tiene')

    # -- quién ve la escalera ---------------------------------------------------------------------------------------

    def test_la_vendedora_no_ve_nada_con_el_ajuste_apagado_y_si_lo_ve_encendido(self):
        self.despachar(self.entrega_envio)
        self.assertFalse(self.ajustes.vendedoras_ven_envios, 'apagado de fábrica')
        venta = self.pedido_envio.with_user(self.vend)
        self.assertFalse(venta.dcasa_logistica_visible)
        self.assertFalse(venta.dcasa_puede_mandar)
        with self.assertRaises(AccessError):
            self.Entrega.with_user(self.vend)._mandar_orden(self.pedido_envio)
        with self.assertRaises(AccessError):
            self.env['dcasa.chofer.tablero'].with_user(self.vend).panel_logistica()
        self.ajustes.vendedoras_ven_envios = True
        venta.invalidate_recordset()
        self.assertTrue(venta.dcasa_logistica_visible)
        self.assertEqual(venta.dcasa_logistica_paso, traza.LISTO)
        self.assertIn('Listo en bodega', venta.dcasa_logistica_html)
        self.assertTrue(venta.dcasa_puede_mandar)
        self.un_solo_chofer()
        self.Entrega.with_user(self.vend)._mandar_orden(self.pedido_envio)
        entrega = self.entrega_del()
        self.assertEqual(entrega.estado, 'tomada')
        self.assertIn('tienda', [e.origen for e in entrega.evento_ids])
        self.assertTrue(self.env['dcasa.chofer.tablero'].with_user(self.vend).panel_logistica()['grupos'])

    def test_la_zona_y_gerencia_ven_la_escalera(self):
        self.despachar(self.entrega_envio)
        for usuario in (self.zona, self.ger):
            venta = self.pedido_envio.with_user(usuario)
            self.assertTrue(venta.dcasa_logistica_visible, usuario.name)
            self.assertTrue(venta.dcasa_puede_marcar_a_mano)

    def test_el_ajuste_de_las_vendedoras_tambien_en_ajustes_de_ventas(self):
        Ajustes = self.env['res.config.settings']
        self.assertFalse(Ajustes.create({}).dcasa_vendedoras_ven_envios)
        Ajustes.create({'dcasa_vendedoras_ven_envios': True}).execute()
        self.assertTrue(self.ajustes.vendedoras_ven_envios)

    def test_retiro_en_tienda_no_tiene_escalera(self):
        self.despachar(self.entrega_retiro)
        self.assertIsNone(self.pedido_retiro._dcasa_logistica())

    # -- Mi cuenta ----------------------------------------------------------------------------------------------------

    def test_mi_cuenta_dice_lista_en_bodega_y_nada_del_chofer(self):
        self.despachar(self.entrega_envio)
        cliente = self.pedido_envio._dcasa_logistica_cliente()
        self.assertEqual((cliente['clave'], cliente['titulo']), (traza.LISTO, 'Lista en bodega'))
        self.un_solo_chofer()
        self.Entrega.with_user(self.zona)._mandar_orden(self.pedido_envio)
        cliente = self.pedido_envio._dcasa_logistica_cliente()
        self.assertEqual(cliente['titulo'], 'Con el chofer')
        self.assertNotIn('Luis', str(cliente), 'a la clienta nunca el nombre del chofer')
        self.ajustes.listo_en_bodega = False
        self.assertIsNone(self.pedido_envio._dcasa_logistica_cliente(), 'apagado: Mi cuenta como siempre')

    # -- la nota de entrega -------------------------------------------------------------------------------------------

    def test_la_nota_lleva_la_direccion_completa_y_el_mapa_solo_con_punto_confirmado(self):
        datos = self.entrega_envio._dcasa_nota_direccion()
        self.assertTrue(datos['confiable'])
        self.assertIn('google.com/maps', datos['google'])
        self.assertIn('waze.com', datos['waze'])
        self.assertTrue(datos['qr_google'].startswith('data:image/png;base64,'))
        html = self.env['ir.actions.report']._render_qweb_html(
            'stock.action_report_delivery', self.entrega_envio.ids)[0].decode()
        self.assertIn('Dónde entregar', html)
        self.assertIn('Casa verde de portón negro', html)
        self.assertIn('Rosa, su mamá', html)
        self.assertIn('google.com/maps/dir', html)
        # Sin confirmar: ni el mapa ni el QR; «Sin punto: pídelo a la clienta».
        self.cliente_envio.dcasa_ubic_confirmada = False
        datos = self.entrega_envio._dcasa_nota_direccion()
        self.assertFalse(datos['confiable'] or datos['google'] or datos['qr_google'])
        html = self.env['ir.actions.report']._render_qweb_html(
            'stock.action_report_delivery', self.entrega_envio.ids)[0].decode()
        self.assertIn('Sin punto: pídelo a la clienta', html)
        self.assertNotIn('google.com/maps/dir', html)

    def test_sin_choferes_registrados_la_nota_sale_como_siempre(self):
        vacio = self.env['dcasa.chofer']
        with patch.object(type(vacio), 'search_count', return_value=0):
            self.assertIsNone(self.entrega_envio._dcasa_nota_direccion())
            html = self.env['ir.actions.report']._render_qweb_html(
                'stock.action_report_delivery', self.entrega_envio.ids)[0].decode()
        self.assertNotIn('Dónde entregar', html)

    def test_la_nota_de_un_retiro_no_lleva_direccion(self):
        self.assertIsNone(self.entrega_retiro._dcasa_nota_direccion())


@tagged('post_install', '-at_install')
class TestPanelEntregasPendientes(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = 'todos'

    def test_las_cuentas_del_panel(self):
        tomada = self.disponible()
        tomada._tomar(self.luis)
        self.disponible(self.entrega_flete)
        Tablero = self.env['dcasa.chofer.tablero']
        Tablero._refrescar()
        panel = Tablero.with_user(self.zona).panel_logistica()
        cuentas = {g['clave']: g['cuenta'] for g in panel['grupos']}
        self.assertEqual(cuentas['con_chofer'], 1)
        self.assertEqual(cuentas['sin_tomar'], 1)
        self.assertEqual(cuentas['en_camino'], 0)
        tomada._salir(self.luis)
        Tablero._refrescar()
        cuentas = {g['clave']: g['cuenta'] for g in Tablero.with_user(self.ger).panel_logistica()['grupos']}
        self.assertEqual((cuentas['con_chofer'], cuentas['en_camino']), (0, 1))
        tomada._marcar(self.luis, 'entregada')
        Tablero._refrescar()
        panel = Tablero.with_user(self.ger).panel_logistica()
        cuentas = {g['clave']: g['cuenta'] for g in panel['grupos']}
        self.assertEqual(cuentas['entregada_hoy'], 1)
        fila = next(g for g in panel['grupos'] if g['clave'] == 'entregada_hoy')['filas'][0]
        self.assertNotIn('monto', fila)
        accion = Tablero.with_user(self.ger).panel_abrir(fila['id'])
        self.assertEqual(accion['res_model'], 'dcasa.chofer.entrega')

    def test_el_inicio_abre_la_vista_partida_solo_a_quien_ve_los_envios(self):
        vista = self.env.ref('dcasa_choferes.vista_entregas_pendientes_dividida')
        datos = self.env['dcasa.tablero'].with_user(self.ger).obtener_datos()
        self.assertEqual(datos['entregas']['accion'].get('vista_lista'), vista.id)
        self.assertIn('js_class="dcasa_entregas_divididas"', vista.get_combined_arch())
