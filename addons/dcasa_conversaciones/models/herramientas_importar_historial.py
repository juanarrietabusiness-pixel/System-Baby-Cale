"""Brian/MCP: cargar el historial del sistema anterior en la ficha de cada clienta (pedido del dueño, 2026-12-07).

Los contactos del CRM viejo ya están en Odoo (``importar_contactos``). Ahora va, por ficha, el resumen de lo que habló,
preguntó y compró allá (``res.partner.dcasa_historial_previo``, ver ``historial_previo.py``): lo leen Caleb y Brian
para atenderla con contexto. Es texto: no crea ventas ni mueve inventario o contabilidad.

* Filas ``{celular, historial}``, hasta 100 por llamada (y 30.000 letras en total, el tope de toda llamada).
* **La llave es el celular**, leído igual que en ``importar_contactos`` (Panamá con o sin 507; otro país completo) y
  buscado con ``_dcasa_conv_buscar`` (lo mismo que usa Juan, archivadas incluidas). **No crea fichas**: si el celular
  no tiene ficha, la fila se omite y se cuenta. Los celulares del equipo tampoco se tocan.
* Cada historial hasta 2.000 letras (más largo, se omite con su motivo: no se corta a ciegas).
* **No pisa**: si la ficha ya tiene otro historial, la fila se omite salvo ``reemplazar=true``.
* **Idempotente**: la misma fila otra vez no cambia nada (``sin_cambios``). Un celular repetido en la misma tanda: va
  solo la primera fila (así repetir la tanda tampoco cambia nada).
* ``solo_revisar`` dice qué pasaría, sin escribir.

Solo Gerencia y los administradores. Nivel construcción (queda en el registro de acciones) y ``privado``: la auditoría,
que no se borra, guarda la llamada sin celulares, nombres ni historiales.
"""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta

from . import celulares
from . import historial_previo as HP
from .herramientas_importar_contactos import celular_de_la_fila, es_del_equipo, limpio, tapado

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
MAX_FILAS_POR_LLAMADA = 100
MAX_MUESTRA = 5
LETRAS_DE_MUESTRA = 80
ORIGEN_POR_DEFECTO = 'sistema anterior'
CAMPOS_DE_LA_FILA = ('celular', 'historial')
RESULTADOS = ('creados', 'actualizados', 'sin_cambios')


class _Omitida(Exception):
    """La fila no se carga: ``args[0]`` dice por qué (y ``args[1]``, cuando lo hay, el celular ya tapado)."""


