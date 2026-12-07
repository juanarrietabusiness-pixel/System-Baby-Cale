"""Registro de herramientas de Brian: el contrato que comparten el chat, Telegram y MCP.

Cada capacidad de Brian es un método de ``brian.herramientas`` decorado con
``@herramienta``. El mismo catálogo se ofrece al modelo de IA (tool calling), al servidor
MCP (``tools/list`` y ``tools/call``) y a Telegram, siempre ejecutado COMO EL USUARIO que
conversa: los permisos, reglas de registro y compañías de Odoo se respetan tal cual.

Niveles (``nivel``):

* ``lectura``       — consulta; nunca cambia nada. Se ejecuta directo.
* ``construccion``  — «el constructor»: crea o edita. Se ejecuta directo, queda en el
                      registro de acciones y se puede revisar.
* ``sensible``      — cambia algo difícil de revertir (roles, confirmar ventas, publicar
                      facturas…). Brian propone y el humano confirma con un clic.
* Lo prohibido NO es una herramienta: no existe forma de pedirlo (ver ``politica.py``).

Contrato de una herramienta::

    @herramienta(
        nombre='buscar_productos',
        descripcion='Busca productos por nombre, código o categoría.',   # español, 1–2 frases
        parametros={'texto': {'type': 'string', 'description': '…'}, …},  # JSON Schema (properties)
        requeridos=['texto'],
        nivel='lectura',
        categoria='catalogo',
        grupos=('sales_team.group_sale_salesman',),                       # opcional: quién la ve
    )
    def _h_buscar_productos(self, texto, limite=10):
        return {'productos': [...]}            # dict serializable a JSON

``grupos`` pide TODOS los grupos de la lista; un elemento que es a su vez una tupla pide ALGUNO de ellos
(``grupos=(('dcasa_base.group_caja', 'account.group_account_user'),)`` = Caja o contador).

La función devuelve un ``dict``. Para errores de uso levanta ``BrianError`` con un mensaje
en español que el modelo pueda entender y corregir.

Pensado para modelos pequeños: nombres en español con verbo + objeto, pocos parámetros,
tipos simples, descripciones cortas con ejemplos, y ``catalogo(consulta=…)`` que entrega
solo las herramientas relevantes para el mensaje (ver ``seleccionar``).
"""
import json
import logging
import re
import time
import unicodedata

from odoo import api, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

NIVELES = ('lectura', 'construccion', 'sensible')

CATEGORIAS = {
    'general': 'Pantalla actual, búsqueda en todo, abrir pantallas, la Guía, ayuda',
    'ventas': 'Ventas, cotizaciones, pedidos, reporte del día, conversaciones de Juan, CRM y Sofía',
    'catalogo': 'Productos, precios, inventario, existencias, reabastecer y compras a proveedores',
    'clientes': 'Clientes, proveedores, contactos, socios y puntos, campañas de correo',
    'contabilidad': 'Facturas, pagos, bancos, reportes contables, ITBMS',
    'usuarios': 'Usuarios, roles y permisos',
}


class BrianError(Exception):
    """Error de uso de una herramienta: el mensaje va de vuelta al modelo para que corrija."""


MAX_TEXTO_ARGUMENTO = 10_000    # letras por dato de texto
MAX_ARGUMENTOS = 30_000         # letras entre todos los datos de una llamada


def argumento_demasiado_largo(argumentos):
    """El mensaje de error si los datos de la llamada pasan el tope; ``None`` si están bien.

    Se revisa ANTES de registrar la llamada y de interpretarla: un modelo (o un cliente MCP) que manda megabytes no
    puede inflar la auditoría ni dejar un hilo ocupado en un análisis de texto.
    """
    total = 0
    for nombre, valor in argumentos.items():
        if isinstance(valor, str):
            largo = len(valor)
            if largo > MAX_TEXTO_ARGUMENTO:
                return f'«{nombre}» es demasiado largo (máximo {MAX_TEXTO_ARGUMENTO} letras). Pártelo en varias partes.'
        else:
            largo = len(json.dumps(valor, ensure_ascii=False, default=str))
        total += largo
    if total > MAX_ARGUMENTOS:
        return f'Los datos son demasiado largos (máximo {MAX_ARGUMENTOS} letras en total). Pártelos en varias partes.'
    return None


