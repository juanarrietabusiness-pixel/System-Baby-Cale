"""Camila etapa 1b (decisiones de la dueña, 2026-11-06): la lista crece sola.

0. **Se activa sola al agregar el correo** («en el momento en el que se añade un correo, ya debe activarse
   automáticamente»), con el origen honesto «Se activó sola al agregar su correo», una ficha a la vez y nunca con baja,
   «no contactar», después de un «no», importando, en bloque, instalando ni por el sistema. El «no» queda anotado.
1. **Al confirmar una venta o registrar un pago desde la pantalla**, un cuadro: con correo, la casilla ya activada (si
   el cliente dijo que no, se desactiva y queda el «no»); sin correo, «Sí / No» y lo pide. Nunca traba la venta ni el
   pago, y nunca sale en lo automático (Juan, la web, Brian, crones, RPC sin la marca de la pantalla).
2. **Juan** guarda el correo que escribió el cliente (se activa sola) y honra siempre un «no». Nunca las activa por su
   cuenta.
3. La pantalla de Camila cuenta cuántos llegaron por cada camino.

Datos inventados (ZZCM, @example.com)."""
import json
import os
import unittest
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.addons.dcasa_brian.models.registro import BrianError
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from ..models import juan_permiso
from .comun import CamilaComun

# Lo que pone guardar desde la pantalla (la ficha, la venta o la factura): con esto se activa sola.
PANTALLA = {'dcasa_promos_auto': True}
TOKEN_JUAN = 'token-juan-zzcm-de-prueba-0123456789abcdef'


class Etapa1bComun(CamilaComun):

    def orden(self, partner, **extra):
        variante = self.productos[0].product_variant_id
        return self.env['sale.order'].create(dict({
            'partner_id': partner.id, 'user_id': self.vendedora.id,   # la venta es de la vendedora (ve solo las suyas)
            'order_line': [Command.create({'product_id': variante.id})]}, **extra))

    def confirmar(self, orden, usuario=None, marca=True):
        orden = orden.with_user(usuario or self.vendedora)
        if marca:
            orden = orden.with_context(dcasa_camila_preguntar=True)
        return orden.action_confirm()

    def cuadro(self, accion, usuario=None):
        self.assertIsInstance(accion, dict)
        self.assertEqual(accion['res_model'], 'dcasa.camila.pregunta')
        return self.env['dcasa.camila.pregunta'].with_user(usuario or self.vendedora).browse(accion['res_id'])

    def sin_correo(self, nombre='Dora Zzcm', celular='6000-1040'):
        """Una ficha sin correo (la crea el sistema: así no se activa nada)."""
        return self.env['res.partner'].create({'name': nombre, 'phone': celular, 'dcasa_sin_correo': True})

    def estado(self, ficha):
        ficha.invalidate_recordset()
        return ficha.dcasa_promos_estado, ficha.dcasa_promos_origen

    def agregar_correo(self, ficha, correo):
        """La vendedora le agrega el correo a la ficha desde la pantalla."""
        ficha.with_user(self.vendedora).with_context(**PANTALLA).write({'dcasa_sin_correo': False, 'email': correo})


# ----------------------------------------------------------------------
# 0. Se activa sola al agregar el correo
# ----------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestSeActivaSolaAlAgregarElCorreo(Etapa1bComun):

    def test_al_crear_una_ficha_con_correo(self):
        nueva = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'Elena Zzcm', 'email': 'elena.zzcm@example.com', 'phone': '6000-1050'})
        self.assertEqual(self.estado(nueva), ('si', 'al_agregar_correo'), 'Nunca «tienda»: nadie le preguntó')
        self.assertEqual((nueva.dcasa_promos_usuario_id, nueva.dcasa_promos_correo),
                         (self.vendedora, 'elena.zzcm@example.com'), 'Con quién lo agregó y a qué correo')

    def test_al_agregar_o_cambiar_el_correo(self):
        dora = self.sin_correo()
        self.assertEqual(self.estado(dora), ('sin', False))
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(dora), ('si', 'al_agregar_correo'))
        # Dijo que sí en la tienda con ese correo y después cambió de correo: el nuevo también se activa solo.
        dora.with_user(self.vendedora).action_dcasa_promos_confirmar()
        self.assertEqual(self.estado(dora), ('si', 'tienda'), 'Una persona lo confirmó')
        dora.with_user(self.vendedora).with_context(**PANTALLA).write({'email': 'dora.nuevo.zzcm@example.com'})
        self.assertEqual(self.estado(dora), ('si', 'al_agregar_correo'))
        self.assertEqual(dora.dcasa_promos_correo, 'dora.nuevo.zzcm@example.com')

    def test_los_clientes_de_siempre_no_se_activan_hacia_atras(self):
        self.assertEqual({self.estado(f)[0] for f in self.ana | self.beto | self.carla}, {'sin'})
        self.carla.with_user(self.vendedora).with_context(**PANTALLA).write({'phone': '6000-1033'})
        self.assertEqual(self.estado(self.carla)[0], 'sin', 'Tocar la ficha sin cambiar el correo no la activa')
        self.carla.with_user(self.vendedora).with_context(**PANTALLA).write({'email': 'CARLA.ZZCM@example.com'})
        self.assertEqual(self.estado(self.carla)[0], 'sin', 'El mismo correo con otras mayúsculas no es otro correo')

    def test_nunca_con_baja_o_no_contactar_de_ese_correo_en_cualquier_ficha(self):
        self.beto.sudo()._dcasa_promos_baja('correo')
        dora = self.sin_correo()
        dora.with_user(self.vendedora).with_context(**PANTALLA).with_context(dcasa_sin_duplicados=True).write(
            {'dcasa_sin_correo': False, 'email': 'beto.zzcm@example.com'})
        self.assertEqual(self.estado(dora)[0], 'baja')
        self.assertFalse(dora.dcasa_promos_fecha)
        self.ana.sudo().write({'dcasa_no_contactar': True})
        eva = self.sin_correo('Eva Zzcm', '6000-1051')
        eva.with_user(self.vendedora).with_context(**PANTALLA).with_context(dcasa_sin_duplicados=True).write(
            {'dcasa_sin_correo': False, 'email': 'ana.zzcm@example.com'})
        self.assertFalse(eva.dcasa_promos_fecha, '«No contactar» en otra ficha con ese correo')

    def test_desmarcar_anota_el_no_y_ya_no_se_activa_sola(self):
        dora = self.sin_correo()
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        dora.with_user(self.vendedora).with_context(**PANTALLA).write({'dcasa_promos': False})
        self.assertEqual(self.estado(dora)[0], 'sin')
        self.assertTrue(dora.dcasa_promos_no_fecha)
        self.assertEqual((dora.dcasa_promos_no_origen, dora.dcasa_promos_no_usuario_id), ('ficha', self.vendedora))
        self.assertFalse(dora.dcasa_promos_baja_fecha, 'El «no» no es la baja')
        dora.with_user(self.vendedora).with_context(**PANTALLA).write({'email': 'dora.otro.zzcm@example.com'})
        self.assertEqual(self.estado(dora)[0], 'sin', 'Con un «no», otro correo no la vuelve a activar')
        # Una persona sí puede volver a marcarla si el cliente cambia de idea (y el «no» se va).
        dora.with_user(self.vendedora).with_context(**PANTALLA).write({'dcasa_promos': True})
        self.assertEqual(self.estado(dora), ('si', 'tienda'))
        self.assertFalse(dora.dcasa_promos_no_fecha)

    def test_nunca_importando_en_bloque_instalando_ni_el_sistema(self):
        Partner = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA)
        importada = Partner.with_context(import_file=True).create(
            {'name': 'Ines Zzcm', 'email': 'ines.zzcm@example.com', 'phone': '6000-1052'})
        dos = Partner.create([{'name': 'Juana Zzcm', 'email': 'juana.zzcm@example.com', 'phone': '6000-1053'},
                              {'name': 'Kira Zzcm', 'email': 'kira.zzcm@example.com', 'phone': '6000-1054'}])
        instalando = Partner.with_context(install_mode=True).create(
            {'name': 'Lia Zzcm', 'email': 'lia.zzcm@example.com', 'phone': '6000-1055'})
        sistema = self.env['res.partner'].with_context(**PANTALLA).create(
            {'name': 'Mia Zzcm', 'email': 'mia.zzcm@example.com', 'phone': '6000-1056'})
        sin = self.sin_correo('Nora Zzcm', '6000-1057') | self.sin_correo('Olga Zzcm', '6000-1058')
        sin.with_user(self.vendedora).with_context(**PANTALLA).with_context(dcasa_sin_duplicados=True).write(
            {'dcasa_sin_correo': False, 'email': 'varias.zzcm@example.com'})
        for ficha in importada | dos | instalando | sistema | sin:
            with self.subTest(ficha.name):
                self.assertFalse(ficha.dcasa_promos_fecha)

    def test_ni_la_ficha_de_un_usuario_nuevo_ni_la_de_una_empresa(self):
        nuevo = self.env['res.users'].with_user(self.gerencia).sudo().create({
            'name': 'Pia Zzcm', 'login': 'zzcm_pia', 'email': 'pia.zzcm@example.com'})
        self.assertFalse(nuevo.partner_id.dcasa_promos_fecha, 'Del equipo (o del portal): no')
        empresa = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'ZZCM Muebles S.A.', 'is_company': True, 'email': 'compras.zzcm@example.com',
             'phone': '6000-1098'})
        self.assertFalse(empresa.dcasa_promos_fecha)
        dora = self.sin_correo()
        hijo = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'Hijo de Dora', 'parent_id': dora.id, 'email': 'hijo.zzcm@example.com', 'type': 'other'})
        self.assertFalse(dora.dcasa_promos_fecha, 'El correo de un contacto hijo no es el de su ficha')
        self.assertTrue(hijo)

    def test_un_fallo_al_activar_no_traba_guardar_el_correo(self):
        from ..models.permiso import ResPartner  # aquí: sin el módulo, falla solo esta prueba

        dora = self.sin_correo()
        with patch.object(ResPartner, '_dcasa_promos_registrar', side_effect=RuntimeError('falla')):
            self.agregar_correo(dora, 'dora.zzcm@example.com')
        self.assertEqual(dora.email, 'dora.zzcm@example.com')
        self.assertFalse(dora.dcasa_promos_fecha)

    def test_confirmar_solo_lo_que_se_activo_solo(self):
        self.permiso(self.ana)
        with self.assertRaisesRegex(UserError, 'no hay nada que confirmar'):
            self.ana.with_user(self.vendedora).action_dcasa_promos_confirmar()

    def test_sofia_guarda_sus_datos_y_se_activa(self):
        dani = self.env['res.partner'].create({'name': 'Dani Zzcm', 'phone': '6000-1020'})
        conv = self.env['dcasa.conversacion'].sudo().create({
            'canal': 'whatsapp_cloud', 'id_externo': '50760001020', 'partner_id': dani.id, 'estado': 'humano'})
        propuesta = self.env['dcasa.sofia.propuesta'].sudo().create({
            'clave': f'guardar_datos:partner:{dani.id}', 'tipo': 'guardar_datos', 'estado': 'pendiente',
            'partner_id': dani.id, 'conversacion_id': conv.id, 'usuario_id': self.vendedora.id,
            'titulo': 'Guarda sus datos', 'datos': {'campos': {'correo': 'dani.zzcm@example.com'}}})
        self.env['dcasa.sofia'].with_user(self.vendedora).aplicar(propuesta.id, 'guardar')
        self.assertEqual(dani.email, 'dani.zzcm@example.com')
        self.assertEqual(self.estado(dani), ('si', 'al_agregar_correo'))
        self.assertEqual(dani.dcasa_promos_usuario_id, self.vendedora)


