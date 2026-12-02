"""Webhook del bot de Telegram de Brian: ``POST /brian/telegram/<secreto>``.

Doble verificación: el secreto en la URL y el encabezado
``X-Telegram-Bot-Api-Secret-Token`` (que Telegram manda porque se registró con
``secret_token``) deben coincidir con ``BRIAN_TELEGRAM_SECRETO``. Si no hay secreto
configurado o no coincide, responde 404 como si la ruta no existiera.

Siempre responde 200 a Telegram una vez validado (aunque algo falle por dentro) para que
no reintente en bucle; los errores quedan en el log y la transacción se revierte. La excepción: un
choque con otra petición del mismo chat (dos mensajes seguidos mientras Brian piensa el primero; ver
``_reclamar_update``) sube para que Odoo repita la petición cuando la otra termine: tragárselo era
perder el segundo mensaje. Por eso el cuerpo se lee guardándolo (``cache=True``): la repetición lo
vuelve a leer.
"""
import hmac
import json
import logging

from odoo import SUPERUSER_ID, http
from odoo.exceptions import ConcurrencyError
from odoo.http import request
from odoo.modules import module as modulo_odoo
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

_logger = logging.getLogger(__name__)

MAX_CUERPO = 256 * 1024


def _iguales(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a).encode(), str(b).encode())


class BrianTelegram(http.Controller):

    @http.route('/brian/telegram/<string:secreto>', type='http', auth='none', methods=['POST'],
                csrf=False, save_session=False, readonly=False)
    def webhook(self, secreto, **_kw):
        env = request.env(user=SUPERUSER_ID)
        Enlace = env['brian.telegram.enlace']
        esperado = Enlace._secreto()
        encabezado = request.httprequest.headers.get('X-Telegram-Bot-Api-Secret-Token')
        if not _iguales(secreto, esperado) or not _iguales(encabezado, esperado):
            return request.make_response('Not Found', status=404)
        if (request.httprequest.content_length or 0) > MAX_CUERPO:
            return request.make_response('Payload Too Large', status=413)
        try:
            update = json.loads(request.httprequest.get_data(cache=True, as_text=True) or '{}')
        except ValueError:
            return request.make_response('Bad Request', status=400)
        if not isinstance(update, dict):
            return request.make_response('Bad Request', status=400)
        try:
            if modulo_odoo.current_test:
                # Las pruebas no pueden cerrar la transacción: aquí sí las protege un savepoint.
                with env.cr.savepoint():
                    Enlace._procesar_update(update)
            else:
                # SIN savepoint: responder desde Telegram a un cliente confirma la transacción (COMMIT antes y
                # después de llamar al Worker; dcasa_conversaciones/models/transaccion.py) y un COMMIT destruye los
                # savepoints abiertos: el RELEASE de después fallaba, se perdía el «Enviado ✅» y lo escrito tras el
                # último COMMIT.
                Enlace._procesar_update(update)
        except (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
            raise   # Odoo revierte y repite la petición (``retrying``): el mensaje no se pierde
        except Exception:  # noqa: BLE001 — Telegram no debe reintentar en bucle
            _logger.exception('Brian/Telegram: error procesando el update %s', update.get('update_id'))
            if not modulo_odoo.current_test:
                env.cr.rollback()
        return request.make_json_response({'ok': True})
