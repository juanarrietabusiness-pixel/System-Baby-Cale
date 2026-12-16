"""La IA de Brian por el MCP (pedido del dueño, 2026-12-16: Meta retiró los modelos «contributor» y Brian se quedó en
uno; no había cómo verlo ni cambiarlo sin entrar a Ajustes › Brian. Regla «todo lleva MCP»).

* ``ver_ia_de_brian`` (lectura, Gerencia o administradores): el proveedor y el modelo que usa Brian de verdad, de dónde
  sale cada uno (Ajustes › Brian, el servidor o el de fábrica), si la clave está cargada y dónde, si está lista y los
  avisos (un modelo «contributor» que Meta retiró). Nunca la clave, ni sus últimas letras.
* ``cambiar_ia_de_brian`` (sensible, solo administradores, como Ajustes › Brian): cambia el modelo (y, si se pide, el
  proveedor o la dirección del API) en Ajustes › Brian y hace la prueba de conexión del botón «Probar conexión». La
  clave nunca pasa por aquí: se carga en Ajustes › Brian o como secreto del servidor, nunca en el chat.

Lo de Ajustes › Brian manda sobre las variables del servidor (``BRIAN_MODELO``…), salvo la clave (``BRIAN_API_KEY``
manda sobre la de Ajustes): ver ``proveedores.py``.
"""
import logging
import os
import re

from odoo import api, models

from .proveedores import PROVEEDORES
from .registro import BrianError, herramienta

_logger = logging.getLogger(__name__)

GERENCIA_O_ADMIN = (('dcasa_base.group_gerencia', 'base.group_system'),)
SOLO_ADMIN = ('base.group_system',)
# Los modelos de Meta en modo estándar que publica la documentación oficial (dev.meta.ai/docs/choose-a-model, leída el
# 2026-12-14). La misma lista vive en dcasa_conversaciones (``MODELOS_DE_META``), que depende de este módulo.
MODELOS_DE_META = ('muse-ember-1.1', 'muse-ember-1.0', 'muse-spark-1.3', 'muse-spark-1.2', 'muse-spark-1.1')
BASE_URL_DE_META = 'https://api.meta.ai/v1'
PROVEEDORES_ELEGIBLES = tuple(clave for clave in PROVEEDORES if clave != 'prueba')
FORMA_DEL_MODELO = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$')
QUITAR = ('de_fabrica', 'de fábrica', 'de fabrica', 'ninguna', 'quitar')


def modelo_retirado(modelo):
    """Un modelo «contributor» de Meta: retirado el 16 de diciembre de 2026 a las 8 a. m. del Pacífico
    (dev.meta.ai/docs/pricing-rate-limits); desde entonces no contesta."""
    return 'contributor' in (modelo or '').lower()


def _texto(valor):
    return valor.strip() if isinstance(valor, str) else ''


