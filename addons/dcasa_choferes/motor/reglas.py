"""Las reglas de «Mis entregas» (la pantalla de los choferes), en Python puro y sin base de datos.

* Los estados de una entrega del chofer y a cuáles se puede pasar desde cada uno (``TRANSICIONES``): el modelo no
  deja hacer otro cambio, ni por RPC ni desde la pantalla.
* Las tres maneras de cerrar un viaje y qué nota pide cada una. Así en el origen (2026-12-10): al entregar, nota y
  foto opcionales; si la clienta no estuvo o se devolvió el pedido, la nota dice qué pasó (Gerencia decide el viaje
  fallido caso por caso y Bodega corrige a mano lo devuelto: necesitan saber por qué).
* **Lo que ve un chofer** (``CLAVES_DISPONIBLE``, ``CLAVES_TOMADA``, ``CLAVES_HISTORIAL``): una lista blanca de claves.
  Lo que no está aquí nunca sale hacia el chofer: ni precios, ni facturas, ni el número de la venta, ni la vendedora, ni
  chats, ni su saldo. :func:`recortar` la aplica de última, aunque quien armó el dato se haya pasado.
"""
import math
import re
import unicodedata
from datetime import timedelta

# --- Estados ------------------------------------------------------------------------------------------------------
ESTADOS = [
    ('pendiente', 'Esperando'),          # a domicilio, pero la salida no está lista o el pedido no está pagado completo
    ('disponible', 'Disponible'),       # lista para que un chofer la tome (o Gerencia / quien reparte se la asignen)
    ('tomada', 'Tomada'),               # un chofer la tiene
    ('entregada', 'Entregada'),
    ('no_estuvo', 'No estuvo en casa'),
    ('devuelta', 'Se devolvió'),
    ('cancelada', 'Ya no hace falta'),  # Bodega la despachó sin chofer, o se canceló la salida
]
NOMBRES = dict(ESTADOS)
FINALES = ('entregada', 'no_estuvo', 'devuelta', 'cancelada')
# Los que cuentan como «lo que el chofer ya cerró» (su historial corto); «ya no hace falta» también, para que sepa
# por qué se le fue un pedido que llevaba.
CERRADOS_POR_EL_CHOFER = ('entregada', 'no_estuvo', 'devuelta', 'cancelada')
# De cuál a cuál se puede pasar (nada más). ``tomada → tomada`` es cambiar de chofer (Gerencia o quien reparte).
TRANSICIONES = frozenset({
    ('pendiente', 'disponible'), ('pendiente', 'cancelada'),
    ('disponible', 'pendiente'), ('disponible', 'tomada'), ('disponible', 'cancelada'),
    ('tomada', 'tomada'), ('tomada', 'disponible'), ('tomada', 'cancelada'),
    ('tomada', 'entregada'), ('tomada', 'no_estuvo'), ('tomada', 'devuelta'),
    ('no_estuvo', 'disponible'),
})
# «Reprogramar» (tablero de entregas, 2026-12-15): la clienta acordó otro día. La entrega vuelve a «esperando» con el
# día acordado, desde lo que todavía no se entregó; si un chofer la llevaba, la suelta (deja de ver la dirección). Estos
# pasos SOLO valen con ``tipo='reprograma'`` (``puede_pasar(..., tipo=...)``): ni la sincronía ni ningún otro botón
# devuelve una entrega tomada a «esperando».
TIPO_REPROGRAMA = 'reprograma'
TRANSICIONES_REPROGRAMAR = frozenset({
    ('pendiente', 'pendiente'), ('disponible', 'pendiente'), ('tomada', 'pendiente'), ('no_estuvo', 'pendiente'),
})
# «Listo en bodega» (así en el origen, 19 dic 2026): validar la salida ya no es «entregado». Dos pasos nuevos, cada
# uno SOLO con su tipo: volver a mandar lo que se había cerrado como «Bodega la despachó sin chofer» (``reabre``) y,
# si el chofer no lo marcó, «Entregado» a mano por Gerencia o quien reparte (``entrega_mano``, nota opcional).
TIPO_REABRE = 'reabre'
TRANSICIONES_REABRIR = frozenset({('cancelada', 'disponible')})
TIPO_ENTREGA_MANO = 'entrega_mano'
TRANSICIONES_A_MANO = frozenset({
    ('pendiente', 'entregada'), ('disponible', 'entregada'), ('tomada', 'entregada'), ('no_estuvo', 'entregada'),
})
# «Deshacer entregado» (así en el origen, 20 dic 2026): Gerencia (o un administrador) devuelve una entrega marcada
# «Entregada» por error a «tomada» (el mismo chofer), «disponible» o «no estuvo en casa», con nota obligatoria. SOLO con
# ``tipo='deshace'``: el libro conserva la fila «Entregada» y suma otra «Se deshizo la entrega».
TIPO_DESHACE = 'deshace'
TRANSICIONES_DESHACER = frozenset({('entregada', 'tomada'), ('entregada', 'disponible'), ('entregada', 'no_estuvo')})

