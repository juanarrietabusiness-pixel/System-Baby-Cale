"""Avisos push de «Mis entregas»: un aviso por cada oferta nueva, solo con la zona, a los celulares de los choferes
activos; nada sale sin las claves VAPID; un aviso que falla no impide que el pedido quede disponible; los celulares
caducados (404 y 410) se olvidan. **Jamás sale un push real**: lo único que toca la red (``models.push._post``) se
reemplaza en cada prueba y, sin reemplazarlo, falla a propósito."""
import io
import json
import os
import re
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from PIL import Image

from odoo.addons.dcasa_choferes.controllers import push as ruta_push
from odoo.addons.dcasa_choferes.models import push as modelo_push
from odoo.exceptions import AccessError, UserError
from odoo.tests import BaseCase, HttpCase, tagged
from odoo.tools import mute_logger

from ..motor import push as P
from .common import CELULAR_LUIS, CELULAR_MARIO, PIN, ChoferesComun

SUJETO = 'mailto:avisos@ejemplo.invalid'
LOG = 'odoo.addons.dcasa_choferes.models.push'
ENVIO_REAL = modelo_push._post      # el de verdad, antes de que ninguna prueba lo reemplace


def base64url(datos):
    return P.bytes_a_base64url(datos)


class CelularDePrueba:
    """Un celular inventado: su par de claves P-256 y su secreto, como los entrega un navegador al suscribirse."""

    contador = 0

    def __init__(self, servicio='https://fcm.googleapis.com/fcm/send/'):
        CelularDePrueba.contador += 1
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.publica = self.privada.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.secreto = os.urandom(16)
        self.endpoint = f'{servicio}celular-inventado-{CelularDePrueba.contador}'
        self.p256dh = base64url(self.publica)
        self.auth = base64url(self.secreto)

    def descifrar(self, cuerpo):
        """El mensaje en claro (RFC 8291: aes128gcm), como lo haría el navegador con sus llaves."""
        sal, largo_id = cuerpo[:16], cuerpo[20]
        llave_servidor = cuerpo[21:21 + largo_id]
        cifrado = cuerpo[21 + largo_id:]
        compartido = self.privada.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), llave_servidor))
        secreto = HKDF(hashes.SHA256(), 32, self.secreto, b'WebPush: info\x00' + self.publica + llave_servidor
                       ).derive(compartido)
        llave = HKDF(hashes.SHA256(), 16, sal, b'Content-Encoding: aes128gcm\x00').derive(secreto)
        nonce = HKDF(hashes.SHA256(), 12, sal, b'Content-Encoding: nonce\x00').derive(secreto)
        claro = AESGCM(llave).decrypt(nonce, cifrado, None)
        return claro.rstrip(b'\x00')[:-1]          # se quita el relleno y el delimitador final


class RedFalsa:
    """El reemplazo de ``models.push._post``: anota cada envío y contesta lo que se le diga (201 si no se dice)."""

    def __init__(self, respuestas=None, falla=()):
        self.envios = []
        self.respuestas = respuestas or {}
        self.falla = set(falla)

    def __call__(self, endpoint, cabeceras, cuerpo):
        self.envios.append((endpoint, cabeceras, cuerpo))
        if endpoint in self.falla:
            raise ConnectionError('sin red (de mentira)')
        return self.respuestas.get(endpoint, 201)

    def a(self, celular):
        return [e for e in self.envios if e[0] == celular.endpoint]