# ----------------------------------------------------------------------
# 1. Al confirmar una venta y al pagar
# ----------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestPreguntaEnLaVenta(Etapa1bComun):

    def test_con_correo_la_casilla_viene_activada_y_la_venta_queda_hecha(self):
        orden = self.orden(self.carla)
        cuadro = self.cuadro(self.confirmar(orden))
        self.assertEqual(orden.state, 'sale', 'La venta se confirma ANTES: el cuadro nunca la traba')
        self.assertEqual((cuadro.paso, cuadro.quiere, cuadro.venia_activada), ('casilla', True, True))
        self.assertEqual(cuadro.correo_actual, 'carla.zzcm@example.com')
        self.assertEqual(cuadro.action_listo(), {'type': 'ir.actions.act_window_close'})
        self.assertEqual(self.estado(self.carla), ('si', 'venta_venia_activada'),
                         'Lo honesto: venía activada y nadie le preguntó (no es un «sí» en la venta)')
        self.assertEqual(self.carla.dcasa_promos_referencia, f'Venta {orden.name}')
        self.assertEqual(self.carla._dcasa_promos_motivo_para_no_activar(), 'ya_activada',
                         'Sigue ofreciendo «El cliente dijo que sí»')
        self.carla.with_user(self.vendedora).action_dcasa_promos_confirmar()
        self.assertEqual(self.estado(self.carla), ('si', 'tienda'))
        self.assertIs(self.confirmar(self.orden(self.carla)), True, 'Ya está: no vuelve a salir')

    def test_desactivarla_anota_el_no(self):
        orden = self.orden(self.carla)
        cuadro = self.cuadro(self.confirmar(orden))
        cuadro.quiere = False
        cuadro.action_listo()
        self.assertEqual(self.estado(self.carla)[0], 'sin')
        self.assertEqual((self.carla.dcasa_promos_no_origen, self.carla.dcasa_promos_no_usuario_id),
                         ('venta', self.vendedora))
        self.assertIs(self.confirmar(self.orden(self.carla)), True, 'Dijo que no hace poco: no sale')
        self.carla.with_user(self.vendedora).with_context(**PANTALLA).write({'email': 'carla.otro.zzcm@example.com'})
        self.assertEqual(self.estado(self.carla)[0], 'sin', 'Con su «no», otro correo no la activa')

    def test_si_se_activo_sola_sigue_diciendolo_y_no_vuelve_a_salir(self):
        dora = self.sin_correo()
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        cuadro = self.cuadro(self.confirmar(self.orden(dora)))
        self.assertTrue(cuadro.quiere)
        cuadro.action_listo()
        self.assertEqual(self.estado(dora), ('si', 'al_agregar_correo'), 'Dejarla activada no es que dijo que sí')
        self.assertIs(self.confirmar(self.orden(dora)), True, 'No sale en cada venta')

    def test_pasado_el_plazo_de_un_no_sale_desactivada(self):
        self.carla.sudo()._dcasa_promos_anotar_no('venta')
        hace_tiempo = fields.Datetime.now() - timedelta(days=181)
        self.carla.sudo().write({'dcasa_promos_no_fecha': hace_tiempo, 'dcasa_promos_pregunta_fecha': hace_tiempo})
        cuadro = self.cuadro(self.confirmar(self.orden(self.carla)))
        self.assertEqual((cuadro.quiere, cuadro.venia_activada), (False, False), 'Su «no» se respeta')
        cuadro.quiere = True
        cuadro.action_listo()
        self.assertEqual(self.estado(self.carla), ('si', 'venta'))
        self.assertIn('la activó quien atendió', self.carla.dcasa_promos_referencia)
        self.assertFalse(self.carla.dcasa_promos_no_fecha)
        self.carla.sudo()._dcasa_promos_anotar_no('venta')
        self.carla.sudo().write({'dcasa_promos_no_fecha': hace_tiempo, 'dcasa_promos_pregunta_fecha': hace_tiempo})
        self.env['ir.config_parameter'].sudo().set_param('dcasa_camila.dias_entre_preguntas', '365')
        self.assertIs(self.confirmar(self.orden(self.carla)), True, 'El plazo es un ajuste')

    def test_sin_la_marca_de_la_pantalla_no_sale(self):
        """Lo automático (Juan, la web, Brian, un RPC sin la marca) nunca ve el cuadro."""
        self.assertIs(self.confirmar(self.orden(self.carla), marca=False), True)
        self.assertIs(self.orden(self.carla).sudo().with_context(dcasa_camila_preguntar=True).action_confirm(), True)

    def test_no_sale_a_quien_no_toca(self):
        # Confirma cinco ventas del mismo sofá: con existencias de sobra (lo apartado no se vende dos veces).
        self.env['stock.quant']._update_available_quantity(
            self.productos[0].product_variant_id, self.bodega.lot_stock_id, 10)
        self.permiso(self.ana)
        self.assertIs(self.confirmar(self.orden(self.ana)), True, 'Ya lo confirmó con su correo de hoy')
        self.beto.sudo()._dcasa_promos_baja('ficha')
        self.assertIs(self.confirmar(self.orden(self.beto)), True, 'Se dio de baja')
        otra = self.env['res.partner'].with_context(dcasa_sin_duplicados=True).create(
            {'name': 'Carla otra ficha', 'email': 'carla.zzcm@example.com', 'phone': '6000-1099'})
        otra.sudo().write({'dcasa_no_contactar': True})
        self.assertIs(self.confirmar(self.orden(self.carla)), True, '«No contactar» en otra ficha con su correo')
        empresa = self.env['res.partner'].create({'name': 'ZZCM Muebles S.A.', 'is_company': True,
                                                  'email': 'compras.zzcm@example.com', 'phone': '6000-1098'})
        self.assertIs(self.confirmar(self.orden(empresa)), True, 'Una empresa sin persona')
        self.marketing.partner_id.sudo().phone = '6000-1097'
        self.assertIs(self.confirmar(self.orden(self.marketing.partner_id), usuario=self.gerencia), True,
                      'Una ficha del equipo')

    def test_sin_correo_lo_pide_lo_revisa_y_lo_guarda(self):
        dora = self.sin_correo()
        orden = self.orden(dora, dcasa_cliente_sin_correo=True)
        cuadro = self.cuadro(self.confirmar(orden))
        self.assertEqual(cuadro.paso, 'pregunta')
        self.assertFalse(cuadro.correo_actual)
        accion = cuadro.action_si()
        self.assertEqual((accion['res_model'], accion['res_id'], cuadro.paso),
                         ('dcasa.camila.pregunta', cuadro.id, 'correo'), 'El mismo cuadro pide el correo')
        self.assertEqual(dora.dcasa_promos_estado, 'sin', 'Sin correo no hay sí')
        cuadro.correo = 'dora.zzcm@'
        with self.assertRaisesRegex(UserError, 'Escribe su correo bien escrito'):
            cuadro.action_si()
        cuadro.correo = 'Dora.Zzcm@Example.com '
        cuadro.action_si()
        self.assertEqual(dora.email, 'dora.zzcm@example.com', 'Se guarda en la ficha, limpio')
        self.assertEqual(self.estado(dora), ('si', 'venta'), 'Dijo que sí: no queda como «se activó sola»')

    def test_sin_correo_el_no_queda_anotado(self):
        dora = self.sin_correo()
        self.cuadro(self.confirmar(self.orden(dora, dcasa_cliente_sin_correo=True))).action_no()
        self.assertEqual(dora.dcasa_promos_no_origen, 'venta')
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(dora)[0], 'sin', 'Dijo que no: su correo no la activa')

    def test_dijo_que_si_pero_no_dio_su_correo(self):
        dora = self.sin_correo()
        cuadro = self.cuadro(self.confirmar(self.orden(dora, dcasa_cliente_sin_correo=True)))
        cuadro.action_si()
        cuadro.action_sin_correo()
        self.assertEqual(dora.dcasa_promos_estado, 'sin')
        self.assertFalse(dora.dcasa_promos_no_fecha, 'No es un «no»: la próxima vez se le pregunta')

    def test_un_fallo_al_armar_el_cuadro_no_traba_la_venta(self):
        from ..models import pregunta as PREGUNTA  # aquí: sin el módulo, falla solo esta prueba

        orden = self.orden(self.carla)
        with patch.object(PREGUNTA.CamilaPregunta, '_accion_para', side_effect=RuntimeError('falla')):
            self.assertIs(self.confirmar(orden), True)
        self.assertEqual(orden.state, 'sale')

    def test_el_cuadro_no_sirve_para_otro_cliente_ni_sin_venta(self):
        """El cuadro se podría crear por RPC con cualquier ficha: el servidor revisa la venta y el cliente."""
        orden = self.orden(self.carla)
        self.confirmar(orden, marca=False)
        Pregunta = self.env['dcasa.camila.pregunta'].with_user(self.vendedora)
        with self.assertRaises(AccessError, msg='Lo arma solo el servidor'):
            Pregunta.create({'partner_id': self.beto.id, 'orden_id': orden.id, 'referencia': 'Venta falsa'})
        # Aunque alguien lo lograra (aquí con sudo), al contestar el servidor revisa todo otra vez.
        falso = Pregunta.sudo().create({'partner_id': self.beto.id, 'orden_id': orden.id, 'referencia': 'Venta falsa',
                                        'paso': 'casilla'}).sudo(False)
        for accion in (falso.action_listo, falso.action_si, falso.action_no):
            with self.subTest(accion.__name__), self.assertRaisesRegex(UserError, 'no corresponde'):
                accion()
        borrador = Pregunta.sudo().create({'partner_id': self.carla.id,
                                           'orden_id': self.orden(self.carla).id}).sudo(False)
        with self.assertRaisesRegex(UserError, 'no corresponde'):
            borrador.action_si()
        with self.assertRaisesRegex(UserError, 'no corresponde'):
            Pregunta.sudo().create({'partner_id': self.carla.id}).sudo(False).action_si()
        self.assertEqual(self.beto.dcasa_promos_estado, 'sin')
        self.assertFalse(self.beto.dcasa_promos_no_fecha)

    def test_al_pagar_sale_y_despues_sigue_lo_de_siempre(self):
        self.env.company.dcasa_ofrecer_impresion_pago = True
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.carla.id,
            'invoice_line_ids': [Command.create({'product_id': self.productos[0].product_variant_id.id,
                                                 'quantity': 1, 'price_unit': 100.0, 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        asistente = self.env['account.payment.register'].with_user(self.gerencia).with_context(
            active_model='account.move', active_ids=factura.ids).create({})
        cuadro = self.cuadro(asistente.with_context(dcasa_camila_preguntar=True).action_create_payments(),
                             usuario=self.gerencia)
        self.assertIn(factura.payment_state, ('paid', 'in_payment'), 'El pago ya quedó hecho')
        self.assertIn(factura.name, cuadro.referencia)
        cuadro.quiere = False
        siguiente = cuadro.action_listo()
        self.assertEqual(siguiente.get('res_model'), 'dcasa.impresion.paquete', 'Después, «Imprimir documentos»')
        self.assertEqual(self.carla.dcasa_promos_no_origen, 'venta')

    def test_pagar_sin_la_marca_no_sale(self):
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.carla.id,
            'invoice_line_ids': [Command.create({'product_id': self.productos[0].product_variant_id.id,
                                                 'quantity': 1, 'price_unit': 100.0, 'tax_ids': [Command.clear()]})]})
        factura.action_post()
        asistente = self.env['account.payment.register'].with_user(self.gerencia).with_context(
            active_model='account.move', active_ids=factura.ids).create({})
        resultado = asistente.action_create_payments()
        self.assertNotEqual(isinstance(resultado, dict) and resultado.get('res_model'), 'dcasa.camila.pregunta')


# ----------------------------------------------------------------------
# 2. Juan: guarda el correo que escribió el cliente y honra siempre un «no»
# ----------------------------------------------------------------------

class JuanCorreoComun(Etapa1bComun):

    def setUp(self):
        super().setUp()
        self.juan = self.env.ref('dcasa_conversaciones.user_juan')
        self.dora = self.sin_correo()
        # Los mensajes van en el pasado (el reloj del servidor recorta los del futuro).
        self.ahora = fields.Datetime.now() - timedelta(hours=1)
        self._n = 0
        self.conv = self.mensaje('cliente', 'Hola, me pasas la cotización de la cama')

    def mensaje(self, autor, texto, minutos=0, ficha=None, numero='50760001040'):
        self._n += 1
        conv, _m, _c = self.env['dcasa.conversacion'].sudo()._registrar_mensaje({
            'canal': 'whatsapp_qr', 'id_externo': numero, 'nombre': 'Dora Zzcm', 'celular': numero,
            'id_mensaje': f'zz-{self._n}', 'direccion': 'entrante' if autor == 'cliente' else 'saliente',
            'autor': autor, 'texto': texto, 'ts': self.ahora + timedelta(minutes=minutos)})
        ficha = ficha or self.dora
        if conv.partner_id != ficha:
            conv.sudo().write({'partner_id': ficha.id})
        return conv

    def herramientas(self, conv=None):
        return self.env['brian.herramientas'].with_user(self.juan).with_context(
            juan_conversacion_id=(conv or self.conv).id)


@tagged('post_install', '-at_install')
class TestJuanYLasNovedades(JuanCorreoComun):

    def test_el_correo_para_la_factura_se_guarda_y_no_la_suscribe(self):
        """Decisión del dueño (2027-01-02): el correo que da para su factura es solo para eso."""
        self.assertEqual(self.conv._estado_para_worker().get('permiso_correo'), 'sin_correo')
        self.mensaje('cliente', 'Claro, mi correo es Dora.Zzcm@example.com', minutos=2)
        respuesta = self.herramientas()._juan_guardar_correo('dora.zzcm@example.com')
        self.assertEqual((respuesta['guardado'], respuesta['novedades']), (True, False))
        self.assertIn('Es solo para eso', respuesta['nota'])
        self.assertIn('no le hables de novedades', respuesta['nota'])
        self.assertNotIn('le van a llegar', respuesta['nota'])
        self.assertNotIn("D'CASA", respuesta['nota'], 'sin la marca de la plantilla de origen (2026-12-08)')
        self.assertEqual(self.dora.email, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(self.dora)[0], 'sin', 'Guardar el correo no la suscribe')
        self.assertEqual(self.conv._estado_para_worker().get('permiso_correo'), 'sin_permiso')

    def test_si_ella_pide_las_novedades_se_activan(self):
        self.mensaje('cliente', 'Mi correo es dora.zzcm@example.com, y mándeme las promociones ahí', minutos=2)
        respuesta = self.herramientas()._juan_guardar_correo('dora.zzcm@example.com', quiere_novedades=True)
        self.assertTrue(respuesta['guardado'] and respuesta['novedades'])
        self.assertIn('si no las quiere te lo diga cuando quiera', respuesta['nota'])
        self.assertEqual(self.estado(self.dora), ('si', 'al_agregar_correo'))
        self.assertEqual(self.dora.dcasa_promos_usuario_id, self.juan, 'Lo agregó Juan')
        self.assertRegex(self.dora.dcasa_promos_referencia, rf'^Chat {self.conv.id} · mensaje \d+$')
        self.assertEqual(self.conv._estado_para_worker().get('permiso_correo'), 'activo')

    def test_el_asistente_no_las_activa_si_ella_no_las_pidio(self):
        """`quiere_novedades` sin que esté en lo que ella escribió no activa nada; un «sin promociones», tampoco."""
        self.mensaje('cliente', 'mi correo es dora.zzcm@example.com', minutos=2)
        respuesta = self.herramientas()._juan_guardar_correo('dora.zzcm@example.com', quiere_novedades=True)
        self.assertEqual((respuesta['guardado'], respuesta['novedades']), (True, False))
        self.assertEqual(self.estado(self.dora)[0], 'sin')
        self.assertTrue(juan_permiso.pide_novedades(['Quiero suscribirme a sus ofertas']))
        self.assertFalse(juan_permiso.pide_novedades(['mi correo, pero no me manden promociones']))
        self.assertFalse(juan_permiso.pide_novedades(['es para la factura']))

    def test_un_correo_que_el_cliente_no_escribio_no_se_guarda(self):
        self.mensaje('cliente', 'sí, mándamela', minutos=2)
        with self.assertRaisesRegex(BrianError, 'no lo escribió el cliente'):
            self.herramientas()._juan_guardar_correo('dora.zzcm@example.com')
        with self.assertRaisesRegex(BrianError, 'no está bien escrito'):
            self.herramientas()._juan_guardar_correo('dora.zzcm@')
        self.assertFalse(self.dora.email)
        self.assertFalse(self.dora.dcasa_promos_fecha)

    def test_no_cambia_un_correo_que_ya_tiene_ni_activa_uno_viejo(self):
        conv = self.mensaje('cliente', 'mi correo es carla.zzcm@example.com', ficha=self.carla, numero='50760001003')
        respuesta = self.herramientas(conv)._juan_guardar_correo('carla.zzcm@example.com')
        self.assertFalse(respuesta['novedades'], 'Ya lo tenía: Juan nunca las activa por su cuenta')
        self.assertEqual(self.estado(self.carla)[0], 'sin')
        self.mensaje('cliente', 'mejor a carla.nuevo.zzcm@example.com', ficha=self.carla, numero='50760001003')
        with self.assertRaisesRegex(BrianError, 'ya tiene otro correo'):
            self.herramientas(conv)._juan_guardar_correo('carla.nuevo.zzcm@example.com')
        self.assertEqual(self.carla.email, 'carla.zzcm@example.com')

    def test_con_un_no_o_una_baja_guarda_el_correo_pero_no_las_activa(self):
        self.dora.sudo()._dcasa_promos_anotar_no('venta')
        self.mensaje('cliente', 'dora.zzcm@example.com', minutos=2)
        respuesta = self.herramientas()._juan_guardar_correo('dora.zzcm@example.com')
        self.assertEqual((respuesta['guardado'], respuesta['novedades']), (True, False))
        self.assertIn('no se las ofrezcas', respuesta['nota'])
        self.assertEqual(self.estado(self.dora)[0], 'sin')

    def test_honra_siempre_un_no(self):
        self.mensaje('cliente', 'mi correo es dora.zzcm@example.com', minutos=2)
        self.herramientas()._juan_guardar_correo('dora.zzcm@example.com')
        self.mensaje('cliente', 'mmm mejor no me manden nada por correo', minutos=4)
        respuesta = self.herramientas()._juan_no_quiere_novedades()
        self.assertTrue(respuesta['anotado'])
        self.assertEqual(self.estado(self.dora)[0], 'sin')
        self.assertEqual((self.dora.dcasa_promos_no_origen, self.dora.dcasa_promos_no_usuario_id),
                         ('juan_whatsapp', self.juan))
        self.assertEqual(self.conv._estado_para_worker().get('permiso_correo'), 'sin_permiso',
                         'Tiene correo y dijo que no: Juan igual sabe que un «no» se honra')
        self.dora.with_user(self.vendedora).with_context(**PANTALLA).write({'email': 'dora.otro.zzcm@example.com'})
        self.assertEqual(self.estado(self.dora)[0], 'sin', 'Su «no» se respeta aunque cambie de correo')

    def test_un_no_antes_de_dar_el_correo_tambien_queda(self):
        self.herramientas()._juan_no_quiere_novedades()
        self.assertTrue(self.dora.dcasa_promos_no_fecha)
        self.mensaje('cliente', 'te dejo mi correo: dora.zzcm@example.com', minutos=2)
        self.assertFalse(self.herramientas()._juan_guardar_correo('dora.zzcm@example.com')['novedades'])

    def test_juan_no_tiene_como_activarlas(self):
        nombres = {h['name'] for h in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        self.assertLessEqual({'juan_guardar_correo', 'juan_no_quiere_novedades'}, nombres)
        self.assertFalse({n for n in nombres if 'permiso' in n or 'activar' in n or 'anotar_si' in n})
        with self.assertRaises(Exception):  # noqa: B017 — cualquier rechazo sirve (acceso o casilla)
            self.dora.with_user(self.juan).write({'dcasa_promos': True})
        self.assertFalse(self.dora.dcasa_promos_fecha)


@tagged('post_install', '-at_install')
class TestCorreoConUnaPersona(JuanCorreoComun):
    """2026-12-02: con el comprobante, el asistente pide el correo (si la ficha no tiene) y pasa la conversación a una
    vendedora en el mismo turno. Lo que el cliente escribe después, con una persona atendiendo, se guarda solo."""

    def con_una_persona(self):
        self.conv._poner_en_humano()
        self.assertFalse(self.conv._controla_bot())

    def avisos(self):
        return self.conv.mensaje_ids.filtered(lambda m: m.tipo == 'aviso' and 'se guardó solo' in (m.texto or ''))

    def test_con_una_persona_atendiendo_el_correo_se_guarda_solo(self):
        self.con_una_persona()
        self.mensaje('cliente', 'Listo, mi correo es Dora.Zzcm@example.com gracias', minutos=2)
        self.assertEqual(self.dora.email, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(self.dora)[0], 'sin', 'nadie se lo dijo al cliente: las novedades no se activan')
        self.assertEqual(len(self.avisos()), 1, 'el equipo lo ve en el hilo')
        self.assertTrue(self.dora.message_ids.filtered(lambda m: 'se guardó solo' in (m.body or '')))
        self.assertEqual(self.conv.estado, 'humano', 'no cambia quién atiende')
        self.assertFalse(self.conv.mensaje_ids.filtered(lambda m: m.autor == 'bot'), 'no contesta nada')

    def test_lo_que_no_se_guarda_solo(self):
        # Con el asistente atendiendo, lo guarda él (guardar_correo), que además se lo dice.
        self.mensaje('cliente', 'mi correo es dora.zzcm@example.com', minutos=1)
        self.assertFalse(self.dora.email)
        self.con_una_persona()
        # Dos correos (el suyo y el de alguien más): que lo vea una persona. Uno mal escrito, tampoco.
        self.mensaje('cliente', 'el mío dora.zzcm@example.com o el de mi esposo beto.zzcm@example.com', minutos=2)
        self.mensaje('cliente', 'dora.zzcm@', minutos=3)
        self.assertFalse(self.dora.email)
        # Una ficha que ya tiene correo no se cambia.
        conv = self.mensaje('cliente', 'hola', ficha=self.carla, numero='50760001003')
        conv._poner_en_humano()
        self.mensaje('cliente', 'mejor a carla.nuevo.zzcm@example.com', ficha=self.carla, numero='50760001003')
        self.assertEqual(self.carla.email, 'carla.zzcm@example.com')
        self.assertFalse(self.avisos())

    def test_un_error_nunca_frena_el_mensaje(self):
        self.con_una_persona()
        with patch.object(type(self.conv), '_dcasa_camila_guardar_correo_solo', side_effect=RuntimeError('x')), \
                self.assertLogs('odoo.addons.dcasa_camila.models.juan_permiso', level='WARNING'):
            self.mensaje('cliente', 'dora.zzcm@example.com', minutos=2)
        self.assertTrue(self.conv.mensaje_ids.filtered(lambda m: m.texto == 'dora.zzcm@example.com'))
        self.assertFalse(self.dora.email)


@tagged('post_install', '-at_install')
class TestJuanPorLaApi(Etapa1bComun, HttpCase):

    def test_de_punta_a_punta_como_lo_hace_juan(self):
        """Por la API, como el Worker: el mensaje con su correo, guardar_correo, el estado y el «no»."""
        cabeceras = {'Authorization': f'Bearer {TOKEN_JUAN}', 'Content-Type': 'application/json'}
        dora = self.sin_correo()
        n = iter(range(1, 10))

        def post(ruta, cuerpo):
            respuesta = self.url_open(f'/dcasa/juan/v1/{ruta}', data=json.dumps(cuerpo), headers=cabeceras)
            self.assertEqual(respuesta.status_code, 200, respuesta.text)
            return respuesta.json()

        def mensaje(texto):
            return post('mensaje', {
                'canal': 'whatsapp_qr', 'id_externo': '50760001040', 'nombre': 'Dora Zzcm', 'celular': '50760001040',
                'id_mensaje': f'zz-api-{next(n)}', 'direccion': 'entrante', 'autor': 'cliente', 'texto': texto,
                'ts': (fields.Datetime.now() - timedelta(minutes=5)).replace(microsecond=0).isoformat() + 'Z'})

        with patch.dict(os.environ, {'JUAN_ODOO_TOKEN': TOKEN_JUAN, 'JUAN_WORKER_TOKEN': '', 'JUAN_URL': ''}):
            definiciones = self.url_open('/dcasa/juan/v1/herramientas', headers=cabeceras).json()['herramientas']
            self.assertLessEqual({'guardar_correo', 'no_quiere_novedades'}, {h['nombre'] for h in definiciones})
            primero = mensaje('Hola, me pasas la cotización')
            conv = self.env['dcasa.conversacion'].sudo().browse(primero['conversacion_id'])
            conv.write({'partner_id': dora.id})
            self.assertEqual(mensaje('mi correo es dora.zzcm@example.com').get('permiso_correo'), 'sin_correo')
            guardar = post('herramienta', {'nombre': 'guardar_correo', 'conversacion_id': conv.id,
                                           'argumentos': {'correo': 'dora.zzcm@example.com'}})
            self.assertTrue(guardar['ok'] and not guardar['resultado']['novedades'], guardar)
            self.assertEqual(mensaje('gracias').get('permiso_correo'), 'sin_permiso')
            no = post('herramienta', {'nombre': 'no_quiere_novedades', 'conversacion_id': conv.id, 'argumentos': {}})
            self.assertTrue(no['ok'] and no['resultado']['anotado'], no)
        self.assertEqual(self.estado(dora)[0], 'sin')
        self.assertEqual(dora.dcasa_promos_no_origen, 'juan_whatsapp')


# ----------------------------------------------------------------------
# 3. La pantalla de Camila: por dónde llegaron
# ----------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestPorCamino(Etapa1bComun):

    def test_la_pantalla_cuenta_por_camino(self):
        self.permiso(self.ana)                         # la casilla (tienda)
        self.permiso(self.beto, origen='venta')
        self.permiso(self.carla, origen='juan_whatsapp')
        nueva = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'Elena Zzcm', 'email': 'elena.zzcm@example.com', 'phone': '6000-1050'})
        self.assertEqual(nueva.dcasa_promos_origen, 'al_agregar_correo')
        caminos = {c['clave']: c['n'] for c in self.Camila.with_user(self.marketing).panel()['por_camino']}
        self.assertEqual(caminos['tienda'], 1)
        self.assertEqual(caminos['venta'], 1)
        self.assertEqual(caminos['juan_whatsapp'], 1)
        self.assertEqual(caminos['al_agregar_correo'], 1)
        self.assertEqual(caminos['factura'], 0)
        self.assertNotIn('web', caminos, '«Sitio web» solo si hay alguno')
        self.assertEqual(json.loads(json.dumps(caminos)), caminos, 'Solo cuántos (nada de nombres)')


