"""Corregir una cotización no choca con su pago ni pisa a una persona del equipo (2026-12-26).

* El asistente la aparta antes de cambiarla; el pago en línea y el comprobante, al nacer. El segundo recibe «no pude
  serializar» y su petición se repite entera: la API de Juan deja subir ese error en vez de contestar «inesperado».
* Lo que una persona cambió sin dejar huella en las líneas que quedan (borró una, cambió la lista de precios) cuenta.
* Un combo con el envío ya puesto: las piezas debajo de su combo y el envío al final.

Productos, lugares y precios inventados. ``TestCorregirYCobrarDeVerdad`` usa dos conexiones y escribe de verdad (lo
borra al terminar): solo corre con ``DCASA_PRUEBA_CONCURRENCIA=1``."""
import os
import unittest
from unittest.mock import patch

from psycopg2.errors import SerializationFailure

from odoo import SUPERUSER_ID, Command, api
from odoo.addons.dcasa_brian.models.registro import CLAVE_REPETIR
from odoo.modules.registry import Registry
from odoo.tests import tagged
from odoo.tests.common import BaseCase, get_db_name
from odoo.tools import mute_logger

from .test_cierre_venta import CierreCase
from .test_combos_caleb import CombosCalebCase

APARTAR = 'UPDATE sale_order SET write_date = write_date'


