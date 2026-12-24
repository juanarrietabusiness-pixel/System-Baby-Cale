"""La ruta sugerida de un viaje con varias paradas (docs/CHOFERES.md › «Viajes por lote»), en Python puro.

Un chofer puede llevar varios pedidos a la vez. Este orden **solo sugiere**: el chofer decide. Se arma con datos que el
sistema YA tiene, sin servicios de pago ni mapas de terceros y sin inventar ninguna cifra:

* de dónde se sale: la tienda (el mismo punto de Google Maps de la calculadora de envíos);
* dónde queda cada parada: el punto de entrega que la clienta marcó (si lo marcó);
* la distancia entre dos puntos: **en línea recta** (la misma fórmula de «Usar mi ubicación» de la calculadora). No es
  la distancia por carretera: por eso la pantalla **no muestra** esa distancia, solo el orden.

El orden: la parada más cercana a la bodega primero y, desde ahí, la más cercana a la que se está (vecino más cercano);
después se afina un poco para que el recorrido, desde que sale de la bodega hasta la última parada, no tenga cruces
inútiles (2-opt). No cuenta el regreso: lo que importa es llegar a cada cliente cuanto antes. Las paradas **sin punto
en el mapa** no se pueden medir: van al final, por cercanía y zona (los km de su zona, los mismos que ya ve el chofer;
``reglas.clave_de_cercania``). Sin ningún punto, todo va por cercanía y zona. El mismo conjunto de paradas da siempre el
mismo orden (el empate lo desempata ``desempate``, el orden de llegada).
"""
from odoo.addons.dcasa_envios.motor import choferes as geo_envios

from . import reglas

# Cuántas pasadas, a lo más, da el afinado. Cada una prueba todos los cruces: con unas pocas paradas termina en la
# primera o segunda, y el tope solo existe para que un caso raro nunca se quede dando vueltas.
MAX_PASADAS = 50
EPSILON = 1e-9


def punto_de_texto(texto):
    """``'8.87,-79.78'`` → ``(8.87, -79.78)`` si es un punto de Panamá; si no, ``None``."""
    if not isinstance(texto, str) or texto.count(',') != 1:
        return None
    try:
        lat, lon = (float(parte) for parte in texto.split(','))
    except ValueError:
        return None
    return geo_envios.ubicacion_valida(lat, lon)


def _metros(a, b):
    return geo_envios.distancia_m(a[0], a[1], b[0], b[1])


def largo_del_recorrido(origen, puntos, vuelve=False):
    """Metros en línea recta de salir de ``origen`` y pasar por ``puntos`` en ese orden (con ``vuelve``, también de
    regreso a ``origen``)."""
    if not puntos:
        return 0.0
    camino = [origen, *puntos, *([origen] if vuelve else [])]
    return sum(_metros(camino[i], camino[i + 1]) for i in range(len(camino) - 1))


def _vecino_mas_cercano(origen, paradas):
    """Las posiciones de ``paradas`` (``[(desempate, punto)]``): siempre la más cercana a donde se está."""
    pendientes = list(range(len(paradas)))
    orden, aqui = [], origen
    while pendientes:
        mejor = min(pendientes, key=lambda i: (_metros(aqui, paradas[i][1]), paradas[i][0]))
        pendientes.remove(mejor)
        orden.append(mejor)
        aqui = paradas[mejor][1]
    return orden


def _afinar(origen, orden, paradas):
    """2-opt: invierte un tramo del recorrido cada vez que eso lo acorta (el recorrido sale de la bodega y termina en la
    última parada). Solo acepta mejoras reales, así que nunca lo empeora y siempre termina."""
    ruta = [origen] + [paradas[i][1] for i in orden]
    ultimo = len(ruta) - 1
    for _pasada in range(MAX_PASADAS):
        mejoro = False
        for i in range(1, ultimo):
            for j in range(i + 1, ultimo + 1):
                # Si el tramo llega hasta la última parada, no hay un lado de salida que cambiar.
                antes = _metros(ruta[i - 1], ruta[i]) + (_metros(ruta[j], ruta[j + 1]) if j < ultimo else 0.0)
                despues = _metros(ruta[i - 1], ruta[j]) + (_metros(ruta[i], ruta[j + 1]) if j < ultimo else 0.0)
                if despues < antes - EPSILON:
                    ruta[i:j + 1] = reversed(ruta[i:j + 1])
                    orden[i - 1:j] = reversed(orden[i - 1:j])
                    mejoro = True
        if not mejoro:
            break
    return orden


def ordenar_paradas(paradas, origen):
    """Las paradas en el orden sugerido.

    ``paradas``: ``[{'id', 'punto': (lat, lon) | None, 'km', 'zona', 'desempate'}]``. ``origen``: ``(lat, lon)`` de la
    tienda (o ``None`` si no se sabe: entonces todo va por cercanía y zona). Devuelve los ``id`` en orden. Un
    ``punto`` que no es de Panamá o no es un número cuenta como «sin punto»."""
    origen = geo_envios.ubicacion_valida(*origen) if origen else None
    con_punto, sin_punto = [], []
    for parada in paradas:
        punto = geo_envios.ubicacion_valida(*parada['punto']) if parada.get('punto') else None
        (con_punto if punto and origen else sin_punto).append((parada, punto))

    def por_cercania(par):
        parada = par[0]
        return reglas.clave_de_cercania(parada.get('km'), parada.get('zona'), parada.get('desempate', 0))

    medidas = sorted(con_punto, key=lambda par: par[0].get('desempate', 0))
    orden = _vecino_mas_cercano(origen, [(p[0].get('desempate', 0), p[1]) for p in medidas]) if medidas else []
    if len(orden) > 2:
        orden = _afinar(origen, orden, [(p[0].get('desempate', 0), p[1]) for p in medidas])
    return [medidas[i][0]['id'] for i in orden] + [par[0]['id'] for par in sorted(sin_punto, key=por_cercania)]
