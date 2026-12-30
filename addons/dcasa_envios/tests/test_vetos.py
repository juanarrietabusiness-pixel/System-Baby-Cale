"""Lugares a donde no enviamos (el dueño, 2026-12-30): el motor que los reconoce, la pantalla, quién los cambia y
las puertas donde se exigen: la calculadora, la cotización, la tienda y el enlace del pedido. Lugares inventados."""
from unittest.mock import patch

from lxml import etree

from odoo.addons.dcasa_brian.models.registro import BrianError
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from ..motor import vetos as V
from ..motor.vetos import Conocidos
from .common import EnviosComun, importar


def veto(nombre, nivel='lugar', alcance='todo', **zona):
    return {'id': zona.pop('id', 1), 'nombre': nombre, 'nivel': nivel, 'alcance': alcance, 'alias': (), 'corr': '',
            'dist': '', 'prov': '', 'lugar_id': False, **zona}


def lugar_de(nombre, corr='', dist='', prov='', tipo='barrio', **otros):
    return {'nombre': nombre, 'corr': corr, 'dist': dist, 'prov': prov, 'tipo': tipo, **otros}


@tagged('post_install', '-at_install')
class TestMotorDeVetos(TransactionCase):
    """``motor/vetos.py``: sin Odoo."""

    TABLA = [
        lugar_de('La Palma', dist='Chepigana', prov='Darién', tipo='corregimiento'),
        lugar_de('La Palma', dist='Las Tablas', prov='Los Santos', tipo='corregimiento'),
        lugar_de('Chepo Centro', 'Chepo', 'Chepo', 'Panamá'),
        lugar_de('Tortí', dist='Chepo', prov='Panamá', tipo='corregimiento'),
        lugar_de('Bocas Town', 'Bocas del Toro', 'Bocas del Toro', 'Bocas del Toro'),
        lugar_de('Barrio Colón', dist='La Chorrera', prov='Panamá Oeste', tipo='corregimiento'),
        lugar_de('Cativá', dist='Colón', prov='Colón', tipo='corregimiento'),
    ]

    def dice(self, texto, *lista, **opciones):
        return [v['nombre'] for v in V.de_un_texto(texto, list(lista), Conocidos(self.TABLA), **opciones)]

    def test_sin_tildes_ni_mayusculas_y_palabra_entera(self):
        darien = veto('Darién', 'provincia')
        for texto in ('Darién', 'vivo en DARIEN', 'es para Metetí, darién.'):
            with self.subTest(texto=texto):
                self.assertEqual(self.dice(texto, darien), ['Darién'])
        for texto in ('Darienes', 'Adarien', '', '¿cuánto cuesta?'):
            with self.subTest(texto=texto):
                self.assertEqual(self.dice(texto, darien), [])

    def test_una_calle_o_un_barrio_con_ese_nombre_no_es_la_provincia(self):
        colon, herrera = veto('Colón', 'provincia'), veto('Herrera', 'provincia')
        for texto in ('Calle Colón, La Chorrera', 'Barrio Colón', 'Plaza Herrera', 'PH Colón', 'Isla Colón'):
            with self.subTest(texto=texto):
                self.assertEqual(self.dice(texto, colon, herrera, estricto=True), [])
        self.assertEqual(self.dice('Colón', colon, herrera), ['Colón'])
        self.assertEqual(self.dice('Calle 4, Colón', colon, herrera), ['Colón'])

    def test_la_via_hacia_una_provincia_no_es_la_provincia(self):
        darien = veto('Darién', 'provincia')
        for texto in ('Tortí, Chepo, vía a Darién', 'Chepo, carretera hacia Darién', 'Tortí, autopista a Darién km 5'):
            with self.subTest(texto=texto):
                self.assertEqual(self.dice(texto, darien, estricto=True), [])
        # Si no nombra otro lugar, o el que nombra también está vetado, sigue siendo Darién.
        for texto in ('vía a Darién', 'La Palma de Chepigana, carretera a Darién', 'el envío es hacia Darién',
                      'vivo en Chepo pero es para Darién', 'Chepo, vía a Darién, Darién'):
            with self.subTest(texto=texto):
                self.assertEqual(self.dice(texto, darien, estricto=True), ['Darién'])

    def test_la_palma_de_darien_no_veta_a_la_otra(self):
        palma = veto('La Palma', prov='Darién')
        self.assertEqual(self.dice('La Palma, Las Tablas', palma, estricto=True), [])
        self.assertEqual(self.dice('La Palma de Los Santos', palma, estricto=True), [])
        self.assertEqual(self.dice('La Palma, Darién', palma), ['La Palma'])
        # A secas: en el chat se le pregunta cuál; donde ya no hay a quién preguntar, no se promete.
        self.assertEqual(self.dice('La Palma', palma), [])
        self.assertEqual(self.dice('La Palma', palma, estricto=True), ['La Palma'])
        self.assertTrue(V.de_un_lugar(self.TABLA[0], [palma]))
        self.assertFalse(V.de_un_lugar(self.TABLA[1], [palma]))

    def test_cada_nivel_alcanza_lo_suyo(self):
        chepo, torti = self.TABLA[2], self.TABLA[3]
        self.assertTrue(V.de_un_lugar(torti, [veto('Chepo', 'distrito')]))
        self.assertFalse(V.de_un_lugar(torti, [veto('Chepo', 'corregimiento')]))
        self.assertTrue(V.de_un_lugar(chepo, [veto('chepo', 'corregimiento')]))
        self.assertTrue(V.de_un_lugar(self.TABLA[6], [veto('Colón', 'provincia')]))
        self.assertFalse(V.de_un_lugar(self.TABLA[5], [veto('Colón', 'provincia')]), 'Barrio Colón es de La Chorrera')
        self.assertTrue(V.de_un_lugar(torti, [veto('Panamá', 'provincia')]))
        self.assertFalse(V.de_un_lugar(self.TABLA[5], [veto('Panamá', 'provincia')]), 'Panamá Oeste es otra')

    def test_de_ninguna_forma_va_primero(self):
        encontrados = V.de_un_lugar(self.TABLA[3], [veto('Tortí', alcance='domicilio', id=1),
                                                    veto('Chepo', 'distrito', id=2)])
        self.assertEqual([v['id'] for v in encontrados], [2, 1])

    def test_el_pais_no_veta(self):
        self.assertEqual(self.dice('Calle 3, San Francisco, Panamá', veto('Panamá', 'provincia'), estricto=True), [])


