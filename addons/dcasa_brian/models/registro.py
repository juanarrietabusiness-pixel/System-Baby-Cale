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

Agentes de IA (docs/AGENTES_IA.md): ``agentes=True`` en el decorador abre la herramienta a los
«usuarios agente» (los miembros de un grupo marcado como agente, ver ``agentes.py``). Un usuario agente SOLO ve y corre
las herramientas con ``agentes=True`` (también en ``tools/list`` del MCP); por omisión es ``False``, así que ninguna
herramienta nueva se les abre sin decirlo. Los usuarios normales no cambian. Aun con ``agentes=True``, lo que el dueño
dejó siempre bloqueado (confirmar pagos, borrar o editar el historial) no se les abre (``agentes.py``).

Pensado para modelos pequeños: nombres en español con verbo + objeto, pocos parámetros,
tipos simples, descripciones cortas con ejemplos, y ``catalogo(consulta=…)`` que entrega
solo las herramientas relevantes para el mensaje (ver ``seleccionar``).
"""
import json
import logging
import re
import time
import unicodedata
from contextlib import contextmanager
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.modules import module as modulo_odoo
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

_logger = logging.getLogger(__name__)
# En el contexto: quien llama repite la petición entera si choca con otra transacción (``_repetir_si_choca``).
CLAVE_REPETIR = 'brian_repetir_si_choca'

NIVELES = ('lectura', 'construccion', 'sensible')

# El «turno» de un cliente MCP (ver ``estado_de_turno_mcp``).
MINUTOS_TURNO_MCP = 10
MENSAJE_AGENTE_NO_CONFIRMA = ('Un agente no confirma sus propias acciones sensibles: las confirma una persona de '
                              'Gerencia o un administrador, en el panel de Odoo.')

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
                grupos=(), ejemplos=(), segura_con_adjuntos=False, texto_externo=False, privado=False,
                agentes=False, confirma=False):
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

    ``agentes``: la herramienta también la ve y la corre un usuario agente (un agente de IA por el MCP). Quien la marca
    asegura que es segura para un agente: que devuelve el texto de los clientes como dato (``texto_externo``), sin
    celulares ni adjuntos sensibles, y que sus frenos están en el servidor. Lo sensible sigue quedando «por
    confirmar» y lo confirma una persona (ver ``confirmar_de_agente``).

    ``confirma``: la herramienta CONFIRMA la transacción por dentro. Toda herramienta que le escribe a un cliente por
    WhatsApp la lleva: el envío llama al Worker de Juan y, antes, hace un COMMIT de verdad
    (``dcasa_conversaciones.models.transaccion.confirmar``: el Worker y el puente llaman de vuelta a Odoo y solo ven lo
    confirmado), y un COMMIT destruye los savepoints abiertos. Por eso ``_correr`` NO la envuelve en un savepoint (el
    ``RELEASE`` de después reventaba aunque el mensaje ya había salido y la acción quedaba como error): confirma lo
    anterior (la acción de la bitácora incluida) antes de correrla y, si la herramienta lanza una excepción, deshace de
    verdad lo que ella hizo desde su último COMMIT; lo ya confirmado se queda. Una herramienta que confirma no debe
    correr dentro de un savepoint de quien la llama.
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
            'agentes': bool(agentes),
            'confirma': bool(confirma),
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


def sin_lista_de_grupos(mensaje):
    """El texto de un ``AccessError`` de Odoo sin sus párrafos de «esto lo pueden hacer estos grupos: …» y «pide
    acceso a tu administrador»: el primero dice qué no se pudo; los nombres de los roles de la empresa no son para
    quien llama (un agente de IA, un modelo)."""
    texto = str(mensaje or '')
    return texto.split('\n\n', 1)[0].strip() or texto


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
        """¿Esta herramienta es para el usuario actual? Sus grupos; y si es un usuario agente (un agente de IA), además
        solo las de la lista permitida (``agentes=True``, menos lo que está bloqueado siempre) y con los grupos que
        ``_grupos_de_agente`` pida."""
        usuario = self.env.user
        grupos = spec['grupos']
        if usuario._brian_es_agente():
            if not self._permitida_a_agentes(spec):
                return False
            grupos = self._grupos_de_agente(spec)
        return self._cumple_grupos(usuario, grupos)

    @api.model
    def _cumple_grupos(self, usuario, grupos):
        return all(any(usuario.has_group(g) for g in grupo) if isinstance(grupo, (tuple, list))
                   else usuario.has_group(grupo) for grupo in grupos)

    @api.model
    def _permitida_a_agentes(self, spec):
        """La lista permitida de los agentes: ``agentes=True`` (o el nombre en ``_nombres_para_agentes``) y que no sea
        de lo que está bloqueado SIEMPRE para ellos (confirmar pagos, borrar o editar el historial)."""
        Agentes = self.env['brian.agentes']
        if Agentes.motivo_bloqueo(spec):
            return False
        return bool(spec.get('agentes')) or spec['nombre'] in Agentes.nombres_para_agentes()

    @api.model
    def _grupos_de_agente(self, spec):
        """PUNTO DE EXTENSIÓN. Los grupos que pide la herramienta cuando la usa un usuario agente. Por omisión, los
        suyos (``spec['grupos']``): un agente de Gerencia usa las de Gerencia. Otro módulo lo puede
        sobrescribir (para un agente sin Gerencia): devuelve el mismo formato de ``grupos`` (una tupla; una tupla dentro
        pide ALGUNO de sus grupos)."""
        return spec['grupos']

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
        if not confirmado and self._pide_confirmacion(spec, argumentos):
            resumen = politica.resumir(spec, argumentos)
            if spec['nivel'] != 'sensible':
                resumen = politica.armar_pregunta(
                    spec, argumentos, resumen, por_adjuntos=bool(self.env.context.get('brian_turno_con_adjuntos')))
            accion.marcar('por_confirmar', resumen=resumen)
            return {'ok': False, 'requiere_confirmacion': True, 'accion_id': accion.id, 'resumen': resumen}
        resultado = self._correr(spec, argumentos, accion)
        estado = self.env.context.get('brian_turno_estado')
        if spec.get('texto_externo') and resultado.get('ok') and isinstance(estado, dict):
            estado['texto_externo'] = True   # desde aquí, en este turno, lo de construcción pide visto bueno
        return resultado

    @api.model
    def _pide_confirmacion(self, spec, argumentos=None):
        """Sensibles, siempre. Construcción, también cuando el turno trae adjuntos (contenido de
        terceros: una factura, un Excel, una foto): defensa contra instrucciones escondidas en el
        archivo. Las que solo dejan un borrador revisable van marcadas ``segura_con_adjuntos``.

        Lo que un AGENTE de IA hace y ``brian.politica.exige_persona`` dice que decide siempre una persona
        (descartar a un cliente, por ejemplo) queda por confirmar SIEMPRE, no solo dentro de la ventana de
        minutos que sigue a leer texto de un cliente; vale aunque la herramienta sea ``segura_con_adjuntos``."""
        if spec['nivel'] == 'sensible':
            return True
        if spec['nivel'] != 'construccion':
            return False
        if self.env.user._brian_es_agente() and self.env['brian.politica'].exige_persona(spec, argumentos):
            return True
        if spec.get('segura_con_adjuntos'):
            return False
        contexto = self.env.context
        return bool(contexto.get('brian_turno_con_adjuntos')
                    or (contexto.get('brian_turno_estado') or {}).get('texto_externo'))

    @api.private
    @api.model
    def _transaccion_propia(self):
        """¿Esta ejecución puede confirmar y deshacer la transacción de verdad? No dentro de una prueba (la prueba
        deshace todo al terminar). ``dcasa_conversaciones`` lo cambia para leer lo mismo que ``transaccion.confirmar``
        (y así los simuladores del COMMIT real de las pruebas valen)."""
        return not modulo_odoo.current_test

    @api.private
    @api.model
    def _confirmar_transaccion(self):
        """COMMIT (si se puede). ``dcasa_conversaciones`` lo manda por ``transaccion.confirmar``."""
        if self._transaccion_propia():
            self.env.cr.commit()

    @api.private
    @api.model
    def _deshacer_transaccion(self):
        """ROLLBACK (si se puede). ``dcasa_conversaciones`` lo manda por ``transaccion.deshacer``."""
        if self._transaccion_propia():
            self.env.cr.rollback()

    @contextmanager
    def _aislar_la_ejecucion(self, spec):
        """Dónde corre el método de una herramienta. De ordinario, en un savepoint: si falla, lo que escribió se va y lo
        demás sigue. Una que ``confirma`` (manda un mensaje por WhatsApp: hace COMMIT por dentro) no puede ir en un
        savepoint, porque el COMMIT lo destruye y el ``RELEASE`` de después revienta aunque el mensaje ya salió: se
        confirma antes lo que ya estaba (la acción de la bitácora incluida) y, si el método lanza una excepción, se
        deshace de verdad lo que hizo desde su último COMMIT (lo ya confirmado se queda). En las pruebas
        (``_transaccion_propia`` falso) sí lleva su savepoint."""
        if not (spec.get('confirma') and self._transaccion_propia()):
            with self.env.cr.savepoint():
                yield
            return
        self._confirmar_transaccion()
        try:
            yield
        except Exception:
            self._deshacer_transaccion()
            raise

    @api.model
    def _repetir_si_choca(self, spec, error):
        """¿El error es un choque entre dos transacciones y quien llama repite la petición entera? Solo la API de Juan
        lo pide (``CLAVE_REPETIR`` en el contexto): su petición es UNA herramienta, y al subir el error Odoo la repite
        con una foto nueva de la base. En el chat y Telegram repetir volvería a correr todo el turno: ahí se sigue
        contestando con un error. Una herramienta que ``confirma`` nunca se repite: su mensaje ya pudo salir."""
        return bool(self.env.context.get(CLAVE_REPETIR) and not spec.get('confirma')
                    and isinstance(error, (ConcurrencyError, *PG_CONCURRENCY_EXCEPTIONS_TO_RETRY)))

    @api.model
    def _correr(self, spec, argumentos, accion):
        metodo = getattr(self, spec['metodo'])
        inicio = time.monotonic()

        def ms():
            return int((time.monotonic() - inicio) * 1000)

        try:
            with self._aislar_la_ejecucion(spec):
                datos = metodo(**argumentos)
            json.dumps(datos, default=str)
        except BrianError as error:
            accion.marcar('error', error=str(error), duracion_ms=ms())
            return {'ok': False, 'error': str(error)}
        except (AccessError, UserError, ValidationError) as error:
            mensaje = error.args[0] if error.args else str(error)
            if isinstance(error, AccessError):
                mensaje = sin_lista_de_grupos(mensaje)
            accion.marcar('error', error=mensaje, duracion_ms=ms())
            return {'ok': False, 'error': mensaje}
        except TypeError as error:
            accion.marcar('error', error=str(error), duracion_ms=ms())
            return {'ok': False, 'error': f'Parámetros inválidos para «{spec["nombre"]}». '
                                          f'Sus parámetros son: {describir_parametros(spec)}.'}
        except Exception as error:  # noqa: BLE001 — nunca se cae la conversación
            if self._repetir_si_choca(spec, error):
                raise
            _logger.exception('Brian: fallo en la herramienta %s', spec['nombre'])
            accion.marcar('error', error=repr(error), duracion_ms=ms())
            return {'ok': False, 'error': 'Ocurrió un error inesperado; quedó registrado para revisarlo. '
                                          'Cuéntale a la persona qué intentabas; no lo repitas igual.'}
        accion.marcar('hecha', resultado=datos, duracion_ms=ms())
        return {'ok': True, 'datos': datos}

    # ------------------------------------------------------------------
    # El «turno» de un cliente MCP
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def estado_de_turno_mcp(self):
        """El estado del turno para una llamada por MCP: ``{'canal': 'mcp', 'agente': bool, 'texto_externo': bool}``.

        Un cliente MCP no tiene «turnos» (cada ``tools/call`` es una petición suelta): sin esto, la defensa
        ``texto_externo`` no hacía nada por MCP (el estado del turno solo lo creaba el chat). Aquí el turno es la
        ventana de ``dcasa_brian.mcp_turno_minutos`` minutos (10 de fábrica): si en ese lapso este mismo usuario leyó,
        por MCP, texto que escribió un cliente (una herramienta ``texto_externo``), lo de construcción pide visto bueno
        ahora. Se lee de la auditoría (``brian.accion``), no de la memoria del proceso: vale con varios procesos y
        sobrevive a un reinicio."""
        usuario = self.env.user
        return {'canal': 'mcp', 'agente': bool(usuario._brian_es_agente()),
                'texto_externo': self._leyo_texto_de_clientes_por_mcp(usuario)}

    @api.model
    def _minutos_de_turno_mcp(self):
        try:
            valor = int(self.env['ir.config_parameter'].sudo().get_param(
                'dcasa_brian.mcp_turno_minutos', MINUTOS_TURNO_MCP))
        except (TypeError, ValueError):
            valor = MINUTOS_TURNO_MCP
        return max(valor, 0)

    @api.model
    def _leyo_texto_de_clientes_por_mcp(self, usuario):
        minutos = self._minutos_de_turno_mcp()
        nombres = [nombre for nombre, spec in self._todas().items() if spec.get('texto_externo')]
        if not minutos or not nombres:
            return False
        desde = fields.Datetime.now() - timedelta(minutes=minutos)
        return bool(self.env['brian.accion'].sudo().search_count([
            ('create_uid', '=', usuario.id), ('canal', '=', 'mcp'), ('estado', '=', 'hecha'),
            ('herramienta', 'in', nombres), ('create_date', '>=', desde)], limit=1))

    # ------------------------------------------------------------------
    # Confirmar
    # ------------------------------------------------------------------

    @api.private
    @api.model
    def confirmar(self, accion_id):
        """El humano aprueba una acción sensible propuesta por Brian."""
        accion = self.env['brian.accion'].browse(accion_id).exists()
        if not accion or accion.create_uid != self.env.user or accion.estado != 'por_confirmar':
            return {'ok': False, 'error': 'Esa acción ya no está pendiente de confirmación.'}
        if accion.create_uid._brian_es_agente():
            # Un agente nunca confirma su propia acción: la confirma una persona (``confirmar_de_agente``).
            return {'ok': False, 'error': MENSAJE_AGENTE_NO_CONFIRMA}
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

    # ------------------------------------------------------------------
    # Las acciones sensibles de un agente las confirma una PERSONA
    # ------------------------------------------------------------------

    @api.model
    def _accion_de_agente_para_decidir(self, accion_id):
        """``(acción, error)``: la acción de un agente que espera confirmación, tomada con candado de fila (dos personas
        pulsando «Permitir» a la vez no la corren dos veces), o el error en español si ya no se puede decidir."""
        if isinstance(accion_id, bool) or not isinstance(accion_id, int) or accion_id < 1:
            return None, 'Esa acción ya no está pendiente de confirmación.'
        accion = self.env['brian.accion'].sudo().browse(accion_id).exists()
        if not accion:
            return None, 'Esa acción ya no está pendiente de confirmación.'
        self.env.cr.execute('SELECT id FROM brian_accion WHERE id = %s FOR UPDATE', [accion.id])
        accion.invalidate_recordset()
        if accion.estado != 'por_confirmar':
            return None, 'Esa acción ya no está pendiente de confirmación.'
        agente = accion.create_uid
        persona = self.env.user
        if not agente._brian_es_agente():
            return None, 'Esa acción no es de un agente: la confirma quien la pidió.'
        if agente == persona:
            return None, MENSAJE_AGENTE_NO_CONFIRMA
        if not persona._brian_puede_confirmar_agentes():
            return None, 'Las acciones de un agente las confirma una persona de Gerencia o un administrador: tú no.'
        return accion, None

    @api.private
    @api.model
    def confirmar_de_agente(self, accion_id):
        """Una PERSONA (de Gerencia o un administrador) permite la acción sensible que propuso un agente.

        La acción corre COMO EL AGENTE (con los permisos del agente y su nombre como autor) y queda ``confirmado_por``
        en ``brian.accion``. Nunca la confirma el propio agente ni otro agente (tampoco ``confirmar``, la del dueño, que
        rechaza la acción de un agente). Con los agentes pausados, no corre. Es privado: lo llaman la pantalla, el botón
        del registro y Telegram, que ya saben quién es la persona (``self.env.user``); nunca el MCP.
        """
        accion, error = self._accion_de_agente_para_decidir(accion_id)
        if error:
            return {'ok': False, 'error': error}
        persona, agente = self.env.user, accion.create_uid
        como_agente = self.with_user(agente)
        spec = self._todas().get(accion.herramienta)
        if not spec or not como_agente._disponible(spec):
            accion.marcar('error', error='La herramienta ya no existe o el agente ya no tiene permiso para usarla.')
            return {'ok': False, 'error': 'Esa herramienta ya no está disponible para el agente.'}
        argumentos = json.loads(accion.argumentos or '{}')
        try:
            self.env['brian.politica'].with_user(agente).verificar(spec, argumentos)
        except BrianError as error:
            accion.marcar('bloqueada', error=str(error))
            return {'ok': False, 'error': str(error)}
        # Quién la permitió queda escrito ANTES de correrla: si la herramienta falla, igual se sabe quién dio el visto.
        accion.marcar('por_confirmar', confirmado_por=persona.id)
        return como_agente._correr(spec, argumentos, accion)

    @api.private
    @api.model
    def rechazar_de_agente(self, accion_id):
        """Una persona descarta la acción sensible de un agente (no se hace nada)."""
        accion, error = self._accion_de_agente_para_decidir(accion_id)
        if error:
            return {'ok': False, 'error': error}
        accion.marcar('rechazada', error=f'Rechazada por {self.env.user.name}.')
        return {'ok': True}
