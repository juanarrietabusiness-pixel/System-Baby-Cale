"""«Entrar con Google» como el navegador: de punta a punta y con los ataques. Google se reemplaza (nunca sale a
internet)."""
from unittest.mock import patch

from odoo import Command
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from ..models import reglas as R
from .common import (
    CELULAR,
    CLIENT_ID,
    CORREO_FICHA,
    CORREO_GOOGLE,
    INTERCAMBIAR,
    OTRO_SUB,
    PUEDE_MANDAR,
    RUTA,
    SUB,
    VALIDAR,
    GoogleHttp,
    id_token,
    reclamos,
)

LOG = 'odoo.addons.dcasa_google.controllers.main'


@tagged('post_install', '-at_install')
class TestFlujoGoogle(GoogleHttp, HttpCase):

    def setUp(self):
        super().setUp()
        self.preparar()
        self.authenticate(None, None)

    def sesion_abierta(self):
        """¿El navegador tiene una sesión de la tienda? Mira Mi cuenta: sin sesión sale «Entra a tu cuenta»."""
        pagina = self.url_open('/mi-cuenta').text
        return 'Entra a tu cuenta' not in pagina

    def pedir_codigo(self, celular=CELULAR):
        respuesta = self.post(f'{RUTA}/codigo', celular=celular, allow_redirects=True)
        return respuesta

    def ligar_ana(self):
        """El camino feliz hasta tener la sesión abierta; devuelve el usuario."""
        self.llegar_a_vincular()
        self.pedir_codigo()
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        respuesta = self.post(f'{RUTA}/confirmar', codigo=codigo)
        self.assertEqual(respuesta.status_code, 303, respuesta.text[:300])
        return self.env['res.users'].search([('oauth_uid', '=', SUB)])

    # --- El botón y las credenciales ---------------------------------------------------------------------------------

    def test_de_fabrica_el_proveedor_esta_apagado_y_sin_id_y_no_hay_boton(self):
        # Lo que dejó la instalación (esta prueba lo lleva a ese estado para mirarlo).
        self.proveedor.write({'enabled': False, 'client_id': False, 'dcasa_client_secret': False})
        self.assertFalse(self.env['auth.oauth.provider']._dcasa_google_listo())
        self.assertNotIn('/mi-cuenta/google/entrar', self.url_open('/mi-cuenta').text)
        # Los otros proveedores de Odoo también apagados.
        self.assertFalse(self.env.ref('auth_oauth.provider_openerp').enabled, 'Odoo.com viene encendido de fábrica')
        self.assertFalse(self.env.ref('auth_oauth.provider_facebook').enabled)
        for cambio in ({'enabled': True}, {'client_id': CLIENT_ID}, {'dcasa_client_secret': 'x'}):
            self.proveedor.write({'enabled': False, 'client_id': False, 'dcasa_client_secret': False})
            self.proveedor.write(cambio)
            self.assertFalse(self.env['auth.oauth.provider']._dcasa_google_listo(),
                f'Solo con las tres cosas: {cambio}')
            self.assertNotIn('/mi-cuenta/google/entrar', self.url_open('/mi-cuenta').text)

    def test_con_el_id_el_secreto_y_encendido_sale_el_boton(self):
        self.assertIn('Ingresa con Google', self.url_open('/mi-cuenta').text)
        self.assertIn('action="/mi-cuenta/google/entrar"', self.url_open('/mi-cuenta').text)

    def test_sin_credenciales_entrar_no_manda_a_google(self):
        self.proveedor.write({'enabled': False})
        respuesta = self.a_google()
        self.assertEqual(respuesta.status_code, 303)
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        self.assertNotIn('google.com', respuesta.headers['Location'])

    def test_los_ajustes_nunca_devuelven_el_secreto_y_solo_el_sistema_lo_lee(self):
        valores = self.env['res.config.settings'].get_values()
        self.assertTrue(valores['dcasa_google_secreto_guardado'])
        self.assertFalse(valores['dcasa_google_client_secret'])
        self.assertNotIn('secreto-de-prueba', str(valores))
        self.assertTrue(valores['dcasa_google_uri_de_vuelta'].endswith('/mi-cuenta/google/vuelta'))
        grupos = [self.env.ref('base.group_user').id, self.env.ref('sales_team.group_sale_manager').id]
        gerente = self.env['res.users'].create({'name': 'GERENTE', 'login': 'gerente_google',
                                                'group_ids': [Command.set(grupos)]})
        from odoo.exceptions import AccessError  # noqa: PLC0415
        with self.assertRaises(AccessError):
            self.proveedor.with_user(gerente).dcasa_client_secret   # noqa: B018
        ajustes = self.env['res.config.settings'].create({'dcasa_google_client_secret': '  otro-secreto  '})
        ajustes.set_values()
        self.assertEqual(self.proveedor.dcasa_client_secret, 'otro-secreto')
        self.assertFalse(ajustes.dcasa_google_client_secret, 'El registro de los ajustes no guarda el secreto en claro')
        self.env['res.config.settings'].create({'dcasa_google_client_secret': ''}).set_values()
        self.assertEqual(self.proveedor.dcasa_client_secret, 'otro-secreto', 'Vacío no borra el que hay')

    # --- El viaje a Google
    # ----------------------------------------------------------------------------------------------

    def test_entrar_manda_a_google_con_codigo_pkce_state_y_nonce_y_la_direccion_publica(self):
        respuesta = self.a_google()
        self.assertEqual(respuesta.status_code, 303)
        self.assertTrue(respuesta.headers['Location'].startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
        parametros = self.parametros(respuesta)
        self.assertEqual(parametros['response_type'], 'code')
        self.assertEqual(parametros['client_id'], CLIENT_ID)
        self.assertEqual(parametros['code_challenge_method'], 'S256')
        self.assertEqual(parametros['redirect_uri'],
            self.env['res.partner']._dcasa_base_publica() + '/mi-cuenta/google/vuelta')
        self.assertTrue(parametros['state'] and parametros['nonce'] and parametros['code_challenge'])
        self.assertNotIn('secreto-de-prueba', respuesta.headers['Location'])

    def test_la_direccion_de_regreso_no_sale_de_la_cabecera_host(self):
        respuesta = self.url_open(f'{RUTA}/entrar', data={'csrf_token': self.csrf()}, allow_redirects=False,
                                  headers={'Host': 'evil.example.com', 'X-Forwarded-Host': 'evil.example.com'})
        self.assertNotIn('evil.example.com', respuesta.headers.get('Location', ''))
        self.assertNotIn('evil.example.com', respuesta.text.split('<form')[0] if respuesta.status_code == 200 else '')

    def test_entrar_exige_el_token_csrf(self):
        respuesta = self.url_open(f'{RUTA}/entrar', data={'redirect': ''}, allow_redirects=False)
        self.assertEqual(respuesta.status_code, 400)

    def test_cada_viaje_tiene_su_state_y_su_nonce(self):
        self.assertNotEqual(self.parametros(self.a_google())['state'], self.parametros(self.a_google())['state'])

    # --- Ataques al regreso de Google
    # --------------------------------------------------------------------------------------

    def intentar(self, **kwargs):
        """Un viaje y su regreso con lo que diga ``kwargs``; devuelve (respuesta, parámetros)."""
        parametros = self.parametros(self.a_google())
        return self.vuelta(parametros, **kwargs), parametros

    def assert_no_entra(self, respuesta, cuenta=SUB):
        self.assertEqual(respuesta.status_code, 200, 'Una página de error, no una redirección que deje entrar')
        self.assertIn('No pudimos', respuesta.text)
        self.assertFalse(self.sesion_abierta())
        self.assertFalse(self.env['res.users'].search([('oauth_uid', '=', cuenta)]))
        self.assertNotIn('/vincular', respuesta.headers.get('Location', ''))

    @mute_logger(LOG)
    def test_con_un_state_inventado_o_ajeno_no_entra(self):
        parametros = self.parametros(self.a_google())
        for state in ('inventado', '', parametros['state'][:-1] + 'x', parametros['state'].upper()):
            with self.subTest(state=state):
                self.assert_no_entra(self.vuelta(parametros, estado=state or 'x'))
                parametros = self.parametros(self.a_google())   # el viaje se gasta en cada regreso

    @mute_logger(LOG)
    def test_un_state_sirve_una_sola_vez(self):
        parametros = self.parametros(self.a_google())
        primero = self.vuelta(parametros)
        self.assertEqual(self.ruta(primero), '/mi-cuenta/google/vincular')
        otra_vez = self.vuelta(parametros)
        self.assert_no_entra(otra_vez)

    @mute_logger(LOG)
    def test_sin_viaje_en_la_sesion_el_regreso_no_vale(self):
        """Alguien arma la dirección de regreso a mano, o la manda a otra persona (login CSRF)."""
        propio = self.parametros(self.a_google())
        self.authenticate(None, None)   # otro navegador, otra sesión: no tiene ese viaje
        with patch(INTERCAMBIAR) as intercambio:
            respuesta = self.url_open(f'{RUTA}/vuelta?code={"c" * 24}&state={propio["state"]}', allow_redirects=False)
        intercambio.assert_not_called()
        self.assert_no_entra(respuesta)

    @mute_logger(LOG)
    def test_el_viaje_vencido_no_vale(self):
        parametros = self.parametros(self.a_google())
        with patch.object(R, 'MINUTOS_DEL_VIAJE', -1):   # vigente solo si pasó entre 0 y -60 s: nunca
            respuesta = self.vuelta(parametros)
        self.assert_no_entra(respuesta)

    @mute_logger(LOG)
    def test_el_correo_sin_verificar_no_entra_ni_crea_nada(self):
        antes = self.env['res.partner'].search_count([])
        for verificado in (False, None, 'true', 1):
            with self.subTest(email_verified=verificado):
                respuesta, _ = self.intentar(email_verified=verificado)
                self.assert_no_entra(respuesta)
        self.assertEqual(self.env['res.partner'].search_count([]), antes)

    @mute_logger(LOG)
    def test_un_token_de_otra_aplicacion_no_entra(self):
        respuesta, _ = self.intentar(aud='otra-app.apps.googleusercontent.com', azp=None)
        self.assert_no_entra(respuesta)

    @mute_logger(LOG)
    def test_un_nonce_que_no_es_el_del_viaje_no_entra(self):
        parametros = self.parametros(self.a_google())
        self.assert_no_entra(self.vuelta(parametros, nonce='repetido-de-otro-viaje'))

    @mute_logger(LOG)
    def test_un_id_token_vencido_o_de_otro_emisor_no_entra(self):
        for cambio in ({'exp': 1000}, {'iss': 'https://evil.example.com'}):
            respuesta, _ = self.intentar(**cambio)
            self.assert_no_entra(respuesta)

    @mute_logger(LOG)
    def test_si_userinfo_no_dice_lo_mismo_que_el_id_token_no_entra(self):
        for info in ({'sub': OTRO_SUB, 'email': CORREO_GOOGLE, 'email_verified': True},
                     {'sub': SUB, 'email': 'otro@example.com', 'email_verified': True},
                     {'sub': SUB, 'email': CORREO_GOOGLE, 'email_verified': False}, {'sub': SUB,
                         'email': CORREO_GOOGLE}, {}):
            parametros = self.parametros(self.a_google())
            self.assert_no_entra(self.vuelta(parametros, userinfo=info))

    @mute_logger(LOG, 'odoo.addons.dcasa_google.models.google')
    def test_si_google_no_contesta_o_rechaza_el_codigo_la_pagina_no_dice_por_que(self):
        from ..models.google_api import ErrorDeGoogle  # noqa: PLC0415
        parametros = self.parametros(self.a_google())
        with patch(INTERCAMBIAR, side_effect=ErrorDeGoogle('HTTP 400 invalid_grant secreto-de-prueba')):
            respuesta = self.url_open(f'{RUTA}/vuelta?code={"c" * 24}&state={parametros["state"]}',
                allow_redirects=False)
        self.assert_no_entra(respuesta)
        self.assertNotIn('invalid_grant', respuesta.text)
        parametros = self.parametros(self.a_google())
        with patch(INTERCAMBIAR, return_value={'id_token': id_token(reclamos(parametros['nonce'])),
            'access_token': 'x'}), \
                patch(VALIDAR, side_effect=ErrorDeGoogle('invalid_token')):
            respuesta = self.url_open(f'{RUTA}/vuelta?code={"c" * 24}&state={parametros["state"]}',
                allow_redirects=False)
        self.assert_no_entra(respuesta)

    def test_si_la_persona_cancela_en_google_vuelve_con_un_texto_amable(self):
        self.a_google()
        respuesta = self.url_open(f'{RUTA}/vuelta?error=access_denied', allow_redirects=False)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('No entraste con Google', respuesta.text)
        self.assertNotIn('access_denied', respuesta.text)

    @mute_logger(LOG)
    def test_el_code_con_mala_forma_no_llega_a_google(self):
        parametros = self.parametros(self.a_google())
        with patch(INTERCAMBIAR) as intercambio:
            for code in ('', 'x', 'c' * 3000):
                self.url_open(f'{RUTA}/vuelta?code={code}&state={parametros["state"]}', allow_redirects=False)
        intercambio.assert_not_called()

    # --- Sin redirecciones abiertas
    # ---------------------------------------------------------------------------------------

    def test_a_donde_se_vuelve_sale_solo_de_las_rutas_de_la_tienda(self):
        self.ligar_a_ana_directo = self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        for pedido, esperado in (('/shop/cart', '/shop/cart'), ('/shop/checkout', '/shop/checkout'),
                                 ('https://evil.example.com/robo', '/mi-cuenta'), ('//evil.example.com', '/mi-cuenta'),
                                 ('/odoo', '/mi-cuenta'), ('/web/session/logout?redirect=https://evil.example.com',
                                     '/mi-cuenta'),
                                 ('javascript:alert(1)', '/mi-cuenta'), ('/shop/cart/../../odoo', '/mi-cuenta')):
            with self.subTest(pedido=pedido):
                self.authenticate(None, None)
                parametros = self.parametros(self.a_google(redirect=pedido))
                respuesta = self.vuelta(parametros)
                self.assertEqual(respuesta.status_code, 303)
                self.assertEqual(self.ruta(respuesta), esperado)
                self.assertNotIn('evil', respuesta.headers['Location'])

    def test_las_rutas_de_oauth_de_odoo_estan_cerradas(self):
        for ruta in ('/auth_oauth/signin', '/auth_oauth/oea'):
            estado = '{"d":"x","p":1,"r":"https%3A%2F%2Fevil.example.com"}'
            respuesta = self.url_open(f'{ruta}?state={estado}&access_token=a', allow_redirects=False)
            self.assertEqual(respuesta.status_code, 404, ruta)
        login = self.url_open('/web/login').text
        # Desde el 19 dic /web/login tiene «Entrar con Google», el nuestro (/mi-cuenta/google/entrar), no el de Odoo.
        for texto in ('Sign in with', 'o_auth_oauth_provider', 'auth_oauth/signin'):
            self.assertNotIn(texto, login, 'La puerta de Odoo no ofrece ningún proveedor')

    # --- Ligar la ficha de un cliente (el camino principal)
    # ---------------------------------------------------------------

    def test_ya_soy_cliente_celular_codigo_y_entra_a_su_cuenta(self):
        parametros = self.llegar_a_vincular()
        pagina = self.url_open(f'{RUTA}/vincular')
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(CORREO_GOOGLE, pagina.text)
        self.assertEqual(pagina.headers.get('Cache-Control'), 'no-store')
        self.assertIn('noindex', pagina.headers.get('X-Robots-Tag', ''))
        self.assertEqual(pagina.headers.get('Referrer-Policy'), 'no-referrer')
        self.assertIn('data-captcha="google_codigo"', pagina.text)
        self.assertFalse(self.sesion_abierta())
        respuesta = self.pedir_codigo()
        self.assertIn('Escribe tu código', respuesta.text.replace('Escribe tu c&oacute;digo', 'Escribe tu código'))
        correo = self.correos_a(self.ana, 'código')[-1]
        codigo = self.codigo_del_correo(correo)
        mal = self.post(f'{RUTA}/confirmar', codigo='000000' if codigo != '000000' else '000001', allow_redirects=True)
        self.assertIn('Ese código no sirve', mal.text)
        self.assertFalse(self.sesion_abierta())
        bien = self.post(f'{RUTA}/confirmar', codigo=f'{codigo[:3]} {codigo[3:]}')
        self.assertEqual(bien.status_code, 303)
        self.assertEqual(self.ruta(bien), '/mi-cuenta')
        self.assertTrue(self.sesion_abierta())
        usuario = self.env['res.users'].search([('oauth_uid', '=', SUB)])
        self.assertEqual(usuario.partner_id, self.ana)
        self.assertEqual(usuario.group_ids, self.env.ref('base.group_portal'))
        inicio = self.url_open('/mi-cuenta').text
        self.assertIn('Hola, Ana', inicio)
        # Lo suyo: sus compras, su dirección, sus puntos (la misma ficha que con celular + PIN).
        for ruta in ('/mi-cuenta/compras', '/mi-cuenta/puntos', '/mi-cuenta/datos'):
            self.assertEqual(self.url_open(ruta).status_code, 200, ruta)
        self.assertIn('/my/addresses', self.url_open('/mi-cuenta/datos').text, 'Sus direcciones')
        self.assertEqual(self.parametros(self.a_google())['response_type'], 'code', 'Ya con sesión sigue funcionando')
        self.assertTrue(parametros)

    def test_el_codigo_no_se_puede_reusar_ni_probar_a_ciegas(self):
        self.llegar_a_vincular()
        self.pedir_codigo()
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        self.assertEqual(self.post(f'{RUTA}/confirmar', codigo=codigo).status_code, 303)
        # Otro navegador con la misma cuenta de Google intenta reusar el código ya gastado.
        self.url_open('/web/session/logout')
        self.authenticate(None, None)
        # (el usuario ya está ligado: este Google entra directo; se prueba con otra cuenta de Google que sabe el código)
        otra = self.parametros(self.a_google())
        self.vuelta(otra, sub=OTRO_SUB, correo='otra.google@example.com')
        self.post(f'{RUTA}/codigo', celular=CELULAR)
        respuesta = self.post(f'{RUTA}/confirmar', codigo=codigo, allow_redirects=True)
        self.assertIn('Ese código no sirve', respuesta.text)
        self.assertFalse(self.sesion_abierta())

    def test_cinco_errores_y_la_pagina_pide_esperar(self):
        self.llegar_a_vincular()
        self.pedir_codigo()
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        malo = '000000' if codigo != '000000' else '000001'
        for _ in range(5):
            self.post(f'{RUTA}/confirmar', codigo=malo)
        respuesta = self.post(f'{RUTA}/confirmar', codigo=codigo, allow_redirects=True)
        self.assertIn('Espera', respuesta.text)
        self.assertIn('minutos', respuesta.text)
        self.assertFalse(self.sesion_abierta(), 'Ni acertando: ya hay que esperar')

    def test_la_pagina_es_la_misma_exista_o_no_el_celular_tenga_o_no_correo(self):
        sin_correo = self.nueva_ficha('SIN CORREO', '6100-3301')
        sin_verificar = self.nueva_ficha('SIN VERIFICAR', '6100-3302', 'sinverificar@example.com')
        self.llegar_a_vincular()
        paginas = {}
        antes = self.env['mail.mail'].search_count([])
        for caso, celular in (('con correo verificado', CELULAR), ('sin correo', '6100-3301'), ('sin verificar',
            '6100-3302'),
                              ('no existe', '6199-9999')):
            paginas[caso] = self.bloque(self.pedir_codigo(celular))
        self.assertEqual(len(set(paginas.values())), 1, 'Palabra por palabra, la misma página')
        self.assertNotIn(CORREO_FICHA, ''.join(paginas.values()), 'Ni el correo, ni tapado')
        self.assertNotIn('ANA GOOGLE', ''.join(paginas.values()))
        self.assertEqual(self.env['mail.mail'].search_count([]) - antes, 1,
            'Solo la ficha con correo verificado recibe algo')
        self.assertFalse(self.correos_a(sin_correo) | self.correos_a(sin_verificar))
        self.assertIn('escríbenos por WhatsApp y una vendedora te vincula', paginas['no existe'])

    def test_con_los_correos_a_clientes_apagados_no_se_promete_ningun_correo(self):
        """En staging o con el interruptor apagado: la página dice que el código lo da una vendedora y no manda nada."""
        self.llegar_a_vincular()
        with patch(PUEDE_MANDAR, return_value=False):
            pagina = self.url_open(f'{RUTA}/vincular').text
            self.assertNotIn('te mandamos un', pagina)
            self.assertIn('Escríbenos por WhatsApp y una vendedora te vincula', pagina)
            respuesta = self.pedir_codigo()
            self.assertIn('el código de 6 números que te dio una vendedora', respuesta.text)
            self.assertNotIn('te mandamos un código', respuesta.text)
        self.assertFalse(self.correos_a(self.ana))

    def test_los_frenos_no_cambian_la_pagina(self):
        """Pasado el tope de códigos, la página dice lo mismo: no delata nada."""
        self.llegar_a_vincular()
        primera = self.bloque(self.pedir_codigo())
        for n in range(R.CODIGOS_POR_HORA_CELULAR + 2):
            ultima = self.bloque(self.pedir_codigo(f'6100-34{n:02d}'))
        self.assertEqual(primera, ultima)

    def test_un_celular_que_no_parece_de_panama_se_dice_sin_mandar_nada(self):
        self.llegar_a_vincular()
        respuesta = self.post(f'{RUTA}/codigo', celular='123', allow_redirects=True)
        self.assertIn('no parece de Panamá', respuesta.text)
        self.assertFalse(self.correos_a(self.ana))

    def test_sin_haber_entrado_con_google_las_pantallas_de_ligar_mandan_a_mi_cuenta(self):
        for ruta, datos in ((f'{RUTA}/vincular', None), (f'{RUTA}/codigo', {'celular': CELULAR}),
                            (f'{RUTA}/confirmar', {'codigo': '123456'}), (f'{RUTA}/crear', {'acepta': 'on'}),
                            (f'{RUTA}/cambiar', {})):
            respuesta = self.post(ruta, **datos) if datos is not None else self.url_open(ruta, allow_redirects=False)
            self.assertEqual(respuesta.status_code, 303, ruta)
            self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        self.assertFalse(self.sesion_abierta())

    def test_con_la_identidad_vencida_hay_que_empezar_de_nuevo(self):
        self.llegar_a_vincular()
        with patch.object(R, 'MINUTOS_DE_LA_IDENTIDAD', -1):
            respuesta = self.url_open(f'{RUTA}/vincular', allow_redirects=False)
        self.assertEqual(respuesta.status_code, 303)

    # --- Un usuario del equipo nunca entra ni se liga
    # ----------------------------------------------------------------------

    @mute_logger(LOG)
    def test_un_usuario_del_equipo_no_entra_por_google_ni_con_el_sub_puesto_a_mano(self):
        interna = self.nueva_ficha('DEL EQUIPO', '6100-3601', 'del.equipo@example.com', verificado=True)
        usuario = self.usuario_de(interna, 'del.equipo@example.com', 'base.group_user')
        usuario.sudo().write({'oauth_provider_id': self.proveedor.id, 'oauth_uid': SUB})
        respuesta, _ = self.intentar(correo='del.equipo@example.com')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('No pudimos', respuesta.text)
        self.assertFalse(self.sesion_abierta())
        self.assertNotIn('/odoo', self.url_open('/mi-cuenta').url)

    def test_pedir_el_codigo_de_la_ficha_de_un_usuario_del_equipo_no_manda_nada(self):
        interna = self.nueva_ficha('DEL EQUIPO', '6100-3602', 'equipo.dos@example.com', verificado=True)
        self.usuario_de(interna, 'equipo.dos@example.com', 'base.group_user')
        self.llegar_a_vincular()
        respuesta = self.pedir_codigo('6100-3602')
        self.assertIn('Si ese celular está en la tienda', respuesta.text)
        self.assertFalse(self.correos_a(interna))

    def test_lo_que_se_crea_con_google_nunca_es_del_equipo(self):
        self.llegar_a_vincular(sub='sub-nuevo', correo='nuevo.cliente@example.com')
        respuesta = self.post(f'{RUTA}/crear', acepta='on')
        self.assertEqual(respuesta.status_code, 303)
        usuario = self.env['res.users'].search([('oauth_uid', '=', 'sub-nuevo')])
        self.assertTrue(usuario.share and not usuario._is_internal())
        self.assertEqual(usuario.group_ids, self.env.ref('base.group_portal'))
        # Con esa sesión, el panel de Odoo no se abre.
        self.assertNotEqual(self.url_open('/odoo', allow_redirects=False).status_code, 200)
        self.assertIn(self.url_open('/mi-cuenta/datos').status_code, (200,))

    # --- Ficha ya ligada, cambiar
    # ------------------------------------------------------------------------------------------

    def test_una_ficha_ligada_a_otro_google_exige_un_codigo_nuevo_y_un_paso_explicito(self):
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        otra = self.parametros(self.a_google())
        self.vuelta(otra, sub=OTRO_SUB, correo='otra.google@example.com')
        self.pedir_codigo()
        correo = self.correos_a(self.ana, 'código')[-1]
        self.assertIn('CAMBIAR', correo.body_html)
        codigo = self.codigo_del_correo(correo)
        pagina = self.post(f'{RUTA}/confirmar', codigo=codigo, allow_redirects=True)
        self.assertIn('Sí, cambiar mi Google', pagina.text)
        self.assertEqual(usuario.oauth_uid, SUB, 'El código acertó, pero NADA cambia hasta confirmar')
        self.assertFalse(self.sesion_abierta())
        final = self.post(f'{RUTA}/cambiar')
        self.assertEqual(final.status_code, 303)
        self.assertEqual(usuario.oauth_uid, OTRO_SUB)
        self.assertTrue(self.sesion_abierta())
        self.assertFalse(self.google._usuario_por_sub(SUB))

    def test_el_pase_para_cambiar_solo_vale_para_la_cuenta_de_google_que_acerto_el_codigo(self):
        """Acertar el código con un Google y confirmar con OTRO (en la misma sesión) no cambia nada."""
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        self.vuelta(self.parametros(self.a_google()), sub=OTRO_SUB, correo='otra.google@example.com')
        self.pedir_codigo()
        codigo = self.codigo_del_correo(self.correos_a(self.ana, 'código')[-1])
        self.assertIn('Sí, cambiar mi Google', self.post(f'{RUTA}/confirmar', codigo=codigo, allow_redirects=True).text)
        # Ahora la misma sesión vuelve de Google como una tercera cuenta.
        self.vuelta(self.parametros(self.a_google()), sub='tercera-cuenta', correo='tercera@example.com')
        respuesta = self.post(f'{RUTA}/cambiar')
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        self.assertEqual(usuario.oauth_uid, SUB)
        self.assertFalse(self.env['res.users'].search([('oauth_uid', 'in', ('tercera-cuenta', OTRO_SUB))]))
        self.assertFalse(self.sesion_abierta())

    def test_confirmar_el_cambio_sin_haber_acertado_el_codigo_no_hace_nada(self):
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        otra = self.parametros(self.a_google())
        self.vuelta(otra, sub=OTRO_SUB, correo='otra.google@example.com')
        respuesta = self.post(f'{RUTA}/cambiar')
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        self.assertEqual(usuario.oauth_uid, SUB)
        self.assertFalse(self.sesion_abierta())

    def test_un_google_que_ya_es_de_otra_ficha_entra_directo_a_esa_ficha(self):
        otra = self.nueva_ficha('OTRA PERSONA', '6100-3701', 'otra.persona@example.com', verificado=True)
        usuario_otra = self.google._ligar(otra, self.identidad(sub=OTRO_SUB, correo='otra.persona@example.com'),
                                          'correo', '1.2.3.4', '')
        parametros = self.parametros(self.a_google())
        respuesta = self.vuelta(parametros, sub=OTRO_SUB, correo='otra.persona@example.com')
        self.assertEqual(respuesta.status_code, 303)
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta')
        self.assertTrue(self.sesion_abierta())
        self.assertIn('Hola, Otra', self.url_open('/mi-cuenta').text)
        self.assertNotIn('Ana', self.url_open('/mi-cuenta').text.split('Hola,')[1][:30])
        self.assertTrue(usuario_otra)

    # --- Una persona nueva
    # ----------------------------------------------------------------------------------------------------

    def test_soy_nuevo_crea_cuenta_con_el_correo_verificado_y_entra(self):
        self.llegar_a_vincular(sub='sub-nuevo', correo='nuevo.cliente@example.com')
        # Consentimiento al continuar (19 dic 2026): sin casilla; la frase y los enlaces van junto al botón.
        pagina = ' '.join(self.url_open(f'{RUTA}/vincular').text.split())
        self.assertIn('Al continuar aceptas la <a href="/privacidad"', pagina)
        self.assertNotIn('name="acepta"', pagina)
        respuesta = self.post(f'{RUTA}/crear')
        self.assertEqual(respuesta.status_code, 303)
        self.assertTrue(self.sesion_abierta())
        usuario = self.env['res.users'].search([('oauth_uid', '=', 'sub-nuevo')])
        self.assertEqual(usuario.partner_id.email, 'nuevo.cliente@example.com')
        self.assertTrue(usuario.partner_id._dcasa_correo_esta_verificado())
        datos = self.url_open('/mi-cuenta/datos').text
        self.assertIn('Tu cuenta entra con Google', datos)
        self.assertIn('Hazte socio', datos)
        self.assertIn('name="celular"', datos, 'Pide su celular para volverse socio')

    def test_soy_nuevo_con_un_correo_que_ya_es_de_una_ficha_no_crea_otra(self):
        # Con un usuario de la tienda en la ficha no se liga solo por el correo (test_sin_freno.py): llega a «vincular».
        self.usuario_de(self.ana, 'ana.con.cuenta')
        self.llegar_a_vincular(sub='sub-dup', correo=CORREO_FICHA)
        antes = self.env['res.partner'].search_count([])
        respuesta = self.post(f'{RUTA}/crear', acepta='on', allow_redirects=True)
        self.assertIn('Ese correo ya está en la tienda', respuesta.text)
        self.assertEqual(self.env['res.partner'].search_count([]), antes)
        self.assertFalse(self.sesion_abierta())

    def test_quien_entro_con_google_se_hace_socio_con_el_paso_de_siempre(self):
        self.llegar_a_vincular(sub='sub-socio', correo='quiere.socio@example.com')
        self.post(f'{RUTA}/crear', acepta='on')
        antes = self.env['res.partner'].search_count([])
        respuesta = self.post(f'{RUTA}/celular', celular='6100-9701')
        self.assertEqual(self.ruta(respuesta), '/socios')
        self.assertEqual(self.env['res.partner'].search_count([]), antes, 'La misma ficha, no otra')
        pagina = self.url_open('/socios').text
        self.assertIn('Activa tus puntos', pagina)
        self.assertIn('61', pagina)
        # El celular de una ficha que ya existe no se toma.
        malo = self.post(f'{RUTA}/celular', celular=CELULAR, allow_redirects=True)
        self.assertEqual(malo.status_code, 200)

    def test_una_ficha_con_google_ligado_no_se_reclama_con_solo_el_celular(self):
        """Ana no tiene compras ni puntos (sin Google, su celular bastaría), pero su Google ya está ligado."""
        self.google._ligar(self.ana, self.identidad(), 'correo', '1.2.3.4', '')
        self.assertFalse(self.ana._dcasa_tiene_compras() or self.ana.dcasa_reclamada)
        self.assertTrue(self.ana.dcasa_celular)
        respuesta = self.post('/socios/registro', nombre='OTRA', apellido='PERSONA', celular=CELULAR,
                              pin='739164', pin2='739164', acepta='on')
        self.assertIn('Ese número ya está en una cuenta', respuesta.text)
        self.env.invalidate_all()
        self.assertFalse(self.ana.dcasa_reclamada)

    def test_la_duena_del_celular_no_hereda_la_ficha_que_alguien_ocupo_con_su_google(self):
        self.llegar_a_vincular(sub='sub-ocupa', correo='ocupa@example.com')
        self.post(f'{RUTA}/crear', acepta='on')
        self.post(f'{RUTA}/celular', celular='6100-9702')
        ocupada = self.env['res.users'].search([('oauth_uid', '=', 'sub-ocupa')]).partner_id
        self.assertEqual(ocupada.phone and ocupada.phone[-9:], '6100-9702')
        # La dueña del celular llega a /socios/registro sin Google: no se queda con esa ficha, tiene la suya aparte
        # (el candado de fichas repetidas no mira las que ya tienen un usuario).
        self.url_open('/web/session/logout')
        self.authenticate(None, None)
        self.post('/socios/registro', allow_redirects=True, nombre='DUEÑA', apellido='REAL',
                  celular='6100-9702', pin='739164', pin2='739164', acepta='on')
        self.env.invalidate_all()
        self.assertFalse(ocupada.dcasa_reclamada, 'Nadie le puso PIN a esa ficha')
        duena = self.env['res.partner']._dcasa_por_celular('61009702')
        self.assertTrue(duena.dcasa_reclamada)
        self.assertNotEqual(duena, ocupada)
        self.assertFalse(duena.user_ids, 'Sin el Google de la otra persona')

    # --- Quitar el Google
    # ------------------------------------------------------------------------------------------------

    def test_quitar_mi_google_lo_desliga_y_deja_la_ficha_como_estaba(self):
        usuario = self.ligar_ana()
        self.ana._dcasa_guardar_pin('482915')   # sin otra forma de entrar no se quita (test_revision.py)
        respuesta = self.post(f'{RUTA}/quitar')
        self.assertEqual(self.ruta(respuesta), '/mi-cuenta/datos')
        self.assertFalse(usuario.oauth_uid)
        self.assertIn('quitar', self.env['dcasa.google.vinculo'].search([('partner_id', '=',
            self.ana.id)]).mapped('accion'))
        self.assertTrue(self.ana.active)
        self.assertTrue(self.correos_a(self.ana, 'Google'))

    def test_quitar_y_celular_piden_sesion(self):
        for ruta in ('quitar', 'celular'):
            respuesta = self.post(f'{RUTA}/{ruta}', allow_redirects=False)
            self.assertIn(respuesta.status_code, (303, 302, 401, 403), ruta)
            self.assertNotIn('Quitar', respuesta.text)

    # --- El celular y el PIN siguen igual
    # ------------------------------------------------------------------------------------

    def test_el_celular_y_el_pin_siguen_funcionando_y_google_los_reemplaza_en_la_sesion(self):
        self.ana._dcasa_guardar_pin('482915')
        entrada = self.post('/socios/entrar', celular=CELULAR, pin='482915')
        self.assertEqual(entrada.status_code, 303)
        self.assertIn('Hola, Ana', self.url_open('/mi-cuenta').text)
        # Mismo navegador entra con Google como OTRA persona: la sesión de PIN de Ana no se queda tapando.
        otra = self.nueva_ficha('OTRA PERSONA', '6100-3801', 'otra.persona@example.com', verificado=True)
        self.google._ligar(otra, self.identidad(sub=OTRO_SUB, correo='otra.persona@example.com'), 'correo',
            '1.2.3.4', '')
        self.vuelta(self.parametros(self.a_google()), sub=OTRO_SUB, correo='otra.persona@example.com')
        inicio = self.url_open('/mi-cuenta').text
        self.assertIn('Hola, Otra', inicio)
        self.assertNotIn('Hola, Ana', inicio)

    # --- Páginas privadas
    # --------------------------------------------------------------------------------------------------------

    def test_las_paginas_de_google_son_privadas_y_el_regreso_no_filtra_nada_en_la_cabecera(self):
        self.a_google()
        for ruta in (f'{RUTA}/vuelta?error=access_denied',):
            respuesta = self.url_open(ruta)
            self.assertEqual(respuesta.headers.get('Cache-Control'), 'no-store')
            self.assertEqual(respuesta.headers.get('Referrer-Policy'), 'no-referrer')
            self.assertIn('noindex', respuesta.headers.get('X-Robots-Tag', ''))