class VetosComun(EnviosComun):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.importar()
        cls.Veto = cls.env['dcasa.envio.veto']
        cls.env['dcasa.envio.tarifa'].search([], limit=1).with_user(cls.gerencia).action_aprobar()
        cls.domicilio = cls.env['sale.order']._dcasa_envio_transportista()
        cls.producto = cls.env['product.product'].create({'name': 'Artículo de prueba', 'type': 'consu',
                                                          'list_price': 20.0})
        cls.clienta = cls.env['res.partner'].create({'name': 'Clienta Inventada', 'email': 'clienta@example.com',
                                                     'country_id': cls.env.ref('base.pa').id})

    def vetar(self, nombre, nivel='lugar', alcance='todo', **zona):
        return self.Veto.with_user(self.gerencia).create(
            {'name': nombre, 'nivel': nivel, 'alcance': alcance, **zona})

    def venta(self, **direccion):
        self.clienta.write(direccion)
        orden = self.env['sale.order'].create({'partner_id': self.clienta.id, 'order_line': [
            (0, 0, {'product_id': self.producto.id})]})
        return orden

    def retiro(self):
        return self.env['delivery.carrier'].create({
            'name': 'Retiro de prueba', 'fixed_price': 0.0,
            'product_id': self.env['product.product'].create({'name': 'Retiro', 'type': 'service'}).id})