class BrianHerramientasIa(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _brian_origen(self, clave, entorno):
        """De dónde sale un dato de la configuración: Ajustes › Brian, el servidor o nada (el de fábrica)."""
        if (self.env['ir.config_parameter'].sudo().get_param(f'dcasa_brian.{clave}') or '').strip():
            return 'Ajustes › Brian'
        if (os.environ.get(entorno) or '').strip():
            return f'el servidor ({entorno})'
        return 'de fábrica'

    @api.model
    def _brian_ia_actual(self):
        """Lo que usa Brian de verdad (la misma cuenta que ``brian.proveedores``), sin la clave."""
        proveedores = self.env['brian.proveedores'].sudo()
        config = proveedores._configuracion()
        estado = proveedores.estado()
        if (os.environ.get('BRIAN_API_KEY') or '').strip():
            clave = 'cargada en el servidor (BRIAN_API_KEY; manda sobre la de Ajustes)'
        elif (self.env['ir.config_parameter'].sudo().get_param('dcasa_brian.api_key') or '').strip():
            clave = 'cargada en Ajustes › Brian'
        else:
            clave = 'no hay' if config['requiere_clave'] else 'no hace falta'
        avisos = []
        if modelo_retirado(config['modelo']):
            avisos.append(f'«{config["modelo"]}» es «contributor»: Meta los retiró el 16 de diciembre de 2026 y desde '
                          'entonces no contestan. Brian no puede conversar (las herramientas por MCP sí andan). '
                          'Cámbialo con cambiar_ia_de_brian (p. ej. modelo=muse-spark-1.3).')
        if estado['mensaje']:
            avisos.append(estado['mensaje'])
        return {
            'proveedor': config['proveedor'],
            'nombre': config['nombre'],
            'modelo': config['modelo'] or None,
            'modelo_sale_de': self._brian_origen('modelo', 'BRIAN_MODELO'),
            'proveedor_sale_de': self._brian_origen('proveedor', 'BRIAN_PROVEEDOR'),
            'direccion_del_api': config['base_url'] or None,
            'clave': clave,
            'lista': estado['configurado'] and not modelo_retirado(config['modelo']),
            'avisos': avisos,
        }

    @api.model
    def _brian_cambio_de_ia(self, argumentos):
        """``(valores, descripcion)`` que dejaría ``cambiar_ia_de_brian``: ``valores`` son los parámetros
        ``dcasa_brian.*`` que se escriben (``False`` = se borra y vuelve al del servidor o al de fábrica).
        ``BrianError`` si algo no sirve, antes de la tarjeta."""
        modelo = _texto(argumentos.get('modelo'))
        proveedor = _texto(argumentos.get('proveedor')).lower()
        base_url = _texto(argumentos.get('direccion_del_api'))
        if not modelo:
            raise BrianError('Dime el modelo exacto, p. ej. muse-spark-1.3 o muse-ember-1.1 (Meta), o '
                             'claude-sonnet-5-5 (Anthropic).')
        if not FORMA_DEL_MODELO.match(modelo):
            raise BrianError('El modelo es un nombre corto, sin espacios: p. ej. muse-spark-1.3.')
        if modelo_retirado(modelo):
            raise BrianError(f'«{modelo}» es «contributor»: Meta los retiró el 16 de diciembre de 2026 y ya no '
                             'contestan. Usa uno estándar: ' + ', '.join(MODELOS_DE_META) + '.')
        actual = self.env['brian.proveedores'].sudo()._configuracion()
        if proveedor and proveedor not in PROVEEDORES_ELEGIBLES:
            raise BrianError('El proveedor es uno de: ' + ', '.join(PROVEEDORES_ELEGIBLES) + '.')
        valores = {'dcasa_brian.modelo': modelo}
        cambia_proveedor = bool(proveedor) and proveedor != actual['proveedor']
        if cambia_proveedor:
            valores['dcasa_brian.proveedor'] = proveedor
            # La dirección del proveedor anterior no le sirve al nuevo: se borra si no se da otra.
            valores['dcasa_brian.base_url'] = False
        if base_url:
            if base_url.lower() in QUITAR:
                valores['dcasa_brian.base_url'] = False
            elif not re.match(r'^https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?$', base_url):
                raise BrianError('La dirección del API empieza por https:// y no lleva espacios (p. ej. '
                                 f'{BASE_URL_DE_META}). Para volver a la del proveedor: direccion_del_api=de_fabrica.')
            else:
                valores['dcasa_brian.base_url'] = base_url.rstrip('/')
        parametros = self.env['ir.config_parameter'].sudo()
        if all((parametros.get_param(clave) or False) == (valor or False) for clave, valor in valores.items()):
            return {}, f'{actual["nombre"]} · {actual["modelo"]}'
        nombre = PROVEEDORES[proveedor]['nombre'] if cambia_proveedor else actual['nombre']
        return valores, f'{nombre} · {modelo}'

    @herramienta(
        nombre='ver_ia_de_brian',
        descripcion='La IA que usa Brian: proveedor, modelo, de dónde sale cada uno (Ajustes › Brian o el '
                    'servidor), si la clave está cargada y dónde (nunca la clave), si está lista y los avisos (un '
                    'modelo «contributor» que Meta retiró).',
        nivel='lectura', categoria='usuarios', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿qué IA usa Brian? → ver_ia_de_brian()', '¿por qué Brian no contesta? → ver_ia_de_brian()'],
    )
    def _h_ver_ia_de_brian(self):
        return {
            **self._brian_ia_actual(),
            'modelos_de_meta': list(MODELOS_DE_META),
            'como_cambiarla': 'Con cambiar_ia_de_brian (pide confirmación; solo administradores) o en Ajustes › Brian. '
                              'La clave se carga allí o como secreto del servidor, nunca en el chat.',
        }

    @herramienta(
        nombre='cambiar_ia_de_brian',
        descripcion='Cambia el modelo de IA de Brian (y, si se pide, el proveedor o la dirección del API) en Ajustes › '
                    'Brian y prueba la conexión. Nunca la clave. Pide confirmación; solo administradores.',
        parametros={
            'modelo': {'type': 'string', 'description': 'El nombre exacto del modelo, p. ej. muse-spark-1.3, '
                                                        'muse-ember-1.1 o claude-sonnet-5-5.'},
            'proveedor': {'type': 'string', 'description': 'Solo si cambia de proveedor: '
                                                           + ', '.join(PROVEEDORES_ELEGIBLES) + '. La clave tiene '
                                                           'que ser de ese proveedor.'},
            'direccion_del_api': {'type': 'string', 'description': f'Solo si hace falta, p. ej. {BASE_URL_DE_META} '
                                                                   'para Meta; «de_fabrica» la quita.'},
        },
        requeridos=('modelo',),
        nivel='sensible', categoria='usuarios', grupos=SOLO_ADMIN,
        ejemplos=['Meta retiró el contributor, pon a Brian en Muse Spark 1.3 → '
                  'cambiar_ia_de_brian(modelo=muse-spark-1.3)',
                  'que Brian use Ember → cambiar_ia_de_brian(modelo=muse-ember-1.1)'],
    )
    def _h_cambiar_ia_de_brian(self, modelo=None, proveedor=None, direccion_del_api=None):
        valores, nueva = self._brian_cambio_de_ia(
            {'modelo': modelo, 'proveedor': proveedor, 'direccion_del_api': direccion_del_api})
        antes = self._brian_ia_actual()
        if not valores:
            return {'cambiado': False, 'ia': nueva, 'mensaje': 'Brian ya usa esa IA: no cambié nada.'}
        parametros = self.env['ir.config_parameter'].sudo()
        for clave, valor in valores.items():
            parametros.set_param(clave, valor)
        _logger.info('IA de Brian cambiada por %s (usuario %s): %s · %s → %s', self.env.user.login, self.env.uid,
                     antes['nombre'], antes['modelo'], nueva)
        prueba = self.env['brian.proveedores'].sudo().probar()
        ahora = self._brian_ia_actual()
        mensaje = f'Listo: Brian ahora usa {nueva}. '
        mensaje += ('La prueba de conexión salió bien.' if prueba['ok'] else
                    'Pero la prueba de conexión falló: ' + prueba['mensaje'] + ' Si habla de pago o de saldo, se pone '
                    'una forma de pago en la cuenta del proveedor; si habla de la clave, se carga en Ajustes › Brian.')
        return {'cambiado': True, 'antes': f'{antes["nombre"]} · {antes["modelo"]}', 'ahora': nueva,
                'prueba_ok': prueba['ok'], 'prueba': prueba['mensaje'], 'avisos': ahora['avisos'],
                'mensaje': mensaje}


class BrianPoliticaIa(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_ia_de_brian(self, argumentos):
        """Un modelo «contributor», un proveedor que no existe o una dirección rara no llegan ni a la tarjeta."""
        self.env['brian.herramientas']._brian_cambio_de_ia(argumentos)

    def _resumir_cambiar_ia_de_brian(self, argumentos):
        """La tarjeta «¿Lo hago?»: la IA de ahora y la nueva; que la clave sigue igual (o tiene que ser del otro
        proveedor) y que el modo estándar de Meta se cobra."""
        herramientas = self.env['brian.herramientas']
        valores, nueva = herramientas._brian_cambio_de_ia(argumentos)
        actual = herramientas._brian_ia_actual()
        texto = (f'Cambiar la IA de Brian (la que entiende lo que le escriben en el panel y en Telegram).\n'
                 f'• Ahora: {actual["nombre"]} · {actual["modelo"] or "—"}\n• Nueva: {nueva}')
        if 'dcasa_brian.proveedor' in valores:
            texto += ('\nCambia de proveedor: la clave cargada tiene que ser de ese proveedor (se carga en '
                      'Ajustes › Brian).')
        else:
            texto += '\nLa clave sigue igual.'
        texto += '\nAl confirmar se prueba la conexión y te digo si contestó. Un modelo estándar se cobra según el ' \
                 'proveedor (no es gratis como los «contributor»).'
        return texto