# «Regresa a la tienda» (23 dic 2026): el chofer deja un pedido con el que YA había salido. No vuelve a la lista:
# queda esperando hasta que Bodega lo recibe. SOLO con ``tipo='regresa'``.
TIPO_REGRESA = 'regresa'
TRANSICIONES_REGRESAR = frozenset({('tomada', 'pendiente')})

# --- Avisos a Gerencia cuando algo se traba (en horas; 0 = apagado). Los de fábrica los dio el dueño (23 dic 2026):
# nadie lo toma en 5 h, lo tomó y no sale en 2 h, va en camino y no cierra en 4 h. Son ajustes de Gerencia.
HORAS_SIN_TOMAR = 5
HORAS_SIN_SALIR = 2
HORAS_SIN_CERRAR = 4
MAX_HORAS_AVISO = 72


def horas_de_aviso(horas):
    """Las horas que valen para un aviso: un entero de 1 a ``MAX_HORAS_AVISO``; 0 o cualquier cosa rara = apagado
    (nunca avisa por error)."""
    if isinstance(horas, int) and not isinstance(horas, bool) and 0 < horas <= MAX_HORAS_AVISO:
        return horas
    return 0


# --- Dejar un pedido: cinco motivos de un toque (23 dic 2026) ---------------------------------------------------------
MOTIVOS_DE_DEJAR = [
    ('no_puedo', 'No puedo ir'),
    ('carro', 'Carro dañado'),
    ('no_cabe', 'No cabe'),
    ('otro_dia', 'La clienta pidió otro día'),
    ('otro', 'Otro'),
]


def motivo_de_dejar(clave, texto=''):
    """El motivo que queda en el libro: el nombre del motivo escogido o, con «Otro» (o sin escoger), lo que escribió
    el chofer. Una clave que no existe cuenta como «sin escoger»."""
    nombres = dict(MOTIVOS_DE_DEJAR)
    if clave in nombres and clave != 'otro':
        return nombres[clave]
    return motivo_limpio(texto)


# --- Cómo salió el viaje ---------------------------------------------------------------------------------------------
RESULTADOS = {
    'entregada': {'texto': 'Entregado', 'nota_obligatoria': False,
                  'ayuda': 'Si quieres, deja una nota o una foto de cómo quedó.'},
    'no_estuvo': {'texto': 'No estuvo en casa', 'nota_obligatoria': True,
                  'ayuda': 'Cuéntanos qué pasó: ¿llamaste?, ¿tocaste?, ¿cuánto esperaste?'},
    'devuelta': {'texto': 'Se devolvió', 'nota_obligatoria': True,
                 'ayuda': 'Cuéntanos por qué se devolvió. Avisamos a Bodega y a Gerencia; tú no tienes que hacer más.'},
}
MIN_NOTA = 3
MAX_NOTA = 500
MENSAJE_NOTA = 'Cuéntanos en una frase qué pasó (por ejemplo: «no contestaron el teléfono»).'
# Lo que el chofer cerró se le ve (sin dirección ni teléfono) unos días, en su pestaña «Historial». De fábrica una
# semana (antes 3 días); Gerencia lo cambia en Envíos › Ajustes de los choferes (de 1 a ``MAX_DIAS_HISTORIAL``). Solo
# cambia cuánto ve el chofer en su celular: en el sistema no se borra nada.
DIAS_HISTORIAL = 7
MAX_DIAS_HISTORIAL = 31


def dias_historial_vigentes(dias):
    """Los días de historial que valen: los del ajuste o, si no sirve (texto, cero, negativo, de más), los de
    fábrica."""
    if isinstance(dias, int) and not isinstance(dias, bool) and 1 <= dias <= MAX_DIAS_HISTORIAL:
        return dias
    return DIAS_HISTORIAL


# --- El aviso a Bodega «pedido sin tomar» ----------------------------------------------------------------------------
# Cuántos minutos puede estar un pedido disponible sin que nadie lo tome antes de avisar a Bodega (una sola vez por
# oferta: al soltarla o volverla a ofrecer, el contador empieza de nuevo). De fábrica 20; Gerencia lo cambia en
# Envíos › Ajustes de los choferes y **0 lo apaga**. Bodega siempre puede despachar sin chofer.
MINUTOS_SIN_TOMAR_DE_FABRICA = 20
MAX_MINUTOS_SIN_TOMAR = 24 * 60