@tagged('post_install', '-at_install')
class TestPantallaDeVetos(VetosComun):

    def test_de_fabrica_solo_los_cuatro_que_ya_estaban(self):
        ids = [self.env.ref(f'dcasa_envios.veto_{x}').id for x in ('darien', 'meteti', 'yaviza', 'la_palma')]
        self.assertEqual(self.Veto.with_context(active_test=False).browse(ids).mapped('name'),
                         ['Darién', 'Metetí', 'Yaviza', 'La Palma'])
        self.assertFalse(self.Veto._de_un_texto('Chepo', estricto=True), 'Chepo sigue por la agencia')

    def test_solo_gerencia_y_administradores_y_nunca_un_agente(self):
        registro = self.vetar('Costa Inventada')
        self.assertTrue(registro.with_user(self.vendedora).name, 'el equipo lo ve')
        for accion in (lambda v: v.create({'name': 'Otro'}), lambda v: v.browse(registro.id).action_quitar(),
                       lambda v: v.browse(registro.id).write({'name': 'Otro'})):
            with self.assertRaises(AccessError):
                accion(self.Veto.with_user(self.vendedora))
        self.patch(type(self.env['res.users']), '_brian_es_agente', lambda usuario: True)
        with self.assertRaisesRegex(AccessError, 'persona'):
            self.Veto.with_user(self.gerencia).create({'name': 'Otro'})
        with self.assertRaisesRegex(AccessError, 'persona'):
            registro.with_user(self.gerencia).action_quitar()

    def test_no_se_borra_y_queda_quien_y_cuando(self):
        registro = self.vetar('Costa Inventada', motivo='camino malo')
        with self.assertRaisesRegex(UserError, 'apáguelo'):
            registro.unlink()
        self.flush_tracking()
        antes = len(registro.message_ids)
        registro.with_user(self.gerencia).action_quitar()
        self.flush_tracking()
        self.assertFalse(registro.active)
        self.assertEqual(len(registro.message_ids), antes + 1)
        ultimo = registro.message_ids[0]
        self.assertEqual(ultimo.author_id, self.gerencia.partner_id)
        self.assertIn('active', ultimo.sudo().tracking_value_ids.field_id.mapped('name'))
        registro.with_user(self.gerencia).action_poner()
        self.assertTrue(registro.active)

    def flush_tracking(self):
        self.env.flush_all()
        self.cr.flush()

    def test_el_nombre_queda_como_en_la_tabla_y_no_se_repite(self):
        registro = self.vetar('arraijan', 'distrito')
        self.assertEqual((registro.name, registro.prov), ('Arraiján', 'Panamá Oeste'))
        self.assertIn('Alcanza', registro.alcanza_txt)
        with self.assertRaisesRegex(ValidationError, 'ya está'):
            self.vetar('ARRAIJÁN', 'distrito')
        self.assertIn('No está en la tabla', self.vetar('Isla de la Nada').alcanza_txt)
        with self.assertRaises(ValidationError):
            self.vetar('¿?')

    def test_quien_no_es_gerencia_no_ve_nuevo(self):
        for usuario, puede in ((self.vendedora, '0'), (self.gerencia, None)):
            for tipo in ('list', 'kanban', 'form'):
                arch = etree.fromstring(self.Veto.with_user(usuario).get_view(view_type=tipo)['arch'])
                self.assertEqual(arch.get('create'), puede, (usuario.name, tipo))

    def test_desde_la_ficha_y_la_lista_de_lugares(self):
        costa, ensayito = self.lugar('Costa Inventada'), self.lugar('San Ensayito')
        ventana = costa.with_user(self.gerencia).action_vetar()
        with Form(self.Veto.with_user(self.gerencia).with_context(**ventana['context'])) as ficha:
            ficha.alcance = 'todo'
        registro = ficha.record
        self.assertEqual((registro.name, registro.dist, registro.lugar_id), ('Costa Inventada', 'Panamá', costa))
        self.assertEqual((costa.precio_envio_txt, costa.veto_txt), ('No enviamos', 'No enviamos aquí'))
        (costa + ensayito).with_user(self.gerencia).action_vetar()       # la que ya estaba no se repite
        self.assertEqual(self.Veto.search_count([('name', '=', 'Costa Inventada')]), 1)
        self.assertTrue(ensayito.veto_txt)
        (costa + ensayito).with_user(self.gerencia).action_quitar_veto()
        self.assertFalse(costa.veto_txt or ensayito.veto_txt)
        self.assertNotEqual(costa.precio_envio_txt, 'No enviamos')
        with self.assertRaises(AccessError):
            costa.with_user(self.vendedora).action_vetar()
        self.vetar('San Miguelito', 'distrito')
        with self.assertRaisesRegex(UserError, 'San Miguelito'):
            ensayito.with_user(self.gerencia).action_quitar_veto()

    def test_la_calculadora_y_brian_dicen_que_no_enviamos(self):
        self.vetar('Costa Inventada', motivo='secreto')
        self.vetar('San Miguelito', 'distrito', 'domicilio')
        buscar = self.env['dcasa.envio.lugar'].with_user(self.vendedora).buscar_para_cotizar
        tarjeta = buscar('Costa Inventada')['resultados'][0]
        self.assertFalse(tarjeta['con_precio'])
        self.assertEqual(tarjeta['veto'], {'nombre': 'Costa Inventada', 'alcance': 'todo'})
        self.assertNotIn('secreto', str(tarjeta))
        cotizado = self.env['dcasa.envio.tarifa'].cotizar_lugar(self.lugar('San Ensayito'))
        self.assertEqual((cotizado['con_precio'], cotizado['motivo']), (False, 'vetado'))
        brian = self.env['brian.herramientas'].with_user(self.vendedora)
        self.assertIn('no enviamos aquí', str(brian._h_cotizar_envio(lugar='Costa Inventada')))
        self.assertIn('por la agencia sí', str(brian._h_cotizar_envio(lugar='San Ensayito')))
        # Lo demás sigue con su precio, y al quitar el veto vuelve.
        self.assertTrue(buscar('Villa Prueba II')['resultados'][0]['con_precio'])
        self.Veto.search([('name', '=', 'Costa Inventada')]).with_user(self.gerencia).action_quitar()
        self.assertTrue(buscar('Costa Inventada')['resultados'][0]['con_precio'])