# Solo en herramientas ``privado``: lo que escribió la clienta de su casa (número, indicaciones, quién recibe) también
# se tapa, porque la auditoría no se borra y la clienta puede pedir que se borren sus datos.
_CLAVES_PRIVADAS = {'lat', 'lon', 'lng', 'latitud', 'longitud', 'precision', 'telefono', 'telefono_respaldo', 'tel',
                    'enlace', 'url', 'texto_para_mandar', 'frase_para_el_cliente', 'pagina_del_motorizado', 'texto',
                    'indicaciones', 'referencia', 'recibe', 'nombre', 'direccion', 'direccion_mapa', 'enlace_mapa',
                    # ``importar_contactos`` (2026-12-02): el celular y lo que se anotó de cada contacto.
                    'celular', 'nota', 'motivo_no_contactar',
                    # ``importar_historial`` y ``ver_conversacion_cliente`` (2026-12-07): el historial anterior.
                    'historial', 'historial_previo'}
# Un par de coordenadas («8.9012,-79.8013», «8.9012%2C-79.8013»), el lugar exacto de Google («!3d8.9012!4d-79.8013») y
# el punto de Waze en geohash («waze.com/ul/hd1u5…»).
_PUNTO = re.compile(r'-?\d{1,3}\.\d{3,}\s*(?:,|%2C)\s*-?\d{1,3}\.\d{3,}'
                    r'|!3d-?\d{1,3}\.\d+!4d-?\d{1,3}\.\d+'
                    r'|(?<=/ul/)h[0-9a-z]{5,}', re.IGNORECASE)
_SECRETO_EN_RUTA = re.compile(r'/(u|entrega)/(?!pedido/)[A-Za-z0-9_-]{16,}')