# --- Cuántos pedidos a la vez ---------------------------------------------------------------------------------------
# El tope de pedidos que un chofer puede llevar a la vez (los que tiene «tomados»). Lo pone Gerencia en Envíos ›
# Ajustes de los choferes. **0 = sin tope** y es lo de fábrica: nadie ha dado una cifra, así que no hay una de
# fábrica. El máximo solo es una guarda para que no se escriba un número absurdo.
TOPE_PEDIDOS_DE_FABRICA = 0
MAX_TOPE_PEDIDOS = 50

# --- «Dejar» un pedido ----------------------------------------------------------------------------------------------
# El chofer devuelve a «disponible» un pedido que había tomado, con un motivo corto (queda en el libro de la entrega).
MIN_MOTIVO = 3
MAX_MOTIVO = 200
MENSAJE_MOTIVO = 'Cuéntanos en pocas palabras por qué lo dejas (por ejemplo: «se me dañó el carro»).'

# --- Qué pedidos ven los choferes (así en el origen, 2026-12-11) ------------------------------------------------
# «zona»: un pedido NO aparece solo en la lista del chofer: aparece cuando quien reparte o Gerencia lo MANDA (y de
# fábrica es lo que decidió la dueña). «todos»: como hasta ahora, todo lo que está listo y pagado completo.
MODO_ZONA = 'zona'
MODO_TODOS = 'todos'
MODOS_OFRECER = [(MODO_ZONA, 'Solo los que manda quien reparte o Gerencia'), (MODO_TODOS, 'Todos los listos y pagados')]
MODO_OFRECER_DE_FABRICA = MODO_ZONA


def modo_ofrecer_valido(modo):
    return modo in (MODO_ZONA, MODO_TODOS)


def modo_ofrecer_vigente(modo):
    """El modo que vale: el del ajuste o, si no sirve (no está o trae algo raro), el de fábrica (solo los que manda la
    Zona)."""
    return modo if modo_ofrecer_valido(modo) else MODO_OFRECER_DE_FABRICA


# --- El orden de la lista del chofer ------------------------------------------------------------------------------
# De fábrica (así en el origen, 2026-12-12): «Por zona; dentro de cada zona, el más antiguo primero». Agrupa los
# pedidos por zona (el chofer los lleva por lote) y, en cada zona, sale primero el que lleva más tiempo esperando; los
# que no tienen zona van al final. Las zonas van por orden alfabético (sin acentos ni mayúsculas). Hasta el 2026-12-11
# la fábrica era «Por cercanía»: la migración 19.0.1.1.0 de este módulo la cambia SOLO si nadie la había tocado.
ORDEN_ZONA_ANTIGUO = 'zona_antiguo'
ORDEN_CERCANIA = 'cercania'
ORDEN_ANTIGUO = 'antiguo'
ORDEN_LEJOS = 'lejos'
ORDENES_LISTA = [
    (ORDEN_ZONA_ANTIGUO, 'Por zona; dentro de cada zona, el más antiguo primero'),
    (ORDEN_CERCANIA, 'Por cercanía a la bodega'),
    (ORDEN_ANTIGUO, 'Más antiguo primero'),
    (ORDEN_LEJOS, 'Más lejos primero'),
]
ORDENES_VALIDOS = tuple(clave for clave, _ in ORDENES_LISTA)
ORDEN_LISTA_DE_FABRICA = ORDEN_ZONA_ANTIGUO
# La fábrica de antes del 2026-12-12: la migración solo pasa a la de ahora a quien todavía la tiene.
ORDEN_LISTA_DE_FABRICA_ANTERIOR = ORDEN_CERCANIA


def orden_lista_vigente(orden):
    """El orden que vale: el del ajuste o, si no sirve, el de fábrica (por zona y, dentro de la zona, el más
    antiguo)."""
    return orden if orden in ORDENES_VALIDOS else ORDEN_LISTA_DE_FABRICA