@tagged('post_install', '-at_install')
class TestVentaVetada(VetosComun):

    def test_sin_vetos_o_a_otro_lado_vacio(self):
        orden = self.venta(street='Casa 1, Costa Inventada', city='Panamá')
        self.assertEqual(orden._dcasa_lugar_vetado(), '')
        self.vetar('San Ensayito')
        self.assertEqual(orden._dcasa_lugar_vetado(), '')

    def test_por_la_direccion_escrita(self):
        orden = self.venta(street='Casa 1, Costa Inventada', city='Panamá')
        self.assertTrue(orden._dcasa_envio_poner(self.lugar('Costa Inventada'), 12.0)['puesto'])
        self.vetar('Costa Inventada')
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Costa Inventada')
        self.assertIn('Por ahora no enviamos a Costa Inventada', orden._dcasa_mensaje_vetado())
        with self.assertRaisesRegex(ValidationError, 'no enviamos a Costa Inventada'):
            orden._check_cart_is_ready_to_be_paid()
        orden._dcasa_envio_lineas().unlink()
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Costa Inventada', 'todavía sin envío: por lo que escribió')
        self.clienta.street = 'Calle Costa Inventada 4'
        self.assertEqual(orden._dcasa_lugar_vetado(), '', 'una calle que se llama así no es el lugar')

    def test_la_provincia_de_la_direccion_manda(self):
        self.vetar('Colón', 'provincia')
        provincias = self.env.ref('base.pa').state_ids
        colon, oeste = (provincias.filtered(lambda p, n=n: p.name == n)[:1] for n in ('Colón', 'Panamá Oeste'))
        if not colon or not oeste:
            self.skipTest('Sin las provincias de Panamá.')
        orden = self.venta(street='Casa 2', city='', state_id=colon.id)
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Colón')
        self.clienta.write({'street': 'Frente a Colón, casa 2', 'city': 'La Chorrera', 'state_id': oeste.id})
        self.assertEqual(orden._dcasa_lugar_vetado(), '')

    def test_por_el_lugar_del_envio(self):
        costa = self.lugar('Costa Inventada')
        orden = self.venta(street='Casa 1')
        self.assertTrue(orden._dcasa_envio_poner(costa, 12.0)['puesto'])
        self.vetar('Santa Prueba', 'corregimiento')
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Santa Prueba')
        otra = self.venta(street='Casa 1')
        self.assertEqual(otra._dcasa_envio_poner(costa, 12.0), {'puesto': False, 'motivo': 'vetado'})
        self.assertFalse(otra._dcasa_envio_lineas())
        self.assertTrue(otra._dcasa_envio_poner(self.lugar('Villa Prueba II'), 5.0)['puesto'])

    def test_retiro_nunca(self):
        self.vetar('Costa Inventada')
        orden = self.venta(street='Costa Inventada')
        orden.set_delivery_line(self.retiro(), 0.0)
        self.assertEqual(orden._dcasa_lugar_vetado(), '')
        with patch.object(type(orden), '_get_delivery_methods', lambda ventas: ventas.carrier_id):
            orden._check_cart_is_ready_to_be_paid()

    def test_la_agencia_solo_si_es_de_ninguna_forma(self):
        orden = self.venta(street='Casa 1')
        solo_agencia = self.vetar('Distrito Lejano', 'distrito', 'domicilio')
        self.assertTrue(orden._dcasa_envio_agencia_poner('Agencia X', 'Distrito Lejano', 3.0)['puesto'])
        self.assertEqual(orden._dcasa_lugar_vetado(), '')
        solo_agencia.with_user(self.gerencia).alcance = 'todo'
        self.assertEqual(orden._dcasa_lugar_vetado(), 'Distrito Lejano')
        self.assertEqual(self.venta(street='Casa 1')._dcasa_envio_agencia_poner('Agencia X', 'Distrito Lejano', 3.0),
                         {'puesto': False, 'motivo': 'vetado'})
        # La dirección de su ficha no cuenta: va a donde dice la agencia.
        self.vetar('Costa Inventada')
        otra = self.venta(street='Costa Inventada')
        otra._dcasa_envio_agencia_poner('Agencia X', 'Pueblo Seguro', 3.0)
        self.assertEqual(otra._dcasa_lugar_vetado(), '')

    def test_lo_pagado_o_con_un_pago_en_marcha_no_se_frena(self):
        self.vetar('Costa Inventada')
        orden = self.venta(street='Costa Inventada')
        proveedor = self.env['payment.provider'].create({'name': 'Prueba', 'code': 'none'})
        metodo = self.env['payment.method'].search([], limit=1) or self.env['payment.method'].create(
            {'name': 'Prueba', 'code': 'prueba'})
        transaccion = self.env['payment.transaction'].create({
            'provider_id': proveedor.id, 'payment_method_id': metodo.id, 'reference': 'veto-1', 'state': 'draft',
            'amount': orden.amount_total, 'currency_id': orden.currency_id.id, 'partner_id': self.clienta.id,
            'sale_order_ids': [(6, 0, orden.ids)]})
        self.assertTrue(orden._dcasa_lugar_vetado(), 'abrir la página del pago no es pagar')
        for estado in ('pending', 'authorized', 'done'):
            # Directo: el proveedor de prueba no maneja pagos «autorizados».
            self.env.cr.execute('UPDATE payment_transaction SET state = %s WHERE id = %s', (estado, transaccion.id))
            transaccion.invalidate_recordset()
            self.assertEqual(orden._dcasa_lugar_vetado(), '', estado)
        confirmada = self.venta(street='Costa Inventada')
        confirmada.action_confirm()
        self.assertEqual((confirmada.state, confirmada._dcasa_lugar_vetado()), ('sale', ''))

    def test_el_envio_a_domicilio_no_tiene_precio(self):
        self.vetar('Costa Inventada', alcance='domicilio')
        orden = self.venta(street='Costa Inventada')
        tarifa = self.domicilio.rate_shipment(orden)
        self.assertFalse(tarifa['success'])
        self.assertIn('no llevamos a domicilio a Costa Inventada', tarifa['error_message'])
        ventana = self.env['choose.delivery.carrier'].create({'order_id': orden.id, 'carrier_id': self.domicilio.id})
        with self.assertRaisesRegex(UserError, 'No enviamos a domicilio a Costa Inventada'):
            ventana.button_confirm()
        self.assertFalse(orden._dcasa_envio_lineas())
        self.clienta.street = 'Villa Prueba II'
        self.assertTrue(self.domicilio.rate_shipment(orden)['success'])

    def test_la_excepcion_de_gerencia_con_nota(self):
        self.vetar('Costa Inventada')
        orden = self.venta(street='Costa Inventada')
        self.assertEqual(orden.dcasa_veto_txt, 'Costa Inventada')
        ventana = orden.with_user(self.gerencia).action_dcasa_envio_excepcion()
        self.assertEqual(ventana['res_model'], 'dcasa.envio.excepcion')
        with self.assertRaises(AccessError):
            orden.with_user(self.vendedora).action_dcasa_envio_excepcion()
        with self.assertRaises(AccessError):
            orden.with_user(self.vendedora)._dcasa_poner_excepcion('porque sí')
        with self.assertRaises(AccessError):
            orden.with_user(self.gerencia).write({'dcasa_veto_excepcion_nota': 'a mano'})
        with self.assertRaisesRegex(UserError, 'por qué'):
            orden.with_user(self.gerencia)._dcasa_poner_excepcion('  ')
        asistente = self.env['dcasa.envio.excepcion'].with_user(self.gerencia).create(
            {'orden_id': orden.id, 'nota': 'va con un familiar'})
        self.assertEqual(asistente.lugar, 'Costa Inventada')
        asistente.action_confirmar()
        self.assertEqual((orden._dcasa_lugar_vetado(), orden.dcasa_veto_excepcion_por), ('', self.gerencia))
        self.assertIn('va con un familiar', orden.message_ids[0].body)
        self.assertTrue(orden._dcasa_envio_poner(self.lugar('Costa Inventada'), 12.0)['puesto'])
        with patch.object(type(orden), '_get_delivery_methods', lambda ventas: ventas.carrier_id):
            orden._check_cart_is_ready_to_be_paid()
        # Solo esa venta y solo ese lugar.
        self.assertTrue(self.venta(street='Costa Inventada')._dcasa_lugar_vetado())
        self.assertFalse(orden.copy().dcasa_veto_excepcion_ids)
        self.vetar('San Ensayito')
        orden._dcasa_envio_lineas().unlink()
        self.clienta.street = 'San Ensayito'
        self.assertEqual(orden._dcasa_lugar_vetado(), 'San Ensayito')

    def test_un_agente_no_pone_la_excepcion(self):
        self.vetar('Costa Inventada')
        orden = self.venta(street='Costa Inventada')
        self.patch(type(self.env['res.users']), '_brian_es_agente', lambda usuario: True)
        with self.assertRaisesRegex(AccessError, 'persona'):
            orden.with_user(self.gerencia)._dcasa_poner_excepcion('por favor')

    def test_no_se_paga_ni_se_firma(self):
        """Si solo se quitara el pago, la firma confirmaría la venta sin cobrar."""
        orden = self.venta(street='Costa Inventada')
        orden.write({'require_payment': True, 'require_signature': True})
        self.assertTrue(orden._has_to_be_paid() and orden._has_to_be_signed())
        self.vetar('Costa Inventada')
        self.assertFalse(orden._has_to_be_paid() or orden._has_to_be_signed())