# ----------------------------------------------------------------------
# 4. En el navegador: el cuadro al confirmar (con la regla del scroll y sin la X)
# ----------------------------------------------------------------------

CUADRO = """
    await esperar(() => document.querySelector('.o_form_statusbar'), 'la venta');
    await new Promise((ok) => setTimeout(ok, 300));
    let confirmar = document.querySelector('.o_form_statusbar button[name="action_confirm"]');
    if (!confirmar) {
        // En el celular, los botones de la venta van en el menú de la barra («⋮»).
        const menu = await esperar(() => document.querySelector('.o_statusbar_buttons .dropdown-toggle'),
                                   'el menú de los botones');
        menu.click();
        confirmar = await esperar(() => document.querySelector('.dropdown-menu button[name="action_confirm"], '
                                                               + '.o-dropdown--menu button[name="action_confirm"]'),
                                  'el botón Confirmar en el menú');
    }
    confirmar.click();
    const cuerpo = await esperar(() => document.querySelector('.o_dcasa_camila_pregunta'), 'el cuadro');
    const contenido = cuerpo.closest('.modal-content');
    const cerrar = contenido.querySelector('.modal-header .btn-close, .modal-header .oi-arrow-left');
    if (cerrar && getComputedStyle(cerrar).display !== 'none') {
        throw new Error('El cuadro se puede cerrar sin contestar');
    }
    const desborde = getComputedStyle(contenido.querySelector('.modal-body')).overflowY;
    if (!['auto', 'scroll'].includes(desborde)) {
        throw new Error('El cuadro no baja con su propio scroll (overflow-y: ' + desborde + ')');
    }
    if (contenido.getBoundingClientRect().bottom > window.innerHeight + 2) {
        throw new Error('El cuadro se sale de la pantalla');
    }
    if (document.documentElement.scrollWidth > window.innerWidth + 1) {
        throw new Error('Hay scroll de lado');
    }
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await new Promise((ok) => setTimeout(ok, 400));
    if (!document.querySelector('.o_dcasa_camila_pregunta')) {
        throw new Error('Escape cerró el cuadro sin contestar (y se perdía lo que seguía)');
    }
"""

