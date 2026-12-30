"""Cédula, pasaporte o RUC: la revisión de lo que escribe la clienta en su compra (de D'CASA, 2026-12-22; aquí desde el
2026-12-30).

Funciones PURAS. La regla de oro: **es preferible aceptar una identificación real y rara que perder una venta**. Solo se
rechaza lo que con seguridad no puede ser una; lo poco común pasa con un aviso para el equipo.

Las formas (las fuentes las reunió D'CASA):

* **Cédula** (Decreto 53 de 1958, art. 9, citado por la DGI ante la OCDE): provincia 1 a 13, tomo y asiento
  («8-926-1601»); ``PE`` panameño nacido en el exterior («PE-5-687»); ``N`` naturalizado («N-19-473»); ``E`` extranjero
  con domicilio, provincia y número de la solicitud («E-8-74258»). Las del registro de antes de su vigencia (``AV``) y
  las de población indígena (``PI``) llevan las letras después de la provincia («1PI-12-345», «8-AV-12-345»). El largo
  varía.
* **RUC**: el de una persona es su cédula; el de una empresa, «155986022-2-2019» o «26631254-3-2020» (folio real, desde
  octubre de 2014), «2588017-1-831938» (documento Redi) o «4789-321-1515» (rollo, imagen y ficha; tomo, folio y
  asiento); ``NT`` es el número tributario que da la DGI («3-NT-3-33», también escrito «3NT-3-33»). Su DV va aparte.
* **Pasaporte**: letras y números sin guiones, de cualquier país.

Los guiones importan: «8-123-456» y «8-12-3456» son personas distintas. Sin guiones NUNCA se adivina dónde van: se
piden.
"""
import re
import unicodedata

TIPOS = [('cedula', 'Cédula'), ('pasaporte', 'Pasaporte'), ('ruc', 'RUC')]
NOMBRES = dict(TIPOS)
MAX_IDENTIFICACION = 40   # lo que se acepta escrito, con espacios de más y el DV

_SEPARADORES = re.compile(r'[\s\-‐‑‒–—―−_./,\\]+')
_DV = re.compile(r'(?<=\d)-?D-?V-?(\d{1,2})$')
_PROVINCIA = r'(?:1[0-3]|[1-9])'
_CEDULAS = (
    re.compile(rf'^{_PROVINCIA}-\d{{1,4}}-\d{{1,6}}$'),
    re.compile(rf'^{_PROVINCIA}(?:AV|PI)-\d{{1,4}}-\d{{1,6}}$'),
    re.compile(r'^(?:E|N|PE)-\d{1,4}-\d{1,6}$'),
    # La ficha técnica de la factura electrónica (DGI, abril de 2025) escribe también «PE-4-000-000».
    re.compile(r'^(?:E|N|PE)-\d{1,2}-\d{1,4}-\d{1,6}$'),
)
_NT = re.compile(rf'^{_PROVINCIA}-NT-\d{{1,4}}-\d{{1,6}}$')
_EMPRESA = re.compile(r'^\d{3,10}-\d{1,4}-\d{1,6}$')
# El RUC viejo de una finca («000001-8001»): dos partes; la primera, más larga que la de un teléfono.
_FINCA = re.compile(r'^\d{5,8}-\d{4,5}$')
# Lo que el sistema ya aceptaba antes de esta revisión («Cédula o RUC» con dos guiones): sigue valiendo, con aviso.
_DE_ANTES = re.compile(r'^[0-9A-Z]{1,10}-\d{1,9}-\d{1,6}$')
_PASAPORTE = re.compile(r'^(?=.*\d)[A-Z0-9]{5,20}$')
_PEGADA = re.compile(r'^(?:\d{1,2})?(?:PE|E|N|AV|PI|NT)?\d+$')


def normal(texto, con_dv=True):
    """``(identificación, dv)``: mayúsculas, los separadores en guiones y sin ceros delante de la provincia. ``8 AV 1
    2`` y ``8av-1-2`` quedan «8AV-1-2»; ``3nt-3-33``, «3-NT-3-33» (como lo escribe la DGI)."""
    texto = unicodedata.normalize('NFKC', texto if isinstance(texto, str) else '')
    texto = ''.join(c for c in texto if unicodedata.category(c) not in ('Cf', 'Cc')).upper()[:MAX_IDENTIFICACION]
    valor = _SEPARADORES.sub('-', texto).strip('-')
    dv = ''
    encontrado = _DV.search(valor) if con_dv else None
    if encontrado:
        dv, valor = encontrado.group(1), valor[:encontrado.start()].strip('-')
    valor = re.sub(rf'^0({_PROVINCIA})-', r'\1-', valor)
    valor = re.sub(rf'^({_PROVINCIA})-?(AV|PI)-', r'\1\2-', valor)
    valor = re.sub(rf'^({_PROVINCIA})-?NT-', r'\1-NT-', valor)
    return valor, dv


