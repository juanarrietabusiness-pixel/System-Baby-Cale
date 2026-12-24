"""Avisos push para los choferes: un aviso por cada oferta nueva (docs/CHOFERES.md › «Avisos en el celular»).

**Por qué un modelo propio.** El Web Push de Odoo (``mail.push.device``) liga cada celular a un usuario de Odoo; el
chofer no lo es. Aquí cada celular se liga a **la ficha del chofer** (``dcasa.chofer.push``), por una ruta de registro
propia que solo abre quien tiene su sesión de ``/choferes`` (``controllers/push.py``).

**Cómo sale un aviso.** Cada vez que una entrega queda ``disponible`` (el libro lo anota: ``models/push_ganchos.py``) se
escribe una fila en la **cola** (``dcasa.chofer.push.cola``) en la MISMA transacción que el cambio de estado: si el
cambio se revierte, no hay aviso; si el aviso falla, el cambio sigue en pie. Un cron (y el despertador que se le toca al
encolar) la vacía: un aviso a cada celular de cada chofer activo, menos el que acaba de soltar el pedido. Antes de
mandar, mira que la entrega siga disponible (si ya la tomaron, no avisa).

**Lo que dice.** Solo «Hay un pedido nuevo en <zona>» y qué hacer (``motor/push.py::aviso_de_oferta``). Nunca nombre,
dirección, teléfono, número de venta ni dinero.

**Apagado por defecto.** Sin las variables ``DCASA_VAPID_PUBLIC``, ``DCASA_VAPID_PRIVATE`` y ``DCASA_VAPID_SUBJECT`` (o
si no se corresponden) no se encola nada y no se manda nada; la lista del chofer se refresca sola cada minuto. Las
claves no viven en el repositorio ni en la base.

**Sin dependencias nuevas.** El cifrado del mensaje y la firma VAPID son los de Odoo (``mail.tools.web_push`` y
``mail.tools.jwt``, que usan ``cryptography``, ya instalada). Lo único que sale a la red es :func:`_post`, que las
pruebas reemplazan: **jamás sale un push real de una prueba**.
"""
import json
import logging
import time
from datetime import timedelta

import psycopg2
import requests

from odoo import api, fields, models, modules, tools
from odoo.exceptions import UserError

from ..motor import push as P

_logger = logging.getLogger(__name__)

CRON_XMLID = 'dcasa_choferes.cron_choferes_push'
MAX_OFERTAS_POR_PASADA = 20          # ofertas que una sola pasada del cron avisa (el resto sale en la siguiente)
VIDA_DE_UNA_OFERTA = timedelta(minutes=15)    # un aviso que esperó más ya no vale: se descarta sin mandarlo
TIEMPO_DE_ESPERA_S = 5               # lo que se espera a que un servicio de aviso conteste
TIEMPO_MAXIMO_DE_PASADA_S = 90       # una pasada no se alarga más que esto (lo que falte sale en la siguiente)
_YA_AVISADO = set()                  # motivos de «apagado» que ya se escribieron en el registro (no repetir cada vez)


def _post(endpoint, cabeceras, cuerpo):
    """Lo único que habla con la red: un POST al servicio de aviso. Devuelve el código HTTP. No sigue redirecciones (una
    redirección no puede llevar el POST a otro lado). Las pruebas lo reemplazan; sin reemplazarlo, una prueba no manda
    nada: falla a propósito."""
    if tools.config['test_enable'] or modules.module.current_test:
        raise RuntimeError('Un push real desde una prueba: reemplaza dcasa_choferes.models.push._post.')
    respuesta = requests.post(endpoint, headers=cabeceras, data=cuerpo, timeout=TIEMPO_DE_ESPERA_S,
                              allow_redirects=False)
    return respuesta.status_code


def _empujar(dispositivo, aviso, vapid):
    """Cifra el aviso para ese dispositivo, lo firma con VAPID y lo manda. Devuelve el código HTTP del servicio de
    aviso. Si no se puede ni armar, levanta la excepción (quien llama la atrapa)."""
    from urllib.parse import urlsplit

    from odoo.addons.mail.tools import jwt
    from odoo.addons.mail.tools.web_push import _encrypt_payload

    if not P.endpoint_valido(dispositivo['endpoint']):          # la misma regla del registro, también al mandar
        raise ValueError('endpoint no permitido')
    partes = urlsplit(dispositivo['endpoint'])
    ficha = jwt.sign({'aud': f'{partes.scheme}://{partes.netloc}', 'sub': vapid.sujeto}, vapid.privada,
                     ttl=12 * 60 * 60, algorithm=jwt.Algorithm.ES256)
    cuerpo = _encrypt_payload(json.dumps(aviso, ensure_ascii=False).encode(), {
        'keys': json.dumps({'p256dh': dispositivo['p256dh'], 'auth': dispositivo['auth']})})
    cabeceras = {
        'Authorization': f'vapid t={ficha}, k={vapid.publica}',
        'Content-Encoding': 'aes128gcm',
        'Content-Type': 'application/octet-stream',
        'TTL': str(P.TTL_SEGUNDOS),
        'Urgency': 'high',      # un pedido nuevo no puede esperar a que el teléfono despierte (ahorro de Android)
    }
    return _post(dispositivo['endpoint'], cabeceras, cuerpo)