DESACTIVAR = """
    const casilla = await esperar(() => document.querySelector('.o_camila_pregunta_casilla input[type="checkbox"]'),
                                  'la casilla');
    if (!casilla.checked) { throw new Error('La casilla tenía que venir activada'); }
    const navy = getComputedStyle(casilla).backgroundColor;
    if (navy !== 'rgb(27, 50, 70)') { throw new Error('La casilla no está en el navy de la marca: ' + navy); }
    if (!cuerpo.textContent.includes('Se le enviarán novedades a carla.zzcm@example.com')) {
        throw new Error('Falta a qué correo le llegarían');
    }
    if (!cuerpo.textContent.includes('Si el cliente dijo que no, desactívala')) { throw new Error('Falta la ayuda'); }
    casilla.click();
    await esperar(() => !casilla.checked, 'que se desactive');
    document.querySelector('.o_camila_pregunta_listo').click();
"""

SI_Y_CORREO = """
    if (!cuerpo.textContent.includes('quiere recibir novedades de')) { throw new Error('Falta la pregunta'); }
    await esperar(() => document.querySelector('.o_camila_pregunta_si'), 'el botón Sí');
    if (!document.querySelector('.o_camila_pregunta_no')) { throw new Error('Falta el botón No'); }
    document.querySelector('.o_camila_pregunta_si').click();
    const campo = await esperar(() => document.querySelector('.o_camila_pregunta_correo input'),
                                'el mismo cuadro pidiendo el correo');
    campo.value = 'elsa.zzcm@example.com';
    campo.dispatchEvent(new Event('input', { bubbles: true }));
    campo.dispatchEvent(new Event('change', { bubbles: true }));
    document.querySelector('.o_camila_pregunta_guardar').click();
"""