def variantes(valor):
    """Las formas en que la misma identificación pudo quedar guardada antes («8-AV-1-2», «8AV-1-2»)."""
    formas = {valor, re.sub(r'^(\d{1,2})-?(AV|PI|NT)-', r'\1\2-', valor),
              re.sub(r'^(\d{1,2})-?(AV|PI|NT)-', r'\1-\2-', valor)}
    return sorted(f for f in formas if f)


def _bien(tipo, valor, dv='', aviso=None):
    return {'ok': True, 'tipo': tipo, 'valor': valor, 'dv': dv, 'codigo': None, 'aviso': aviso}


def _mal(codigo, valor='', tipo=None):
    return {'ok': False, 'tipo': tipo, 'valor': valor, 'dv': '', 'codigo': codigo, 'aviso': None}


def revisar(texto, tipo=None):
    """``{ok, tipo, valor, dv, codigo, aviso}``.

    ``tipo``: ``cedula``, ``pasaporte``, ``ruc`` o vacío (se deduce). ``valor``: como se guarda. ``codigo`` si no sirve:
    ``vacio``, ``sin_guiones`` (no se adivina dónde van), ``parece_pasaporte`` o ``invalida``. ``aviso`` si sirve pero
    es poco común: ``rara`` (que una persona la mire)."""
    if tipo not in NOMBRES:
        tipo = None
    valor, dv = normal(texto)
    if not valor:
        return _mal('vacio', tipo=tipo)
    junto = valor.replace('-', '')
    if not any(c in '123456789' for c in junto):   # «0-00-000», «N/A», «no tengo»
        return _mal('invalida', valor, tipo)
    if any(forma.match(valor) for forma in _CEDULAS):
        # Con guiones y forma de cédula es una cédula, aunque se haya escogido «Pasaporte». El RUC de una persona es su
        # cédula: si dijo RUC, se respeta.
        return _bien('ruc' if tipo == 'ruc' or dv else 'cedula', valor, dv)
    if tipo == 'pasaporte':
        junto = normal(texto, con_dv=False)[0].replace('-', '')
        sirve = _PASAPORTE.match(junto) and len(set(junto)) > 1   # «11111» no es un pasaporte
        return _bien('pasaporte', junto) if sirve else _mal('invalida', valor, tipo)
    if _NT.match(valor) or _EMPRESA.match(valor):
        return _bien('ruc', valor, dv, aviso='rara' if tipo == 'cedula' else None)
    if _DE_ANTES.match(valor):
        return _bien(tipo or 'ruc', valor, dv, aviso='rara')
    if tipo == 'ruc' and _FINCA.match(valor):
        return _bien('ruc', valor, dv, aviso='rara')
    if _PEGADA.match(junto):
        return _mal('sin_guiones', valor, tipo)
    if '-' not in valor and _PASAPORTE.match(valor) and sum(c.isdigit() for c in valor) >= 4:
        return _bien('pasaporte', valor) if not tipo else _mal('parece_pasaporte', valor, tipo)
    return _mal('invalida', valor, tipo)


def solo_cambian_los_guiones(uno, otro):
    """¿Es la misma identificación escrita con otros separadores («8123456» y «8-123-456»)?"""
    def junto(texto):
        return normal(texto)[0].replace('-', '')
    return bool(junto(uno)) and junto(uno) == junto(otro)


def etiqueta(texto, tipo=None):
    """«Cédula», «Pasaporte» o «RUC» de lo que está guardado."""
    return NOMBRES.get(tipo) or NOMBRES.get(revisar(texto)['tipo']) or NOMBRES['cedula']


def enmascarada(texto):
    """«8-•••-456»: el principio y el final, lo de en medio tapado. Nunca más de la mitad de los caracteres."""
    valor = normal(texto)[0]
    partes = valor.split('-')
    if len(partes) >= 3:
        fin = partes[-1]
        visible = fin[-3:] if len(fin) >= 3 else fin[-1:]
        # «8-1-123»: con tan poco, el final completo ya diría casi todo.
        if len(valor.replace('-', '')) <= 6:
            visible = fin[-1:]
        return f'{partes[0][:3]}-•••-{visible}'
    return f'{valor[:2]}•••{valor[-2:]}' if len(valor) >= 7 else f'{valor[:1]}•••'


def mensaje(env, codigo, tipo=None):
    """Qué está mal, de usted y en palabras sencillas, para la clienta."""
    if codigo == 'vacio':
        return env._('Escriba el número de su documento.')
    if codigo == 'sin_guiones':
        return env._('Escríbalo con sus guiones, tal como sale en el documento. Por ejemplo: 8-123-456, E-8-123456 o '
                     'PE-12-345.')
    if codigo == 'parece_pasaporte':
        return env._('Eso parece un pasaporte. Si lo es, escoja «Pasaporte».')
    if tipo == 'pasaporte':
        return env._('Escriba el número del pasaporte: solo letras y números, como AB123456.')
    if tipo == 'ruc':
        return env._('Revise el RUC: se escribe con sus guiones, como 1234567-1-123456 o 8-123-456.')
    return env._('Revise el número: se escribe con sus guiones, como 8-123-456. Si es extranjero: E-8-123456.')
