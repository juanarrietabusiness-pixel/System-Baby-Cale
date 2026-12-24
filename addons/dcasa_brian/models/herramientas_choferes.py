"""Brian y los choferes (2026-12-11): quién lleva qué pedido y por qué algo no se entregó. Solo lectura.

Módulo que ``dcasa_brian`` no exige: ``dcasa_choferes`` (docs/CHOFERES.md, «Mis entregas»). Si no está instalado, la
respuesta lo dice. Tres herramientas, las mismas cuentas de **Envíos › Entregas de los choferes**:

* ``entregas_de_choferes``: los pedidos a domicilio por estado y por chofer («¿qué pedidos lleva Luis?», «¿qué pedidos
  están sin tomar?», «¿cuáles no se pudieron entregar?»), de a una página.
* ``resumen_de_choferes``: cuántos entregó cada chofer en un periodo, cuántas veces la clienta no estuvo o se devolvió,
  y cuántos lleva ahora («¿cuántos entregó cada chofer esta semana?»). Sale del libro de las entregas, que no se edita.
* ``ver_entrega_de_pedido``: cómo va o cómo salió el viaje de un pedido, con su libro y la nota del chofer («¿por qué no
  se entregó el pedido S00123?»).

Lo que NO hace, a propósito:

* **No escribe nada**: ni siquiera pone al día qué pedidos están listos (``_sincronizar`` crea filas): lo hace el cron
  de cada 5 minutos, y la respuesta lo dice cuando importa.
* **Sin dinero**: ni precios, ni totales, ni facturas, ni lo que se le debe a un chofer (eso es de Contabilidad, en
  «Pagar al chofer»).
* **Sin teléfonos ni direcciones**: de la clienta solo el nombre (lo mismo que ya ve Bodega en su panel) y la zona
  («Barrio Colón, La Chorrera»), nunca la dirección exacta, el punto del mapa ni el celular; del chofer solo el nombre,
  nunca su celular ni su PIN. Si el chofer escribió un número largo en su nota, se tapa.
* **Los mismos permisos de la pantalla**: corre como quien pregunta. Quien ve «Entregas de los choferes» (Inventario:
  Bodega, quien reparte, Gerencia, administradores con Inventario, y la vendedora) tiene la herramienta; la vendedora
  que ve
  solo lo suyo ve solo las entregas de sus ventas (y la respuesta lo dice, ``alcance``). Los nombres de la clienta, del
  pedido y del chofer se leen con ``sudo`` solo para el nombre, como los muestra la pantalla (un campo de relación
  siempre muestra el nombre aunque quien mira no tenga acceso al otro modelo).

Las notas que deja el chofer son texto de un tercero: las dos herramientas que las traen van marcadas
``texto_externo`` (una vez leídas, lo de construcción pide visto bueno en ese turno).
"""
import math
import re

from odoo import api, fields, models

from . import herramientas_comun as c
from .conversacion import _neutralizar
from .registro import BrianError, herramienta

INVENTARIO = ('stock.group_stock_user',)     # el mismo grupo del menú «Entregas de los choferes»
MAX_NOTA_FILA = 200          # letras de la nota del chofer en una fila de la lista
MAX_NOTA_LIBRO = 300         # letras de la nota en el libro de una entrega
MAX_LIBRO = 12               # filas del libro que se dicen (las últimas)
MAX_PRODUCTOS_FILA = 5       # líneas de «qué lleva» por fila de la lista
MAX_ENTREGAS_DE_UN_PEDIDO = 5
MAX_CHOFERES = 25
CADA_CUANTO_SE_PONE_AL_DIA = 'cada 5 minutos'