CERRADO = """
    await esperar(() => !document.querySelector('.o_dcasa_camila_pregunta'), 'que se cierre el cuadro');
    sinErrores();
"""


@tagged('post_install', '-at_install')
class TestPreguntaEnElNavegador(Etapa1bComun, HttpCase):

    def correr(self, cuerpo, orden):
        from odoo.addons.dcasa_contactos.tests.test_fijo_y_copiar_navegador import COMUN

        codigo = '(async () => {' + COMUN + cuerpo + "sinErrores(); console.log('test successful'); })();"
        self.browser_js(f'/odoo/sale.order/{orden.id}', codigo, ready='odoo.isReady', login='zzcm_vendedora',
                        timeout=180)

    def test_al_confirmar_la_casilla_viene_activada_y_desactivarla_anota_el_no(self):
        self.browser_size = '1366x768'
        orden = self.orden(self.carla)
        self.correr(CUADRO + DESACTIVAR + CERRADO, orden)
        self.assertEqual(orden.state, 'sale')
        self.carla.invalidate_recordset()
        self.assertEqual((self.carla.dcasa_promos_estado, self.carla.dcasa_promos_no_origen), ('sin', 'venta'))

    def test_en_el_celular_pide_el_correo_si_no_tiene(self):
        self.browser_size = '390x844'
        elsa = self.sin_correo('Elsa Zzcm', '6000-1041')
        orden = self.orden(elsa, dcasa_cliente_sin_correo=True)
        self.correr(CUADRO + SI_Y_CORREO + CERRADO, orden)
        elsa.invalidate_recordset()
        self.assertEqual((elsa.email, elsa.dcasa_promos_estado, elsa.dcasa_promos_origen),
                         ('elsa.zzcm@example.com', 'si', 'venta'))