# --- La vista y el orden que escoge cada chofer (rediseño del 23 dic 2026) -------------------------------------------
# El chofer escoge en su pantalla cómo ver «Disponibles»: en lista o agrupado por zona, y en qué orden. Lo que NO
# escoge sigue siendo de Gerencia: «tienda» es el orden del ajuste «Orden de la lista del chofer», y es el de entrada.
# Las palabras son las de la dirección (``?orden=cerca``): cortas y sin decir cómo se llama el orden por dentro.
VISTA_LISTA = 'lista'
VISTA_ZONA = 'zona'
VISTAS_DEL_CHOFER = [(VISTA_LISTA, 'Lista'), (VISTA_ZONA, 'Por zona')]
ORDEN_DE_LA_TIENDA = 'tienda'
ORDENES_DEL_CHOFER = [
    (ORDEN_DE_LA_TIENDA, 'Sugerido'),
    ('cerca', 'Más cerca'),
    ('lejos', 'Más lejos'),
    ('antiguo', 'Más antiguo'),
]
_ORDEN_DEL_CHOFER_A_LA_LLAVE = {'cerca': ORDEN_CERCANIA, 'lejos': ORDEN_LEJOS, 'antiguo': ORDEN_ANTIGUO}


def vista_del_chofer(vista):
    """La vista que vale: «lista» o «zona»; cualquier otra cosa cuenta como «lista»."""
    return vista if vista in (VISTA_LISTA, VISTA_ZONA) else VISTA_LISTA


def eleccion_de_orden(orden):
    """Lo que el chofer escogió («tienda», «cerca», «lejos» o «antiguo»); cualquier otra cosa cuenta como «tienda»
    (el orden que puso Gerencia)."""
    return orden if orden in _ORDEN_DEL_CHOFER_A_LA_LLAVE else ORDEN_DE_LA_TIENDA


def orden_para_el_motorizado(eleccion, de_gerencia):
    """La llave de orden (una de ``ORDENES_VALIDOS``) para la lista de ESTE chofer: la que escogió o, si no escogió
    (o escogió algo que no existe), la del ajuste de Gerencia."""
    return _ORDEN_DEL_CHOFER_A_LA_LLAVE.get(eleccion) or orden_lista_vigente(de_gerencia)


# --- La ruta hasta la zona (antes de tomar) -------------------------------------------------------------------------
# Antes de tomar un pedido el chofer puede abrir la ruta de la bodega al CENTRO de la zona: el punto del catálogo de
# lugares de envío, nunca el de la casa. Solo vale para lugares que son una zona de verdad (un barrio o un
# corregimiento): un edificio o un «lugar conocido» son un punto demasiado preciso para enseñarlo antes de tomar.
TIPOS_DE_ZONA = ('barrio', 'corregimiento')


def punto_de_zona(lat, lon, tipo):
    """«8.90110,-79.80110»: el centro de la zona para armar la ruta, o ``''`` si no se puede enseñar (el lugar no es
    un barrio ni un corregimiento, no trae punto, o trae algo que no es un punto de la Tierra)."""
    if tipo not in TIPOS_DE_ZONA:
        return ''
    for valor in (lat, lon):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
            return ''
    if (not lat and not lon) or abs(lat) > 90 or abs(lon) > 180:
        return ''
    return f'{lat:.5f},{lon:.5f}'


# --- Lo que ve el chofer ---------------------------------------------------------------------------------------------
# ``peaje`` (si el camino a la zona pasa por peaje, según el catálogo de lugares) y ``ruta_zona`` (el enlace de Google
# Maps de la bodega al centro de la zona) entraron el 23 dic 2026: son de la ZONA, no de la clienta.
# ``pago`` (así en el origen, 23 dic 2026: el chofer ve lo que le pagan por el viaje) es la ÚNICA clave de dinero y
# solo lleva lo que deja ``pago_limpio``: el envío de ESE viaje y cómo va. Nunca precios, totales ni la venta. La llena
# ``dcasa_choferes_cuentas`` y solo con su interruptor encendido; sin ese módulo, no sale.
CLAVES_DISPONIBLE = ('codigo', 'numero', 'zona', 'km', 'productos', 'fecha', 'llego', 'piezas', 'peaje', 'ruta_zona',
                     'pago')
CLAVES_TOMADA = CLAVES_DISPONIBLE + (
    'cliente', 'direccion', 'referencia', 'recibe', 'nota_venta', 'telefono', 'telefono_tel', 'avisar_llegue',
    'respaldo', 'respaldo_tel', 'respaldo_whatsapp', 'waze', 'google', 'tiene_punto', 'confiable', 'origen_punto',
    'foto_casa', 'sin_punto', 'tomada_el', 'direccion_mapa', 'en_camino', 'tomada_hace')
CLAVES_HISTORIAL = ('codigo', 'numero', 'zona', 'estado', 'estado_texto', 'cuando', 'pago')

