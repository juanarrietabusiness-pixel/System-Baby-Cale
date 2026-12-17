"""Brian/MCP: el conocimiento del asistente de clientes (*Conversaciones › Conocimiento del bot*, 2026-12-04).

Regla del dueño: todo lo que se hace en el panel se puede hacer también por MCP. Hasta hoy el conocimiento solo se
cargaba desde la pantalla (``docs/BABY_CALEB.md``, «Conocimiento por MCP», 2026-11-18).

* ``ver_conocimiento`` (lectura): lista o busca entradas con el contenido que usa el asistente (``contenido_vigente``),
  recortado en la lista; con un id o un título exacto, la entrada entera.
* ``ensenar_a_caleb`` (construcción): enseña un tema (``tema`` = título, ``como_preguntan`` = etiquetas, ``respuesta`` =
  contenido). Si ya hay una entrada de ese tema (mismo título sin mirar mayúsculas ni acentos, activa o apagada) la
  actualiza y la enciende; si no, crea una ``manual`` activa. Las automáticas no se pisan.
* ``cambiar_conocimiento`` (construcción): título, contenido, etiquetas o encenderla/apagarla. Las automáticas
  (``socios`` y ``tienda``) se arman solas con datos vivos: su contenido no se escribe, pero se apagan y se encienden.
* «Siempre a la vista» (``siempre_a_la_vista``, 2026-12-17): ``ver_conocimiento`` lo muestra y ``ensenar_a_caleb`` y
  ``cambiar_conocimiento`` lo ponen o lo quitan. Lo marcado el asistente lo tiene delante sin buscarlo
  (``conocimiento_fijo`` de ``/config``), con un tope de letras: si una entrada no cabe, la respuesta lo avisa.
* ``borrar_conocimiento`` (construcción): quita una entrada APAGÁNDOLA (``activo=False``): reversible con
  ``cambiar_conocimiento``; nunca se borra un registro de la base.

El asistente consulta la base al momento (``dcasa.conocimiento._buscar``): lo que se enseña o se quita vale desde ya,
sin despliegue.

Solo Gerencia de ventas (los mismos que ven la pantalla), como quien pide (sin sudo): el acceso lo revisa Odoo con
``check_access``. Cada escritura deja una nota en el historial de la entrada («por Brian») y queda en el registro de
acciones de Brian; las validaciones del modelo (contenido obligatorio, ``MAX_CONTENIDO``) se respetan tal cual.

Tres cuidados de la revisión del 2026-12-08 (traídos de D'CASA, donde un revisor aparte los encontró):

* El asistente lee de cada entrada solo las primeras ``MAX_CONOCIMIENTO`` letras (``herramientas_juan``): lo que se
  escribe por aquí no pasa de ahí (la pantalla admite más, y ``ver_conocimiento`` avisa cuando una entrada se pasa).
* Las cifras del programa Socios viven solo en ``puntos.json`` y las dice la entrada automática «socios» (regla 1 de
  Socios): un contenido que habla de puntos, canjes o referidos con un número al lado se rechaza.
* Un agente de IA no cambia lo que sabe el asistente aunque se le abra la herramienta
  (``brian.agentes.motivo_bloqueo``).
"""
import re

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from . import conocimiento_texto as C
from .conocimiento import MAX_CONOCIMIENTO_FIJO, MAX_CONTENIDO, exigir_gerencia
from .herramientas_juan import MAX_CONOCIMIENTO
from .publico import normalizar

GERENCIA = ('sales_team.group_sale_manager',)
MAX_ENTRADAS = 15           # entradas por respuesta de ver_conocimiento (afinar con «buscar»)
MAX_LETRAS_LISTA = 300      # letras del contenido de cada entrada en la lista (la entrada sola va entera)
MAX_EXACTAS = 3             # entradas enteras cuando varias comparten el título exacto
MAX_TITULO = 200
MAX_ETIQUETAS = 500
AUTOMATICAS = {
    'socios': 'las reglas de Socios (puntos.json)',
    'tienda': 'los datos de la tienda (empresa y Ajustes de Juan)',
}
_ID = re.compile(r'#?\s*(\d{1,9})')
# Lo que se escribe por Brian no pasa de lo que el asistente alcanza a leer de cada entrada.
MAX_RESPUESTA = min(MAX_CONTENIDO, MAX_CONOCIMIENTO)
# Las palabras del programa Socios y una cifra cerca (a ``CERCA_DE_SOCIOS`` letras): «10 puntos», «canje desde 500».
# No cuentan los teléfonos (6123-4567, 61234567) ni «punto de venta/entrega»: no son cifras del programa.
_SOCIOS = re.compile(r'\b(?:soci[oa]s?|puntos?(?!\s+de\s+(?:venta|entrega|encuentro|retiro))|pts|canjes?|canjea\w*|'
                     r'referidos?|padrinos?)\b')
