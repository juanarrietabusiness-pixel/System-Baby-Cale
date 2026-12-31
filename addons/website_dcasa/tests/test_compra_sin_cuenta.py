"""Comprar sin cuenta con el celular (o el correo) de un cliente que ya existe (idea de D'CASA, 2026-12-19).

Antes el checkout decía «Ese celular ya está registrado…» y la persona no podía comprar. Ahora la compra sigue, lo
escrito queda en un contacto de compra sin cuenta dentro de la ficha y el visitante no ve nada de esa ficha
(dcasa_contactos, compra_sin_cuenta.py; test_privacidad_checkout.py)."""
import os
import re
from unittest.mock import patch

from odoo import Command
from odoo.addons.dcasa_socios.tests.common import premio_de_prueba
from odoo.addons.website_dcasa.controllers.main import DcasaCheckout
from odoo.addons.website_sale.tests.common import MockRequest
from odoo.tests import HttpCase, new_test_user, tagged

CALLE = 'Calle Privada 55'
PLAYA = 'Casa de Playa 9'
CORREO = 'clienta.whatsapp@correo.com'
CEDULA = '8-888-8888'
PRIVADOS = (CALLE, PLAYA, CORREO, CEDULA, 'CLIENTA DE WHATSAPP', 'Su casa de playa', '6777-0404')
ESCRITO = {'name': 'Mariela Compra Web', 'email': 'mariela.web@correo.com', 'phone': '6777-0202',
           'street': 'Calle Escrita 12', 'street2': 'Casa verde, frente a la escuela', 'city': 'La Chorrera'}