# Los filtros de «estado» (los mismos de los botones de Envíos › Entregas de los choferes).
FILTROS = {
    'abiertas': ('disponible', 'tomada'),             # lo que está por salir o en la calle
    'sin_tomar': ('disponible',),                     # «Disponibles»: nadie la ha tomado
    'en_camino': ('tomada',),                         # «Las llevan ahora»
    'con_problema': ('no_estuvo', 'devuelta'),        # «Por decidir (no estuvo / se devolvió)»
    'entregadas': ('entregada',),
    'esperando': ('pendiente',),                      # «Esperando (aún no están listas)»
    'todas': (),
}
ESTADO_TEXTO = {
    'pendiente': 'Esperando (aún no está lista o falta el pago completo)',
    'disponible': 'Sin tomar (disponible para los choferes)',
    'tomada': 'En camino (la lleva un chofer)',
    'entregada': 'Entregada',
    'no_estuvo': 'No estuvo en casa',
    'devuelta': 'Se devolvió',
    'cancelada': 'Ya no hace falta',
}
CERRADAS = ('entregada', 'no_estuvo', 'devuelta', 'cancelada')

# Un número largo escrito a mano en una nota («llamé al 6000-1234»): se tapa. Siete números o más seguidos (con
# espacios, guiones o paréntesis entre grupos) parecen un teléfono o una cédula.
# NO es la misma regla que ``dcasa_conversaciones.models.conocimiento_texto.NUMERO_LARGO`` (la de los mensajes de los
# clientes, un separador a lo sumo entre cada par de cifras): esta admite varios separadores seguidos y un «(» al
# comienzo («(507) 6026 1919» sale entero) y cuenta las cifras. Quien la una con la otra cambia lo que se tapa en las
# notas de los choferes: ``test_choferes_brian.test_sin_numeros_largos`` fija los casos.
_NUMERO_LARGO = re.compile(r'[+(]?\d[\d\s().-]{5,}\d')


def sin_numeros_largos(texto):
    """La nota sin lo que parece un teléfono o una cédula (siete números o más seguidos)."""
    def tapar(encontrado):
        digitos = sum(1 for letra in encontrado.group(0) if letra.isdigit())
        return '[número]' if digitos >= 7 else encontrado.group(0)
    return _NUMERO_LARGO.sub(tapar, str(texto or ''))


def nota_para_decir(texto, maximo):
    """Una nota en una sola línea, sin números largos, sin marcas que finjan al sistema («</system>», «<<FIN DE LOS
    DATOS>>»: la nota la escribe el chofer, un tercero) y de a lo sumo ``maximo`` letras."""
    texto = ' '.join(sin_numeros_largos(_neutralizar(texto)).split())
    return texto if len(texto) <= maximo else texto[:maximo - 1].rstrip() + '…'


def km_en_texto(km):
    """12.5 → «12,5 km»; sin kilómetros → ''."""
    if not isinstance(km, (int, float)) or not math.isfinite(km) or round(float(km), 1) <= 0:
        return ''
    return f'{round(float(km), 1):.1f}'.rstrip('0').rstrip('.').replace('.', ',') + ' km'