# ----------------------------------------------------------------------
# 5. Lo que encontró la revisión adversarial (2026-11-06), cada uno con su prueba
# ----------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestRevisionAdversarial(Etapa1bComun):

    PEDIDO = ('¡Hola Dani! Soy Vendedora de D\'CASA. Para atenderte mejor, ¿me regalas tu correo? Así te avisamos de '
              'promociones, del programa Socios D\'CASA y de los beneficios de cumpleaños.')

    def sofia_pidio_y_contesto(self):
        """Una ficha que dio su correo cuando Sofía se lo pidió para avisarle de promociones (hace 2 días)."""
        from odoo.addons.dcasa_conversaciones.models.mensaje import CLAVE_SISTEMA

        dani = self.env['res.partner'].create({'name': 'Dani Zzcm', 'phone': '6000-1020'})
        conv = self.env['dcasa.conversacion'].sudo().create({
            'canal': 'whatsapp_cloud', 'id_externo': '50760001020', 'partner_id': dani.id, 'estado': 'humano'})
        hace = fields.Datetime.now() - timedelta(days=2)
        self.env['dcasa.sofia.propuesta'].sudo().create({
            'clave': f'pedir_datos:partner:{dani.id}', 'tipo': 'pedir_datos', 'estado': 'aplicada',
            'pide_datos': True, 'partner_id': dani.id, 'conversacion_id': conv.id, 'accion': 'chat',
            'resuelta_por': self.vendedora.id, 'resuelta_en': hace})
        Mensaje = self.env['dcasa.mensaje'].sudo().with_context(**{CLAVE_SISTEMA: True})
        for autor, texto, minutos in (('vendedora', self.PEDIDO, 1), ('cliente', 'es dani.zzcm@example.com', 30)):
            Mensaje.create({
                'conversacion_id': conv.id, 'id_mensaje': f'm-{autor}-{minutos}', 'tipo': 'mensaje',
                'direccion': 'entrante' if autor == 'cliente' else 'saliente', 'autor': autor, 'texto': texto,
                'ts': hace + timedelta(minutes=minutos),
                'estado_envio': 'recibido' if autor == 'cliente' else 'enviado',
                'usuario_id': self.vendedora.id if autor == 'vendedora' else False})
        dani.email = 'dani.zzcm@example.com'
        return dani

    # B1 ---------------------------------------------------------------------------------------------------------------
    def test_b1_el_cron_de_sofia_no_borra_un_no(self):
        dani = self.sofia_pidio_y_contesto()
        self.assertEqual(self.env['res.partner']._dcasa_promos_de_sofia(), 1)
        dani.with_user(self.vendedora).write({'dcasa_promos': False})   # después dijo que no
        no = dani.dcasa_promos_no_fecha
        self.assertTrue(no)
        self.env['dcasa.camila'].sudo()._cron_sincronizar()   # la vuelta de cada hora (y antes de cada envío)
        self.assertEqual(self.estado(dani)[0], 'sin', 'Su «no» manda: lo de Sofía no lo vuelve a suscribir')
        self.assertEqual(dani.dcasa_promos_no_fecha, no, 'Y el «no» sigue anotado')

    def test_b1_solo_un_acto_explicito_borra_el_no_y_nunca_uno_mas_nuevo(self):
        self.carla.sudo()._dcasa_promos_anotar_no('venta', self.vendedora)
        for origen in ('sofia_whatsapp', 'juan_whatsapp', 'al_agregar_correo', 'venta_venia_activada', 'tienda'):
            with self.subTest(origen):
                self.assertFalse(self.carla.sudo()._dcasa_promos_registrar(origen), 'Sin acto explícito, no')
        antes_del_no = self.carla.dcasa_promos_no_fecha - timedelta(minutes=5)
        self.assertFalse(self.carla.sudo()._dcasa_promos_registrar('tienda', explicito=True, fecha=antes_del_no),
                         'Un «sí» más viejo que el «no» no lo borra')
        self.assertTrue(self.carla.sudo()._dcasa_promos_registrar('tienda', self.vendedora, explicito=True))
        self.assertFalse(self.carla.dcasa_promos_no_fecha)

    # S1 ---------------------------------------------------------------------------------------------------------------
    def fusionar(self, queda, se_va):
        """Fusiona como un administrador del equipo (no el sistema: así la activación por la pantalla podría correr)."""
        admin = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Admin Zzcm', 'login': 'zzcm_admin_fusion', 'email': 'admin.fusion.zzcm@example.com',
            'group_ids': [Command.set([self.env.ref('base.group_user').id, self.env.ref('base.group_system').id,
                                       self.env.ref('base.group_partner_manager').id,
                                       self.env.ref('dcasa_base.group_gerencia').id])]})
        wizard = self.env['base.partner.merge.automatic.wizard'].with_context(active_test=False).create({})
        wizard.with_user(admin).with_context(**PANTALLA)._merge((queda | se_va).ids, queda.with_user(admin))

    def test_s1_fusionar_no_suscribe_ni_borra_el_no(self):
        queda = self.env['res.partner'].create({'name': 'Rita Zzcm', 'phone': '6000-1071'})
        se_va = self.env['res.partner'].create({'name': 'Rita Zzcm', 'phone': '6000-1072',
                                                'email': 'rita.zzcm@example.com'})
        se_va.sudo()._dcasa_promos_anotar_no('venta', self.vendedora)
        se_va.sudo().write({'dcasa_promos_no_fecha': fields.Datetime.now() - timedelta(days=30)})
        self.fusionar(queda, se_va)
        self.assertEqual(queda.email, 'rita.zzcm@example.com')
        self.assertEqual(self.estado(queda)[0], 'sin', 'El correo que pasa al fusionar no activa nada')
        self.assertTrue(queda.dcasa_promos_no_fecha, 'Y su «no» sobrevive')

    def test_s1_un_no_le_gana_a_un_si_automatico_al_fusionar(self):
        queda = self.env['res.partner'].create({'name': 'Sol Zzcm', 'phone': '6000-1073'})
        self.agregar_correo(queda, 'sol.zzcm@example.com')
        self.assertEqual(self.estado(queda), ('si', 'al_agregar_correo'))
        se_va = self.env['res.partner'].with_context(dcasa_sin_duplicados=True).create(
            {'name': 'Sol Zzcm', 'phone': '6000-1074', 'email': 'sol.zzcm@example.com'})
        se_va.sudo()._dcasa_promos_anotar_no('venta', self.vendedora)
        se_va.sudo().write({'dcasa_promos_no_fecha': fields.Datetime.now() - timedelta(days=30)})
        self.fusionar(queda, se_va)
        self.assertEqual(self.estado(queda)[0], 'sin', 'El «sí» que nadie preguntó no le gana a un «no»')
        self.assertTrue(queda.dcasa_promos_no_fecha)

    # S2 ---------------------------------------------------------------------------------------------------------------
    def test_s2_desmarcar_y_cambiar_el_correo_en_el_mismo_guardado_es_un_no(self):
        dora = self.sin_correo()
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(dora)[0], 'si')
        dora.with_user(self.vendedora).with_context(**PANTALLA).write(
            {'email': 'dora.nuevo.zzcm@example.com', 'dcasa_promos': False})
        self.assertEqual(self.estado(dora)[0], 'sin')
        self.assertEqual(dora.dcasa_promos_no_origen, 'ficha')

    def test_s2_crear_con_la_casilla_desmarcada_es_un_no(self):
        nueva = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'Elena Zzcm', 'email': 'elena.zzcm@example.com', 'phone': '6000-1050', 'dcasa_promos': False})
        self.assertEqual(self.estado(nueva)[0], 'sin')
        self.assertEqual(nueva.dcasa_promos_no_origen, 'ficha')
        sin = self.env['res.partner'].with_user(self.vendedora).with_context(**PANTALLA).create(
            {'name': 'Fabi Zzcm', 'phone': '6000-1051', 'dcasa_sin_correo': True, 'dcasa_promos': False})
        self.assertFalse(sin.dcasa_promos_no_fecha, 'Sin correo, la casilla apagada no es un «no»')

    def test_s2_en_la_pantalla_la_casilla_se_ve_activada_al_escribir_el_correo(self):
        from odoo.tests import Form

        Partner = self.env['res.partner'].with_user(self.vendedora)
        with Form(Partner) as ficha:
            ficha.name = 'Gina Zzcm'
            ficha.phone = '6000-1052'
            ficha.email = 'gina.zzcm@example.com'
            self.assertTrue(ficha.dcasa_promos, 'Se ve lo que va a pasar al guardar')
        gina = Partner.search([('email', '=', 'gina.zzcm@example.com')])
        self.assertEqual(self.estado(gina), ('si', 'al_agregar_correo'), 'Activada al guardar no es «tienda»')
        with Form(Partner) as ficha:
            ficha.name = 'Hilda Zzcm'
            ficha.phone = '6000-1053'
            ficha.email = 'hilda.zzcm@example.com'
            ficha.dcasa_promos = False   # el cliente dijo que no
        hilda = Partner.search([('email', '=', 'hilda.zzcm@example.com')])
        self.assertEqual(self.estado(hilda)[0], 'sin')
        self.assertEqual(hilda.dcasa_promos_no_origen, 'ficha')
        with Form(gina) as ficha:   # cambia de correo en la pantalla: el nuevo también se activa solo
            ficha.email = 'gina.nuevo.zzcm@example.com'
            self.assertTrue(ficha.dcasa_promos)
        self.assertEqual(self.estado(gina), ('si', 'al_agregar_correo'))
        self.assertEqual(gina.dcasa_promos_correo, 'gina.nuevo.zzcm@example.com')

    def test_s2_el_correo_de_sus_datos_en_la_venta_activa(self):
        from odoo.tests import Form

        dora = self.sin_correo()
        orden = self.orden(dora, dcasa_cliente_sin_correo=True)
        with Form(orden.with_user(self.vendedora)) as venta:
            venta.dcasa_cliente_sin_correo = False
            venta.dcasa_cliente_correo = 'dora.zzcm@example.com'
        self.assertEqual(dora.email, 'dora.zzcm@example.com')
        self.assertEqual(self.estado(dora), ('si', 'al_agregar_correo'))

    # S3 y S4 ----------------------------------------------------------------------------------------------------------
    def test_s3_la_ficha_de_un_empleado_no(self):
        if 'hr.employee' not in self.env:
            self.skipTest('Sin Empleados')
        empleado = self.env['hr.employee'].with_context(**PANTALLA).create(
            {'name': 'Empleado Zzcm', 'work_email': 'empleado.zzcm@example.com'})
        self.assertTrue(empleado.work_contact_id)
        self.assertFalse(empleado.work_contact_id.dcasa_promos_fecha)
        self.assertEqual(empleado.work_contact_id._dcasa_promos_motivo_para_no_activar(), 'equipo')

    def test_s4_ni_proveedores_ni_destinatarios_del_chatter_ni_la_creacion_rapida(self):
        from odoo.tests import Form

        with Form(self.env['res.partner'].with_user(self.gerencia).with_context(
                res_partner_search_mode='supplier')) as ficha:
            ficha.name = 'Carpintero Zzcm'
            ficha.phone = '6000-1081'
            ficha.email = 'carpintero.zzcm@example.com'
        proveedor = self.env['res.partner'].search([('email', '=', 'carpintero.zzcm@example.com')])
        self.assertEqual(proveedor.supplier_rank, 1)
        self.assertFalse(proveedor.dcasa_promos_fecha, 'La decisión es de clientes')
        Partner = self.env['res.partner'].with_user(self.vendedora)
        del_chatter = Partner.concat(*Partner._find_or_create_from_emails(['Iris Zzcm <iris.zzcm@example.com>']))
        rapida = Partner.browse(Partner.name_create('Juana Zzcm <juana.zzcm@example.com>')[0])
        for ficha in del_chatter | rapida:
            with self.subTest(ficha.email):
                self.assertTrue(ficha.email)
                self.assertFalse(ficha.dcasa_promos_fecha)

    # S5 ---------------------------------------------------------------------------------------------------------------
    def test_s5_un_error_de_quien_llama_no_se_traga(self):
        import psycopg2

        from odoo.tools import mute_logger

        dora = self.sin_correo()
        self.env.flush_all()
        moneda = self.env.company.currency_id.sudo()
        moneda.rounding = 0   # algo pendiente de quien llama que la base va a rechazar (como un conflicto de la venta)
        # El assertRaises de Odoo abre un savepoint que escribiría lo pendiente antes de tiempo: aquí el de unittest y
        # un savepoint sin flush, para que el error salga de donde tiene que salir (de guardar el correo, no tragado).
        with mute_logger('odoo.sql_db'), unittest.TestCase.assertRaises(self, psycopg2.errors.CheckViolation):
            with self.env.cr.savepoint(flush=False):
                self.agregar_correo(dora, 'dora.zzcm@example.com')
        moneda.rounding = 0.01

    # N1, N2, N3, N5 ---------------------------------------------------------------------------------------------------
    def test_n1_el_plazo_cuenta_desde_que_sale_el_cuadro(self):
        dora = self.sin_correo()
        orden = self.orden(dora, dcasa_cliente_sin_correo=True)
        self.cuadro(self.confirmar(orden))   # lo cierran sin contestar
        self.assertTrue(dora.dcasa_promos_pregunta_fecha)
        self.assertIs(self.confirmar(self.orden(dora, dcasa_cliente_sin_correo=True)), True,
                      'No vuelve a salir minutos después (p. ej. al cobrar)')

    def test_n2_un_cuadro_viejo_no_le_gana_a_un_no_mas_nuevo(self):
        cuadro = self.cuadro(self.confirmar(self.orden(self.carla)))
        self.carla.sudo()._dcasa_promos_anotar_no('ficha', self.vendedora)
        with self.assertRaisesRegex(UserError, 'dijo que no'):
            cuadro.action_listo()
        self.assertEqual(self.estado(self.carla)[0], 'sin')

    def test_n3_sin_usuario_no_se_activa_nada(self):
        from odoo import api

        sin_usuario = api.Environment(self.env.cr, None, dict(PANTALLA))
        self.assertFalse(sin_usuario['res.partner']._dcasa_promos_auto_permitido())

    def test_n5_cada_quien_sus_cuadros_y_solo_la_casilla_y_el_correo(self):
        cuadro = self.cuadro(self.confirmar(self.orden(self.carla)))
        with self.assertRaises(AccessError):
            cuadro.write({'referencia': 'Otra cosa', 'siguiente': '{"type": "ir.actions.act_url"}'})
        with self.assertRaises(AccessError):
            cuadro.with_user(self.marketing).read(['referencia'])
        cuadro.write({'quiere': False})
        self.assertFalse(cuadro.quiere)


