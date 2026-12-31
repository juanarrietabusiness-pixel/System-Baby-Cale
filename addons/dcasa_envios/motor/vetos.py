"""A dónde NO se envía: cómo se reconoce un lugar vetado (pedido del dueño, 2026-12-30). Sin Odoo: se prueba solo.

Un **veto** es un diccionario ``{'id', 'nombre', 'alias', 'nivel', 'alcance', 'corr', 'dist', 'prov', 'lugar_id'}``:

* ``nivel``: ``provincia``, ``distrito``, ``corregimiento`` o ``lugar`` (una barriada, una isla).
* ``alcance``: ``todo`` («no enviamos de ninguna forma») o ``domicilio`` («a domicilio no, por la agencia sí»).
* ``corr``, ``dist`` y ``prov`` dicen dónde queda: con eso «La Palma» de Darién no veta otra La Palma.

Se reconoce de dos maneras:

* :func:`de_un_lugar`: con la zona que ya se sabe (un lugar de la tabla o el punto del mapa). Compara nombre con nombre.
* :func:`de_un_texto`: con lo que escribió la clienta. Palabras enteras y seguidas, sin tildes ni mayúsculas; «Calle
  Colón», «Plaza Herrera» o «Barrio Colón» no son la provincia (``NOMBRE_DE_OTRA_COSA``), un nombre más largo que lo
  contiene es otro lugar («Isla Colón» no es «Colón») y, si el texto nombra otro distrito u otra provincia, el veto de
  un lugar que queda en otra parte no vale. «Chepo, vía a Darién» es Chepo; «vía a Darién», sola, sí es Darién. Un
  nombre que se repite en el país (hay otro igual que sí se atiende) no veta solo por el texto: se pregunta cuál es;
  con ``estricto`` (ya no hay a quién preguntar) sí.
"""
import re

from .buscador import sin_tildes

PROVINCIA, DISTRITO, CORREGIMIENTO, LUGAR = 'provincia', 'distrito', 'corregimiento', 'lugar'
TODO, DOMICILIO = 'todo', 'domicilio'
PROVINCIAS = ('Bocas del Toro', 'Chiriquí', 'Coclé', 'Colón', 'Darién', 'Herrera', 'Los Santos', 'Panamá',
              'Panamá Oeste', 'Veraguas')
# Nombres que contienen el de una provincia y son otro lugar, aunque la tabla no los tenga.
NOMBRES_MAS_LARGOS = ('Isla Colón', 'Panamá Oeste')
# «…, Panamá» es el país: en un texto no dice ni la provincia ni el distrito.
EL_PAIS = ('panama',)
MAX_PALABRAS = 6
# Delante del nombre, lo vuelven el nombre de otra cosa: «Calle Colón», «Plaza Herrera», «Barrio Colón».
NOMBRE_DE_OTRA_COSA = frozenset((
    'calle', 'avenida', 'av', 'ave', 'avda', 'via', 'barrio', 'barriada', 'bda', 'urbanizacion', 'urb',
    'residencial', 'res', 'ph', 'edificio', 'edif', 'torre', 'torres', 'plaza', 'paseo', 'boulevard', 'bulevar',
    'callejon', 'condominio', 'colegio', 'escuela', 'instituto', 'hospital', 'clinica', 'policlinica', 'parque',
    'hotel', 'super', 'supermercado', 'mall', 'centro', 'comercial', 'restaurante', 'farmacia', 'iglesia',
    'parroquia', 'estadio', 'terminal', 'banco', 'cooperativa',
))
# «Tortí, Chepo, vía a Darién»: dice por dónde queda, no a dónde va.
VIAS, HACIA = frozenset(('via', 'carretera', 'autopista')), frozenset(('a', 'al', 'hacia'))
RE_NO_ALFANUMERICO = re.compile(r'[^a-z0-9]+')


def palabras(texto):
    """Las palabras de ``texto`` en minúsculas y sin tildes («Chiriquí» → «chiriqui»); la «ñ» queda «n»."""
    return [p for p in RE_NO_ALFANUMERICO.split(sin_tildes(texto)) if p]


def clave(lugar):
    """Para comparar dos nombres de lugar: «Colón» = «colon» = « COLÓN »."""
    return ' '.join(palabras(lugar))


