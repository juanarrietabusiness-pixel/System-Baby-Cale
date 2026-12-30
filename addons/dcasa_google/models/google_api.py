"""La única llamada de red de «Entrar con Google»: cambiar el ``code`` por los datos de la persona en el servidor de
Google, con el secreto del cliente y el verificador de PKCE. Se prueba cambiando esta función (nunca sale a internet en
las pruebas).

Nada de lo que contesta Google se escribe en el registro del servidor (ni el secreto, ni el ``code``, ni los tokens).
"""
import logging

import requests

from . import reglas as R

_logger = logging.getLogger(__name__)
SEGUNDOS_DE_ESPERA = 10


class ErrorDeGoogle(Exception):
    """Google no contestó, o contestó que no. El motivo es para el registro del servidor, no para la página."""


def intercambiar_codigo(client_id, secreto, codigo, redirect_uri, verificador):
    """``{'id_token': ..., 'access_token': ...}`` que Google da a cambio del ``code``. Lanza ``ErrorDeGoogle``."""
    try:
        respuesta = requests.post(R.URL_TOKEN, data={
            'grant_type': 'authorization_code', 'code': codigo, 'client_id': client_id, 'client_secret': secreto,
            'redirect_uri': redirect_uri, 'code_verifier': verificador,
        }, headers={'Accept': 'application/json'}, timeout=SEGUNDOS_DE_ESPERA, allow_redirects=False)
    except requests.RequestException as error:
        raise ErrorDeGoogle(f'sin respuesta de Google ({type(error).__name__})') from None
    if respuesta.status_code != 200:
        # Solo el código de estado: el cuerpo puede traer pistas sobre el secreto o el ID.
        raise ErrorDeGoogle(f'Google rechazó el cambio del código (HTTP {respuesta.status_code})')
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorDeGoogle('Google contestó algo que no es JSON') from None
    if not isinstance(datos, dict) or not isinstance(datos.get('id_token'), str) \
            or not isinstance(datos.get('access_token'), str):
        raise ErrorDeGoogle('Google no mandó id_token y access_token')
    return {'id_token': datos['id_token'], 'access_token': datos['access_token']}


def pedir_userinfo(access_token):
    """Lo que Google dice de la persona al preguntar con el ``access_token`` (``sub``, ``email``, ``email_verified``…),
    con el
    token en la cabecera ``Authorization: Bearer`` (nunca en la dirección). Lanza ``ErrorDeGoogle``."""
    try:
        respuesta = requests.get(R.URL_USERINFO, headers={'Authorization': f'Bearer {access_token}',
                                                          'Accept': 'application/json'},
                                 timeout=SEGUNDOS_DE_ESPERA, allow_redirects=False)
    except requests.RequestException as error:
        raise ErrorDeGoogle(f'userinfo sin respuesta ({type(error).__name__})') from None
    if respuesta.status_code != 200:
        raise ErrorDeGoogle(f'userinfo rechazó el token (HTTP {respuesta.status_code})')
    try:
        datos = respuesta.json()
    except ValueError:
        raise ErrorDeGoogle('userinfo contestó algo que no es JSON') from None
    if not isinstance(datos, dict):
        raise ErrorDeGoogle('userinfo no contestó un objeto')
    return datos