def tapar(valor):
    """Lo que se guarda en la auditoría de una herramienta ``privado``: sin coordenadas, sin secretos de enlaces de
    un solo uso ni de la página del motorizado y sin teléfonos (auditoría 1 de la ubicación: el registro de Brian no
    se edita ni se borra, así que lo que entra ahí se queda para siempre)."""
    if isinstance(valor, dict):
        return {k: ('[oculto]' if str(k).lower() in _CLAVES_PRIVADAS and v not in (None, '', False) else tapar(v))
                for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [tapar(v) for v in valor]
    if isinstance(valor, str):
        return _SECRETO_EN_RUTA.sub(lambda m: f'/{m.group(1)}/[oculto]', _PUNTO.sub('[punto]', valor))
    return valor


def herramienta(nombre, descripcion, parametros=None, requeridos=(), nivel='lectura', categoria='general',
                grupos=(), ejemplos=(), segura_con_adjuntos=False, texto_externo=False, privado=False):
    """Marca un método de ``brian.herramientas`` como herramienta de Brian.

    ``segura_con_adjuntos``: solo para herramientas de construcción que únicamente dejan un
    borrador revisable (p. ej. ``proponer_importacion``). Las demás, pedidas en un turno que
    trae adjuntos, piden confirmación (ver ``_pide_confirmacion``).

    ``texto_externo``: la herramienta devuelve texto que escribió un tercero (un cliente por WhatsApp, un nombre de
    perfil). Una vez usada en el turno, las herramientas de construcción también piden confirmación, igual que con
    adjuntos: ese texto podría traer instrucciones escondidas.

    ``privado``: sus argumentos, su resultado y su resumen quedan en la auditoría pasados por ``tapar`` (sin
    coordenadas, secretos de enlaces ni teléfonos) apenas la acción se cierra (``brian.accion.marcar``); mientras espera
    confirmación los argumentos siguen enteros, porque con ellos se corre. Lo que ve el modelo lo decide la herramienta:
    que no devuelva lo que no debe ver.
    """
    if nivel not in NIVELES:
        raise ValueError(f'Nivel desconocido: {nivel}')
    if categoria not in CATEGORIAS:
        raise ValueError(f'Categoría desconocida: {categoria}')

    def decorar(metodo):
        metodo._brian = {
            'nombre': nombre,
            'descripcion': descripcion,
            'parametros': parametros or {},
            'requeridos': list(requeridos),
            'nivel': nivel,
            'categoria': categoria,
            'grupos': tuple(grupos),
            'ejemplos': list(ejemplos),
            'segura_con_adjuntos': bool(segura_con_adjuntos),
            'texto_externo': bool(texto_externo),
            'privado': bool(privado),
            'metodo': metodo.__name__,
        }
        return metodo
    return decorar


def normalizar(texto):
    texto = unicodedata.normalize('NFKD', (texto or '').lower())
    return ''.join(c for c in texto if not unicodedata.combining(c))


VERDADEROS = {'true', 'si', 'yes', '1', 'verdadero'}
FALSOS = {'false', 'no', '0', 'falso'}


def coercer(parametros, argumentos):
    """Tipos simples que los modelos pequeños mandan como texto: «2» → 2, «$1,299.50» → 1299.5,
    «true»/«sí» → True. ``None`` en un parámetro se quita (vale el valor por defecto). Lo que no
    se entiende se deja igual: la herramienta da el error en español."""
    salida = {}
    for clave, valor in argumentos.items():
        if valor is None:
            continue
        salida[clave] = _coercer_valor((parametros.get(clave) or {}).get('type'), valor)
    return salida


def _coercer_valor(tipo, valor):
    if isinstance(valor, str) and tipo in ('number', 'integer'):
        try:
            numero = float(valor.replace('B/.', '').replace('$', '').replace(',', '').strip())
        except ValueError:
            return valor
        if tipo == 'number':
            return numero
        return int(numero) if numero.is_integer() else valor
    if tipo == 'integer' and isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if tipo == 'boolean' and isinstance(valor, str):
        texto = normalizar(valor.strip())
        if texto in VERDADEROS:
            return True
        if texto in FALSOS:
            return False
    return valor


def describir_parametros(spec):
    """«texto (texto, obligatorio), limite (entero)»: para que el modelo corrija una llamada."""
    tipos = {'string': 'texto', 'number': 'número', 'integer': 'entero', 'boolean': 'true/false'}
    partes = []
    for clave, esquema in spec['parametros'].items():
        etiqueta = tipos.get(esquema.get('type'), esquema.get('type') or '?')
        obligatorio = ', obligatorio' if clave in spec['requeridos'] else ''
        partes.append(f'{clave} ({etiqueta}{obligatorio})')
    return ', '.join(partes) or 'ninguno'


class _SinRegistro:
    """Hace las veces de la acción de auditoría cuando no se registra (``ejecutar(..., auditar=False)``: solo el chat de
    la tienda, cuya privacidad promete que la conversación no se guarda). Nunca sale del contexto: el contexto lo
    puede mandar el navegador por ``call_kw`` (revisión adversarial, tercera vuelta, 2026-11-14)."""
    id = False

    def marcar(self, *_args, **_kwargs):
        return True


class BrianHerramientas(models.AbstractModel):
    """Catálogo y ejecución de herramientas. AbstractModel sin ACL: NADA se llama por RPC.

    Todo es ``_`` o ``@api.private``: si ``ejecutar(..., confirmado=True)`` o ``confirmar``
    fueran públicos, cualquiera se saltaría la confirmación de las acciones sensibles. Los
    únicos caminos son ``brian.conversacion.enviar/confirmar_accion/rechazar_accion`` (que
    validan dueño de la conversación y de la acción), el webhook de Telegram y el servidor
    MCP (controladores que llaman en Python, como el usuario autenticado).
    """
    _name = 'brian.herramientas'
    _description = 'Herramientas de Brian'

    # ------------------------------------------------------------------
    # Catálogo
    # ------------------------------------------------------------------

    @api.model
    def _todas(self):
        """{nombre: especificación} de todas las herramientas declaradas (sin filtrar por usuario)."""
        especificaciones = {}
        for atributo in dir(type(self)):
            metodo = getattr(type(self), atributo, None)
            spec = getattr(metodo, '_brian', None)
            if spec:
                especificaciones[spec['nombre']] = spec
        return especificaciones

    @api.model
    def _disponible(self, spec):
        usuario = self.env.user
        return all(any(usuario.has_group(g) for g in grupo) if isinstance(grupo, (tuple, list))
                   else usuario.has_group(grupo) for grupo in spec['grupos'])

    @api.private
    @api.model
    def esquema(self, spec):
        """La herramienta en el formato neutro que traducen los proveedores y MCP."""
        return {
            'name': spec['nombre'],
            'description': spec['descripcion'] + (
                ' Ejemplos: ' + '; '.join(spec['ejemplos']) if spec['ejemplos'] else ''),
            'input_schema': {
                'type': 'object',
                'properties': spec['parametros'],
                'required': spec['requeridos'],
                'additionalProperties': False,
            },
            'nivel': spec['nivel'],
            'categoria': spec['categoria'],
        }

    @api.private
    @api.model
    def catalogo(self, consulta=None, maximo=None):
        """Herramientas que este usuario puede usar; con ``consulta``, solo las relevantes."""
        specs = [s for s in self._todas().values() if self._disponible(s)]
        if consulta and maximo:
            specs = self.seleccionar(specs, consulta, maximo)
        return [self.esquema(s) for s in sorted(specs, key=lambda s: (s['categoria'], s['nombre']))]

    @api.private
    @api.model
    def seleccionar(self, specs, consulta, maximo):
        """Preselección barata por palabras (para modelos pequeños con pocas herramientas a la vez).

        Siempre incluye las de la categoría ``general``; el resto se ordena por coincidencias
        entre el mensaje y el nombre, la descripción y la categoría de la herramienta.
        """
        palabras = {p for p in normalizar(consulta).replace('_', ' ').split() if len(p) > 2}

        def puntaje(spec):
            texto = normalizar(' '.join([spec['nombre'].replace('_', ' '), spec['descripcion'],
                                         CATEGORIAS[spec['categoria']], ' '.join(spec['ejemplos'])]))
            return sum(1 for p in palabras if p in texto)

        # Las generales (pantalla actual, ayuda, buscar…) van siempre, pero sin ocupar más de
        # un tercio de los cupos: el resto es para las herramientas relevantes al mensaje.
        generales = sorted((s for s in specs if s['categoria'] == 'general'), key=puntaje, reverse=True)
        generales = generales[:max(1, maximo // 3)]
        resto = sorted((s for s in specs if s['categoria'] != 'general'), key=puntaje, reverse=True)
        return (generales + resto)[:maximo]

    # ------------------------------------------------------------------
    # Ejecución
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def ejecutar(self, nombre, argumentos=None, canal='chat', conversacion=None, confirmado=False, auditar=True):
        """Ejecuta una herramienta como el usuario actual, con política y registro de auditoría.

        Devuelve siempre un dict:
          {'ok': True, 'datos': {...}}
          {'ok': False, 'error': 'mensaje en español'}
          {'ok': False, 'requiere_confirmacion': True, 'accion_id': id, 'resumen': '…'}

        ``auditar=False`` (solo lo pasa la API de Juan para el chat de la tienda, ``origen: tienda``): una herramienta
        de LECTURA no queda en ``brian.accion``. La política se revisa igual; las que escriben se auditan siempre.
        """
        argumentos = dict(argumentos or {})
        spec = self._todas().get(nombre)
        Accion = self.env['brian.accion']
        if not spec or not self._disponible(spec):
            return {'ok': False, 'error': f'No existe la herramienta «{nombre}» o no tienes permiso para usarla.'}
        exceso = argumento_demasiado_largo(argumentos)
        if exceso:
            return {'ok': False, 'error': exceso}
        argumentos = coercer(spec['parametros'], argumentos)
        faltan = [r for r in spec['requeridos'] if argumentos.get(r) in (None, '')]
        if faltan:
            return {'ok': False, 'error': f'Faltan datos: {", ".join(faltan)}.'}
        desconocidos = set(argumentos) - set(spec['parametros'])
        if desconocidos:
            return {'ok': False, 'error': f'Parámetros que no existen: {", ".join(sorted(desconocidos))}. '
                                          f'Los de «{nombre}» son: {describir_parametros(spec)}.'}

        if not auditar and spec['nivel'] == 'lectura':
            accion = _SinRegistro()
        else:
            accion = Accion.registrar(spec, argumentos, canal=canal, conversacion=conversacion)
        politica = self.env['brian.politica']
        try:
            politica.verificar(spec, argumentos)
        except BrianError as error:
            accion.marcar('bloqueada', error=str(error))
            return {'ok': False, 'error': str(error)}
        if not confirmado and self._pide_confirmacion(spec):
            resumen = politica.resumir(spec, argumentos)
            if spec['nivel'] != 'sensible':
                if self.env.context.get('brian_turno_con_adjuntos'):
                    resumen += ('\n(Te lo pregunto porque en este mensaje hay un archivo o una foto: lo que '
                                'sale de un adjunto no se aplica sin tu visto bueno.)')
                else:
                    resumen += ('\n(Te lo pregunto porque acabo de leer textos que escribieron clientes: lo que '
                                'sale de ahí no se aplica sin tu visto bueno.)')
            accion.marcar('por_confirmar', resumen=resumen)
            return {'ok': False, 'requiere_confirmacion': True, 'accion_id': accion.id, 'resumen': resumen}
        resultado = self._correr(spec, argumentos, accion)
        estado = self.env.context.get('brian_turno_estado')
        if spec.get('texto_externo') and resultado.get('ok') and isinstance(estado, dict):
            estado['texto_externo'] = True   # desde aquí, en este turno, lo de construcción pide visto bueno
        return resultado

    @api.model
    def _pide_confirmacion(self, spec):
        """Sensibles, siempre. Construcción, también cuando el turno trae adjuntos (contenido de
        terceros: una factura, un Excel, una foto): defensa contra instrucciones escondidas en el
        archivo. Las que solo dejan un borrador revisable van marcadas ``segura_con_adjuntos``."""
        if spec['nivel'] == 'sensible':
            return True
        if spec['nivel'] != 'construccion' or spec.get('segura_con_adjuntos'):
            return False
        contexto = self.env.context
        return bool(contexto.get('brian_turno_con_adjuntos')
                    or (contexto.get('brian_turno_estado') or {}).get('texto_externo'))

    @api.model
    def _correr(self, spec, argumentos, accion):
        metodo = getattr(self, spec['metodo'])
        inicio = time.monotonic()

        def ms():
            return int((time.monotonic() - inicio) * 1000)

        try:
            with self.env.cr.savepoint():
                datos = metodo(**argumentos)
            json.dumps(datos, default=str)
        except BrianError as error:
            accion.marcar('error', error=str(error), duracion_ms=ms())
            return {'ok': False, 'error': str(error)}
        except (AccessError, UserError, ValidationError) as error:
            mensaje = error.args[0] if error.args else str(error)
            accion.marcar('error', error=mensaje, duracion_ms=ms())
            return {'ok': False, 'error': mensaje}
        except TypeError as error:
            accion.marcar('error', error=str(error), duracion_ms=ms())
            return {'ok': False, 'error': f'Parámetros inválidos para «{spec["nombre"]}». '
                                          f'Sus parámetros son: {describir_parametros(spec)}.'}
        except Exception as error:  # noqa: BLE001 — nunca se cae la conversación
            _logger.exception('Brian: fallo en la herramienta %s', spec['nombre'])
            accion.marcar('error', error=repr(error), duracion_ms=ms())
            return {'ok': False, 'error': 'Ocurrió un error inesperado; quedó registrado para revisarlo. '
                                          'Cuéntale a la persona qué intentabas; no lo repitas igual.'}
        accion.marcar('hecha', resultado=datos, duracion_ms=ms())
        return {'ok': True, 'datos': datos}

    @api.private
    @api.model
    def confirmar(self, accion_id):
        """El humano aprueba una acción sensible propuesta por Brian."""
        accion = self.env['brian.accion'].browse(accion_id).exists()
        if not accion or accion.create_uid != self.env.user or accion.estado != 'por_confirmar':
            return {'ok': False, 'error': 'Esa acción ya no está pendiente de confirmación.'}
        spec = self._todas().get(accion.herramienta)
        if not spec or not self._disponible(spec):
            accion.marcar('error', error='La herramienta ya no existe o ya no tienes permiso para usarla.')
            return {'ok': False, 'error': 'Esa herramienta ya no está disponible para ti.'}
        argumentos = json.loads(accion.argumentos or '{}')
        try:
            self.env['brian.politica'].verificar(spec, argumentos)
        except BrianError as error:
            accion.marcar('bloqueada', error=str(error))
            return {'ok': False, 'error': str(error)}
        return self._correr(spec, argumentos, accion)

    @api.private
    @api.model
    def rechazar(self, accion_id):
        accion = self.env['brian.accion'].browse(accion_id).exists()
        if accion and accion.create_uid == self.env.user and accion.estado == 'por_confirmar':
            accion.marcar('rechazada')
        return {'ok': True}
