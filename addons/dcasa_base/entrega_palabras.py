"""Las palabras de la entrega a domicilio, UNA sola vez: lo que se le cuenta al cliente («Mi cuenta») y a la gente del
panel (la Zona y la venta) sobre dónde va el último pedido. Python puro, sin base de datos, solo biblioteca estándar.

Antes había dos copias casi iguales (``dcasa_mi_cuenta/motor/envio.py`` y
``dcasa_choferes/motor/entrega_visible.py``) porque ninguno de los dos módulos puede depender del otro; los dos dependen
de ``dcasa_base`` y por eso la regla vive aquí. Cada uno conserva su archivo con sus nombres de siempre, que ahora solo
eligen QUÉ CLAVES salen (la lista blanca): el cliente nunca recibe ``como_salio`` y el panel sí.

Los estados salen de la pantalla de los choferes (``dcasa_choferes``, docs/CHOFERES.md «Estados»). Aquí NO se importa
nada de ese módulo (puede no estar instalado): solo se traducen sus palabras.

* ``pendiente`` y ``disponible`` → «Preparando su pedido» (todavía no sale de la bodega).
* ``tomada`` → «En camino» (un chofer ya lo lleva).
* ``entregada`` → «Entregada».
* ``no_estuvo`` y ``devuelta`` → «No pudimos entregarla» (con una frase amable y qué hacer: escribirnos).
* ``cancelada`` («ya no hace falta»: Bodega lo despachó sin chofer o se canceló) no cuenta: la compra se cuenta con lo
  de siempre (la salida de bodega).

**Lo que nunca sale**: ni el nombre, ni el teléfono, ni la foto del chofer; ni las notas del libro; ni el número interno
de la entrega ni su código. :func:`resumir` solo recibe el estado, el intento y la fecha de cierre de cada entrega, y
:func:`recortar` deja pasar únicamente las claves que le pida quien llama (una lista blanca): lo que no está ahí no sale
aunque alguien lo agregue por descuido. ``como_salio`` es el NOMBRE DEL ESTADO («No estuvo en casa» o «Se devolvió»),
nunca la nota que escribió el chofer.
"""

PREPARANDO = 'preparando'
EN_CAMINO = 'en_camino'
ENTREGADA = 'entregada'
NO_PUDIMOS = 'no_pudimos'

# El estado de la entrega del chofer → lo que se cuenta. Un estado que no está aquí (como ``cancelada``, o uno nuevo que
# alguien agregue a los choferes sin decidir qué dice) NO cuenta: no se inventa nada.
DEL_CHOFER = {
    'pendiente': PREPARANDO,
    'disponible': PREPARANDO,
    'tomada': EN_CAMINO,
    'entregada': ENTREGADA,
    'no_estuvo': NO_PUDIMOS,
    'devuelta': NO_PUDIMOS,
}
# Los estados de ``dcasa.chofer.entrega`` que sí se miran.
ESTADOS_QUE_CUENTAN = tuple(DEL_CHOFER)

TITULOS = {
    PREPARANDO: 'Preparando su pedido',
    EN_CAMINO: 'En camino',
    ENTREGADA: 'Entregada',
    NO_PUDIMOS: 'No pudimos entregarla',
}

TEXTOS = {
    PREPARANDO: 'Estamos alistando su pedido para llevárselo. Cuando salga, aquí mismo lo va a ver '
                '«En camino».',
    EN_CAMINO: 'Su pedido ya va hacia su casa. Deje su celular a la mano por si hace falta ubicarle.',
    ENTREGADA: 'Su pedido ya llegó a su casa. ¡Que lo disfrute!',
    NO_PUDIMOS: 'No pudimos entregar su pedido esta vez. No se preocupe: escríbanos por WhatsApp y lo resolvemos '
                'juntos.',
}
# Se le ofreció otra vez después de un viaje que no salió (``intento`` mayor que 1): se le dice, sin prometer fecha.
TEXTO_OTRA_VEZ = 'Vamos a intentar llevarle su pedido otra vez.'
TEXTO_VARIAS = 'Su compra sale en más de una entrega: abajo ve cómo va cada una.'

