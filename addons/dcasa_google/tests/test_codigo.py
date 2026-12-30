"""El código de un solo uso, los frenos, quién se puede ligar y cómo se ligan, se cambian o se quitan las cuentas de
Google (lógica de ``dcasa.google``, sin el navegador). Las horas se pasan a mano: ninguna prueba depende del reloj."""
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessDenied, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from ..models import reglas as R
from .common import (
    CELULAR,
    CORREO_FICHA,
    CORREO_GOOGLE,
    OTRO_SUB,
    SUB,
    GoogleComun,
)

IP = '203.0.113.7'
OTRA_IP = '198.51.100.9'


@tagged('post_install', '-at_install')
class TestCodigo(GoogleComun, TransactionCase):

    def setUp(self):
        super().setUp()
        self.preparar()
        self.ahora = fields.Datetime.now().replace(microsecond=0)
        self.identidad_ = self.identidad()

    def pedir(self, celular=CELULAR, identidad=None, ip=IP, ahora=None):
        return self.google._pedir_codigo(celular, identidad or self.identidad_, ip, ahora or self.ahora)

    def probar(self, escrito, celular=CELULAR, identidad=None, ip=IP, ahora=None):
        return self.google._probar_codigo(celular, escrito, identidad or self.identidad_, ip, ahora or self.ahora)

    def emitir(self, proposito='ligar', ficha=None, sello=''):
        return self.env['dcasa.google.codigo']._emitir(ficha or self.ana, proposito, 'correo', sello, ahora=self.ahora)

    # --- El código mismo -------------------------------------------------------------------------------------------

    def test_el_codigo_sale_al_correo_de_la_ficha_y_solo_queda_su_sello(self):
        resultado = self.pedir()
        self.assertTrue(resultado['enviado'])
        correo = self.correos_a(self.ana)[-1]
        codigo = self.codigo_del_correo(correo)
        self.assertEqual(codigo, resultado['codigo'])
        self.assertIn(CORREO_FICHA, correo.email_to)
        self.assertNotIn(CORREO_GOOGLE, correo.email_to, 'Nunca al correo de la cuenta de Google de quien pide')
        self.assertTrue(correo.auto_delete, 'El correo con el código no se queda en la cola')
        self.assertIn("X-Dcasa-Correo", correo.headers)
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual(len(registro), 1)
        self.assertEqual(registro.canal, 'correo')
        self.assertEqual(registro.proposito, 'ligar')
        self.assertEqual(registro.vence, self.ahora + timedelta(minutes=10), 'Vence a los 10 minutos')
        # Solo el sello: ni el código ni los números en ningún campo de texto.
        for campo in ('huella', 'google_sello', 'canal', 'proposito'):
            self.assertNotIn(codigo, registro[campo] or '')
        self.assertEqual(len(registro.huella), 64, 'HMAC-SHA256')
        self.assertFalse(self.env['dcasa.google.freno'].search([('clave', 'ilike', codigo)]))

    def test_sirve_una_sola_vez(self):
        codigo = self.pedir()['codigo']
        estado, ficha, registro = self.probar(codigo)
        self.assertEqual((estado, ficha), ('ok', self.ana))
        self.assertTrue(registro.usado_en)
        estado, _ficha, _registro = self.probar(codigo)
        self.assertEqual(estado, 'no', 'Reusar un código no sirve')

    def test_vencido_no_sirve(self):
        codigo = self.pedir()['codigo']
        self.assertEqual(self.probar(codigo, ahora=self.ahora + timedelta(minutes=10, seconds=1))[0], 'no')
        otro = self.pedir(ahora=self.ahora + timedelta(minutes=30))['codigo']
        self.assertEqual(self.probar(otro, ahora=self.ahora + timedelta(minutes=39))[0], 'ok')

    def test_un_codigo_nuevo_mata_al_anterior(self):
        primero = self.pedir()['codigo']
        segundo = self.pedir(ahora=self.ahora + timedelta(seconds=R.SEGUNDOS_ENTRE_CODIGOS + 1))['codigo']
        self.assertNotEqual(primero, segundo)
        self.assertEqual(self.probar(primero, ahora=self.ahora + timedelta(seconds=90))[0], 'no')
        self.assertEqual(self.probar(segundo, ahora=self.ahora + timedelta(seconds=95))[0], 'ok')

    def test_pedirlo_otra_vez_enseguida_no_manda_otro_ni_mata_el_primero(self):
        primero = self.pedir()
        segundo = self.pedir(ahora=self.ahora + timedelta(seconds=10))
        self.assertTrue(primero['enviado'])
        self.assertEqual((segundo['enviado'], segundo['motivo']), (False, 'reciente'))
        self.assertEqual(len(self.correos_a(self.ana)), 1, 'Un solo correo')
        self.assertEqual(self.probar(primero['codigo'], ahora=self.ahora + timedelta(seconds=20))[0], 'ok')

    def test_al_quinto_error_el_codigo_muere_aunque_despues_se_acierte(self):
        codigo = self.pedir()['codigo']
        malo = '000000' if codigo != '000000' else '000001'
        for _ in range(R.INTENTOS_POR_CODIGO - 1):
            self.assertEqual(self.probar(malo)[0], 'no')
        # Antes del quinto, el bueno todavía serviría: se prueba en otra ficha con su propio código para no gastarlo.
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual(registro.intentos, R.INTENTOS_POR_CODIGO - 1)
        self.assertEqual(self.probar(malo)[0], 'no')
        self.assertTrue(registro.usado_en, 'Muerto al quinto error')
        # La espera por errores ya cayó (5 en el celular): se le pasa el tiempo para mirar solo el código muerto.
        despues = self.ahora + timedelta(hours=1)
        self.assertEqual(self.probar(codigo, ahora=despues)[0], 'no')

    def test_un_codigo_de_otra_cuenta_de_google_no_sirve(self):
        """El código se atá a la cuenta de Google que lo pidió: con otra (aunque sepa el código) no entra."""
        codigo = self.pedir()['codigo']
        otra = self.identidad(sub=OTRO_SUB, correo='otra.persona@example.com')
        self.assertEqual(self.probar(codigo, identidad=otra, ip=OTRA_IP)[0], 'no')
        self.assertEqual(self.probar(codigo)[0], 'ok', 'Y el intento ajeno no lo gastó, solo le sumó un error')

    def test_lo_que_no_son_seis_numeros_ni_se_compara(self):
        self.pedir()
        for escrito in ('abcdef', '12345', None, "' OR 1=1 --"):   # cuatro: a la quinta equivocación ya hay espera
            self.assertEqual(self.probar(escrito)[0], 'no', escrito)
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertFalse(registro.usado_en)
        self.assertEqual(registro.intentos, 0, 'Lo que no son seis números no gasta los intentos del código')

    def test_el_sello_depende_de_la_ficha_el_proposito_y_la_pimienta(self):
        codigo = self.emitir()
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual(registro.huella, registro._sello(codigo))
        self.assertNotEqual(registro.huella, registro._sello('000000' if codigo != '000000' else '111111'))
        otra = self.nueva_ficha('OTRA FICHA', '6100-3002', 'otra@example.com', verificado=True)
        self.emitir(ficha=otra)
        registro_otra = self.env['dcasa.google.codigo'].search([('partner_id', '=', otra.id)])
        self.assertNotEqual(registro.huella, registro_otra.huella)
        # Sin pimienta no hay sello (DCASA_PIN_PEPPER no se toca: aquí solo se comprueba que falta → falla cerrado).
        import os  # noqa: PLC0415
        with patch.dict(os.environ, clear=False):
            os.environ.pop('DCASA_PIN_PEPPER', None)
            with mute_logger('odoo.addons.dcasa_google.models.frenos'):
                self.assertFalse(registro._comprobar(codigo, '', self.ahora), 'Sin pimienta, ningún código acierta')

    # --- Frenos --------------------------------------------------------------------------------------------------

    def test_cinco_errores_con_el_mismo_celular_dan_espera_creciente(self):
        self.pedir()
        for _ in range(5):
            self.probar('000000')
        estado, segundos, _ = self.probar('000000', ahora=self.ahora + timedelta(minutes=1))
        self.assertEqual(estado, 'espera')
        self.assertLessEqual(segundos, 15 * 60)
        self.assertGreater(segundos, 13 * 60)
        # Pasada cada espera de 15 minutos se puede probar otra vez; al décimo error la espera sube a una hora.
        momento = self.ahora
        for _ in range(5):
            momento += timedelta(minutes=16)
            self.assertEqual(self.probar('000000', ahora=momento)[0], 'no')
        estado, segundos, _ = self.probar('000000', ahora=momento + timedelta(minutes=20))
        self.assertEqual(estado, 'espera')
        self.assertGreater(segundos, 30 * 60, 'Ya no son 15 minutos: la espera crece')

    def test_los_errores_cuentan_por_conexion_aunque_cambie_el_celular(self):
        """Probar celulares distintos desde la misma conexión no esquiva el freno."""
        for celular in ('6100-4001', '6100-4002', '6100-4003', '6100-4004', '6100-4005'):
            self.assertEqual(self.probar('000000', celular=celular)[0], 'no')
        self.assertEqual(self.probar('000000', celular='6100-4006')[0], 'espera')
        self.assertEqual(self.probar('000000', celular=CELULAR)[0], 'espera', 'Ni el celular de verdad')
        self.assertEqual(self.probar('000000', celular='6100-4006', ip=OTRA_IP, identidad=self.identidad(
            sub=OTRO_SUB, correo='x@example.com'))[0], 'no', 'Otra conexión y otra cuenta de Google: sin espera')

    def test_los_errores_cuentan_por_cuenta_de_google_aunque_cambie_la_conexion(self):
        for n in range(5):
            self.assertEqual(self.probar('000000', celular=f'6100-41{n:02d}', ip=f'198.51.100.{n}')[0], 'no')
        self.assertEqual(self.probar('000000', ip='198.51.100.99')[0], 'espera')

    def test_los_errores_tambien_cuentan_si_el_celular_no_existe(self):
        for _ in range(5):
            self.probar('000000', celular='6199-0000')
        self.assertEqual(self.probar('000000', celular='6199-0000')[0], 'espera', 'Igual que con un celular de verdad')

    def test_el_tope_de_codigos_por_hora_por_celular(self):
        for n in range(R.CODIGOS_POR_HORA_CELULAR):
            self.assertTrue(self.pedir(ahora=self.ahora + timedelta(minutes=2 * n),
                                       ip=f'198.51.100.{n}', identidad=self.identidad(sub=f'sub{n}'))['enviado'])
        cuarto = self.pedir(ahora=self.ahora + timedelta(minutes=10), ip='198.51.100.50',
                            identidad=self.identidad(sub='sub9'))
        self.assertEqual((cuarto['enviado'], cuarto['motivo']), (False, 'tope'))
        otra_hora = self.pedir(ahora=self.ahora + timedelta(hours=1, minutes=10), ip='198.51.100.51',
                               identidad=self.identidad(sub='sub10'))
        self.assertTrue(otra_hora['enviado'], 'A la hora siguiente, otra vez')

    def test_el_tope_de_codigos_por_conexion_y_por_google_cuenta_tambien_los_celulares_que_no_existen(self):
        for n in range(R.CODIGOS_POR_HORA_CONEXION):
            self.pedir(celular=f'6100-50{n:02d}', identidad=self.identidad(sub=f'sub-conexion-{n}'))
        resultado = self.pedir(identidad=self.identidad(sub='sub-nuevo'))
        self.assertEqual((resultado['enviado'], resultado['motivo']), (False, 'tope'))
        for n in range(R.CODIGOS_POR_HORA_GOOGLE):
            self.pedir(celular=f'6100-60{n:02d}', ip=f'198.51.100.{n + 100}')
        resultado = self.pedir(celular='6100-6099', ip='198.51.100.250')
        self.assertEqual((resultado['enviado'], resultado['motivo']), (False, 'tope'))

    def test_el_tope_de_codigos_de_todo_el_sitio_cuida_el_cupo_de_correos(self):
        Codigo = self.env['dcasa.google.codigo']
        for n in range(R.CODIGOS_POR_HORA_SITIO):
            ficha = self.nueva_ficha(f'CLIENTE {n}', f'6100-80{n:02d}', f'cliente{n}@example.com', verificado=True)
            Codigo._emitir(ficha, 'ligar', 'correo', '', ahora=self.ahora)
        with mute_logger('odoo.addons.dcasa_google.models.google'):
            resultado = self.pedir()
        self.assertEqual((resultado['enviado'], resultado['motivo']), (False, 'tope_sitio'))
        self.assertFalse(self.correos_a(self.ana))
        # Los pedidos de celulares que no existen no gastan ese tope.
        self.assertEqual(self.pedir(celular='6199-1234', ip=OTRA_IP, identidad=self.identidad(sub='sx'))['motivo'],
                         'sin_ficha')
        # Pasada la hora, vuelve a salir.
        despues = self.pedir(ahora=self.ahora + timedelta(hours=1, minutes=1), ip=OTRA_IP,
                             identidad=self.identidad(sub='sy'))
        self.assertTrue(despues['enviado'])

    # --- Quién recibe el código --------------------------------------------------------------------------------------

    def test_sin_correo_en_la_ficha_no_sale_nada_aunque_google_traiga_uno(self):
        sin = self.nueva_ficha('SIN CORREO', '6100-7001')
        resultado = self.pedir(celular='6100-7001')
        self.assertEqual((resultado['enviado'], resultado['motivo']), (False, 'sin_canal'))
        self.assertFalse(self.env['mail.mail'].search([('res_id', '=', sin.id), ('model', '=', 'res.partner')]))
        self.assertFalse(self.env['mail.mail'].search([('email_to', 'ilike', CORREO_GOOGLE)]),
                         'Nunca se manda el código al correo de la cuenta de Google de quien pide')

    def test_un_correo_sin_verificar_solo_sirve_si_es_el_que_google_acaba_de_verificar(self):
        sin_verificar = self.nueva_ficha('CORREO SIN VERIFICAR', '6100-7002', 'otro.buzon@example.com')
        self.assertEqual(self.pedir(celular='6100-7002')['motivo'], 'sin_canal',
            'Un correo sin verificar no recibe nada')
        igual = self.nueva_ficha('MISMO CORREO', '6100-7003', CORREO_GOOGLE)
        self.assertTrue(self.pedir(celular='6100-7003')['enviado'], 'Es el mismo buzón que Google verificó')
        self.assertTrue(self.correos_a(igual))
        self.assertFalse(self.correos_a(sin_verificar))

    def test_si_los_correos_a_clientes_no_salen_no_se_manda_nada(self):
        from .common import PUEDE_MANDAR  # noqa: PLC0415
        with patch(PUEDE_MANDAR, return_value=False):
            self.assertEqual(self.pedir()['motivo'], 'sin_canal')
        self.assertFalse(self.correos_a(self.ana))

    def test_el_celular_no_existe_o_es_de_dos_fichas_o_de_una_empresa_o_de_un_contacto(self):
        self.assertEqual(self.pedir(celular='6199-9999')['motivo'], 'sin_ficha')
        self.duplicar_celular(self.nueva_ficha('DUPLICADA', '6100-7099'), CELULAR)   # no se adivina cuál
        resultado = self.pedir(ahora=self.ahora + timedelta(minutes=3), ip=OTRA_IP,
                               identidad=self.identidad(sub='s2'))
        self.assertEqual(resultado['motivo'], 'sin_ficha')
        empresa = self.env['res.partner'].create({'name': 'EMPRESA SA', 'phone': '6100-7010', 'is_company': True,
                                                  'email': 'empresa@example.com'})
        contacto = self.env['res.partner'].create({'name': 'CONTACTO DE EMPRESA', 'phone': '6100-7011',
                                                   'parent_id': empresa.id, 'email': 'contacto@example.com'})
        self.assertEqual(self.pedir(celular='6100-7011', ip='198.51.100.1',
            identidad=self.identidad(sub='s3'))['motivo'],
                         'sin_ficha', 'El celular de un contacto no abre la ficha de su empresa')
        self.assertEqual(self.pedir(celular='6100-7010', ip='198.51.100.2',
            identidad=self.identidad(sub='s4'))['motivo'],
                         'no_elegible', 'Una empresa tampoco')
        self.assertTrue(contacto)

    def test_nunca_lanza_aunque_algo_falle(self):
        with patch('odoo.addons.dcasa_google.models.google.DcasaGoogle._ficha_del_celular',
            side_effect=ValueError('x')), \
                mute_logger('odoo.addons.dcasa_google.models.google'):
            self.assertEqual(self.pedir()['motivo'], 'error')

    # --- Un usuario del equipo nunca se liga
    # ----------------------------------------------------------------------------

    def test_una_ficha_con_un_usuario_del_equipo_no_recibe_codigo_ni_se_liga(self):
        interna = self.nueva_ficha('PERSONAL DEL EQUIPO', '6100-8001', 'equipo@example.com', verificado=True)
        usuario = self.usuario_de(interna, 'equipo@example.com', 'base.group_user')
        self.assertFalse(usuario._dcasa_google_apto())
        self.assertEqual(self.pedir(celular='6100-8001')['motivo'], 'no_elegible')
        self.assertFalse(self.correos_a(interna))
        with self.assertRaises(UserError):
            self.google._ligar(interna, self.identidad_, 'correo', IP, 'Chrome')
        self.assertFalse(usuario.oauth_uid, 'No se le escribió ningún oauth_uid')
        with self.assertRaises(UserError):
            self.google._codigo_de_mostrador(interna, self.env.user)

    def test_el_usuario_que_se_crea_es_solo_del_portal(self):
        usuario = self.google._ligar(self.ana, self.identidad_, 'correo', IP, 'Chrome en Linux')
        self.assertEqual(usuario.partner_id, self.ana)
        self.assertTrue(usuario.share)
        self.assertFalse(usuario._is_internal())
        self.assertEqual(usuario.group_ids, self.env.ref('base.group_portal'))
        self.assertFalse(usuario.has_group('base.group_user'))
        self.assertFalse(usuario.has_group('base.group_system'))
        self.assertTrue(usuario._dcasa_google_apto())

    def test_un_usuario_interno_con_oauth_uid_puesto_a_mano_tampoco_es_apto(self):
        interna = self.nueva_ficha('OTRA DEL EQUIPO', '6100-8002', 'equipo2@example.com')
        usuario = self.usuario_de(interna, 'equipo2@example.com', 'base.group_user')
        usuario.sudo().write({'oauth_provider_id': self.proveedor.id, 'oauth_uid': SUB})
        self.assertEqual(self.google._usuario_por_sub(SUB), usuario)
        self.assertFalse(usuario._dcasa_google_apto(), 'La entrada lo rechaza aunque coincida el sub')

    def test_una_ficha_con_dos_usuarios_no_se_adivina(self):
        self.usuario_de(self.ana, 'ana1@example.com')
        self.usuario_de(self.ana, 'ana2@example.com')
        self.assertEqual(self.pedir()['motivo'], 'no_elegible')

    def test_la_entrada_de_odoo_no_crea_ni_deja_entrar_a_nadie(self):
        for proveedor in (self.proveedor.id, 99):
            with self.assertRaises(AccessDenied):
                self.env['res.users'].sudo()._auth_oauth_signin(proveedor, {'user_id': SUB, 'email': 'x@y.com'},
                                                                 {'access_token': 'a', 'state': '{}'})
        validar = 'odoo.addons.auth_oauth.models.res_users.ResUsers._auth_oauth_validate'
        with patch(validar, return_value={'user_id': SUB, 'email': 'x@y.com'}), self.assertRaises(AccessDenied):
            self.env['res.users'].sudo().auth_oauth(self.proveedor.id, {'access_token': 'a', 'state': '{}'})

    # --- Ligar ----------------------------------------------------------------------------------------------------

    def test_ligar_crea_el_usuario_del_portal_sobre_la_ficha_y_deja_rastro_y_aviso(self):
        usuario = self.google._ligar(self.ana, self.identidad_, 'correo', IP, 'Chrome en Linux', ahora=self.ahora)
        self.assertEqual(usuario.oauth_uid, SUB)
        self.assertEqual(usuario.oauth_provider_id, self.proveedor)
        self.assertEqual(usuario.login, CORREO_GOOGLE)
        self.assertEqual(self.ana.name, 'ANA GOOGLE PÉREZ', 'La ficha no cambia de nombre ni de datos')
        self.assertEqual(self.ana.email, CORREO_FICHA)
        registro = self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual((registro.accion, registro.canal, registro.google_correo, registro.ip, registro.agente),
                         ('ligar', 'correo', CORREO_GOOGLE, IP, 'Chrome en Linux'))
        self.assertEqual(registro.user_id, usuario)
        self.assertNotIn(SUB, registro.google_sello or '', 'En el registro, un sello: no la cuenta de Google en claro')
        avisos = self.correos_a(self.ana, 'Google')
        self.assertEqual(len(avisos), 1, 'Aviso al correo de la ficha')
        self.assertIn(CORREO_FICHA, avisos.email_to)
        self.assertIn('ana.google@example.com'[:2] + '•••', avisos.body_html, 'El correo de Google va tapado')
        notas = self.ana.message_ids.filtered(lambda m: 'Google' in (m.body or ''))
        self.assertTrue(notas, 'Rastro en la ficha')
        self.assertIn(IP, notas[0].body)

    def test_ligar_a_un_usuario_de_la_tienda_que_ya_existe_lo_reusa_y_no_cambia_su_ficha(self):
        existente = self.usuario_de(self.ana, 'ana.tienda@example.com')
        usuario = self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        self.assertEqual(usuario, existente)
        self.assertEqual(usuario.login, 'ana.tienda@example.com', 'Su login no se toca')
        self.assertEqual(usuario.partner_id, self.ana)
        self.assertEqual(usuario.oauth_uid, SUB)

    def test_marca_verificado_el_correo_de_la_ficha_si_es_el_que_google_verifico(self):
        igual = self.nueva_ficha('MISMO CORREO', '6100-7003', CORREO_GOOGLE)
        self.assertFalse(igual._dcasa_correo_esta_verificado())
        self.google._ligar(igual, self.identidad_, 'correo', IP, '')
        self.assertTrue(igual._dcasa_correo_esta_verificado())
        self.google._quitar(igual, IP, '')
        distinto = self.nueva_ficha('OTRO CORREO', '6100-7004', 'distinto@example.com')
        self.google._ligar(distinto, self.identidad(sub=OTRO_SUB), 'correo', IP, '')
        self.assertFalse(distinto._dcasa_correo_esta_verificado(), 'Un correo distinto no se toca')

    def test_nunca_se_reasigna_el_usuario_de_otra_persona_ni_se_fusionan_fichas(self):
        otra = self.nueva_ficha('OTRA PERSONA', '6100-9001', 'otra.persona@example.com', verificado=True)
        usuario_otra = self.google._ligar(otra, self.identidad(sub=OTRO_SUB), 'correo', IP, '')
        # El Google de «otra» no se puede ligar a Ana: ya es de otra ficha.
        with self.assertRaises(UserError):
            self.google._ligar(self.ana, self.identidad(sub=OTRO_SUB), 'correo', IP, '')
        self.assertEqual(usuario_otra.partner_id, otra)
        self.assertFalse(self.google._usuarios_de(self.ana), 'A Ana no se le creó nada')
        self.assertTrue(self.ana.active and otra.active, 'Ninguna ficha se fusionó ni se archivó')

    def test_una_ficha_solo_se_liga_a_un_google_a_la_vez(self):
        self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        otra_cuenta = self.identidad(sub=OTRO_SUB, correo='otra.google@example.com')
        with self.assertRaises(UserError):
            self.google._ligar(self.ana, otra_cuenta, 'correo', IP, '')   # sin el paso explícito, nunca
        self.assertEqual(self.google._google_de(self.ana)[1], SUB)
        # Con el paso explícito sí; y el viejo deja de servir.
        usuario = self.google._ligar(self.ana, otra_cuenta, 'correo', IP, '', cambiar=True)
        self.assertEqual(usuario.oauth_uid, OTRO_SUB)
        self.assertFalse(self.google._usuario_por_sub(SUB), 'El Google de antes ya no entra')
        acciones = self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id)]).mapped('accion')
        self.assertEqual(sorted(acciones), ['cambiar', 'ligar'])
        avisos = self.correos_a(self.ana, 'Google')
        self.assertEqual(len(avisos), 2, 'Un aviso al ligar y otro al cambiar')

    def test_pedir_el_codigo_de_una_ficha_ya_ligada_a_otro_google_saca_un_codigo_de_cambiar(self):
        self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        resultado = self.pedir(identidad=self.identidad(sub=OTRO_SUB, correo='otra.google@example.com'), ip=OTRA_IP,
                               ahora=self.ahora + timedelta(minutes=5))
        self.assertTrue(resultado['enviado'])
        self.assertEqual(resultado['proposito'], 'cambiar')
        correo = self.correos_a(self.ana, 'código')[-1]
        self.assertIn('CAMBIAR', correo.body_html)
        self.assertEqual(self.google._google_de(self.ana)[1], SUB, 'Pedir el código no cambia nada')

    def test_el_login_no_choca_con_el_de_otra_persona(self):
        otra = self.nueva_ficha('DUEÑA DEL CORREO', '6100-9002')
        usuario_otra = self.usuario_de(otra, CORREO_GOOGLE)
        usuario = self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        self.assertNotEqual(usuario.login, CORREO_GOOGLE)
        self.assertTrue(usuario.login.startswith('google.'))
        self.assertFalse(usuario_otra.oauth_uid, 'La cuenta de la otra persona no se tocó')
        self.assertEqual(usuario_otra.partner_id, otra)

    def test_quitar_desliga_deja_rastro_y_avisa(self):
        usuario = self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        usuario.sudo().write({'oauth_access_token': 'llave'})
        self.google._quitar(self.ana, IP, 'Chrome', actor=self.env.user)
        self.assertFalse(usuario.oauth_uid)
        self.assertFalse(usuario.oauth_provider_id)
        self.assertFalse(usuario.sudo().oauth_access_token)
        self.assertFalse(self.google._usuario_por_sub(SUB))
        self.assertIn('quitar', self.env['dcasa.google.vinculo'].search([('partner_id', '=',
            self.ana.id)]).mapped('accion'))
        with self.assertRaises(UserError):
            self.google._quitar(self.ana, IP, '')

    def test_quitar_desde_la_sesion_solo_quita_el_google_de_quien_la_tiene(self):
        """El contacto de una empresa, o cualquier otro usuario, no le quita el Google a la cuenta de otra persona."""
        usuario = self.google._ligar(self.ana, self.identidad(), 'correo', IP, '')
        intruso = self.env['res.users'].create({
            'name': 'OTRO PORTAL', 'login': 'otro_portal@example.com',
            'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        with self.assertRaises(UserError):
            self.google._quitar(self.ana, IP, '', solo_usuario=intruso)
        self.assertEqual(usuario.oauth_uid, SUB, 'No se tocó')
        self.ana._dcasa_guardar_pin('482915')   # le queda otra forma de entrar
        self.google._quitar(self.ana, IP, '', solo_usuario=usuario)
        self.assertFalse(usuario.oauth_uid)

    def test_una_ficha_con_google_ligado_no_se_reclama_solo_con_el_celular(self):
        sencilla = self.env['res.partner'].create({'name': 'SENCILLA', 'phone': '6100-9801',
                                                   'email': 'sencilla@example.com'})
        self.assertFalse(sencilla._dcasa_reclamar_exige_codigo(), 'Sin historia ni Google, como siempre')
        usuario = self.usuario_de(sencilla, 'sencilla@example.com')
        self.assertFalse(sencilla._dcasa_reclamar_exige_codigo(), 'Un usuario de la tienda sin Google no cambia nada')
        usuario.sudo().write({'oauth_provider_id': self.proveedor.id, 'oauth_uid': 'cuenta-de-google'})
        self.assertTrue(sencilla._dcasa_reclamar_exige_codigo())

    def test_el_registro_no_se_edita_ni_se_borra(self):
        self.google._ligar(self.ana, self.identidad_, 'correo', IP, '')
        registro = self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id)])
        with self.assertRaises(UserError):
            registro.write({'ip': '1.1.1.1'})
        with self.assertRaises(UserError):
            registro.unlink()

    def test_el_codigo_de_la_tienda_deja_rastro_de_quien_lo_genero(self):
        vendedora = self.env['res.users'].create({
            'name': 'VENDEDORA PRUEBA', 'login': 'vendedora_google', 'group_ids': [
                Command.set([self.env.ref('base.group_user').id, self.env.ref('sales_team.group_sale_salesman').id])]})
        codigo, proposito = self.google._codigo_de_mostrador(self.ana, vendedora, self.ahora)
        self.assertEqual(proposito, 'ligar')
        self.assertRegex(codigo, r'^\d{6}$')
        registro = self.env['dcasa.google.codigo'].search([('partner_id', '=', self.ana.id)])
        self.assertEqual((registro.canal, registro.creado_por_id, registro.google_sello), ('mostrador', vendedora,
            False))
        nota = self.ana.message_ids.filtered(lambda m: 'VENDEDORA PRUEBA' in (m.body or ''))
        self.assertTrue(nota)
        self.assertNotIn(codigo, nota[0].body, 'El código no queda en la nota')
        estado, ficha, usado = self.probar(codigo)
        self.assertEqual((estado, ficha), ('ok', self.ana))
        usuario = self.google._ligar(ficha, self.identidad_, usado.canal, IP, '', actor=usado.creado_por_id)
        vinculo = self.env['dcasa.google.vinculo'].search([('partner_id', '=', self.ana.id), ('accion', '=', 'ligar')])
        self.assertEqual((vinculo.actor_id, vinculo.canal), (vendedora, 'mostrador'))
        self.assertTrue(usuario)
        # Y ya ligada, el código de la tienda es para CAMBIAR (otro código, otro paso).
        _codigo2, proposito2 = self.google._codigo_de_mostrador(self.ana, vendedora, self.ahora + timedelta(minutes=1))
        self.assertEqual(proposito2, 'cambiar')

    def test_el_codigo_de_la_tienda_exige_que_a_la_ficha_se_le_encuentre_por_su_celular(self):
        sin_celular = self.env['res.partner'].create({'name': 'SIN CELULAR'})
        with self.assertRaises(UserError):
            self.google._codigo_de_mostrador(sin_celular, self.env.user)
        self.duplicar_celular(self.nueva_ficha('IGUAL CELULAR', '6100-7098'), CELULAR)
        with self.assertRaises(UserError):
            self.google._codigo_de_mostrador(self.ana, self.env.user)

    # --- Crear una cuenta nueva ---------------------------------------------------------------------------------------

    def test_crear_una_cuenta_nueva_con_el_correo_que_google_verifico(self):
        nueva = self.identidad(sub='sub-nueva', correo='nueva.persona@example.com', nombre='  Nueva   Persona ')
        usuario = self.google._crear_cuenta(nueva, IP, 'Firefox')
        ficha = usuario.partner_id
        self.assertEqual((ficha.name, ficha.email), ('Nueva Persona', 'nueva.persona@example.com'))
        self.assertTrue(ficha._dcasa_correo_esta_verificado())
        self.assertEqual(usuario.group_ids, self.env.ref('base.group_portal'))
        self.assertTrue(usuario.share and not usuario._is_internal())
        self.assertEqual(usuario.oauth_uid, 'sub-nueva')
        self.assertFalse(ficha.dcasa_socio_codigo, 'Todavía no es socio: se hace desde Mi cuenta')
        registro = self.env['dcasa.google.vinculo'].search([('partner_id', '=', ficha.id)])
        self.assertEqual((registro.accion, registro.ip), ('crear', IP))

    def test_no_se_crea_una_cuenta_si_ese_correo_ya_es_de_una_ficha(self):
        con_correo = self.identidad(sub='sub-dos', correo=CORREO_FICHA)
        antes = self.env['res.partner'].search_count([])
        with self.assertRaises(UserError):
            self.google._crear_cuenta(con_correo, IP, '')
        self.assertEqual(self.env['res.partner'].search_count([]), antes, 'No se creó otra ficha')
        self.assertFalse(self.env['res.users'].search([('oauth_uid', '=', 'sub-dos')]))

    def test_sin_nombre_de_google_usa_el_de_antes_de_la_arroba_y_lo_raro_se_recorta(self):
        usuario = self.google._crear_cuenta(self.identidad(sub='s-x', correo='sin.nombre@example.com', nombre=''),
            IP, '')
        self.assertEqual(usuario.partner_id.name, 'sin.nombre')
        largo = self.google._crear_cuenta(self.identidad(sub='s-y', correo='largo@example.com', nombre='A' * 400),
            IP, '')
        self.assertEqual(len(largo.partner_id.name), 100)

    # --- Volverse socio
    # ---------------------------------------------------------------------------------------------------

    def test_quien_entro_con_google_y_no_tiene_celular_lo_escribe_para_hacerse_socio(self):
        usuario = self.google._crear_cuenta(self.identidad(sub='s-socio', correo='quiere.socio@example.com'), IP, '')
        self.assertEqual(self.google._celular_para_socio(usuario, 'abc', IP), 'invalido')
        self.assertEqual(self.google._celular_para_socio(usuario, CELULAR, IP), 'ya_esta',
            'Ese celular ya es de la ficha de Ana')
        self.assertFalse(usuario.partner_id.phone)
        self.assertEqual(self.google._celular_para_socio(usuario, '6100-9500', IP), 'ok')
        self.assertEqual(R_celular(usuario.partner_id.phone), '61009500')
        self.assertEqual(self.google._celular_para_socio(usuario, '6100-9501', IP), 'ya_tiene', 'Ya tiene celular')

    def test_el_celular_para_hacerse_socio_tiene_tope(self):
        usuario = self.google._crear_cuenta(self.identidad(sub='s-tope', correo='tope@example.com'), IP, '')
        for n in range(5):
            self.nueva_ficha(f'YA ESTA {n}', f'6100-92{n:02d}')
        resultados = [self.google._celular_para_socio(usuario, f'6100-92{n:02d}', IP, self.ahora) for n in range(5)]
        self.assertEqual(resultados, ['ya_esta'] * 5, 'Un celular de otra ficha no se toma')
        self.assertEqual(self.google._celular_para_socio(usuario, '6100-9299', IP, self.ahora), 'tope')
        self.assertFalse(usuario.partner_id.phone)
        sin_google = self.env['res.users'].create({'name': 'Sin Google', 'login': 'sin_google@example.com',
                                                   'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        self.assertEqual(self.google._celular_para_socio(sin_google, '6100-9600', IP), 'invalido',
                         'Solo quien tiene un Google ligado')

    def test_la_limpieza_borra_lo_viejo(self):
        Freno = self.env['dcasa.google.freno']
        viejo = Freno.create({'clave': 'x', 'accion': 'error', 'momento': fields.Datetime.now() - timedelta(days=3)})
        reciente = Freno.create({'clave': 'y', 'accion': 'error', 'momento': fields.Datetime.now()})
        Freno._cron_limpiar()
        self.assertFalse(viejo.exists())
        self.assertTrue(reciente.exists())


def R_celular(valor):
    return ''.join(c for c in (valor or '') if c.isdigit())[-8:]

