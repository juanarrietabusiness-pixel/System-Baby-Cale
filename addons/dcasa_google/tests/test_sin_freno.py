"""Entrar con Google con el menor freno posible (pedido del dueño, 2026-12-19).

* El correo que Google verificó es el de UNA ficha sin cuenta → se liga directo, sin código.
* Mismo celular, otro correo: se liga con el código de siempre; entra con su Google y el correo de su ficha no cambia.
* El botón sale donde compra la gente: el checkout, la nota «¿Ya compraste con nosotros?» y /web/login.
* Nunca un usuario del equipo, nunca una ficha con otro usuario, nunca con dos personas con ese correo."""
import re

from odoo.tests import HttpCase, new_test_user, tagged

from .common import CELULAR, CORREO_FICHA, CORREO_GOOGLE, RUTA, SUB, GoogleHttp

LUIS = 'luis.whatsapp@example.com'


@tagged('post_install', '-at_install')
class TestGoogleSinFreno(GoogleHttp, HttpCase):

    def setUp(self):
        super().setUp()
        self.preparar()
        self.authenticate(None, None)

    def sesion_abierta(self):
        return 'Entra a tu cuenta' not in self.url_open('/mi-cuenta').text

    def entrar_con(self, correo, sub=SUB):
        parametros = self.parametros(self.a_google())
        return self.vuelta(parametros, sub=sub, correo=correo)

    # --- Ligar por el correo verificado ------------------------------------------------------------------------------

    def test_el_correo_verificado_de_una_ficha_sin_cuenta_la_liga_sin_codigo(self):
        luis = self.nueva_ficha('LUIS DE WHATSAPP', '6100-4001', LUIS)
        self.assertFalse(luis._dcasa_correo_esta_verificado())
        respuesta = self.entrar_con(LUIS)
        self.assertEqual(respuesta.status_code, 303, respuesta.text[:300])
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        pagina = self.url_open('/mi-cuenta').text
        self.assertIn('Entraste con Google', pagina)
        self.assertNotIn('Entra a tu cuenta', pagina, 'Sesión abierta')
        usuario = self.env['res.users'].search([('oauth_uid', '=', SUB)])
        self.assertEqual(usuario.partner_id, luis)
        self.assertTrue(usuario.share and usuario._dcasa_google_apto(), 'Del portal')
        self.assertEqual(usuario.group_ids, self.env.ref('base.group_portal'))
        self.assertTrue(luis._dcasa_correo_esta_verificado(), 'Google lo verificó')
        vinculo = self.env['dcasa.google.vinculo'].search([('partner_id', '=', luis.id)])
        self.assertEqual(vinculo.mapped('canal'), ['google'])
        self.assertFalse(self.env['dcasa.google.codigo'].search([('partner_id', '=', luis.id)]), 'Sin código')

    def test_vuelve_al_checkout_si_entro_desde_el_checkout(self):
        self.nueva_ficha('LUIS DE WHATSAPP', '6100-4001', LUIS)
        parametros = self.parametros(self.a_google(redirect='/shop/checkout'))
        respuesta = self.vuelta(parametros, correo=LUIS)
        self.assertEqual(self.ruta(respuesta), '/shop/checkout')

    def test_no_se_liga_por_correo_una_ficha_que_ya_tiene_usuario(self):
        luis = self.nueva_ficha('LUIS CON CUENTA', '6100-4002', LUIS)
        self.usuario_de(luis, 'luis.de.la.tienda')
        respuesta = self.entrar_con(LUIS)
        self.assertTrue(respuesta.headers['Location'].endswith('/vincular'))
        self.assertFalse(self.env['res.users'].search([('oauth_uid', '=', SUB)]))

    def test_nunca_se_liga_un_usuario_del_equipo_aunque_tenga_ese_correo(self):
        equipo = new_test_user(self.env, login='equipo.google', groups='base.group_user', name='Del Equipo',
                               email=LUIS)
        respuesta = self.entrar_con(LUIS)
        self.assertTrue(respuesta.headers['Location'].endswith('/vincular'))
        self.assertFalse(equipo.oauth_uid)
        self.assertFalse(self.env['res.users'].search([('oauth_uid', '=', SUB)]))

    def test_con_dos_personas_con_ese_correo_no_se_adivina(self):
        luis = self.nueva_ficha('LUIS FICHA', '6100-4003', LUIS)
        cuenta = new_test_user(self.env, login='otro.luis', groups='base.group_portal', name='Otro Luis')
        cuenta.partner_id.write({'email': LUIS})
        respuesta = self.entrar_con(LUIS)
        self.assertTrue(respuesta.headers['Location'].endswith('/vincular'))
        self.assertFalse(self.google._usuarios_de(luis))

    def test_una_ficha_de_empresa_o_archivada_no_se_liga_por_correo(self):
        empresa = self.env['res.partner'].create({'name': 'EMPRESA LUIS', 'is_company': True, 'email': LUIS,
                                                  'phone': '6100-4004'})
        self.assertFalse(self.google._ficha_del_correo_verificado(self.identidad(correo=LUIS)))
        empresa.write({'is_company': False, 'active': False})
        self.assertFalse(self.google._ficha_del_correo_verificado(self.identidad(correo=LUIS)))

    def test_el_contacto_de_una_compra_sin_cuenta_no_cuenta_como_persona(self):
        """Quien compró sin cuenta escribió ese correo: no prueba nada de la ficha de la que cuelga."""
        Partner = self.env['res.partner']
        Partner.sudo().create(dict(Partner._dcasa_valores_compra_sin_cuenta(self.ana), name='Comprador Web',
                                   phone=CELULAR, email=LUIS))
        self.assertFalse(self.google._ficha_del_correo_verificado(self.identidad(correo=LUIS)))
        self.assertEqual(self.google._ficha_del_celular(CELULAR), self.ana, 'El celular sigue siendo de Ana')
        # «Soy nuevo» con ese correo crea su cuenta (no es otra persona).
        self.llegar_a_vincular(sub='sub-web', correo=LUIS)
        respuesta = self.post(f'{RUTA}/crear')
        self.assertEqual(respuesta.status_code, 303)
        self.assertTrue(self.env['res.users'].search([('oauth_uid', '=', 'sub-web')]))

    # --- Mismo celular, otro correo ----------------------------------------------------------------------------------

    def test_mismo_celular_otro_correo_liga_con_codigo_y_no_toca_el_correo_de_la_ficha(self):
        self.llegar_a_vincular()
        pagina = self.url_open(f'{RUTA}/vincular').text
        self.assertIn('el correo de tu ficha no cambia', pagina)
        self.post(f'{RUTA}/codigo', celular=CELULAR)
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        respuesta = self.post(f'{RUTA}/confirmar', codigo=codigo)
        self.assertEqual(respuesta.status_code, 303)
        usuario = self.env['res.users'].search([('oauth_uid', '=', SUB)])
        self.assertEqual(usuario.partner_id, self.ana)
        self.assertEqual(usuario.login, CORREO_GOOGLE, 'Entra con su Google')
        self.ana.invalidate_recordset()
        self.assertEqual(self.ana.email, CORREO_FICHA, 'El correo de la ficha no cambia')
        self.assertIn('el correo de tu ficha no cambia', self.url_open('/mi-cuenta').text)

    def test_soy_nuevo_y_despues_el_celular_de_otra_ficha_pide_el_codigo_de_esa_ficha(self):
        self.llegar_a_vincular(sub='sub-nuevo-2', correo='nuevo.dos@example.com')
        self.post(f'{RUTA}/crear')
        respuesta = self.post(f'{RUTA}/celular', celular=CELULAR, allow_redirects=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('El código de 6 números', respuesta.text, 'Sigue con el código, sin errores crudos')
        self.assertNotIn('ANA GOOGLE', respuesta.text)
        self.assertTrue(self.correos_a(self.ana, 'código'), 'El código va al correo de la ficha del celular')

    # --- Crear mi cuenta primero; unir después ----------------------------------------------------------------------

    def test_la_vuelta_pone_crear_mi_cuenta_primero_y_ya_compraste_plegado(self):
        self.llegar_a_vincular(sub='sub-orden', correo='orden@example.com')
        pagina = ' '.join(self.url_open(f'{RUTA}/vincular').text.split())
        crear = pagina.index('Crear mi cuenta</button>')
        self.assertLess(crear, pagina.index('¿Ya compraste antes? Une tus compras'))
        boton = 'class="btn btn-primary btn-lg w-100 o_dcasa_mc_btn o_dcasa_mc_btn_google">Crear mi cuenta'
        self.assertIn(boton, pagina)
        self.assertRegex(pagina, r'<details class="[^"]*o_dcasa_mc_ya_compre[^"]*">')
        self.assertIn('Al continuar aceptas la', pagina)
        self.assertNotIn('type="checkbox"', pagina)

    def _crear_cuenta_nueva(self, sub='sub-unir', correo='unir.despues@example.com'):
        self.llegar_a_vincular(sub=sub, correo=correo)
        self.post(f'{RUTA}/crear')
        return self.env['res.users'].search([('oauth_uid', '=', sub)])

    def test_quien_creo_su_cuenta_une_despues_sus_compras_desde_mis_datos(self):
        nuevo = self._crear_cuenta_nueva()
        ficha_nueva = nuevo.partner_id
        datos = self.url_open('/mi-cuenta/datos').text
        self.assertIn('¿Ya compraste antes? Une tus compras', datos)
        self.assertIn('action="/mi-cuenta/google/unir"', datos)
        pagina = self.post(f'{RUTA}/unir', celular=CELULAR, allow_redirects=True)
        self.assertIn('El código de 6 números', pagina.text)
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        respuesta = self.post(f'{RUTA}/confirmar', codigo=codigo)
        self.assertEqual(respuesta.status_code, 303, respuesta.text[:300])
        usuario = self.env['res.users'].search([('oauth_uid', '=', 'sub-unir')])
        self.assertEqual(usuario.partner_id, self.ana, 'Su Google entra ahora a su ficha de siempre')
        self.assertEqual(usuario.login, 'unir.despues@example.com')
        self.assertTrue(usuario.share and usuario._dcasa_google_apto())
        nuevo.invalidate_recordset()
        self.assertFalse(nuevo.active, 'La cuenta nueva y vacía queda archivada')
        self.assertFalse(nuevo.oauth_uid)
        self.ana.invalidate_recordset()
        self.assertEqual(self.ana.email, CORREO_FICHA, 'El correo de la ficha no cambia')
        self.assertTrue(ficha_nueva.message_ids.filtered(lambda m: 'unió esta cuenta' in (m.body or '')))
        self.assertIn('Hola, Ana', self.url_open('/mi-cuenta').text)

    def test_unir_no_se_ofrece_ni_funciona_si_la_cuenta_nueva_ya_tiene_compras(self):
        nuevo = self._crear_cuenta_nueva(sub='sub-con-compra', correo='con.compra@example.com')
        producto = self.env['product.product'].create({'name': 'SILLA UNIR', 'type': 'consu', 'list_price': 10.0})
        self.env['sale.order'].create({'partner_id': nuevo.partner_id.id,
                                       'order_line': [(0, 0, {'product_id': producto.id})]})
        self.assertNotIn('action="/mi-cuenta/google/unir"', self.url_open('/mi-cuenta/datos').text)
        respuesta = self.post(f'{RUTA}/unir', celular=CELULAR)
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta/datos')
        self.assertFalse(self.correos_a(self.ana, 'código'), 'No sale ningún código')
        self.assertEqual(self.env['res.users'].search([('oauth_uid', '=', 'sub-con-compra')]), nuevo)

    def test_unir_pide_sesion_y_un_codigo_que_sirva(self):
        respuesta = self.post(f'{RUTA}/unir', celular=CELULAR)
        self.assertIn('/web/login', respuesta.headers.get('Location', ''))
        nuevo = self._crear_cuenta_nueva(sub='sub-mal', correo='mal.codigo@example.com')
        self.post(f'{RUTA}/unir', celular=CELULAR)
        self.post(f'{RUTA}/confirmar', codigo='000000', allow_redirects=True)
        self.assertEqual(self.env['res.users'].search([('oauth_uid', '=', 'sub-mal')]), nuevo, 'Nada se movió')
        self.assertFalse(self.google._usuarios_de(self.ana))

    # --- El botón donde compra la gente ------------------------------------------------------------------------------

    def _carrito(self):
        producto = self.env['product.product'].create({'name': 'MESA GOOGLE', 'type': 'consu', 'list_price': 50.0,
                                                       'is_published': True, 'sale_ok': True})
        self.make_jsonrpc_request('/shop/cart/add', {
            'product_template_id': producto.product_tmpl_id.id, 'product_id': producto.id, 'quantity': 1})

    def _botones(self, html):
        return re.findall(r'action="/mi-cuenta/google/entrar"', html)

    def test_el_boton_sale_en_el_checkout_y_en_web_login_solo_si_esta_encendido(self):
        self._carrito()
        self.assertTrue(self._botones(self.url_open('/shop/address').text), 'En «¿Ya tienes cuenta?»')
        login = self.url_open('/web/login?redirect=/shop/checkout').text
        self.assertTrue(self._botones(login))
        self.assertIn('value="/shop/checkout"', login)
        self.proveedor.write({'enabled': False})
        self.assertFalse(self._botones(self.url_open('/shop/address').text))
        self.assertFalse(self._botones(self.url_open('/web/login').text))

    def test_la_nota_del_checkout_ofrece_google_y_seguir_sin_decir_de_quien_es(self):
        self._carrito()
        self.url_open('/shop/address/submit', data={
            'csrf_token': self.csrf(), 'address_type': 'delivery', 'use_delivery_as_billing': 'true',
            'name': 'Compradora Web', 'email': 'compradora@example.com', 'phone': CELULAR,
            'street': 'Calle Web 3', 'city': 'Panamá', 'country_id': self.env.ref('base.pa').id})
        pagina = self.url_open('/shop/checkout').text
        nota = ' '.join(re.search(r'id="o_dcasa_ya_compraste".*?</div>\s*</div>', pagina, re.S).group(0).split())
        self.assertIn('Entra con Google para ver tus compras', nota)
        self.assertIn('Seguir con mi compra', nota)
        self.assertTrue(self._botones(nota))
        self.assertNotIn('Entrar a mi cuenta', nota, 'Con Google encendido, un solo botón para entrar')
        for privado in ('ANA GOOGLE', CORREO_FICHA):
            self.assertNotIn(privado, pagina)
        self.proveedor.write({'enabled': False})
        nota = self.url_open('/shop/checkout').text
        self.assertIn('Entrar a mi cuenta', nota)
        self.assertFalse(self._botones(nota.split('id="o_dcasa_ya_compraste"')[1][:2000]))

    def test_entrar_con_google_desde_el_checkout_lleva_a_la_cuenta_y_vuelve(self):
        luis = self.nueva_ficha('LUIS DE WHATSAPP', '6100-4001', LUIS)
        self._carrito()
        parametros = self.parametros(self.a_google(redirect='/shop/checkout'))
        respuesta = self.vuelta(parametros, correo=LUIS)
        self.assertEqual(self.ruta(respuesta), '/shop/checkout')
        orden = self.env['sale.order'].search([('website_id', '!=', False)], order='id desc', limit=1)
        self.url_open('/shop/cart')   # el primer pedido con sesión pasa el carrito a su ficha
        orden.invalidate_recordset()
        self.assertEqual(orden.partner_id, luis)
        self.assertTrue(self.env['res.users'].search([('oauth_uid', '=', SUB), ('partner_id', '=', luis.id)]))

    # --- Mi cuenta de la ficha ---------------------------------------------------------------------------------------

    def test_mi_cuenta_de_la_ficha_no_ensena_la_compra_sin_cuenta_hasta_que_el_equipo_confirma(self):
        """Un celular mal escrito le enseñaría a Ana la compra de otra persona: sale solo con «Es la misma persona»."""
        Partner = self.env['res.partner']
        contacto = Partner.sudo().create(dict(Partner._dcasa_valores_compra_sin_cuenta(self.ana),
                                              name='Comprador Web', phone=CELULAR, email=LUIS))
        producto = self.env['product.product'].create({'name': 'SILLA MC', 'type': 'consu', 'list_price': 10.0})
        orden = self.env['sale.order'].create({'partner_id': contacto.id,
                                               'order_line': [(0, 0, {'product_id': producto.id})]})
        propia = self.env['sale.order'].create({'partner_id': self.ana.id,
                                                'order_line': [(0, 0, {'product_id': producto.id})]})
        dominio = self.env['dcasa.mi.cuenta']._mc_dominio(self.ana)
        self.assertEqual(self.env['sale.order'].search(dominio + [('id', 'in', (orden | propia).ids)]), propia)
        vendedora = new_test_user(self.env, login='vendedora_mc', groups='sales_team.group_sale_salesman',
                                  name='Vendedora MC')
        contacto.with_user(vendedora).action_dcasa_es_la_misma_persona()
        self.assertEqual(self.env['sale.order'].search(dominio + [('id', 'in', (orden | propia).ids)]),
                         orden | propia)

    # --- «Entra a tu cuenta» con Google primero ----------------------------------------------------------------------

    def test_con_google_encendido_mi_cuenta_pone_google_primero_y_lo_demas_debajo(self):
        """El boceto del dueño (19 dic): una tarjeta, «Ingresa con Google» grande, una raya «o» y, plegado, lo demás."""
        pagina = ' '.join(self.url_open('/mi-cuenta').text.split())
        self.assertIn('o_dcasa_mc_entrar_google', pagina)
        self.assertNotIn('¿Otra forma?', pagina)
        self.assertIn('Ingresa a tu cuenta', pagina)
        self.assertIn('Accede de forma rápida y segura', pagina)
        google = pagina.index('/mi-cuenta/google/entrar')
        self.assertIn('Ingresa con Google', pagina[google:google + 3000])
        self.assertIn('fill="#4285F4"', pagina[google:google + 3000], 'La G oficial de Google, en SVG')
        for despues in ('También puedes entrar con tu celular y tu PIN', 'name="pin"', 'Entra con tu correo',
                        '¿Primera vez? Hazte socio', '¿Olvidaste tu PIN?'):
            self.assertLess(google, pagina.index(despues), despues)
        # Plegado y accesible: el botón dice si está abierto y a qué panel abre.
        boton = re.search(r'<button[^>]*data-bs-target="#mc_otras_formas"[^>]*>', pagina).group(0)
        self.assertIn('aria-expanded="false"', boton)
        self.assertIn('aria-controls="mc_otras_formas"', boton)
        self.assertRegex(pagina, r'id="mc_otras_formas" class="collapse o_dcasa_mc_login_panel"')
        # Nada inventado del boceto.
        for inventado in ('100% segura', 'Envíos a todo Panamá', 'Rápido y confiable', 'muebleria'):
            self.assertNotIn(inventado, pagina)

    def test_con_google_apagado_mi_cuenta_queda_como_siempre(self):
        self.proveedor.write({'enabled': False})
        pagina = self.url_open('/mi-cuenta').text
        self.assertNotIn('o_dcasa_mc_entrar_google', pagina)
        self.assertIn('¿Otra forma?', pagina)
        self.assertIn('Con tu celular y tu PIN', pagina)
        self.assertNotIn('/mi-cuenta/google/entrar', pagina)

    def test_el_pin_sigue_entrando_con_la_pantalla_nueva(self):
        self.ana._dcasa_guardar_pin('482915')
        respuesta = self.post('/socios/entrar', celular=CELULAR, pin='482915', origen='mi-cuenta')
        self.assertIn(respuesta.status_code, (302, 303))
        self.assertTrue(self.sesion_abierta())

    def test_en_el_checkout_google_va_arriba_y_fuera_del_formulario_de_la_direccion(self):
        self._carrito()
        pagina = self.url_open('/shop/address').text
        google = pagina.index('/mi-cuenta/google/entrar')
        formulario = pagina.index('name="address_form"')
        self.assertLess(google, formulario, 'Antes del formulario de la dirección')
        self.assertNotIn('<form', pagina[pagina.index('<form', google) + 5:formulario], 'Sin formularios anidados')
        self.assertIn('class="o_dcasa_gbtn"', pagina)
        self.assertIn('fill="#4285F4"', pagina, 'La G oficial')
        caja = re.search(r'class="o_address_signin.*?</div>', pagina, re.S).group(0)
        self.assertNotIn('/mi-cuenta/google/entrar', caja)
        self.assertRegex(caja, r'class="btn btn-link[^"]*"[^>]*>Entra a tu cuenta')
        self.proveedor.write({'enabled': False})
        pagina = self.url_open('/shop/address').text
        self.assertNotIn('/mi-cuenta/google/entrar', pagina)
        caja = re.search(r'class="o_address_signin.*?</div>', pagina, re.S).group(0)
        self.assertRegex(caja, r'class="btn btn-primary ms-2"[^>]*>Entra a tu cuenta')