class DcasaChoferPush(models.Model):
    _name = 'dcasa.chofer.push'
    _description = 'Celular de un chofer que recibe avisos push'
    _order = 'id'

    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', required=True, readonly=True, ondelete='cascade', index=True)
    # Sin index=True: UNIQUE(endpoint) (abajo) ya crea el índice con el que se busca; otro igual solo cuesta escritura.
    endpoint = fields.Char('Dirección del servicio de aviso', required=True, readonly=True)
    p256dh = fields.Char('Llave pública del celular', required=True, readonly=True, groups='base.group_system')
    auth = fields.Char('Secreto del celular', required=True, readonly=True, groups='base.group_system')
    ultimo_aviso_el = fields.Datetime('Último aviso recibido', readonly=True, copy=False)
    fallos = fields.Integer('Rechazos seguidos', readonly=True, copy=False)

    _endpoint_unico = models.Constraint('UNIQUE(endpoint)', 'Ese celular ya está registrado.')

    # ------------------------------------------------------------------------
    # Las claves (solo del entorno)
    # ------------------------------------------------------------------------

    @api.model
    def _vapid(self):
        """``Vapid(publica, privada, sujeto)`` si los avisos están encendidos (las tres variables de entorno y las
        claves son un par); si no, ``None``: todo queda apagado y nada se manda."""
        import os
        vapid, motivo = P.leer_vapid(os.environ)
        if not vapid and motivo not in ('faltan', '') and motivo not in _YA_AVISADO:
            _YA_AVISADO.add(motivo)
            _logger.warning('Choferes: los avisos push están apagados (%s). Revisa %s, %s y %s: docs/CHOFERES.md.',
                            motivo, P.VAR_PUBLICA, P.VAR_PRIVADA, P.VAR_SUJETO)
        return vapid

    # ------------------------------------------------------------------------
    # Registrar y quitar celulares (los llama el controlador, ya sabiendo quién es el chofer)
    # ------------------------------------------------------------------------

    @api.model
    def _registrar(self, chofer, endpoint, p256dh, auth):
        """Guarda el celular del chofer (o lo vuelve a ligar si ya estaba, aunque fuera de otro chofer: un teléfono
        compartido avisa al último que entró). Tras pasar de ``MAX_DISPOSITIVOS_POR_CHOFER`` se cae el más viejo."""
        if P.suscripcion_invalida(endpoint, p256dh, auth):
            raise UserError(self.env._('Ese celular no mandó los datos que hacen falta para los avisos.'))
        valores = {'chofer_id': chofer.id, 'p256dh': P.normalizar_llave(p256dh), 'auth': P.normalizar_llave(auth),
                   'fallos': 0}
        Dispositivo = self.sudo()
        existente = Dispositivo.search([('endpoint', '=', endpoint)], limit=1)
        if existente:
            existente.write(valores)
            dispositivo = existente
        else:
            try:
                with self.env.cr.savepoint():
                    dispositivo = Dispositivo.create(dict(valores, endpoint=endpoint))
            except psycopg2.IntegrityError:          # dos registros a la vez del mismo celular: queda uno
                dispositivo = Dispositivo.search([('endpoint', '=', endpoint)], limit=1)
                dispositivo.write(valores)
        mios = Dispositivo.search([('chofer_id', '=', chofer.id)], order='write_date desc, id desc')
        mios[P.MAX_DISPOSITIVOS_POR_CHOFER:].unlink()
        return dispositivo

    @api.model
    def _quitar(self, chofer, endpoint):
        """Olvida ese celular, solo si es de este chofer. Devuelve cuántos quitó."""
        propios = self.sudo().search([('chofer_id', '=', chofer.id), ('endpoint', '=', endpoint)])
        cuantos = len(propios)
        propios.unlink()
        return cuantos

    # ------------------------------------------------------------------------
    # Mandar
    # ------------------------------------------------------------------------

    def _enviar_a_este(self, aviso, vapid):
        """Un aviso a ese celular. Atrapa todo: un celular que falla no frena a los demás. Devuelve lo que se concluyó:
        ``ok``, ``caducada`` (se olvidó el celular), ``rechazada``, ``reintentable`` o ``error`` (ni se pudo armar)."""
        self.ensure_one()
        datos = {'endpoint': self.endpoint, 'p256dh': self.sudo().p256dh, 'auth': self.sudo().auth}
        try:
            with self.env.cr.savepoint():
                resultado = P.clasificar_respuesta(_empujar(datos, aviso, vapid))
        except Exception as error:  # noqa: BLE001 - un celular que falla no frena a los demás
            _logger.warning('Choferes: no se pudo mandar el aviso al celular %s (%s).', self.id, type(error).__name__)
            return 'error'
        if resultado == 'ok':
            self.sudo().write({'ultimo_aviso_el': fields.Datetime.now(), 'fallos': 0})
        elif resultado == 'caducada':
            self.sudo().unlink()        # 404 o 410: ese celular ya no existe (se desinstaló o canceló los avisos)
        elif resultado == 'rechazada':
            fallos = self.fallos + 1
            if fallos >= P.MAX_FALLOS:
                _logger.warning('Choferes: el celular %s rechazó %s avisos seguidos: se olvida.', self.id, fallos)
                self.sudo().unlink()
            else:
                self.sudo().write({'fallos': fallos})
        return resultado

    @api.model
    def _celulares_para(self, excluir=None):
        """Los celulares de los choferes que pueden recibir ofertas: activos, con su PIN y sin suspender (menos
        ``excluir``, el que acaba de soltar el pedido)."""
        celulares = self.sudo().search([('chofer_id.active', '=', True), ('chofer_id.estado', '=', 'activo')])
        # Desde el 23 dic 2026, solo a los que están «Disponible» (quien dijo «No estoy» no recibe avisos).
        return celulares.filtered(
            lambda c: c.chofer_id._puede_entrar() and c.chofer_id.disponible and c.chofer_id != excluir)

    @api.model
    def _tomar_de_la_cola(self, limite):
        """Saca de la cola hasta ``limite`` ofertas (las más viejas primero) y las borra en el mismo paso: dos pasadas a
        la vez no avisan lo mismo (la que llega segunda se salta lo que la primera tiene tomado)."""
        self.env.cr.execute(
            """DELETE FROM dcasa_chofer_push_cola
                WHERE id IN (SELECT id FROM dcasa_chofer_push_cola ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED)
            RETURNING id, entrega_id, excluir_chofer_id, create_date""", [limite])
        filas = self.env.cr.dictfetchall()
        self.env['dcasa.chofer.push.cola'].invalidate_model()
        return sorted(filas, key=lambda fila: fila['id'])

    @api.model
    def _cron_enviar(self):
        """El cron (y el despertador que se toca al encolar): manda el aviso de cada oferta nueva a cada celular. Con
        los avisos apagados no manda nada y vacía lo que hubiera quedado. Devuelve cuántos avisos salieron bien."""
        vapid = self._vapid()
        Entrega = self.env['dcasa.chofer.entrega'].sudo()
        enviados = 0
        empezo = time.monotonic()
        for fila in self._tomar_de_la_cola(MAX_OFERTAS_POR_PASADA):
            if not vapid:
                continue                                  # apagado: la cola se vacía sin mandar nada
            if fila['create_date'] and fields.Datetime.now() - fila['create_date'] > VIDA_DE_UNA_OFERTA:
                continue                                  # esperó demasiado: la lista ya lo muestra
            entrega = Entrega.browse(fila['entrega_id']).exists()
            if not entrega or entrega.estado != 'disponible':
                continue                                  # ya la tomaron o dejó de estar lista: no hay a quién avisar
            aviso = P.aviso_de_oferta(entrega._zona_txt(), tag=f"oferta-{fila['id']}")
            excluir = self.env['dcasa.chofer'].sudo().browse(fila['excluir_chofer_id'])
            for celular in self._celulares_para(excluir):
                if time.monotonic() - empezo > TIEMPO_MAXIMO_DE_PASADA_S:
                    _logger.warning('Choferes: la pasada de avisos se alargó; el resto sale en la siguiente.')
                    return enviados
                if celular._enviar_a_este(aviso, vapid) == 'ok':
                    enviados += 1
        return enviados


