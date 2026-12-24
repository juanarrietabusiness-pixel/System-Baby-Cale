"""Lo que dice el correo «su pedido va en camino» a la clienta (así en el origen, 2026-12-12), en Python puro y sin
base de datos.

Es la MISMA redacción que ve la clienta en «Mi cuenta» (``motor/entrega_visible.py``: «En camino» y «Su pedido ya va
hacia su casa…»): el correo solo la repite en su bandeja. Lleva únicamente:

* el primer nombre de la clienta (si lo hay) y la referencia de su pedido (la que ve en Mi cuenta),
* el estado («En camino») y la frase de Mi cuenta,
* si la compra sale en más de una entrega, cuál es esta («Entrega 1 de 2»).

**Nunca** el nombre, el teléfono ni la foto del chofer, ni las notas del libro, ni el número o el código de la entrega,
ni dinero (totales, saldos, precios). :func:`contenido` solo recibe lo anterior y :func:`recortar` deja pasar
únicamente las claves de ``CLAVES`` (lista blanca): lo que no está ahí no sale en el correo aunque alguien lo agregue
por descuido.
"""
from . import entrega_visible as visible

# Lo único que llega a la plantilla del correo. Todo lo demás se descarta en ``recortar``.
CLAVES = ('nombre', 'numero', 'estado', 'texto', 'consejo', 'parte')

# Un consejo corto de quien sabe de casas: lo único que el correo dice y Mi cuenta no.
CONSEJO = 'Por favor, esté pendiente para recibirlo.'


def recortar(datos, claves):
    """Solo las ``claves`` permitidas de ``datos`` (lo demás no sale)."""
    return {clave: datos[clave] for clave in claves if clave in datos}


def parte_txt(posicion, total):
    """«Entrega 1 de 2» (como en Mi cuenta) si la compra sale en más de una entrega; si no, vacío."""
    if isinstance(posicion, int) and isinstance(total, int) and not isinstance(posicion, bool) \
            and not isinstance(total, bool) and total > 1 and 1 <= posicion <= total:
        return f'Entrega {posicion} de {total}'
    return ''


def contenido(nombre, numero, posicion=1, total=1):
    """Lo que dice el correo: ``nombre`` (primer nombre de la clienta, o vacío), ``numero`` (la referencia del pedido),
    ``estado`` y ``texto`` (los de Mi cuenta), ``consejo`` y ``parte`` («Entrega 1 de 2» o vacío)."""
    return recortar({
        'nombre': (nombre or '').strip() if isinstance(nombre, str) else '',
        'numero': (numero or '').strip() if isinstance(numero, str) else '',
        'estado': visible.TITULOS[visible.EN_CAMINO],
        'texto': visible.TEXTOS[visible.EN_CAMINO],
        'consejo': CONSEJO,
        'parte': parte_txt(posicion, total),
    }, CLAVES)

