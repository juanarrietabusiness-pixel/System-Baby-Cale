"""El envío va aparte de las ventas (el dueño, 2026-12-10: «poder ver de forma separada los deliveries de las ventas y
que estas ventas no se vean infladas por lo que se paga en deliveries. Eso es algo muy importante.»).

El caso de siempre: una silla de $50 + ITBMS y un envío de $4 + ITBMS (todo inventado). En cada pantalla la venta es
$50 y el envío $4, aparte:

* el Inicio (la tarjeta de ventas, «Vendido hoy» de la vendedora, el ticket, cada vendedora y la ganancia);
* Por día (el día, el mes, cada factura o pedido y lo cobrado), Comparar y Estadísticas;
* lo que falta por cobrar y lo cobrado siguen siendo todo el dinero de la clienta (envío incluido): lo cobrado dice
  cuánto fue envío solo cuando se sabe (la factura pagada completa), y un abono no se reparte a ojo;
* el cuadre con Contabilidad sigue cuadrando: mientras la cuenta del motorizado esté vacía, Contabilidad cuenta el envío
  como venta y el Inicio lo dice aparte;
* un envío gratis por promoción (su línea en negativo) no baja la ganancia ni la venta.

Fechas fijas de 2025 (nada depende del reloj real, salvo «Vendido hoy») y una vendedora propia de la prueba.
"""
from datetime import date, time, timedelta

from odoo import Command, fields
from odoo.tests import tagged

from .test_inicio_por_rol import crear_usuario
from .test_por_dia import PorDiaCommon, en_panama

DIA = date(2025, 2, 19)
AHORA = en_panama(date(2025, 3, 10), time(11, 0))


