"""Resumen, Costos de IA y Conexiones: números honestos, sin cifras inventadas y sin filtrar ni un valor secreto."""
import itertools
import json
import os
from datetime import date, datetime, timedelta
from unittest.mock import patch

import requests
from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import BaseCase, new_test_user, tagged

from ..models import panel_calculos as C
from .common import COSTOS, SALUD, TOKEN_WORKER, URL_WORKER, JuanCase, respuesta_http


def panama(anio, mes, dia, hora=0, minuto=0, segundo=0):
    """Una hora de Panamá (UTC−5) como UTC ingenuo, que es como guarda Odoo las fechas."""
    return datetime(anio, mes, dia, hora, minuto, segundo) + timedelta(hours=5)


# ----------------------------------------------------------------------------------------------------------------
# Cuentas puras
# ----------------------------------------------------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestCalculos(BaseCase):

    def test_proyeccion_lineal_del_mes(self):
        # Día 11 a mediodía: han pasado 10,5 días y se gastaron 21 dólares → 2 por día → 62 en un mes de 31 días.
        self.assertEqual(C.proyeccion_del_mes(21.0, datetime(2026, 10, 11, 12, 0)), 62.0)
        # Último día, a las 12 de la noche: lo gastado es todo el mes.
        self.assertAlmostEqual(C.proyeccion_del_mes(30.0, datetime(2026, 10, 31, 23, 59, 59)), 30.0, delta=0.1)

    def test_antes_de_un_dia_de_datos_no_se_proyecta(self):
        self.assertIsNone(C.proyeccion_del_mes(5.0, datetime(2026, 10, 1, 20, 0)))
        self.assertIsNone(C.proyeccion_del_mes(0.0, datetime(2026, 10, 1, 0, 0)))

    def test_sin_gasto_la_proyeccion_es_cero(self):
        self.assertEqual(C.proyeccion_del_mes(0, datetime(2026, 10, 15, 10, 0)), 0.0)
        self.assertEqual(C.proyeccion_del_mes(None, datetime(2026, 10, 15, 10, 0)), 0.0)

    def test_estado_del_tope(self):
        self.assertEqual(C.estado_del_tope(5, 20, 0), 'sin_tope')
        self.assertEqual(C.estado_del_tope(30, 40, 30), 'alcanzado')
        self.assertEqual(C.estado_del_tope(10, 45, 30), 'en_riesgo')
        self.assertEqual(C.estado_del_tope(10, 25, 30), 'bien')
        self.assertEqual(C.estado_del_tope(10, None, 30), 'bien')

    def test_gasto_por_dia_es_la_resta_de_los_acumulados(self):
        fotos = {date(2026, 10, 1): 1.0, date(2026, 10, 2): 3.5, date(2026, 10, 3): 3.5, date(2026, 10, 5): 9.0,
                 date(2026, 9, 30): 40.0}
        self.assertEqual(C.gasto_por_dia(fotos, '2026-10'), [
            (date(2026, 10, 1), 1.0), (date(2026, 10, 2), 2.5), (date(2026, 10, 3), 0.0),
            (date(2026, 10, 5), None)])   # sin la foto del 4, el 5 no se adivina

    def test_gasto_por_dia_nunca_es_negativo(self):
        fotos = {date(2026, 10, 2): 5.0, date(2026, 10, 3): 4.0}
        self.assertEqual(C.gasto_por_dia(fotos, '2026-10')[1], (date(2026, 10, 3), 0.0))

    def test_el_gasto_por_dia_del_worker_manda_y_las_fotos_llenan_lo_anterior(self):
        de_fotos = [(date(2026, 10, 1), 1.0), (date(2026, 10, 2), None), (date(2026, 10, 3), 2.5)]
        del_worker = [{'fecha': '2026-10-03', 'usd': 2.75}, {'fecha': '2026-10-04', 'usd': 0.3},
                      {'fecha': '2026-09-30', 'usd': 9.0},        # de otro mes: no cuenta
                      {'fecha': '2026-10-05', 'usd': -1},         # basura: no cuenta
                      {'fecha': 'ayer', 'usd': 1}, {'fecha': '2026-10-06', 'usd': True}, 'x', None]
        self.assertEqual(C.unir_gasto_por_dia(de_fotos, del_worker, '2026-10'), [
            {'fecha': '2026-10-01', 'usd': 1.0}, {'fecha': '2026-10-02', 'usd': None},
            {'fecha': '2026-10-03', 'usd': 2.75}, {'fecha': '2026-10-04', 'usd': 0.3}])
        self.assertEqual(C.unir_gasto_por_dia([], None, '2026-10'), [])

    def test_mediana(self):
        self.assertIsNone(C.mediana([]))
        self.assertIsNone(C.mediana([None]))
        self.assertEqual(C.mediana([5]), 5)
        self.assertEqual(C.mediana([30, 10, 20]), 20)
        self.assertEqual(C.mediana([10, 20, 30, 40]), 25)

    def test_duracion_corta(self):
        self.assertEqual(C.duracion_corta(None), '—')
        self.assertEqual(C.duracion_corta(20), '20 s')
        self.assertEqual(C.duracion_corta(90), '1 min 30 s')
        self.assertEqual(C.duracion_corta(600), '10 min')
        self.assertEqual(C.duracion_corta(4000), '1 h 6 min')
        self.assertEqual(C.duracion_corta(3 * 86400), '3 d')

    def test_tasa_de_cierre(self):
        """Con los números de la dueña (2026-11-05): 812 conversaciones, 8 ventas del asistente y una persona y 2 solo
        del asistente."""
        self.assertEqual(C.tasa(8, 812), 0.99)
        self.assertEqual(C.tasa(2, 812), 0.25)
        self.assertEqual(C.tasa(10, 812), 1.23)
        self.assertIsNone(C.tasa(3, 0), 'sin conversaciones no hay tasa (no se inventa un 0 %)')
        ventas = {'juan_y_vendedora': {'facturas': 8, 'monto': 0.0}, 'solo_juan': {'facturas': 2, 'monto': 0.0}}
        self.assertEqual(C.tasas_de_cierre(812, ventas), {
            'conversaciones': 812,
            'juan_y_vendedora': {'ventas': 8, 'tasa': 0.99},
            'solo_juan': {'ventas': 2, 'tasa': 0.25},
            'total': {'ventas': 10, 'tasa': 1.23},
        })

    def test_limites_del_periodo_son_a_medianoche_de_panama(self):
        ahora = datetime(2026, 10, 9, 13, 30)
        self.assertEqual(C.limites_del_periodo('hoy', ahora), (datetime(2026, 10, 9), datetime(2026, 10, 10)))
        self.assertEqual(C.limites_del_periodo('7_dias', ahora)[0], datetime(2026, 10, 3))
        self.assertEqual(C.limites_del_periodo('30_dias', ahora)[0], datetime(2026, 9, 10))
        # Para medir en más tiempo (pedido de la dueña, 2026-11-03).
        self.assertEqual(C.limites_del_periodo('90_dias', ahora)[0], datetime(2026, 7, 12))
        self.assertEqual(C.limites_del_periodo('12_meses', ahora)[0], datetime(2025, 10, 10))
        with self.assertRaises(ValueError):
            C.limites_del_periodo('ayer', ahora)

    def test_la_direccion_que_el_puente_puede_bajar(self):
        buenas = ('https://babycaleb.com', 'https://www.babycaleb.com/x', 'https://juanarrietabusiness.workers.dev',
                  'https://sistemabk-chatbot.juanarrietabusiness.workers.dev/a', 'https://babycaleb.com:443/a')
        malas = ('http://babycaleb.com', 'https://babycaleb.com.evil.com', 'https://evil.com/babycaleb.com',
                 'https://evilbabycaleb.com', 'https://user@babycaleb.com', 'https://babycaleb.com:8443/', '', None,
                 'ftp://babycaleb.com', 'https://127.0.0.1', 'https://babycaleb.com:abc/')
        for url in buenas:
            with self.subTest(url=url):
                self.assertTrue(C.url_descargable_por_el_puente(url))
        for url in malas:
            with self.subTest(url=url):
                self.assertFalse(C.url_descargable_por_el_puente(url))