@tagged('post_install', '-at_install')
class TestReglasDelPush(BaseCase):
    """Las reglas solas (Python puro): claves, direcciones aceptadas, qué dice el aviso y qué hacer con la respuesta."""

    def setUp(self):
        super().setUp()
        self.privada, self.publica = P.generar_claves()
        self.entorno = {P.VAR_PUBLICA: self.publica, P.VAR_PRIVADA: self.privada, P.VAR_SUJETO: SUJETO}

    def test_las_claves_vapid_se_leen_del_entorno_y_deben_ser_un_par(self):
        vapid, motivo = P.leer_vapid(self.entorno)
        self.assertEqual((vapid.publica, vapid.privada, vapid.sujeto, motivo), (self.publica, self.privada, SUJETO, ''))
        self.assertEqual(P.leer_vapid({}), (None, 'faltan'), 'sin variables: apagado y sin ruido')
        self.assertEqual(P.leer_vapid({P.VAR_PUBLICA: '  ', P.VAR_PRIVADA: '', P.VAR_SUJETO: ''}), (None, 'faltan'))
        for falta in (P.VAR_PUBLICA, P.VAR_PRIVADA, P.VAR_SUJETO):
            with self.subTest(falta=falta):
                self.assertEqual(P.leer_vapid({k: v for k, v in self.entorno.items() if k != falta}),
                                 (None, 'incompleto'))
        otra_privada, otra_publica = P.generar_claves()
        self.assertEqual(P.leer_vapid(dict(self.entorno, **{P.VAR_PUBLICA: otra_publica}))[1], 'claves',
                         'una pública que no es la de esa privada no sirve: el servicio de aviso la rechazaría')
        for mala in ('no es base64!', base64url(b'corta'), self.publica):
            with self.subTest(privada=mala[:12]):
                self.assertEqual(P.leer_vapid(dict(self.entorno, **{P.VAR_PRIVADA: mala}))[1], 'claves')
        self.assertEqual(P.leer_vapid(dict(self.entorno, **{P.VAR_PUBLICA: self.privada}))[1], 'claves')

    def test_el_sujeto_es_un_correo_o_una_direccion_https(self):
        for bueno in ('mailto:a@b.co', 'https://dcasapty.com/contacto', SUJETO):
            self.assertTrue(P.sujeto_valido(bueno), bueno)
        for malo in ('', 'a@b.co', 'mailto:', 'mailto:a@b', 'mailto:a@b@c.co', 'http://ejemplo.invalid', 'https://',
                     'mailto:a b@c.co', 'mailto:a@b.co\n', None, 5):
            self.assertFalse(P.sujeto_valido(malo), repr(malo))
        self.assertEqual(P.leer_vapid(dict(self.entorno, **{P.VAR_SUJETO: 'info@ejemplo.invalid'}))[1], 'sujeto')

    def test_solo_se_aceptan_las_direcciones_de_los_servicios_de_aviso(self):
        for bueno in ('https://fcm.googleapis.com/fcm/send/abc', 'https://updates.push.services.mozilla.com/wpush/v2/x',
                      'https://web.push.apple.com/QAbc', 'https://eu.push.apple.com/x', 'https://x.notify.windows.com/w/?t=1',
                      'https://fcm.googleapis.com:443/fcm/send/abc'):
            self.assertTrue(P.endpoint_valido(bueno), bueno)
        for malo in (
                'http://fcm.googleapis.com/fcm/send/abc',                 # sin https
                'https://evil.example/fcm/send/abc', 'https://fcm.googleapis.com.evil.example/x',
                'https://fcm.googleapis.com@evil.example/x',               # el «usuario» engaña a quien lee a ojo
                'https://evil.example\\@fcm.googleapis.com/x', 'https://fcm.googleapis.com:8443/x',
                'https://127.0.0.1/x', 'https://localhost/x', 'https://169.254.169.254/latest/meta-data',
                'https://[::1]/x', 'https://notify.windows.com.evil.example/x', 'https://push.apple.com.evil.example/x',
                'https://fcm.googleapis.com/x y', 'https://fcm.googleapis.com/x\n', 'https://fcm.googleapis.com/x#a',
                'https://fcm.googleapis.com/' + 'a' * P.MAX_ENDPOINT, '', None, 5, ['https://fcm.googleapis.com/x'],
                'ftp://fcm.googleapis.com/x', 'https://fcm.googleapis.com/ñ'):
            self.assertFalse(P.endpoint_valido(malo), repr(malo)[:80])

    def test_la_suscripcion_trae_llave_valida_y_secreto_de_16_bytes(self):
        celular = CelularDePrueba()
        self.assertIsNone(P.suscripcion_invalida(celular.endpoint, celular.p256dh, celular.auth))
        self.assertIsNone(P.suscripcion_invalida(celular.endpoint, celular.p256dh + '==', celular.auth + '=='),
                          'con o sin relleno es lo mismo')
        self.assertEqual(P.suscripcion_invalida('https://evil.example/x', celular.p256dh, celular.auth), 'endpoint')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, '', celular.auth), 'p256dh')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, base64url(b'\x04' + os.urandom(64)), celular.auth),
                         'p256dh', 'un punto que no está en la curva no sirve')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, base64url(b'\x02' + celular.publica[1:]),
                                                celular.auth), 'p256dh', 'solo el formato sin comprimir')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, celular.p256dh, base64url(b'corto')), 'auth')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, celular.p256dh, '!!!'), 'auth')
        self.assertEqual(P.suscripcion_invalida(celular.endpoint, 5, None), 'p256dh')

    def test_el_aviso_solo_dice_la_zona_y_que_hacer(self):
        aviso = P.aviso_de_oferta('Barrio Colón, La Chorrera', tag='oferta-7')
        self.assertEqual(set(aviso), {'titulo', 'cuerpo', 'url', 'tag'})
        self.assertEqual(aviso['cuerpo'], 'Hay un pedido nuevo en Barrio Colón, La Chorrera. Ábrelo y tómalo si puedes '
                                          'llevarlo.')
        self.assertEqual((aviso['url'], aviso['tag']), ('/choferes', 'oferta-7'), 'tocarlo abre /choferes')
        self.assertEqual(P.aviso_de_oferta('')['cuerpo'], 'Hay un pedido nuevo. Ábrelo y tómalo si puedes llevarlo.')
        self.assertEqual(P.aviso_de_oferta(None)['cuerpo'], P.aviso_de_oferta('  ')['cuerpo'])
        self.assertIn('en Zona uno', P.aviso_de_oferta('  Zona \n uno ')['cuerpo'], 'sin saltos ni espacios de más')
        self.assertLessEqual(len(P.aviso_de_oferta('x' * 500)['cuerpo']), P.MAX_ZONA + 60)

    def test_que_hacer_con_la_respuesta_del_servicio_de_aviso(self):
        for estado in (200, 201, 202):
            self.assertEqual(P.clasificar_respuesta(estado), 'ok')
        for estado in (404, 410):
            self.assertEqual(P.clasificar_respuesta(estado), 'caducada')
        for estado in (400, 401, 403):
            self.assertEqual(P.clasificar_respuesta(estado), 'rechazada')
        for estado in (413, 429, 500, 502, 503, 301, 0):
            self.assertEqual(P.clasificar_respuesta(estado), 'reintentable', estado)


