"""Brian/MCP: cargar los contactos de un CRM viejo (el de WhatsApp) sin duplicar a nadie (pedido del dueño, 2026-12-02).

Unos 1.750 contactos, de a 100 por llamada (``importar_contactos``). Las reglas:

* **La llave es el celular** («un cliente y un socio son la misma ficha, llave = celular»). Se lee con
  ``celulares.interpretar`` (Panamá con o sin 507; otro país, el número completo, nunca sus últimos 8 dígitos) y se
  busca con ``_dcasa_conv_buscar``, lo mismo que usa Juan: un celular, una ficha, archivadas incluidas. Un celular que
  no se entiende no se carga (``omitidos``), y el de alguien del equipo tampoco.
* **Lo que ya existe no se pisa**: ni el nombre, ni el correo, ni la dirección. A una ficha existente solo se le
  agrega la etiqueta del segmento, se le enciende «No contactar» (nunca se apaga) y se le anota la nota si no la tiene.
* La ficha nueva lleva el nombre (o uno provisional con el origen y el celular), el celular y «Alta por» con el origen.
* **Segmento** → etiqueta de contacto «<origen>: <segmento>» (se crea si falta).
* **No contactar** → ``dcasa_no_contactar``, el mismo de siempre: Juan no le hace seguimiento, Sofía no propone
  escribirle y Camila no le manda campañas.
* **Nota** (y el motivo de «No contactar») → una nota interna en el historial de la ficha, como las que deja Juan
  (``_nota_en_ficha``): la ve el equipo en Contactos, queda con fecha y quién la cargó y no se edita por error.
  Ni Juan ni Sofía leen todavía el historial ni las «Notas internas» de la ficha; si un día lo leen, es ahí.
* Todo lo que llega es DATO: se limpia (sin caracteres de control, espacios de más) y se recorta.
* **Idempotente**: la misma tanda dos veces no cambia nada la segunda. ``solo_revisar`` dice qué pasaría, sin escribir.

Solo Gerencia y los administradores. Nivel construcción (queda en el registro de acciones) y ``privado``: la auditoría,
que no se borra, guarda la llamada sin nombres, celulares ni notas.
"""
import re

from markupsafe import Markup, escape

from odoo import models
from odoo.addons.dcasa_brian.models.registro import FALSOS, VERDADEROS, BrianError, herramienta, normalizar
from odoo.tools import html2plaintext

from . import celulares

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
MAX_FILAS_POR_LLAMADA = 100
MAX_NOMBRE = 128
MAX_ORIGEN = 40
MAX_SEGMENTO = 40
MAX_NOTA = 500
MAX_MUESTRA = 5
CAMPOS_DE_LA_FILA = ('nombre', 'celular', 'segmento', 'no_contactar', 'motivo_no_contactar', 'nota')
TEXTOS_DE_LA_FILA = {'nombre': MAX_NOMBRE, 'segmento': MAX_SEGMENTO, 'motivo_no_contactar': MAX_NOTA,
                     'nota': MAX_NOTA}
RESULTADOS = ('creados', 'actualizados', 'sin_cambios')
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]')


def limpio(valor, maximo):
    """Texto de una sola línea, sin caracteres de control ni espacios de más, recortado a ``maximo``."""
    texto = ' '.join(_CONTROL.sub(' ', str(valor)).split()) if valor not in (None, False) else ''
    return texto if len(texto) <= maximo else f'{texto[:maximo - 1].rstrip()}…'


def tapado(tipo, valor, crudo=''):
    """El celular a medias, para mostrarlo sin exponerlo: «+507 ••••-1919», «+57••••••4567»."""
    if tipo == 'pa':
        return f'+{celulares.PREFIJO_PANAMA} ••••-{valor[-4:]}'
    if tipo == 'intl':
        return f'+{valor[:2]}{"•" * max(len(valor) - 6, 1)}{valor[-4:]}'
    digitos = re.sub(r'\D', '', str(crudo or ''))
    return f'••{digitos[-2:]}' if digitos else '(sin celular)'