def tramos(dichas, nombre, de_otra_cosa=True):
    """Dónde está ``nombre`` (palabras enteras y seguidas) en la lista ``dichas``: ``[(inicio, fin)]``. Nunca justo
    después de una palabra de ``NOMBRE_DE_OTRA_COSA`` (con ``de_otra_cosa=False``, también ahí)."""
    buscadas = palabras(nombre)
    largo = len(buscadas)
    if not largo:
        return []
    return [(i, i + largo) for i in range(len(dichas) - largo + 1)
            if dichas[i:i + largo] == buscadas
            and not (de_otra_cosa and i and dichas[i - 1] in NOMBRE_DE_OTRA_COSA)]


def buscar(texto, lugares):
    """El lugar de ``lugares`` que nombra ``texto``, o ``None``. Si nombra varios, el que aparece primero en el texto;
    si dos empiezan en la misma palabra, el más largo («Isla Colón» antes que «Colón»)."""
    dichas = palabras(texto)
    mejor = None
    for lugar in lugares:
        encontrados = tramos(dichas, lugar)
        if encontrados:
            inicio, fin = encontrados[0]
            if mejor is None or (inicio, inicio - fin) < mejor[0]:
                mejor = ((inicio, inicio - fin), lugar)
    return mejor[1] if mejor else None


class Conocidos:
    """Los nombres de la tabla de lugares y dónde queda cada uno: sirve para saber si un nombre se repite en el país,
    si es parte de otro más largo y si el texto nombra otro distrito."""

    def __init__(self, lugares=()):
        self.donde = {}         # nombre → {(nombre, corr, dist, prov)} (de barrios, corregimientos y distritos)
        self.distritos = {}     # distrito → {provincias}
        self.corregimientos = {}   # corregimiento → {(dist, prov)}
        self.provincias = {clave(p) for p in PROVINCIAS}
        for lugar in lugares:
            nombre, corr, dist, prov = (clave(lugar.get(c)) for c in ('nombre', 'corr', 'dist', 'prov'))
            if lugar.get('tipo') == 'corregimiento':
                corr = corr or nombre
            if nombre:
                self.donde.setdefault(nombre, set()).add((nombre, corr, dist, prov))
            if corr:
                self.donde.setdefault(corr, set()).add((corr, corr, dist, prov))
                self.corregimientos.setdefault(corr, set()).add((dist, prov))
            if dist:
                self.distritos.setdefault(dist, set()).add(prov)
            if prov:
                self.provincias.add(prov)
        self._largos = {clave(n) for n in NOMBRES_MAS_LARGOS}

    def zonas(self, dichas):
        """Los distritos y provincias que nombra el texto (sin «Panamá», que es el país): ``[(inicio, fin, nombre)]``.
        El más largo manda: «Panamá Oeste» no es «Panamá»."""
        salida, i = [], 0
        while i < len(dichas):
            for largo in range(min(MAX_PALABRAS, len(dichas) - i), 0, -1):
                nombre = ' '.join(dichas[i:i + largo])
                if nombre in EL_PAIS or not (nombre in self.distritos or nombre in self.provincias):
                    continue
                if i and dichas[i - 1] in NOMBRE_DE_OTRA_COSA:
                    continue
                salida.append((i, i + largo, nombre))
                i += largo - 1
                break
            i += 1
        return salida

    def mas_largo(self, dichas, inicio, fin):
        """El nombre conocido más largo del texto que contiene el tramo ``inicio:fin``, o ``''``."""
        for largo in range(MAX_PALABRAS, fin - inicio, -1):
            for i in range(max(0, fin - largo), min(inicio, len(dichas) - largo) + 1):
                nombre = ' '.join(dichas[i:i + largo])
                if nombre in self.donde or nombre in self.distritos or nombre in self._largos:
                    return nombre
        return ''


def _cabe(uno, otro):
    """¿Pueden ser la misma zona? (si de una no se sabe, sí)."""
    return not uno or not otro or uno == otro


def _alcanza(veto, nombre, corr, dist, prov, alias=()):
    """¿El veto alcanza a un lugar con esa zona? Todo ya en su :func:`clave`."""
    v = {c: clave(veto.get(c)) for c in ('nombre', 'corr', 'dist', 'prov')}
    if veto['nivel'] == PROVINCIA:
        return prov == v['nombre']
    if veto['nivel'] == DISTRITO:
        return dist == v['nombre'] and _cabe(prov, v['prov'])
    if not _cabe(prov, v['prov']) or not _cabe(dist, v['dist']):
        return False
    if veto['nivel'] == CORREGIMIENTO:
        return corr == v['nombre']
    suyos = {v['nombre'], *(clave(a) for a in veto.get('alias') or ())} - {''}
    if suyos & {nombre, *alias} and _cabe(corr, v['corr']):
        return True
    # Un lugar puesto solo con su nombre (la lista de texto de Ajustes: «Yaviza») también es el corregimiento o el
    # distrito que se llama así.
    return not veto.get('lugar_id') and not v['dist'] and bool(suyos & {corr, dist})


