"""Lo que halló la revisión del 2026-12-30 (docs/MI_CUENTA_GOOGLE.md): nadie se queda con la cuenta de otra persona por
un correo o un celular que nadie comprobó, nadie se queda afuera al quitar su Google, y con Google apagado no se ve
nada."""
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import HttpCase, new_test_user, tagged

from .common import OTRO_SUB, RUTA, SUB, GoogleHttp

VICTIMA = 'duena.del.correo@example.com'
CELULAR_AJENO = '6100-5101'
IP = '203.0.113.7'


@tagged('post_install', '-at_install')
class TestRevisionGoogle(GoogleHttp, HttpCase):

    def setUp(self):
        super().setUp()
        self.preparar()
        self.authenticate(None, None)

    def ocupada(self):
        """Alguien se registró en /socios/registro con SU celular y SU PIN, y el correo de otra persona."""
        respuesta = self.post('/socios/registro', nombre='Quien', apellido='Ocupa', celular=CELULAR_AJENO,
                              correo=VICTIMA, pin='482915', pin2='482915', acepta='on')
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta', respuesta.text[:300])
        self.url_open('/web/session/logout')
        ficha = self.env['res.partner'].search([('email_normalized', '=', VICTIMA)])
        self.assertTrue(ficha.dcasa_reclamada)
        return ficha

    # --- El correo que nadie comprobó --------------------------------------------------------------------------------

    def test_no_se_liga_sola_a_una_ficha_con_el_pin_de_otra_persona(self):
        ficha = self.ocupada()
        self.llegar_a_vincular(correo=VICTIMA)
        self.assertFalse(ficha.with_context(active_test=False).user_ids)
        self.assertFalse(ficha._dcasa_correo_esta_verificado())

    def registrada_con_su_pin(self, correo=VICTIMA, celular=CELULAR_AJENO):
        """Se registra con su celular y su PIN, y se queda con la sesión abierta (nadie comprobó su correo)."""
        self.post('/socios/registro', nombre='Socia', apellido='De Siempre', celular=celular, correo=correo,
                  pin='482915', pin2='482915', acepta='on')
        ficha = self.env['res.partner'].search([('email_normalized', '=', correo)])
        self.assertTrue(ficha.dcasa_reclamada)
        self.assertFalse(ficha._dcasa_correo_esta_verificado())
        return ficha

    def test_con_su_pin_puesto_liga_su_google_a_su_propia_ficha(self):
        """Entró con SU PIN y toca «Ligar mi Google»: probó las dos cosas. No se le manda a una cuenta vacía (lo halló
        D'CASA, tema 42 de Chatman)."""
        ficha = self.registrada_con_su_pin()
        respuesta = self.vuelta(self.parametros(self.a_google()), correo=VICTIMA)
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta', respuesta.text[:300])
        self.assertEqual(self.google._usuario_por_sub(SUB).partner_id, ficha)
        self.assertTrue(ficha._dcasa_correo_esta_verificado())

    def test_el_pin_de_otra_ficha_no_abre_la_que_tiene_ese_correo(self):
        ocupada = self.ocupada()
        suya = self.registrada_con_su_pin('la.suya@example.com', '6100-5104')
        self.llegar_a_vincular(correo=VICTIMA)
        self.assertFalse((ocupada | suya).with_context(active_test=False).user_ids)
        self.assertFalse(ocupada._dcasa_correo_esta_verificado())

    def test_el_equipo_siempre_ve_que_la_ficha_ya_tiene_pin(self):
        """Quien ocupó un celular ajeno puede comprobar SU propio correo: el aviso no depende de eso."""
        self.ana._dcasa_guardar_pin('482915')
        self.assertTrue(self.ana._dcasa_correo_esta_verificado())
        self.assertIn('ya tiene un PIN', self.ana.action_dcasa_google_codigo()['params']['message'])

    def test_la_cuenta_aparte_no_promete_un_correo_que_no_sale(self):
        self.ocupada()
        self.llegar_a_vincular(correo=VICTIMA)
        self.assertIn('Mandarme el código', self.url_open(f'{RUTA}/vincular').text, 'El camino normal no cambia')
        aviso = self.post(f'{RUTA}/crear').text
        self.assertNotIn('te mandamos un código', aviso)
        self.assertNotIn('Mandarme el código', aviso)
        self.assertIn('una vendedora te vincula', aviso)

    def test_con_el_correo_ya_comprobado_el_pin_no_estorba(self):
        self.ana._dcasa_guardar_pin('482915')
        self.assertEqual(self.google._ficha_del_correo_verificado(self.identidad(correo=self.ana.email)), self.ana)

    def test_el_codigo_no_va_por_correo_si_la_ficha_tiene_pin_y_nadie_comprobo_ese_correo(self):
        """Si ocuparon su celular Y su correo, el código a ese correo no prueba nada nuevo: va por WhatsApp."""
        ficha = self.ocupada()
        resultado = self.google._pedir_codigo(CELULAR_AJENO, self.identidad(correo=VICTIMA), IP)
        self.assertEqual((resultado['enviado'], resultado['motivo']), (False, 'sin_canal'))
        self.assertFalse(self.correos_a(ficha, 'código'))
        accion = ficha.action_dcasa_google_codigo()
        self.assertIn('ya tiene un PIN', accion['params']['message'], 'El equipo sabe que hay que preguntar')
        self.assertNotIn('ya tiene un PIN', self.ana.action_dcasa_google_codigo()['params']['message'])

    def test_la_duena_del_correo_crea_su_cuenta_aparte(self):
        ficha = self.ocupada()
        self.llegar_a_vincular(correo=VICTIMA)
        aviso = self.post(f'{RUTA}/crear')
        self.assertEqual(aviso.status_code, 200, 'Primero se le avisa: puede ser su propia ficha')
        self.assertIn('Crear una cuenta aparte', aviso.text)
        self.assertNotIn('Quien Ocupa', aviso.text)
        self.assertNotIn('5101', aviso.text)
        self.assertFalse(self.google._usuario_por_sub(SUB))
        respuesta = self.post(f'{RUTA}/crear', aparte='1')
        self.assertEqual(respuesta.status_code, 303, respuesta.text[:300])
        usuario = self.google._usuario_por_sub(SUB)
        self.assertNotEqual(usuario.partner_id, ficha)
        self.assertEqual((usuario.partner_id.email, usuario.login), (VICTIMA, VICTIMA))
        self.assertTrue(usuario.partner_id._dcasa_correo_esta_verificado())
        self.assertFalse(ficha.with_context(active_test=False).user_ids)
        self.assertTrue(ficha.dcasa_reclamada, 'La otra ficha no se toca')
        self.assertTrue(ficha.message_ids.filtered(lambda m: 'cuenta aparte' in (m.body or '')))

    def test_tambien_si_quien_ocupa_el_correo_tiene_usuario_de_la_tienda(self):
        """En «Mis datos» de la tienda cualquiera escribe cualquier correo: tampoco le cierra la puerta a su dueña."""
        ocupa = self.google._crear_cuenta(self.identidad(sub=OTRO_SUB, correo='ocupa@example.com'), IP, '')
        ocupa.partner_id.write({'email': VICTIMA})
        identidad = self.identidad(correo=VICTIMA)
        self.assertFalse(self.google._ficha_del_correo_verificado(identidad))
        with self.assertRaises(UserError):
            self.google._crear_cuenta(identidad, IP, '')
        usuario = self.google._crear_cuenta(identidad, IP, '', aparte=True)
        self.assertNotEqual(usuario, ocupa)

    def test_no_hay_cuenta_aparte_si_el_correo_es_de_verdad_de_alguien(self):
        """Correo comprobado, del equipo, o el usuario con el que esa persona entra: sigue por su ficha."""
        self.usuario_de(self.ana, 'ana.con.cuenta')
        new_test_user(self.env, login='equipo.g', groups='base.group_user', name='Del Equipo', email='eq@example.com')
        suya = self.nueva_ficha('CON SU USUARIO', '6100-5102', 'suya@example.com')
        self.usuario_de(suya, 'suya@example.com')
        for correo in (self.ana.email, 'eq@example.com', 'suya@example.com'):
            with self.subTest(correo=correo), self.assertRaises(UserError):
                self.google._crear_cuenta(self.identidad(correo=correo), IP, '', aparte=True)
        self.assertFalse(self.google._usuario_por_sub(SUB))

    # --- El celular que nadie comprobó -------------------------------------------------------------------------------

    def test_el_celular_ajeno_no_ensena_la_compra_de_la_otra_persona(self):
        usuario = self.google._crear_cuenta(self.identidad(), IP, '')
        self.assertEqual(self.google._celular_para_socio(usuario, CELULAR_AJENO, IP), 'ok')
        Partner = self.env['res.partner'].sudo()
        duena = Partner._dcasa_duena_del_dato(CELULAR_AJENO, 'invitada@example.com')
        self.assertEqual(duena, usuario.partner_id, 'La compra de invitada cuelga de quien ocupó el celular')
        invitada = Partner.create(dict(Partner._dcasa_valores_compra_sin_cuenta(duena), name='Invitada Real',
                                       phone=CELULAR_AJENO, email='invitada@example.com'))
        producto = self.env['product.product'].create({'name': 'COCHE AJENO', 'type': 'consu', 'list_price': 10.0})
        ajeno, suyo = (self.env['sale.order'].create({
            'partner_id': partner.id, 'order_line': [Command.create({'product_id': producto.id})]})
            for partner in (invitada, usuario.partner_id))
        (ajeno | suyo).action_confirm()
        usuario.write({'password': 'Clave-de-prueba-91'})
        self.authenticate(usuario.login, 'Clave-de-prueba-91')
        lista = self.url_open('/my/orders').text
        self.assertIn(suyo.name, lista)
        self.assertNotIn(ajeno.name, lista)
        self.assertEqual(self.url_open(f'/my/orders/{suyo.id}').url.count(f'/my/orders/{suyo.id}'), 1)
        self.assertNotIn(ajeno.name, self.url_open(f'/my/orders/{ajeno.id}').text)

    # --- Quitar el Google sin quedarse afuera ------------------------------------------------------------------------

    def test_no_se_quita_el_google_si_no_hay_otra_forma_de_entrar(self):
        self.llegar_a_vincular()
        self.post(f'{RUTA}/crear')
        usuario = self.google._usuario_por_sub(SUB)
        self.assertNotIn('Quitar mi Google', self.url_open('/mi-cuenta/datos').text)
        self.post(f'{RUTA}/quitar')
        usuario.invalidate_recordset()
        self.assertEqual(usuario.oauth_uid, SUB, 'Sigue pudiendo entrar')
        self.assertIn('elige tu PIN', self.url_open('/mi-cuenta/datos').text)
        # Con su PIN, ya puede.
        usuario.partner_id.write({'phone': '6100-5103', 'dcasa_celular': '61005103'})
        usuario.partner_id._dcasa_guardar_pin('482915')
        self.assertIn('Quitar mi Google', self.url_open('/mi-cuenta/datos').text)
        self.post(f'{RUTA}/quitar')
        usuario.invalidate_recordset()
        self.assertFalse(usuario.oauth_uid)

    def test_con_contrasena_se_puede_quitar_y_un_pin_que_no_abre_no_cuenta(self):
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', IP, '')
        self.ana._dcasa_guardar_pin('482915')
        self.ana.dcasa_socio_estado = 'suspendido'
        with self.assertRaises(UserError):
            self.google._quitar(self.ana, IP, '', solo_usuario=usuario)
        usuario.write({'password': 'Clave-de-prueba-91'})
        self.google._quitar(self.ana, IP, '', solo_usuario=usuario)
        self.assertFalse(usuario.oauth_uid)

    def test_gerencia_si_lo_quita_aunque_no_haya_otra_forma(self):
        """Perdió esa cuenta de Google o se la robaron: Gerencia lo quita y la persona vuelve a ligar con su código."""
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', IP, '')
        self.google._quitar(self.ana, IP, '', actor=self.env.user)
        self.assertFalse(usuario.oauth_uid)

    # --- Apagado, no se ve -------------------------------------------------------------------------------------------

    def test_con_google_apagado_no_sale_la_pestana_ni_el_parrafo_de_privacidad(self):
        vista = self.env['res.partner'].get_view(view_type='form')['arch']
        self.assertRegex(vista, r'<page[^>]*name="dcasa_google"[^>]*invisible="parent_id or not dcasa_google_listo"')
        self.assertTrue(self.ana.dcasa_google_listo)
        self.assertIn('id="privacidad-google"', self.url_open('/privacidad').text)
        for cambio in ({'enabled': False}, {'client_id': False}, {'dcasa_client_secret': False}):
            antes = {campo: self.proveedor[campo] for campo in cambio}
            with self.subTest(cambio=cambio):
                self.proveedor.write(cambio)
                self.ana.invalidate_recordset()
                self.assertFalse(self.ana.dcasa_google_listo)
                html = self.url_open('/privacidad').text
                self.assertNotIn('id="privacidad-google"', html)
                self.assertIn('id="privacidad-meta"', html, 'Lo demás sigue')
                self.proveedor.write(antes)
