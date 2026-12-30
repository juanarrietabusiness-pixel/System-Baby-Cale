"""Lo puro de «Entrar con Google»: el viaje (state, nonce, PKCE), lo que Google dice de la persona y el código."""
import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

from odoo.tests import TransactionCase, tagged

from ..models import reglas as R
from .common import CLIENT_ID, CORREO_GOOGLE, SUB, id_token, reclamos

NONCE = 'nonce-de-prueba-1234567890'


@tagged('post_install', '-at_install')
class TestReglas(TransactionCase):

    # --- El viaje a Google -----------------------------------------------------------------------------------------

    def test_pkce_es_el_del_rfc_7636(self):
        """El ejemplo del apéndice B del RFC 7636."""
        self.assertEqual(R.desafio_pkce('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),
                         'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')
        digest = hashlib.sha256(b'x').digest()
        self.assertEqual(R.desafio_pkce('x'), base64.urlsafe_b64encode(digest).rstrip(b'=').decode())

    def test_el_viaje_trae_state_nonce_y_verificador_distintos_y_al_azar(self):
        uno, dos = R.nuevo_viaje(1000), R.nuevo_viaje(1000)
        for clave in ('state', 'nonce', 'verificador'):
            self.assertGreaterEqual(len(uno[clave]), 43, 'Al menos 256 bits')
            self.assertNotEqual(uno[clave], dos[clave])
        self.assertEqual(len({uno['state'], uno['nonce'], uno['verificador']}), 3)

    def test_el_viaje_vence_y_no_sirve_con_mala_forma(self):
        viaje = R.nuevo_viaje(1000)
        self.assertTrue(R.viaje_vigente(viaje, 1000 + R.MINUTOS_DEL_VIAJE * 60))
        self.assertFalse(R.viaje_vigente(viaje, 1000 + R.MINUTOS_DEL_VIAJE * 60 + 1))
        self.assertFalse(R.viaje_vigente(viaje, 999), 'Del futuro')
        for malo in (None, {}, 'x', [], dict(viaje, state=''), dict(viaje, nonce=None), dict(viaje, desde='1000'),
                     dict(viaje, desde=True)):
            self.assertFalse(R.viaje_vigente(malo, 1000), malo)

    def test_la_direccion_de_google_pide_codigo_con_pkce_state_y_nonce_y_sin_secretos(self):
        viaje = R.nuevo_viaje(1000)
        url = R.url_de_google(CLIENT_ID, 'https://babycaleb.com/mi-cuenta/google/vuelta', viaje)
        self.assertTrue(url.startswith('https://accounts.google.com/o/oauth2/v2/auth?'))
        datos = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.assertEqual(datos['response_type'], 'code', 'Nunca el flujo implícito (token en la dirección)')
        self.assertEqual(datos['client_id'], CLIENT_ID)
        self.assertEqual(datos['redirect_uri'], 'https://babycaleb.com/mi-cuenta/google/vuelta')
        self.assertEqual(datos['state'], viaje['state'])
        self.assertEqual(datos['nonce'], viaje['nonce'])
        self.assertEqual(datos['code_challenge'], R.desafio_pkce(viaje['verificador']))
        self.assertEqual(datos['code_challenge_method'], 'S256')
        self.assertEqual(datos['scope'], 'openid email profile')
        self.assertNotIn(viaje['verificador'], url, 'El verificador nunca viaja en la dirección')
        self.assertNotIn('client_secret', url)

    # --- Lo que Google contestó ------------------------------------------------------------------------------------

    def validar(self, **cambios):
        return R.validar_identidad(reclamos(NONCE, **cambios), CLIENT_ID, NONCE, time.time())

    def test_una_respuesta_buena_da_quien_es(self):
        self.assertEqual(self.validar(email='Ana.Google@Example.com', name='  Ana   Google '),
                         {'sub': SUB, 'correo': CORREO_GOOGLE, 'nombre': 'Ana   Google'})

    def test_el_emisor_tiene_que_ser_google(self):
        self.validar(iss='accounts.google.com')   # las dos formas que da Google
        for iss in ('https://evil.example.com', 'https://accounts.google.com.evil.com', '', None, 7):
            with self.subTest(iss=iss), self.assertRaises(R.IdentidadInvalida):
                self.validar(iss=iss)

    def test_el_token_tiene_que_ser_de_la_aplicacion_de_la_tienda(self):
        """El ataque del «diputado confundido»: un id_token que Google le dio a OTRA aplicación no entra aquí."""
        for aud in ('otra-app.apps.googleusercontent.com', '', None, [], ['otra'], 5):
            with self.subTest(aud=aud), self.assertRaises(R.IdentidadInvalida):
                self.validar(aud=aud, azp=None)
        with self.assertRaises(R.IdentidadInvalida):
            self.validar(aud=[CLIENT_ID, 'otra'], azp='otra')
        self.assertTrue(self.validar(aud=[CLIENT_ID, 'otra'], azp=CLIENT_ID))

    def test_el_token_vence(self):
        ahora = int(time.time())
        with self.assertRaises(R.IdentidadInvalida):
            self.validar(exp=ahora - R.SEGUNDOS_DE_HOLGURA - 5)
        self.validar(exp=ahora - 5)   # dentro de la holgura del reloj
        for exp in (None, 'mañana', True):
            with self.subTest(exp=exp), self.assertRaises(R.IdentidadInvalida):
                self.validar(exp=exp)
        with self.assertRaises(R.IdentidadInvalida):
            self.validar(iat=ahora + R.SEGUNDOS_DE_HOLGURA + 60)

    def test_el_nonce_tiene_que_ser_el_del_viaje(self):
        for nonce in ('otro', '', None, 123):
            with self.subTest(nonce=nonce), self.assertRaises(R.IdentidadInvalida):
                R.validar_identidad(reclamos(NONCE, nonce=nonce), CLIENT_ID, NONCE, time.time())
        with self.assertRaises(R.IdentidadInvalida):
            R.validar_identidad(reclamos(NONCE), CLIENT_ID, '', time.time())   # sin nonce guardado, nada vale

    def test_el_correo_tiene_que_estar_verificado_por_google(self):
        for verificado in (False, None, 'true', 'True', 1, 'false', 0):
            with self.subTest(email_verified=verificado), self.assertRaises(R.IdentidadInvalida):
                self.validar(email_verified=verificado)
        with self.assertRaises(R.IdentidadInvalida):
            R.validar_identidad({k: v for k, v in reclamos(NONCE).items() if k != 'email_verified'}, CLIENT_ID, NONCE,
                                time.time())

    def test_sin_sub_o_con_correo_raro_no_entra(self):
        for sub in (None, '', '   ', 5):
            with self.subTest(sub=sub), self.assertRaises(R.IdentidadInvalida):
                self.validar(sub=sub)
        for correo in (None, '', 'sin-arroba', 'a@b', 'dos@@x.com', 'con espacio@x.com', 'a@b.com\nBcc: x@y.com', 9):
            with self.subTest(correo=correo), self.assertRaises(R.IdentidadInvalida):
                self.validar(email=correo)

    def test_un_id_token_mal_hecho_no_pasa(self):
        for malo in (None, 5, '', 'a.b', 'a.b.c.d', 'x' * 9000, 'a.!!!.c', 'a.' + 'bnVsbA' + '.c', 'a.W10.c'):
            visto = malo[:20] if isinstance(malo, str) else malo
            with self.subTest(malo=visto), self.assertRaises(R.IdentidadInvalida):
                R.reclamos_del_id_token(malo)
        self.assertEqual(R.reclamos_del_id_token(id_token({'a': 1}))['a'], 1)

    def test_las_dos_respuestas_de_google_tienen_que_decir_lo_mismo(self):
        identidad = {'sub': SUB, 'correo': CORREO_GOOGLE}
        bien = {'sub': SUB, 'email': CORREO_GOOGLE.upper(), 'email_verified': True}
        self.assertTrue(R.coinciden_las_dos_respuestas(identidad, bien))
        for userinfo in (None, {}, dict(bien, sub='otro'), dict(bien, email='otro@x.com'), dict(bien,
            email_verified=False),
                         dict(bien, email_verified='true'), {'sub': SUB, 'email': CORREO_GOOGLE}, dict(bien,
                             sub=123), 'x'):
            with self.subTest(userinfo=userinfo):
                self.assertFalse(R.coinciden_las_dos_respuestas(identidad, userinfo))

    # --- El código --------------------------------------------------------------------------------------------------

    def test_el_codigo_son_seis_numeros_al_azar(self):
        codigos = {R.nuevo_codigo() for _ in range(300)}
        self.assertGreater(len(codigos), 250, 'Al azar de verdad, no una cuenta')
        for codigo in codigos:
            self.assertRegex(codigo, r'^\d{6}$')
        self.assertTrue(any(c.startswith('0') for c in {R.nuevo_codigo() for _ in range(2000)}),
            'Con ceros a la izquierda')

    def test_el_codigo_viene_de_secrets_no_de_random(self):
        import inspect  # noqa: PLC0415
        fuente = inspect.getsource(R.nuevo_codigo)
        self.assertIn('secrets.randbelow', fuente)
        self.assertNotIn('random.', fuente.replace('secrets.randbelow', ''))

    def test_lo_que_escribe_la_persona(self):
        for escrito in ('123456', ' 123 456 ', '123-456', '123\t456'):
            self.assertEqual(R.codigo_escrito(escrito), '123456', escrito)
        for malo in ('12345', '1234567', 'abcdef', '12345a', '١٢٣٤٥٦', '12 34 5', '', None, 123456):
            self.assertEqual(R.codigo_escrito(malo), '', malo)
        self.assertEqual(R.codigo_fmt('048291'), '048 291')

    def test_la_espera_crece_con_los_errores(self):
        esperas = [R.minutos_de_espera(n) for n in (0, 4, 5, 9, 10, 14, 15, 19, 20, 99)]
        self.assertEqual(esperas, [0, 0, 15, 15, 60, 60, 360, 360, 1440, 1440])
        self.assertEqual(R.cuanto_falta(30), 'un minuto')
        self.assertEqual(R.cuanto_falta(15 * 60), '15 minutos')
        self.assertEqual(R.cuanto_falta(2 * 3600), '2 horas')

    def test_los_topes_son_los_pedidos(self):
        self.assertEqual(R.MINUTOS_CODIGO, 10)
        self.assertEqual(R.LARGO_CODIGO, 6)
        self.assertEqual(R.INTENTOS_POR_CODIGO, 5)


@tagged('post_install', '-at_install')
class TestLlamadasAGoogle(TransactionCase):
    """Las dos únicas llamadas de red (con ``requests`` reemplazado): qué mandan y cómo fallan."""

    @staticmethod
    def respuesta(estado=200, datos=None, texto=None):
        from unittest.mock import MagicMock  # noqa: PLC0415
        resp = MagicMock(status_code=estado)
        if texto is not None:
            resp.json.side_effect = ValueError('no es JSON')
        else:
            resp.json.return_value = datos
        return resp

    def test_el_cambio_del_codigo_manda_el_secreto_y_el_verificador_en_el_cuerpo_nunca_en_la_direccion(self):
        from unittest.mock import patch  # noqa: PLC0415

        from ..models import google_api as API  # noqa: PLC0415
        bien = {'id_token': 'a.b.c', 'access_token': 'tok', 'refresh_token': 'no-se-devuelve', 'extra': 1}
        with patch.object(API.requests, 'post', return_value=self.respuesta(datos=bien)) as post:
            resultado = API.intercambiar_codigo(CLIENT_ID, 'sec', 'cod', 'https://x/vuelta', 'ver')
        self.assertEqual(resultado, {'id_token': 'a.b.c', 'access_token': 'tok'}, 'Solo lo que hace falta')
        args, kwargs = post.call_args
        self.assertEqual(args[0], 'https://oauth2.googleapis.com/token')
        self.assertEqual(kwargs['data']['grant_type'], 'authorization_code')
        self.assertEqual((kwargs['data']['client_secret'], kwargs['data']['code_verifier']), ('sec', 'ver'))
        self.assertFalse(kwargs['allow_redirects'], 'No sigue redirecciones con el secreto en la mano')
        self.assertLessEqual(kwargs['timeout'], 10)

    def test_si_google_falla_el_error_no_trae_el_cuerpo_ni_el_secreto(self):
        from unittest.mock import patch  # noqa: PLC0415

        import requests  # noqa: PLC0415

        from ..models import google_api as API  # noqa: PLC0415
        casos = (self.respuesta(estado=400, datos={'error': 'invalid_grant', 'detalle': 'sec-secreto'}),
                 self.respuesta(texto='<html>'), self.respuesta(datos=[1]), self.respuesta(datos={'id_token': 'x'}),
                 self.respuesta(datos={'id_token': 1, 'access_token': 2}))
        for caso in casos:
            with patch.object(API.requests, 'post', return_value=caso), self.assertRaises(API.ErrorDeGoogle) as ctx:
                API.intercambiar_codigo(CLIENT_ID, 'sec-secreto', 'cod', 'https://x', 'ver')
            self.assertNotIn('sec-secreto', str(ctx.exception))
            self.assertNotIn('invalid_grant', str(ctx.exception))
        with patch.object(API.requests, 'post', side_effect=requests.ConnectionError('sec-secreto')), \
                self.assertRaises(API.ErrorDeGoogle) as ctx:
            API.intercambiar_codigo(CLIENT_ID, 'sec-secreto', 'cod', 'https://x', 'ver')
        self.assertNotIn('sec-secreto', str(ctx.exception))

    def test_userinfo_lleva_el_token_en_la_cabecera_y_falla_sin_detalles(self):
        from unittest.mock import patch  # noqa: PLC0415

        from ..models import google_api as API  # noqa: PLC0415
        with patch.object(API.requests, 'get', return_value=self.respuesta(datos={'sub': '1'})) as get:
            self.assertEqual(API.pedir_userinfo('el-token'), {'sub': '1'})
        args, kwargs = get.call_args
        self.assertEqual(args[0], 'https://openidconnect.googleapis.com/v1/userinfo')
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer el-token')
        self.assertNotIn('el-token', repr(args), 'Nunca en la dirección')
        self.assertFalse(kwargs['allow_redirects'])
        for caso in (self.respuesta(estado=401, datos={}), self.respuesta(texto='x'), self.respuesta(datos=[])):
            with patch.object(API.requests, 'get', return_value=caso), self.assertRaises(API.ErrorDeGoogle):
                API.pedir_userinfo('el-token')
