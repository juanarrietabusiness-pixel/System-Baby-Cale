"""La IA de Caleb por Brian y el MCP (pedido del dueño, 2026-12-14: Meta retira los modelos «contributor»; en vez de
Muse Spark se usa Muse Ember, que se pueda elegir y dejar puesto, también como respaldo).

* ``ver_ia_de_caleb`` (lectura, solo Gerencia): la IA principal y la de respaldo (proveedor y modelos), si cada modelo
  tiene precio cargado, los avisos (un modelo «contributor» que Meta retira) y las opciones de la lista.
* ``cambiar_ia_de_caleb`` (sensible, solo Gerencia): cambia la principal o el respaldo con una opción de la lista
  (``ATAJOS_IA``) o con el proveedor y los modelos escritos. Cambiar la IA cambia quién lee las conversaciones de las
  clientas y lo que se paga: se confirma con un clic en el panel o en Telegram, queda en la auditoría de Brian y en el
  historial de Ajustes de Juan. Lo que no sirve (un modelo de otro proveedor, uno «contributor», el respaldo igual a la
  principal) no llega ni a la tarjeta.

Las claves de acceso a la IA no pasan por aquí: viven solo en el Worker de Juan. Los precios tampoco: los carga la dueña
en Ajustes de Juan (nunca una cifra inventada).
"""
from markupsafe import Markup, escape

from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from .ajustes import (
    ATAJOS_IA,
    CAMPOS_IA,
    MODELOS_DE_META,
    MODELOS_POR_PROVEEDOR,
    OPCIONES_ATAJO_RESPALDO,
    PROVEEDORES_IA,
    modelo_con_forma,
    modelo_retirado,
    problema_de_modelos,
)

GERENCIA = ('sales_team.group_sale_manager',)
NOMBRE_DEL_PAPEL = {'principal': 'la IA principal', 'respaldo': 'el respaldo'}
OPCIONES = ', '.join(clave for clave in ATAJOS_IA)


def _texto(valor):
    return valor.strip() if isinstance(valor, str) else ''


def cambio_de_ia(ajustes, argumentos):
    """``(papel, valores)`` que dejaría ``cambiar_ia_de_caleb``; ``BrianError`` si algo no sirve (antes de la tarjeta).

    Sin modelos escritos, un proveedor nuevo trae los suyos de fábrica; con el mismo proveedor, los guardados se quedan.
    """
    papel = _texto(argumentos.get('papel')).lower() or 'principal'
    if papel not in CAMPOS_IA:
        raise BrianError('papel es «principal» (la IA que contesta) o «respaldo» (la que entra si la principal falla).')
    campo_proveedor, campo_rapido, campo_inteligente = CAMPOS_IA[papel]
    opcion = _texto(argumentos.get('opcion')).lower()
    proveedor = _texto(argumentos.get('proveedor')).lower()
    rapido = _texto(argumentos.get('modelo_rapido'))
    inteligente = _texto(argumentos.get('modelo_inteligente'))
    if opcion and (proveedor or rapido or inteligente):
        raise BrianError('Usa una opción de la lista (opcion) o el proveedor y los modelos, no las dos cosas.')
    if opcion == 'ninguno':
        if papel != 'respaldo':
            raise BrianError('La IA principal no se puede quitar: «ninguno» es solo para el respaldo.')
        return papel, {campo_proveedor: False, campo_rapido: False, campo_inteligente: False}
    if opcion:
        if opcion not in ATAJOS_IA:
            raise BrianError(f'No conozco la opción «{opcion[:40]}». Son: {OPCIONES} (y, para el respaldo, ninguno).')
        proveedor, rapido, inteligente = ATAJOS_IA[opcion]
    else:
        if not (proveedor or rapido or inteligente):
            raise BrianError(f'Dime una opción de la lista ({OPCIONES}) o el proveedor y los modelos.')
        actual = ajustes[campo_proveedor] or ''
        proveedor = proveedor or actual
        if proveedor not in MODELOS_POR_PROVEEDOR:
            raise BrianError('El proveedor es anthropic, meta u openai.')

        def guardado_o_de_fabrica(campo, de_fabrica):
            guardado = (ajustes[campo] or '').strip()
            return guardado if proveedor == actual and modelo_con_forma(proveedor, guardado) else de_fabrica

        rapido = rapido or guardado_o_de_fabrica(campo_rapido, MODELOS_POR_PROVEEDOR[proveedor][0])
        inteligente = inteligente or guardado_o_de_fabrica(campo_inteligente, MODELOS_POR_PROVEEDOR[proveedor][1])
    problema = problema_de_modelos(ajustes.env, proveedor, rapido, inteligente, papel)
    if problema:
        raise BrianError(problema)
    otro = ajustes[CAMPOS_IA['respaldo' if papel == 'principal' else 'principal'][0]]
    if otro and otro == proveedor:
        raise BrianError('La IA principal y el respaldo tienen que ser de proveedores distintos. Cambia primero el '
                         'otro, o quita el respaldo (papel=respaldo, opcion=ninguno).')
    return papel, {campo_proveedor: proveedor, campo_rapido: rapido, campo_inteligente: inteligente}


