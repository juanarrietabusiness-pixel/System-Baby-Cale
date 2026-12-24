from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_brian.models.registro import BrianError
from odoo.addons.dcasa_conversaciones.models.crm_reglas import FRIO, TIBIO
from odoo.addons.dcasa_conversaciones.tests.common import JuanCase
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from ..models import reglas as R


@tagged('post_install', '-at_install', 'dcasa_zona')
class TestZona(JuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Caso = cls.env['dcasa.za.caso']
        cls.otra = new_test_user(cls.env, login='za_otra', name='Otra Vendedora',
                                 groups='base.group_user,sales_team.group_sale_salesman')
        cls.producto = cls.env['product.product'].create({
            'name': 'Pañales de prueba', 'list_price': 30.0, 'type': 'consu', 'taxes_id': [(5, 0, 0)]})
        # Lo que ya hubiera en la base no estorba: cada prueba mira solo lo suyo.
        cls.Caso.search([]).unlink()

    def cliente(self, nombre='Ana Prueba', **extra):
        return self.env['res.partner'].create({'name': nombre, **extra})

    def cotizacion(self, partner, horas=30, precio=30.0, **extra):
        orden = self.env['sale.order'].create({
            'partner_id': partner.id, 'order_line': [(0, 0, {
                'product_id': self.producto.id, 'product_uom_qty': 1, 'price_unit': precio})], **extra})
        orden.date_order = fields.Datetime.now() - timedelta(hours=horas)
        return orden

    def chat(self, horas=30, autor='cliente', temperatura=TIBIO, **valores):
        """Un chat con oportunidad abierta, sin nada pendiente del asistente."""
        cuando = fields.Datetime.now().replace(microsecond=0) - timedelta(hours=horas)
        conv = self.conversacion('Quiero pañales talla 3', ts=cuando,
                                 id_externo=valores.pop('id_externo', '50761234567'))
        lead = conv.oportunidad_id or self.env['crm.lead'].create({
            'name': 'Pañales', 'type': 'opportunity', 'partner_id': conv.partner_id.id})
        lead.dcasa_temperatura = temperatura
        conv.write({'oportunidad_id': lead.id, 'ultima_actividad': cuando, 'ultimo_mensaje_cliente': cuando,
                    'ultimo_mensaje_autor': autor, 'estado': 'bot', 'seguimiento_proximo': False,
                    'seguimiento_pedido_en': False, 'escribirle_el': False, 'traspaso_sin_atender_desde': False,
                    **valores})
        return conv

    def barrer(self):
        self.Caso._barrer()

    def caso(self, partner):
        return self.Caso.search([('partner_id', '=', partner.commercial_partner_id.id)], order='id desc', limit=1)

    # ------------------------------------------------------------------ quién entra

    def test_entra_la_cotizacion_que_nadie_movio(self):
        vieja, nueva, vacia = self.cliente(), self.cliente('Bea'), self.cliente('Caro')
        orden = self.cotizacion(vieja)
        self.cotizacion(nueva, horas=2)
        self.cotizacion(vacia, precio=0.0)
        self.barrer()
        caso = self.caso(vieja)
        self.assertEqual((caso.motivo, caso.orden_id, caso.estado), (R.COTIZACION, orden, R.ABIERTO))
        self.assertFalse(self.caso(nueva))
        self.assertFalse(self.caso(vacia))
        self.barrer()
        self.assertEqual(self.Caso.search_count([('partner_id', '=', vieja.id)]), 1, 'una vez por clienta')

    def test_no_entra_quien_no_debe(self):
        no_contactar = self.cliente(dcasa_no_contactar=True)
        acordada = self.cliente('Bea')
        equipo = self.vendedora.partner_id
        self.cotizacion(no_contactar)
        self.cotizacion(equipo)
        self.cotizacion(acordada).dcasa_fecha_pago_acordada = fields.Date.today() + timedelta(days=3)
        compro = self.cliente('Caro')
        self.cotizacion(compro, horas=40)
        self.cotizacion(compro, horas=35).action_confirm()
        antigua = self.cliente('Dora')
        self.cotizacion(antigua, horas=24 * 60)
        self.barrer()
        for partner in (no_contactar, acordada, equipo, compro, antigua):
            self.assertFalse(self.caso(partner), partner.name)

    def test_entra_la_interesada_y_no_la_fria(self):
        conv = self.chat()
        fria = self.chat(id_externo='50769998877', temperatura=FRIO)
        self.barrer()
        self.assertEqual(self.caso(conv.partner_id).motivo, R.INTERES)
        self.assertFalse(self.caso(fria.partner_id))

    def test_mientras_le_toca_al_asistente_no_entra(self):
        manana = fields.Datetime.now() + timedelta(days=1)
        for campo in ('seguimiento_proximo', 'escribirle_el', 'recordatorio_pago_en'):
            conv = self.chat()
            self.cotizacion(conv.partner_id)
            conv.write({campo: manana})   # después de la cotización: crearla recalcula el seguimiento
            self.barrer()
            self.assertFalse(self.caso(conv.partner_id), campo)
            conv.write({campo: False})
        self.barrer()
        self.assertTrue(self.caso(conv.partner_id), 'cuando el asistente ya no tiene nada pendiente, entra')

    def test_entra_quien_espera_a_una_persona(self):
        conv = self.chat(horas=5, estado='humano', asignada_a=self.vendedora.id)
        self.barrer()
        caso = self.caso(conv.partner_id)
        self.assertEqual((caso.motivo, caso.persona_id), (R.ESPERA, self.vendedora))

    def test_con_comprobante_por_validar_no_se_le_insiste(self):
        conv = self.chat()
        self.env['dcasa.pago.validacion'].create({'conversacion_id': conv.id, 'partner_id': conv.partner_id.id})
        self.barrer()
        self.assertFalse(self.caso(conv.partner_id))

    def test_apagada_no_entra_nadie(self):
        self.ajustes.za_activa = False
        partner = self.cliente()
        self.cotizacion(partner)
        self.barrer()
        self.assertFalse(self.caso(partner))

    # ------------------------------------------------------------------ quién sale

    def test_comprar_la_saca_y_solo_cuenta_si_le_escribieron(self):
        sola, trabajada = self.cliente(), self.cliente('Bea')
        una, dos = self.cotizacion(sola), self.cotizacion(trabajada)
        self.barrer()
        self.Caso.with_user(self.vendedora).ya_le_escribi(self.caso(trabajada).id)
        una.action_confirm()
        dos.action_confirm()
        self.assertEqual((self.caso(sola).estado, self.caso(sola).recuperada), (R.GANADO, False))
        self.assertEqual((self.caso(trabajada).estado, self.caso(trabajada).recuperada), (R.GANADO, True))
        resumen = self.Caso.with_user(self.vendedora).panel()['resumen']
        self.assertEqual((resumen['escritas'], resumen['recuperadas']), (1, 1))
        self.assertIn('30.00', resumen['monto'])

    def test_un_error_de_la_zona_no_tumba_la_venta_ni_el_mensaje(self):
        conv = self.chat()
        orden = self.cotizacion(conv.partner_id)
        self.barrer()
        with patch.object(type(self.Caso), '_vivo_de', side_effect=ValueError('falla de prueba')), \
                self.assertLogs('odoo.addons.dcasa_zona_ataque.models.ganchos', 'ERROR'):
            orden.action_confirm()
            _conv, mensaje, creado = self.registrar('hola', ts=fields.Datetime.now().replace(microsecond=0))
        self.assertEqual(orden.state, 'sale')
        self.assertTrue(mensaje and creado)

    def test_cotizacion_cancelada_sale_sola(self):
        partner = self.cliente()
        orden = self.cotizacion(partner)
        self.barrer()
        orden._action_cancel()
        self.barrer()
        self.assertEqual(self.caso(partner).estado, R.CERRADO)

    def test_perdida_no_vuelve_sin_algo_nuevo_y_se_deshace(self):
        conv = self.chat()
        lead = conv.oportunidad_id
        self.barrer()
        caso = self.caso(conv.partner_id)
        Caso = self.Caso.with_user(self.vendedora)
        with self.assertRaises(UserError):
            Caso.no_va_a_comprar(caso.id, 'inventado')
        Caso.no_va_a_comprar(caso.id, 'muy_caro', 'Volverá en febrero')
        self.assertEqual((caso.estado, caso.perdida, lead.active), (R.PERDIDO, 'muy_caro', False))
        self.barrer()
        self.assertEqual(self.caso(conv.partner_id), caso)
        Caso.deshacer(caso.id)
        self.assertEqual((caso.estado, caso.perdida, lead.active), (R.ABIERTO, False, True))

    # ------------------------------------------------------------------ los mensajes

    def test_los_mensajes_mueven_el_caso(self):
        conv = self.chat()
        self.barrer()
        caso = self.caso(conv.partner_id)
        ahora = fields.Datetime.now().replace(microsecond=0) + timedelta(minutes=1)
        self.registrar('Hola, ¿todavía le interesa?', autor='vendedora', ts=ahora)
        self.assertEqual(caso.contactos, 1)
        self.assertEqual(self.fila(caso)['grupo'], R.YA_ESCRITAS)
        self.Caso.with_user(self.gerente).volver_a_escribir(
            caso.id, fields.Date.to_string(fields.Date.today() + timedelta(days=5)))
        self.assertEqual(caso.estado, R.VOLVER)
        self.registrar('Sí, lo quiero', ts=ahora + timedelta(minutes=5))
        self.assertEqual((caso.estado, caso.volver_el), (R.ABIERTO, False))
        fila = self.fila(caso)
        self.assertEqual((fila['grupo'], fila['contesto']), (R.HOY_SIN_FALTA, True))

    def fila(self, caso, usuario=None):
        datos = self.Caso.with_user(usuario or self.gerente).panel()
        return next((f for f in datos['casos'] + datos['programados'] if f['id'] == caso.id), None)

    # ------------------------------------------------------------------ quién puede qué

    def test_cada_vendedora_ve_lo_suyo_y_lo_de_nadie(self):
        partner = self.cliente()
        self.cotizacion(partner)
        self.barrer()
        caso = self.caso(partner)
        self.assertTrue(self.fila(caso, self.vendedora) and self.fila(caso, self.otra))
        self.Caso.with_user(self.vendedora).tomar(caso.id)
        self.assertFalse(self.fila(caso, self.otra))
        self.assertTrue(self.fila(caso, self.gerente))
        with self.assertRaises(UserError):
            self.Caso.with_user(self.otra).soltar(caso.id)
        self.assertFalse(self.Caso.with_user(self.otra).search([('id', '=', caso.id)]))
        self.Caso.with_user(self.gerente).soltar(caso.id)
        self.assertFalse(caso.persona_id)

    def test_solo_ventas_y_nadie_escribe_directo(self):
        partner = self.cliente()
        self.cotizacion(partner)
        self.barrer()
        caso = self.caso(partner)
        for metodo, args in (('panel', []), ('revisar', []), ('tomar', [caso.id]), ('abrir_chat', [caso.id])):
            with self.assertRaises(AccessError):
                getattr(self.Caso.with_user(self.interno), metodo)(*args)
        with self.assertRaises(AccessError):
            caso.with_user(self.gerente).write({'recuperada': True})
        with self.assertRaises(UserError):
            caso.evento_ids[:1].write({'texto': 'otra cosa'})

    def test_abrir_el_chat_no_manda_nada(self):
        worker = self.configurar_worker()
        conv = self.chat()
        self.barrer()
        caso = self.caso(conv.partner_id)
        antes = len(conv.mensaje_ids)
        accion = self.Caso.with_user(self.gerente).abrir_chat(caso.id)
        self.assertEqual(accion['params'], {'conversacion_id': conv.id})
        self.assertIn('¿Todavía le interesa?', self.fila(caso)['mensaje'])
        self.assertEqual(len(conv.mensaje_ids), antes)
        worker.assert_not_called()

    def test_sin_chat_da_el_whatsapp_de_la_ficha(self):
        partner = self.cliente(phone='6123-4567')
        self.cotizacion(partner)
        self.barrer()
        fila = self.fila(self.caso(partner))
        self.assertEqual((fila['conversacion_id'], fila['celular']), (False, '50761234567'))

    def test_ajustes_con_limites(self):
        with self.assertRaises(ValidationError):
            self.ajustes.za_horas = 0

    # ------------------------------------------------------------------ Brian y el MCP

    def test_brian(self):
        partner = self.cliente()
        self.cotizacion(partner)
        self.barrer()
        caso = self.caso(partner)
        Brian = self.env['brian.herramientas'].with_user(self.vendedora)
        cola = Brian._h_cola_de_ataque()
        self.assertIn(caso.id, [fila['caso'] for fila in cola['casos']])
        with self.assertRaises(BrianError):
            Brian._h_anotar_en_zona_de_ataque(caso.id, 'volver', dia='ayer')
        dia = fields.Date.to_string(fields.Date.today() + timedelta(days=4))
        hecho = Brian._h_anotar_en_zona_de_ataque(caso.id, 'volver', dia=dia, nota='Cobra la quincena')
        self.assertEqual(hecho['estado'], 'Volver a escribir')
        programadas = Brian._h_cola_de_ataque(grupo='programadas')
        self.assertIn('Cobra la quincena', programadas['casos'][0]['nota'])

    def test_la_hoja_de_estilos_compila(self):
        """Un error de SCSS deja TODO el panel sin estilos («A css error occured»)."""
        paquete = self.env['ir.qweb']._get_asset_bundle('web.assets_web', css=True, js=False)
        paquete.css()
        self.assertFalse(paquete.css_errors, paquete.css_errors)