_CIFRA = re.compile(r'(?<![\d\-])\d{1,5}(?:[.,]\d+)?(?![\d\-])|%')
CERCA_DE_SOCIOS = 60


def clave_titulo(texto):
    """Un título para comparar: sin mayúsculas, sin acentos y con los espacios normales."""
    return ' '.join(normalizar(texto).split())


def leer_etiquetas(valor):
    """«horario, dirección» o ``['horario', 'dirección']`` → ``'horario, dirección'``: sin vacías ni repetidas."""
    if isinstance(valor, str):
        partes = valor.split(',')
    elif isinstance(valor, (list, tuple)) and all(isinstance(p, str) for p in valor):
        partes = [trozo for p in valor for trozo in p.split(',')]
    else:
        raise BrianError('Las etiquetas van como texto separado por comas, p. ej. «horario, dirección, ubicación».')
    vistas, limpias = set(), []
    for parte in partes:
        etiqueta = ' '.join(parte.split())
        if etiqueta and clave_titulo(etiqueta) not in vistas:
            vistas.add(clave_titulo(etiqueta))
            limpias.append(etiqueta)
    texto = ', '.join(limpias)
    if len(texto) > MAX_ETIQUETAS:
        raise BrianError(f'Las etiquetas admiten hasta {MAX_ETIQUETAS} letras: deja las palabras con las que más lo '
                         'preguntan.')
    return texto


def leer_titulo(valor):
    titulo = ' '.join(str(valor or '').split())
    if not titulo:
        raise BrianError('Falta el título (el tema): cómo se llama, p. ej. «Horario de envíos».')
    if len(titulo) > MAX_TITULO:
        raise BrianError(f'El título admite hasta {MAX_TITULO} letras: lo largo va en el contenido.')
    return titulo


def cifra_de_socios(texto):
    """La palabra del programa Socios que tiene una cifra cerca, o ``None``."""
    plano = normalizar(texto)
    for palabra in _SOCIOS.finditer(plano):
        if _CIFRA.search(plano[max(0, palabra.start() - CERCA_DE_SOCIOS):palabra.end() + CERCA_DE_SOCIOS]):
            return palabra.group(0)
    return None


def leer_contenido(valor, titulo):
    contenido = str(valor or '').strip()
    if not contenido:
        raise BrianError(f'Falta el contenido (la respuesta): qué debe decir el asistente sobre «{titulo}».')
    if len(contenido) > MAX_RESPUESTA:
        raise BrianError(f'El contenido admite hasta {MAX_RESPUESTA} letras (trae {len(contenido)}): el asistente no '
                         'lee más de eso por entrada. Parte el tema en dos entradas.')
    palabra = cifra_de_socios(contenido)
    if palabra:
        raise BrianError(f'El contenido habla de «{palabra}» con una cifra al lado. Las cifras del programa Socios '
                         '(puntos, canjes, referidos) salen solas de las reglas del programa (puntos.json) en la '
                         'entrada automática «socios»: no se escriben a mano, porque se desfasarían. Quita la cifra '
                         '(p. ej. «pregunte sus puntos por aquí») o pide el cambio de la regla.')
    return contenido