class DcasaChoferPushCola(models.Model):
    _name = 'dcasa.chofer.push.cola'
    _description = 'Oferta nueva que falta avisar a los choferes'
    _order = 'id'

    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega', required=True, readonly=True, ondelete='cascade',
                                 index=True)
    excluir_chofer_id = fields.Many2one('dcasa.chofer', 'No avisar a', readonly=True, ondelete='set null',
                                        help='El chofer que acaba de soltar el pedido: no tiene caso avisarle.')

    @api.model
    def _encolar_oferta(self, entrega, excluir=None):
        """Anota que ``entrega`` quedó disponible y despierta al cron. Corre en la MISMA transacción que el cambio de
        estado y **nunca lo hace fallar** (savepoint y atrapa todo): un aviso que no se pudo anotar es un aviso menos,
        la entrega sigue disponible. No anota nada si los avisos están apagados o si ningún celular está registrado."""
        try:
            with self.env.cr.savepoint():
                Dispositivo = self.env['dcasa.chofer.push']
                if not Dispositivo._vapid() or not Dispositivo.sudo().search_count([], limit=1):
                    return False
                self.sudo().create({'entrega_id': entrega.id, 'excluir_chofer_id': excluir.id if excluir else False})
                cron = self.env.ref(CRON_XMLID, raise_if_not_found=False)
                if cron:
                    cron.sudo()._trigger()           # que salga ya, sin esperar a la siguiente vuelta del cron
        except Exception:  # noqa: BLE001 - jamás impide que la entrega quede disponible
            _logger.exception('Choferes: no se pudo anotar el aviso de la oferta %s.', entrega.name)
            return False
        return True