@tagged('post_install', '-at_install')
class TestApartarLaCotizacion(CierreCase):

    def aparta(self, hacer):
        """¿``hacer`` tocó la fila del pedido con el UPDATE que no cambia nada?"""
        consultas = []
        original = type(self.env.cr).execute

        def execute(cursor, query, *args, **kw):
            consultas.append(str(query))
            return original(cursor, query, *args, **kw)

        with patch.object(type(self.env.cr), 'execute', execute):
            hacer()
        return any(APARTAR in consulta for consulta in consultas)

    def pago(self, orden, **valores):
        return self.env['payment.transaction'].sudo().create({
            'provider_id': self.env.ref('payment.payment_provider_transfer').id,
            'payment_method_id': self.env.ref('payment.payment_method_unknown').id,
            'reference': f'{orden.name}-{len(orden.sudo().transaction_ids)}', 'currency_id': orden.currency_id.id,
            'amount': orden.amount_total, 'partner_id': orden.partner_id.id, 'operation': 'online_direct',
            'sale_order_ids': [Command.set(orden.ids)], **valores})

    def test_la_aparta_quien_corrige_y_quien_cobra(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.assertFalse(self.aparta(lambda: self.cotizar({'codigo': 'ZZ-SOFA'})), 'la misma: no cambia nada')
        self.assertTrue(self.aparta(lambda: self.cotizar({'codigo': 'ZZ-MESA'})), 'corregirla')
        self.assertTrue(self.aparta(lambda: self.pago(orden)), 'el pago en línea')
        self.assertTrue(self.aparta(lambda: self.env['dcasa.pago.validacion'].sudo().create({
            'conversacion_id': self.conv.id, 'partner_id': orden.partner_id.id, 'orden_id': orden.id})), 'comprobante')

    def test_el_pago_de_un_pedido_que_no_es_del_asistente_no_la_aparta(self):
        orden = self.cotizacion_de_una_vendedora('ZZ-SOFA')
        self.assertFalse(self.aparta(lambda: self.pago(orden)))

    def test_mientras_se_abre_el_cobro_de_yappy_ya_no_se_corrige(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        tx = self.pago(orden)
        self.assertEqual(orden._dcasa_cobro_en_marcha(), '', 'una transacción recién creada todavía no cobra nada')
        if 'dcasa_yappy_orden' not in tx._fields:
            self.skipTest('sin dcasa_pago_yappy')
        tx.dcasa_yappy_orden = 'PRUEBA123'
        self.assertEqual(orden._dcasa_cobro_en_marcha(), 'en_proceso')
        self.assertEqual(self.cotizar({'codigo': 'ZZ-MESA'})['motivo'], 'ya_pago')
        self.assertEqual(orden.order_line.product_id, self.sofa.product_variant_id)

    def choca(self, **contexto):
        herramientas = self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=self.conv.id, **contexto)
        with patch.object(type(self.env['sale.order']), '_dcasa_apartar_cotizacion',
                          side_effect=SerializationFailure('could not serialize access')):
            return herramientas.ejecutar('juan_cotizar', {'lineas': [{'codigo': 'ZZ-MESA'}]}, canal='juan')

    def test_el_choque_sube_solo_si_quien_llama_repite_la_peticion(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        with self.assertRaises(SerializationFailure):
            self.choca(**{CLAVE_REPETIR: True})
        with mute_logger('odoo.addons.dcasa_brian.models.registro'):
            self.assertIn('inesperado', self.choca()['error'])

    def test_lo_que_cambio_una_persona_aunque_no_quede_en_las_lineas(self):
        self.cotizar({'codigo': 'ZZ-SOFA'}, {'codigo': 'ZZ-MESA'})
        (orden,) = self.ordenes()
        orden.order_line.filtered(lambda ln: ln.product_id == self.mesa.product_variant_id).with_user(
            self.vendedora).sudo().unlink()
        self.assertNotIn(self.vendedora, orden.order_line.write_uid | orden.order_line.create_uid)   # no lo dicen
        self.assertEqual(self.cotizar({'codigo': 'ZZ-MESA'})['motivo'], 'cotizacion_de_una_persona')
        self.assertEqual(orden.order_line.product_id, self.sofa.product_variant_id)


@tagged('post_install', '-at_install')
class TestOrdenDeLasLineas(CierreCase, CombosCalebCase):

    def nombres(self, orden):
        return [('envio' if ln._dcasa_es_envio() else ln.product_id)
                for ln in orden.order_line.sorted(lambda ln: (ln.sequence, ln.id))]

    def test_de_un_producto_a_un_combo_con_el_envio_puesto(self):
        orden = self.pedido_completo()
        envios = len(orden.order_line.filtered(lambda ln: ln._dcasa_es_envio()))
        self.assertTrue(envios)
        self.assertTrue(self.cotizar({'codigo': 'ZZ-CNUBE', 'opcion': 'S'})['actualizada'])
        quedan = self.nombres(orden)
        self.assertEqual(quedan[:3], [self.combo.product_variant_id, self.s, self.toallitas.product_variant_id])
        self.assertTrue(quedan[3:])
        self.assertEqual(set(quedan[3:]), {'envio'})

    def test_un_combo_de_cada_talla_no_se_intercalan(self):
        self.cotizar({'codigo': 'ZZ-CNUBE', 'opcion': 'S'}, {'codigo': 'ZZ-CNUBE', 'opcion': 'RN'})
        (orden,) = self.ordenes()
        combo, toallitas = self.combo.product_variant_id, self.toallitas.product_variant_id
        self.assertEqual(self.nombres(orden), [combo, self.s, toallitas, combo, self.rn, toallitas])


@tagged('post_install', '-at_install')
class TestCorregirNoSubeElPrecio(CierreCase, CombosCalebCase):
    """Corregir rehace las líneas al precio de hoy: lo que la clienta no cambió no puede subirle (2026-12-28)."""

    def foto(self, orden):
        return sorted((ln.id, ln.product_id.id, ln.product_uom_qty, ln.price_unit) for ln in orden.order_line)

    def test_si_subio_lo_que_se_queda_no_se_corrige_y_lo_ve_una_persona(self):
        orden = self.pedido_completo()
        antes, total = self.foto(orden), orden.amount_total
        self.sofa.list_price += 100
        datos = self.cotizar({'codigo': 'ZZ-SOFA'}, {'codigo': 'ZZ-MESA'})
        self.assertEqual((datos['creada'], datos['motivo']), (False, 'cambio_el_precio'), datos)
        self.assertIn('pasar_a_vendedora', datos['mensaje'])
        self.assertIn(orden.name, datos['mensaje'])
        self.assertEqual(self.ordenes(), orden, 'ni otra al lado')
        orden.invalidate_recordset()
        self.assertEqual((self.foto(orden), orden.amount_total), (antes, total), 'queda intacta')

    def test_si_subio_lo_que_ya_no_lleva_o_algo_bajo_se_corrige(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.sofa.list_price += 100
        self.assertTrue(self.cotizar({'codigo': 'ZZ-MESA'})['actualizada'], 'el sofá ya no va')
        self.mesa.list_price -= 10
        self.assertTrue(self.cotizar({'codigo': 'ZZ-MESA', 'cantidad': 2})['actualizada'], 'bajó: se le da lo de hoy')

    def test_con_un_combo(self):
        self.cotizar({'codigo': 'ZZ-CNUBE', 'opcion': 'S'})
        (orden,) = self.ordenes()
        self.assertTrue(self.cotizar({'codigo': 'ZZ-CNUBE', 'opcion': 'S'}, {'codigo': 'ZZ-MESA'})['actualizada'])
        antes = self.foto(orden)
        self.combo.list_price += 5
        datos = self.cotizar({'codigo': 'ZZ-CNUBE', 'opcion': 'S'})
        self.assertEqual(datos.get('motivo'), 'cambio_el_precio', datos)
        orden.invalidate_recordset()
        self.assertEqual(self.foto(orden), antes)


@unittest.skipUnless(os.environ.get('DCASA_PRUEBA_CONCURRENCIA'), 'Opt-in: escribe datos de verdad.')
@tagged('post_install', '-at_install')
class TestCorregirYCobrarDeVerdad(BaseCase):
    """Dos conexiones de verdad, cada una con su foto tomada ANTES de que la otra escriba."""

    def setUp(self):
        super().setUp()
        self.registry = Registry(get_db_name())
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            self.juan_id = env.ref('dcasa_conversaciones.user_juan').id
            self.cliente_id = env['res.partner'].create({'name': 'Zz concurrencia corregir'}).id
            self.productos = env['product.product'].create([
                {'name': 'Zz concurrencia A', 'type': 'consu', 'list_price': 10.0},
                {'name': 'Zz concurrencia B', 'type': 'consu', 'list_price': 10.0}]).ids   # mismo precio, mismo total
            self.orden_id = env['sale.order'].with_user(self.juan_id).sudo().create({
                'partner_id': self.cliente_id,
                'order_line': [Command.create({'product_id': self.productos[0], 'product_uom_qty': 1})]}).id
        self.addCleanup(self.limpiar)

    def limpiar(self):
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            orden = env['sale.order'].browse(self.orden_id)
            env['dcasa.pago.validacion'].search([('orden_id', '=', orden.id)]).unlink()
            orden.transaction_ids.unlink()
            orden.action_cancel()
            orden.unlink()
            env['product.product'].browse(self.productos).unlink()
            env['res.partner'].browse(self.cliente_id).unlink()

    def conexion(self, usuario=SUPERUSER_ID):
        cr = self.registry.cursor()
        self.addCleanup(cr.close)
        env = api.Environment(cr, usuario, {})
        orden = env['sale.order'].sudo().browse(self.orden_id)
        self.assertFalse(orden._dcasa_cobro_en_marcha())   # aquí se toma la foto
        return env, orden

    def corregir(self, env, orden):
        env['brian.herramientas']._j_actualizar_cotizacion(
            orden, [(env['product.product'].browse(self.productos[1]), 1)])
        env.flush_all()

    def pagar(self, env, orden):
        env['payment.transaction'].create({
            'provider_id': env.ref('payment.payment_provider_transfer').id,
            'payment_method_id': env.ref('payment.payment_method_unknown').id, 'reference': f'ZZCONC-{orden.id}',
            'currency_id': orden.currency_id.id, 'amount': orden.amount_total, 'partner_id': orden.partner_id.id,
            'operation': 'online_direct', 'state': 'pending', 'sale_order_ids': [Command.set(orden.ids)]})
        env.flush_all()

    def comprobante(self, env, orden):
        env['dcasa.pago.validacion'].create({'partner_id': orden.partner_id.id, 'orden_id': orden.id})
        env.flush_all()

    def test_el_segundo_siempre_se_entera(self):
        for cobrar in (self.pagar, self.comprobante):
            for primero, segundo in ((cobrar, self.corregir), (self.corregir, cobrar)):
                with self.subTest(primero=primero.__name__, segundo=segundo.__name__):
                    entorno_1, orden_1 = self.conexion(self.juan_id if primero == self.corregir else SUPERUSER_ID)
                    entorno_2, orden_2 = self.conexion(self.juan_id if segundo == self.corregir else SUPERUSER_ID)
                    primero(entorno_1, orden_1)
                    entorno_1.cr.commit()
                    with mute_logger('odoo.sql_db'), self.assertRaises(SerializationFailure):
                        segundo(entorno_2, orden_2)
                    entorno_2.cr.rollback()
                    with self.registry.cursor() as cr:      # la siguiente vuelta empieza sin cobro
                        env = api.Environment(cr, SUPERUSER_ID, {})
                        env['dcasa.pago.validacion'].search([('orden_id', '=', self.orden_id)]).unlink()
                        env['sale.order'].browse(self.orden_id).transaction_ids.unlink()