# Cómo va el pago de un viaje, en las palabras que lee el chofer.
PAGO_TE_PAGAN = 'te_pagan'            # todavía no lo entrega: «Te pagan B/. X»
PAGO_POR_PAGARTE = 'por_pagarte'      # entregado, la tienda se lo debe
PAGO_PAGADO = 'pagado'                # ya se le pagó
PAGO_REVISION = 'revision'            # viaje fallido o pago a otro contacto: lo decide la tienda
PAGO_SIN_ENVIO = 'sin_envio'          # la venta no cobró envío (o salió gratis)
PAGO_POR_CONFIRMAR = 'por_confirmar'  # se cobró envío pero todavía no está anotado para pagarse
ESTADOS_DE_PAGO = (PAGO_TE_PAGAN, PAGO_POR_PAGARTE, PAGO_PAGADO, PAGO_REVISION, PAGO_SIN_ENVIO, PAGO_POR_CONFIRMAR)
CLAVES_DE_PAGO = ('estado', 'monto', 'frase')


def monto_txt(monto):
    """«B/. 15.00» (vacío si no es un número mayor que cero)."""
    if isinstance(monto, bool) or not isinstance(monto, (int, float)) or not math.isfinite(monto) or monto <= 0:
        return ''
    return f'B/. {monto:,.2f}'


def pago_limpio(pago):
    """El pago de un viaje tal como puede salir hacia el chofer: ``{'estado', 'monto', 'frase'}`` con textos cortos, o
    ``None`` si no hay nada que mostrar o no tiene esa forma (así nada más se cuela por esta clave)."""
    if not isinstance(pago, dict) or pago.get('estado') not in ESTADOS_DE_PAGO:
        return None
    monto, frase = pago.get('monto') or '', pago.get('frase') or ''
    if not isinstance(monto, str) or not isinstance(frase, str) or len(monto) > 24 or len(frase) > 60:
        return None
    return {'estado': pago['estado'], 'monto': monto, 'frase': frase}


def inicio_de_semana(dia, empieza=0):
    """El día en que empieza la semana de ``dia`` (``empieza``: 0 = lunes … 6 = domingo; algo raro = lunes)."""
    if isinstance(empieza, bool) or not isinstance(empieza, int) or not 0 <= empieza <= 6:
        empieza = 0
    return dia - timedelta(days=(dia.weekday() - empieza) % 7)


def recortar(datos, claves):
    """Solo las ``claves`` permitidas de ``datos`` (lo demás no sale)."""
    return {clave: datos[clave] for clave in claves if clave in datos}


def puede_pasar(de, a, tipo=None):
    if (de, a) in TRANSICIONES:
        return True
    return ((tipo == TIPO_REGRESA and (de, a) in TRANSICIONES_REGRESAR)
            or (tipo == TIPO_REPROGRAMA and (de, a) in TRANSICIONES_REPROGRAMAR)
            or (tipo == TIPO_REABRE and (de, a) in TRANSICIONES_REABRIR)
            or (tipo == TIPO_ENTREGA_MANO and (de, a) in TRANSICIONES_A_MANO)
            or (tipo == TIPO_DESHACE and (de, a) in TRANSICIONES_DESHACER))


# --- El aviso a Bodega ----------------------------------------------------------------------------
def minutos_sin_tomar_validos(minutos):
    """¿Sirve ese número de minutos como ajuste? Un entero de 0 (apagado) a un día (``MAX_MINUTOS_SIN_TOMAR``)."""
    return (isinstance(minutos, int) and not isinstance(minutos, bool)
            and 0 <= minutos <= MAX_MINUTOS_SIN_TOMAR)


def toca_avisar_sin_tomar(minutos, disponible_desde, ahora, ya_avisada=False):
    """¿Ya toca avisar a Bodega que nadie toma este pedido? Solo si el aviso está encendido (``minutos`` mayor que
    0), no se avisó antes en esta oferta (``ya_avisada``), se sabe desde cuándo está disponible y ya pasaron ``minutos``
    (justo a los ``minutos`` ya toca). Un ajuste que no sirve (texto, negativo…) cuenta como apagado: nunca avisa por
    error."""
    if ya_avisada or not disponible_desde or not minutos_sin_tomar_validos(minutos) or minutos <= 0:
        return False
    return ahora - disponible_desde >= timedelta(minutes=minutos)


# --- La nota --------------------------------------------------------------------------------------
def nota_limpia(texto):
    """La nota en una sola línea y de a lo sumo ``MAX_NOTA`` letras («» si no es un texto)."""
    if not isinstance(texto, str):
        return ''
    texto = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', ' ', texto)    # sin caracteres de control
    return ' '.join(texto.split())[:MAX_NOTA]