@tagged('post_install', '-at_install')
class TestCompraSinCuenta(HttpCase):

    def setUp(self):
        super().setUp()
        self.website = self.env.ref('website.default_website')
        self.panama = self.env.ref('base.pa')
        self.producto = self.env['product.product'].create({
            'name': 'ZAPATERA DE PRUEBA', 'type': 'consu', 'list_price': 80.0, 'is_published': True,
            'sale_ok': True})
        # La ficha que Juan creó por WhatsApp: el mismo celular que la compradora va a escribir.
        self.ficha = self.env['res.partner'].create({
            'name': 'CLIENTA DE WHATSAPP', 'phone': '+507 6777-0202', 'email': CORREO, 'vat': CEDULA,
            'street': CALLE, 'city': 'Arraiján', 'country_id': self.panama.id})
        self.ficha._dcasa_asegurar_ficha()
        self.playa = self.env['res.partner'].create({
            'name': 'Su casa de playa', 'parent_id': self.ficha.id, 'type': 'delivery', 'street': PLAYA,
            'city': 'Coronado', 'country_id': self.panama.id, 'phone': '6777-0404'})
        self.antes = self.ficha.read(['name', 'phone', 'email', 'vat', 'street', 'city', 'dcasa_saldo'])[0]
        self.authenticate(None, None)

    def _csrf(self):
        return re.search(r'csrf_token: "([^"]+)"', self.url_open('/socios/terminos').text).group(1)

    def _carrito(self):
        self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': self.producto.product_tmpl_id.id, 'product_id': self.producto.id, 'quantity': 1})
        return self.env['sale.order'].search([('website_id', '=', self.website.id)], order='id desc', limit=1)

    def _escribir_direccion(self, **cambios):
        datos = dict(ESCRITO, **cambios)
        return self.url_open('/shop/address/submit', data={
            'csrf_token': self._csrf(), 'address_type': 'delivery', 'use_delivery_as_billing': 'true',
            'country_id': self.panama.id, **datos})

    def _comprar(self, **cambios):
        orden = self._carrito()
        respuesta = self._escribir_direccion(**cambios)
        orden.invalidate_recordset()
        return orden, respuesta

    # --- La compra sigue --------------------------------------------------------------------------------------------

    def test_con_el_celular_de_una_ficha_la_compra_sigue_hasta_el_checkout(self):
        orden, respuesta = self._comprar()
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertFalse(datos.get('invalid_fields'), datos)
        self.assertIn('/shop/checkout', datos.get('redirectUrl', ''))
        contacto = orden.partner_id
        self.assertTrue(contacto.dcasa_compra_sin_cuenta)
        self.assertEqual(contacto.parent_id, self.ficha, 'Un celular, una persona: cuelga de su ficha')
        self.assertEqual(contacto.commercial_partner_id, contacto, 'Su propia ficha comercial')
        self.assertEqual(orden.partner_invoice_id, contacto)
        self.assertEqual(orden.partner_shipping_id, contacto)
        pagina = self.url_open('/shop/checkout')
        self.assertEqual(pagina.status_code, 200)
        self.assertIn('¿Ya compraste con nosotros?', pagina.text)
        self.assertIn('Seguir con mi compra', pagina.text)
        self.assertIn('Calle Escrita 12', pagina.text)

    def test_la_factura_y_el_pedido_usan_lo_que_escribio(self):
        orden, _respuesta = self._comprar()
        contacto = orden.partner_id
        for campo in ('name', 'email', 'street', 'street2', 'city'):
            self.assertEqual(contacto[campo], ESCRITO[campo], campo)
        self.assertEqual(contacto.dcasa_telefono_llave, self.ficha.dcasa_telefono_llave)
        self.assertEqual(contacto.display_name, ESCRITO['name'], 'Sin «Ficha, …» delante del nombre')
        self.assertFalse(contacto.vat, 'La cédula de la ficha no se le copia')
        factura_valores = orden._prepare_invoice()
        self.assertEqual(factura_valores['partner_id'], contacto.id)
        self.assertNotEqual(orden.partner_invoice_id.commercial_partner_id, self.ficha)

    def test_la_ficha_no_cambia_y_no_se_le_cuelga_otra_cosa(self):
        self._comprar()
        self.ficha.invalidate_recordset()
        self.assertEqual(self.ficha.read(list(self.antes))[0], self.antes)
        self.assertEqual((self.ficha.child_ids - self.playa).mapped('dcasa_compra_sin_cuenta'), [True])
        # Cambiar después la cédula de la ficha no se la baja al contacto de la compra.
        self.ficha.write({'vat': '8-999-9999'})
        self.assertFalse((self.ficha.child_ids - self.playa).vat)

    def test_nada_de_la_ficha_sale_en_ninguna_pagina_del_visitante(self):
        orden, respuesta = self._comprar()
        textos = [respuesta.text]
        for ruta in ('/shop/checkout', '/shop/address', '/shop/address?address_type=delivery',
                     f'/shop/address?partner_id={orden.partner_id.id}', '/shop/cart', '/shop/payment',
                     f'/shop/address?partner_id={self.playa.id}', f'/shop/address?partner_id={self.ficha.id}'):
            textos.append(self.url_open(ruta).text)
        for texto in textos:
            for privado in PRIVADOS:
                self.assertNotIn(privado, texto)

    def test_no_puede_usar_ni_editar_lo_de_la_ficha(self):
        orden, _respuesta = self._comprar()
        for partner in (self.playa, self.ficha):
            with self.subTest(partner=partner.name):
                self.url_open('/shop/address/submit', data={
                    'csrf_token': self._csrf(), 'partner_id': partner.id, 'address_type': 'delivery',
                    'name': 'Cambiado', 'email': 'cambio@correo.com', 'phone': '6777-0909', 'street': 'Otra 2',
                    'city': 'Capira', 'country_id': self.panama.id})
                try:
                    self.make_jsonrpc_request('/shop/update_address', {
                        'partner_id': partner.id, 'address_type': 'delivery'})
                except Exception:  # noqa: BLE001 — rechazado (Forbidden): es lo esperado
                    pass
        (self.playa | self.ficha).invalidate_recordset()
        orden.invalidate_recordset()
        self.assertEqual(self.playa.street, PLAYA)
        self.assertEqual(self.ficha.street, CALLE)
        self.assertNotIn(orden.partner_shipping_id, self.playa | self.ficha)

    def test_el_visitante_nunca_ve_ni_usa_los_puntos_de_la_ficha(self):
        self.startPatcher(patch.dict(os.environ, {'DCASA_PIN_PEPPER': 'pimienta-de-prueba'}))
        self.ficha._dcasa_guardar_pin('482915')
        self.env['dcasa.movimiento']._asentar(self.ficha, 'ajuste', 1500, 'test', motivo='Saldo de prueba')
        orden, _respuesta = self._comprar()
        publico = self.website.user_id
        self.assertFalse(orden.with_user(publico)._dcasa_socio_del_carrito())
        self.assertFalse(orden._dcasa_socio_del_carrito(), 'Su ficha comercial no es socia')
        self.url_open('/socios/carrito/usar', data={
            'csrf_token': self._csrf(), 'premio_id': premio_de_prueba(self.env, 10).id})
        orden.invalidate_recordset()
        self.assertFalse(orden.order_line.dcasa_canje_id, 'No se canjeó nada')
        self.assertNotIn('1,500', self.url_open('/shop/cart').text)
        self.assertEqual(self.ficha.dcasa_saldo, 1500)

    def test_queda_una_nota_para_el_equipo_que_el_cliente_no_ve(self):
        orden, _respuesta = self._comprar()
        notas = orden.message_ids.filtered(lambda m: 'Compra web sin cuenta' in (m.body or ''))
        self.assertTrue(notas)
        self.assertTrue(all(nota.subtype_id == self.env.ref('mail.mt_note') for nota in notas), 'Nota interna')
        self.assertTrue(self.ficha.message_ids.filtered(lambda m: 'Compra web sin cuenta' in (m.body or '')))

    # --- Celular y correo de personas distintas ---------------------------------------------------------------------

    def test_si_el_celular_es_de_una_y_el_correo_de_otra_gana_la_del_celular(self):
        otra = self.env['res.partner'].create({'name': 'DUEÑA DEL CORREO', 'phone': '6777-0606',
                                               'email': ESCRITO['email']})
        orden, respuesta = self._comprar()
        self.assertFalse(respuesta.json().get('invalid_fields'))
        self.assertEqual(orden.partner_id.parent_id, self.ficha)
        otra.invalidate_recordset()
        self.assertFalse(otra.child_ids, 'A la del correo no se le toca nada')
        self.assertEqual(otra.email, ESCRITO['email'])

    def test_solo_con_el_correo_de_una_ficha_tambien_sigue(self):
        orden, respuesta = self._comprar(phone='6777-0707', email=CORREO)
        self.assertFalse(respuesta.json().get('invalid_fields'))
        self.assertEqual(orden.partner_id.parent_id, self.ficha)
        self.assertTrue(orden.partner_id.dcasa_compra_sin_cuenta)

    def test_con_el_celular_de_quien_ya_tiene_cuenta_tambien_sigue(self):
        usuaria = new_test_user(self.env, login='ya_tiene_cuenta', groups='base.group_portal', name='CON CUENTA')
        usuaria.partner_id.write({'phone': '6777-0808'})
        orden, respuesta = self._comprar(phone='6777-0808')
        self.assertFalse(respuesta.json().get('invalid_fields'))
        self.assertEqual(orden.partner_id.parent_id, usuaria.partner_id)
        self.assertNotIn('CON CUENTA', self.url_open('/shop/checkout').text)

    def test_con_datos_de_nadie_es_una_ficha_nueva_como_siempre(self):
        orden, _respuesta = self._comprar(phone='6777-0909', email='nadie.mas@correo.com')
        self.assertFalse(orden.partner_id.parent_id)
        self.assertFalse(orden.partner_id.dcasa_compra_sin_cuenta)
        self.assertNotIn('¿Ya compraste con nosotros?', self.url_open('/shop/checkout').text)

    def test_el_celular_del_equipo_no_cuelga_la_compra_de_un_empleado(self):
        equipo = new_test_user(self.env, login='vendedora_x', groups='base.group_user', name='VENDEDORA X')
        equipo.partner_id.write({'phone': '6777-0505'})
        orden, _respuesta = self._comprar(phone='6777-0505', email='otra.mas@correo.com')
        self.assertNotEqual(orden.partner_id.parent_id, equipo.partner_id)

    # --- La clienta, con su cuenta ----------------------------------------------------------------------------------

    def test_con_su_cuenta_la_clienta_no_ve_ni_edita_la_compra_sin_cuenta(self):
        """Puede que no sea ella (un celular mal escrito): hasta que el equipo confirme, lo escrito no le sale."""
        orden, _respuesta = self._comprar()
        contacto = orden.partner_id
        usuaria = self.env['res.users'].create({
            'name': 'CLIENTA DE WHATSAPP', 'login': 'clienta_wa', 'password': 'clave-clienta-123',
            'partner_id': self.ficha.id, 'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        self.authenticate(usuaria.login, 'clave-clienta-123')
        self._carrito()
        pagina = self.url_open('/shop/checkout').text
        self.assertIn(PLAYA, pagina, 'Lo suyo sí')
        self.assertNotIn('Calle Escrita 12', pagina)
        self.assertNotIn('Calle Escrita 12', self.url_open('/my/addresses').text)
        self.assertFalse(contacto.with_user(usuaria).sudo()._can_be_edited_by_current_customer())
        self.assertNotIn('¿Ya compraste con nosotros?', pagina, 'La nota es solo para quien no entró')

    def test_el_visitante_llega_a_pagar_y_abre_su_pedido_y_su_factura_con_el_enlace(self):
        """Las reglas que tapan la compra de otra persona (dcasa_contactos, portal_compra_sin_cuenta.xml) valen también
        para el visitante, y su compra es justo de un contacto sin cuenta: no le pueden cerrar la suya."""
        proveedor = self.env['payment.provider'].sudo().search([('code', '=', 'custom')], limit=1)
        if proveedor:
            proveedor.write({'state': 'enabled', 'is_published': True})
        orden, _respuesta = self._comprar()
        self.assertTrue(orden.partner_id.dcasa_compra_sin_cuenta)
        for ruta in ('/shop/cart', '/shop/checkout', '/shop/payment'):
            pagina = self.url_open(ruta)
            self.assertEqual(pagina.status_code, 200, ruta)
        self.assertIn('zapatera de prueba', self.url_open('/shop/cart').text.lower())
        orden.action_confirm()
        factura = orden._create_invoices()
        factura.action_post()
        self.authenticate(None, None)                       # otro teléfono: solo tiene el enlace
        for documento in (orden, factura):
            enlace = documento.get_portal_url()
            pagina = self.url_open(enlace)
            self.assertEqual(pagina.status_code, 200)
            self.assertIn(documento.name, pagina.text, documento._name)
            reporte = self.url_open(f'{enlace}&report_type=html').text.lower()
            self.assertIn('zapatera de prueba', reporte, documento._name)
            self.assertNotIn(documento.name, self.url_open(enlace.split('?')[0]).text, 'Sin el enlace, nada')

    def test_con_su_cuenta_no_puede_poner_en_su_carrito_la_compra_sin_cuenta(self):
        """``/shop/update_address`` busca con sudo: las reglas del portal no la tapan. Con el número del contacto, la
        cuenta de la ficha leía el nombre y la dirección de la otra persona en /shop/payment."""
        orden, _respuesta = self._comprar()
        ajeno = orden.partner_id
        colgado = self.env['res.partner'].create({
            'name': 'Otra casa de ella', 'parent_id': ajeno.id, 'type': 'delivery', 'street': 'Calle Colgada 3',
            'city': 'Capira', 'country_id': self.panama.id})
        self.env['res.users'].create({
            'name': 'CLIENTA DE WHATSAPP', 'login': 'clienta_wa', 'password': 'clave-clienta-123',
            'partner_id': self.ficha.id, 'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        self.authenticate('clienta_wa', 'clave-clienta-123')
        carrito = self._carrito()
        self.assertEqual(carrito.partner_id, self.ficha)
        for contacto in ajeno | colgado:
            for tipo in ('delivery', 'billing'):
                with self.subTest(contacto=contacto.name, tipo=tipo):
                    with self.assertRaises(Exception):  # noqa: B017 — la ruta contesta Forbidden dentro del JSON
                        self.make_jsonrpc_request('/shop/update_address', {
                            'partner_id': contacto.id, 'address_type': tipo})
                    carrito.invalidate_recordset()
                    self.assertNotIn(contacto, carrito.partner_shipping_id | carrito.partner_invoice_id)
        textos = self.url_open('/shop/checkout').text + self.url_open('/shop/payment').text
        for dato in ('Calle Escrita 12', 'Calle Colgada 3', ESCRITO['name']):
            self.assertNotIn(dato, textos)
        # Lo suyo sigue funcionando.
        self.make_jsonrpc_request('/shop/update_address', {'partner_id': self.playa.id, 'address_type': 'delivery'})
        carrito.invalidate_recordset()
        self.assertEqual(carrito.partner_shipping_id, self.playa)

    def test_el_pago_expres_no_reusa_la_direccion_de_otra_compra(self):
        orden, _respuesta = self._comprar()
        ajeno = orden.partner_id
        controlador = DcasaCheckout()
        with MockRequest(self.env, website=self.website):
            for contacto, esperado in ((ajeno, False), (self.playa, self.playa.id)):
                escrita = {'name': contacto.name, 'street': contacto.street, 'city': contacto.city}
                self.assertEqual(controlador._find_child_partner(self.ficha.id, escrita), esperado, contacto.name)
            # En su propia compra sí se reusa.
            escrita = {'name': ajeno.name, 'street': ajeno.street, 'city': ajeno.city}
            self.assertEqual(controlador._find_child_partner(ajeno.id, escrita), ajeno.id)
