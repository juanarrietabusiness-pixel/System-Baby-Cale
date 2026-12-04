"""Brian/MCP: el conocimiento del asistente de clientes (*Conversaciones › Conocimiento del bot*, 2026-12-04).

Regla del dueño: todo lo que se hace en el panel se puede hacer también por MCP. Hasta hoy el conocimiento solo se
cargaba desde la pantalla (``docs/BABY_CALEB.md``, «Conocimiento por MCP», 2026-11-18).

* ``ver_conocimiento`` (lectura): lista o busca entradas con el contenido que usa el asistente (``contenido_vigente``),
  recortado en la lista; con un id o un título exacto, la entrada entera.
* ``agregar_conocimiento`` (construcción): una entrada nueva escrita a mano (``fuente='manual'``), activa. Si ya hay
  una ACTIVA con el mismo título (sin mirar mayúsculas ni acentos) no la duplica: que la cambie con
  ``cambiar_conocimiento``.
* ``cambiar_conocimiento`` (construcción): título, contenido, etiquetas o encenderla/apagarla. Las automáticas
  (``socios`` y ``tienda``) se arman solas con datos vivos: su contenido no se escribe, pero se apagan y se encienden.

Solo Gerencia de ventas (los mismos que ven la pantalla), como quien pide (sin sudo): el acceso lo revisa Odoo con
``check_access``. Cada escritura deja una nota en el historial de la entrada («por Brian») y queda en el registro de
acciones de Brian; las validaciones del modelo (contenido obligatorio, ``MAX_CONTENIDO``) se respetan tal cual.
"""
import re

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from . import conocimiento_texto as C
from .conocimiento import MAX_CONTENIDO, exigir_gerencia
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
        raise BrianError('Falta el título: cómo se llama el tema, p. ej. «Horario de envíos».')
    if len(titulo) > MAX_TITULO:
        raise BrianError(f'El título admite hasta {MAX_TITULO} letras: lo largo va en el contenido.')
    return titulo