class PushComun(ChoferesComun):
    """Choferes con celulares inventados, claves VAPID de mentira en el entorno y la red reemplazada."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.privada_vapid, cls.publica_vapid = P.generar_claves()
        cls.startClassPatcher(patch.dict(os.environ, {
            P.VAR_PUBLICA: cls.publica_vapid, P.VAR_PRIVADA: cls.privada_vapid, P.VAR_SUJETO: SUJETO}))

    def setUp(self):
        super().setUp()
        self.Push = self.env['dcasa.chofer.push']
        self.Cola = self.env['dcasa.chofer.push.cola']
        self.red = RedFalsa()
        parche = patch.object(modelo_push, '_post', self.red)
        parche.start()
        self.addCleanup(parche.stop)

    def celular(self, chofer, **extra):
        celular = CelularDePrueba(**extra)
        celular.registro = self.Push._registrar(chofer, celular.endpoint, celular.p256dh, celular.auth)
        return celular

    def oferta_unica(self, salida=None):
        """La entrega de ese pedido, disponible, y SOLO su oferta en la cola (el otro pedido listo de Bodega, el del
        flete, también queda disponible y encola la suya: aquí no estorba)."""
        entrega = self.disponible(salida)
        self.en_cola().filtered(lambda fila: fila.entrega_id != entrega).unlink()
        return entrega

    def en_cola(self, entrega=None):
        dominio = [('entrega_id', '=', entrega.id)] if entrega else []
        return self.Cola.sudo().search(dominio)

    def cuantos(self, chofer):
        chofer.invalidate_recordset(['avisos_celulares'])
        return chofer.avisos_celulares

    def avisos_a(self, celular):
        return [json.loads(celular.descifrar(cuerpo)) for _, _, cuerpo in self.red.a(celular)]


@tagged('post_install', '-at_install')
class TestCelularesDelChofer(PushComun):

    def test_registrar_guarda_el_celular_ligado_a_la_ficha_del_chofer(self):
        celular = self.celular(self.luis)
        registro = celular.registro
        self.assertEqual((registro.chofer_id, registro.endpoint, registro.fallos), (self.luis, celular.endpoint, 0))
        self.assertEqual(self.cuantos(self.luis), 1)
        self.assertEqual(self.cuantos(self.mario), 0)

    def test_registrar_dos_veces_el_mismo_celular_deja_uno_y_un_telefono_compartido_avisa_al_ultimo(self):
        celular = self.celular(self.luis)
        otra_vez = self.Push._registrar(self.mario, celular.endpoint, celular.p256dh, celular.auth)
        self.assertEqual(otra_vez, celular.registro, 'es el mismo celular, no uno nuevo')
        self.assertEqual(otra_vez.chofer_id, self.mario)
        self.assertEqual(self.Push.sudo().search_count([('endpoint', '=', celular.endpoint)]), 1)
        self.assertEqual((self.cuantos(self.luis), self.cuantos(self.mario)), (0, 1))

    def test_un_chofer_tiene_a_lo_mas_cinco_celulares_y_se_cae_el_mas_viejo(self):
        celulares = [self.celular(self.luis) for _ in range(P.MAX_DISPOSITIVOS_POR_CHOFER + 1)]
        self.assertEqual(self.cuantos(self.luis), P.MAX_DISPOSITIVOS_POR_CHOFER)
        self.assertFalse(celulares[0].registro.exists(), 'el más viejo se cayó')
        self.assertTrue(celulares[-1].registro.exists())

    def test_una_suscripcion_que_no_sirve_no_se_guarda(self):
        celular = CelularDePrueba()
        for endpoint, p256dh, auth in (('https://evil.example/x', celular.p256dh, celular.auth),
                                       (celular.endpoint, 'x', celular.auth), (celular.endpoint, celular.p256dh, '')):
            with self.subTest(endpoint=endpoint[:30]), self.assertRaises(UserError):
                self.Push._registrar(self.luis, endpoint, p256dh, auth)
        self.assertEqual(self.cuantos(self.luis), 0)

    def test_quitar_solo_quita_el_de_uno_mismo(self):
        celular = self.celular(self.luis)
        self.assertEqual(self.Push._quitar(self.mario, celular.endpoint), 0, 'el celular de Luis no es de Mario')
        self.assertTrue(celular.registro.exists())
        self.assertEqual(self.Push._quitar(self.luis, celular.endpoint), 1)
        self.assertFalse(celular.registro.exists())
        self.assertEqual(self.Push._quitar(self.luis, celular.endpoint), 0)

    def test_nadie_lee_los_celulares_menos_un_administrador_y_gerencia_solo_ve_cuantos(self):
        self.celular(self.luis)
        for usuario in (self.ger, self.zona, self.vend, self.bodeguero):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.Push.with_user(usuario).search([])
            with self.assertRaises(AccessError):
                self.Cola.with_user(usuario).search([])
        self.luis.invalidate_recordset(['avisos_celulares'])
        self.assertEqual(self.luis.with_user(self.ger).avisos_celulares, 1, 'Gerencia ve cuántos, nada más')
        formulario = self.env['dcasa.chofer'].with_user(self.ger).get_view(view_type='form')['arch']
        self.assertIn('avisos_celulares', formulario)
        self.assertNotIn('p256dh', formulario)
        self.assertNotIn('endpoint', formulario)

    def test_el_cron_existe_y_corre_el_envio(self):
        cron = self.env.ref('dcasa_choferes.cron_choferes_push')
        self.assertEqual((cron.model_id.model, cron.code.strip(), cron.active),
                         ('dcasa.chofer.push', 'model._cron_enviar()', True))
        self.assertEqual(self.Push._cron_enviar(), 0, 'sin nada en la cola no manda nada')
        self.assertFalse(self.red.envios)

    def test_una_prueba_no_puede_mandar_un_push_real(self):
        with self.assertRaisesRegex(RuntimeError, 'push real'):
            ENVIO_REAL('https://fcm.googleapis.com/fcm/send/x', {}, b'')


@tagged('post_install', '-at_install')
class TestOfertasNuevasYCola(PushComun):
    """Cada oferta nueva escribe UNA fila en la cola, en la misma transacción que el cambio de estado."""

    def setUp(self):
        super().setUp()
        self.celular_mario = self.celular(self.mario)

    def test_cada_oferta_nueva_deja_una_fila_y_lo_que_no_es_oferta_no(self):
        entrega = self.disponible()                                    # nace disponible: oferta 1
        self.assertEqual(len(self.en_cola(entrega)), 1)
        self.sincronizar()
        self.assertEqual(len(self.en_cola(entrega)), 1, 'la misma oferta no avisa dos veces')
        entrega._tomar(self.luis)                                      # tomarla no es una oferta
        self.assertEqual(len(self.en_cola(entrega)), 1)
        entrega._soltar('la dejó', origen='chofer')                    # soltarla sí: oferta 2
        self.assertEqual(len(self.en_cola(entrega)), 2)
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', 'nadie abrió')         # cerrar tampoco
        self.assertEqual(len(self.en_cola(entrega)), 2)
        entrega.with_user(self.ger)._reofrecer('otro intento')         # volver a ofrecerla: oferta 3
        self.assertEqual(len(self.en_cola(entrega)), 3)
        self.assertEqual(entrega.estado, 'disponible')

    def test_dejar_de_estar_lista_y_volver_a_estarlo_es_una_oferta_nueva(self):
        entrega = self.disponible()
        self.en_cola().unlink()
        entrega._transicion('pendiente', 'disponible', tipo='espera', origen='sistema')
        self.assertFalse(self.en_cola(), 'volver a «esperando» no avisa nada')
        self.sincronizar()                                             # vuelve a estar lista: pendiente → disponible
        self.assertEqual(entrega.estado, 'disponible')
        self.assertEqual(len(self.en_cola(entrega)), 1)

    def test_el_aviso_a_bodega_de_pedido_sin_tomar_no_es_una_oferta(self):
        entrega = self.disponible()
        self.en_cola().unlink()
        entrega.sudo().write({'disponible_desde': entrega.disponible_desde.replace(year=2020)})
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega)
        self.assertEqual([e.tipo for e in entrega.evento_ids][-1], 'sin_tomar')
        self.assertFalse(self.en_cola(), 'ese aviso es para Bodega y es de «disponible» a «disponible»')

    def test_quien_suelta_el_pedido_no_recibe_el_aviso_de_lo_que_acaba_de_dejar(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.en_cola().unlink()
        entrega._soltar('la dejó', origen='chofer')
        self.assertEqual(self.en_cola(entrega).excluir_chofer_id, self.luis)

    def test_sin_las_claves_no_se_encola_nada_y_el_pedido_queda_disponible_igual(self):
        with patch.dict(os.environ, {}, clear=False):
            for variable in (P.VAR_PUBLICA, P.VAR_PRIVADA, P.VAR_SUJETO):
                os.environ.pop(variable, None)
            self.assertIsNone(self.Push._vapid())
            entrega = self.disponible()
            self.assertEqual(entrega.estado, 'disponible')
            self.assertFalse(self.en_cola())

    def test_con_claves_que_no_son_un_par_tampoco(self):
        with patch.dict(os.environ, {P.VAR_PUBLICA: P.generar_claves()[1]}):
            self.assertIsNone(self.Push._vapid())
            self.disponible()
            self.assertFalse(self.en_cola())

    def test_sin_celulares_registrados_no_se_encola_nada(self):
        self.Push._quitar(self.mario, self.celular_mario.endpoint)
        entrega = self.disponible()
        self.assertFalse(self.en_cola())
        self.assertEqual(entrega.estado, 'disponible')

    def test_un_fallo_al_encolar_no_impide_que_el_pedido_quede_disponible(self):
        with patch.object(type(self.Cola), 'create', side_effect=ValueError('se cayó la cola')), mute_logger(LOG):
            entrega = self.disponible()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertEqual(self.libro(entrega), [('ofrece', False, 'disponible', 'sistema')])
        self.assertFalse(self.en_cola())

    def test_un_fallo_del_despertador_tampoco_lo_impide(self):
        with patch.object(type(self.env['ir.cron']), '_trigger', side_effect=ValueError('sin despertador')), \
                mute_logger(LOG):
            entrega = self.disponible()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(self.en_cola(), 'el savepoint deshace la fila: ni medio aviso')

    def test_al_encolar_se_toca_el_despertador_del_cron(self):
        antes = self.env['ir.cron.trigger'].sudo().search_count([])
        self.disponible()
        cron = self.env.ref('dcasa_choferes.cron_choferes_push')
        self.assertGreater(self.env['ir.cron.trigger'].sudo().search_count([('cron_id', '=', cron.id)]), 0)
        self.assertGreater(self.env['ir.cron.trigger'].sudo().search_count([]), antes)

    def test_el_camino_de_los_estados_no_cambia_con_o_sin_avisos(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(entrega.estado, 'entregada')
        self.assertEqual([e.tipo for e in entrega.evento_ids], ['ofrece', 'toma', 'entrega'])


@tagged('post_install', '-at_install')
class TestEnvioDeLosAvisos(PushComun):

    def setUp(self):
        super().setUp()
        self.celular_luis = self.celular(self.luis)
        self.celular_mario = self.celular(self.mario)

    def test_un_aviso_a_cada_celular_solo_con_la_zona(self):
        entrega = self.oferta_unica()
        self.assertEqual(self.Push._cron_enviar(), 2)
        self.assertFalse(self.en_cola(), 'la cola quedó vacía')
        for celular in (self.celular_luis, self.celular_mario):
            with self.subTest(celular.endpoint):
                (aviso,) = self.avisos_a(celular)
                self.assertEqual(aviso['titulo'], P.TITULO)
                self.assertEqual(
                    aviso['cuerpo'],
                    f'Hay un pedido nuevo en {entrega._zona_txt()}. Ábrelo y tómalo si puedes llevarlo.')
                self.assertEqual(aviso['url'], '/choferes')
                self.assertTrue(celular.registro.ultimo_aviso_el)
        self.assertIn('Barrio Inventado', self.avisos_a(self.celular_luis)[0]['cuerpo'])

    def test_el_aviso_no_lleva_nombre_direccion_telefono_ni_dinero(self):
        self.oferta_unica()
        self.Push._cron_enviar()
        prohibido = dict(self.sentinelas_de_dinero_y_venta())
        cliente = self.cliente_envio
        prohibido.update({'teléfono': '6000', 'nombre de pila': 'PRUEBA', 'referencia': 'Casa verde',
                          'recibe': 'Rosa', 'respaldo': '6000-9999',
                          'dirección': cliente.street or 'sin-calle-inventada',
                          'chofer Luis': 'Luis', 'chofer Mario': 'Mario'})
        for celular in (self.celular_luis, self.celular_mario):
            for _, _, cuerpo in self.red.a(celular):
                claro = celular.descifrar(cuerpo).decode()
                for que, texto in prohibido.items():
                    with self.subTest(que=que):
                        self.assertNotIn(texto, claro)
                self.assertNotRegex(claro, r'\d{4}-\d{4}|\$|ENT-\d|S\d{5}',
                                    'ni números de teléfono, dinero ni de pedido')

    def test_lo_que_sale_a_la_red_es_un_push_firmado_con_vapid_y_cifrado(self):
        self.oferta_unica()
        self.Push._cron_enviar()
        endpoint, cabeceras, cuerpo = self.red.a(self.celular_luis)[0]
        self.assertEqual(endpoint, self.celular_luis.endpoint)
        self.assertEqual(cabeceras['Content-Encoding'], 'aes128gcm')
        self.assertEqual((cabeceras['TTL'], cabeceras['Urgency']), (str(P.TTL_SEGUNDOS), 'high'))
        ficha, llave = re.fullmatch(r'vapid t=([\w.-]+), k=([\w-]+)', cabeceras['Authorization']).groups()
        self.assertEqual(llave, self.publica_vapid)
        encabezado, reclamos, firma = ficha.split('.')
        publica = ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), P.base64url_a_bytes(self.publica_vapid))
        bruta = P.base64url_a_bytes(firma)
        publica.verify(utils.encode_dss_signature(int.from_bytes(bruta[:32], 'big'), int.from_bytes(bruta[32:], 'big')),
                       f'{encabezado}.{reclamos}'.encode(), ec.ECDSA(hashes.SHA256()))   # sin error = firma buena
        datos = json.loads(P.base64url_a_bytes(reclamos))
        self.assertEqual((datos['aud'], datos['sub']), ('https://fcm.googleapis.com', SUJETO))
        self.assertNotIn(self.celular_luis.p256dh.encode(), cuerpo)
        self.assertNotIn(b'pedido nuevo', cuerpo, 'viaja cifrado')

    def test_a_quien_solto_el_pedido_no_se_le_avisa_y_al_resto_si(self):
        entrega = self.oferta_unica()
        entrega._tomar(self.luis)
        self.en_cola().unlink()
        entrega._soltar('la dejó', origen='chofer')
        self.assertEqual(self.Push._cron_enviar(), 1)
        self.assertFalse(self.red.a(self.celular_luis))
        self.assertEqual(len(self.red.a(self.celular_mario)), 1)

    def test_no_se_avisa_a_un_chofer_suspendido_ni_archivado_ni_sin_pin(self):
        self.mario.sudo().write({'estado': 'suspendido'})
        self.oferta_unica()
        self.Push._cron_enviar()
        self.assertFalse(self.red.a(self.celular_mario))
        self.assertEqual(len(self.red.a(self.celular_luis)), 1)
        for cambio, nombre in (({'active': False}, 'archivado'), ({'pin_hash': False}, 'sin PIN')):
            with self.subTest(nombre):
                self.red.envios.clear()
                self.luis.sudo().write(cambio)
                self.Cola.sudo().create({'entrega_id': self.entrega_de(self.entrega_envio).id})
                self.Push._cron_enviar()
                self.assertFalse(self.red.envios)

    def test_si_ya_la_tomaron_no_se_avisa(self):
        entrega = self.oferta_unica()
        entrega._tomar(self.luis)
        self.assertEqual(self.Push._cron_enviar(), 0)
        self.assertFalse(self.red.envios)
        self.assertFalse(self.en_cola(), 'la fila se gasta igual: no se queda esperando')

    def test_un_aviso_viejo_se_descarta(self):
        entrega = self.oferta_unica()
        self.env.cr.execute("UPDATE dcasa_chofer_push_cola SET create_date = create_date - interval '1 hour'")
        self.Cola.invalidate_model()
        self.assertEqual(self.Push._cron_enviar(), 0)
        self.assertFalse(self.red.envios)
        self.assertFalse(self.en_cola(entrega))

    def test_apagado_vacia_la_cola_y_no_manda_nada(self):
        self.oferta_unica()
        for variable in (P.VAR_PUBLICA, P.VAR_PRIVADA, P.VAR_SUJETO):
            self.addCleanup(os.environ.__setitem__, variable, os.environ[variable])
            del os.environ[variable]
        self.assertEqual(self.Push._cron_enviar(), 0)
        self.assertFalse(self.red.envios)
        self.assertFalse(self.en_cola())

    def test_una_oferta_por_aviso_dos_ofertas_dos_avisos(self):
        entrega = self.oferta_unica()
        entrega._tomar(self.luis)
        entrega._soltar('la dejó', origen='sistema')           # sin chofer excluido: sistema
        self.Push._cron_enviar()
        avisos = self.avisos_a(self.celular_mario)
        self.assertEqual(len(avisos), 2)
        self.assertEqual(len({a['tag'] for a in avisos}), 2, 'cada oferta con su propia etiqueta: dos avisos distintos')

    def test_un_celular_caducado_se_olvida_con_404_y_con_410(self):
        for estado in (404, 410):
            with self.subTest(estado):
                celular = self.celular(self.luis)
                self.red.respuestas[celular.endpoint] = estado
                vapid = self.Push._vapid()
                resultado = celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid)
                self.assertEqual(resultado, 'caducada')
                self.assertFalse(celular.registro.exists())

    def test_un_celular_que_rechaza_tres_veces_seguidas_se_olvida(self):
        celular = self.celular(self.luis)
        self.red.respuestas[celular.endpoint] = 403
        vapid = self.Push._vapid()
        for esperado in (1, 2):
            self.assertEqual(celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid), 'rechazada')
            self.assertEqual(celular.registro.fallos, esperado)
        celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid)
        self.assertFalse(celular.registro.exists())

    def test_un_exito_borra_los_rechazos_y_un_fallo_pasajero_no_castiga(self):
        celular = self.celular(self.luis)
        vapid = self.Push._vapid()
        self.red.respuestas[celular.endpoint] = 403
        celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid)
        self.assertEqual(celular.registro.fallos, 1)
        self.red.respuestas[celular.endpoint] = 503
        self.assertEqual(celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid), 'reintentable')
        self.assertEqual(celular.registro.fallos, 1, 'un 503 no suma ni resta')
        self.red.respuestas[celular.endpoint] = 201
        self.assertEqual(celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), vapid), 'ok')
        self.assertEqual(celular.registro.fallos, 0)

    def test_un_celular_que_falla_no_frena_a_los_demas(self):
        self.red.falla.add(self.celular_luis.endpoint)
        self.oferta_unica()
        with mute_logger(LOG):
            enviados = self.Push._cron_enviar()
        self.assertEqual(enviados, 1)
        self.assertEqual(len(self.red.a(self.celular_mario)), 1)
        self.assertTrue(self.celular_luis.registro.exists(), 'un fallo de red no borra el celular')

    def test_una_direccion_que_no_es_de_un_servicio_de_aviso_no_recibe_ni_un_paquete(self):
        celular = self.celular(self.luis)
        celular.registro.sudo().write({'endpoint': 'https://169.254.169.254/latest'})     # (a la fuerza, por la base)
        self.assertEqual(celular.registro._enviar_a_este(P.aviso_de_oferta('Zona'), self.Push._vapid()), 'error')
        self.assertFalse(self.red.envios, 'ni un paquete a esa dirección')


@tagged('post_install', '-at_install')
class TestRutasDeLosAvisos(PushComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.celular_luis = CelularDePrueba()

    # -- ayudas -----------------------------------------------------------------------------------------------------

    def entrar(self, celular=CELULAR_LUIS):
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': celular, 'pin': PIN},
                      allow_redirects=False)

    def token(self):
        return self.csrf_de(self.url_open('/choferes/cuenta').text)       # «Cuenta» trae el formulario de «Salir»

    def suscribir(self, celular=None, token=None, ruta='/choferes/avisos/suscribir', **extra):
        celular = celular or self.celular_luis
        datos = {'csrf_token': token or self.token(), 'endpoint': celular.endpoint, 'p256dh': celular.p256dh,
                 'auth': celular.auth}
        datos.update(extra)
        return self.url_open(ruta, data=datos, allow_redirects=False)

    # -- la pantalla ------------------------------------------------------------------------------------------------

    def test_la_pantalla_de_avisos_tiene_su_script_y_su_politica(self):
        self.entrar()
        respuesta = self.url_open('/choferes/avisos', allow_redirects=False)
        self.assertEqual(respuesta.status_code, 200)
        csp = respuesta.headers['Content-Security-Policy']
        for parte in ("default-src 'none'", "script-src 'self'", "manifest-src 'self'", "worker-src 'self'",
                      "connect-src 'self'", "frame-ancestors 'none'"):
            self.assertIn(parte, csp)
        self.assertRegex(csp, r"style-src 'nonce-[\w-]+'")
        self.assertNotIn("'unsafe-inline'", csp)
        self.assertNotIn('unsafe-eval', csp)
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-store')
        html = respuesta.text
        self.assertIn('<script src="/choferes/avisos.js" defer="defer"></script>', html)
        self.assertNotRegex(html, r'<script(?![^>]*\bsrc=)', 'ni un script dentro de la página')
        self.assertIn('rel="manifest" href="/choferes/manifest.webmanifest"', html)
        self.assertIn(f'data-clave="{self.publica_vapid}"', html)
        self.assertNotIn(self.privada_vapid, html)
        self.assertNotIn('style="', html)
        self.assertIn('Activar avisos', html)
        self.assertIn('iPhone (Safari)', html)

    def test_sin_las_claves_la_pantalla_lo_dice_y_no_da_clave(self):
        self.entrar()
        with patch.dict(os.environ, {P.VAR_PRIVADA: ''}):
            html = self.url_open('/choferes/avisos').text
        self.assertNotIn('data-clave', html)
        self.assertIn('todavía no están encendidos', html)
        self.assertNotIn(self.publica_vapid, html)

    def test_sin_sesion_o_con_pin_temporal_no_se_abre(self):
        self.opener.cookies.clear()
        respuesta = self.url_open('/choferes/avisos', allow_redirects=False)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes'))
        self.entrar()
        self.luis.sudo().write({'pin_temporal': True})
        respuesta = self.url_open('/choferes/avisos', allow_redirects=False)
        self.assertEqual((respuesta.status_code, respuesta.headers['Location']), (303, '/choferes/pin'))

    def test_las_demas_pantallas_siguen_sin_script_y_traen_el_enlace_a_avisos(self):
        self.entrar()
        # Desde el rediseño del 23 dic 2026 a «Avisos» se llega por la pestaña «Cuenta», que está en todas las
        # pantallas (antes era un enlace al pie de cada una).
        for ruta in ('/choferes/disponibles', '/choferes/mias', '/choferes/ruta', '/choferes/historial',
                     '/choferes/cuenta', '/choferes/pin'):
            with self.subTest(ruta):
                respuesta = self.url_open(ruta, allow_redirects=False)
                self.assertEqual(respuesta.status_code, 200)
                self.assertNotIn('<script', respuesta.text)
                self.assertNotIn('script-src', respuesta.headers['Content-Security-Policy'])
                self.assertNotIn('rel="manifest"', respuesta.text)
                self.assertIn('rel="apple-touch-icon"', respuesta.text)
                self.assertIn('apple-mobile-web-app-capable', respuesta.text)
                self.assertIn('href="/choferes/cuenta"', respuesta.text)
        self.assertIn('href="/choferes/avisos"', self.url_open('/choferes/cuenta').text)
        self.opener.cookies.clear()
        self.assertNotIn('/choferes/avisos', self.url_open('/choferes').text, 'sin sesión no hay enlace a Avisos')

    # -- registrar y quitar -----------------------------------------------------------------------------------------

    def test_el_chofer_registra_su_celular_y_queda_ligado_a_su_ficha(self):
        self.entrar()
        respuesta = self.suscribir()
        self.assertEqual((respuesta.status_code, respuesta.json()), (200, {'ok': True}))
        celular = self.Push.sudo().search([('endpoint', '=', self.celular_luis.endpoint)])
        self.assertEqual(celular.chofer_id, self.luis)
        self.assertEqual(self.suscribir().status_code, 200, 'volver a mandarlo no repite nada')
        self.assertEqual(self.cuantos(self.luis), 1)
        self.assertIn('1 celular', self.url_open('/choferes/avisos').text)

    def test_registrar_pide_sesion_csrf_y_datos_buenos(self):
        # sin sesión
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        respuesta = self.suscribir(token=token)
        self.assertEqual((respuesta.status_code, respuesta.json()['error']), (401, 'sesion'))
        self.assertFalse(self.Push.sudo().search([]))
        self.entrar()
        # sin CSRF
        self.assertEqual(self.url_open('/choferes/avisos/suscribir', data={
            'endpoint': self.celular_luis.endpoint, 'p256dh': self.celular_luis.p256dh, 'auth': self.celular_luis.auth},
            allow_redirects=False).status_code, 400)
        self.assertEqual(self.suscribir(token='falso').status_code, 400)
        self.assertFalse(self.Push.sudo().search([]))
        # datos que no sirven
        for malo in ({'endpoint': 'https://evil.example/x'}, {'p256dh': 'x'}, {'auth': ''},
                     {'endpoint': 'http://fcm.googleapis.com/x'}):
            with self.subTest(malo):
                respuesta = self.suscribir(**malo)
                self.assertEqual((respuesta.status_code, respuesta.json()['error']), (400, 'datos'))
        self.assertFalse(self.Push.sudo().search([]))

    def test_un_chofer_suspendido_o_con_pin_temporal_no_registra(self):
        self.entrar()
        token = self.token()
        self.luis.sudo().write({'pin_temporal': True})
        respuesta = self.suscribir(token=token)
        self.assertEqual((respuesta.status_code, respuesta.json()['error']), (401, 'pin'))
        self.luis.sudo().write({'pin_temporal': False, 'estado': 'suspendido'})
        respuesta = self.suscribir(token=token)
        self.assertEqual((respuesta.status_code, respuesta.json()['error']), (401, 'sesion'))
        self.assertFalse(self.Push.sudo().search([]))

    def test_sin_claves_no_se_registra_nada(self):
        self.entrar()
        token = self.token()
        with patch.dict(os.environ, {P.VAR_SUJETO: ''}):
            respuesta = self.suscribir(token=token)
        self.assertEqual((respuesta.status_code, respuesta.json()['error']), (503, 'apagado'))
        self.assertFalse(self.Push.sudo().search([]))

    def test_quitar_solo_quita_lo_propio(self):
        self.entrar(CELULAR_MARIO)
        self.suscribir()                                                   # el celular de Luis, registrado por Mario
        self.assertEqual(self.cuantos(self.mario), 1)
        self.entrar(CELULAR_LUIS)
        token = self.token()
        self.url_open('/choferes/avisos/quitar', data={'csrf_token': token, 'endpoint': self.celular_luis.endpoint})
        self.assertEqual(self.cuantos(self.mario), 1, 'Luis no quita lo de Mario')
        self.suscribir(token=token)                                        # ahora el celular pasa a Luis
        self.assertEqual((self.cuantos(self.luis), self.cuantos(self.mario)), (1, 0))
        respuesta = self.url_open('/choferes/avisos/quitar', data={
            'csrf_token': token, 'endpoint': self.celular_luis.endpoint}, allow_redirects=False)
        self.assertEqual(respuesta.json(), {'ok': True})
        self.assertEqual(self.cuantos(self.luis), 0)

    def test_hay_tope_de_registros_por_minuto(self):
        self.entrar()
        token = self.token()
        with patch.object(ruta_push, 'MAX_REGISTROS_POR_MINUTO', 2):
            codigos = [self.suscribir(token=token).status_code for _ in range(4)]
        self.assertEqual(codigos[:2], [200, 200])
        self.assertEqual(codigos[2:], [429, 429])

    # -- lo que hace instalable la pantalla -------------------------------------------------------------------------

    def test_el_manifiesto_hace_instalable_la_pantalla_con_la_marca(self):
        respuesta = self.url_open('/choferes/manifest.webmanifest')        # público: no necesita sesión
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.headers['Content-Type'].startswith('application/manifest+json'))
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-cache')
        manifiesto = respuesta.json()
        self.assertEqual((manifiesto['start_url'], manifiesto['scope'], manifiesto['display']),
                         ('/choferes', '/choferes', 'standalone'))
        self.assertTrue(manifiesto['start_url'].startswith(manifiesto['scope']))
        self.assertEqual((manifiesto['theme_color'], manifiesto['lang']), ('#1B3246', 'es'))
        self.assertIn('Mis entregas', manifiesto['name'])
        propositos = {(i['sizes'], i['purpose']) for i in manifiesto['icons']}
        self.assertTrue({('192x192', 'any'), ('512x512', 'any'), ('512x512', 'maskable')} <= propositos)
        for icono in manifiesto['icons']:
            with self.subTest(icono['src']):
                icono_http = self.url_open(icono['src'])
                self.assertEqual(icono_http.status_code, 200)
                self.assertEqual(icono_http.headers['Content-Type'], 'image/png')
                imagen = Image.open(io.BytesIO(icono_http.content))
                self.assertEqual('{}x{}'.format(*imagen.size), icono['sizes'])
                self.assertEqual(imagen.getpixel((2, 2))[:3], (27, 50, 70), 'fondo navy de la marca, plano')
        texto = json.dumps(manifiesto)
        for dato in ('precio', '$', 'ENT-', 'teléfono'):
            self.assertNotIn(dato, texto)

    def test_el_service_worker_se_sirve_bajo_choferes_para_poder_mandar_avisos(self):
        respuesta = self.url_open('/choferes/sw.js')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.headers['Content-Type'].startswith('text/javascript'))
        self.assertEqual(respuesta.headers['Service-Worker-Allowed'], '/choferes')
        self.assertEqual(respuesta.headers['Cache-Control'], 'no-cache', 'una versión nueva se recoge de inmediato')
        self.assertEqual(respuesta.headers['X-Content-Type-Options'], 'nosniff')
        for pieza in ("addEventListener('push'", "addEventListener('notificationclick'", 'showNotification',
                      "'/choferes'"):
            self.assertIn(pieza, respuesta.text)
        self.assertNotIn('caches.', respuesta.text, 'sin caché: la lista de pedidos tiene que ser siempre la de ahora')
        self.assertNotIn('respondWith', respuesta.text)
        self.assertNotIn(self.publica_vapid, respuesta.text)
        self.assertNotIn(self.privada_vapid, respuesta.text)

    def test_el_script_de_la_pantalla_se_sirve_y_no_trae_claves(self):
        respuesta = self.url_open('/choferes/avisos.js')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.headers['Content-Type'].startswith('text/javascript'))
        self.assertIn('/choferes/avisos/suscribir', respuesta.text)
        self.assertIn('userVisibleOnly', respuesta.text)
        self.assertNotIn(self.publica_vapid, respuesta.text)
        self.assertNotIn(self.privada_vapid, respuesta.text)
        self.assertNotRegex(respuesta.text, r'\beval\(|innerHTML|document\.write')

    def test_los_iconos_son_de_los_colores_de_la_marca(self):
        for nombre in ('chofer-192.png', 'chofer-512.png', 'chofer-maskable-512.png', 'chofer-apple-180.png'):
            with self.subTest(nombre):
                contenido = self.url_open(f'/dcasa_choferes/static/src/img/{nombre}').content
                imagen = Image.open(io.BytesIO(contenido)).convert('RGB')
                colores = {color for _, color in imagen.getcolors(maxcolors=10_000) or []}
                self.assertIn((27, 50, 70), colores)
                self.assertTrue(any(min(color) > 230 for color in colores), 'el dibujo va en crema')
                self.assertNotIn((254, 208, 15), colores, 'nada de la marca de la plantilla de origen')