def problema_de_nota(resultado, nota):
    """Por qué esa nota no sirve para cerrar el viaje así (``None`` si sirve). La entrega no pide nota."""
    if resultado not in RESULTADOS:
        return 'No sabemos qué quieres marcar. Toca uno de los botones.'
    if RESULTADOS[resultado]['nota_obligatoria'] and len(nota_limpia(nota)) < MIN_NOTA:
        return MENSAJE_NOTA
    return None


def motivo_limpio(texto):
    """El motivo de dejar un pedido en una sola línea y de a lo sumo ``MAX_MOTIVO`` letras («» si no es un texto)."""
    return nota_limpia(texto)[:MAX_MOTIVO].strip()


def problema_de_motivo(texto):
    """Por qué ese motivo no sirve para dejar un pedido (``None`` si sirve): hace falta decir por qué."""
    if len(motivo_limpio(texto)) < MIN_MOTIVO:
        return MENSAJE_MOTIVO
    return None


# --- El tope de pedidos a la vez ------------------------------------------------------------------
def tope_valido(tope):
    """¿Sirve ese número como tope? Un entero de 0 (sin tope) a ``MAX_TOPE_PEDIDOS``."""
    return isinstance(tope, int) and not isinstance(tope, bool) and 0 <= tope <= MAX_TOPE_PEDIDOS


def hay_tope(tope):
    """¿Hay un tope puesto? Un ajuste que no sirve (texto, negativo…) cuenta como «sin tope»: nunca frena por error."""
    return tope_valido(tope) and tope > 0


def cabe(tope, lleva, quiere=1):
    """¿Puede un chofer que ya lleva ``lleva`` pedidos tomar ``quiere`` más? Sin tope (0) siempre."""
    return not hay_tope(tope) or lleva + quiere <= tope


def _pedidos(cuantos):
    return f'{cuantos} pedido' if cuantos == 1 else f'{cuantos} pedidos'


def mensaje_tope(tope, lleva, quiere=1):
    """Lo que se le dice al chofer cuando tomar ``quiere`` pedidos más pasa del tope (en palabras sencillas)."""
    if lleva >= tope:
        return (f'Ya llevas {_pedidos(lleva)} y lo más que se puede llevar a la vez son {tope}. '
                'Entrega o deja uno para poder tomar otro.')
    libres = tope - lleva
    return (f'Marcaste {_pedidos(quiere)}, pero solo puedes tomar {_pedidos(libres)} más: llevas {lleva} de '
            f'{tope} a la vez. Marca menos pedidos o deja uno de los que llevas.')


# --- El orden de la lista -------------------------------------------------------------------------
def _sin_acentos(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto) if not unicodedata.combining(c))


def _zona_normal(zona):
    """El nombre de la zona para comparar y ordenar: sin acentos, sin mayúsculas y sin espacios de más en las puntas
    (vacío si no hay zona)."""
    return _sin_acentos(zona).casefold().strip() if isinstance(zona, str) else ''


def clave_de_cercania(km, zona, desempate=0):
    """La llave para ordenar los pedidos de la lista del chofer **por cercanía y zona**: primero los más cerca de la
    tienda (los kilómetros que ya trae cada zona), con los de la misma zona juntos (los kilómetros son los de la zona;
    si dos zonas empatan, por su nombre sin acentos ni mayúsculas) y, al final, los que no tienen kilómetros (por zona
    y luego por ``desempate``, el orden de llegada). No agrega ningún dato: usa solo la zona y los km que ya ve el
    chofer."""
    con_km = (isinstance(km, (int, float)) and not isinstance(km, bool) and math.isfinite(km) and km > 0)
    return (0 if con_km else 1, round(float(km), 1) if con_km else 0.0, _zona_normal(zona), desempate)


def _km_usable(km):
    return isinstance(km, (int, float)) and not isinstance(km, bool) and math.isfinite(km) and km > 0