@tagged('post_install', '-at_install')
class TestHerramientasDeVetos(VetosComun):

    def herramientas(self, usuario):
        return self.env['brian.herramientas'].with_user(usuario)

    def test_ver_vetar_y_quitar(self):
        gerencia = self.herramientas(self.gerencia)
        hecho = gerencia._h_vetar_lugar_de_envio('distrito lejano', alcance='domicilio', motivo='muy lejos')
        self.assertEqual((hecho['vetado']['lugar'], hecho['vetado']['que_es']), ('Distrito Lejano', 'distrito'))
        visto = self.herramientas(self.vendedora)._h_ver_lugares_sin_envio('Distrito Lejano')
        self.assertEqual((visto['enviamos_a_domicilio'], visto['enviamos_por_la_agencia']), (False, True))
        nombres = [f['lugar'] for f in gerencia._h_ver_lugares_sin_envio()['no_enviamos_a']]
        self.assertIn('Distrito Lejano', nombres)
        self.assertEqual(gerencia._h_quitar_veto_de_envio('Distrito Lejano'), {'quitado': 'Distrito Lejano'})
        self.assertTrue(gerencia._h_ver_lugares_sin_envio('Distrito Lejano')['enviamos_a_domicilio'])
        with self.assertRaisesRegex(BrianError, 'no está vetado'):
            gerencia._h_quitar_veto_de_envio('Distrito Lejano')
        # Otra vez: es el mismo registro, encendido.
        antes = self.Veto.with_context(active_test=False).search_count([])
        gerencia._h_vetar_lugar_de_envio('Distrito Lejano')
        self.assertEqual(self.Veto.with_context(active_test=False).search_count([]), antes)

    def test_donde_queda(self):
        partir = self.herramientas(self.gerencia)._veto_queda_en
        for texto, esperado in ((None, ('', '')), ('colon', ('', 'Colón')), ('Chepo', ('Chepo', '')),
                                ('Chepo, Panamá', ('Chepo', 'Panamá'))):
            self.assertEqual(partir(texto), esperado)
        with self.assertRaisesRegex(BrianError, 'queda_en'):
            partir('uno, dos, tres')
        hecho = self.herramientas(self.gerencia)._h_vetar_lugar_de_envio('La Palma', 'lugar', 'Las Tablas, Los Santos')
        self.assertEqual(hecho['vetado']['queda_en'], 'Las Tablas, Los Santos')

    def test_piden_confirmacion_y_solo_gerencia(self):
        for nombre in ('vetar_lugar_de_envio', 'quitar_veto_de_envio'):
            datos = getattr(type(self.env['brian.herramientas']), f'_h_{nombre}')._brian
            self.assertEqual(datos['nivel'], 'sensible')
            self.assertEqual(set(datos['grupos']), {'dcasa_base.group_gerencia', 'base.group_system'})
            self.assertFalse(datos.get('agentes'))
        politica = self.env['brian.politica'].with_user(self.gerencia)
        tarjeta = politica._resumir_vetar_lugar_de_envio({'lugar': 'Costa Inventada', 'queda_en': 'Panamá'})
        self.assertIn('No enviar más a Costa Inventada', tarjeta)
        self.assertIn('de ninguna forma', tarjeta)
        with self.assertRaisesRegex(BrianError, 'Gerencia'):
            self.env['brian.politica'].with_user(self.vendedora)._verificar_vetar_lugar_de_envio({'lugar': 'X uno'})
        self.patch(type(self.env['res.users']), '_brian_es_agente', lambda usuario: True)
        with self.assertRaisesRegex(BrianError, 'persona'):
            politica._verificar_vetar_lugar_de_envio({'lugar': 'Costa Inventada'})