def de_un_lugar(donde, vetos):
    """Los vetos que alcanzan a un lugar con su zona conocida (``nombre``, ``corr``, ``dist``, ``prov`` y, si se saben,
    ``tipo``, ``alias`` y ``lugar_id``), con los de «ninguna forma» primero."""
    nombre, corr, dist, prov = (clave(donde.get(c)) for c in ('nombre', 'corr', 'dist', 'prov'))
    if donde.get('tipo') == CORREGIMIENTO:
        corr = corr or nombre
    alias = {clave(a) for a in donde.get('alias') or ()} - {''}
    return ordenar([v for v in vetos if (
        (v['nivel'] == LUGAR and v.get('lugar_id') and v['lugar_id'] == donde.get('lugar_id'))
        or _alcanza(v, nombre, corr, dist, prov, alias))])


def ordenar(vetos):
    """Los de «ninguna forma» primero y, entre iguales, el más grande (la provincia antes que el barrio)."""
    niveles = (PROVINCIA, DISTRITO, CORREGIMIENTO, LUGAR)
    return sorted(vetos, key=lambda v: (v['alcance'] != TODO, niveles.index(v['nivel'])))


def _solo_es_la_via(veto, dichas, inicio, conocidos):
    """¿El nombre en ``inicio`` es solo hacia dónde va la vía, y el texto nombra otro lugar que el veto no alcanza?"""
    if inicio < 2 or dichas[inicio - 1] not in HACIA or dichas[inicio - 2] not in VIAS:
        return False
    i, otro = 0, False
    while i < len(dichas):
        for largo in range(min(MAX_PALABRAS, len(dichas) - i), 0, -1):
            zonas = conocidos.donde.get(' '.join(dichas[i:i + largo]))
            if zonas and not i <= inicio < i + largo and ' '.join(dichas[i:i + largo]) not in EL_PAIS:
                if any(_alcanza(veto, *zona) for zona in zonas):
                    return False
                otro = True
                i += largo - 1
                break
        i += 1
    return otro


def _texto_nombra(veto, dichas, conocidos, estricto, dist, prov):
    for nombre in (veto['nombre'], *(veto.get('alias') or ())):
        llave = clave(nombre)
        if llave in EL_PAIS:
            continue
        for inicio, fin in tramos(dichas, nombre):
            if _solo_es_la_via(veto, dichas, inicio, conocidos):
                continue
            largo = conocidos.mas_largo(dichas, inicio, fin)
            if largo:           # «Isla Colón» no es «Colón»; «Chepo Centro», si queda en Chepo, sí
                if any(_alcanza(veto, *zona) for zona in conocidos.donde.get(largo) or ()):
                    return True
                continue
            suyos = conocidos.donde.get(llave) or set()
            nombradas = {z for i, f, z in conocidos.zonas(dichas) if f <= inicio or i >= fin} | {dist, prov} - {''}
            otros = [z for z in suyos if not _alcanza(veto, *z)]
            if nombradas:
                if any(z[2] in nombradas or z[3] in nombradas for z in otros) \
                        and not any(_alcanza(veto, *z) and {z[2], z[3]} & nombradas for z in suyos):
                    continue            # «La Palma, Las Tablas»: hay una ahí, y no es la vetada
                suya = {clave(veto.get('dist')), clave(veto.get('prov')), llave} - {''}
                if veto['nivel'] != PROVINCIA and len(suya) > 1 and not suya & nombradas:
                    if not any(n in conocidos.distritos and conocidos.distritos[n] & suya for n in nombradas):
                        continue        # nombra otro distrito u otra provincia
                return True
            if otros and veto['nivel'] != PROVINCIA and not estricto:
                continue                # hay otro que se llama igual y ahí sí se envía: que diga cuál
            return True
    return False


def de_un_texto(texto, vetos, conocidos=None, estricto=False, dist='', prov=''):
    """Los vetos que nombra un texto. ``conocidos``: los nombres de la tabla (:class:`Conocidos`). ``estricto``: un
    nombre repetido en el país también veta (el destino de la agencia, una dirección ya escrita). ``dist`` y ``prov``:
    si se saben aparte del texto."""
    dichas = palabras(texto)
    if not dichas or not vetos:
        return []
    conocidos = conocidos or Conocidos()
    return ordenar([v for v in vetos if _texto_nombra(v, dichas, conocidos, estricto, clave(dist), clave(prov))])
