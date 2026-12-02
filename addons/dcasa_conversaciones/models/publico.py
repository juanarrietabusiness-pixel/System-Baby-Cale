"""La «vista pública» del catálogo para el asistente: funciones PURAS.

Lo que un cliente puede saber de un producto es lo mismo que ve en la tienda: nombre, código,
precio «+ ITBMS», medidas, combo, foto y una etiqueta de existencias (``disponible``, ``pocas`` o
``agotado``). **Nunca** el número de existencias, costos ni nada de inventario interno.

La búsqueda es por palabras, sin importar mayúsculas, acentos ni plural («colchón queen» encuentra
«COLCHON First Class» en tamaño Queen; «camas» encuentra «CAMA Queen Grey»), porque así escribe la gente
en WhatsApp.
"""
import re
import unicodedata

from odoo.addons.dcasa_base.disponibilidad import (  # noqa: F401 (la regla vive en dcasa_base; aquí, por compatibilidad)
    AGOTADO,
    DISPONIBLE,
    ETIQUETAS_EXISTENCIAS,
    POCAS,
    etiqueta_existencias,
)
from odoo.addons.dcasa_base.models.codigo_publico import es_codigo_publico, normalizar_codigo_publico

LIMITE_POR_DEFECTO = 5
LIMITE_MAXIMO = 8
# Cómo le dice la gente a lo que vende la tienda (análisis de 1.309 conversaciones, 2026-12-02: «¿tienen Pampers?» y
# el asistente contestaba «no manejamos Pampers» con los pañales en el catálogo). Solo palabras genéricas del tipo de
# producto: ninguna dice qué modelos hay ni a qué precio. Si la palabra del catálogo tampoco encuentra nada, la búsqueda
# sigue como siempre. (patrón sobre lo que escribió, palabra con la que se busca en el catálogo)
SINONIMOS = (
    (r'\bpampers?\b', 'pañal'),
    (r'\bpa[ñn]alitos?\b', 'pañal'),
    (r'\bpull[\s-]*ups?\b', 'pants'),
    (r'\bpa[ñn]itos?(?:\s+h[uú]medos?)?\b', 'toallitas'),
    (r'\bwipes\b', 'toallitas'),
    (r'\btoallas?\s+h[uú]medas?\b', 'toallitas'),
)


def normalizar(texto):
    """Minúsculas y sin acentos: «Colchón» → «colchon»."""
    texto = unicodedata.normalize('NFKD', str(texto or '').lower())
    return ''.join(c for c in texto if not unicodedata.combining(c))


def raiz(palabra):
    """Singular sencillo: «colchones» → «colchon», «camas» → «cama», «sofás» → «sofa»."""
    if len(palabra) > 5 and palabra.endswith('ones'):
        return palabra[:-2]
    if len(palabra) > 3 and palabra.endswith('s'):
        return palabra[:-1]
    return palabra


def palabras(consulta):
    return [raiz(p) for p in re.findall(r'[a-z0-9]+', normalizar(consulta)) if len(p) > 1 or p.isdigit()]


def con_sinonimos(consulta):
    """``(consulta con las palabras del catálogo, [{'dijo', 'es'}])``: «pampers talla 3» → «pañal talla 3».

    Sin ninguna palabra de la gente, ``(consulta, [])``."""
    texto, cambios = str(consulta or ''), []
    for patron, es in SINONIMOS:
        for dijo in re.findall(patron, texto, flags=re.IGNORECASE):
            cambio = {'dijo': ' '.join(dijo.lower().split()), 'es': es}
            if cambio not in cambios:
                cambios.append(cambio)
        texto = re.sub(patron, es, texto, flags=re.IGNORECASE)
    return texto, cambios


def puntuar(consulta, nombre, codigo, extra=''):
    """0 si no coincide; mayor es mejor. TODAS las palabras de la consulta deben aparecer.

    ``nombre``: nombre del producto; ``codigo``: referencias (puede traer varias, separadas por
    espacio); ``extra``: categorías, tamaños y colores. El código exacto gana a todo.
    """
    buscadas = palabras(consulta)
    if not buscadas:
        return 0
    n_nombre, n_codigo, n_extra = normalizar(nombre), normalizar(codigo), normalizar(extra)
    codigos = n_codigo.split()
    publico = normalizar_codigo_publico(consulta)   # «dck7m4px» es «DC-K7M4PX»
    if (normalizar(consulta).strip() in codigos and n_codigo.strip()) or (publico and publico.lower() in codigos):
        return 1000
    # El código público (DC-K7M4PX) es al azar: solo cuenta entero. Un pedazo suyo («zz», «tv») no significa nada
    # y se colaría en cualquier búsqueda corta.
    n_parcial = ' '.join(c for c in codigos if not es_codigo_publico(c.upper()))
    puntos = 0
    for palabra in buscadas:
        if palabra in n_nombre:
            puntos += 10 + (5 if re.search(rf'\b{re.escape(palabra)}', n_nombre) else 0)
        elif palabra in n_parcial:
            puntos += 8
        elif palabra in n_extra:
            puntos += 4
        else:
            return 0
    return puntos


def limite_seguro(valor, defecto=LIMITE_POR_DEFECTO, maximo=LIMITE_MAXIMO):
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        return defecto
    return min(max(valor, 1), maximo)


def precio_texto(precio, mas_itbms=True):
    """349.99 → «$349.99 + ITBMS» (el precio de D'CASA es sin ITBMS: el 7 % se suma en el carrito)."""
    base = f'${float(precio or 0):,.2f}'
    return f'{base} + ITBMS' if mas_itbms else base


def recortar(texto, largo=600):
    texto = re.sub(r'\s+', ' ', str(texto or '')).strip()
    return texto if len(texto) <= largo else texto[:largo - 1].rstrip() + '…'
