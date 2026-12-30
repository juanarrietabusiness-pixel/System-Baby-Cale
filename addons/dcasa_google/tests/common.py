"""Datos comunes de las pruebas de «Entrar con Google»: el proveedor encendido con credenciales de PRUEBA (nada real),
una
ficha con correo verificado y los atajos para hacer de Google (sin salir nunca a internet)."""
import base64
import json
import os
import re
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from odoo import Command, fields

CLIENT_ID = '123456789012-prueba.apps.googleusercontent.com'
SECRETO = 'secreto-de-prueba-que-no-es-real'
SUB = '109876543210987654321'
OTRO_SUB = '209876543210987654321'
CORREO_GOOGLE = 'ana.google@example.com'
CORREO_FICHA = 'ana.ficha@example.com'
CELULAR = '6100-3001'
CELULAR_8 = '61003001'

PUEDE_MANDAR = 'odoo.addons.dcasa_google.models.acceso.ResPartner._dcasa_puede_mandar_acceso'
INTERCAMBIAR = 'odoo.addons.dcasa_google.models.google_api.intercambiar_codigo'
VALIDAR = 'odoo.addons.dcasa_google.models.google_api.pedir_userinfo'
RUTA = '/mi-cuenta/google'


def id_token(reclamos):
    """Un id_token con la forma de Google (la firma no se revisa: llega directo del servidor de Google)."""
    def parte(datos):
        return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b'=').decode()
    return f'{parte({"alg": "RS256"})}.{parte(reclamos)}.firma'


def reclamos(nonce_del_viaje, /, sub=SUB, correo=CORREO_GOOGLE, **cambios):
    """Lo que dice un id_token bueno; ``cambios`` pisa (o quita, con ``None``) lo que se quiera, incluso ``nonce``."""
    ahora = int(time.time())
    base = {'iss': 'https://accounts.google.com', 'aud': CLIENT_ID, 'azp': CLIENT_ID, 'sub': sub, 'email': correo,
            'email_verified': True, 'name': 'Ana Google', 'nonce': nonce_del_viaje, 'iat': ahora, 'exp': ahora + 3600}
    base.update(cambios)
    return {clave: valor for clave, valor in base.items() if valor is not None}


class GoogleComun:

    def preparar(self):
        self.startPatcher(patch.dict(os.environ, {'DCASA_PIN_PEPPER': 'pimienta-de-prueba'}))
        self.env = self.env(context=dict(self.env.context, tracking_disable=True))
        self.proveedor = self.env['auth.oauth.provider']._dcasa_google()
        self.proveedor.write({'enabled': True, 'client_id': CLIENT_ID, 'dcasa_client_secret': SECRETO})
        self.startPatcher(patch(PUEDE_MANDAR, return_value=True))
        self.ana = self.nueva_ficha('ANA GOOGLE PÉREZ', CELULAR, CORREO_FICHA, verificado=True)
        self.google = self.env['dcasa.google']

    def nueva_ficha(self, nombre, celular, correo=None, verificado=False):
        ficha = self.env['res.partner'].create({'name': nombre, 'phone': celular, 'email': correo or False})
        ficha._dcasa_asegurar_ficha()
        if correo and verificado:
            ficha.write({'dcasa_correo_verificado': correo, 'dcasa_correo_verificado_en': fields.Datetime.now()})
        return ficha

    def duplicar_celular(self, ficha, celular):
        """Le pone a la ficha el mismo celular que otra, por SQL: con ``dcasa_contactos`` instalado (en el CI siempre lo
        está), crearlas así no se deja."""
        digitos = ''.join(c for c in celular if c.isdigit())
        self.env.flush_all()   # que ningún cálculo pendiente pise lo que se escribe por SQL
        self.env.cr.execute('UPDATE res_partner SET phone = %s, dcasa_telefono_digitos = %s WHERE id = %s',
                            [celular, digitos, ficha.id])
        self.env.invalidate_all()

    def identidad(self, sub=SUB, correo=CORREO_GOOGLE, nombre='Ana Google'):
        return {'sub': sub, 'correo': correo, 'nombre': nombre, 'desde': int(time.time())}

    def usuario_de(self, ficha, login, grupo='base.group_portal'):
        """Un usuario de Odoo sobre la ficha (del portal, o del equipo si ``grupo`` es ``base.group_user``)."""
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'partner_id': ficha.id, 'login': login, 'group_ids': [Command.set(self.env.ref(grupo).ids)]})

    def correos_a(self, ficha, asunto=None):
        dominio = [('model', '=', 'res.partner'), ('res_id', '=', ficha.id)]
        if asunto:
            dominio.append(('subject', 'ilike', asunto))
        return self.env['mail.mail'].search(dominio, order='id')

    @staticmethod
    def codigo_del_correo(correo):
        """Los seis números del correo (con el espacio del medio)."""
        hallado = re.search(r'>\s*(\d{3}) (\d{3})\s*<', correo.body_html)
        return hallado.group(1) + hallado.group(2)


class GoogleHttp(GoogleComun):
    """Como el navegador: pasa por /mi-cuenta/google, con la red de Google reemplazada."""

    def csrf(self):
        return re.search(r'csrf_token: "([^"]+)"', self.url_open('/socios/terminos').text).group(1)

    def post(self, url, allow_redirects=False, **datos):
        datos['csrf_token'] = self.csrf()
        return self.url_open(url, data=datos, allow_redirects=allow_redirects)

    def a_google(self, **datos):
        return self.post(f'{RUTA}/entrar', **datos)

    @staticmethod
    def parametros(respuesta):
        return {clave: valores[0] for clave, valores in parse_qs(urlsplit(respuesta.headers['Location']).query).items()}

    def vuelta(self, parametros, sub=SUB, correo=CORREO_GOOGLE, estado=None, userinfo=None, **cambios):
        """Google devuelve a la persona. ``cambios`` modifica lo que dice el id_token."""
        datos = reclamos(cambios.pop('nonce', parametros['nonce']), sub=sub, correo=correo, **cambios)
        info = {'sub': sub, 'email': correo, 'email_verified': True} if userinfo is None else userinfo
        with patch(INTERCAMBIAR, return_value={'id_token': id_token(datos), 'access_token': 'token-de-prueba'}), \
                patch(VALIDAR, return_value=info):
            return self.url_open(f'{RUTA}/vuelta?code={"c" * 24}&state={estado or parametros["state"]}',
                                 allow_redirects=False)

    def llegar_a_vincular(self, **cambios):
        parametros = self.parametros(self.a_google())
        respuesta = self.vuelta(parametros, **cambios)
        assert respuesta.status_code == 303 and respuesta.headers['Location'].endswith('/vincular'), \
            respuesta.text[:300]
        return parametros

    def ruta(self, respuesta):
        return urlsplit(respuesta.headers.get('Location', '')).path

    @staticmethod
    def bloque(respuesta):
        """El cuerpo de la página sin lo que cambia en cada visita (el token del formulario)."""
        cuerpo = re.search(r'<div class="o_dcasa_mc_contenido.*?</section>\s*</div>', respuesta.text, re.S)
        return re.sub(r'name="csrf_token" value="[^"]+"', '', cuerpo.group(0) if cuerpo else respuesta.text)