class EnvioAparteCommon(PorDiaCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ana = crear_usuario(cls.env, 'vend_envio_aparte', 'dcasa_base.group_vendedora')
        cls.silla = cls.env['product.product'].create({
            'name': 'SILLA ENVIO APARTE', 'list_price': 50.0, 'standard_price': 30.0,
            'taxes_id': [Command.set(cls.itbms.ids)]})
        cls.envio = cls.env['product.product'].create({
            'name': 'ENVIO APARTE (PRUEBA)', 'type': 'service', 'list_price': 4.0,
            'taxes_id': [Command.set(cls.itbms.ids)]})

    def orden_con_envio(self, promocion=False):
        """La silla y su envío (una línea de envío, ``is_delivery``); con ``promocion``, el envío gratis (la misma línea
        en negativo, como la promoción del envío)."""
        lineas = [Command.create({'product_id': self.silla.id, 'product_uom_qty': 1}),
                  Command.create({'product_id': self.envio.id, 'product_uom_qty': 1, 'price_unit': 4.0,
                                  'is_delivery': True})]
        if promocion:
            lineas.append(Command.create({'product_id': self.envio.id, 'product_uom_qty': 1, 'price_unit': -4.0,
                                          'is_delivery': True}))
        orden = self.env['sale.order'].create({'partner_id': self.cliente.id, 'user_id': self.ana.id,
                                               'order_line': lineas})
        orden.action_confirm()
        return orden

    def vender_con_envio(self, dia=DIA, promocion=False, pagar=True):
        """Confirmada, facturada el ``dia`` y, si se pide, pagada completa ese mismo día."""
        orden = self.orden_con_envio(promocion)
        factura = orden._create_invoices()
        factura.invoice_date = dia
        factura.action_post()
        self.registrar(factura, dia, time(9, 0))
        if pagar:
            self.pagar(factura, factura.amount_total, dia, time(10, 0))
        return orden, factura


@tagged('post_install', '-at_install')
class TestEnvioAparte(EnvioAparteCommon):

    def test_la_factura_vende_50_y_el_envio_de_4_va_aparte(self):
        _orden, factura = self.vender_con_envio()
        self.assertEqual((factura.amount_untaxed, factura.amount_total), (54.0, 57.78), 'la factura lleva todo')
        for base in ('facturado', 'con_abonos', 'completadas'):
            with self.subTest(base=base):
                medida = self.medir(DIA, DIA, base, self.ana.id)
                self.assertEqual((medida['sin_itbms'], medida['itbms'], medida['total']), (50.0, 3.5, 53.5),
                                 'la venta es la silla: sin el envío')
                self.assertEqual((medida['envios'], medida['envios_total']), (4.0, 4.28), 'el envío, aparte')
                self.assertEqual((medida['cuantas'], medida['ticket']), (1, 50.0), 'el ticket tampoco lo lleva')
                self.assertEqual(medida['ganancia']['valor'], 20.0, '50 − 30: el envío no es ganancia')
                self.assertEqual(medida['cobrado'], 57.78, 'lo cobrado es todo el dinero que entró')
                (fila,) = medida['filas']
                self.assertEqual((fila['envio'], fila['envio_total'], fila['factura_sin_itbms'],
                                  fila['factura_total']), (4.0, 4.28, 54.0, 57.78))
                self.assertEqual(dict(self.tablero._por_vendedora(medida)), {self.ana.id: [1, 50.0]})
                self.assertNotIn('productos', medida, 'una sola cifra de ventas: la de sin el envío')

    def test_la_base_vendido_de_la_vendedora_tambien(self):
        orden, _factura = self.vender_con_envio()
        medida = self.tablero._medir(DIA, DIA, 'vendido', self.ana.id)
        self.assertEqual((medida['sin_itbms'], medida['itbms'], medida['total'], medida['envios']),
                         (50.0, 3.5, 53.5, 4.0))
        self.assertEqual(dict(self.tablero._por_vendedora(medida)), {self.ana.id: [1, 50.0]})
        # Sin los montos ya calculados (como lo llama la comisión web), da lo mismo.
        self.assertEqual(dict(self.tablero._por_vendedora({'pedidos': orden})), {self.ana.id: [1, 50.0]})

    def test_falta_por_cobrar_es_lo_que_debe_la_clienta_con_el_envio(self):
        _orden, factura = self.vender_con_envio(pagar=False)
        self.pagar(factura, 20.0, DIA, time(10, 0))
        medida = self.medir(DIA, DIA, 'con_abonos', self.ana.id)
        self.assertEqual(medida['sin_itbms'], 50.0)
        self.assertEqual(medida['falta_por_cobrar'], 37.78, '57.78 − 20: el envío también se le cobra a la clienta')

    def test_un_envio_gratis_no_baja_la_venta_ni_la_ganancia(self):
        _orden, factura = self.vender_con_envio(promocion=True)
        self.assertEqual(factura.amount_untaxed, 50.0)
        medida = self.medir(DIA, DIA, 'facturado', self.ana.id)
        self.assertEqual((medida['sin_itbms'], medida['envios']), (50.0, 0.0))
        self.assertEqual((medida['ganancia']['valor'], medida['ganancia']['neta']), (20.0, 50.0),
                         'la promoción del envío no es una rebaja de la silla')

    def test_el_cuadre_con_contabilidad_sigue_cuadrando(self):
        self.vender_con_envio()
        filas = self.tablero._filas(DIA, DIA, 'facturado')
        self.assertEqual(self.contabilidad(DIA, DIA), 54.0, 'sin la cuenta del motorizado, allá el envío es venta')
        self.assertIsNone(self.tablero._cuadre_con_contabilidad(DIA, DIA, filas), 'no es una diferencia')
        self.assertEqual(self.tablero._envios_en_contabilidad(filas), 4.0, 'pero se dice aparte')
        self.assertEqual(round(sum(fila['sin_itbms'] for fila in filas), 2), 50.0)

    def test_inicio_tarjeta_de_ventas(self):
        self.vender_con_envio()
        tarjeta = self.tablero.with_user(self.gerencia).ventas_del_periodo(
            'rango', str(DIA), str(DIA), base='facturado', vendedor=self.ana.id)
        self.assertEqual((tarjeta['actual']['sin_itbms'], tarjeta['actual']['envios']), (50.0, 4.0))
        self.assertNotIn('montos', tarjeta['actual'])
        self.assertIsNone(tarjeta['envios_en_contabilidad'], 'con una vendedora elegida no se cuadra')

    def test_vendido_hoy_de_la_vendedora(self):
        hoy = fields.Date.context_today(self.tablero.with_user(self.ana))
        self.vender_con_envio(dia=hoy)
        cifra = self.cifras(self.ana)['ventas_hoy']
        self.assertEqual((cifra['valor'], cifra['itbms'], cifra['total_con_itbms'], cifra['envios']),
                         (50.0, 3.5, 53.5, 4.0))

    def test_por_dia_el_dia_el_mes_y_cada_factura(self):
        self.vender_con_envio()
        mes = self.ger._por_dia('2025-02', 'facturado', self.ana.id, AHORA)
        dia = next(d for d in mes['dias'] if d['numero'] == DIA.day)
        self.assertEqual((dia['sin_itbms'], dia['total'], dia['envios']), (50.0, 53.5, 4.0))
        self.assertEqual((mes['total']['sin_itbms'], mes['total']['envios'], mes['total']['ticket']),
                         (50.0, 4.0, 50.0))
        self.assertEqual(mes['mejor']['sin_itbms'], 50.0)
        detalle = self.ger._del_dia(DIA, 'facturado', self.ana.id, AHORA.date())
        (fila,) = detalle['filas']
        self.assertEqual((fila['sin_itbms'], fila['total'], fila['envio'], fila['total_con_envio']),
                         (50.0, 53.5, 4.0, 57.78))
        self.assertEqual((detalle['total']['sin_itbms'], detalle['total']['envios']), (50.0, 4.0))

    def test_por_dia_vendido_los_pedidos_confirmados(self):
        orden = self.orden_con_envio()
        orden.date_order = self.en_utc(DIA, time(15, 0))
        mes = self.ger._por_dia('2025-02', 'confirmado', self.ana.id, AHORA)
        self.assertEqual((mes['total']['sin_itbms'], mes['total']['envios']), (50.0, 4.0))
        (fila,) = self.ger._del_dia(DIA, 'confirmado', self.ana.id, AHORA.date())['filas']
        self.assertEqual((fila['sin_itbms'], fila['envio'], fila['total_con_envio']), (50.0, 4.0, 57.78))

    def test_lo_cobrado_dice_cuanto_fue_envio_solo_cuando_se_sabe(self):
        _orden, factura = self.vender_con_envio(pagar=False)
        otro_dia = DIA + timedelta(days=1)
        self.pagar(factura, 20.0, DIA, time(10, 0))
        self.pagar(factura, 37.78, otro_dia, time(10, 0))
        self.assertEqual(self.ger._envios_cobrados(DIA, DIA), {'monto': 0.0, 'sin_separar': 1},
                         'un abono no se reparte a ojo')
        self.assertEqual(self.ger._envios_cobrados(otro_dia, otro_dia), {'monto': 0.0, 'sin_separar': 1})
        self.assertEqual(self.ger._envios_cobrados(DIA, otro_dia), {'monto': 4.28, 'sin_separar': 0},
                         'en los dos días se pagó completa: su envío entró entero, con su ITBMS')
        cobros = self.ger._cobros_por_forma(DIA, otro_dia, 'Cobrado')
        self.assertEqual((cobros['total'], cobros['envios']), (57.78, {'monto': 4.28, 'sin_separar': 0}))
        sin_permiso = self.tablero.with_user(self.ana)
        if not sin_permiso._puede('account.payment'):
            self.assertIsNone(sin_permiso._envios_cobrados(DIA, DIA))

    def test_comparar_pone_los_envios_en_su_fila(self):
        self.vender_con_envio()
        resultado = self.comparar('rango', AHORA.replace(tzinfo=None), vendedor=self.ana.id, a_desde=str(DIA),
                                  a_hasta=str(DIA), b_desde=str(DIA - timedelta(days=7)))
        filas = self.filas(resultado)
        self.assertEqual([f['clave'] for f in resultado['filas']][:3], ['ventas', 'envios', 'ganancia'])
        self.assertEqual((filas['ventas']['a'], filas['envios']['a'], filas['envios']['b']), (50.0, 4.0, 0.0))
        self.assertEqual(filas['ventas']['nota'], 'sin ITBMS ni envío')
        self.assertEqual(filas['envios']['nombre'], 'Envíos (del motorizado)')
        self.assertEqual((filas['ticket']['a'], filas['cobrado']['a']), (50.0, 57.78))
        self.assertEqual(filas['cobrado']['nota'], 'con ITBMS y envíos')
        # Sin envíos en ninguno de los dos lados, la fila no sale.
        vacio = self.comparar('rango', AHORA.replace(tzinfo=None), vendedor=self.ana.id,
                              a_desde=str(DIA - timedelta(days=1)), a_hasta=str(DIA - timedelta(days=1)),
                              b_desde=str(DIA - timedelta(days=8)))
        self.assertNotIn('envios', self.filas(vacio))

    def test_estadisticas(self):
        self.vender_con_envio()
        datos = self.ger._estadisticas(DIA, DIA, 'Ese día', 'rango', 'facturado', AHORA.date())
        resumen = datos['resumen']
        self.assertEqual((resumen['sin_itbms'], resumen['envios'], resumen['ticket']), (50.0, 4.0, 50.0))
        self.assertEqual([(f['nombre'], f['sin_itbms']) for f in datos['vendedoras']], [(self.ana.name, 50.0)])
        self.assertEqual([p['nombre'] for p in datos['productos']], ['SILLA ENVIO APARTE'], 'el envío no es producto')
        self.assertEqual(datos['cobros']['envios'], {'monto': 4.28, 'sin_separar': 0})
