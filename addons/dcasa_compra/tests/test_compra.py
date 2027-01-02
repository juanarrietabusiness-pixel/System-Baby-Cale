"""La clienta completa lo que falta una sola vez, confirma a dónde va y paga con un solo enlace (pedido del dueño,
2026-12-30): quién cambia qué, la casa confirmada que exige el servidor y los peores casos. Datos inventados."""
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.addons.dcasa_ubicacion.models.zona import UbicacionInvalida
from odoo.addons.dcasa_ubicacion.tests.common import CERCA
from odoo.addons.dcasa_ubicacion.tests.test_vetados import COSTA
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from ..models.compra_enlace import correo_tapado, nombre_tapado, referencia_tapada, telefono_tapado
from ..models.sale_order import hora_de_corte
from .common import VETADO, CompraCase


@tagged('post_install', '-at_install')
class TestCompletaYPaga(CompraCase):

    def test_encendido_de_fabrica_y_en_ajustes(self):
        fabrica = self.env['dcasa.juan.ajustes'].default_get(['un_solo_enlace', 'aviso_hora_corte', 'hora_corte'])
        self.assertEqual(fabrica, {'un_solo_enlace': True, 'aviso_hora_corte': True, 'hora_corte': 13.0})
        arch = self.env['dcasa.juan.ajustes'].get_view(view_type='form')['arch']
        for campo in ('un_solo_enlace', 'aviso_hora_corte', 'hora_corte'):
            self.assertIn(f'name="{campo}"', arch)
        for mala in (-1, 24, 30):
            with self.subTest(hora=mala), self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.ajustes.hora_corte = mala

    def test_apagado_todo_queda_como_antes(self):
        compra = self.compra()
        self.ajustes.un_solo_enlace = False
        self.assertIn('/my/orders/', self.sacar())
        self.assertEqual(compra._situacion(), 'no_sirve', 'los que ya se mandaron dejan de abrir')
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        self.assertTrue(self.pagar(self.orden, 'draft'))

    def test_completa_todo_una_sola_vez_y_paga_el_total(self):
        compra = self.compra()
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], ['nombre', 'cedula', 'correo', 'casa'])
        self.assertTrue(estado['una_sola_vez'])
        self.assertFalse(estado['puede_pagar'])
        self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
        self.sus_datos(compra)
        self.assertEqual((self.cliente.name, self.cliente.vat, self.cliente.email),
                         ('Rosa María Prueba', '8-765-1234', 'rosa.prueba@gmail.com'))
        mapa = self.marcar(compra)
        self.assertEqual(mapa._vuelve_sola(), compra._ruta(), 'el mapa vuelve solo a su compra')
        self.assertTrue(self.cliente._dcasa_ubic_confiable(), 'no tenía: queda en su ficha')
        self.assertEqual(self.orden.partner_shipping_id, self.cliente)
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], [], 'la casa que acaba de marcar ya cuenta como confirmada')
        self.assertFalse(estado['una_sola_vez'])
        pago = compra._pagar({'huella': estado['huella']})
        self.assertTrue(pago['ok'], pago)
        self.assertTrue(pago['ir'].startswith(f'/my/orders/{self.orden.id}?access_token='))
        self.assertTrue(self.orden._has_to_be_paid())
        self.assertEqual(self.pagar(self.orden, 'draft').amount, self.orden.amount_total)

    def test_la_segunda_compra_solo_pregunta_la_direccion(self):
        self.llenar()
        compra = self.compra()
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], ['confirmar'])
        self.assertFalse(estado['una_sola_vez'])
        self.assertTrue(estado['entrega']['donde'])
        self.assertFalse(estado['puede_pagar'])
        self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'], 'lo exige el servidor')
        self.assertFalse(compra._confirmar_direccion({'casa': 'otra'})['ok'], 'solo la que está viendo')
        self.assertFalse(self.orden._dcasa_compra_confirmada())
        r = self.confirmar(compra)
        self.assertTrue(r['ok'], r)
        self.assertTrue(r['estado']['puede_pagar'])
        self.assertTrue(compra._pagar({'huella': r['estado']['huella']})['ok'])

    def test_confirmar_pone_el_envio_de_esa_casa_y_dice_el_total_nuevo(self):
        """La cotización llevaba el envío de otro lugar que dijo por el chat. El total nuevo lo dice el recuadro del
        envío, con el de antes y el de ahora (``test_recuadro_envio.py``), y ya no un aviso suelto."""
        self.llenar()
        antes = self.orden.amount_total
        r = self.confirmar(self.compra())
        self.assertNotEqual(self.orden.amount_total, antes)
        self.assertEqual(r['estado']['cambio']['total'], r['estado']['pedido']['total'])
        self.assertNotIn('aviso', r)

    def test_si_cambia_la_direccion_se_confirma_otra_vez(self):
        self.llenar()
        compra = self.compra()
        self.confirmar(compra)
        self.cliente.dcasa_referencia = 'Casa 99'
        self.assertEqual(compra._como_lo_ve()['faltan'], ['confirmar'])
        self.confirmar(compra)
        self.cliente._dcasa_poner_ubicacion(CERCA[0] + 0.0004, CERCA[1], 'enlace', confirmada=True)
        self.assertEqual(compra._como_lo_ve()['faltan'], ['confirmar'])
        self.confirmar(compra)
        self.orden.partner_shipping_id = self.env['res.partner'].create({
            'name': 'Otra casa', 'parent_id': self.cliente.id, 'type': 'delivery'})
        self.assertIn('casa', compra._como_lo_ve()['faltan'])

    def test_no_a_otra_no_pisa_la_suya(self):
        self.llenar()
        compra = self.compra()
        lejos = (CERCA[0] + 0.0005, CERCA[1])
        self.marcar(compra, punto=lejos, referencia='Edificio Dos', otra=True)
        casa = self.orden.partner_shipping_id
        self.assertEqual((casa.parent_id, casa.dcasa_otra_casa), (self.cliente, True))
        self.assertAlmostEqual(self.cliente.partner_latitude, CERCA[0], 5)
        self.assertEqual(self.cliente.dcasa_referencia, 'Casa 24, portón negro')
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], [])
        self.assertTrue(estado['entrega']['guardada'], 'puede volver a su casa de siempre')
        self.marcar(compra, punto=lejos, referencia='Edificio Tres', otra=True)
        self.assertEqual(self.orden.partner_shipping_id, casa, 'la corrige: no se llenan de direcciones')
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'guardada'})
        self.assertTrue(r['ok'], r)
        self.assertEqual((self.orden.partner_shipping_id, r['estado']['faltan']), (self.cliente, []))

    def test_un_punto_que_no_es_confiable_no_alcanza(self):
        self.llenar(punto=False)
        compra = self.compra()
        self.assertEqual(compra._como_lo_ve()['faltan'], ['casa'])
        self.cliente._dcasa_poner_ubicacion(*CERCA, 'busqueda')
        self.assertFalse(self.cliente._dcasa_ubic_confiable())
        self.assertEqual(compra._como_lo_ve()['faltan'], ['casa'])
        self.orden._dcasa_compra_confirmar_casa()
        self.assertFalse(compra._pagar({'huella': compra._huella_del_pedido()})['ok'])

    # --- La agencia, el retiro y lo vetado ---------------------------------------------------------------------------

    def por_agencia(self):
        self.orden._dcasa_envio_lineas().write({'dcasa_envio_agencia': 'Agencia Inventada',
                                                'name': 'Envío por Agencia Inventada: David'})

    def test_por_la_agencia_no_pide_punto_ni_pregunta_y_dice_a_donde_va(self):
        self.llenar(punto=False)
        self.por_agencia()
        estado = self.compra()._como_lo_ve()
        self.assertEqual((estado['faltan'], estado['entrega']['como']), ([], 'agencia'))
        self.assertIn('David', estado['entrega']['donde'])
        self.assertTrue(estado['puede_pagar'])
        self.assertFalse(self.compra()._poner_entrega({'version': 0, 'opcion': 'mapa'})['ok'])

    def test_el_retiro_solo_sale_si_existe_y_no_pide_casa(self):
        self.llenar(punto=False)
        compra = self.compra()
        Carrier = self.env['delivery.carrier'].sudo()
        Carrier.search([('dcasa_es_retiro', '=', True)]).is_published = False
        self.assertFalse(compra._como_lo_ve()['entrega']['retiro'])
        self.assertFalse(compra._poner_entrega({'version': compra.version, 'opcion': 'retiro'})['ok'])
        Carrier.create({'name': 'Retiro de prueba', 'delivery_type': 'fixed', 'fixed_price': 0, 'is_published': True,
                        'dcasa_es_retiro': True, 'product_id': self.env['product.product'].create({
                            'name': 'Retiro de prueba', 'type': 'service', 'list_price': 0}).id})
        self.assertTrue(compra._como_lo_ve()['entrega']['retiro'])
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'retiro'})
        self.assertTrue(r['ok'], r)
        self.assertEqual((r['estado']['faltan'], r['estado']['entrega']['como'], r['estado']['aviso_de_salida']),
                         ([], 'retiro', ''))
        self.marcar(compra)
        self.assertEqual(self.orden._dcasa_compra_como(), 'domicilio', 'y puede volver a pedirlo a domicilio')

    def test_a_un_lugar_vetado_no_se_paga(self):
        compra = self.compra_lista()
        with patch(VETADO, return_value='Isla Inventada'):
            estado = compra._como_lo_ve()
            self.assertEqual((estado['faltan'], estado['entrega']['vetado']), (['vetado'], 'Isla Inventada'))
            self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
            self.assertIn('Isla Inventada', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
            self.assertFalse(self.orden._has_to_be_paid())
            with self.assertRaisesRegex(ValidationError, 'Isla Inventada'), self.env.cr.savepoint():
                self.pagar(self.orden, 'draft')
            self.assertTrue(compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', 'otra': True})['ir'])
        self.assertTrue(compra._como_lo_ve()['puede_pagar'])

    def test_con_un_veto_de_verdad_el_enlace_sale_no_se_paga_y_pone_otra_casa(self):
        compra = self.compra_lista()
        self.assertTrue(compra._como_lo_ve()['puede_pagar'])
        zona = self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba II')], limit=1)
        veto = self.env['dcasa.envio.veto'].create({'name': zona.name, 'nivel': 'lugar', 'alcance': 'domicilio'})
        self.env.invalidate_all()
        self.assertEqual(self.orden._dcasa_lugar_vetado(), zona.name)
        self.assertIn('/mi-compra/', self.sacar(), 'el equipo lo puede mandar: la página es la que frena')
        with patch.object(type(self.env['dcasa.enlace.pago']), '_formas_de_pago', return_value=[]):
            self.assertIn(zona.name, self.env['dcasa.enlace.pago']._por_que_no(self.orden), 'el fijo de Yappy no')
        estado = compra._como_lo_ve()
        self.assertEqual((estado['faltan'], estado['puede_pagar']), (['vetado'], False))
        self.assertFalse(compra._pagar({'huella': estado['huella']})['ok'])
        with self.assertRaisesRegex(ValidationError, zona.name), self.env.cr.savepoint():
            self.pagar(self.orden, 'draft')
        # En el mapa, el mismo lugar no se guarda; otra casa sí, y con esa ya paga.
        with self.assertRaises(UbicacionInvalida):
            self.marcar(compra, otra=True)
        self.env.invalidate_all()
        self.marcar(compra, punto=COSTA, otra=True)
        estado = compra._como_lo_ve()
        self.assertEqual((self.orden._dcasa_lugar_vetado(), estado['faltan'], estado['puede_pagar']), ('', [], True))
        self.assertTrue(veto.active)

    # --- La puerta: ningún otro camino se la salta -------------------------------------------------------------------

    def test_sin_confirmar_no_nace_ningun_pago_ni_se_firma(self):
        self.llenar()
        self.sacar()
        self.assertFalse(self.orden._has_to_be_paid())
        self.orden.require_signature = True
        self.assertFalse(self.orden._has_to_be_signed(), 'firmar no confirma la venta sin cobrar')
        self.assertIn('confirme a dónde va', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        with self.assertRaisesRegex(ValidationError, 'confirme a dónde va'), self.env.cr.savepoint():
            self.pagar(self.orden, 'draft')

    def test_nunca_un_pago_por_un_total_viejo(self):
        self.compra_lista()
        viejo = self.orden.amount_total
        self.orden.order_line[:1].price_unit += 5
        with self.assertRaisesRegex(ValidationError, 'cambió'), self.env.cr.savepoint():
            self.pagar(self.orden, 'draft', monto=viejo)
        self.assertTrue(self.pagar(self.orden, 'draft'))

    def test_un_pago_que_ya_empezo_no_se_toca(self):
        """Lo que decida la puerta después no frena el dinero que ya venía."""
        compra = self.compra_lista()
        tx = self.pagar(self.orden, 'draft')
        self.cliente.dcasa_referencia = 'Otra cosa'
        self.assertTrue(self.orden._dcasa_compra_por_que_no_paga())
        tx._set_done()
        tx._post_process()
        self.assertEqual((tx.state, self.orden.state), ('done', 'sale'))
        self.assertEqual(compra._como_lo_ve(), {'situacion': 'pagada'})

    def test_una_venta_sin_enlace_unico_sigue_igual(self):
        self.assertFalse(self.orden.dcasa_compra_enlace)
        self.assertIsNone(self.orden._dcasa_compra_por_que_no_paga())
        self.assertTrue(self.pagar(self.orden, 'draft'))

    def test_con_un_pago_en_curso_no_se_edita(self):
        compra = self.compra_lista()
        r = compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', 'otra': True})
        mapa = self.env['dcasa.ubicacion.enlace']._del_secreto(r['ir'].rsplit('/', 1)[1])
        for estado in ('draft', 'pending'):
            tx = self.pagar(self.orden, estado)
            self.env.invalidate_all()
            self.assertEqual(compra._situacion(), 'pago')
            r = self.escribe(compra, nombre='Otro Nombre Nuevo')
            self.assertTrue(r['cerrado'])
            self.assertEqual(r['estado']['puede_pagar'], estado == 'draft', 'uno en camino no se paga otra vez')
            total = self.orden.amount_total
            with self.assertRaises(UbicacionInvalida), self.env.cr.savepoint():
                mapa._confirmar(*CERCA, 'pin', referencia='Casa 1')
            self.assertEqual(self.orden.amount_total, total)
            tx.state = 'cancel'
        self.assertEqual(self.cliente.name, 'Rosa María Prueba')

    def test_el_equipo_cambia_la_cotizacion_mientras_la_mira(self):
        compra = self.compra_lista()
        vista = compra._como_lo_ve()
        self.orden.order_line[:1].price_unit += 7
        r = compra._pagar({'huella': vista['huella']})
        self.assertFalse(r['ok'])
        self.assertIn(r['estado']['pedido']['total'], r['aviso'])
        self.assertTrue(compra._pagar({'huella': r['estado']['huella']})['ok'])

    # --- El reloj ----------------------------------------------------------------------------------------------------

    def test_vence_con_el_enlace_y_pasar_a_pagar_no_le_da_mas_tiempo(self):
        compra, inicio = self.compra(), fields.Datetime.now()
        self.assertEqual(compra.vence, self.orden.dcasa_enlace_vence)
        self.sus_datos(compra)
        self.marcar(compra)
        vence = compra.vence
        with freeze_time(inicio + timedelta(hours=7)):
            self.assertTrue(compra._pagar({'huella': compra._huella_del_pedido()})['ok'])
            self.assertEqual(self.orden.dcasa_enlace_vence, vence)
        with freeze_time(inicio + timedelta(hours=8, minutes=1)):
            self.assertEqual(compra._situacion(), 'no_sirve')
            self.assertTrue(self.orden._dcasa_enlace_vencido())
            self.assertNotEqual(self.compra(), compra, 'vencido: uno nuevo')

    def test_sacarlo_otra_vez_da_la_misma_direccion(self):
        self.assertEqual(self.sacar(), self.sacar())

    def test_cancelado_vencido_o_de_otra_clienta_no_abre(self):
        compra = self.compra()
        Compra = self.env['dcasa.compra.enlace']
        firma = compra._firma_del_enlace()
        self.assertEqual(Compra._del_enlace(compra.id, firma), compra)
        for mala in (firma[:-1] + ('0' if firma[-1] != '0' else '1'), '', None, 'ñ' * 32, firma + 'x'):
            self.assertFalse(Compra._del_enlace(compra.id, mala))
        self.assertFalse(Compra._del_enlace(compra.id + 1, firma))
        self.assertFalse(Compra._del_enlace(2**40, firma))
        self.orden.validity_date = fields.Date.today() - timedelta(days=2)
        self.assertEqual(compra._como_lo_ve(), {'situacion': 'vencida'})
        self.orden.validity_date = False
        self.orden.partner_id = self.env['res.partner'].create({'name': 'Pedro Ajeno Prueba'})
        self.assertEqual(compra._situacion(), 'no_sirve')
        self.orden.partner_id = self.cliente
        self.assertEqual(compra._situacion(), 'abierto')
        self.orden._action_cancel()
        self.assertEqual(compra._situacion(), 'no_sirve')

    def test_lo_agotado_no_pasa_a_pagar(self):
        compra = self.compra_lista()
        producto = self.orden.order_line[:1].product_id
        with patch.object(type(self.orden), '_dcasa_enlace_agotados', return_value=[(producto, 1.0, 0.0)]):
            r = compra._pagar({'huella': compra._huella_del_pedido()})
            self.assertFalse(r['ok'])
            self.assertTrue(r['aviso'])
            self.ajustes.enlace_linea_frenar_agotados = False
            self.assertTrue(compra._pagar({'huella': compra._huella_del_pedido()})['ok'])

    # --- El precio del envío -----------------------------------------------------------------------------------------

    def test_un_lugar_sin_tarifa_no_se_paga_hasta_que_lo_vea_el_equipo(self):
        compra = self.compra()
        self.sus_datos(compra)
        with patch.object(type(self.orden), '_dcasa_envio_por_ubicacion', return_value=False):
            self.orden._dcasa_envio_lineas().write({'price_unit': 0})
            self.marcar(compra)
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], ['envio'])
        self.assertFalse(estado['puede_pagar'])
        self.assertTrue(self.tareas('precio del envío'))
        self.assertIn('costo de su envío', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        ajena = new_test_user(self.env, login='compra_sin_ventas', groups='base.group_user')
        with self.assertRaises(Exception):   # noqa: B017 — sin acceso a la venta o sin ser del equipo de ventas
            self.orden.with_user(ajena).action_dcasa_cobrar_sin_envio()
        vendedora = new_test_user(self.env, login='compra_ventas',
                                  groups='base.group_user,sales_team.group_sale_salesman_all_leads')
        self.orden.with_user(vendedora).action_dcasa_cobrar_sin_envio()
        self.assertTrue(compra._como_lo_ve()['puede_pagar'], 'y no se le pregunta la casa otra vez')

    def casa_sin_tarifa(self):
        """La cotización va a Costa Inventada y la casa que marca, a Villa Prueba II, que hoy no tiene precio."""
        self.assertEqual(self.orden._dcasa_envio_lineas().dcasa_envio_lugar_id[:1], self.costa)
        self.env['dcasa.envio.lugar'].with_user(self.gerencia).search([('name', '=', 'Villa Prueba II')]).write(
            {'estado': 'sin_dato'})

    def test_con_el_envio_de_otro_lugar_no_se_paga_una_casa_sin_tarifa(self):
        self.casa_sin_tarifa()
        compra = self.compra()
        self.sus_datos(compra)
        self.marcar(compra)
        estado = compra._como_lo_ve()
        self.assertEqual(estado['faltan'], ['envio'])
        self.assertFalse(estado['puede_pagar'])
        self.assertTrue(self.tareas('precio del envío'))
        self.assertIn('costo de su envío', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        self.ajustes.datos_transferencia = 'Banco de Prueba\nCuenta 0000-1111'
        for herramienta in ('enlace_de_pago', 'datos_de_transferencia'):
            self.assertEqual(self.salida(herramienta, {})['estado'], 'envio_por_confirmar')
        # Una persona le pone el precio: ya puede pagar.
        self.orden._dcasa_envio_lineas()[:1].with_user(self.gerencia).write({'price_unit': 21})
        self.assertTrue(compra._como_lo_ve()['puede_pagar'])

    def test_si_confirma_la_casa_guardada_y_no_tiene_tarifa_tampoco_se_paga(self):
        self.casa_sin_tarifa()
        self.llenar()                   # su casa ya estaba en su ficha; el envío es a otro lugar
        compra = self.compra()
        self.assertTrue(self.confirmar(compra)['ok'])
        self.assertEqual(compra._como_lo_ve()['faltan'], ['envio'])
        self.assertGreater(sum(self.orden._dcasa_envio_lineas().mapped('price_unit')), 0)
        self.assertTrue(self.tareas('precio del envío'))
        # «Cobrar sin envío» es sin envío: tampoco se cobra el que se cotizó para otro lugar.
        self.orden.with_user(self.gerencia).action_dcasa_cobrar_sin_envio()
        self.assertEqual(sum(self.orden._dcasa_envio_lineas().mapped('price_total')), 0)
        self.assertTrue(compra._como_lo_ve()['puede_pagar'])

    def test_por_el_clip_con_enlace_unico_el_envio_sale_de_su_casa(self):
        self.env['dcasa.envio.promocion'].search([]).active = False
        antes = self.orden.amount_total
        self.cliente._dcasa_poner_ubicacion(*CERCA, 'whatsapp', confirmada=True)
        datos = self.salida('enlace_de_pago', {})
        self.assertEqual(datos['estado'], 'falta_confirmar', datos)
        self.assertNotIn('/mi-compra/', self.crudo(datos))
        self.assertNotEqual(self.orden.amount_total, antes)
        self.dice()
        datos = self.salida('enlace_de_pago', {})
        self.assertIn('/mi-compra/', datos['enlace'])
        self.assertEqual(datos['total'], round(self.orden.amount_total, 2))

    def test_por_el_clip_con_enlace_unico_en_un_lugar_sin_tarifa(self):
        self.casa_sin_tarifa()
        self.cliente._dcasa_poner_ubicacion(*CERCA, 'whatsapp', confirmada=True)
        datos = self.salida('enlace_de_pago', {})
        self.assertEqual(datos['estado'], 'envio_por_confirmar')
        self.assertNotIn('/mi-compra/', self.crudo(datos))

    def test_el_envio_a_la_agencia_que_puso_una_persona_no_pide_la_casa(self):
        self.ajustes.write({'envio_agencia_nombre': 'Agencia Inventada', 'envio_agencia_monto': 3})
        self.orden._dcasa_envio_lineas().with_user(self.gerencia).write(
            {'name': 'Envío a domicilio: Agencia Inventada', 'price_unit': 3})
        self.assertFalse(any(self.orden._dcasa_envio_lineas().mapped('dcasa_envio_agencia')))
        compra = self.compra()
        self.sus_datos(compra)
        self.assertNotIn('casa', compra._como_lo_ve()['faltan'])
        self.assertIn('hacia Agencia Inventada', self.orden._dcasa_aviso_de_salida())

    def test_un_precio_puesto_a_mano_no_cambia_de_direccion_solo(self):
        self.llenar()
        compra = self.compra()
        with patch.object(type(self.orden), '_dcasa_ubic_no_recalcular', return_value='ajeno'):
            total = self.orden.amount_total
            r = compra._poner_entrega({'version': compra.version, 'opcion': 'mapa', 'otra': True})
            self.assertFalse(r['ok'])
            self.assertIn('lo acordó', r['errores']['entrega']['mensaje'])
            self.assertTrue(self.tareas('cambiar la dirección'))
            self.assertTrue(self.confirmar(compra)['ok'], 'pero la que tiene sí la confirma')
            self.assertEqual(self.orden.amount_total, total)

    def test_con_precio_de_una_persona_marcar_la_casa_avisa_para_revisarlo(self):
        self.vaciar()
        compra = self.compra()
        self.sus_datos(compra)
        self.orden._dcasa_envio_lineas()[:1].write({'dcasa_envio_lugar_id': False, 'price_unit': 5.0})
        self.assertEqual(self.orden._dcasa_ubic_no_recalcular(), 'ajeno')
        total = self.orden.amount_total
        self.marcar(compra)
        self.assertEqual(len(self.tareas('Revisar el precio del envío')), 1)
        self.assertEqual(self.orden.amount_total, total, 'el precio que puso la persona no se toca')
        self.assertTrue(compra._como_lo_ve()['puede_pagar'], 'frenar el pago lo decide el dueño')

    def test_marcar_la_casa_con_precio_de_la_tabla_no_pone_tarea(self):
        self.compra_lista()
        self.assertFalse(self.tareas('Revisar el precio del envío'))

    # --- Un pago a medio abrir no la deja atascada -------------------------------------------------------------------

    def test_un_pago_viejo_a_medio_abrir_sigue_con_su_enlace_de_antes(self):
        """Abrió el pago con el enlace de siempre y después le piden el enlace otra vez: todavía le falta todo, y con
        el pago abierto no lo podría completar."""
        tx = self.pagar(self.orden, 'draft')
        self.assertNotIn('/mi-compra/', self.sacar())
        self.assertFalse(self.orden.dcasa_compra_enlace)
        self.assertTrue(self.orden._has_to_be_paid(), 'puede terminar lo que empezó')
        tx.state = 'cancel'
        self.assertIn('/mi-compra/', self.sacar(), 'ese pago ya no está: sigue el enlace único')

    def test_con_un_pago_a_medio_abrir_completa_solo_lo_que_no_cambia_el_total(self):
        self.llenar()
        compra = self.compra()
        self.confirmar(compra)
        self.pagar(self.orden, 'draft')
        self.cliente.write({'vat': False, 'email': False})   # el equipo quitó algo que estaba mal
        total, destino = self.orden.amount_total, self.orden.partner_shipping_id
        estado = compra._como_lo_ve()
        self.assertEqual((estado['situacion'], estado['edita'], estado['completa']), ('pago', False, True))
        self.assertFalse(estado['puede_pagar'])
        r = self.escribe(compra, nombre='Otro Nombre Nuevo', cedula='8-765-1234', correo='rosa.prueba@gmail.com')
        self.assertTrue(r['ok'], r)
        self.assertTrue(r['estado']['puede_pagar'])
        self.assertFalse(r['estado']['completa'])
        self.assertEqual(self.cliente.name, 'Rosa María Prueba', 'solo lo que faltaba')
        self.assertTrue(compra._poner_entrega({'version': compra.version, 'opcion': 'mapa'})['cerrado'])
        self.assertEqual((self.orden.amount_total, self.orden.partner_shipping_id), (total, destino))
        self.assertTrue(self.escribe(compra, correo='otra@gmail.com')['cerrado'])

    def test_con_un_pago_en_camino_no_se_completa_ni_se_abre_otro(self):
        compra = self.compra_lista()
        self.assertIsNone(self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        tx = self.pagar(self.orden, 'pending')
        self.assertIn('en camino', self.orden._dcasa_enlace_puede_abrir_pago(self.orden.amount_total))
        with self.assertRaisesRegex(ValidationError, 'en camino'), self.env.cr.savepoint():
            self.pagar(self.orden, 'draft')
        self.cliente.vat = False
        self.assertFalse(compra._como_lo_ve()['completa'])
        self.assertTrue(self.escribe(compra, cedula='8-765-1234')['cerrado'])
        tx._set_done()
        tx._post_process()
        self.assertEqual((tx.state, self.orden.state), ('done', 'sale'), 'el que ya venía entra igual')

    # --- El enlace de pago nuevo -------------------------------------------------------------------------------------

    def test_si_el_equipo_da_mas_tiempo_hay_enlace_otra_vez(self):
        compra = self.compra()
        ayer = fields.Datetime.now() - timedelta(days=1)
        compra.vence = self.orden.dcasa_enlace_vence = ayer
        self.assertEqual(self.orden._dcasa_compra_ruta(), '', 'vencido: no se da solo más tiempo')
        self.env['payment.link.wizard'].with_context(active_model='sale.order', active_id=self.orden.id).default_get(
            ['res_model', 'res_id', 'amount', 'currency_id', 'partner_id', 'amount_max', 'description'])
        self.assertGreater(self.orden.dcasa_enlace_vence, fields.Datetime.now())
        ruta = self.orden._dcasa_compra_ruta()
        self.assertIn('/mi-compra/', ruta)
        self.assertEqual(self.orden._dcasa_compra_ruta(), ruta, 'el mismo cada vez')
        self.assertEqual(self.env['dcasa.compra.enlace']._vigente(self.orden).vence, self.orden.dcasa_enlace_vence)

    # --- Nada dice si un dato ya es de otra ficha --------------------------------------------------------------------

    def test_un_correo_de_otra_ficha_se_ve_igual_que_uno_libre(self):
        self.env['res.partner'].create({'name': 'Pedro Pablo Ajeno', 'email': 'zeta.uno@gmail.com', 'vat': '8-765-432'})

        def recorrido(correo, cedula):
            """Lo que ve al escribirlo, al corregirlo, al volver y con otro enlace del mismo pedido."""
            self.orden.write({'partner_invoice_id': self.cliente.id, 'dcasa_compra_cedula': False})
            self.env['dcasa.compra.enlace'].sudo().search([('orden_id', '=', self.orden.id)]).unlink()
            self.vaciar()
            compra, visto = self.compra(), []

            def anota(respuesta):
                estado = respuesta['estado']
                visto.append((respuesta['ok'], respuesta['errores'], estado['datos'], estado['version'],
                              estado['faltan'], estado['huella']))
            anota(self.escribe(compra, nombre='Rosa María Prueba', cedula=cedula, correo=correo))
            for otro in (correo, 'zeta.tres@gmail.com', correo, correo):
                anota(self.escribe(compra, correo=otro))
            compra.vence = fields.Datetime.now() - timedelta(minutes=1)
            otra = self.compra()
            self.assertNotEqual(otra, compra)
            anota({'ok': True, 'errores': {}, 'estado': otra._como_lo_ve()})
            anota(self.escribe(otra, cedula='8-765-439', correo='zeta.tres@gmail.com'))
            return visto
        libre, ajeno = recorrido('zeta.dos@gmail.com', '8-765-431'), recorrido('zeta.uno@gmail.com', '8-765-432')

        def parejo(visto):   # lo único distinto: las últimas letras de lo que ella misma escribió
            texto = self.crudo(visto)
            for suyo, igual in (('431', '43X'), ('432', '43X'), ('z•••s@', 'z@'), ('z•••o@', 'z@')):
                texto = texto.replace(suyo, igual)
            return texto
        for paso, (uno, otro) in enumerate(zip(libre, ajeno, strict=True)):
            self.assertEqual(parejo(uno), parejo(otro), f'paso {paso}')

    def test_un_correo_del_equipo_no_se_dice_que_lo_es(self):
        new_test_user(self.env, login='equipo.zeta@gmail.com', email='equipo.zeta@gmail.com')
        compra = self.compra()
        mensaje = self.escribe(compra, correo='equipo.zeta@gmail.com')['errores']['correo']['mensaje']
        self.assertNotIn('tienda', mensaje)
        self.assertFalse(self.cliente.email)

    def test_el_portal_no_lee_el_documento_por_revisar(self):
        portal = new_test_user(self.env, login='compra_portal_lee', groups='base.group_portal')
        self.orden.sudo().dcasa_compra_cedula = '8-765-432'
        self.orden.sudo().partner_id = portal.partner_id
        orden = self.orden.with_user(portal)
        self.assertTrue(orden.name, 'su pedido sí lo ve')
        for campo in ('dcasa_compra_cedula', 'dcasa_veto_excepcion_nota', 'dcasa_veto_excepcion_por',
                      'dcasa_veto_excepcion_el', 'dcasa_veto_excepcion_ids'):
            with self.assertRaises(AccessError, msg=campo):
                orden.read([campo])

    # --- El aviso de la hora de corte --------------------------------------------------------------------------------

    def test_el_aviso_antes_y_despues_de_la_una(self):
        antes, despues = '2026-12-21 17:59:00', '2026-12-21 18:00:00'   # 12:59 p. m. y 1:00 p. m. en Panamá
        texto = self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime(antes))
        self.assertTrue(texto.startswith('Si paga después de la 1:00 p. m., lo más probable'), texto)
        self.assertIn('unas 24 horas', texto)
        texto = self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime(despues))
        self.assertTrue(texto.startswith('Ya pasó la 1:00 p. m.'), texto)
        self.ajustes.hora_corte = 14.5
        self.assertIn('las 2:30 p. m.', self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime(despues)))
        self.por_agencia()
        texto = self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime(despues))
        self.assertIn('hacia Agencia Inventada', texto)
        self.assertNotIn('24 horas', texto)
        self.ajustes.aviso_hora_corte = False
        self.assertEqual(self.orden._dcasa_aviso_de_salida(), '')
        self.assertEqual([hora_de_corte(h) for h in (0, 9.25, 12, 13)],
                         ['las 12:00 a. m.', 'las 9:15 a. m.', 'las 12:00 p. m.', 'la 1:00 p. m.'])

    def test_el_aviso_respeta_sabados_domingos_y_feriados(self):
        self.ajustes.dias_sin_envios = '01/01/2027\n\n04/01/2027'
        for ahora, inicio, cuando, un_dia in (
            # Hora de Panamá = UTC - 5. Jueves 31 de diciembre: mañana es feriado y el sábado sí hay.
            ('2026-12-31 15:00:00', 'Si paga después de la 1:00 p. m.,', 'salga el sábado 2 de enero.', False),
            ('2027-01-01 15:00:00', 'Hoy no hay envíos:', 'salga al día siguiente.', True),
            # Sábado: 11:59 a. m. y 12:00; el domingo no hay y el lunes 4 es feriado.
            ('2027-01-02 16:59:00', 'Si paga después de las 12:00 p. m.,', 'salga el martes 5 de enero.', False),
            ('2027-01-02 17:00:00', 'Ya pasaron las 12:00 p. m.:', 'salga el martes 5 de enero.', False),
            ('2027-01-03 15:00:00', 'Hoy no hay envíos:', 'salga el martes 5 de enero.', False),
        ):
            with self.subTest(ahora=ahora):
                texto = self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime(ahora))
                self.assertTrue(texto.startswith(inicio), texto)
                self.assertIn(cuando, texto)
                self.assertEqual('24 horas' in texto, un_dia, texto)
        self.por_agencia()
        self.assertIn('hacia Agencia Inventada el martes 5 de enero.',
                      self.orden._dcasa_aviso_de_salida(fields.Datetime.to_datetime('2027-01-02 17:00:00')))

    def test_una_fecha_que_no_existe_no_se_guarda(self):
        for mala in ('1 de enero', '31/02/2027', '01/01'):
            with self.subTest(fecha=mala), self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.ajustes.dias_sin_envios = mala
        self.ajustes.dias_sin_envios = False
        self.assertEqual(self.ajustes._dcasa_dias_sin_envios(), set())