@tagged('post_install', '-at_install')
class TestPaginasVetadas(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gerencia = new_test_user(cls.env, login='ger_vetos_web', groups='base.group_user,dcasa_base.group_gerencia')
        importar(cls.env, cls.gerencia)
        cls.producto = cls.env['product.product'].create({'name': 'Artículo web de prueba', 'type': 'consu',
                                                          'list_price': 20.0})
        cls.clienta = cls.env['res.partner'].create({'name': 'Clienta Web', 'email': 'web@example.com',
                                                     'street': 'Costa Inventada'})
        cls.orden = cls.env['sale.order'].create({
            'partner_id': cls.clienta.id, 'require_payment': True, 'require_signature': False,
            'prepayment_percent': 1.0, 'order_line': [(0, 0, {'product_id': cls.producto.id})]})
        cls.orden.action_quotation_sent()
        cls.veto = cls.env['dcasa.envio.veto'].create({'name': 'Costa Inventada'})

    def test_la_pagina_del_pedido_lo_dice_y_no_cobra(self):
        aviso = 'Por ahora no enviamos a Costa Inventada'
        for sufijo in ('', f'&payment_amount={self.orden.amount_total}'):
            pagina = self.url_open(self.orden.get_portal_url() + sufijo)
            self.assertEqual(pagina.status_code, 200)
            self.assertIn(aviso, pagina.text)
            self.assertNotIn('data-bs-target="#modalaccept"', pagina.text, 'sin botón de pagar')
        with mute_logger('odoo.http'):
            respuesta = self.url_open(
                f'/my/orders/{self.orden.id}/transaction', json={'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'access_token': self.orden.access_token, 'provider_id': None, 'payment_method_id': None,
                    'token_id': None, 'amount': self.orden.amount_total, 'flow': 'redirect',
                    'tokenization_requested': False, 'landing_route': '/my'}}).json()
        self.assertIn(aviso, respuesta['error']['data']['message'])
        self.assertFalse(self.orden.transaction_ids)
        self.veto.active = False
        pagina = self.url_open(self.orden.get_portal_url())
        self.assertNotIn(aviso, pagina.text)
        self.assertIn('data-bs-target="#modalaccept"', pagina.text)