class BrianHerramientasImportarHistorial(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @herramienta(
        nombre='importar_historial',
        descripcion='Carga en la ficha de cada clienta el historial del sistema anterior (texto que leen el asistente '
                    'y Brian; no crea ventas). Llave: el celular. No crea fichas ni pisa un historial ya cargado salvo '
                    'reemplazar=true.',
        parametros={
            'filas': {
                'type': 'array', 'maxItems': MAX_FILAS_POR_LLAMADA,
                'description': 'Hasta 100 filas (la llamada admite 30.000 letras en total). Cada una: celular (con o '
                               'sin 507) e historial (texto, hasta 2.000 letras). Una fila por clienta.',
                'items': {
                    'type': 'object',
                    'properties': {'celular': {'type': 'string'}, 'historial': {'type': 'string'}},
                    'required': ['celular', 'historial'], 'additionalProperties': False,
                },
            },
            'origen': {'type': 'string',
                       'description': 'De dónde viene, p. ej. «CRM viejo»: queda en la ficha. Por defecto «sistema '
                                      'anterior».'},
            'reemplazar': {'type': 'boolean',
                           'description': 'true: cambia el historial que la ficha ya tenía. Por defecto false: no lo '
                                          'pisa.'},
            'solo_revisar': {'type': 'boolean',
                             'description': 'true: no escribe nada y dice qué pasaría (con una muestra). Por defecto '
                                            'false.'},
        },
        requeridos=['filas'],
        nivel='construccion', categoria='clientes', grupos=GERENCIA_O_ADMIN, privado=True,
        ejemplos=['carga el historial del CRM viejo en las fichas', 'revisa primero qué pasaría con este historial'],
    )
    def _h_importar_historial(self, filas, origen=None, reemplazar=False, solo_revisar=False):
        reemplazar, solo_revisar, origen = self._ih_argumentos(filas, origen, reemplazar, solo_revisar)
        resultado = {
            'origen': origen, 'reemplazar': reemplazar, 'solo_revisar': solo_revisar, 'filas': len(filas),
            'creados': 0, 'actualizados': 0, 'sin_cambios': 0, 'omitidos': 0, 'errores': 0,
            'detalle_omitidos': [], 'detalle_errores': [],
        }
        if solo_revisar:
            resultado['muestra'] = {clave: [] for clave in RESULTADOS}
        vistos = {'celulares': set(), 'fichas': set()}
        for numero, fila in enumerate(filas, 1):
            self._ih_fila(resultado, numero, fila, vistos, origen, reemplazar)
        resultado['nota'] = (
            'Solo revisión: no se escribió nada.' if solo_revisar else
            'Hecho. Repetir la misma tanda no cambia nada. No se crearon fichas ni ventas, y lo que ya había no se '
            'pisó' + (' salvo donde se pidió reemplazar.' if reemplazar else '.'))
        return resultado

    @api.model
    def _ih_argumentos(self, filas, origen, reemplazar, solo_revisar):
        """``(reemplazar, solo_revisar, origen)`` revisados, o ``BrianError`` con lo que está mal."""
        reemplazar = False if reemplazar is None else reemplazar
        solo_revisar = False if solo_revisar is None else solo_revisar
        if not isinstance(reemplazar, bool):
            raise BrianError('«reemplazar» es true (cambiar el historial que ya tenga) o false (no pisarlo).')
        if not isinstance(solo_revisar, bool):
            raise BrianError('«solo_revisar» es true (solo mirar) o false (cargar).')
        if not isinstance(filas, list) or not filas:
            raise BrianError('«filas» es una lista de {celular, historial} (al menos una).')
        if len(filas) > MAX_FILAS_POR_LLAMADA:
            raise BrianError(f'Son {len(filas)} filas: el máximo es {MAX_FILAS_POR_LLAMADA} por llamada. Parte la '
                             'lista en tandas.')
        if origen not in (None, False) and not isinstance(origen, str):
            raise BrianError('«origen» es un texto corto, p. ej. «CRM viejo».')
        return reemplazar, solo_revisar, limpio(origen or '', HP.MAX_ORIGEN) or ORIGEN_POR_DEFECTO

    def _ih_fila(self, resultado, numero, fila, vistos, origen, reemplazar):
        """Una fila: la cuenta en ``resultado`` y, si no es solo revisar y algo cambia, la escribe."""
        try:
            ficha, celular, texto, como = self._ih_revisar_fila(fila, vistos, reemplazar)
        except _Omitida as omitida:
            motivo, celular = omitida.args
            self._ih_anotar(resultado, 'omitidos', numero, celular, motivo)
            return
        if not resultado['solo_revisar'] and como != 'sin_cambios':
            try:
                with self.env.cr.savepoint():
                    # Como quien llama (Gerencia): su nombre queda en la nota de la ficha.
                    self.env['res.partner'].with_context(active_test=False).browse(ficha.id).write({
                        'dcasa_historial_previo': texto, 'dcasa_historial_previo_origen': origen})
            except Exception as error:  # noqa: BLE001 — una fila que falla no frena las demás
                motivo = (error.args[0] if error.args else str(error)) or type(error).__name__
                self._ih_anotar(resultado, 'errores', numero, celular, str(motivo)[:200])
                return
        resultado[como] += 1
        if resultado['solo_revisar'] and len(resultado['muestra'][como]) < MAX_MUESTRA:
            resultado['muestra'][como].append({
                'fila': numero, 'nombre': ficha.sudo().display_name, 'celular': celular,
                'historial': HP.recortado(texto, LETRAS_DE_MUESTRA), 'letras': len(texto)})

    def _ih_revisar_fila(self, fila, vistos, reemplazar):
        """``(ficha, celular tapado, historial limpio, cómo queda)``, o ``_Omitida(motivo, celular tapado)``."""
        try:
            tipo, valor, texto = self._ih_leer_fila(fila)
        except _Omitida as omitida:
            crudo = fila.get('celular') if isinstance(fila, dict) else ''
            raise _Omitida(omitida.args[0], tapado(None, '', crudo)) from None
        celular = tapado(tipo, valor)
        if (tipo, valor) in vistos['celulares']:
            raise _Omitida('celular repetido en esta tanda: cuenta solo la primera fila (una fila por clienta)',
                           celular)
        vistos['celulares'].add((tipo, valor))
        ficha = self.env['res.partner']._dcasa_conv_buscar(celulares.para_mostrar(tipo, valor))
        if not ficha:
            raise _Omitida('ninguna ficha tiene ese celular (esta herramienta no crea fichas: primero '
                           'importar_contactos)', celular)
        if ficha.id in vistos['fichas']:
            raise _Omitida('otra fila de esta tanda ya es de esta misma ficha: cuenta solo la primera', celular)
        vistos['fichas'].add(ficha.id)
        if es_del_equipo(self.env, ficha):
            raise _Omitida('el celular es de alguien del equipo (usuario o empleado): no se toca', celular)
        actual = ficha.sudo().dcasa_historial_previo or ''
        if HP.comparable(actual) == HP.comparable(texto):
            return ficha, celular, texto, 'sin_cambios'
        if actual and not reemplazar:
            raise _Omitida('la ficha ya tiene otro historial: no se pisa (reemplazar=true para cambiarlo)', celular)
        return ficha, celular, texto, 'actualizados' if actual else 'creados'

    @api.model
    def _b_ver_cliente_extra(self, partner):
        """``ver_cliente`` muestra también el historial del sistema anterior, recortado y marcado como dato viejo."""
        extra = super()._b_ver_cliente_extra(partner)
        historial = partner._dcasa_historial_para_brian()
        if historial:
            extra['historial_previo'] = historial
            # Trae frases de la clienta: desde aquí, en este turno, lo de construcción pide visto bueno (lo mismo que
            # ``texto_externo``, solo cuando de verdad hay historial).
            estado = self.env.context.get('brian_turno_estado')
            if isinstance(estado, dict):
                estado['texto_externo'] = True
        return extra

    def _ih_leer_fila(self, fila):
        """``(tipo, valor, historial limpio)`` de la fila, o ``_Omitida`` con el motivo en palabras."""
        if not isinstance(fila, dict):
            raise _Omitida('la fila no es un {celular, historial}')
        desconocidos = sorted(set(map(str, fila)) - set(CAMPOS_DE_LA_FILA))
        if desconocidos:
            raise _Omitida(f'campos que no existen: {", ".join(desconocidos)[:120]}')
        tipo, valor = celular_de_la_fila(fila.get('celular'))
        if not tipo:
            raise _Omitida('celular inválido')
        crudo = fila.get('historial')
        if crudo not in (None, False) and not isinstance(crudo, str):
            raise _Omitida('«historial» tiene que ser texto')
        texto = HP.limpiar(crudo)
        if not texto:
            raise _Omitida('el historial está vacío')
        if len(texto) > HP.MAX_HISTORIAL:
            raise _Omitida(f'el historial pasa de {HP.MAX_HISTORIAL} letras (tiene {len(texto)}): déjalo en lo '
                           'importante')
        return tipo, valor, texto

    @staticmethod
    def _ih_anotar(resultado, cual, numero, celular, motivo):
        resultado[cual] += 1
        resultado[f'detalle_{cual}'].append({'fila': numero, 'celular': celular, 'motivo': motivo})


class BrianPoliticaImportarHistorial(models.AbstractModel):
    _inherit = 'brian.politica'

    def _resumir_importar_historial(self, argumentos):
        """La tarjeta «¿Lo hago?» (si hace falta el visto bueno): cuántas filas y de dónde, no los historiales."""
        filas = argumentos.get('filas')
        cuantas = len(filas) if isinstance(filas, list) else 0
        origen = argumentos.get('origen')
        origen = (limpio(origen, HP.MAX_ORIGEN) if isinstance(origen, str) else '') or ORIGEN_POR_DEFECTO
        que = 'Revisar (sin escribir nada)' if argumentos.get('solo_revisar') is True else 'Cargar'
        pisa = ('reemplaza el que ya tenga la ficha' if argumentos.get('reemplazar') is True
                else 'no pisa el que ya tenga la ficha')
        return (f'{que} el historial de {cuantas} clienta(s) de «{origen}» en su ficha, por su celular: no crea '
                f'fichas ni ventas; {pisa}.')