# ----------------------------------------------------------------------------------------------------------------
# Resumen
# ----------------------------------------------------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestResumen(JuanCase):

    AHORA = panama(2026, 10, 9, 13, 0)    # viernes 9 de octubre, 1:00 p. m. en Panamá

    def setUp(self):
        super().setUp()
        self.panel = self.env['dcasa.juan.panel'].with_user(self.vendedora)
        reloj = freeze_time(self.AHORA)
        reloj.start()
        self.addCleanup(reloj.stop)

    def hablan(self, id_externo, cliente_a=None, bot_a=None, vendedora_a=None, nombre=None):
        """El cliente escribe, el asistente contesta y, si se pide, una vendedora también. Horas de Panamá."""
        conv = None
        if cliente_a:
            conv = self.registrar('Hola, busco una cama', id_externo=id_externo, ts=cliente_a, nombre=nombre)[0]
        if bot_a:
            self.registrar('Claro, te cuento.', id_externo=id_externo, autor='bot', ts=bot_a)
        if vendedora_a:
            self.registrar('Te atiendo yo.', id_externo=id_externo, autor='vendedora', ts=vendedora_a)
        return conv

    def test_los_numeros_del_dia(self):
        a = self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 0, 20), nombre='Ana')
        self.hablan('50761000002', panama(2026, 10, 9, 10, 0), panama(2026, 10, 9, 10, 0, 40),
                    panama(2026, 10, 9, 10, 10), nombre='Beto')
        self.hablan('50761000003', panama(2026, 10, 9, 11, 0), None, nombre='Carla')
        self.registrar('Otra pregunta', id_externo='50761000001', ts=panama(2026, 10, 9, 12, 0))
        # Ayer: no cuenta para «hoy».
        self.hablan('50761000004', panama(2026, 10, 8, 9, 0), panama(2026, 10, 8, 9, 1), nombre='Diego')
        r = self.panel.resumen('hoy')
        self.assertEqual((r['periodo'], r['periodo_nombre']), ('hoy', 'Hoy'))
        self.assertEqual(r['mensajes'], {'total': 7, 'entrantes': 4, 'del_asistente': 2, 'de_vendedoras': 1})
        self.assertEqual(r['clientes_unicos'], 3, 'Ana escribió dos veces y cuenta una')
        self.assertEqual(r['conversaciones'], 3)
        self.assertEqual(r['resueltas_sin_humano'], 1,
                         'Solo la de Ana: a Beto lo atendió una persona y Carla no tuvo respuesta')
        self.assertEqual(a.estado, 'bot')

    def test_periodos(self):
        self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 1))
        self.hablan('50761000002', panama(2026, 10, 5, 9, 0), panama(2026, 10, 5, 9, 1))
        self.hablan('50761000003', panama(2026, 9, 20, 9, 0), panama(2026, 9, 20, 9, 1))
        self.assertEqual(self.panel.resumen('hoy')['clientes_unicos'], 1)
        self.assertEqual(self.panel.resumen('7_dias')['clientes_unicos'], 2)
        self.assertEqual(self.panel.resumen('30_dias')['clientes_unicos'], 3)
        with self.assertRaises(UserError):
            self.panel.resumen('ayer')

    def test_el_dia_es_el_de_panama_no_el_de_utc(self):
        # 8:30 p. m. del jueves en Panamá = 1:30 a. m. UTC del viernes: es de ayer.
        self.hablan('50761000001', panama(2026, 10, 8, 20, 30), None)
        # 7:00 p. m. de hoy ya pasó de la medianoche UTC... y sigue siendo de hoy.
        self.hablan('50761000002', panama(2026, 10, 9, 8, 0), None)
        self.assertEqual(self.panel.resumen('hoy')['clientes_unicos'], 1)

    def test_las_notas_y_los_avisos_no_cuentan_como_mensajes(self):
        conv = self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 1))
        self.env['dcasa.conversacion'].with_user(self.vendedora).agregar_nota(conv.id, 'nota')
        self.assertEqual(self.panel.resumen('hoy')['mensajes']['total'], 2)

    def test_oportunidades_creadas(self):
        conv = self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 1))
        self.hablan('50761000002', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 1))
        lead, _nueva = conv._oportunidad('Quiere una cama', interes='Cama queen')
        otra = self.env['crm.lead'].create({'name': 'Otra, sin conversación', 'type': 'opportunity'})
        # El reloj congelado no cambia el `now()` de PostgreSQL: se fecha a mano dentro del día de Panamá.
        self.env.cr.execute('UPDATE crm_lead SET create_date = %s WHERE id IN %s',
                            [panama(2026, 10, 9, 11, 0), (lead.id, otra.id)])
        self.env['crm.lead'].invalidate_model()
        self.assertEqual(self.panel.resumen('hoy')['oportunidades_creadas'], 1)

    def test_tiempo_de_primera_respuesta(self):
        self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 0, 20))
        self.hablan('50761000002', panama(2026, 10, 9, 10, 0), panama(2026, 10, 9, 10, 0, 40),
                    panama(2026, 10, 9, 10, 10))
        self.hablan('50761000003', panama(2026, 10, 9, 11, 0), None)
        primera = self.panel.resumen('hoy')['primera_respuesta']
        self.assertEqual(primera['conversaciones'], 3)
        self.assertEqual((primera['con_respuesta'], primera['cualquiera_seg']), (2, 30.0), 'Mediana de 20 s y 40 s')
        self.assertEqual(primera['cualquiera_texto'], '30 s')
        self.assertEqual((primera['con_respuesta_persona'], primera['persona_seg']), (1, 600.0))
        self.assertEqual(primera['persona_texto'], '10 min')

    def test_sin_conversaciones_no_se_inventan_tiempos(self):
        primera = self.panel.resumen('hoy')['primera_respuesta']
        self.assertEqual((primera['conversaciones'], primera['cualquiera_seg'], primera['cualquiera_texto']),
                         (0, None, '—'))

    def test_ventas_atribuidas_son_facturas_pagadas_de_clientes_que_hablaron_con_el_asistente(self):
        conv = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        sin_bot = self.hablan('50761000002', panama(2026, 10, 7, 9, 0), None, nombre='Beto')
        sin_conversacion = self.env['res.partner'].create({'name': 'Zzcliente de la tienda'})
        pagada = self.factura(conv.partner_id, 100.0, pagar=True)
        self.factura(conv.partner_id, 50.0, pagar=False)                 # sin pagar: no cuenta
        self.factura(sin_bot.partner_id, 70.0, pagar=True)               # el asistente nunca le contestó
        self.factura(sin_conversacion, 30.0, pagar=True)                 # nunca habló con Juan
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (1, 100.0), 'Sin ITBMS')
        self.assertEqual(pagada.payment_state in ('paid', 'in_payment'), True)

    def test_ventas_atribuidas_van_sin_el_envio(self):
        """El dueño (2026-12-10): las ventas no se inflan con el delivery. Una venta de $100 con $4 de envío le cuenta
        $100 al asistente; un envío gratis por promoción (la línea en negativo) no le resta nada a la venta."""
        conv = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        cama = self.env['product.product'].create({'name': 'Zzcama atribuida', 'list_price': 100.0,
                                                    'taxes_id': [Command.clear()]})
        envio = self.env['product.product'].create({'name': 'Zzenvío atribuido', 'type': 'service',
                                                     'list_price': 4.0, 'taxes_id': [Command.clear()]})

        def vender(*lineas_de_envio):
            orden = self.env['sale.order'].create({'partner_id': conv.partner_id.id, 'user_id': self.vendedora.id,
                                                   'order_line': [
                Command.create({'product_id': cama.id, 'product_uom_qty': 1, 'price_unit': 100.0,
                                'tax_ids': [Command.clear()]}),
                *[Command.create({'product_id': envio.id, 'product_uom_qty': 1, 'price_unit': precio,
                                  'tax_ids': [Command.clear()], 'is_delivery': True})
                  for precio in lineas_de_envio]]})
            orden.action_confirm()
            factura = orden._create_invoices()
            factura.invoice_date = fields.Date.today()
            factura.action_post()
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=factura.ids,
            ).create({'payment_date': factura.invoice_date})._create_payments()
            return factura

        self.assertEqual(vender(4.0).amount_untaxed, 104.0, 'la factura lleva el envío')
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (1, 100.0), 'al asistente le cuenta la venta, sin el envío')
        vender(4.0, -4.0)                                                   # envío gratis por promoción
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (2, 200.0))

    def test_una_factura_de_antes_de_que_el_asistente_hablara_no_se_le_atribuye(self):
        conv = self.hablan('50761000001', panama(2026, 10, 9, 9, 0), panama(2026, 10, 9, 9, 1))
        self.factura(conv.partner_id, 100.0, pagar=True, fecha=date(2026, 10, 3))
        self.assertEqual(self.panel.resumen('30_dias')['ventas']['facturas'], 0)

    def test_ventas_atribuidas_partidas_en_tres(self):
        """Pedido de la dueña (2026-11-03): «si esas conversaciones las empezó Juan y las terminó un vendedor, ¿cómo
        medimos esto?». Solo el asistente, el asistente y una persona, y (de referencia) solo personas."""
        ana = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        beto = self.hablan('50761000002', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1),
                           panama(2026, 10, 7, 9, 30), nombre='Beto')
        carla = self.hablan('50761000003', panama(2026, 10, 7, 9, 0), None, panama(2026, 10, 7, 9, 5),
                            nombre='Carla')
        self.factura(ana.partner_id, 100.0)
        self.factura(beto.partner_id, 200.0)
        self.factura(carla.partner_id, 70.0)
        self.factura(self.env['res.partner'].create({'name': 'Zzsin conversación'}), 30.0)
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto'], r['ventana_dias']), (2, 300.0, 30),
                         'donde participó el asistente: Ana y Beto')
        self.assertEqual(r['solo_juan'], {'facturas': 1, 'monto': 100.0})
        self.assertEqual(r['juan_y_vendedora'], {'facturas': 1, 'monto': 200.0})
        self.assertEqual(r['solo_vendedora'], {'facturas': 1, 'monto': 70.0})
        self.assertEqual(r['de_cotizacion_de_juan'], {'facturas': 0, 'monto': 0.0})

    def test_tasa_de_cierre_del_periodo_y_de_todos_los_periodos(self):
        """Pedido de la dueña (2026-11-05): ventas cerradas ÷ conversaciones, partidas como «Ventas atribuidas», en cada
        periodo (hoy, 7, 30 y 90 días, 12 meses)."""
        ana = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        beto = self.hablan('50761000002', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1),
                           panama(2026, 10, 7, 9, 30), nombre='Beto')
        carla = self.hablan('50761000003', panama(2026, 10, 7, 9, 0), None, panama(2026, 10, 7, 9, 5),
                            nombre='Carla')
        self.hablan('50761000004', panama(2026, 10, 8, 9, 0), panama(2026, 10, 8, 9, 1), nombre='Diego')
        self.factura(ana.partner_id, 100.0)
        self.factura(beto.partner_id, 200.0)
        self.factura(carla.partner_id, 70.0)       # solo personas: no entra en la tasa del asistente
        r = self.panel.resumen('7_dias')['tasa_de_cierre']
        self.assertEqual(r, {'conversaciones': 4,
                             'juan_y_vendedora': {'ventas': 1, 'tasa': 25.0},
                             'solo_juan': {'ventas': 1, 'tasa': 25.0},
                             'total': {'ventas': 2, 'tasa': 50.0}})
        hoy = self.panel.resumen('hoy')['tasa_de_cierre']
        self.assertEqual((hoy['conversaciones'], hoy['total']['tasa']), (0, None), 'hoy nadie escribió')
        filas = self.panel.tasas_de_cierre()
        self.assertEqual([f['periodo'] for f in filas], ['hoy', '7_dias', '30_dias', '90_dias', '12_meses'])
        siete = next(f for f in filas if f['periodo'] == '7_dias')
        self.assertEqual({k: siete[k] for k in r}, r, 'la tabla dice lo mismo que la tarjeta del periodo')
        self.assertEqual(siete['nombre'], 'Últimos 7 días')

    def test_la_tasa_de_cierre_es_del_equipo_de_ventas(self):
        for usuario in (self.interno, self.portal):
            with self.assertRaises(AccessError):
                call_kw(self.env(user=usuario)['dcasa.juan.panel'], 'tasas_de_cierre', [], {})

    def test_solo_cuenta_lo_que_hablaron_en_los_30_dias_antes_de_la_factura(self):
        vieja = self.hablan('50761000001', panama(2026, 9, 1, 9, 0), panama(2026, 9, 1, 9, 1), nombre='Ana')
        reciente = self.hablan('50761000002', panama(2026, 9, 20, 9, 0), panama(2026, 9, 20, 9, 1), nombre='Beto')
        self.factura(vieja.partner_id, 100.0)          # habló hace 38 días: ya no se le atribuye
        self.factura(reciente.partner_id, 60.0)        # hace 19 días: sí
        for periodo in ('30_dias', '90_dias', '12_meses'):
            with self.subTest(periodo=periodo):
                r = self.panel.resumen(periodo)['ventas']
                self.assertEqual((r['facturas'], r['monto']), (1, 60.0))

    def test_la_que_salio_de_una_cotizacion_de_juan_se_dice_aparte(self):
        conv = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        factura = self.factura(conv.partner_id, 100.0)
        self.env.cr.execute("UPDATE account_move SET dcasa_origen = 'chatbot' WHERE id = %s", [factura.id])
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual(r['de_cotizacion_de_juan'], {'facturas': 1, 'monto': 100.0})
        # La de una cotización de Juan cuenta aunque la conversación sea de hace más de 30 días.
        vieja = self.hablan('50761000009', panama(2026, 8, 1, 9, 0), panama(2026, 8, 1, 9, 1), nombre='Beto')
        otra = self.factura(vieja.partner_id, 40.0)
        self.env.cr.execute("UPDATE account_move SET dcasa_origen = 'chatbot' WHERE id = %s", [otra.id])
        r = self.panel.resumen('7_dias')['ventas']
        self.assertEqual(r['de_cotizacion_de_juan'], {'facturas': 2, 'monto': 140.0})
        self.assertEqual(r['solo_juan'], {'facturas': 2, 'monto': 140.0})
        self.assertEqual(self.panel.resumen('12_meses')['periodo_nombre'], 'Últimos 12 meses')

    def test_la_vendedora_solo_suma_sus_ventas_atribuidas_y_gerencia_las_de_toda_la_tienda(self):
        """«Cada vendedora ve solo sus documentos»: la suma va por SQL (sin reglas), así que se acota a mano."""
        conv = self.hablan('50761000001', panama(2026, 10, 7, 9, 0), panama(2026, 10, 7, 9, 1), nombre='Ana')
        ana = new_test_user(self.env, login='juan_rol_vendedora', name='Ana Rol Vendedora',
                            groups='base.group_user,dcasa_base.group_vendedora')
        self.assertTrue(ana._dcasa_solo_lo_suyo())
        self.factura(conv.partner_id, 100.0, vendedora=ana)                       # suya
        self.factura(conv.partner_id, 40.0, vendedora=self.env['res.users'])      # sin vendedora: de todas
        self.factura(conv.partner_id, 250.0, vendedora=self.gerente)              # de otra persona
        panel = self.env['dcasa.juan.panel'].with_user(ana)
        r = panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (2, 140.0), 'la de otra persona no se le suma')
        r = self.env['dcasa.juan.panel'].with_user(self.gerente).resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (3, 390.0), 'Gerencia ve la suma de toda la tienda')
        self.env['res.users']._dcasa_poner_restriccion(False)
        r = panel.resumen('7_dias')['ventas']
        self.assertEqual((r['facturas'], r['monto']), (3, 390.0), 'con el interruptor apagado, como antes')

    def factura(self, partner, precio, pagar=True, fecha=None, vendedora=None):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': partner.id, 'invoice_date': fecha or fields.Date.today(),
            'invoice_user_id': (self.vendedora if vendedora is None else vendedora).id,
            'invoice_line_ids': [Command.create({'name': 'Cama', 'quantity': 1, 'price_unit': precio,
                                                 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        if pagar:
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=factura.ids,
            ).create({'payment_date': factura.invoice_date})._create_payments()
        return factura

    def test_atencion_pendiente_y_estado_del_bot(self):
        conv = self.hablan('50761000001', panama(2026, 10, 9, 9, 0), None)
        conv.with_user(self.vendedora).action_atender()
        self.registrar('¿Me contestas?', id_externo='50761000001', ts=panama(2026, 10, 9, 12, 0))
        r = self.panel.resumen('hoy')
        self.assertEqual(r['necesitan_atencion'], 1)
        self.assertFalse(r['bot_conectado'])
        self.configurar_worker()
        self.assertTrue(self.panel.resumen('hoy')['bot_conectado'])

    def test_solo_el_equipo_de_ventas(self):
        for usuario in (self.interno, self.portal):
            with self.assertRaises(AccessError):
                call_kw(self.env(user=usuario)['dcasa.juan.panel'], 'resumen', ['hoy'], {})


# ----------------------------------------------------------------------------------------------------------------
# Costos y Conexiones
# ----------------------------------------------------------------------------------------------------------------

class WorkerFalso:
    """Un Worker que contesta por ruta, para no salir a internet."""

    def __init__(self, rutas):
        self.rutas = rutas
        self.llamadas = []

    def __call__(self, metodo, url, **kw):
        ruta = url.removeprefix(URL_WORKER)
        self.llamadas.append((metodo, ruta, kw))
        contestacion = self.rutas.get((metodo, ruta))
        if isinstance(contestacion, Exception):
            raise contestacion
        cuerpo, estado = contestacion if isinstance(contestacion, tuple) else (contestacion or {}, 200)
        return respuesta_http(cuerpo, estado)


@tagged('post_install', '-at_install')
class TestCostos(JuanCase):

    def setUp(self):
        super().setUp()
        self.panel = self.env['dcasa.juan.panel'].with_user(self.gerente)
        self.worker = WorkerFalso({('GET', '/odoo/salud'): SALUD, ('GET', '/odoo/costos'): COSTOS})
        self.configurar_worker()
        parche = patch('requests.request', side_effect=self.worker)
        parche.start()
        self.addCleanup(parche.stop)

    def test_el_gasto_el_tope_y_la_proyeccion(self):
        with freeze_time(panama(2026, 10, 11, 12, 0)):
            r = self.panel.costos()
        self.assertTrue(r['ok'])
        self.assertEqual((r['mes'], r['mes_nombre']), ('2026-10', 'octubre de 2026'))
        self.assertEqual((r['gasto_usd'], r['tope_usd'], r['porcentaje_del_tope']), (12.34, 30.0, 41.1))
        # 12,34 en 10,5 días → 1,1752/día → 36,43 en 31 días: pasa el tope de 30.
        self.assertAlmostEqual(r['proyeccion_usd'], 36.43, places=2)
        self.assertEqual((r['estado_del_tope'], r['tope_alcanzado']), ('en_riesgo', False))
        self.assertEqual((r['dia_del_mes'], r['dias_del_mes']), (11, 31))

    def test_por_modelo_de_mayor_a_menor(self):
        r = self.panel.costos()
        self.assertEqual([(m['modelo'], m['usd'], m['turnos']) for m in r['por_modelo']],
                         [('claude-sonnet-5-5', 9.9944, 21), ('claude-haiku-4-5', 2.3456, 300)])
        self.assertTrue(r['hay_detalle_por_modelo'])
        self.assertEqual(r['turnos'], 321)
        self.assertEqual(r['modelos_sin_precio'], ['muse-spark-1.3'])
        self.assertEqual(r['avisos'], ['el modelo x-contributor puede entrenar'])

    def test_lo_de_cloudflare_va_en_su_propio_renglon_y_no_es_deuda_con_meta(self):
        """«Busca con una foto» (Workers AI) lo cobra Cloudflare: el Worker lo manda aparte (``cloudflare``) y aquí sale
        como «Cloudflare: lector de fotos», con sus fotos y no «respuestas». No suma en «Por pagar a Meta» (que sale del
        gasto de /odoo/salud, ya sin Cloudflare) ni en las respuestas. Un ``@cf/…`` mezclado con los modelos (un Worker
        viejo) también se aparta."""
        sin_cloudflare = self.panel.costos()
        self.worker.rutas[('GET', '/odoo/costos')] = {
            **COSTOS,
            'por_modelo': [*COSTOS['por_modelo'],
                           {'modelo': '@cf/meta/llama-4-scout-17b-16e-instruct', 'usd': 0.25, 'turnos': 5}],
            'cloudflare': [{'concepto': 'cloudflare:lector-de-fotos', 'usd': 1.5, 'lecturas': 30, 'estimado': False}],
        }
        r = self.panel.costos()
        self.assertEqual(r['pagos'], sin_cloudflare['pagos'], 'El saldo con Meta no cambia')
        self.assertEqual(r['turnos'], 321)
        meta = [m for m in r['por_modelo'] if not m.get('aparte')]
        self.assertEqual([m['modelo'] for m in meta], ['claude-sonnet-5-5', 'claude-haiku-4-5'])
        aparte = [(m['modelo'], m['usd'], m['lecturas'], m['turnos']) for m in r['por_modelo'] if m.get('aparte')]
        self.assertEqual(aparte, [('Cloudflare: lector de fotos', 1.5, 30, 0),
                                  ('Cloudflare: @cf/meta/llama-4-scout-17b-16e-instruct', 0.25, 5, 0)])
        self.assertEqual(r['cloudflare_usd'], 1.75)

    def test_si_el_worker_no_tiene_el_detalle_por_modelo_igual_hay_pantalla(self):
        self.worker.rutas[('GET', '/odoo/costos')] = ({'ok': False, 'error': 'no encontrado'}, 404)
        r = self.panel.costos()
        self.assertTrue(r['ok'])
        self.assertEqual((r['por_modelo'], r['hay_detalle_por_modelo']), ([], False))
        self.assertEqual(r['gasto_usd'], 12.34, 'El gasto sale de /odoo/salud')

    def test_cada_visita_deja_una_foto_y_con_ellas_se_arma_el_gasto_por_dia(self):
        Foto = self.env['dcasa.juan.costo.dia']
        with freeze_time(panama(2026, 10, 9, 12, 0)):
            self.worker.rutas[('GET', '/odoo/salud')] = {**SALUD, 'gasto_ia_mes_usd': 4.0}
            self.panel.costos()
        with freeze_time(panama(2026, 10, 10, 12, 0)):
            self.worker.rutas[('GET', '/odoo/salud')] = {**SALUD, 'gasto_ia_mes_usd': 6.5}
            r = self.panel.costos()
            self.panel.costos()    # otra visita el mismo día no duplica
        self.assertEqual(Foto.sudo().search_count([('mes', '=', '2026-10')]), 2)
        self.assertEqual(r['por_dia'], [{'fecha': '2026-10-09', 'usd': None}, {'fecha': '2026-10-10', 'usd': 2.5}])

    def test_la_pantalla_usa_el_gasto_por_dia_que_lleva_el_worker(self):
        with freeze_time(panama(2026, 10, 10, 12, 0)):
            self.worker.rutas[('GET', '/odoo/costos')] = {**COSTOS, 'por_dia': [
                {'fecha': '2026-10-08', 'usd': 1.2}, {'fecha': '2026-10-09', 'usd': 3.4}]}
            r = self.panel.costos()
        self.assertEqual(r['por_dia'][:2], [{'fecha': '2026-10-08', 'usd': 1.2}, {'fecha': '2026-10-09', 'usd': 3.4}])

    def test_dentro_del_dia_la_foto_solo_sube(self):
        Foto = self.env['dcasa.juan.costo.dia'].sudo()
        Foto._guardar(date(2026, 10, 9), 5.0)
        Foto._guardar(date(2026, 10, 9), 3.0)
        Foto._guardar(date(2026, 10, 9), 7.0)
        self.assertEqual(Foto.search([('fecha', '=', date(2026, 10, 9))]).acumulado_usd, 7.0)

    def test_el_cron_guarda_la_foto_del_dia(self):
        with freeze_time(panama(2026, 10, 9, 23, 50)):
            self.env['dcasa.juan.costo.dia']._cron_foto_diaria()
        foto = self.env['dcasa.juan.costo.dia'].sudo().search([('fecha', '=', date(2026, 10, 9))])
        self.assertEqual(foto.acumulado_usd, 12.34)

    def test_el_cron_no_falla_si_el_worker_no_responde(self):
        self.worker.rutas[('GET', '/odoo/salud')] = requests.ConnectionError('sin red')
        self.env['dcasa.juan.costo.dia']._cron_foto_diaria()
        self.assertFalse(self.env['dcasa.juan.costo.dia'].sudo().search([]))

    def test_tope_alcanzado(self):
        self.worker.rutas[('GET', '/odoo/salud')] = {**SALUD, 'gasto_ia_mes_usd': 31.0, 'tope_alcanzado': True}
        r = self.panel.costos()
        self.assertEqual((r['estado_del_tope'], r['tope_alcanzado']), ('alcanzado', True))

    def test_sin_tope(self):
        self.worker.rutas[('GET', '/odoo/salud')] = {**SALUD, 'tope_usd': 0}
        r = self.panel.costos()
        self.assertEqual((r['estado_del_tope'], r['porcentaje_del_tope']), ('sin_tope', None))

    def test_sin_el_worker_configurado_dice_falta_conectar_el_bot(self):
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            r = self.panel.costos()
        self.assertFalse(r['configurado'])
        self.assertEqual(r['mensaje'], 'Falta conectar el bot')
        self.assertEqual(r['faltan'], ['JUAN_URL', 'JUAN_WORKER_TOKEN'])
        self.assertNotIn(TOKEN_WORKER, json.dumps(r))

    def test_con_el_worker_caido_o_con_otra_clave_el_motivo_es_claro(self):
        self.worker.rutas[('GET', '/odoo/salud')] = requests.ConnectionError('sin red')
        r = self.panel.costos()
        self.assertEqual((r['configurado'], r['ok'], r['detalle']), (True, False, 'El Worker de Juan no responde.'))
        self.worker.rutas[('GET', '/odoo/salud')] = ({'ok': False, 'error': 'no autorizado'}, 401)
        self.assertIn('JUAN_WORKER_TOKEN', self.panel.costos()['detalle'])

    def test_solo_gerencia(self):
        for usuario in (self.vendedora, self.interno, self.portal):
            for metodo in ('costos', 'conexiones', 'qr', 'reiniciar_puente', 'desvincular_puente', 'por_persona',
                           'mensajes_apartados', 'reintentar_apartados'):
                with self.subTest(usuario=usuario.login, metodo=metodo), self.assertRaises(AccessError):
                    call_kw(self.env(user=usuario)['dcasa.juan.panel'], metodo, [], {})


@tagged('post_install', '-at_install')
class TestPorPersona(JuanCase):
    """Cómo le fue a cada persona: lo que escribió en Odoo, cuánto tardó en contestar y a quién le debe respuesta."""

    AHORA = panama(2026, 10, 9, 13, 0)    # viernes 9 de octubre, 1:00 p. m. en Panamá

    def setUp(self):
        super().setUp()
        worker = self.configurar_worker()
        numeros = itertools.count(1)
        # Cada envío con su propio id del canal (con el mismo id, Odoo los toma por el mismo mensaje y los junta).
        worker.side_effect = lambda *a, **k: respuesta_http(
            {'ok': True, 'id_mensaje': f'wamid.persona.{next(numeros)}'})
        self.gerencia = self.env['dcasa.juan.panel'].with_user(self.gerente)
        self.reloj = freeze_time(self.AHORA)
        self.reloj.start()
        self.addCleanup(self.reloj.stop)

    def cliente_escribe(self, id_externo, a, nombre='Cliente'):
        return self.registrar('Hola, busco una cama', id_externo=id_externo, ts=a, nombre=nombre)[0]

    def escribe(self, usuario, conv, hora, texto='Te ayudo'):
        """``usuario`` le escribe al cliente desde Odoo a esa hora (de Panamá)."""
        with freeze_time(hora):
            return self.Conversacion.with_user(usuario).enviar_respuesta(conv.id, texto)

    def fila(self, usuario):
        return next((f for f in self.gerencia.por_persona('hoy')['personas'] if f['usuario_id'] == usuario.id), None)

    def test_mensajes_conversaciones_y_cuanto_tardo_en_contestar(self):
        a = self.cliente_escribe('50761000001', panama(2026, 10, 9, 9, 0))
        b = self.cliente_escribe('50761000002', panama(2026, 10, 9, 10, 0))
        self.escribe(self.vendedora, a, panama(2026, 10, 9, 9, 10))            # tardó 10 min
        self.escribe(self.vendedora, a, panama(2026, 10, 9, 9, 12), 'Y también')
        self.escribe(self.vendedora, b, panama(2026, 10, 9, 10, 20))           # tardó 20 min
        f = self.fila(self.vendedora)
        self.assertEqual((f['mensajes'], f['conversaciones']), (3, 2))
        self.assertEqual((f['con_respuesta'], f['respuesta_seg']), (2, 900.0), 'Mediana de 10 y 20 min')
        self.assertEqual(f['respuesta_texto'], '15 min')

    def test_si_el_asistente_ya_habia_contestado_la_espera_cuenta_desde_el_ultimo_mensaje_sin_respuesta(self):
        a = self.cliente_escribe('50761000001', panama(2026, 10, 9, 9, 0))
        self.registrar('Claro, te cuento.', id_externo='50761000001', autor='bot', ts=panama(2026, 10, 9, 9, 1))
        self.registrar('Quiero hablar con alguien', id_externo='50761000001', ts=panama(2026, 10, 9, 9, 30))
        self.registrar('¿Hola?', id_externo='50761000001', ts=panama(2026, 10, 9, 9, 35))
        self.escribe(self.vendedora, a, panama(2026, 10, 9, 9, 40))
        # Esperó desde las 9:30 (después de la última respuesta del asistente), no desde las 9:00.
        self.assertEqual(self.fila(self.vendedora)['respuesta_seg'], 600.0)

    def test_si_ella_escribio_primero_no_hay_tiempo_de_respuesta_que_medir(self):
        a = self.cliente_escribe('50761000001', panama(2026, 10, 9, 9, 0))
        self.registrar('Ya te escribo', id_externo='50761000001', autor='vendedora', ts=panama(2026, 10, 9, 9, 5))
        self.escribe(self.vendedora, a, panama(2026, 10, 9, 9, 10))
        f = self.fila(self.vendedora)
        self.assertEqual((f['con_respuesta'], f['respuesta_seg'], f['respuesta_texto']), (0, None, '—'))

    def test_cada_persona_aparte_y_lo_escrito_desde_el_telefono_no_cuenta(self):
        a = self.cliente_escribe('50761000001', panama(2026, 10, 9, 9, 0))
        self.escribe(self.vendedora, a, panama(2026, 10, 9, 9, 10))
        self.escribe(self.gerente, a, panama(2026, 10, 9, 9, 50), 'Soy la gerente')
        self.registrar('Desde el teléfono', id_externo='50761000001', autor='vendedora', ts=panama(2026, 10, 9, 10, 0))
        personas = self.gerencia.por_persona('hoy')['personas']
        self.assertEqual({f['usuario_id']: f['mensajes'] for f in personas},
                         {self.vendedora.id: 1, self.gerente.id: 1}, 'Lo del teléfono no dice quién lo escribió')
        # La gerente escribió cuando el cliente ya tenía respuesta (de Ana): no hay una espera que se le pueda medir.
        gema = self.fila(self.gerente)
        self.assertEqual((gema['con_respuesta'], gema['respuesta_seg']), (0, None))

    def test_lo_de_otro_dia_no_cuenta_en_hoy_pero_si_en_siete_dias(self):
        ayer = self.cliente_escribe('50761000001', panama(2026, 10, 8, 9, 0))
        self.escribe(self.vendedora, ayer, panama(2026, 10, 8, 9, 5))
        self.assertIsNone(self.fila(self.vendedora))
        semana = self.gerencia.por_persona('7_dias')['personas']
        self.assertEqual([f['mensajes'] for f in semana if f['usuario_id'] == self.vendedora.id], [1])

    def test_a_quien_le_debe_respuesta_un_cliente_ahora_y_desde_cuando(self):
        a = self.cliente_escribe('50761000001', panama(2026, 10, 9, 12, 0))      # espera hace 60 min
        b = self.cliente_escribe('50761000002', panama(2026, 10, 9, 12, 40))     # hace 20 min
        for conv in (a, b):
            conv.with_user(self.vendedora).action_atender()
        f = self.fila(self.vendedora)
        self.assertEqual((f['esperando_ahora'], f['espera_mas_min'], f['mensajes']), (2, 60, 0))

    def test_las_que_nadie_tiene_aparecen_aparte(self):
        sola = self.cliente_escribe('50761000001', panama(2026, 10, 9, 12, 30))
        sola._poner_en_humano()
        self.assertEqual(self.gerencia.por_persona('hoy')['sin_dueno'], {'conversaciones': 1, 'espera_mas_min': 30})

    def test_sin_actividad_no_se_inventa_nada(self):
        r = self.gerencia.por_persona('hoy')
        self.assertEqual((r['personas'], r['sin_dueno']), ([], {'conversaciones': 0, 'espera_mas_min': None}))

    def test_periodo_desconocido(self):
        with self.assertRaises(UserError):
            self.gerencia.por_persona('siempre')


@tagged('post_install', '-at_install')
class TestConexiones(JuanCase):

    QR = 'data:image/png;base64,' + 'A' * 400

    def setUp(self):
        super().setUp()
        self.panel = self.env['dcasa.juan.panel'].with_user(self.gerente)
        self.worker = WorkerFalso({
            ('GET', '/odoo/salud'): SALUD,
            ('GET', '/odoo/qr'): {'ok': True, 'estado': 'necesita_qr', 'qr': self.QR, 'edad_s': 12},
            ('POST', '/odoo/reiniciar'): {'ok': True, 'mensaje': 'Reiniciando'},
            ('POST', '/odoo/desvincular'): {'ok': True}})
        self.configurar_worker()
        parche = patch('requests.request', side_effect=self.worker)
        parche.start()
        self.addCleanup(parche.stop)

    def test_el_estado_de_cada_canal_aunque_el_worker_diga_ok_false(self):
        r = self.panel.conexiones()
        self.assertTrue(r['ok'])
        self.assertFalse(r['todo_bien'])
        por_id = {c['id']: c for c in r['canales']}
        self.assertEqual(set(por_id), {'whatsapp_qr', 'whatsapp_cloud', 'telegram', 'messenger', 'instagram'})
        self.assertEqual((por_id['whatsapp_qr']['activo'], por_id['whatsapp_qr']['conectado'],
                          por_id['whatsapp_qr']['detalle']), (True, False, 'necesita_qr'))
        self.assertEqual(por_id['telegram']['faltan'], ['TELEGRAM_BOT_TOKEN_JUAN', 'TELEGRAM_WEBHOOK_SECRET_JUAN'])
        self.assertIsNone(por_id['telegram']['conectado'])
        self.assertEqual(por_id['whatsapp_cloud'], {
            'id': 'whatsapp_cloud', 'nombre': 'WhatsApp (API oficial)', 'activo': False, 'configurado': False,
            'conectado': None, 'detalle': None, 'faltan': []}, 'Un canal que el Worker no menciona sale apagado')
        self.assertEqual(r['secretos_faltantes'], ['META_AI_API_KEY'])
        self.assertEqual(r['ia']['claves_faltantes'], ['META_AI_API_KEY'])
        self.assertEqual((r['version'], r['entorno']), ('abc123', 'staging'))
        self.assertEqual(r['problemas'], ['falta META_AI_API_KEY'])

    def test_lo_que_odoo_sabe_de_si_mismo_son_solo_si_o_no(self):
        odoo = self.panel.conexiones()['odoo']
        self.assertEqual((odoo['url_del_worker'], odoo['token_del_worker']), (True, True))
        self.assertEqual(odoo['dominios_del_puente'], ['babycaleb.com', 'juanarrietabusiness.workers.dev'])
        self.assertIsInstance(odoo['direccion_de_odoo_sirve_al_puente'], bool)
        self.env['ir.config_parameter'].sudo().set_param('web.base.url', 'https://babycaleb.com')
        self.assertTrue(self.panel.conexiones()['odoo']['direccion_de_odoo_sirve_al_puente'])
        self.env['ir.config_parameter'].sudo().set_param('web.base.url', 'http://localhost:8069')
        self.assertFalse(self.panel.conexiones()['odoo']['direccion_de_odoo_sirve_al_puente'])

    def test_jamas_viaja_el_valor_de_un_secreto(self):
        enviado = json.dumps(self.panel.conexiones(), ensure_ascii=False)
        self.assertNotIn(TOKEN_WORKER, enviado)
        self.assertNotIn('Bearer', enviado)

    def test_sin_el_worker_configurado(self):
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            r = self.panel.conexiones()
        self.assertEqual((r['configurado'], r['mensaje'], r['canales']), (False, 'Falta conectar el bot', []))
        self.assertIn('odoo', r)
        with patch.dict(os.environ, {'JUAN_URL': URL_WORKER, 'JUAN_WORKER_TOKEN': ''}):
            self.assertEqual(self.panel.conexiones()['faltan'], ['JUAN_WORKER_TOKEN'])

    def test_el_qr_llega_como_imagen(self):
        r = self.panel.qr()
        self.assertEqual((r['ok'], r['estado'], r['qr'], r['edad_s']), (True, 'necesita_qr', self.QR, 12))

    def test_el_qr_dice_cuanto_le_queda_solo_si_hay_codigo(self):
        self.worker.rutas[('GET', '/odoo/qr')] = {'ok': True, 'estado': 'necesita_qr', 'qr': self.QR, 'vence_en_s': 17}
        self.assertEqual(self.panel.qr()['vence_en_s'], 17)
        for estado in ('vinculando', 'generando', 'ocupado'):
            with self.subTest(estado=estado):
                self.worker.rutas[('GET', '/odoo/qr')] = {'ok': True, 'estado': estado, 'qr': None, 'vence_en_s': 17}
                r = self.panel.qr()
                self.assertEqual((r['estado'], r['qr'], r['vence_en_s']), (estado, None, None))
        self.worker.rutas[('GET', '/odoo/qr')] = {'ok': True, 'estado': 'necesita_qr', 'qr': self.QR,
                                                  'vence_en_s': 'pronto'}
        self.assertIsNone(self.panel.qr()['vence_en_s'])

    def test_el_qr_nunca_se_escribe_en_los_registros(self):
        import logging
        with self.assertLogs(level=logging.DEBUG) as registro:
            logging.getLogger('odoo.addons.dcasa_conversaciones').warning('arranque')   # que assertLogs tenga algo
            self.panel.qr()
        self.assertNotIn('A' * 50, '\n'.join(registro.output))
        self.assertNotIn(self.QR, '\n'.join(registro.output))

    def test_solo_se_acepta_un_qr_que_sea_una_imagen_png(self):
        for malo in ('<script>alert(1)</script>', 'javascript:alert(1)', 'data:text/html;base64,AAAA',
                     'data:image/svg+xml;base64,AAAA', 'data:image/png;base64,' + 'A' * 300_000, 5, ['x']):
            with self.subTest(malo=str(malo)[:30]):
                self.worker.rutas[('GET', '/odoo/qr')] = {'ok': True, 'estado': 'necesita_qr', 'qr': malo}
                self.assertIsNone(self.panel.qr()['qr'])

    def test_con_la_sesion_conectada_no_hay_qr(self):
        self.worker.rutas[('GET', '/odoo/qr')] = {'ok': True, 'estado': 'conectado', 'qr': None}
        r = self.panel.qr()
        self.assertEqual((r['ok'], r['estado'], r['qr']), (True, 'conectado', None))

    def test_el_qr_sin_worker_o_con_el_worker_caido(self):
        self.worker.rutas[('GET', '/odoo/qr')] = requests.ConnectionError('sin red')
        self.assertEqual(self.panel.qr()['estado'], 'sin_respuesta')
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            self.assertEqual(self.panel.qr()['estado'], 'sin_conectar')

    def test_reiniciar_y_desvincular_dejan_historial_de_quien_lo_hizo(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        antes = len(ajustes.message_ids)
        self.assertTrue(self.panel.reiniciar_puente()['ok'])
        self.assertTrue(self.panel.desvincular_puente()['ok'])
        cuerpos = ' '.join(ajustes.message_ids[:2].mapped('body'))
        self.assertEqual(len(ajustes.message_ids), antes + 2)
        self.assertIn('Gerente Prueba reinició el puente de WhatsApp', cuerpos)
        self.assertIn('Gerente Prueba desvinculó el número de WhatsApp', cuerpos)
        self.assertEqual([(m, r) for m, r, _kw in self.worker.llamadas if m == 'POST'],
                         [('POST', '/odoo/reiniciar'), ('POST', '/odoo/desvincular')])

    def test_si_el_puente_no_responde_no_se_anota_nada_y_el_error_es_claro(self):
        self.worker.rutas[('POST', '/odoo/reiniciar')] = ({'ok': False, 'error': 'el puente está apagado'}, 409)
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        antes = len(ajustes.message_ids)
        with self.assertRaises(UserError) as error:
            self.panel.reiniciar_puente()
        self.assertIn('el puente está apagado', str(error.exception))
        self.assertEqual(len(ajustes.message_ids), antes)
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}), self.assertRaises(UserError) as error:
            self.panel.desvincular_puente()
        self.assertIn('Falta conectar el bot', str(error.exception))

    # --- Los mensajes que el puente apartó (2026-12-10) -----------------------------------------------------------

    APARTADOS = {'ok': True, 'total': 2, 'apartados': [
        {'id': 7, 'llego_hace_min': 40, 'apartado_hace_min': 20, 'intentos': 5, 'vencido': False,
         'texto': 'dato de clienta', 'de': '50760001111'},
        {'id': 9, 'llego_hace_min': 3000, 'apartado_hace_min': 2900, 'intentos': 6, 'vencido': True},
        'basura']}

    def test_los_apartados_son_solo_cuentas(self):
        self.worker.rutas[('GET', '/odoo/whatsapp-apartados')] = self.APARTADOS
        r = self.panel.mensajes_apartados()
        self.assertEqual(r, {'ok': True, 'total': 2, 'vencidos': 1, 'apartados': [
            {'id': 7, 'llego_hace_min': 40, 'apartado_hace_min': 20, 'intentos': 5, 'vencido': False},
            {'id': 9, 'llego_hace_min': 3000, 'apartado_hace_min': 2900, 'intentos': 6, 'vencido': True}]})
        self.assertNotIn('dato de clienta', json.dumps(r, ensure_ascii=False))
        self.assertNotIn('50760001111', json.dumps(r, ensure_ascii=False))
        # Sin el Worker, o con un puente viejo sin la ruta: se dice, sin inventar una cuenta.
        self.worker.rutas[('GET', '/odoo/whatsapp-apartados')] = (
            {'ok': False, 'error': 'El puente respondió 404.'}, 502)
        self.assertEqual(self.panel.mensajes_apartados()['estado'], 'sin_respuesta')
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            self.assertEqual(self.panel.mensajes_apartados()['estado'], 'sin_conectar')

    def test_reintentar_los_apartados_deja_historial_solo_con_la_cuenta(self):
        self.worker.rutas[('POST', '/odoo/reintentar-apartados')] = {
            'ok': True, 'devueltos': 2, 'vencidos': 1, 'sin_lugar': 0, 'quedan_apartados': 1, 'pendientes': 2,
            'mensaje': '2 mensaje(s) volvieron a la fila: Juan los recibe en menos de un minuto.'}
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        antes = len(ajustes.message_ids)
        r = self.panel.reintentar_apartados()
        self.assertEqual(r, {'ok': True, 'devueltos': 2, 'vencidos': 1, 'sin_lugar': 0, 'quedan_apartados': 1,
                             'pendientes': 2,
                             'mensaje': '2 mensaje(s) volvieron a la fila: Juan los recibe en menos de un minuto.'})
        self.assertEqual(len(ajustes.message_ids), antes + 1)
        self.assertIn('Gerente Prueba devolvió 2 mensaje(s) apartado(s) de WhatsApp a la fila de Juan',
                      ajustes.message_ids[0].body)
        self.assertEqual([(m, r) for m, r, _kw in self.worker.llamadas if m == 'POST'],
                         [('POST', '/odoo/reintentar-apartados')])
        # Otra vez: el puente ya no tiene nada apartado; no se anota nada nuevo.
        self.worker.rutas[('POST', '/odoo/reintentar-apartados')] = {
            'ok': True, 'devueltos': 0, 'vencidos': 0, 'sin_lugar': 0, 'quedan_apartados': 0, 'pendientes': 0}
        r = self.panel.reintentar_apartados()
        self.assertEqual((r['devueltos'], r['mensaje']), (0, 'No había mensajes apartados que reintentar.'))
        self.assertEqual(len(ajustes.message_ids), antes + 1)

    def test_reintentar_con_el_puente_caido_no_anota_nada_y_lo_dice(self):
        self.worker.rutas[('POST', '/odoo/reintentar-apartados')] = (
            {'ok': False, 'error': 'El puente de WhatsApp no contestó.'}, 504)
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        antes = len(ajustes.message_ids)
        with self.assertRaises(UserError) as error:
            self.panel.reintentar_apartados()
        self.assertIn('No se pudo reintentar los mensajes apartados', str(error.exception))
        self.assertIn('no contestó', str(error.exception))
        self.assertEqual(len(ajustes.message_ids), antes)


SALUD_DEL_PUENTE = {
    'ok': True, 'estado': 'conectado', 'conectado': True, 'desconectado_min': None, 'ocupado': False,
    'contenedor_responde': True, 'conexion': 'conectada', 'vinculando': False, 'sincronizando': False,
    'ultimo_error': 'cierre 428',
    'memoria': {'rss_mb': 120.5, 'rss_maximo_mb': 180, 'contenedor_mb': 150, 'limite_mb': 256, 'heap': 'no pasa'},
    'cpu': {'porcentaje': 4.2, 'limitado_porcentaje': 35.1, 'limite_vcpu': 0.0625},
    'bucle': {'retraso_p99_ms': 850, 'retraso_max_ms': 2100},
    'colas': {'entrantes': 1, 'envios': 0},
    'reconexiones_ultima_hora': 2,
    'mensajes': {'recibidos': 40, 'procesados': 39, 'minutos_desde_el_ultimo': 3, 'ilegibles': 6},
    'qr': {'generados': 4, 'edad_s': 900, 'vence_en_s': None, 'en_pausa': False},
    'latido': {'arranques_ultima_hora': 0, 'reinicios_forzados': 1, 'ultima_salida': 'código 137 · runtime_signal',
               'salidas_propias': 2,
               'ultima_salida_propia': {'codigo': 76, 'motivo': 'memoria alta', 'en': '2026-12-02T14:00:00.000Z',
                                        'de': '50760261919'}},
    'lectura': {'ventana_min': 10, 'ilegibles': 6, 'legibles': 0, 'entregados_a_juan': 0, 'ilegibles_ultima_hora': 9,
                'legibles_ultima_hora': 3, 'entregados_ultima_hora': 3, 'ultimo_ilegible': '2026-12-02T15:00:00.000Z',
                'umbral': {'ilegibles': 5, 'minutos': 10, 'de': '50760261919'}, 'reinicios_por_sordera': 1,
                'reiniciado_por_sordera': '2026-12-02T14:50:00.000Z', 'pide_qr': False},
    'pendientes_apartados': 2, 'envios_dudosos': 1, 'saliendo': None,
    'ultimas_metricas': {'en': '2026-12-02T15:00:00.000Z', 'rss_mb': 120.5, 'rss_maximo_mb': 180,
                         'cpu_porcentaje': 4.2, 'retraso_bucle_ms': 850},
    'sesion': {'vinculada': True, 'instalacion_completa': True},
    'pendientes': 0,
    # Lo que el Worker no debería mandar nunca: aquí no pasa aunque llegue.
    'vinculado_como': '***1919:3@s.whatsapp.net', 'clave': 'x' * 40, 'qr_imagen': 'data:image/png;base64,AAAA',
}


@tagged('post_install', '-at_install')
class TestEstadoDelWhatsapp(JuanCase):
    """La salud del puente de WhatsApp para Brian (``estado_del_whatsapp``) y quien opera: solo Gerencia y
    administradores, solo números y palabras cortas, y nunca el QR, una clave o el número del negocio."""

    def setUp(self):
        super().setUp()
        self.worker = WorkerFalso({('GET', '/odoo/whatsapp-estado'): dict(SALUD_DEL_PUENTE)})
        self.configurar_worker()
        parche = patch('requests.request', side_effect=self.worker)
        parche.start()
        self.addCleanup(parche.stop)
        self.admin = new_test_user(self.env, login='juan_admin_whatsapp', groups='base.group_user,base.group_system')

    def test_gerencia_ve_la_salud_filtrada_por_nombre(self):
        r = self.env['dcasa.juan.panel'].with_user(self.gerente).estado_whatsapp()
        self.assertTrue(r['ok'])
        self.assertEqual((r['estado'], r['conectado'], r['reconexiones_ultima_hora']), ('conectado', True, 2))
        self.assertEqual(r['memoria'], {'rss_mb': 120.5, 'rss_maximo_mb': 180, 'contenedor_mb': 150, 'limite_mb': 256})
        self.assertEqual(r['cpu']['limitado_porcentaje'], 35.1)
        self.assertEqual(r['latido']['ultima_salida'], 'código 137 · runtime_signal')
        self.assertEqual(r['qr']['generados'], 4)
        # «Conectado pero sordo» (2026-12-10): las cuentas pasan; un campo de más dentro de un grupo, no.
        self.assertEqual(r['latido']['salidas_propias'], 2)
        self.assertEqual(r['latido']['ultima_salida_propia'],
                         {'codigo': 76, 'motivo': 'memoria alta', 'en': '2026-12-02T14:00:00.000Z'})
        self.assertEqual((r['lectura']['ilegibles'], r['lectura']['legibles'], r['lectura']['pide_qr']), (6, 0, False))
        self.assertEqual(r['lectura']['umbral'], {'ilegibles': 5, 'minutos': 10})
        self.assertEqual(r['mensajes']['ilegibles'], 6)
        self.assertEqual((r['pendientes_apartados'], r['envios_dudosos'], r['saliendo']), (2, 1, None))
        enviado = json.dumps(r, ensure_ascii=False)
        for prohibido in ('1919', 'x' * 40, 'data:image', 'heap', TOKEN_WORKER):
            self.assertNotIn(prohibido, enviado)
        self.assertEqual(self.worker.llamadas[-1][:2], ('GET', '/odoo/whatsapp-estado'))

    def test_un_worker_viejo_sin_lectura_no_inventa_nada(self):
        viejo = {k: v for k, v in SALUD_DEL_PUENTE.items() if k not in ('lectura', 'pendientes_apartados')}
        viejo['latido'] = {'arranques_ultima_hora': 0}
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = viejo
        r = self.env['dcasa.juan.panel'].with_user(self.gerente).estado_whatsapp()
        self.assertIsNone(r['lectura']['ilegibles'])
        self.assertIsNone(r['lectura']['umbral'])
        self.assertIsNone(r['latido']['ultima_salida_propia'])
        self.assertIsNone(r['pendientes_apartados'])

    def test_solo_gerencia_y_administradores(self):
        self.assertTrue(self.env['dcasa.juan.panel'].with_user(self.admin).estado_whatsapp()['ok'])
        with self.assertRaises(AccessError):
            self.env['dcasa.juan.panel'].with_user(self.vendedora).estado_whatsapp()

    def test_sin_worker_o_con_el_puente_caido_no_se_inventa_nada(self):
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = (
            {'ok': False, 'error': 'El puente de WhatsApp no contestó.'}, 504)
        r = self.env['dcasa.juan.panel'].with_user(self.gerente).estado_whatsapp()
        self.assertEqual((r['ok'], r['estado']), (False, 'sin_respuesta'))
        self.assertNotIn('memoria', r)
        with patch.dict(os.environ, {'JUAN_URL': '', 'JUAN_WORKER_TOKEN': ''}):
            self.assertEqual(self.env['dcasa.juan.panel'].with_user(self.gerente).estado_whatsapp()['estado'],
                             'sin_conectar')

    def brian(self, usuario):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar('estado_del_whatsapp', {})

    def test_brian_la_da_a_gerencia_y_administradores_y_es_de_lectura(self):
        Brian = self.env['brian.herramientas']
        catalogo = {e['name']: e for e in Brian.with_user(self.gerente).catalogo()}
        self.assertEqual(catalogo['estado_del_whatsapp']['nivel'], 'lectura')
        self.assertIn('estado_del_whatsapp', {e['name'] for e in Brian.with_user(self.admin).catalogo()})
        self.assertNotIn('estado_del_whatsapp', {e['name'] for e in Brian.with_user(self.vendedora).catalogo()})
        respuesta = self.brian(self.vendedora)
        self.assertFalse(respuesta['ok'])
        self.assertIn('no tienes permiso', respuesta['error'])
        datos = self.brian(self.gerente)['datos']
        self.assertEqual((datos['whatsapp'], datos['conectado']), ('conectado', True))
        self.assertEqual(datos['procesador']['limitado_porcentaje'], 35.1)
        self.assertEqual(datos['arranques_y_salidas']['ultima_salida'], 'código 137 · runtime_signal')
        self.assertIn('basic', datos['como_leerlo'])
        self.assertEqual(datos['abrir']['titulo'], 'Conexiones')
        # Lo de «conectado pero sordo», en palabras para la dueña; sin pedir QR todavía, no hay aviso.
        self.assertEqual(datos['lectura_de_mensajes']['ilegibles'], 6)
        self.assertEqual((datos['apartados_sin_entregar_a_juan'], datos['envios_dudosos']), (2, 1))
        self.assertIn('ilegibles', datos['como_leerlo'])
        self.assertNotIn('aviso', datos)
        self.assertTrue(self.brian(self.admin)['ok'])
        # Brian no reinicia ni desvincula el puente: no hay herramienta que lo haga.
        self.assertFalse([n for n in Brian._todas() if 'desvincul' in n or ('reinici' in n and 'puente' in n)])

    def test_brian_avisa_primero_que_hace_falta_el_qr(self):
        sordo = dict(SALUD_DEL_PUENTE, lectura=dict(SALUD_DEL_PUENTE['lectura'], pide_qr=True))
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = sordo
        datos = self.brian(self.gerente)['datos']
        self.assertEqual(next(iter(datos)), 'aviso')
        self.assertIn('vincular con QR de nuevo', datos['aviso'])
        self.assertTrue(datos['lectura_de_mensajes']['pide_qr'])

    def test_brian_dice_en_palabras_claras_que_whatsapp_bloqueo_la_cuenta(self):
        bloqueado = dict(SALUD_DEL_PUENTE, estado='bloqueado', conectado=False, desconectado_min=3,
                         conexion='bloqueada', ultimo_error='cierre 403 (WhatsApp restringió la cuenta)')
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = bloqueado
        r = self.env['dcasa.juan.panel'].with_user(self.gerente).estado_whatsapp()
        self.assertEqual((r['estado'], r['conexion'], r['conectado']), ('bloqueado', 'bloqueada', False))
        datos = self.brian(self.gerente)['datos']
        self.assertEqual(next(iter(datos)), 'aviso')
        self.assertIn('no se reconecta solo', datos['aviso'])
        self.assertIn('No lo reinicies', datos['aviso'])
        self.assertIn('restringió o cerró la cuenta', datos['whatsapp'])
        self.assertEqual(datos['minutos_sin_conexion'], 3)
        self.assertIn('403', datos['ultimo_error'])

    def test_brian_dice_como_reintentar_los_apartados_solo_si_hay(self):
        self.worker.rutas[('GET', '/odoo/whatsapp-apartados')] = {'ok': True, 'total': 1, 'apartados': [
            {'id': 7, 'llego_hace_min': 40, 'apartado_hace_min': 20, 'intentos': 5, 'vencido': False,
             'texto': 'dato de clienta'}]}
        datos = self.brian(self.gerente)['datos']
        self.assertIn('reintentar_mensajes_apartados', datos['que_hacer_con_los_apartados'])
        self.assertEqual(datos['apartados'], [{'llego_hace_minutos': 40, 'intentos': 5, 'ya_no_se_entrega': False}])
        self.assertNotIn('dato de clienta', json.dumps(datos, ensure_ascii=False))
        # Si la lista no se puede leer, el estado sale igual (con la pista, sin el detalle).
        self.worker.rutas[('GET', '/odoo/whatsapp-apartados')] = requests.ConnectionError('sin red')
        datos = self.brian(self.gerente)['datos']
        self.assertIn('que_hacer_con_los_apartados', datos)
        self.assertNotIn('apartados', datos)
        # Sin apartados, ni pista ni detalle (y no se pregunta por la lista).
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = dict(SALUD_DEL_PUENTE, pendientes_apartados=0)
        antes = len(self.worker.llamadas)
        datos = self.brian(self.gerente)['datos']
        self.assertNotIn('que_hacer_con_los_apartados', datos)
        self.assertNotIn('/odoo/whatsapp-apartados', [r for _m, r, _kw in self.worker.llamadas[antes:]])

    def test_brian_reintenta_los_apartados_gerencia_y_administradores(self):
        self.worker.rutas[('POST', '/odoo/reintentar-apartados')] = {
            'ok': True, 'devueltos': 1, 'vencidos': 0, 'sin_lugar': 0, 'quedan_apartados': 0, 'pendientes': 1,
            'mensaje': '1 mensaje(s) volvieron a la fila: Juan los recibe en menos de un minuto.'}
        Brian = self.env['brian.herramientas']
        catalogo = {e['name']: e for e in Brian.with_user(self.gerente).catalogo()}
        self.assertEqual(catalogo['reintentar_mensajes_apartados']['nivel'], 'construccion')
        self.assertIn('reintentar_mensajes_apartados', {e['name'] for e in Brian.with_user(self.admin).catalogo()})
        self.assertNotIn('reintentar_mensajes_apartados',
                         {e['name'] for e in Brian.with_user(self.vendedora).catalogo()})
        negado = Brian.with_user(self.vendedora).ejecutar('reintentar_mensajes_apartados', {})
        self.assertFalse(negado['ok'])
        self.assertFalse([m for m, r, _kw in self.worker.llamadas if r == '/odoo/reintentar-apartados'])

        r = Brian.with_user(self.gerente).ejecutar('reintentar_mensajes_apartados', {})
        self.assertTrue(r['ok'], r)
        datos = r['datos']
        self.assertEqual(
            (datos['volvieron_a_la_fila'], datos['siguen_apartados'], datos['esperando_entregarse_a_juan']), (1, 0, 1))
        self.assertIn('menos de un minuto', datos['hecho'])
        self.assertIn('2 horas', datos['ojo'])
        self.assertEqual(datos['abrir']['titulo'], 'Conexiones')
        self.assertTrue(Brian.with_user(self.admin).ejecutar('reintentar_mensajes_apartados', {})['ok'])
        self.assertEqual(len([m for m, r, _kw in self.worker.llamadas if r == '/odoo/reintentar-apartados']), 2)

        # El puente no contesta: Brian lo dice, sin inventar.
        self.worker.rutas[('POST', '/odoo/reintentar-apartados')] = requests.ConnectionError('sin red')
        fallo = Brian.with_user(self.gerente).ejecutar('reintentar_mensajes_apartados', {})
        self.assertFalse(fallo['ok'])
        self.assertIn('No se pudo reintentar', fallo['error'])

    def test_brian_sin_el_puente_lo_dice_sin_cifras(self):
        self.worker.rutas[('GET', '/odoo/whatsapp-estado')] = requests.ConnectionError('sin red')
        datos = self.brian(self.gerente)['datos']
        self.assertIn('no se inventan', datos['sin_cifras'])
        self.assertNotIn('memoria_mb', datos)