@tagged('post_install', '-at_install')
class TestSusDatos(CompraCase):

    def test_se_va_a_la_mitad_y_queda_guardado(self):
        r = self.escribe(self.compra(), nombre='Rosa María Prueba', cedula='8123456', correo='')
        self.assertFalse(r['ok'])
        self.assertIn('guiones', r['errores']['cedula']['mensaje'])
        self.assertIn('correo', r['errores'])
        self.assertEqual(self.cliente.name, 'Rosa María Prueba')

    def test_lo_guardado_sale_tapado_y_no_se_cambia(self):
        self.llenar()
        compra = self.compra()
        estado = compra._como_lo_ve()
        self.assertFalse(estado['datos']['cedula']['edita'] or estado['datos']['nombre']['edita'])
        self.escribe(compra, nombre='Otra Persona Mala', cedula='8-999-999', celular='6000-0000', phone='6000-0000')
        self.assertEqual((self.cliente.name, self.cliente.vat), ('Rosa María Prueba', '8-765-1234'))
        for privado in ('765-1234', '1234"', 'María', 'rosa.prueba', 'portón'):
            self.assertNotIn(privado, self.crudo(compra._como_lo_ve()))

    def test_esto_esta_mal_avisa_una_sola_vez(self):
        self.llenar()
        compra = self.compra()
        self.assertTrue(compra._esta_mal({'dato': 'cedula'})['ok'])
        self.assertTrue(compra._esta_mal({'dato': 'cedula'})['ok'])
        self.assertFalse(compra._esta_mal({'dato': 'vat'})['ok'])
        self.assertEqual(self.notas().count('está mal'), 1)
        self.assertEqual(self.cliente.vat, '8-765-1234')

    def test_corrige_solo_lo_que_ella_misma_puso(self):
        compra = self.compra()
        self.escribe(compra, nombre='Rosa Marja Prueba', cedula='8-765-4321', correo='rosa.p@gmail.com')
        self.escribe(compra, nombre='Rosa María Prueba', cedula='8-765-4322')
        self.assertEqual((self.cliente.name, self.cliente.vat), ('Rosa María Prueba', '8-765-4322'))
        self.cliente.vat = '8-765-9999'   # la corrigió el equipo
        self.escribe(compra, cedula='8-765-4321')
        self.assertEqual(self.cliente.vat, '8-765-9999')

    def test_otro_correo_es_solo_para_este_pedido(self):
        self.llenar()
        compra = self.compra()
        r = self.escribe(compra, correo='contador@mi-empresa.com.pa')
        self.assertTrue(r['ok'], r)
        self.assertEqual(self.cliente.email, 'rosa.prueba@gmail.com')
        contacto = self.orden.partner_invoice_id
        self.assertEqual((contacto.parent_id, contacto.email), (self.cliente, 'contador@mi-empresa.com.pa'))
        self.assertTrue(r['estado']['datos']['correo']['solo_este_pedido'])
        self.escribe(compra, correo='rosa.prueba@gmail.com')
        self.assertEqual(self.orden.partner_invoice_id, self.cliente)

    def test_el_correo_con_un_error_de_dedo_se_sugiere(self):
        compra = self.compra()
        error = self.escribe(compra, correo='rosa@gmial.com')['errores']['correo']
        self.assertEqual((error['sugerencia'], error['seguro']), ('rosa@gmail.com', True))
        self.assertFalse(self.cliente.email)
        r = self.escribe(compra, correo='rosa@livr.com', correo_seguro='rosa@livr.com')
        self.assertNotIn('correo', r['errores'])
        self.assertEqual(self.cliente.email, 'rosa@livr.com')
        self.assertIn('correo', self.escribe(compra, correo='no tengo')['errores'])

    def test_pasaporte_extranjera_y_ruc(self):
        compra = self.compra()
        self.assertIn('Pasaporte', self.escribe(compra, cedula='AB123456', tipo='cedula')['errores']['cedula'][
            'mensaje'])
        for tipo, escrito, queda in (('pasaporte', 'ab 123456', 'AB123456'), ('cedula', 'e 8 123456', 'E-8-123456')):
            self.assertNotIn('cedula', self.escribe(compra, cedula=escrito, tipo=tipo)['errores'])
            self.assertEqual(self.cliente.vat, queda)

    def test_una_cedula_guardada_sin_guiones_solo_acepta_los_guiones(self):
        self.vaciar(vat='8123456')
        compra = self.compra()
        self.assertIn('No es la misma', self.escribe(compra, cedula='8-999-456')['errores']['cedula']['mensaje'])
        self.assertEqual(self.cliente.vat, '8123456')
        self.escribe(compra, cedula='8-123-456')
        self.assertEqual(self.cliente.vat, '8-123-456')

    def test_html_en_el_nombre_no_entra(self):
        compra = self.compra()
        for malo in ('<script>alert(1)</script> Rosa', 'Rosa <b>Pérez</b>', 'Rosa Pérez {{7*7}}', 'Rosa =cmd()',
                     'Rosa 123', 'R' * 200 + ' Pérez'):
            self.assertIn('nombre', self.escribe(compra, nombre=malo)['errores'], malo)
        self.assertEqual(self.cliente.name, 'Rosa')
        for bueno in ("María José D'Angelo", 'Ñato Núñez-Pérez', 'José Á. Quirós'):
            self.assertNotIn('nombre', self.escribe(compra, nombre=bueno)['errores'], bueno)

    def test_la_cedula_de_otra_ficha_no_se_une_ni_se_dice(self):
        otra = self.env['res.partner'].create({'name': 'Pedro Pablo Ajeno', 'vat': '8-765-432',
                                               'email': 'pedro.ajeno@gmail.com'})
        compra = self.compra()
        r = self.escribe(compra, nombre='Rosa María Prueba', cedula='8 765 432', correo='pedro.ajeno@gmail.com')
        self.assertTrue(r['ok'], r)
        self.assertNotIn('Pedro', self.crudo(r))
        self.assertNotIn('ficha', self.crudo(r))
        self.assertFalse(self.cliente.vat or self.cliente.email)
        self.assertEqual(self.orden.dcasa_compra_cedula, '8-765-432')
        self.assertEqual(self.orden.partner_invoice_id.email, 'pedro.ajeno@gmail.com')
        self.assertEqual((otra.vat, otra.email), ('8-765-432', 'pedro.ajeno@gmail.com'))
        self.assertIn('Pedro', self.notas())
        self.marcar(compra)
        self.assertTrue(compra._como_lo_ve()['puede_pagar'], 'la compra sigue')

    def test_dos_pestanas_a_la_vez(self):
        compra = self.compra()
        vieja = compra.version
        self.escribe(compra, nombre='Rosa María Prueba')
        r = compra._guardar_datos({'version': vieja, 'nombre': 'Rosa Vieja Pestaña'})
        self.assertIn('otra ventana', r['aviso'])
        self.assertEqual(self.cliente.name, 'Rosa María Prueba')

    def test_al_chat_nunca_llega_un_dato_suyo(self):
        """Ese hilo lo lee también el asistente."""
        compra = self.compra()
        self.sus_datos(compra)
        self.marcar(compra)
        self.escribe(compra, correo='contador@mi-empresa.com.pa')
        compra._esta_mal({'dato': 'cedula'})
        self.assertTrue(compra._pagar({'huella': compra._huella_del_pedido()})['ok'])
        avisos = ' '.join(m.texto or '' for m in self.conv.mensaje_ids if m.tipo == 'aviso')
        self.assertIn('completó sus datos', avisos)
        self.assertIn('pasó a pagar', avisos)
        for privado in ('765-1234', 'rosa.prueba', 'contador@', 'María', 'portón'):
            self.assertNotIn(privado, avisos)
        self.assertIn('8-765-1234', self.notas(), 'el equipo sí lo ve, en el pedido')

    def test_tapados(self):
        self.assertEqual(nombre_tapado('Marta Prueba Pérez'), 'Marta P••• P•••')
        self.assertEqual(correo_tapado('marta.prueba@gmail.com'), 'm•••a@gmail.com')
        self.assertEqual(telefono_tapado('+507 6123-4567'), '+507 ••••-4567')
        self.assertEqual(referencia_tapada('Casa 24, portón negro'), 'Casa 2•••')

    def test_los_enlaces_viejos_se_borran(self):
        compra = self.compra()
        compra.vence = fields.Datetime.now() - timedelta(days=400)
        self.env.cr.execute("UPDATE dcasa_compra_enlace SET create_date = now() - interval '400 days' WHERE id = %s",
                            [compra.id])
        self.env.invalidate_all()
        self.env['dcasa.compra.enlace']._gc_enlaces_viejos()
        self.assertFalse(compra.exists())

    def test_el_mapa_con_un_error_no_deja_nada_a_medias(self):
        compra = self.compra()
        with patch.object(type(compra), '_casa_marcada', side_effect=UserError('x')), \
                self.assertRaises(UbicacionInvalida), self.env.cr.savepoint():
            self.marcar(compra)
        self.env.invalidate_all()
        self.assertFalse(self.cliente._dcasa_ubic_punto())
