"""«Volver a pedir» (decisión del dueño, 2026-12-02): a los 20 días del pago, un mensaje por compra, en horario laboral,
por WhatsApp (QR), nunca a quien pidió no ser contactado, a quien volvió a comprar, a quien atiende una persona ni a
quien escribió hace poco."""
from datetime import datetime, timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests import tagged

from ..models.recompra import HORAS_SIN_ESCRIBIR, VENTANA_DIAS, nombre_legible, texto_de_recompra
from .common import JuanCase

DE_DIA = datetime(2026, 12, 2, 15, 0)     # miércoles, 10:00 en Panamá (horario de fábrica: 8:00 a 17:00)
DE_NOCHE = datetime(2026, 12, 2, 8, 0)    # 3:00 en Panamá


@tagged('post_install', '-at_install')
class TestRecompra(JuanCase):

    def setUp(self):
        super().setUp()
        self.configurar_worker()
        self.panal = self.env['product.product'].create({'name': 'Pañal Etapa 3 Recompra', 'type': 'consu',
                                                         'list_price': 12.5})
        self.envio = self.env['product.product'].create({'name': 'Envío Recompra', 'type': 'service',
                                                         'list_price': 3.0})
        self.conv = self.conversacion('Hola, quiero pañales', nombre='Ana Recompra', id_externo='50761234800')
        self.ana = self.conv.partner_id

    def compra_pagada(self, partner=None, hace_dias=21):
        """Una venta confirmada, facturada y cobrada; el pago se corre ``hace_dias`` hacia atrás."""
        with freeze_time(DE_DIA):
            orden = self.env['sale.order'].create({'partner_id': (partner or self.ana).id, 'order_line': [
                Command.create({'product_id': self.panal.id, 'product_uom_qty': 2}),
                Command.create({'product_id': self.envio.id, 'product_uom_qty': 1})]})
            orden.action_confirm()
            factura = orden._create_invoices()
            factura.action_post()
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=factura.ids).create({})._create_payments()
        self.assertIn(factura.payment_state, ('paid', 'in_payment'))
        self.assertEqual(factura.dcasa_pagada_en, DE_DIA, 'la fecha de pago la anota el cobro')
        factura.sudo().dcasa_pagada_en = DE_DIA - timedelta(days=hace_dias)
        return factura

    def correr(self, cuando=DE_DIA):
        with freeze_time(cuando):
            return self.Conversacion._cron_recompra()

    def mensajes_del_bot(self, conv=None):
        return self.Mensaje.search([('conversacion_id', '=', (conv or self.conv).id), ('autor', '=', 'bot'),
                                    ('origen', '=', 'odoo')])

    def motivo(self, factura, cuando=DE_DIA):
        with freeze_time(cuando):
            return self.Conversacion._recompra_revisar(factura, fields.Datetime.now(), self.ajustes)[1]

    # -- Le toca ------------------------------------------------------------------------------------------------------

    def test_le_escribe_una_sola_vez_a_los_20_dias_del_pago(self):
        self.assertTrue(self.ajustes.recompra_activa)
        self.assertEqual(self.ajustes.recompra_dias, 20)
        factura = self.compra_pagada()
        self.assertEqual(self.correr(), 1)
        (mensaje,) = self.mensajes_del_bot()
        self.assertEqual(mensaje.estado_envio, 'por_enviar', 'sale con el mantenimiento, como todo lo pendiente')
        # El catálogo lo guarda en mayúsculas; en el mensaje va legible (Odoo no se toca).
        self.assertEqual(self.panal.name, 'PAÑAL ETAPA 3 RECOMPRA')
        self.assertEqual(mensaje.texto, 'Hola, Ana. Le escribe Caleb, de Baby Caleb Panamá. La última vez se llevó '
                                        'Pañal Etapa 3 Recompra. ¿Le gustaría que le preparemos el mismo pedido? Si '
                                        'me dice que sí, lo armamos.')
        self.assertNotIn('$', mensaje.texto)
        self.assertNotIn('Envío', mensaje.texto, 'los servicios no son «lo que se llevó»')
        self.assertEqual(factura.dcasa_recompra_en, DE_DIA)
        self.assertTrue(self.Mensaje.search_count([('conversacion_id', '=', self.conv.id), ('tipo', '=', 'aviso'),
                                                   ('texto', 'ilike', 'volver a pedir')]))
        self.assertEqual(self.correr(DE_DIA + timedelta(hours=1)), 0, 'un mensaje por compra')
        self.assertEqual(len(self.mensajes_del_bot()), 1)

    def test_ni_antes_de_tiempo_ni_tarde(self):
        factura = self.compra_pagada(hace_dias=10)
        self.assertEqual(self.correr(), 0)
        factura.sudo().dcasa_pagada_en = DE_DIA - timedelta(days=20 + VENTANA_DIAS + 1)
        self.assertEqual(self.correr(), 0, 'no se escribe tarde')
        self.assertFalse(self.mensajes_del_bot())
        self.ajustes.recompra_dias = 25
        factura.sudo().dcasa_pagada_en = DE_DIA - timedelta(days=21)
        self.assertEqual(self.correr(), 0, 'con 25 días, a los 21 todavía no')

    def test_volver_a_borrador_borra_la_fecha_de_pago(self):
        factura = self.compra_pagada()
        factura.button_draft()
        self.assertFalse(factura.dcasa_pagada_en, 'se vuelve a contar cuando se cobre otra vez')
        self.assertEqual(self.correr(), 0)

    def test_solo_en_horario_laboral(self):
        self.compra_pagada()
        self.assertEqual(self.correr(DE_NOCHE), 0)
        self.assertEqual(self.correr(DE_DIA), 1)

    def test_apagado_no_escribe(self):
        self.compra_pagada()
        self.ajustes.recompra_activa = False
        self.assertEqual(self.correr(), 0)

    def test_no_ofrece_lo_que_hoy_esta_agotado(self):
        """Ofreció «el mismo pedido» con la talla agotada (2026-12-30): espera, y si vuelve a haber, sale."""
        factura = self.compra_pagada()
        self.panal.write({'is_storable': True, 'allow_out_of_stock_order': False})
        self.assertEqual(self.motivo(factura), 'algo de lo que se llevó está agotado hoy')
        self.assertEqual(self.correr(), 0)
        self.assertFalse(factura.dcasa_recompra_en, 'no queda marcada: se mira otra vez cada hora')
        almacen = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.env['stock.quant'].sudo()._update_available_quantity(self.panal, almacen.lot_stock_id, 20)
        self.env.invalidate_all()
        self.assertEqual(self.correr(DE_DIA + timedelta(hours=1)), 1)
        self.assertEqual(len(self.mensajes_del_bot()), 1)

    def test_lo_que_se_vende_sin_existencias_si_se_ofrece(self):
        factura = self.compra_pagada()
        self.panal.write({'is_storable': True, 'allow_out_of_stock_order': True})
        self.assertFalse(self.motivo(factura))

    # -- Nunca ----------------------------------------------------------------------------------------------------

    def test_nunca_a_quien_pidio_que_no_lo_contacten(self):
        factura = self.compra_pagada()
        self.ana.dcasa_no_contactar = True
        self.assertEqual(self.motivo(factura), 'pidió que no lo contacten')
        self.assertEqual(self.correr(), 0)

    def test_nunca_si_volvio_a_comprar(self):
        factura = self.compra_pagada()
        with freeze_time(DE_DIA - timedelta(days=3)):
            otra = self.env['sale.order'].create({'partner_id': self.ana.id, 'order_line': [
                Command.create({'product_id': self.panal.id, 'product_uom_qty': 1})]})
            otra.action_confirm()
        self.assertEqual(self.motivo(factura), 'volvió a comprar')
        self.assertEqual(self.correr(), 0)

    def test_nunca_si_la_atiende_una_persona_o_escribio_hace_poco(self):
        factura = self.compra_pagada()
        self.conv._poner_en_humano()
        self.assertEqual(self.motivo(factura), 'está en una conversación con una persona')
        self.assertEqual(self.correr(), 0)
        self.conv.sudo().write({'estado': 'bot', 'pausada_hasta': False,
                                'ultimo_mensaje_cliente': DE_DIA - timedelta(hours=HORAS_SIN_ESCRIBIR - 1)})
        self.assertIn('escribió en las últimas', self.motivo(factura))
        self.assertEqual(self.correr(), 0)
        self.conv.sudo().ultimo_mensaje_cliente = DE_DIA - timedelta(hours=HORAS_SIN_ESCRIBIR + 1)
        self.assertEqual(self.correr(), 1)

    def test_solo_por_whatsapp_qr(self):
        lia = self.conversacion('hola', canal='telegram', id_externo='998877', nombre='Lía Recompra').partner_id
        factura = self.compra_pagada(partner=lia)
        self.assertEqual(self.motivo(factura), 'no tiene un chat de WhatsApp (QR) con la tienda')
        self.assertEqual(self.correr(), 0)

    def test_sin_venta_confirmada_no_es_una_compra(self):
        with freeze_time(DE_DIA):
            suelta = self.env['account.move'].create({
                'move_type': 'out_invoice', 'partner_id': self.ana.id,
                'invoice_line_ids': [Command.create({'product_id': self.panal.id, 'quantity': 1, 'price_unit': 10})]})
            suelta.action_post()
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=suelta.ids).create({})._create_payments()
        suelta.sudo().dcasa_pagada_en = DE_DIA - timedelta(days=21)
        self.assertEqual(self.motivo(suelta), 'no viene de una venta confirmada')
        self.assertEqual(self.correr(), 0)

    # -- El texto -------------------------------------------------------------------------------------------------

    def test_el_texto_de_usted_corto_y_sin_nombre_provisional(self):
        texto = texto_de_recompra(['MARIA'], 'Caleb', 'Baby Caleb Panamá', ['Pañal 1', 'Toallitas', 'Crema'])
        self.assertTrue(texto.startswith('Hola, Maria. Le escribe Caleb, de Baby Caleb Panamá.'), texto)
        self.assertIn('se llevó Pañal 1, Toallitas y otros productos.', texto)
        sin_nombre = texto_de_recompra([], '', 'Baby Caleb Panamá', ['Pañal 1', 'Toallitas'])
        self.assertTrue(sin_nombre.startswith('Hola. Le escribimos de Baby Caleb Panamá.'), sin_nombre)
        self.assertIn('Pañal 1 y Toallitas', sin_nombre)
        self.assertIn('Si nos dice que sí', sin_nombre)
        for prohibida in ('¡¡', '!!', 'remate', 'corre', 'último', 'ya mismo', 'oferta'):
            self.assertNotIn(prohibida, texto.lower())
        self.ana.name = 'WhatsApp +507 6123-4800'
        factura = self.compra_pagada()
        self.assertTrue(self.conv._recompra_texto(factura, self.ajustes).startswith('Hola. Le escribe Caleb'))

    def test_los_nombres_en_mayusculas_no_gritan(self):
        for guardado, en_el_mensaje in (
                ('PAÑALES VELVEE TALLA M', 'Pañales Velvee Talla M'),
                ('TOALLITAS DANY BABY', 'Toallitas Dany Baby'),
                ('PAÑAL NATEEN ETAPA 3 XXG', 'Pañal Nateen Etapa 3 XXG'),
                ('PANTS NATEEN 2XL Y RN', 'Pants Nateen 2XL y RN'),
                ('FULAR DE ALGODÓN (TALLA P)', 'Fular de Algodón (Talla P)'),
                ('CREMA PH NEUTRO', 'Crema PH Neutro'),
                ('Water wipes Nateen', 'Water wipes Nateen')):    # ya legible: se deja
            with self.subTest(guardado):
                self.assertEqual(nombre_legible(guardado), en_el_mensaje)
        texto = texto_de_recompra(['ANA'], 'Caleb', 'Baby Caleb Panamá', ['PAÑALES VELVEE TALLA XL'])
        self.assertIn('se llevó Pañales Velvee Talla XL.', texto)

    # -- Brian / MCP ----------------------------------------------------------------------------------------------

    def test_ver_y_cambiar_desde_brian(self):
        self.compra_pagada()
        Herramientas = self.env['brian.herramientas']
        with freeze_time(DE_DIA):
            respuesta = Herramientas.with_user(self.gerente).ejecutar('ver_recompra', {}, canal='mcp')
        self.assertTrue(respuesta['ok'], respuesta)
        datos = respuesta['datos']
        self.assertEqual((datos['activa'], datos['dias_despues_del_pago'], datos['les_toca_ahora']), (True, 20, 1))
        self.assertTrue(datos['asi_suena'].startswith('Hola, Ana. Le escribe Caleb'))
        self.assertFalse(self.mensajes_del_bot(), 'ver no escribe nada')
        for usuario in (self.vendedora, self.interno):
            self.assertFalse(Herramientas.with_user(usuario).ejecutar('ver_recompra', {})['ok'])
            self.assertFalse(Herramientas.with_user(usuario).ejecutar('cambiar_recompra', {'activa': False})['ok'])
        cambio = Herramientas.with_user(self.gerente).ejecutar('cambiar_recompra', {'activa': False, 'dias': 25},
                                                               canal='mcp')
        self.assertTrue(cambio['ok'], cambio)
        self.assertEqual((self.ajustes.recompra_activa, self.ajustes.recompra_dias), (False, 25))
        self.assertIn('7 a 90', Herramientas.with_user(self.gerente).ejecutar('cambiar_recompra', {'dias': 5})['error'])
        self.assertFalse(Herramientas.with_user(self.gerente).ejecutar('cambiar_recompra', {})['ok'])
        accion = self.env['brian.accion'].sudo().search([('herramienta', '=', 'cambiar_recompra'),
                                                         ('estado', '=', 'hecha')], limit=1)
        self.assertEqual((accion.nivel, accion.create_uid), ('construccion', self.gerente))