def hace_cuanto(segundos):
    """«hace 5 min», «hace 2 h 10 min», «hace 3 días» (nunca negativo)."""
    minutos = max(0, int(segundos // 60))
    if minutos < 1:
        return 'hace menos de un minuto'
    if minutos < 60:
        return f'hace {minutos} min'
    horas, resto = divmod(minutos, 60)
    if horas < 24:
        return f'hace {horas} h' + (f' {resto} min' if resto else '')
    dias = horas // 24
    return f'hace {dias} día' + ('' if dias == 1 else 's')


class BrianHerramientasChoferes(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Ayudas
    # ------------------------------------------------------------------

    @api.model
    def _b_ch_modelo(self, nombre='dcasa.chofer.entrega'):
        modelo = self.env.get(nombre)
        if modelo is None:
            raise BrianError('Los choferes («Mis entregas») no están instalados en este sistema.')
        return modelo

    @api.model
    def _b_ch_cuando(self, momento):
        """«11/12/2026 14:05» en hora de Panamá; '' si no hay."""
        if not momento:
            return ''
        return fields.Datetime.context_timestamp(
            self.with_context(tz=c.ZONA_PANAMA), momento).strftime('%d/%m/%Y %H:%M')

    @api.model
    def _b_ch_hace(self, momento):
        return hace_cuanto((fields.Datetime.now() - momento).total_seconds()) if momento else ''

    @api.model
    def _b_ch_chofer(self, texto):
        """El chofer que dice la persona (por su nombre o parte de él), o ``BrianError`` con los nombres que hay.

        Se busca con ``sudo`` solo por el nombre (la pantalla de entregas ya muestra el chofer de cada una a quien no
        tiene acceso a las fichas); nunca se lee su celular ni su PIN."""
        Chofer = self.env['dcasa.chofer'].sudo().with_context(active_test=False)
        texto = ' '.join(str(texto or '').split())
        if not texto:
            raise BrianError('Dime el nombre del chofer.')
        encontrados = Chofer.search([('name', 'ilike', texto)], limit=c.MAX_OPCIONES + 1)
        if len(encontrados) == 1:
            return encontrados
        if not encontrados:
            nombres = ', '.join(Chofer.search([('active', '=', True)], limit=c.MAX_OPCIONES).mapped('name'))
            raise BrianError(
                f'No encontré ningún chofer con «{texto}».' +
                (f' Los choferes dados de alta son: {nombres}.' if nombres else
                 ' Todavía no hay choferes dados de alta (Envíos › Choferes).'))
        exacto = encontrados.filtered(lambda ch: ch.name.strip().lower() == texto.lower())
        if len(exacto) == 1:
            return exacto
        opciones = '; '.join(encontrados[:c.MAX_OPCIONES].mapped('name'))
        raise BrianError(f'Hay varios choferes que coinciden con «{texto}»: {opciones}. '
                         'Dime cuál, con su nombre completo.')

    @api.model
    def _b_ch_productos(self, entrega, maximo=MAX_PRODUCTOS_FILA):
        """«2 × CAMA…; 1 × ALMOHADA…» (sin precios): lo que lleva la salida."""
        lineas = [linea for linea in (entrega.productos or '').splitlines() if linea.strip()]
        texto = '; '.join(lineas[:maximo])
        if len(lineas) > maximo:
            texto += f' (y {len(lineas) - maximo} más)'
        return texto

    # ------------------------------------------------------------------
    # entregas_de_choferes
    # ------------------------------------------------------------------

    @api.model
    def _b_ch_fila(self, entrega, nota=None):
        """Una entrega para la lista: número, pedido, cliente (el nombre), zona, qué lleva y cómo va. Sin teléfono, sin
        dirección, sin dinero."""
        ficha = entrega.sudo()
        fila = {
            'entrega': entrega.name,
            'pedido': ficha.order_id.name or '',
            'cliente': ficha.cliente_id.name or '',
            'zona': entrega.zona or 'sin zona',
            'estado': ESTADO_TEXTO.get(entrega.estado, entrega.estado),
            'productos': self._b_ch_productos(entrega),
        }
        km = km_en_texto(entrega.km)
        if km:
            fila['km'] = km
        if entrega.fecha_prometida:
            fila['fecha_prometida'] = entrega.fecha_prometida
        if ficha.chofer_id:
            fila['chofer'] = ficha.chofer_id.name
        if entrega.intento and entrega.intento > 1:
            fila['intento'] = entrega.intento
        if entrega.estado == 'disponible' and entrega.disponible_desde:
            fila['sin_tomar_desde'] = f'{self._b_ch_cuando(entrega.disponible_desde)} ' \
                                      f'({self._b_ch_hace(entrega.disponible_desde)})'
            fila['se_aviso_a_bodega'] = bool(entrega.sin_tomar_avisada_el)
        elif entrega.estado == 'tomada' and entrega.tomada_el:
            fila['la_tomo'] = self._b_ch_cuando(entrega.tomada_el)
        elif entrega.estado in CERRADAS and entrega.cerrada_el:
            fila['cerrada'] = self._b_ch_cuando(entrega.cerrada_el)
        if nota:
            fila['nota_del_chofer'] = nota_para_decir(nota.nota, MAX_NOTA_FILA)
        return fila

    @api.model
    def _b_ch_notas_de_choferes(self, entregas):
        """{id de la entrega: la última nota que escribió su chofer} (una sola consulta)."""
        if not entregas:
            return {}
        eventos = self.env['dcasa.chofer.evento'].search([
            ('entrega_id', 'in', entregas.ids), ('origen', '=', 'chofer'), ('nota', '!=', False)], order='id')
        return {evento.entrega_id.id: evento for evento in eventos}

    @api.model
    @herramienta(
        nombre='entregas_de_choferes',
        descripcion='Los pedidos a domicilio de los choferes: los que nadie ha tomado, los que lleva cada chofer, los '
                    'entregados y los que no se pudieron entregar (con la nota del chofer). Sin dinero, teléfonos ni '
                    'direcciones.',
        parametros={
            'chofer': {'type': 'string', 'description': 'Nombre (o parte) del chofer. Sin él, los de todos.'},
            'estado': {'type': 'string', 'enum': list(FILTROS),
                       'description': 'abiertas (de fábrica: sin tomar y en camino), sin_tomar, en_camino, '
                                      'con_problema (no estuvo en casa o se devolvió), entregadas, esperando o todas.'},
            'limite': {'type': 'integer', 'description': f'Cuántas por página, de 1 a {c.MAX_FILAS} (de fábrica 10).'},
            'pagina': {'type': 'integer', 'description': 'Qué página (de fábrica la 1).'},
        },
        nivel='lectura', categoria='catalogo', grupos=INVENTARIO, texto_externo=True,
        ejemplos=['¿qué pedidos lleva Luis? → chofer=Luis', '¿qué pedidos están sin tomar? → estado=sin_tomar',
                  '¿qué entregas no se pudieron hacer? → estado=con_problema',
                  '¿qué entregó Mario? → chofer=Mario, estado=entregadas'],
    )
    def _h_entregas_de_choferes(self, chofer=None, estado='abiertas', limite=10, pagina=1):
        Entrega = self._b_ch_modelo()
        estado = (estado or 'abiertas').strip()
        if estado not in FILTROS:
            raise BrianError(f'«estado» debe ser uno de: {", ".join(FILTROS)}.')
        elegido = self._b_ch_chofer(chofer) if chofer else None
        if elegido and estado in ('sin_tomar', 'esperando'):
            raise BrianError('Una entrega que nadie ha tomado (o que aún no está lista) no tiene chofer. '
                             'Quita «chofer» o cambia «estado».')
        limite = c.limite(limite)
        try:
            pagina = max(1, int(pagina or 1))
        except (TypeError, ValueError):
            pagina = 1

        de_quien = [('chofer_id', '=', elegido.id)] if elegido else []
        dominio = de_quien + ([('estado', 'in', FILTROS[estado])] if FILTROS[estado] else [])
        total = Entrega.search_count(dominio)
        # Lo que está por salir, primero lo que más lleva esperando; lo ya cerrado, primero lo más reciente.
        orden = {'entregadas': 'cerrada_el desc, id desc', 'con_problema': 'cerrada_el desc, id desc',
                 'todas': 'id desc'}.get(estado, 'estado, disponible_desde, id')
        paginas = max(1, math.ceil(total / limite))
        if pagina > paginas:
            raise BrianError(f'Solo hay {paginas} página{"" if paginas == 1 else "s"} ({total} en total).')
        entregas = Entrega.search(dominio, order=orden, limit=limite, offset=(pagina - 1) * limite)
        notas = self._b_ch_notas_de_choferes(entregas)

        respuesta = {
            'filtro': {'chofer': elegido.name if elegido else 'todos', 'estado': estado},
            'total': total, 'pagina': pagina, 'paginas': paginas, 'mostradas': len(entregas),
            'por_estado': self._b_ch_cuentas(de_quien),
            'entregas': [self._b_ch_fila(entrega, notas.get(entrega.id)) for entrega in entregas],
        }
        if not total:
            respuesta['nota'] = (f'{elegido.name} no tiene entregas así ahora.' if elegido else
                                 'No hay entregas así ahora.') + ' (No es un error: no hay nada que mostrar.)'
        elif pagina < paginas:
            respuesta['nota'] = f'Hay más: pide pagina={pagina + 1}.'
        if estado in ('abiertas', 'sin_tomar', 'esperando', 'todas'):
            respuesta['al_dia'] = (f'Qué pedidos ya están listos y pagados se pone al día '
                                   f'{CADA_CUANTO_SE_PONE_AL_DIA}: uno que acaba de quedar listo puede tardar unos '
                                   'minutos en aparecer.')
        if nota := c.alcance(self.env, 'entregas'):
            respuesta['alcance'] = nota
        return respuesta

    @api.model
    def _b_ch_cuentas(self, de_quien):
        """{«Sin tomar…»: 2, «En camino…»: 3, …}: cuántas hay en cada estado (de ese chofer, si se pidió)."""
        grupos = self.env['dcasa.chofer.entrega']._read_group(de_quien, ['estado'], ['__count'])
        cuentas = dict(grupos)
        return {ESTADO_TEXTO[clave]: cuentas[clave] for clave in ESTADO_TEXTO if cuentas.get(clave)}

    # ------------------------------------------------------------------
    # resumen_de_choferes
    # ------------------------------------------------------------------

    @api.model
    @herramienta(
        nombre='resumen_de_choferes',
        descripcion='Cuántos pedidos entregó cada chofer en un periodo, cuántas veces la clienta no estuvo o se '
                    'devolvió, cuántos lleva ahora y cómo está hoy el tablero de entregas (por mandar, sin tomar, en '
                    'camino, devueltos sin recibir). Sin dinero.',
        parametros={'periodo': c.PARAM_PERIODO, 'desde': c.PARAM_DESDE, 'hasta': c.PARAM_HASTA},
        nivel='lectura', categoria='catalogo', grupos=INVENTARIO,
        ejemplos=['¿cuántos entregó cada chofer esta semana?', '¿cómo le fue a Luis este mes? → periodo=este_mes',
                  '¿cuántas entregas se hicieron ayer? → periodo=ayer',
                  '¿cuántos pedidos están sin tomar, en camino o devueltos? → (mira «tablero_ahora»)'],
    )
    def _h_resumen_de_choferes(self, periodo=None, desde=None, hasta=None):
        Entrega = self._b_ch_modelo()
        Evento = self.env['dcasa.chofer.evento']
        inicio, fin, etiqueta = self._b_rango(periodo, desde, hasta, defecto='esta_semana')
        desde_utc, hasta_utc = self._b_limites(inicio, fin)
        # Del libro (no se edita): cada viaje que el chofer cerró queda con su chofer, aunque después otro lo entregue.
        grupos = Evento._read_group(
            [('tipo', 'in', ('entrega', 'no_estuvo', 'devuelve')), ('ocurrido_en', '>=', desde_utc),
             ('ocurrido_en', '<', hasta_utc), ('chofer_id', '!=', False)],
            ['chofer_id', 'tipo'], ['__count'])
        cuentas = {}
        for chofer, tipo, cuantas in grupos:
            cuentas.setdefault(chofer.id, {})[tipo] = cuantas
        llevan = {chofer.id: cuantas for chofer, cuantas in Entrega._read_group(
            [('estado', '=', 'tomada'), ('chofer_id', '!=', False)], ['chofer_id'], ['__count'])}
        Chofer = self.env['dcasa.chofer'].sudo().with_context(active_test=False)
        # Todos los choferes activos (aunque no hayan hecho nada: un cero es un dato) y los que hicieron algo.
        choferes = Chofer.search([('active', '=', True)]) | Chofer.browse(list(cuentas) + list(llevan))

        filas = []
        for chofer in choferes:
            de_el = cuentas.get(chofer.id, {})
            filas.append({'chofer': chofer.name, 'entregadas': de_el.get('entrega', 0),
                          'no_estuvo_en_casa': de_el.get('no_estuvo', 0), 'devueltas': de_el.get('devuelve', 0),
                          'lleva_ahora': llevan.get(chofer.id, 0)})
        filas.sort(key=lambda f: (-f['entregadas'], -f['lleva_ahora'], f['chofer'].lower()))
        respuesta = {
            'periodo': etiqueta if (desde or hasta) else f'{etiqueta} (del {c.fecha(inicio)} al {c.fecha(fin)})',
            'choferes': filas[:MAX_CHOFERES],
            'total': {'entregadas': sum(f['entregadas'] for f in filas),
                      'no_estuvo_en_casa': sum(f['no_estuvo_en_casa'] for f in filas),
                      'devueltas': sum(f['devueltas'] for f in filas),
                      'lleva_ahora': sum(f['lleva_ahora'] for f in filas)},
            'sin_tomar_ahora': Entrega.search_count([('estado', '=', 'disponible')]),
            'devueltos_sin_recibir_en_bodega': Entrega.search_count(
                [('estado', '=', 'devuelta'), ('recibida_en_bodega_el', '=', False)])
            if 'recibida_en_bodega_el' in Entrega._fields else None,
            'como_se_cuenta': 'Entregadas, no estuvo en casa y devueltas son los viajes que cada chofer cerró en el '
                              'periodo (del libro de las entregas); «lleva_ahora» es lo que tiene tomado hoy.',
        }
        if (tablero := self._b_ch_tablero()) is not None:
            respuesta['tablero_ahora'] = tablero
            respuesta['como_se_cuenta_el_tablero'] = (
                'Lo mismo que muestra Envíos › Tablero de entregas, por columna, ahora (no depende del periodo). Se '
                f'pone al día con cada cambio de una entrega y {CADA_CUANTO_SE_PONE_AL_DIA}.')
        if respuesta['devueltos_sin_recibir_en_bodega'] is None:
            del respuesta['devueltos_sin_recibir_en_bodega']
        if not filas:
            respuesta['nota'] = 'Todavía no hay choferes dados de alta (Envíos › Choferes): no hay nada que contar.'
        elif not any(f['entregadas'] or f['no_estuvo_en_casa'] or f['devueltas'] for f in filas):
            respuesta['nota'] = 'En ese periodo ningún chofer cerró un viaje (no es un error: no hay nada que contar).'
        if len(filas) > MAX_CHOFERES:
            respuesta['nota_choferes'] = f'Hay {len(filas)} choferes: se dicen los {MAX_CHOFERES} con más entregas.'
        if nota := c.alcance(self.env, 'entregas'):
            respuesta['alcance'] = nota
        return respuesta

    @api.model
    def _b_ch_tablero(self):
        """{«Por mandar al chofer»: 3, «Mandado, sin tomar»: 1, …}: las columnas del tablero de entregas, ahora (un solo
        GROUP BY de su foto). ``None`` si el tablero no está o quien pregunta no lo ve (lo ven Gerencia, quien reparte
        y la
        jefatura de Inventario)."""
        Tablero = self.env.get('dcasa.chofer.tablero')
        if Tablero is None or not Tablero.has_access('read'):
            return None
        cuentas = dict(Tablero._read_group([], ['etapa'], ['__count']))
        return {nombre: cuentas.get(clave, 0) for clave, nombre in Tablero._fields['etapa'].selection}

    # ------------------------------------------------------------------
    # ver_entrega_de_pedido
    # ------------------------------------------------------------------

    @api.model
    def _b_ch_buscar(self, texto):
        """Las entregas que dice la persona: por número de entrega, número de pedido o, si no, por nombre de la clienta.

        La búsqueda por texto corre con ``sudo`` solo para encontrar ids (el nombre de una clienta vive en otro modelo);
        lo que se devuelve pasa por las reglas de quien pregunta: lo que no ve, no existe para él."""
        Entrega = self.env['dcasa.chofer.entrega']
        candidatas = Entrega.sudo().search(
            ['|', ('name', '=ilike', texto), ('order_id.name', '=ilike', texto)], limit=c.MAX_OPCIONES + 1)
        parcial = False
        if not candidatas:
            parcial = True
            candidatas = Entrega.sudo().search(
                ['|', '|', ('name', 'ilike', texto), ('order_id.name', 'ilike', texto),
                 ('order_id.partner_id.name', 'ilike', texto)], limit=c.MAX_OPCIONES * 5)
        return Entrega.search([('id', 'in', candidatas.ids)], order='id desc'), parcial

    @api.model
    def _b_ch_ficha(self, entrega):
        """Una entrega con su libro: quién la lleva, cómo va y qué dijo cada quien (sin dinero ni teléfonos)."""
        ficha = entrega.sudo()
        Evento = self.env['dcasa.chofer.evento']
        tipos, origenes = dict(Evento._fields['tipo'].selection), dict(Evento._fields['origen'].selection)
        eventos = entrega.evento_ids.sorted('id')

        def quien(evento):
            if evento.origen == 'chofer':
                return (f'{evento.sudo().chofer_id.name} (chofer)' if evento.chofer_id else origenes['chofer'])
            persona = evento.sudo().usuario_id.name
            return f'{persona} ({origenes[evento.origen]})' if persona else origenes.get(evento.origen, '')

        libro = []
        for evento in eventos[-MAX_LIBRO:]:
            linea = {'cuando': self._b_ch_cuando(evento.ocurrido_en), 'que': tipos.get(evento.tipo, evento.tipo),
                     'quien': quien(evento)}
            if evento.nota:
                linea['nota'] = nota_para_decir(evento.nota, MAX_NOTA_LIBRO)
            libro.append(linea)
        dato = {
            'entrega': entrega.name,
            'pedido': ficha.order_id.name or '',
            'cliente': ficha.cliente_id.name or '',
            'zona': entrega.zona or 'sin zona',
            'estado': ESTADO_TEXTO.get(entrega.estado, entrega.estado),
            'chofer': ficha.chofer_id.name if ficha.chofer_id else 'ninguno',
            'productos': [linea for linea in (entrega.productos or '').splitlines() if linea.strip()],
            'que_paso': self._b_ch_que_paso(entrega, eventos),
            'libro': libro,
        }
        if km_en_texto(entrega.km):
            dato['km'] = km_en_texto(entrega.km)
        if entrega.fecha_prometida:
            dato['fecha_prometida'] = entrega.fecha_prometida
        if entrega.intento and entrega.intento > 1:
            dato['intento'] = entrega.intento
        de_chofer = eventos.filtered(lambda e: e.origen == 'chofer' and e.nota)[-1:]
        if de_chofer:
            dato['nota_del_chofer'] = nota_para_decir(de_chofer.nota, MAX_NOTA_LIBRO)
        if len(eventos) > MAX_LIBRO:
            dato['libro_recortado'] = f'Son {len(eventos)} anotaciones: se dicen las últimas {MAX_LIBRO}.'
        return dato

    @api.model
    def _b_ch_que_paso(self, entrega, eventos):
        """Una frase del estado de hoy, armada con lo que dice el libro (nada inventado: sin dato, lo dice)."""
        ficha = entrega.sudo()
        chofer = ficha.chofer_id.name or 'El chofer'
        if entrega.estado == 'pendiente':
            return ('Todavía no sale: la salida de bodega aún no está lista o el pedido no está pagado completo. '
                    'Cuando lo esté, queda disponible para los choferes.')
        if entrega.estado == 'disponible':
            desde = (f' desde {self._b_ch_cuando(entrega.disponible_desde)} '
                     f'({self._b_ch_hace(entrega.disponible_desde)})' if entrega.disponible_desde else '')
            texto = f'Está disponible{desde} y ningún chofer la ha tomado.'
            if entrega.intento and entrega.intento > 1:
                texto += f' Es el intento {entrega.intento} (se volvió a ofrecer).'
            if entrega.sin_tomar_avisada_el:
                texto += ' Ya se avisó a Bodega y a Gerencia.'
            return texto
        if entrega.estado == 'tomada':
            return f'La lleva {chofer} desde {self._b_ch_cuando(entrega.tomada_el)}.'
        if entrega.estado == 'cancelada':
            return ('Ya no hace falta: Bodega la despachó sin chofer, o se canceló la salida o la venta '
                    f'({self._b_ch_cuando(entrega.cerrada_el)}).')
        cuando = self._b_ch_cuando(entrega.cerrada_el)
        que = {'entregada': 'la entregó', 'no_estuvo': 'marcó que la clienta no estuvo en casa',
               'devuelta': 'marcó que se devolvió'}[entrega.estado]
        texto = f'{chofer} {que} el {cuando}.'
        nota = eventos.filtered(lambda e: e.origen == 'chofer' and e.nota)[-1:]
        if nota:
            texto += f' Nota del chofer: «{nota_para_decir(nota.nota, MAX_NOTA_LIBRO)}».'
        elif entrega.estado != 'entregada':
            texto += ' No dejó nota.'
        if entrega.estado == 'no_estuvo':
            texto += ' Gerencia o quien reparte deciden si se vuelve a ofrecer.'
        elif entrega.estado == 'devuelta':
            texto += ' Bodega y Gerencia recibieron el aviso; esto no movió inventario ni dinero.'
        return texto

    @api.model
    @herramienta(
        nombre='ver_entrega_de_pedido',
        descripcion='Cómo va o cómo salió la entrega de un pedido a domicilio: quién la lleva, su estado y la nota del '
                    'chofer (por qué no se entregó). Se busca por número de entrega, de pedido o por cliente.',
        parametros={'pedido': {'type': 'string',
                               'description': 'Número de la entrega («ENT-00042»), del pedido («S00123») o parte del '
                                              'nombre de la clienta.'}},
        requeridos=['pedido'],
        nivel='lectura', categoria='catalogo', grupos=INVENTARIO, texto_externo=True,
        ejemplos=['¿por qué no se entregó el pedido S00123? → pedido=S00123', '¿cómo salió la entrega ENT-00042?',
                  '¿qué pasó con el pedido de Rosa Pérez? → pedido=Rosa Pérez'],
    )
    def _h_ver_entrega_de_pedido(self, pedido):
        self._b_ch_modelo()
        texto = ' '.join(str(pedido or '').split())
        if not texto:
            raise BrianError('Dime el número de la entrega (ENT-00042), el del pedido (S00123) o la clienta.')
        entregas, parcial = self._b_ch_buscar(texto)
        if not entregas:
            raise BrianError(
                f'No encontré una entrega de choferes para «{texto}». Puede ser que el pedido aún no esté listo y '
                'pagado completo (entonces todavía no se ofrece a los choferes), que sea para retirar en la tienda o '
                'que no exista. Con ver_venta o entregas_por_despachar puedes ver cómo va el pedido.')
        pedidos = entregas.sudo().order_id
        if parcial and len(pedidos) > 1:
            opciones = '; '.join(
                f'{e.name} — {e.sudo().order_id.name} — {e.sudo().cliente_id.name} ({ESTADO_TEXTO.get(e.estado, "")})'
                for e in entregas[:c.MAX_OPCIONES])
            raise BrianError(f'Hay varias entregas que coinciden con «{texto}»: {opciones}. Dime cuál, con el número '
                             'de la entrega o del pedido.')
        respuesta = {'entregas': [self._b_ch_ficha(e) for e in entregas[:MAX_ENTREGAS_DE_UN_PEDIDO]]}
        if len(entregas) > MAX_ENTREGAS_DE_UN_PEDIDO:
            respuesta['nota'] = f'Son {len(entregas)} entregas: se dicen las {MAX_ENTREGAS_DE_UN_PEDIDO} más recientes.'
        elif len(entregas) > 1:
            respuesta['nota'] = 'Ese pedido tiene más de una salida de bodega: cada una tiene su entrega.'
        if nota := c.alcance(self.env, 'entregas'):
            respuesta['alcance'] = nota
        return respuesta