def celular_de_la_fila(crudo):
    """El celular de una fila como ``(tipo, valor)`` (``celulares.interpretar``: Panamá con o sin 507; otro país
    completo, también con «00» delante), o ``(None, '')`` si no se entiende. Lo usa también ``importar_historial``."""
    if isinstance(crudo, bool) or not isinstance(crudo, (str, int)):
        return None, ''
    digitos = re.sub(r'\D', '', str(crudo))
    return celulares.interpretar(digitos[2:] if digitos.startswith('00') else str(crudo))


def es_del_equipo(env, ficha):
    """¿La ficha es de alguien del equipo (usuario, empleado o la empresa)? Esas no se tocan al importar."""
    propias = env['res.company'].sudo().search([]).partner_id
    ficha = ficha.sudo().with_context(active_test=True)
    return bool(ficha.user_ids or ficha in propias or ('employee_ids' in ficha._fields and ficha.employee_ids))


def _comparable(texto):
    return ' '.join(str(texto or '').lower().split())


class _Omitida(Exception):
    """La fila no se carga: ``args[0]`` dice por qué."""


class BrianHerramientasImportarContactos(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @herramienta(
        nombre='importar_contactos',
        descripcion='Carga contactos de un CRM viejo, de a 100, sin duplicar: la llave es el celular. A la ficha que '
                    'ya existe no le cambia nombre, correo ni dirección: solo le agrega la etiqueta del segmento, '
                    '«No contactar» y la nota.',
        parametros={
            'filas': {
                'type': 'array', 'maxItems': MAX_FILAS_POR_LLAMADA,
                'description': 'Hasta 100 contactos (si las notas son largas, menos: la llamada admite 30.000 letras). '
                               'Cada uno: celular (obligatorio), nombre, segmento, no_contactar (true/false), '
                               'motivo_no_contactar y nota.',
                'items': {
                    'type': 'object',
                    'properties': {
                        'nombre': {'type': 'string'}, 'celular': {'type': 'string'},
                        'segmento': {'type': 'string'}, 'no_contactar': {'type': 'boolean'},
                        'motivo_no_contactar': {'type': 'string'}, 'nota': {'type': 'string'},
                    },
                    'required': ['celular'], 'additionalProperties': False,
                },
            },
            'origen': {'type': 'string',
                       'description': 'De dónde vienen, p. ej. «CRM viejo». La etiqueta queda «<origen>: <segmento>».'},
            'solo_revisar': {'type': 'boolean',
                             'description': 'true: no escribe nada y dice qué pasaría (con una muestra). false: lo '
                                            'hace.'},
        },
        requeridos=['filas', 'origen', 'solo_revisar'],
        nivel='construccion', categoria='clientes', grupos=GERENCIA_O_ADMIN, privado=True,
        ejemplos=['carga estos contactos del CRM viejo', 'revisa primero qué pasaría con esta tanda de contactos'],
    )
    def _h_importar_contactos(self, filas, origen, solo_revisar):
        if not isinstance(solo_revisar, bool):
            raise BrianError('«solo_revisar» es true (solo mirar) o false (cargar).')
        if not isinstance(filas, list) or not filas:
            raise BrianError('«filas» es una lista de contactos (al menos uno).')
        if len(filas) > MAX_FILAS_POR_LLAMADA:
            raise BrianError(f'Son {len(filas)} filas: el máximo es {MAX_FILAS_POR_LLAMADA} por llamada. Parte la '
                             'lista en tandas.')
        origen = limpio(origen, MAX_ORIGEN) if isinstance(origen, str) else ''
        if not origen:
            raise BrianError('Dime el «origen» (p. ej. «CRM viejo»): va en la etiqueta y en la nota.')
        resultado = {
            'origen': origen, 'solo_revisar': solo_revisar, 'filas': len(filas),
            'creados': 0, 'actualizados': 0, 'sin_cambios': 0, 'omitidos': 0, 'errores': 0,
            'detalle_omitidos': [], 'detalle_errores': [], 'etiquetas_nuevas': [],
        }
        if solo_revisar:
            resultado['muestra'] = {clave: [] for clave in RESULTADOS}
        # Lo ya visto en esta tanda: un celular repetido es la misma ficha; una etiqueta, la misma etiqueta.
        fichas, etiquetas = {}, {'nuevas': []}
        for numero, fila in enumerate(filas, 1):
            celular_crudo = fila.get('celular') if isinstance(fila, dict) else ''
            try:
                datos = self._ic_leer_fila(fila)
            except _Omitida as motivo:
                self._ic_anotar_falla(resultado, 'omitidos', numero, tapado(None, '', celular_crudo), motivo.args[0])
                continue
            tipo, valor = datos['tipo'], datos['valor']
            llave = f'{tipo}:{valor}'
            estado = fichas.get(llave) or self._ic_estado_de_la_ficha(tipo, valor)
            if estado.get('del_equipo'):
                self._ic_anotar_falla(resultado, 'omitidos', numero, tapado(tipo, valor),
                                      'el celular es de alguien del equipo (usuario o empleado): no se toca')
                continue
            plan = self._ic_plan(datos, estado, origen)
            if plan['etiqueta_nueva']:
                # Solo revisar: se busca, no se crea (la que falta se dice en «etiquetas_nuevas»).
                etiqueta = self._ic_etiqueta(plan['etiqueta'], etiquetas, crear=not solo_revisar)
                plan['etiqueta_id'] = etiqueta.id if etiqueta else None
            if not solo_revisar:
                try:
                    with self.env.cr.savepoint():
                        estado['ficha'] = self._ic_aplicar(datos, estado, plan, origen)
                except Exception as error:  # noqa: BLE001 — una fila que falla no frena las demás
                    motivo = (error.args[0] if error.args else str(error)) or type(error).__name__
                    self._ic_anotar_falla(resultado, 'errores', numero, tapado(tipo, valor), str(motivo)[:200])
                    continue
            fichas[llave] = self._ic_estado_despues(estado, plan)
            como = 'creados' if plan['crear'] else ('actualizados' if plan['cambios'] else 'sin_cambios')
            resultado[como] += 1
            if solo_revisar and len(resultado['muestra'][como]) < MAX_MUESTRA:
                resultado['muestra'][como].append({
                    'fila': numero, 'nombre': plan['nombre'], 'celular': tapado(tipo, valor),
                    'cambios': plan['cambios'] or ['nada: ya estaba todo']})
        resultado['etiquetas_nuevas'] = etiquetas['nuevas']
        resultado['nota'] = ('Solo revisión: no se escribió nada.' if solo_revisar else
                             'Hecho. Repetir la misma tanda no cambia nada. Lo que ya existía no se pisó.')
        return resultado

    # ------------------------------------------------------------------
    # Una fila
    # ------------------------------------------------------------------

    def _ic_leer_fila(self, fila):
        """La fila revisada y limpia, o ``_Omitida`` con el motivo en palabras."""
        if not isinstance(fila, dict):
            raise _Omitida('la fila no es un contacto (un objeto con celular, nombre…)')
        desconocidos = sorted(set(map(str, fila)) - set(CAMPOS_DE_LA_FILA))
        if desconocidos:
            raise _Omitida(f'campos que no existen: {", ".join(desconocidos)[:120]}')
        tipo, valor = celular_de_la_fila(fila.get('celular'))
        if not tipo:
            raise _Omitida('celular inválido')
        datos = {'tipo': tipo, 'valor': valor}
        for campo, maximo in TEXTOS_DE_LA_FILA.items():
            texto = fila.get(campo)
            if texto not in (None, False) and (isinstance(texto, bool) or not isinstance(texto, (str, int, float))):
                raise _Omitida(f'«{campo}» tiene que ser texto')
            datos[campo] = limpio(texto, maximo)
        marca = fila.get('no_contactar', False)
        if isinstance(marca, str) and normalizar(marca.strip()) in VERDADEROS | FALSOS:
            marca = normalizar(marca.strip()) in VERDADEROS
        if marca is None:
            marca = False
        if not isinstance(marca, bool):
            raise _Omitida('«no_contactar» es true o false')
        datos['no_contactar'] = marca
        return datos

    def _ic_estado_de_la_ficha(self, tipo, valor):
        """Lo que ya hay para ese celular: la ficha (o ninguna), sus etiquetas, su «No contactar» y sus notas."""
        ficha = self.env['res.partner']._dcasa_conv_buscar(celulares.para_mostrar(tipo, valor))
        if not ficha:
            return {'ficha': None, 'nombre': '', 'etiquetas': set(), 'no_contactar': False, 'notas': ''}
        ficha = ficha.sudo().with_context(active_test=False)
        del_equipo = es_del_equipo(self.env, ficha)
        subtipo = self.env.ref('mail.mt_note')
        notas = self.env['mail.message'].sudo().search([
            ('model', '=', 'res.partner'), ('res_id', '=', ficha.id), ('message_type', '=', 'comment'),
            ('subtype_id', '=', subtipo.id)], order='id desc', limit=200)
        return {
            'ficha': ficha, 'nombre': ficha.name or '', 'del_equipo': del_equipo,
            'etiquetas': {_comparable(nombre) for nombre in ficha.category_id.mapped('name')},
            'no_contactar': bool(ficha.dcasa_no_contactar),
            'notas': ' '.join(_comparable(html2plaintext(m.body or '')) for m in notas),
        }

    def _ic_plan(self, datos, estado, origen):
        """Qué le toca a esta fila (sin escribir nada): crear, qué etiqueta, «No contactar» y qué líneas de nota."""
        crear = not estado['ficha'] and not estado.get('planeada')
        nombre = estado['nombre'] or datos['nombre'] or \
            f"{origen} {celulares.para_mostrar(datos['tipo'], datos['valor'])}"
        etiqueta = limpio(f"{origen}: {datos['segmento']}", 64) if datos['segmento'] else ''
        lineas = []
        if datos['nota'] and _comparable(datos['nota']) not in estado['notas']:
            lineas.append(datos['nota'])
        motivo = datos['motivo_no_contactar']
        if datos['no_contactar'] and motivo and _comparable(f'No contactar: {motivo}') not in estado['notas']:
            lineas.append(f'No contactar: {motivo}')
        cambios = []
        if etiqueta and _comparable(etiqueta) not in estado['etiquetas']:
            cambios.append(f'etiqueta «{etiqueta}»')
        encender = datos['no_contactar'] and not estado['no_contactar']
        if encender:
            cambios.append('No contactar')
        if lineas:
            cambios.append('nota')
        return {'crear': crear, 'nombre': nombre, 'etiqueta': etiqueta, 'etiqueta_id': None,
                'etiqueta_nueva': bool(etiqueta) and _comparable(etiqueta) not in estado['etiquetas'],
                'encender': encender, 'lineas': lineas, 'cambios': ([] if not crear else ['ficha nueva']) + cambios}

    def _ic_aplicar(self, datos, estado, plan, origen):
        """Escribe el plan de una fila, como quien llama (queda su nombre en la ficha y en el historial). Devuelve la
        ficha."""
        Partner = self.env['res.partner'].with_context(
            active_test=False, mail_create_nosubscribe=True, mail_post_autofollow=False,
            # Como el importador del sistema anterior: el correo no se exige al cargar (lo exige la venta), y nadie
            # queda suscrito a las novedades por entrar así.
            dcasa_sin_exigir_contacto=True, dcasa_promos_sin_auto=True)
        etiqueta = plan['etiqueta_id']
        if plan['crear']:
            valores = {'name': plan['nombre'], 'phone': celulares.para_mostrar(datos['tipo'], datos['valor']),
                       'dcasa_creado_por': limpio(f'importado: {origen}', 64)}
            if etiqueta:
                valores['category_id'] = [(4, etiqueta)]
            if datos['no_contactar']:
                valores['dcasa_no_contactar'] = True
            ficha = Partner.with_context(mail_create_nolog=True).create(valores)
        else:
            ficha = Partner.browse(estado['ficha'].id)
            valores = {}
            if etiqueta:
                valores['category_id'] = [(4, etiqueta)]
            if plan['encender']:
                valores['dcasa_no_contactar'] = True   # solo se enciende: lo que alguien apagó a mano no se toca
            if valores:
                ficha.write(valores)
        if plan['lineas']:
            cuerpo = Markup('<p><strong>%s</strong></p>') % f'Importado de {origen}'
            for linea in plan['lineas']:
                cuerpo += Markup('<p>%s</p>') % escape(linea)
            ficha.message_post(body=cuerpo, message_type='comment', subtype_xmlid='mail.mt_note')
        return ficha

    def _ic_estado_despues(self, estado, plan):
        """Cómo queda la ficha para las filas siguientes de la misma tanda (con el mismo celular)."""
        nuevo = dict(estado)
        nuevo['planeada'] = estado.get('planeada') or plan['crear']
        nuevo['nombre'] = estado['nombre'] or plan['nombre']
        nuevo['etiquetas'] = set(estado['etiquetas']) | ({_comparable(plan['etiqueta'])} if plan['etiqueta'] else set())
        nuevo['no_contactar'] = estado['no_contactar'] or plan['encender']
        nuevo['notas'] = ' '.join([estado['notas'], *map(_comparable, plan['lineas'])])
        return nuevo

    def _ic_etiqueta(self, nombre, etiquetas, crear):
        """La etiqueta de contacto con ese nombre (sin distinguir mayúsculas), creándola si ``crear``; la que se crea (o
        se crearía) queda en ``etiquetas['nuevas']``. Con sudo: es solo una etiqueta y la herramienta ya es de
        Gerencia."""
        clave = _comparable(nombre)
        if clave in etiquetas:
            return etiquetas[clave]
        Categoria = self.env['res.partner.category'].sudo().with_context(active_test=False)
        encontrada = Categoria.search([('name', '=ilike', nombre)]).filtered(
            lambda c: _comparable(c.name) == clave)[:1]
        if not encontrada:
            if nombre not in etiquetas['nuevas']:
                etiquetas['nuevas'].append(nombre)
            if not crear:
                return None
            encontrada = Categoria.create({'name': nombre})
        etiquetas[clave] = encontrada
        return encontrada

    @staticmethod
    def _ic_anotar_falla(resultado, cual, numero, celular, motivo):
        resultado[cual] += 1
        resultado[f'detalle_{cual}'].append({'fila': numero, 'celular': celular, 'motivo': motivo})


class BrianPoliticaImportarContactos(models.AbstractModel):
    _inherit = 'brian.politica'

    def _resumir_importar_contactos(self, argumentos):
        """La tarjeta «¿Lo hago?» (si hace falta el visto bueno): cuántos y de dónde, no la lista entera."""
        filas = argumentos.get('filas')
        cuantos = len(filas) if isinstance(filas, list) else 0
        origen = limpio(argumentos.get('origen'), MAX_ORIGEN) if isinstance(argumentos.get('origen'), str) else ''
        que = 'Revisar (sin escribir nada)' if argumentos.get('solo_revisar') is True else 'Cargar'
        return (f'{que} {cuantos} contacto(s) de «{origen or "—"}»: la llave es el celular; a las fichas que ya '
                'existen no se les cambia el nombre, el correo ni la dirección.')
