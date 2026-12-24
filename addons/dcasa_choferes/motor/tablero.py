"""El tablero de entregas (Envíos › Tablero de entregas), en Python puro y sin base de datos.

Así en el origen (2026-12-15): «después de mandar un pedido al chofer no hay forma de saber cuántos se mandaron y
cuáles no, cuáles ya tomó un chofer o cuándo un chofer devuelve uno… o cuando una clienta dice que no estará en casa».
El tablero pone cada pedido a domicilio en UNA columna, con su número grande arriba:

* ``por_mandar``: pagado completo y a domicilio, y todavía nadie lo mandó al chofer (sin entrega o «esperando»); también
  el que se reprogramó y ya le llegó el día.
* ``sin_tomar``: mandado (``disponible``), ningún chofer lo ha tomado.
* ``en_camino``: lo lleva un chofer (``tomada``).
* ``reprogramar``: la clienta no estuvo (``no_estuvo``) o se reprogramó para otro día que todavía no llega.
* ``devuelta``: se devolvió y Bodega todavía no dice que lo recibió.
* ``entregada_hoy``: entregado hoy (día de Panamá).

Lo que no cae en ninguna (entregado otro día, devuelto y ya recibido, «ya no hace falta») no sale en el tablero: sigue
en Envíos › Entregas de los choferes, con su libro.
"""
from datetime import date, timedelta

ETAPAS = [
    ('por_mandar', 'Por mandar al chofer'),
    ('sin_tomar', 'Mandado, sin tomar'),
    ('en_camino', 'En camino'),
    ('reprogramar', 'La clienta no estaba / reprogramar'),
    ('devuelta', 'Devuelto: falta recibir en bodega'),
    ('entregada_hoy', 'Entregado hoy'),
]
NOMBRES_ETAPA = dict(ETAPAS)

# Desde qué estados se puede reprogramar una entrega (lo ya cerrado o cancelado, no).
REPROGRAMABLES = ('pendiente', 'disponible', 'tomada', 'no_estuvo')

MOTIVOS = [
    ('no_estara', 'La clienta no estará en casa'),
    ('otro_dia', 'La clienta pidió otro día'),
    ('no_contesto', 'La clienta no contestó'),
    ('otro', 'Otro motivo (escríbelo en la nota)'),
]
NOMBRES_MOTIVO = dict(MOTIVOS)
MAX_FRANJA = 60
# Solo una guarda contra una fecha escrita mal (un año de más): no es una regla del negocio.
MAX_DIAS_ADELANTE = 120
MIN_NOTA_OTRO = 3


def etapa(estado, *, hoy, reprogramada_para=None, recibida=False, cerrada_dia=None, regresa=False):
    """La columna del tablero de una entrega (``estado`` ``None``: un pedido pagado a domicilio que todavía no tiene
    entrega del chofer). ``None`` si no va en el tablero."""
    if estado is None:
        return 'por_mandar'
    if estado == 'pendiente':
        if regresa:         # el chofer lo dejó cuando ya había salido: falta que Bodega lo reciba
            return 'devuelta'
        if reprogramada_para and reprogramada_para > hoy:
            return 'reprogramar'
        return 'por_mandar'
    if estado == 'disponible':
        return 'sin_tomar'
    if estado == 'tomada':
        return 'en_camino'
    if estado == 'no_estuvo':
        return 'reprogramar'
    if estado == 'devuelta':
        return None if recibida else 'devuelta'
    if estado == 'entregada':
        return 'entregada_hoy' if cerrada_dia == hoy else None
    return None


def reprogramada_a_futuro(reprogramada_para, hoy):
    """¿Se acordó con la clienta un día que todavía no llega? (Entonces no se le ofrece a los choferes antes.)"""
    return bool(reprogramada_para) and reprogramada_para > hoy


def franja_limpia(texto):
    if not isinstance(texto, str):
        return ''
    return ' '.join(texto.split())[:MAX_FRANJA]


def problema_de_reprogramar(fecha, motivo, hoy, nota=''):
    """Por qué no se puede reprogramar así (``None`` si se puede), en palabras sencillas."""
    if not isinstance(fecha, date):
        return 'Escoge el día que acordaste con la clienta.'
    if fecha < hoy:
        return 'Ese día ya pasó: escoge hoy o un día que venga.'
    if fecha > hoy + timedelta(days=MAX_DIAS_ADELANTE):
        return 'Ese día está muy lejos: revisa la fecha.'
    if motivo not in NOMBRES_MOTIVO:
        return 'Escoge el motivo.'
    if motivo == 'otro' and len(' '.join(str(nota or '').split())) < MIN_NOTA_OTRO:
        return 'Escribe en la nota qué pasó.'
    return None