def _momento(valor):
    """Un instante como número para ordenar (los segundos de un ``datetime``) o ``None`` si no hay."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return valor.timestamp()
    except (AttributeError, OverflowError, OSError, ValueError):
        return None


def clave_de_orden(orden, km, zona, llegada, desempate=0):
    """La llave con que se ordena la lista del chofer según el ajuste «Orden de la lista».

    * ``zona_antiguo`` (de fábrica): los pedidos de la misma zona juntos (las zonas, por orden alfabético sin acentos ni
      mayúsculas) y, dentro de cada zona, el que lleva más tiempo esperando (``llegada``, un ``datetime``) primero; el
      que no trae fecha, al final de su zona, por el orden de llegada (``desempate``). Los pedidos **sin zona** van al
      final de la lista, también del más antiguo al más nuevo.
    * ``cercania`` (como era de fábrica): :func:`clave_de_cercania`.
    * ``antiguo``: lo que llegó primero va primero; lo que no trae fecha, al final por el orden de llegada.
    * ``lejos``: lo más lejos de la bodega primero (los kilómetros que ya ve el chofer), la misma zona junta; lo que no
      trae kilómetros, al final.
    Un orden que no existe cuenta como el de fábrica. No agrega ningún dato: usa solo lo que ya ve el chofer."""
    orden = orden_lista_vigente(orden)
    if orden == ORDEN_ZONA_ANTIGUO:
        nombre, momento = _zona_normal(zona), _momento(llegada)
        return (0 if nombre else 1, nombre, 0 if momento is not None else 1,
                momento if momento is not None else 0.0, desempate)
    if orden == ORDEN_ANTIGUO:
        momento = _momento(llegada)
        return (0 if momento is not None else 1, momento if momento is not None else 0.0, desempate)
    if orden == ORDEN_LEJOS:
        con_km = _km_usable(km)
        return (0 if con_km else 1, -round(float(km), 1) if con_km else 0.0, _zona_normal(zona), desempate)
    return clave_de_cercania(km, zona, desempate)


def hace_txt(segundos):
    """«ahora», «hace 5 min», «hace 2 h», «hace 3 días» (vacío si no se sabe)."""
    if isinstance(segundos, bool) or not isinstance(segundos, (int, float)) or not math.isfinite(segundos):
        return ''
    segundos = max(0, int(segundos))
    minutos = segundos // 60
    if minutos < 1:
        return 'ahora'
    if minutos < 60:
        return f'hace {minutos} min'
    horas = minutos // 60
    if horas < 24:
        return f'hace {horas} h'
    dias = horas // 24
    return f'hace {dias} día' if dias == 1 else f'hace {dias} días'


def partes_de_zona(zona):
    """``(barrio, resto)`` de «Barrio Colón, La Chorrera» → («Barrio Colón», «La Chorrera»); sin coma, todo es el
    barrio; sin zona, («», «»)."""
    if not isinstance(zona, str) or not zona.strip():
        return '', ''
    barrio, _coma, resto = zona.strip().partition(', ')
    return barrio.strip(), resto.strip()


def agrupar_por_zona(pedidos):
    """Los pedidos de la lista (los diccionarios que ya ve el chofer), en grupos por zona y **sin cambiar el orden**:
    cada zona aparece donde sale su primer pedido. Devuelve ``[{'llave', 'titulo', 'sub', 'km', 'peaje', 'pedidos'}]``;
    ``llave`` es la zona sin acentos ni mayúsculas (vacía si no hay zona: «Zona por confirmar»). No agrega ningún
    dato: la zona, los km y el peaje son los del primer pedido del grupo, que ya los trae."""
    grupos = {}
    for pedido in pedidos or ():
        zona = pedido.get('zona') or ''
        llave = _zona_normal(zona)
        grupo = grupos.get(llave)
        if grupo is None:
            barrio, resto = partes_de_zona(zona)
            grupo = grupos[llave] = {
                'llave': llave, 'titulo': barrio or 'Zona por confirmar', 'sub': resto,
                'km': pedido.get('km') or '', 'peaje': bool(pedido.get('peaje')), 'pedidos': []}
        grupo['pedidos'].append(pedido)
    return list(grupos.values())


def codigos_de_la_zona(pedidos, llave):
    """Los códigos de los pedidos de esa zona (``llave`` como la da :func:`agrupar_por_zona`): los que quedan
    marcados al tocar «Marcar los N». Una llave vacía o que no es de ninguna zona no marca nada."""
    llave = _zona_normal(llave) if isinstance(llave, str) else ''
    if not llave:
        return set()
    return {p['codigo'] for p in pedidos or () if _zona_normal(p.get('zona') or '') == llave}


def resumen_de_productos(productos, maximo=3):
    """«1 × Cama Queen · 1 × Colchón Queen» y, si hay más de ``maximo``, «… y 2 más»: lo que lleva, en corto."""
    lineas = [f"{p.get('cantidad', '')} × {p.get('nombre', '')}" for p in productos or () if isinstance(p, dict)]
    texto = ' · '.join(lineas[:maximo])
    if len(lineas) > maximo:
        texto += f' y {len(lineas) - maximo} más'
    return texto


NUMERO_DE_ENTREGA = re.compile(r'^ENT-\d{1,9}$')


def numero_visto(texto):
    """El número de entrega como lo vio el chofer en su lista («ENT-00042»), o ``''`` si lo que llega no tiene esa
    forma. Sirve para nombrarle un pedido que marcó y ya no estaba SIN buscarlo en la base: así un código ajeno y uno
    inventado siguen dando la misma respuesta."""
    return texto if isinstance(texto, str) and NUMERO_DE_ENTREGA.match(texto) else ''


def lista_de_numeros(numeros):
    """«ENT-00041», «ENT-00041 y ENT-00042», «ENT-00040, ENT-00041 y ENT-00042»."""
    numeros = [n for n in numeros or () if n]
    if len(numeros) <= 1:
        return ''.join(numeros)
    return ', '.join(numeros[:-1]) + ' y ' + numeros[-1]


def llego_hace(segundos):
    """«llegó hace 5 min», «llegó hace 2 h», «llegó hace 3 días» (vacío si no se sabe). Menos de un minuto: «llegó
    ahora»."""
    hace = hace_txt(segundos)
    return f'llegó {hace}' if hace else ''


def piezas_txt(cantidades):
    """«3 piezas» (o «1 pieza») a partir de las cantidades de cada línea (vacío si no hay piezas). Una cantidad con
    decimales (2,5 metros) suma como viene y se escribe sin ceros de más."""
    total = 0.0
    for cantidad in cantidades or ():
        if isinstance(cantidad, bool) or not isinstance(cantidad, (int, float)) or not math.isfinite(cantidad):
            continue
        total += max(0.0, float(cantidad))
    if total <= 0:
        return ''
    texto = str(int(total)) if total == int(total) else f'{total:g}'.replace('.', ',')
    return f'{texto} pieza' if total == 1 else f'{texto} piezas'


# --- Mandar al chofer ---------------------------------------------------------------------------
def texto_aviso_chofer(nombre, numeros, zona):
    """El texto FIJO del aviso por WhatsApp al chofer: «Hola Alejandro, hay un pedido nuevo en el sistema: ENT-00012,
    zona Barrio Colón, La Chorrera.». Solo el nombre de pila del chofer, el número de la entrega y la zona: nunca el
    cliente, su teléfono, la dirección ni dinero."""
    pila = (nombre or '').split()[0] if isinstance(nombre, str) and nombre.split() else ''
    saludo = f'Hola {pila}' if pila else 'Hola'
    numeros = [n for n in (numeros or ()) if isinstance(n, str) and n.strip()]
    if len(numeros) > 1:
        lista = ', '.join(numeros[:-1]) + ' y ' + numeros[-1]
        cuerpo = f'hay pedidos nuevos en el sistema: {lista}'
    else:
        cuerpo = f'hay un pedido nuevo en el sistema: {numeros[0] if numeros else ""}'.rstrip(': ')
    zona = (zona or '').strip() if isinstance(zona, str) else ''
    return f'{saludo}, {cuerpo}' + (f', zona {zona}.' if zona else '.')


# --- El historial del chofer, por día ---------------------------------------------------------------
DIAS_DE_LA_SEMANA = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')


def hora_txt(momento):
    """«3:40 p. m.» de un ``datetime`` ya en la hora de Panamá (vacío si no es una fecha)."""
    try:
        hora, minuto = momento.hour, momento.minute
    except AttributeError:
        return ''
    return f"{hora % 12 or 12}:{minuto:02d} {'a. m.' if hora < 12 else 'p. m.'}"


def dia_txt(dia, hoy):
    """«Hoy · miércoles 23», «Ayer · martes 22» o «lunes 21» (``dia`` y ``hoy`` son fechas de Panamá)."""
    try:
        nombre = f'{DIAS_DE_LA_SEMANA[dia.weekday()]} {dia.day}'
        atras = (hoy - dia).days
    except (AttributeError, TypeError):
        return ''
    if atras == 0:
        return f'Hoy · {nombre}'
    if atras == 1:
        return f'Ayer · {nombre}'
    return nombre


def globo(cuantos):
    """El numerito de una pestaña: el número o, de 100 en adelante, «99+» (para que nunca se salga de su pestaña)."""
    if isinstance(cuantos, bool) or not isinstance(cuantos, int) or cuantos < 0:
        return ''
    return '99+' if cuantos > 99 else str(cuantos)


def cuantos_txt(cuantos, uno, varios):
    """«1 pedido» / «3 pedidos»."""
    return f'{cuantos} {uno if cuantos == 1 else varios}'


# --- Textos ---------------------------------------------------------------------------------------
def km_txt(km):
    """«12 km» o «12,5 km» (vacío si no hay un número mayor que cero)."""
    if isinstance(km, bool) or not isinstance(km, (int, float)) or not math.isfinite(km) or km <= 0:
        return ''
    redondeado = round(float(km), 1)
    texto = f'{redondeado:.1f}'.rstrip('0').rstrip('.').replace('.', ',')
    return f'{texto} km'