def leer_contenido(valor, titulo):
    contenido = str(valor or '').strip()
    if not contenido:
        raise BrianError(f'Falta el contenido: qué debe decir el asistente sobre «{titulo}».')
    if len(contenido) > MAX_CONTENIDO:
        raise BrianError(f'El contenido admite hasta {MAX_CONTENIDO} letras (trae {len(contenido)}): parte el tema '
                         'en dos entradas.')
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
            'fuente': entrada.fuente,
            'etiquetas': entrada.etiquetas or '',
            'ultima_revision': fields.Date.to_string(entrada.ultima_revision) if entrada.ultima_revision else None,
            'contenido': contenido if len(contenido) <= limite else contenido[:limite].rstrip() + '…',
        }
        if len(contenido) > limite:
            fila['contenido_recortado'] = True
        if entrada.fuente in AUTOMATICAS:
            fila['se_arma_sola'] = f'Con {AUTOMATICAS[entrada.fuente]}: su contenido no se escribe a mano.'
        if completo and entrada.nota:
            fila['nota_interna'] = entrada.nota
        return fila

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
    def _conocimiento_cambios(self, registro, titulo, contenido, etiquetas, activo):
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
                    'etiquetas o contenido, con el texto que usa. Con un id o un título exacto, la entrada entera.',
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
        candidatas = todas if incluir_apagadas else todas.filtered('activo')
        if texto:
            candidatas = self._conocimiento_buscar_en(candidatas, texto)
        filas = [self._conocimiento_fila(e) for e in candidatas[:MAX_ENTRADAS]]
        datos = {
            'total': len(candidatas),
            'mostradas': len(filas),
            'activas_en_total': activas,
            'apagadas_en_total': len(todas) - activas,
            'entradas': filas,
        }
        notas = []
        if not todas:
            notas.append('El asistente todavía no tiene conocimiento: agrega la primera entrada con '
                         'agregar_conocimiento.')
        elif not candidatas:
            notas.append('Ninguna entrada coincide' + ('' if incluir_apagadas else ' entre las activas') + '.')
        if len(candidatas) > MAX_ENTRADAS:
            notas.append(f'Muestro {MAX_ENTRADAS} de {len(candidatas)}: afina con «buscar».')
        if any(f.get('contenido_recortado') for f in filas):
            notas.append(f'En la lista el contenido va recortado a {MAX_LETRAS_LISTA} letras: pide la entrada por su '
                         'id para verla entera.')
        if not incluir_apagadas and len(todas) > activas:
            notas.append(f'Hay {len(todas) - activas} apagadas que no muestro (incluir_apagadas=true).')
        if notas:
            datos['nota'] = ' '.join(notas)
        abrir = self._conocimiento_abrir()
        if abrir:
            datos['abrir'] = abrir
        return datos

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
    # agregar_conocimiento
    # ------------------------------------------------------------------

    @herramienta(
        nombre='agregar_conocimiento',
        descripcion='Le enseña algo nuevo al asistente de clientes: crea una entrada activa en Conocimiento del bot '
                    '(título, contenido y etiquetas). Si ya hay una activa con ese título, usa cambiar_conocimiento.',
        parametros={
            'titulo': {'type': 'string', 'description': 'Cómo se llama el tema, p. ej. «Horario de envíos».'},
            'contenido': {'type': 'string', 'description': f'Lo que el asistente puede decir, tal cual lo dio '
                                                           f'Gerencia (hasta {MAX_CONTENIDO} letras).'},
            'etiquetas': {'type': 'string', 'description': 'Palabras con las que lo preguntan, separadas por comas: '
                                                           '«envío, delivery, entrega».'},
        },
        requeridos=['titulo', 'contenido'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['enséñale al bot que los envíos salen de lunes a sábado → agregar_conocimiento(titulo=…, '
                  'contenido=…, etiquetas=…)'],
    )
    def _h_agregar_conocimiento(self, titulo, contenido, etiquetas=None):
        Conocimiento = self._conocimiento_modelo('create')
        titulo = leer_titulo(titulo)
        contenido = leer_contenido(contenido, titulo)
        etiquetas = leer_etiquetas(etiquetas) if etiquetas is not None else ''
        igual = self._conocimiento_activa_con_titulo(Conocimiento, titulo)
        if igual:
            raise BrianError(f'Ya hay una entrada activa con ese título: «{igual.titulo}» (id {igual.id}). Para '
                             f'cambiarla usa cambiar_conocimiento(entrada={igual.id}, …); para otro tema, ponle otro '
                             'título.')
        entrada = Conocimiento.create({
            'titulo': titulo, 'contenido': contenido, 'etiquetas': etiquetas or False,
            'fuente': 'manual', 'activo': True,
        })
        self._conocimiento_nota(entrada, self.env._(
            '📚 %(quien)s agregó esta entrada (por Brian).', quien=self.env.user.name))
        datos = {'creada': True, 'entrada': self._conocimiento_fila(entrada, completo=True),
                 'mensaje': 'Listo: desde ya el asistente la usa para contestar.',
                 'abrir': self._conocimiento_abrir(entrada)}
        apagada = Conocimiento.search([('activo', '=', False)]).filtered(
            lambda e: clave_titulo(e.titulo) == clave_titulo(titulo))[:1]
        if apagada:
            datos['aviso'] = (f'Ya había una entrada apagada con el mismo título (id {apagada.id}); el asistente solo '
                              'usa la nueva. Si era el mismo tema, la vieja puede quedarse apagada.')
        return datos

    # ------------------------------------------------------------------
    # cambiar_conocimiento
    # ------------------------------------------------------------------

    @herramienta(
        nombre='cambiar_conocimiento',
        descripcion='Cambia una entrada de Conocimiento del bot (por id o título exacto): título, contenido, etiquetas '
                    'o apagarla/encenderla. Las automáticas (socios, tienda) se arman solas: no se les cambia el '
                    'contenido.',
        parametros={
            'entrada': {'type': 'string', 'description': 'El id de la entrada (p. ej. 12) o su título exacto.'},
            'titulo': {'type': 'string', 'description': 'El título nuevo.'},
            'contenido': {'type': 'string', 'description': f'El contenido nuevo completo (reemplaza al de ahora; '
                                                           f'hasta {MAX_CONTENIDO} letras).'},
            'etiquetas': {'type': 'string', 'description': 'Las etiquetas nuevas, separadas por comas (reemplazan a '
                                                           'las de ahora; vacío las quita).'},
            'activo': {'type': 'boolean', 'description': 'false la apaga (el asistente deja de usarla); true la '
                                                         'enciende.'},
        },
        requeridos=['entrada'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA,
        ejemplos=['apaga la entrada de garantía → cambiar_conocimiento(entrada="Garantía", activo=false)',
                  'corrige el contenido de la entrada 12 → cambiar_conocimiento(entrada=12, contenido=…)'],
    )
    def _h_cambiar_conocimiento(self, entrada, titulo=None, contenido=None, etiquetas=None, activo=None):
        if titulo is None and contenido is None and etiquetas is None and activo is None:
            raise BrianError('Dime qué cambiar: titulo, contenido, etiquetas o activo (true la enciende, false la '
                             'apaga).')
        if activo is not None and not isinstance(activo, bool):
            raise BrianError('«activo» es true (encenderla) o false (apagarla).')
        Conocimiento = self._conocimiento_modelo('write')
        registro = self._conocimiento_entrada(Conocimiento, entrada)
        registro.check_access('write')
        if contenido is not None and registro.fuente in AUTOMATICAS:
            raise BrianError(f'«{registro.titulo}» se arma sola con {AUTOMATICAS[registro.fuente]}: su contenido no '
                             'se cambia a mano (cambia esos datos). Sí puedes apagarla o encenderla (activo) o '
                             'cambiarle el título o las etiquetas.')
        valores, cambios = self._conocimiento_cambios(registro, titulo, contenido, etiquetas, activo)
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
        else:
            mensaje = 'Listo: el asistente ya contesta con lo nuevo.' if registro.activo \
                else 'Listo. Ojo: está apagada; el asistente no la usa hasta encenderla (activo=true).'
        return {'cambiado': True, 'cambios': cambios, 'entrada': self._conocimiento_fila(registro, completo=True),
                'mensaje': mensaje, 'abrir': self._conocimiento_abrir(registro)}