def para_txt(fecha, franja=''):
    """«Para el 18/12/2026 · de 2 a 5 de la tarde» (vacío sin fecha)."""
    if not isinstance(fecha, date):
        return ''
    texto = f'Para el {fecha.strftime("%d/%m/%Y")}'
    franja = franja_limpia(franja)
    return f'{texto} · {franja}' if franja else texto


def tiempo_txt(segundos):
    """«hace 5 min», «hace 2 h 10 min», «hace 3 días» (nunca negativo; vacío si no se sabe)."""
    if isinstance(segundos, bool) or not isinstance(segundos, (int, float)):
        return ''
    minutos = max(0, int(segundos // 60))
    if minutos < 1:
        return 'hace un momento'
    if minutos < 60:
        return f'hace {minutos} min'
    horas, resto = divmod(minutos, 60)
    if horas < 24:
        return f'hace {horas} h' + (f' {resto} min' if resto else '')
    dias = horas // 24
    return f'hace {dias} día' + ('' if dias == 1 else 's')


def en_alerta(etapa_, segundos, minutos_sin_tomar, para_hoy_o_antes=False):
    """¿La tarjeta va en rojo? «Mandado, sin tomar» pasados los minutos del aviso «pedido sin tomar» (0 lo apaga), y
    «Por mandar» de un pedido reprogramado cuyo día ya llegó (hay que mandarlo hoy)."""
    if etapa_ == 'sin_tomar':
        return (isinstance(minutos_sin_tomar, int) and minutos_sin_tomar > 0 and isinstance(segundos, (int, float))
                and segundos >= minutos_sin_tomar * 60)
    if etapa_ == 'por_mandar':
        return bool(para_hoy_o_antes)
    return False


def nombre_de_pila(nombre):
    nombre = ' '.join(str(nombre or '').split())
    return nombre.split()[0].capitalize() if nombre else ''


def texto_reprogramada_chofer(nombre, numero, para):
    """El texto FIJO del aviso por WhatsApp al chofer que llevaba un pedido que se reprogramó: solo su nombre de pila,
    el número de la entrega y el día. Nunca la clienta, su teléfono, la dirección ni dinero."""
    pila = nombre_de_pila(nombre)
    saludo = f'Hola {pila}' if pila else 'Hola'
    return f'{saludo}, el pedido {numero} se reprogramó ({para.lower()}): ya no lo lleves por ahora.'


# --- Mover una tarjeta de una columna a otra (Gerencia, así en el origen, 20 dic 2026) ------------------------------
# Gerencia, por encima de los choferes, arrastra una tarjeta a otra columna (o usa «Mover a…» en el celular). Cada
# movida es una de las acciones que ya existían (mandar, asignar, soltar, volver a ofrecer, reprogramar, entregado a
# mano…): pasa por ``_transicion`` y queda en el libro. Esta tabla dice, para cada tarjeta (su columna y el estado de
# su entrega), qué hace soltarla en cada columna, qué hay que pedir antes y, si no se puede, por qué.
PIDE_CHOFER = 'chofer'          # escoger el chofer (ventana chica)
PIDE_NOTA = 'nota'              # escribir qué pasó (obligatoria)
PIDE_CONFIRMAR = 'confirmar'    # confirmar (con nota opcional): lo que no se deshace
PIDE_DIA = 'dia'                # la ventana de «Reprogramar» (el día acordado)

NO_DEVOLVER = 'Solo se marca «Devuelto» lo que lleva un chofer ahora (en «En camino»).'
NO_DESDE_DEVUELTA = ('Lo devuelto no sale otra vez desde el tablero: cuando llegue, toca «Recibido en bodega». Para '
                     'llevarlo de nuevo hace falta una salida nueva de Bodega.')
NO_DESDE_ENTREGADA = ('Ya está entregado. Si fue un error, Gerencia lo deshace soltándolo en «En camino», «Mandado, '
                      'sin tomar» o «La clienta no estaba / reprogramar» (con nota); el libro no se borra.')
NO_TOMADA_A_POR_MANDAR = ('Lo lleva un chofer: para que no salga hoy, suéltalo en «La clienta no estaba / '
                          'reprogramar»; '
                          'para que lo tome otro, en «Mandado, sin tomar».')
MISMA_COLUMNA = 'Ya está en esa columna.'


def _m(accion, pide=None, texto=''):
    return {'accion': accion, 'pide': pide, 'texto': texto}


def _no(motivo):
    return {'accion': None, 'pide': None, 'texto': '', 'motivo': motivo}


# (columna, estado de la entrega o None) → {columna destino: movida}. ``en_camino → en_camino`` y ``reprogramar →
# reprogramar`` son «otro chofer» y «cambiar el día»: salen en el menú; arrastrar en la misma columna no hace nada.
_POR_MANDAR = {
    'sin_tomar': _m('mandar', None, 'Mandar al chofer'),
    'en_camino': _m('mandar_asignar', PIDE_CHOFER, 'Dárselo a un chofer'),
    'reprogramar': _m('reprogramar', PIDE_DIA, 'Reprogramar con la clienta'),
    'devuelta': _no(NO_DEVOLVER),
    'entregada_hoy': _m('entregar', PIDE_CONFIRMAR, 'Marcar entregado a mano'),
}
_REPROGRAMADA = {
    'por_mandar': _m('reprogramar_hoy', PIDE_DIA, 'Para hoy'),
    'sin_tomar': _m('mandar', None, 'Mandar al chofer ya'),
    'en_camino': _m('mandar_asignar', PIDE_CHOFER, 'Dárselo a un chofer'),
    'reprogramar': _m('reprogramar', PIDE_DIA, 'Cambiar el día'),
    'devuelta': _no(NO_DEVOLVER),
    'entregada_hoy': _m('entregar', PIDE_CONFIRMAR, 'Marcar entregado a mano'),
}
MOVIDAS = {
    ('por_mandar', None): _POR_MANDAR,
    ('por_mandar', 'pendiente'): _POR_MANDAR,
    ('sin_tomar', 'disponible'): {
        'por_mandar': _m('retirar', None, 'Quitar de la lista de los choferes'),
        'en_camino': _m('asignar', PIDE_CHOFER, 'Dárselo a un chofer'),
        'reprogramar': _m('reprogramar', PIDE_DIA, 'Reprogramar con la clienta'),
        'devuelta': _no(NO_DEVOLVER),
        'entregada_hoy': _m('entregar', PIDE_CONFIRMAR, 'Marcar entregado a mano'),
    },
    ('en_camino', 'tomada'): {
        'por_mandar': _no(NO_TOMADA_A_POR_MANDAR),
        'sin_tomar': _m('soltar', None, 'Quitárselo al chofer (que lo tome otro)'),
        'en_camino': _m('asignar', PIDE_CHOFER, 'Pasárselo a otro chofer'),
        'reprogramar': _m('reprogramar', PIDE_DIA, 'Reprogramar con la clienta'),
        'devuelta': _m('devolver', PIDE_NOTA, 'Se devolvió'),
        'entregada_hoy': _m('entregar', PIDE_CONFIRMAR, 'Marcar entregado a mano'),
    },
    ('reprogramar', 'no_estuvo'): {
        'por_mandar': _m('reprogramar_hoy', PIDE_DIA, 'Para hoy'),
        'sin_tomar': _m('reofrecer', None, 'Volver a ofrecer'),
        'en_camino': _m('reofrecer_asignar', PIDE_CHOFER, 'Volver a ofrecer a un chofer'),
        'reprogramar': _m('reprogramar', PIDE_DIA, 'Poner el día acordado'),
        'devuelta': _no(NO_DEVOLVER),
        'entregada_hoy': _m('entregar', PIDE_CONFIRMAR, 'Marcar entregado a mano'),
    },
    ('reprogramar', 'pendiente'): _REPROGRAMADA,
    ('devuelta', 'devuelta'): {destino: _no(NO_DESDE_DEVUELTA) for destino, _n in ETAPAS if destino != 'devuelta'},
    # Deshacer «Entregado» (así en el origen, 20 dic 2026): solo a estas tres columnas y con nota.
    ('entregada_hoy', 'entregada'): {
        'por_mandar': _no(NO_DESDE_ENTREGADA),
        'sin_tomar': _m('deshacer_sin_tomar', PIDE_NOTA, 'Deshacer «Entregado»: que lo tome un chofer'),
        'en_camino': _m('deshacer_en_camino', PIDE_NOTA, 'Deshacer «Entregado»: sigue con su chofer'),
        'reprogramar': _m('deshacer_reprogramar', PIDE_NOTA, 'Deshacer «Entregado»: la clienta no estaba'),
        'devuelta': _no(NO_DESDE_ENTREGADA),
    },
}
ACCIONES = frozenset(m['accion'] for movidas in MOVIDAS.values() for m in movidas.values() if m['accion'])


def movida(etapa_, estado, destino):
    """Qué hace soltar en ``destino`` una tarjeta de la columna ``etapa_`` cuya entrega está en ``estado`` (``None``:
    sin entrega del chofer todavía): ``{'accion', 'pide', 'texto'}``, o ``{'accion': None, 'motivo'}`` si no se
    puede. Nunca falla."""
    if destino not in NOMBRES_ETAPA:
        return _no('Esa columna no existe.')
    movidas = MOVIDAS.get((etapa_, estado or None))
    if movidas is None:
        return _no('Este pedido ya no está en el tablero: actualiza.')
    if destino not in movidas:
        return _no(MISMA_COLUMNA)
    return dict(movidas[destino])


def tabla_de_movidas():
    """La tabla para la pantalla: ``{'columna:estado': {destino: movida}}`` (``estado`` vacío si no hay entrega)."""
    return {f'{columna}:{estado or ""}': {destino: dict(m) for destino, m in movidas.items()}
            for (columna, estado), movidas in MOVIDAS.items()}


# --- Deshacer «Entregado» (así en el origen, 20 dic 2026) --------------------------------------------------------
# «Gerencia SÍ puede deshacer un "Entregado" marcado por error». Vuelve a una de tres columnas (nada más), con una nota
# obligatoria, por ``_transicion`` (``tipo='deshace'``): la fila «Entregada» del libro se queda y se suma otra.
# Gerencia, solo lo cerrado en los últimos ``DIAS_DESHACER`` días; un administrador, siempre. Si ya se le pagó al chofer
# el envío de esa venta (``dcasa.envio.por.pagar`` «Pagado»), no se deshace: ese dinero ya salió.
DIAS_DESHACER = 7
MIN_NOTA_DESHACER = 3
# columna del tablero → estado de la entrega
DESHACER = {'en_camino': 'tomada', 'sin_tomar': 'disponible', 'reprogramar': 'no_estuvo'}
DESHACER_OPCIONES = [
    ('en_camino', 'En camino (con el mismo chofer)'),
    ('sin_tomar', 'Mandado, sin tomar'),
    ('reprogramar', 'La clienta no estaba / reprogramar'),
]
ACCION_DESHACER = {'deshacer_' + columna: columna for columna in DESHACER}
NO_DESHACER_SIN_CHOFER = ('Este pedido no lo llevaba ningún chofer (se marcó entregado a mano): devuélvelo a «Mandado, '
                          'sin tomar» o a «La clienta no estaba / reprogramar».')
NO_DESHACER_VIEJO = ('Se entregó hace más de {dias} días: ya no se deshace desde aquí. Pídeselo a un administrador.')
NO_DESHACER_NO_ENTREGADA = 'Este pedido ya no está «Entregado»: actualiza y vuelve a mirarlo.'
NO_DESHACER_NOTA = 'Escribe por qué se deshace (qué pasó de verdad): queda en el libro de la entrega.'
NO_DESHACER_DESTINO = 'Escoge adónde vuelve: «En camino», «Mandado, sin tomar» o «La clienta no estaba / reprogramar».'


def nota_suficiente(nota):
    return len(' '.join(str(nota or '').split())) >= MIN_NOTA_DESHACER


def problema_de_deshacer(estado, destino, *, cerrada_el, ahora, es_admin, tiene_chofer, nota=None, pagado=''):
    """Por qué no se puede deshacer este «Entregado» (``None`` si se puede), en palabras sencillas. ``nota`` ``None``:
    todavía no se pidió (la pantalla pregunta antes de abrir la ventana). ``pagado``: el texto de lo que ya se le pagó
    al chofer (vacío si nada). Nunca falla."""
    if estado != 'entregada':
        return NO_DESHACER_NO_ENTREGADA
    if destino not in DESHACER:
        return NO_DESHACER_DESTINO
    if destino == 'en_camino' and not tiene_chofer:
        return NO_DESHACER_SIN_CHOFER
    if pagado:
        return pagado
    if not es_admin and (not cerrada_el or not ahora or ahora - cerrada_el > timedelta(days=DIAS_DESHACER)):
        return NO_DESHACER_VIEJO.format(dias=DIAS_DESHACER)
    if nota is not None and not nota_suficiente(nota):
        return NO_DESHACER_NOTA
    return None