CLAVES_PARTE = ('nombre', 'estado', 'titulo')
# El nombre del ESTADO (no la nota del chofer) de lo que no se pudo entregar, para quien atiende al cliente.
COMO_SALIO = {'no_estuvo': 'No estuvo en casa', 'devuelta': 'Se devolvió'}


def recortar(datos, claves):
    """Solo las ``claves`` permitidas de ``datos`` (lo demás no sale)."""
    return {clave: datos[clave] for clave in claves if clave in datos}


def del_chofer(estado_del_chofer):
    """Lo que cuenta un estado de ``dcasa.chofer.entrega`` (``None`` si ese estado no cuenta)."""
    return DEL_CHOFER.get(estado_del_chofer)


def titulo_de(estado, fecha=''):
    """«Entregada el 10 dic 2026» si se sabe el día; si no, el título de siempre."""
    titulo = TITULOS[estado]
    return f'{titulo} el {fecha}' if estado == ENTREGADA and fecha else titulo


def resumir(partes, fecha_fmt=str, claves=()):
    """El estado del último pedido a partir de sus entregas a domicilio, o ``None`` si ninguna cuenta.

    ``partes``: una por entrega (una venta con dos salidas tiene dos), cada una con ``estado`` (el de los choferes),
    ``intento`` (cuántas veces se ofreció) y ``cerrada_el`` (cuándo se cerró, o ``None``). ``fecha_fmt`` pone el día de
    una fecha en palabras del lector («10 dic 2026»). ``claves`` es la lista blanca de lo que sale hacia quien lo pidió
    (``estado``, ``titulo``, ``texto``, ``fecha``, ``partes``, ``como_salio``, ``hay_que_escribir``).

    Con una sola entrega, es lo suyo. Con varias manda lo que importa primero: si ya llegaron todas, «Entregada»; si
    alguna no se pudo, «No pudimos entregarla»; si alguna va en camino, «En camino»; si no, «Preparando su pedido».
    Con más de una, además sale cómo va cada una."""
    cuentan = [parte for parte in partes if del_chofer(parte.get('estado'))]
    if not cuentan:
        return None
    estados = [del_chofer(parte['estado']) for parte in cuentan]
    if all(estado == ENTREGADA for estado in estados):
        estado = ENTREGADA
    elif NO_PUDIMOS in estados:
        estado = NO_PUDIMOS
    elif EN_CAMINO in estados:
        estado = EN_CAMINO
    else:
        estado = PREPARANDO
    pares = list(zip(cuentan, estados, strict=True))
    cierres = [parte['cerrada_el'] for parte, e in pares if e == ENTREGADA and parte.get('cerrada_el')]
    fecha = fecha_fmt(max(cierres)) if cierres and estado == ENTREGADA else ''
    texto = TEXTOS[estado]
    if estado == PREPARANDO and any(e == PREPARANDO and (parte.get('intento') or 1) > 1 for parte, e in pares):
        texto = TEXTO_OTRA_VEZ
    detalle = []
    if len(cuentan) > 1:
        texto = f'{texto} {TEXTO_VARIAS}'
        for numero, (parte, e) in enumerate(pares, start=1):
            dia = fecha_fmt(parte['cerrada_el']) if e == ENTREGADA and parte.get('cerrada_el') else ''
            detalle.append(recortar({'nombre': f'Entrega {numero} de {len(cuentan)}', 'estado': e,
                                     'titulo': titulo_de(e, dia)}, CLAVES_PARTE))
    como_salio = ''
    if estado == NO_PUDIMOS:
        como_salio = ' · '.join(dict.fromkeys(
            COMO_SALIO[parte['estado']] for parte, e in pares if e == NO_PUDIMOS and parte['estado'] in COMO_SALIO))
    return recortar({
        'estado': estado,
        'titulo': titulo_de(estado, fecha),
        'texto': texto,
        'fecha': fecha,
        'partes': detalle,
        'como_salio': como_salio,
        # Lo que se le pide al cliente cuando no se pudo: escribirnos.
        'hay_que_escribir': estado == NO_PUDIMOS,
    }, claves)
