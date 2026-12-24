"""Cómo se cuenta, para la gente del panel, dónde va la entrega a domicilio del último pedido de una clienta: Python
puro, sin base de datos (así en el origen, 2026-12-11: «mostrar la entrega del chofer en el caso de quien reparte y
en la
venta»).

Es la MISMA redacción que ve la clienta en «Mi cuenta» (``dcasa_mi_cuenta/motor/envio.py``): las cuatro palabras
«Preparando su pedido», «En camino», «Entregada» y «No pudimos entregarla», con las mismas frases y las mismas reglas
para juntar varias entregas de una venta. Viven UNA sola vez en ``dcasa_base/entrega_palabras.py`` (este módulo no puede
depender de Mi cuenta, pero los dos dependen de ``dcasa_base``); este archivo conserva los nombres de siempre y decide
qué claves salen hacia el panel. Una prueba (``tests/test_entrega_visible.py``) sigue comparando las dos caras.

* ``pendiente`` y ``disponible`` → «Preparando su pedido»; ``tomada`` → «En camino»; ``entregada`` → «Entregada»;
  ``no_estuvo`` y ``devuelta`` → «No pudimos entregarla»; ``cancelada`` («ya no hace falta») no cuenta.

**Solo lectura y sin datos del chofer**: ni su nombre, ni su teléfono, ni su foto, ni las notas del libro, ni el número
o el código de la entrega. :func:`resumir` solo recibe el estado, el intento y la fecha de cierre de cada entrega, y
:func:`recortar` deja pasar únicamente las claves de ``CLAVES`` y ``CLAVES_PARTE`` (lista blanca): lo que no esté ahí no
sale aunque alguien lo agregue por descuido. Lo único que se añade a las palabras de Mi cuenta es ``como_salio``, que es
el NOMBRE DEL ESTADO («No estuvo en casa» o «Se devolvió»), nunca la nota que escribió el chofer.
"""

from odoo.addons.dcasa_base import entrega_palabras as palabras
from odoo.addons.dcasa_base.entrega_palabras import (  # noqa: F401 (los nombres de siempre de este módulo)
    CLAVES_PARTE,
    COMO_SALIO,
    DEL_CHOFER,
    EN_CAMINO,
    ENTREGADA,
    ESTADOS_QUE_CUENTAN,
    NO_PUDIMOS,
    PREPARANDO,
    TEXTO_OTRA_VEZ,
    TEXTO_VARIAS,
    TEXTOS,
    TITULOS,
    del_chofer,
    recortar,
    titulo_de,
)

MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')

# Lo único que sale hacia la gente del panel (Zona y venta). Todo lo demás se descarta en ``recortar``.
CLAVES = ('estado', 'titulo', 'texto', 'fecha', 'partes', 'como_salio', 'hay_que_escribir')


def fecha_corta(dia):
    """«10 dic 2026» (como en Mi cuenta) a partir de un ``date``; vacío si no hay día."""
    return f'{dia.day} {MESES[dia.month - 1]} {dia.year}' if dia else ''


def resumir(partes, fecha_fmt=str):
    """El estado del último pedido a partir de sus entregas a domicilio, o ``None`` si ninguna cuenta (ver
    ``dcasa_base.entrega_palabras.resumir``). ``fecha_fmt`` pone el día de una fecha como texto (por omisión, ``str``;
    en el panel, «10 dic 2026» como en Mi cuenta). Además de lo de Mi cuenta sale ``como_salio``: el NOMBRE del estado
    («No estuvo en casa» o «Se devolvió»), nunca la nota del chofer."""
    return palabras.resumir(partes, fecha_fmt, CLAVES)