class BrianHerramientasConocimiento(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Ayudantes
    # ------------------------------------------------------------------

    @api.model
    def _conocimiento_modelo(self, operacion):
        """El modelo como quien pide (sin sudo), con su permiso revisado por Odoo."""
        exigir_gerencia(self.env)
        Conocimiento = self.env['dcasa.conocimiento']
        Conocimiento.check_access(operacion)
        return Conocimiento

    @api.model
    def _conocimiento_fila(self, entrada, completo=False):
        contenido = entrada.contenido_vigente or ''
        limite = MAX_CONTENIDO if completo else MAX_LETRAS_LISTA
        fila = {
            'id': entrada.id,
            'titulo': entrada.titulo,
            'activo': entrada.activo,
            'siempre_a_la_vista': entrada.siempre_a_la_vista,
            'fuente': entrada.fuente,
            'etiquetas': entrada.etiquetas or '',
            'ultima_revision': fields.Date.to_string(entrada.ultima_revision) if entrada.ultima_revision else None,
            'contenido': contenido if len(contenido) <= limite else contenido[:limite].rstrip() + '…',
        }
        if len(contenido) > limite:
            fila['contenido_recortado'] = True
        if entrada.fuente in AUTOMATICAS:
            fila['se_arma_sola'] = f'Con {AUTOMATICAS[entrada.fuente]}: su contenido no se escribe a mano.'
        if len(contenido) > MAX_CONOCIMIENTO:
            fila['asistente_no_lee_todo'] = (f'Tiene {len(contenido)} letras y el asistente lee solo las primeras '
                                             f'{MAX_CONOCIMIENTO}: lo de después no lo usa. Conviene partirla.')
        if completo and entrada.nota:
            fila['nota_interna'] = entrada.nota
        return fila

    @api.model
    def _conocimiento_avisos(self, entrada, datos, anterior=None):
        """Lo que Gerencia debe saber tras escribir: el contenido que había (para volver atrás) y si la nota interna
        dice que la entrada espera una aprobación."""
        if anterior is not None and anterior != (entrada.contenido or ''):
            datos['contenido_anterior'] = anterior
        if entrada.activo and 'PENDIENTE' in (entrada.nota or '').upper():
            datos['aviso'] = ('Ojo: la nota interna de esta entrada dice que está pendiente («'
                              f'{(entrada.nota or "").strip()[:120]}»). Confirma con el dueño que el texto está '
                              'aprobado antes de dejarla encendida.')
        fuera = self._conocimiento_fuera_de_la_vista()
        if entrada in fuera:
            datos['aviso_a_la_vista'] = self._conocimiento_aviso_fuera(fuera)
        return datos

    @api.model
    def _conocimiento_fuera_de_la_vista(self):
        """Las entradas marcadas «Siempre a la vista» que no caben en el tope (el asistente no las tiene delante)."""
        return self.env['dcasa.conocimiento']._conocimiento_fijo()[1]

    @staticmethod
    def _conocimiento_aviso_fuera(fuera):
        cuales = ', '.join(f'«{e.titulo}» (id {e.id})' for e in fuera[:10])
        return (f'No caben todas las entradas «Siempre a la vista» (hasta {MAX_CONOCIMIENTO_FIJO} letras entre todas): '
                f'el asistente no tiene delante {cuales}; las sigue encontrando si las busca. Quítale la marca a '
                'alguna (cambiar_conocimiento(entrada=…, siempre_a_la_vista=false)) o acórtalas.')

    @api.model
    def _conocimiento_abrir(self, entrada=None):
        """El botón «Abrir»: la entrada, o la pantalla Conocimiento del bot si quien pregunta la ve."""
        if entrada:
            return {'modelo': 'dcasa.conocimiento', 'res_id': entrada.id, 'titulo': entrada.titulo}
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_conocimiento', raise_if_not_found=False)
        if menu and self._b_menu_visible(menu):
            return self._b_destino_de_menu(menu, 'Conocimiento del bot')
        return None

    @api.model
    def _conocimiento_exactas(self, Conocimiento, texto):
        """Las entradas que nombra ``texto`` tal cual: por id (``12`` o ``#12``) o por título exacto (sin mirar
        mayúsculas ni acentos). Vacío si no nombra ninguna."""
        numero = _ID.fullmatch(texto)
        if numero:
            entrada = Conocimiento.browse(int(numero.group(1))).exists()
            if entrada:
                return entrada
        clave = clave_titulo(texto)
        return Conocimiento.search([]).filtered(lambda e: clave_titulo(e.titulo) == clave)

    @api.model
    def _conocimiento_entrada(self, Conocimiento, entrada):
        """La entrada que se va a cambiar, por id o por título exacto; si no hay una sola, el error dice qué hacer."""
        if isinstance(entrada, bool) or not isinstance(entrada, (str, int)):
            raise BrianError('«entrada» es el id de la entrada (p. ej. 12) o su título exacto.')
        texto = ' '.join(str(entrada).split())
        if not texto:
            raise BrianError('Dime qué entrada: su id (p. ej. 12) o su título exacto (búscala con ver_conocimiento).')
        encontradas = self._conocimiento_exactas(Conocimiento, texto)
        if len(encontradas) > 1:
            activas = encontradas.filtered('activo')
            if len(activas) == 1:
                return activas
            cuales = '; '.join(f'id {e.id} ({"activa" if e.activo else "apagada"})' for e in encontradas[:10])
            raise BrianError(f'Hay varias entradas con el título «{texto[:80]}»: dime cuál por su id ({cuales}).')
        if not encontradas:
            raise BrianError(f'No encontré la entrada «{texto[:80]}». Búscala con ver_conocimiento y usa su id o su '
                             'título exacto.')
        return encontradas

    @api.model
    def _conocimiento_activa_con_titulo(self, Conocimiento, titulo, sin=None):
        """Otra entrada ACTIVA con el mismo título (sin mirar mayúsculas ni acentos), o vacío."""
        clave = clave_titulo(titulo)
        return Conocimiento.search([('activo', '=', True)]).filtered(
            lambda e: e != sin and clave_titulo(e.titulo) == clave)[:1]

    @api.model
    def _conocimiento_cambios(self, registro, titulo, contenido, etiquetas, activo, siempre_a_la_vista=None):
        """``(valores, cambios)``: solo lo que de verdad cambia (validado) y cómo se dice en el historial."""
        valores, cambios = {}, []
        if titulo is not None:
            titulo = leer_titulo(titulo)
            if titulo != registro.titulo:
                valores['titulo'] = titulo
                cambios.append(self.env._('el título'))
        if contenido is not None:
            contenido = leer_contenido(contenido, valores.get('titulo', registro.titulo))
            if contenido != (registro.contenido or ''):
                valores['contenido'] = contenido
                cambios.append(self.env._('el contenido'))
        if etiquetas is not None:
            etiquetas = leer_etiquetas(etiquetas)
            if etiquetas != (registro.etiquetas or ''):
                valores['etiquetas'] = etiquetas or False
                cambios.append(self.env._('las etiquetas'))
        if activo is not None and activo != registro.activo:
            valores['activo'] = activo
            cambios.append(self.env._('la encendió') if activo else self.env._('la apagó'))
        if siempre_a_la_vista is not None and siempre_a_la_vista != registro.siempre_a_la_vista:
            valores['siempre_a_la_vista'] = siempre_a_la_vista
            cambios.append(self.env._('la puso siempre a la vista') if siempre_a_la_vista
                           else self.env._('le quitó «siempre a la vista»'))
        return valores, cambios

    @api.model
    def _conocimiento_nota(self, entrada, texto):
        """La nota del historial de la entrada: quién y qué, «por Brian» (como ``cambiar_enlace_de_pago``)."""
        entrada.message_post(body=Markup('<p>%s</p>') % escape(texto), subtype_xmlid='mail.mt_note')

    # ------------------------------------------------------------------
    # ver_conocimiento
    # ------------------------------------------------------------------

    @herramienta(
        nombre='ver_conocimiento',
        descripcion='Lo que sabe el asistente de clientes (Conocimiento del bot): lista o busca entradas por título, '
                    'etiquetas o contenido, con el texto que usa y si está siempre a la vista. Con un id o un título '
                    'exacto, la entrada entera.',
        parametros={
            'buscar': {'type': 'string', 'description': 'Palabras a buscar, o el id o el título exacto de una '
                                                        'entrada. Vacío: todas.'},
            'incluir_apagadas': {'type': 'boolean', 'description': 'true para ver también las apagadas (el '
                                                                   'asistente no las usa).'},
        },
        nivel='lectura', categoria='ventas', grupos=GERENCIA,
        ejemplos=['¿qué sabe el bot de los envíos? → ver_conocimiento(buscar="envíos")',
                  'muéstrame la entrada 12 entera → ver_conocimiento(buscar="12")'],
    )
    def _h_ver_conocimiento(self, buscar=None, incluir_apagadas=False):
        if not isinstance(incluir_apagadas, bool):
            raise BrianError('«incluir_apagadas» es true o false.')
        Conocimiento = self._conocimiento_modelo('read')
        texto = ' '.join(str(buscar if buscar is not None else '').split())
        exactas = self._conocimiento_exactas(Conocimiento, texto) if texto else Conocimiento
        if exactas:
            datos = {'entradas': [self._conocimiento_fila(e, completo=True) for e in exactas[:MAX_EXACTAS]],
                     'completo': True}
            if len(exactas) > MAX_EXACTAS:
                datos['nota'] = (f'Hay {len(exactas)} entradas con ese título: muestro {MAX_EXACTAS}; pide las demás '
                                 'por su id.')
            abrir = self._conocimiento_abrir(exactas[0] if len(exactas) == 1 else None)
            if abrir:
                datos['abrir'] = abrir
            return datos
        todas = Conocimiento.search([])
        activas = len(todas.filtered('activo'))
        a_la_vista = todas.filtered(lambda e: e.activo and e.siempre_a_la_vista)
        candidatas = todas if incluir_apagadas else todas.filtered('activo')
        if texto:
            candidatas = self._conocimiento_buscar_en(candidatas, texto)
        filas = [self._conocimiento_fila(e) for e in candidatas[:MAX_ENTRADAS]]
        datos = {
            'total': len(candidatas),
            'mostradas': len(filas),
            'activas_en_total': activas,
            'apagadas_en_total': len(todas) - activas,
            'siempre_a_la_vista_en_total': len(a_la_vista),
            'entradas': filas,
        }
        fuera = self._conocimiento_fuera_de_la_vista() if a_la_vista else Conocimiento
        if fuera:
            datos['aviso_a_la_vista'] = self._conocimiento_aviso_fuera(fuera)
        notas = self._conocimiento_notas_de_la_lista(todas, activas, candidatas, filas, incluir_apagadas)
        if notas:
            datos['nota'] = ' '.join(notas)
        abrir = self._conocimiento_abrir()
        if abrir:
            datos['abrir'] = abrir
        return datos

    @staticmethod
    def _conocimiento_notas_de_la_lista(todas, activas, candidatas, filas, incluir_apagadas):
        """Lo que ``ver_conocimiento`` explica de la lista: vacía, sin coincidencias, recortada o con apagadas."""
        notas = []
        if not todas:
            notas.append('El asistente todavía no tiene conocimiento: enséñale el primer tema con ensenar_a_caleb.')
        elif not candidatas:
            notas.append('Ninguna entrada coincide' + ('' if incluir_apagadas else ' entre las activas') + '.')
        if len(candidatas) > MAX_ENTRADAS:
            notas.append(f'Muestro {MAX_ENTRADAS} de {len(candidatas)}: afina con «buscar».')
        if any(f.get('contenido_recortado') for f in filas):
            notas.append(f'En la lista el contenido va recortado a {MAX_LETRAS_LISTA} letras: pide la entrada por su '
                         'id para verla entera.')
        if not incluir_apagadas and len(todas) > activas:
            notas.append(f'Hay {len(todas) - activas} apagadas que no muestro (incluir_apagadas=true).')
        return notas

    @api.model
    def _conocimiento_buscar_en(self, entradas, texto):
        """Las que hablan de ``texto``, la mejor primero: las mismas palabras y pesos que la búsqueda del asistente
        (``conocimiento_texto.puntuar``: título y etiquetas pesan más que el contenido). Si el texto no tiene palabras
        significativas («de», «la»), se busca tal cual dentro del título, las etiquetas o el contenido."""
        if not C.tokens(texto):
            aguja = normalizar(texto)
            return entradas.filtered(lambda e: aguja in normalizar(
                ' '.join((e.titulo or '', e.etiquetas or '', e.contenido_vigente or ''))))
        puntuadas = []
        for entrada in entradas:
            puntos = C.puntuar(texto, entrada.titulo, entrada.etiquetas or '', entrada.contenido_vigente or '')
            if puntos:
                puntuadas.append((-puntos, not entrada.activo, clave_titulo(entrada.titulo), entrada.id))
        puntuadas.sort()
        return entradas.browse([fila[-1] for fila in puntuadas])

    # ------------------------------------------------------------------
    # ensenar_a_caleb
    # ------------------------------------------------------------------

    @herramienta(
        nombre='ensenar_a_caleb',
        descripcion='Le enseña un tema a Caleb, el asistente de clientes: actualiza la entrada de ese tema en '
                    'Conocimiento del bot (y la enciende) o la crea; la usa al instante. Con pregunta_id o '
                    'conversacion, lo pendiente sale de Preguntas sin respuesta.',
        parametros={
            'tema': {'type': 'string', 'description': 'El tema, que es el título de la entrada: «Horario de envíos».'},
            'como_preguntan': {'type': 'string', 'description': 'Cómo lo preguntan las clientas, separado por comas '
                                                                '(se suma a lo que ya tenía): «envío hoy, delivery».'},
            'respuesta': {'type': 'string', 'description': f'Lo que Caleb debe contestar, tal cual lo dio Gerencia '
                                                           f'(hasta {MAX_RESPUESTA} letras; sin cifras de puntos ni '
                                                           'de Socios). Reemplaza la de antes.'},
            # Pedido del jefe (2026-12-04, 2.1 y 2.4): enseñar desde la lista o la conversación la saca de la lista.
            'pregunta_id': {'type': 'integer', 'description': 'Opcional: la pregunta de Preguntas sin respuesta que '
                                                              'contesta (el id de preguntas_sin_respuesta).'},
            'conversacion': {'type': 'integer', 'description': 'Opcional: la conversación donde lo preguntaron; lo '
                                                               'pendiente de esa conversación sale de la lista.'},
            # 2026-12-17: las reglas de venta más importantes, delante del asistente sin buscarlas.
            'siempre_a_la_vista': {'type': 'boolean', 'description': 'Opcional: true si es una regla de venta clave '
                                                                     'que Caleb debe tener siempre delante, sin '
                                                                     'buscarla; false la quita. Sin él, no cambia.'},
        },
        requeridos=['tema', 'respuesta'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['enséñale a Caleb que los envíos salen de lunes a sábado → ensenar_a_caleb(tema="Días de envío", '
                  'como_preguntan="qué días envían, envían sábado", respuesta=…)',
                  'en la 21 dile que somos 100 % en línea y apréndelo → responder_conversacion(conversacion=21, '
                  'texto=…, que_siga_el_asistente=true) y ensenar_a_caleb(tema="Tienda 100 % en línea", respuesta=…, '
                  'conversacion=21)'],
    )
    def _h_ensenar_a_caleb(self, tema, respuesta, como_preguntan=None, pregunta_id=None, conversacion=None,
                           siempre_a_la_vista=None):
        if siempre_a_la_vista is not None and not isinstance(siempre_a_la_vista, bool):
            raise BrianError('«siempre_a_la_vista» es true (tenerla siempre delante) o false (quitárselo).')
        Conocimiento = self._conocimiento_modelo('write')
        Conocimiento.check_access('create')
        tema = leer_titulo(tema)
        respuesta = leer_contenido(respuesta, tema)
        nuevas = leer_etiquetas(como_preguntan) if como_preguntan is not None else ''
        preguntas = self._preguntas_para_ensenar(pregunta_id, conversacion)   # se valida antes de escribir nada
        asistente = self._conocimiento_asistente()
        entrada = self._conocimiento_del_tema(Conocimiento, tema)
        if not entrada:
            entrada = Conocimiento.create({
                'titulo': tema, 'contenido': respuesta, 'etiquetas': nuevas or False,
                'fuente': 'manual', 'activo': True, 'siempre_a_la_vista': siempre_a_la_vista is True,
                # «Nació de la pregunta» (la deja atendida y enlazada) cuando es una sola.
                'pregunta_id': preguntas.id if len(preguntas) == 1 else False,
            })
            self._conocimiento_nota(entrada, self.env._(
                '📚 %(quien)s le enseñó este tema al asistente (por Brian).', quien=self.env.user.name))
            return self._preguntas_al_ensenar(entrada, preguntas, self._conocimiento_avisos(entrada, {
                'accion': 'creada', 'entrada': self._conocimiento_fila(entrada, completo=True),
                'mensaje': f'Listo: creé el tema «{entrada.titulo}» y {asistente} lo usa desde ya'
                           + (', siempre a la vista.' if entrada.siempre_a_la_vista else '.'),
                'abrir': self._conocimiento_abrir(entrada)}))
        entrada.check_access('write')
        anterior = entrada.contenido or ''
        # Las formas de preguntar se SUMAN a las que ya tenía (sin repetir); quitar alguna es cambiar_conocimiento.
        etiquetas = None
        tenia = {clave_titulo(e) for e in (entrada.etiquetas or '').split(',') if e.strip()}
        if any(clave_titulo(n) not in tenia for n in nuevas.split(',') if n.strip()):
            etiquetas = leer_etiquetas(', '.join(p for p in (entrada.etiquetas or '', nuevas) if p))
        valores, cambios = self._conocimiento_cambios(entrada, None, respuesta, etiquetas, True, siempre_a_la_vista)
        if not valores:
            return self._preguntas_al_ensenar(entrada, preguntas, {
                'accion': 'sin_cambios', 'entrada': self._conocimiento_fila(entrada),
                'mensaje': f'{asistente[:1].upper()}{asistente[1:]} ya lo sabía así: no cambié nada.'})
        entrada.write(valores)
        self._conocimiento_nota(entrada, self.env._(
            '📚 %(quien)s actualizó lo que sabe el asistente de este tema (por Brian): %(que)s.',
            quien=self.env.user.name, que=', '.join(cambios)))
        return self._preguntas_al_ensenar(entrada, preguntas, self._conocimiento_avisos(entrada, {
            'accion': 'actualizada', 'cambios': cambios, 'entrada': self._conocimiento_fila(entrada, completo=True),
            'mensaje': f'Listo: ya había una entrada de «{entrada.titulo}» (id {entrada.id}) y la actualicé; '
                       f'{asistente} contesta con lo nuevo desde ya.',
            'abrir': self._conocimiento_abrir(entrada)}, anterior))

    @api.model
    def _conocimiento_del_tema(self, Conocimiento, tema):
        """La entrada que ya trata el tema (mismo título sin mirar mayúsculas ni acentos, activa o apagada), o vacío.
        Con varias, la única activa; si no se sabe cuál, o si es automática, el error dice qué hacer."""
        clave = clave_titulo(tema)
        iguales = Conocimiento.search([]).filtered(lambda e: clave_titulo(e.titulo) == clave)
        if len(iguales) > 1:
            activas = iguales.filtered('activo')
            iguales = activas if len(activas) == 1 else iguales
        if len(iguales) > 1:
            cuales = ', '.join(f'id {e.id}' for e in iguales[:10])
            raise BrianError(f'Hay varias entradas del tema «{tema[:80]}» ({cuales}): corrige la que va con '
                             'cambiar_conocimiento(entrada=<id>, …) y quita las demás con borrar_conocimiento.')
        if iguales.fuente in AUTOMATICAS:
            raise BrianError(f'«{iguales.titulo}» (id {iguales.id}) se arma sola con {AUTOMATICAS[iguales.fuente]}: '
                             'no se pisa. Si es otro tema, ponle otro nombre; para que la encuentren con otras '
                             'palabras, cámbiale las etiquetas con cambiar_conocimiento.')
        return iguales

    @api.model
    def _conocimiento_asistente(self):
        """Cómo se llama el asistente de clientes (Ajustes de Juan › Nombre del asistente), nunca escrito a mano."""
        nombre = (self.env['dcasa.juan.ajustes'].obtener().nombre_asistente or '').strip()
        return nombre or 'el asistente'

    # ------------------------------------------------------------------
    # borrar_conocimiento
    # ------------------------------------------------------------------

    @herramienta(
        nombre='borrar_conocimiento',
        descripcion='Quita una entrada de Conocimiento del bot (por id o título exacto): Caleb deja de usarla al '
                    'instante. No se pierde: queda apagada y se vuelve a encender con cambiar_conocimiento.',
        parametros={
            'entrada': {'type': 'string', 'description': 'El id de la entrada (p. ej. 12) o su título exacto.'},
        },
        requeridos=['entrada'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['que Caleb ya no hable de la promoción vieja → borrar_conocimiento(entrada="Promoción vieja")'],
    )
    def _h_borrar_conocimiento(self, entrada):
        Conocimiento = self._conocimiento_modelo('write')
        registro = self._conocimiento_entrada(Conocimiento, entrada)
        registro.check_access('write')
        asistente = self._conocimiento_asistente()
        volver = f'cambiar_conocimiento(entrada={registro.id}, activo=true)'
        if not registro.activo:
            return {'quitada': False, 'entrada': self._conocimiento_fila(registro),
                    'mensaje': f'Ya estaba quitada (apagada): {asistente} no la usa. Se vuelve a encender con '
                               f'{volver}.'}
        registro.write({'activo': False})
        self._conocimiento_nota(registro, self.env._(
            '📚 %(quien)s quitó esta entrada del conocimiento del asistente (por Brian). No se borró: quedó apagada '
            'y se puede volver a encender.', quien=self.env.user.name))
        return {'quitada': True, 'entrada': self._conocimiento_fila(registro),
                'mensaje': f'Listo: {asistente} ya no la usa. No se borró: quedó apagada y se vuelve a encender con '
                           f'{volver}.',
                'abrir': self._conocimiento_abrir(registro)}

    # ------------------------------------------------------------------
    # cambiar_conocimiento
    # ------------------------------------------------------------------

    @herramienta(
        nombre='cambiar_conocimiento',
        descripcion='Cambia una entrada de Conocimiento del bot (por id o título exacto): título, contenido, '
                    'etiquetas, apagarla/encenderla o tenerla siempre a la vista. Las automáticas (socios, tienda) se '
                    'arman solas: no se les cambia el contenido.',
        parametros={
            'entrada': {'type': 'string', 'description': 'El id de la entrada (p. ej. 12) o su título exacto.'},
            'titulo': {'type': 'string', 'description': 'El título nuevo.'},
            'contenido': {'type': 'string', 'description': f'El contenido nuevo completo (reemplaza al de ahora; '
                                                           f'hasta {MAX_RESPUESTA} letras; sin cifras de puntos ni '
                                                           'de Socios).'},
            'etiquetas': {'type': 'string', 'description': 'Las etiquetas nuevas, separadas por comas (reemplazan a '
                                                           'las de ahora; vacío las quita).'},
            'activo': {'type': 'boolean', 'description': 'false la apaga (el asistente deja de usarla); true la '
                                                         'enciende.'},
            'siempre_a_la_vista': {'type': 'boolean', 'description': 'true: el asistente la tiene siempre delante, '
                                                                     'sin buscarla (solo reglas de venta clave); '
                                                                     'false se lo quita.'},
        },
        requeridos=['entrada'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['apaga la entrada de garantía → cambiar_conocimiento(entrada="Garantía", activo=false)',
                  'corrige el contenido de la entrada 12 → cambiar_conocimiento(entrada=12, contenido=…)',
                  'que Caleb tenga siempre presente la 13 → cambiar_conocimiento(entrada=13, siempre_a_la_vista=true)'],
    )
    def _h_cambiar_conocimiento(self, entrada, titulo=None, contenido=None, etiquetas=None, activo=None,
                                siempre_a_la_vista=None):
        if titulo is None and contenido is None and etiquetas is None and activo is None \
                and siempre_a_la_vista is None:
            raise BrianError('Dime qué cambiar: titulo, contenido, etiquetas, activo (true la enciende, false la '
                             'apaga) o siempre_a_la_vista.')
        if activo is not None and not isinstance(activo, bool):
            raise BrianError('«activo» es true (encenderla) o false (apagarla).')
        if siempre_a_la_vista is not None and not isinstance(siempre_a_la_vista, bool):
            raise BrianError('«siempre_a_la_vista» es true (tenerla siempre delante) o false (quitárselo).')
        Conocimiento = self._conocimiento_modelo('write')
        registro = self._conocimiento_entrada(Conocimiento, entrada)
        registro.check_access('write')
        anterior = registro.contenido or ''
        if contenido is not None and registro.fuente in AUTOMATICAS:
            raise BrianError(f'«{registro.titulo}» se arma sola con {AUTOMATICAS[registro.fuente]}: su contenido no '
                             'se cambia a mano (cambia esos datos). Sí puedes apagarla o encenderla (activo) o '
                             'cambiarle el título o las etiquetas.')
        valores, cambios = self._conocimiento_cambios(registro, titulo, contenido, etiquetas, activo,
                                                      siempre_a_la_vista)
        if not valores:
            return {'cambiado': False, 'entrada': self._conocimiento_fila(registro),
                    'mensaje': 'Ya estaba así: no cambié nada.'}
        if valores.get('activo', registro.activo):
            igual = self._conocimiento_activa_con_titulo(
                Conocimiento, valores.get('titulo', registro.titulo), sin=registro)
            if igual:
                raise BrianError(f'Ya hay otra entrada activa con ese título: «{igual.titulo}» (id {igual.id}). '
                                 'Cambia esa, ponle otro título a esta o apaga una de las dos.')
        registro.write(valores)
        self._conocimiento_nota(registro, self.env._(
            '📚 %(quien)s cambió esta entrada (por Brian): %(que)s.', quien=self.env.user.name,
            que=', '.join(cambios)))
        if 'activo' in valores:
            mensaje = ('Listo: el asistente vuelve a usarla.' if valores['activo']
                       else 'Listo: el asistente ya no la usa (sigue guardada; se enciende con activo=true).')
        elif 'siempre_a_la_vista' in valores and set(valores) == {'siempre_a_la_vista'}:
            mensaje = ('Listo: el asistente la tiene siempre delante, sin buscarla.' if registro.siempre_a_la_vista
                       and registro.activo else
                       'Listo. Ojo: está apagada; el asistente no la usa hasta encenderla (activo=true).'
                       if registro.siempre_a_la_vista else
                       'Listo: ya no la tiene siempre delante; la sigue encontrando cuando la busca.')
        else:
            mensaje = 'Listo: el asistente ya contesta con lo nuevo.' if registro.activo \
                else 'Listo. Ojo: está apagada; el asistente no la usa hasta encenderla (activo=true).'
        return self._conocimiento_avisos(registro, {
            'cambiado': True, 'cambios': cambios, 'entrada': self._conocimiento_fila(registro, completo=True),
            'mensaje': mensaje, 'abrir': self._conocimiento_abrir(registro)}, anterior)
