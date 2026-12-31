"""Por dónde va el envío según la región (decisión del dueño, 2026-12-17: «las provincias van por Ferguson»).

Tres listas de Ajustes de Juan, que Gerencia cambia en la pantalla o por MCP (``cambiar_envio_por_agencia``):

* ``agencia`` (el interior): solo por la agencia de Ajustes de Juan (el Ferguson). ``cotizar_envio`` lo contesta
  directo, con el monto de Ajustes (lo que cobra el motorizado por llevarlo al Ferguson), sin pedir la barriada ni
  pasar a una persona.
* ``ambas`` (Panamá Oeste): el motorizado (la calculadora) o el Ferguson, lo que prefiera la clienta.
* ``sin_envio`` (Darién): «por el momento no enviamos a Darién»; sin cifras y sin pasar a una persona. Desde el
  2026-12-30 no es una lista aparte: son los vetos «de ninguna forma» de Envíos › Lugares a donde no enviamos
  (``dcasa.envio.veto``), y MANDAN sobre las otras dos listas.

La ciudad de Panamá no está en ninguna: solo el motorizado, como siempre.

Cómo se reconoce un lugar (aquí no hay modelos de Odoo: se prueba solo): palabras enteras, sin importar mayúsculas ni
tildes. «Colón», «vivo en Colón» y «David, Chiriquí» caen; «Colonia» no (no es la palabra entera) y tampoco «Calle
Colón» ni «Plaza Herrera»: una calle, una avenida, un barrio o un edificio con el nombre de una provincia no es la
provincia (``NOMBRE_DE_OTRA_COSA``). Si el texto nombra lugares de dos listas, manda la primera de ``ORDEN``: nunca se
promete un envío a donde no se envía, y el interior va por el Ferguson aunque también se nombre Panamá Oeste.
"""
import re

from odoo.addons.dcasa_envios.motor.vetos import NOMBRE_DE_OTRA_COSA, buscar, clave, palabras  # noqa: F401

AGENCIA, AMBAS, SIN_ENVIO = 'agencia', 'ambas', 'sin_envio'
ORDEN = (SIN_ENVIO, AGENCIA, AMBAS)
# De fábrica (lo que dijo el dueño, 2026-12-17). Se cambian en Ajustes de Juan o por MCP.
LUGARES_DE_FABRICA = {
    AGENCIA: ('Bocas del Toro', 'Chiriquí', 'Coclé', 'Colón', 'Herrera', 'Los Santos', 'Veraguas', 'Isla Colón',
              'Changuinola', 'Almirante', 'David', 'Boquete', 'Penonomé', 'Aguadulce', 'Chitré', 'Las Tablas',
              'Santiago', 'Chepo'),
    AMBAS: ('Panamá Oeste', 'La Chorrera', 'Chorrera', 'Arraiján', 'Capira', 'Chame', 'San Carlos', 'Vista Alegre',
            'Vacamonte'),
    SIN_ENVIO: ('Darién', 'Metetí', 'Yaviza', 'La Palma'),
}
MAX_LISTA = 2000            # letras de cada lista en Ajustes
MAX_ENTRADA = 60            # letras de cada lugar de una lista
RE_SEPARADOR = re.compile(r'[,;\n]+')


def leer_lista(texto):
    """Los lugares de una lista de Ajustes (separados por comas, punto y coma o renglones), sin vacíos ni repetidos
    (sin importar mayúsculas ni tildes), con los espacios ordenados y en el orden en que se escribieron."""
    vistos, salida = set(), []
    for parte in RE_SEPARADOR.split(str(texto or '')):
        nombre = ' '.join(parte.split())
        clave = ' '.join(palabras(nombre))
        if clave and clave not in vistos:
            vistos.add(clave)
            salida.append(nombre)
    return salida


def escribir_lista(lugares):
    """Una lista para guardarla en Ajustes: los lugares separados por coma y espacio."""
    return ', '.join(lugares)


def region(texto, listas):
    """``(region, lugar)``: la región del texto según ``listas`` (``{region: [lugares]}``) y el lugar de la lista que
    la nombró, o ``(None, None)``. Si nombra lugares de dos listas, manda la primera de ``ORDEN``."""
    for cual in ORDEN:
        lugar = buscar(texto, listas.get(cual) or ())
        if lugar:
            return cual, lugar
    return None, None


def repetidos(listas):
    """Los lugares que están en la lista de la agencia y en la de «lo que prefiera» (como se escribieron en la primera),
    para no dejarlos guardar. La de «no enviamos» no cuenta: un veto manda sobre las otras dos, y Gerencia lo pone y lo
    quita en Envíos sin tener que tocar estas listas."""
    dueno, salida = {}, []
    for cual in (AGENCIA, AMBAS):
        for lugar in listas.get(cual) or ():
            llave = clave(lugar)
            if llave in dueno and dueno[llave] != cual and lugar not in salida:
                salida.append(lugar)
            dueno.setdefault(llave, cual)
    return salida
