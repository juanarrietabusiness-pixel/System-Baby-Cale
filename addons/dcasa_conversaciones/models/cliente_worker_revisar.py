"""Odoo → Worker ``juan``: la guardia de salida para lo que un agente de IA (o una persona) le escribe a un cliente.

``POST /odoo/revisar`` (``juan/src/odoo-panel-revisar.ts``, Bearer ``JUAN_WORKER_TOKEN`` como el resto de ``/odoo/*``)
corre la guardia de Juan (``analizar`` + ``quitarGraves``) sobre el texto: sin cifras de dinero que Odoo no declaró, sin
promesas, sin decir que es una persona (si lo escribe un agente), sin enlaces de pago ni cuentas que no sean los de
Ajustes de Juan, sin las palabras que la dueña pidió no usar. No usa IA: no gasta ni cuenta para el tope del mes.

``revisar_texto`` FALLA CERRADO: si no se puede revisar (el Worker no está configurado, no contesta, contesta un error o
algo que no se entiende), devuelve ``ok=False`` y quien llama NO envía. Nunca lanza una excepción y nunca devuelve el
texto original como bueno. Los textos no se escriben en ningún registro (solo la causa y el estado HTTP).
"""
import logging
import time

from odoo import api, models

from .cliente_worker_panel import PAUSA_ANTES_DE_REINTENTAR, REINTENTAR_SI_FALLO_ANTES_DE

_logger = logging.getLogger(__name__)

CAUSA_NO_SE_PUDO_REVISAR = 'no_se_pudo_revisar'
# La causa con la que la guardia dice «quité todo: no queda nada que enviar».
CAUSA_REVISION = 'revision'
# Una función pura del Worker (sin IA ni catálogo): contesta en milisegundos. Si no lo hace en este plazo, no se envía.
TIMEOUT_REVISAR = (3.05, 12)
MAX_PRECIOS_OK = 200
MAX_LARGO_PRECIO = 40
MAX_AVISOS = 50
MAX_LARGO_AVISO = 500


def _lista_de_textos(valor):
    """Una lista de textos limpios; ``[]`` si no vino; ``None`` si vino pero no es una lista (no se entiende)."""
    if valor is None:
        return []
    if not isinstance(valor, list):
        return None
    return [elemento.strip()[:MAX_LARGO_AVISO] for elemento in valor
            if isinstance(elemento, str) and elemento.strip()][:MAX_AVISOS]


def _montos_como_texto(montos):
    """Montos como textos cortos (``['45.5']``); lo que no es una lista no respalda ninguno."""
    if isinstance(montos, (set, frozenset)):
        montos = sorted(montos, key=str)
    elif not isinstance(montos, (list, tuple)):
        return []
    return [str(monto).strip()[:MAX_LARGO_PRECIO] for monto in montos
            if monto is not None and str(monto).strip()][:MAX_PRECIOS_OK]


class JuanClienteRevisar(models.AbstractModel):
    _inherit = 'dcasa.juan.cliente'

    @api.private
    @api.model
    def revisar_texto(self, texto, canal='whatsapp_qr', precios_ok=None, autor='agente'):
        """Pasa un texto por la guardia de salida de Juan. Devuelve SIEMPRE
        ``{'ok': bool, 'texto': str, 'quitado': [..], 'avisos': [..], 'causa': str|None}``.

        * ``ok=True``: ``texto`` es lo que SÍ puede salir (``quitado`` dice qué se quitó; ``avisos``, en palabras).
        * ``ok=False``: NO se envía y ``texto`` viene vacío. ``causa='no_se_pudo_revisar'`` si no se pudo revisar;
          ``causa='revision'`` si la guardia lo quitó todo.

        ``precios_ok``: los montos que sí se pueden decir (los de la cotización o la factura, calculados por Odoo).
        ``autor``: ``'agente'`` (lo más estricto: nunca dice que es una persona) o ``'persona'``.
        """
        try:
            return self._revisar_texto(texto, canal, precios_ok, autor)
        except Exception as error:   # noqa: BLE001 — una guardia que se cae no deja pasar nada
            _logger.warning('Juan: la revisión de un texto falló por dentro (%s): no se envía.', type(error).__name__)
            return self._revision_fallida()

    @api.model
    def _revision_fallida(self, quitado=None, avisos=None, causa=CAUSA_NO_SE_PUDO_REVISAR):
        return {'ok': False, 'texto': '', 'quitado': list(quitado or []), 'avisos': list(avisos or []),
                'causa': causa}

    @api.model
    def _revisar_texto(self, texto, canal, precios_ok, autor):
        texto = texto if isinstance(texto, str) else ''
        if not texto.strip():
            return self._revision_fallida(causa=CAUSA_REVISION)
        datos = {'texto': texto, 'canal': canal if isinstance(canal, str) and canal else 'whatsapp_qr',
                 'precios_ok': _montos_como_texto(precios_ok),
                 'autor': 'persona' if autor == 'persona' else 'agente'}
        inicio = time.monotonic()
        respuesta = self._pedir('POST', '/odoo/revisar', datos, timeout=TIMEOUT_REVISAR)
        if respuesta['causa'] == 'sin_conexion' and time.monotonic() - inicio < REINTENTAR_SI_FALLO_ANTES_DE:
            # Revisar no escribe nada ni gasta IA: si la red se cortó, se intenta una vez más.
            time.sleep(PAUSA_ANTES_DE_REINTENTAR)
            respuesta = self._pedir('POST', '/odoo/revisar', datos, timeout=TIMEOUT_REVISAR)
        cuerpo = respuesta['cuerpo']
        if (respuesta['sin_configurar'] or not respuesta['conectado'] or respuesta['error']
                or respuesta['estado_http'] != 200 or cuerpo.get('ok') is not True):
            _logger.warning('Juan: no se pudo revisar un texto (configurado=%s, conectado=%s, http=%s, causa=%s): '
                            'no se envía.', not respuesta['sin_configurar'], respuesta['conectado'],
                            respuesta['estado_http'], respuesta['causa'] or cuerpo.get('causa'))
            return self._revision_fallida()
        limpio = cuerpo.get('texto')
        quitado = _lista_de_textos(cuerpo.get('quitado'))
        avisos = _lista_de_textos(cuerpo.get('avisos'))
        if not isinstance(limpio, str) or quitado is None or avisos is None:
            _logger.warning('Juan: el Worker contestó algo que no se entiende a /odoo/revisar: no se envía.')
            return self._revision_fallida()
        if not limpio.strip():
            return self._revision_fallida(quitado, avisos, causa=CAUSA_REVISION)
        return {'ok': True, 'texto': limpio.strip(), 'quitado': quitado, 'avisos': avisos, 'causa': None}