# ----------------------------------------------------------------------
# 6. La segunda revisión (2026-11-06), cada uno con su prueba
# ----------------------------------------------------------------------

@tagged('post_install', '-at_install')
class TestSegundaRevision(Etapa1bComun):

    def test_el_enlace_si_quiero_despues_de_un_no_lo_anota(self):
        """El cliente toca «Sí, quiero» en su correo: es un acto explícito, así que borra un «no» viejo."""
        Camila = self.env['dcasa.camila'].sudo()
        self.carla.sudo()._dcasa_promos_anotar_no('ficha', self.vendedora)
        url = Camila._enlace_si(self.carla, self.carla)
        token = url.split('t=', 1)[1]
        self.assertEqual(Camila._enlace_confirmar(token), 'gracias')
        self.assertEqual(self.estado(self.carla), ('si', 'bienvenida'))
        self.assertFalse(self.carla.dcasa_promos_no_fecha)
        self.assertEqual(Camila._enlace_leer(token)[0], 'ya', 'El mismo enlace ya no vuelve a preguntar')

    def _error_que_sale(self, accion):
        """Corre ``accion`` con un precommit pendiente de QUIEN LLAMA que la base va a rechazar (como el seguimiento de
        la venta) y devuelve el error que salió (o ``None`` si se lo tragaron). La transacción se deja como estaba."""
        import psycopg2

        from odoo.tools import mute_logger

        moneda = self.env.company.currency_id.id
        self.env.flush_all()
        self.env.cr.precommit.run()
        self.env.cr.precommit.add(
            lambda: self.env.cr.execute('UPDATE res_currency SET rounding = 0 WHERE id = %s', [moneda]))
        afuera = self.env.cr.savepoint(flush=False)
        try:
            with mute_logger('odoo.addons.dcasa_camila.models.permiso', 'odoo.addons.dcasa_camila.models.pregunta',
                             'odoo.sql_db'):
                try:
                    accion()
                    return None
                except psycopg2.Error as error:
                    return type(error).__name__
        finally:
            afuera.close(rollback=True)
            self.env.cr.precommit.clear()
            self.env.invalidate_all()

    def test_un_precommit_de_quien_llama_que_falla_no_se_traga_al_guardar_el_correo(self):
        dora = self.sin_correo()
        self.assertEqual(self._error_que_sale(lambda: self.agregar_correo(dora, 'dora.zzcm@example.com')),
                         'CheckViolation')

    def test_un_precommit_de_quien_llama_que_falla_no_se_traga_al_confirmar(self):
        orden = self.orden(self.carla)
        self.assertEqual(self._error_que_sale(lambda: self.confirmar(orden)), 'CheckViolation')

    def test_una_empresa_nueva_o_un_correo_con_baja_no_anotan_un_no_que_nadie_dijo(self):
        from odoo.tests import Form

        with Form(self.env['res.partner'].with_user(self.vendedora)) as ficha:
            ficha.company_type = 'company'
            ficha.name = 'ZZCM Muebles S.A.'
            ficha.phone = '6000-2001'
            ficha.email = 'compras.zzcm@example.com'
            self.assertFalse(ficha.dcasa_promos)
        empresa = self.env['res.partner'].search([('email', '=', 'compras.zzcm@example.com')])
        self.assertFalse(empresa.dcasa_promos_no_fecha, 'Nadie dijo que no')
        self.assertFalse(empresa.dcasa_promos_fecha)
        self.beto.sudo()._dcasa_promos_baja('correo')
        with Form(self.env['res.partner'].with_user(self.vendedora).with_context(dcasa_sin_duplicados=True)) as ficha:
            ficha.name = 'Bea Zzcm'
            ficha.phone = '6000-2002'
            ficha.email = 'beto.zzcm@example.com'
        bea = self.env['res.partner'].search([('name', '=', 'Bea Zzcm')])
        self.assertFalse(bea.dcasa_promos_no_fecha)

    def test_de_empresa_a_persona_la_casilla_se_activa(self):
        from odoo.tests import Form

        with Form(self.env['res.partner'].with_user(self.vendedora)) as ficha:
            ficha.company_type = 'company'
            ficha.name = 'Ceci Zzcm'
            ficha.phone = '6000-2004'
            ficha.email = 'ceci.zzcm@example.com'
            ficha.company_type = 'person'   # se equivocó: es una persona
            self.assertTrue(ficha.dcasa_promos)
        ceci = self.env['res.partner'].search([('email', '=', 'ceci.zzcm@example.com')])
        self.assertEqual(self.estado(ceci), ('si', 'al_agregar_correo'))
        self.assertFalse(ceci.dcasa_promos_no_fecha)

    def test_con_un_no_viejo_marcar_con_el_correo_nuevo_en_el_mismo_guardado_es_un_si(self):
        from odoo.tests import Form

        dora = self.sin_correo()
        dora.sudo()._dcasa_promos_anotar_no('venta', self.vendedora)
        dora.sudo().write({'dcasa_promos_no_fecha': fields.Datetime.now() - timedelta(days=30)})
        with Form(dora.with_user(self.vendedora)) as ficha:
            ficha.dcasa_sin_correo = False
            ficha.email = 'dora.zzcm@example.com'
            self.assertFalse(ficha.dcasa_promos, 'Con su «no», no se ve activada')
            ficha.dcasa_promos = True   # ahora el cliente dice que sí
        self.assertEqual(self.estado(dora), ('si', 'tienda'), 'Lo marcó una persona: borra el «no» viejo')
        self.assertFalse(dora.dcasa_promos_no_fecha)

    def test_desmarcar_con_el_mismo_correo_en_mayusculas_es_un_no(self):
        from odoo.tests import Form

        self.permiso(self.carla)
        with Form(self.carla.with_user(self.vendedora)) as ficha:
            ficha.email = 'Carla.Zzcm@Example.com'
            ficha.dcasa_promos = False
        self.assertEqual(self.estado(self.carla)[0], 'sin')
        self.assertEqual(self.carla.dcasa_promos_no_origen, 'ficha')

    def test_borrar_el_correo_no_es_un_no(self):
        from odoo.tests import Form

        dora = self.sin_correo()
        self.agregar_correo(dora, 'dora.zzcm@example.com')
        with Form(dora.with_user(self.vendedora)) as ficha:
            ficha.email = False
            ficha.dcasa_sin_correo = True
        self.assertFalse(dora.dcasa_promos_no_fecha, 'La pantalla apagó la casilla sola: nadie dijo que no')

    def test_el_correo_de_sus_datos_en_la_factura_activa(self):
        from odoo.tests import Form

        rita = self.env['res.partner'].create({'name': 'Rita Zzcm', 'phone': '6000-2005'})
        factura = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': rita.id,
            'invoice_line_ids': [Command.create({'product_id': self.productos[0].product_variant_id.id,
                                                 'price_unit': 100.0})]})
        with Form(factura.with_user(self.vendedora)) as pantalla:
            pantalla.dcasa_cliente_correo = 'rita.zzcm@example.com'
        self.assertEqual(rita.email, 'rita.zzcm@example.com')
        self.assertEqual(self.estado(rita), ('si', 'al_agregar_correo'))

    def test_juan_sabe_que_un_no_se_honra_aunque_no_reciba_las_novedades(self):
        conv, _m, _c = self.env['dcasa.conversacion'].sudo()._registrar_mensaje({
            'canal': 'whatsapp_qr', 'id_externo': '50760001003', 'nombre': 'Carla Zzcm', 'celular': '50760001003',
            'id_mensaje': 'zz-sin-permiso', 'direccion': 'entrante', 'autor': 'cliente', 'texto': 'hola',
            'ts': fields.Datetime.now() - timedelta(minutes=5)})
        conv.sudo().write({'partner_id': self.carla.id})
        self.assertEqual(self.estado(self.carla)[0], 'sin', 'Un cliente de antes: correo, sin permiso')
        self.assertEqual(conv._estado_para_worker().get('permiso_correo'), 'sin_permiso')