def describir_ia(ajustes, papel, valores=None):
    """Una línea para personas: «Meta (Muse): muse-ember-1.1 (rápido) y muse-ember-1.1 (inteligente)» o «ninguno»."""
    campo_proveedor, campo_rapido, campo_inteligente = CAMPOS_IA[papel]
    datos = {campo: (valores[campo] if valores and campo in valores else ajustes[campo]) for campo in CAMPOS_IA[papel]}
    if not datos[campo_proveedor]:
        return 'ninguno'
    nombre = dict(PROVEEDORES_IA).get(datos[campo_proveedor], datos[campo_proveedor])
    return f'{nombre}: {datos[campo_rapido] or "—"} (rápido) y {datos[campo_inteligente] or "—"} (inteligente)'


class BrianHerramientasJuanIa(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _ia_del_papel(self, ajustes, papel):
        campo_proveedor, campo_rapido, campo_inteligente = CAMPOS_IA[papel]
        if not ajustes[campo_proveedor]:
            return {'proveedor': None, 'descripcion': 'ninguno: si la IA principal falla, no hay otra que conteste'}
        con_precio = ajustes.precios_por_modelo()
        modelos = {}
        for nivel, campo in (('rapido', campo_rapido), ('inteligente', campo_inteligente)):
            modelo = (ajustes[campo] or '').strip()
            modelos[nivel] = {'modelo': modelo or None, 'precio_cargado': modelo in con_precio,
                              'retirado_por_meta': modelo_retirado(modelo)}
        return {'proveedor': ajustes[campo_proveedor], 'descripcion': describir_ia(ajustes, papel),
                'modelos': modelos}

    @api.model
    def _avisos_ia(self, ajustes):
        avisos, en_uso = [], set()
        for papel, (campo_proveedor, *campos) in CAMPOS_IA.items():
            if not ajustes[campo_proveedor]:
                continue
            for campo in campos:
                modelo = (ajustes[campo] or '').strip()
                en_uso.add(modelo)
                if modelo_retirado(modelo):
                    avisos.append(f'{modelo} ({NOMBRE_DEL_PAPEL[papel]}) es «contributor»: Meta los retira el 16 de '
                                  'diciembre de 2026 y desde entonces no contestan. Cámbialo (p. ej. '
                                  'opcion=meta_ember).')
        sin_precio = sorted(en_uso - set(ajustes.precios_por_modelo()) - {''})
        if sin_precio:
            avisos.append(f'Sin precio cargado: {", ".join(sin_precio)}. Sin precio el Worker no sabe cuánto se gasta: '
                          'la dueña lo carga en Ajustes de Juan › Precios de la IA (nunca una cifra de memoria).')
        return avisos

    @herramienta(
        nombre='ver_ia_de_caleb',
        descripcion='La IA que usa el asistente con las clientas: la principal y el respaldo (proveedor y modelos), si '
                    'cada modelo tiene precio cargado, los avisos y las opciones para cambiarla.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué IA usa el bot? → ver_ia_de_caleb()', '¿cuál es el respaldo de Caleb? → ver_ia_de_caleb()'],
    )
    def _h_ver_ia_de_caleb(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        # Como quien pregunta (sin sudo): solo quien puede leer Ajustes de Juan.
        ajustes.with_env(self.env).check_access('read')
        return {
            'principal': self._ia_del_papel(ajustes, 'principal'),
            'respaldo': self._ia_del_papel(ajustes, 'respaldo'),
            'avisos': self._avisos_ia(ajustes),
            'opciones': {clave: nombre for clave, nombre in OPCIONES_ATAJO_RESPALDO},
            'modelos_de_meta': list(MODELOS_DE_META),
            'como_cambiarla': 'Con cambiar_ia_de_caleb (pide confirmación) o en Ajustes de Juan › Inteligencia '
                              'artificial. Las claves de acceso viven solo en el Worker de Juan.',
        }

    @herramienta(
        nombre='cambiar_ia_de_caleb',
        descripcion='Cambia la IA del asistente (la principal o el respaldo) con una opción de la lista (p. ej. '
                    'meta_ember: Muse Ember 1.1) o con proveedor y modelos. Pide confirmación y queda en el historial.',
        parametros={
            'papel': {'type': 'string', 'description': '«principal» (la que contesta, por defecto) o «respaldo» '
                                                       '(la que entra si la principal falla).'},
            'opcion': {'type': 'string', 'description': f'Una opción de la lista: {OPCIONES}; para quitar el '
                                                        'respaldo, ninguno.'},
            'proveedor': {'type': 'string', 'description': 'Sin opción: anthropic, meta u openai.'},
            'modelo_rapido': {'type': 'string', 'description': 'Sin opción: el nombre exacto del modelo rápido (p. '
                                                               'ej. muse-ember-1.1).'},
            'modelo_inteligente': {'type': 'string', 'description': 'Sin opción: el nombre exacto del modelo '
                                                                    'inteligente (p. ej. muse-spark-1.3).'},
        },
        nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['pon Muse Ember de respaldo del bot → cambiar_ia_de_caleb(papel=respaldo, opcion=meta_ember)',
                  'que Caleb use Ember para lo rápido y Spark para lo difícil → '
                  'cambiar_ia_de_caleb(opcion=meta_ember_spark)'],
    )
    def _h_cambiar_ia_de_caleb(self, papel=None, opcion=None, proveedor=None, modelo_rapido=None,
                               modelo_inteligente=None):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        papel, valores = cambio_de_ia(ajustes, {
            'papel': papel, 'opcion': opcion, 'proveedor': proveedor, 'modelo_rapido': modelo_rapido,
            'modelo_inteligente': modelo_inteligente})
        # Como quien pide (sin sudo): solo quien puede editar Ajustes de Juan.
        ajustes.with_env(self.env).check_access('write')
        antes = describir_ia(ajustes, papel)
        if all((ajustes[campo] or False) == (valor or False) for campo, valor in valores.items()):
            return {'cambiado': False, 'ia': antes,
                    'mensaje': f'Esa ya es {NOMBRE_DEL_PAPEL[papel]} del asistente: no cambié nada.'}
        ajustes.write(valores)
        ahora = describir_ia(ajustes, papel)
        nota = self.env._('🤖 %(quien)s cambió %(papel)s del asistente (por Brian): antes %(antes)s; ahora %(ahora)s.',
                          quien=self.env.user.name, papel=NOMBRE_DEL_PAPEL[papel], antes=antes, ahora=ahora)
        ajustes.message_post(body=Markup('<p>%s</p>') % escape(nota), subtype_xmlid='mail.mt_note')
        return {'cambiado': True, 'antes': antes, 'ahora': ahora, 'avisos': self._avisos_ia(ajustes),
                'mensaje': f'Listo: {NOMBRE_DEL_PAPEL[papel]} del asistente ahora es {ahora}. El Worker lo toma en '
                           'unos minutos (al refrescar la configuración).'}


class BrianPoliticaJuanIa(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_ia_de_caleb(self, argumentos):
        """Un modelo que no sirve (de otro proveedor, «contributor», el respaldo igual a la principal) no llega ni a la
        tarjeta «¿Lo hago?»."""
        cambio_de_ia(self.env['dcasa.juan.ajustes'].obtener(), argumentos)

    def _resumir_cambiar_ia_de_caleb(self, argumentos):
        """La tarjeta «¿Lo hago?»: la IA de ahora y la nueva, y si el modelo nuevo tiene precio cargado."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        papel, valores = cambio_de_ia(ajustes, argumentos)
        cambian = sorted({valores[campo] for campo in CAMPOS_IA[papel][1:]
                          if valores.get(campo) and valores[campo] != ajustes[campo]})
        texto = (f'Cambiar {NOMBRE_DEL_PAPEL[papel]} del asistente (la IA que conversa con las clientas).\n'
                 f'• Ahora: {describir_ia(ajustes, papel)}\n• Nueva: {describir_ia(ajustes, papel, valores)}')
        if cambian:
            texto += (f'\nEl precio de {", ".join(cambian)} queda en 0 (sin precio) hasta que cargues el suyo en '
                      'Ajustes de Juan › Precios de la IA: el de otro modelo no le sirve.')
        return texto
