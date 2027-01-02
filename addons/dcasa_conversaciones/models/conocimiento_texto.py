"""Búsqueda por palabras en la base de conocimiento y agrupación de preguntas parecidas: funciones PURAS.

Sin vectores ni extensiones de la base: se normaliza el texto (minúsculas, sin acentos, sin plural), se quitan las
palabras vacías («cuál», «tienen», «de», «la»…) y se cuentan coincidencias. Así «¿Cuál es el horario?» encuentra
la entrada «Horario y WhatsApp» y «¿Tienen garantía en los colchones?» se agrupa con «garantía de colchones».
"""
import hashlib
import math
import re

from .publico import normalizar, raiz

# Palabras que no distinguen una pregunta de otra (ya sin acentos, como las deja ``normalizar``).
PALABRAS_VACIAS = frozenset("""
a al algo ahi alla aqui asi aun cada como con contra cual cuales cuando cuanto cuantos cuantas de del desde
dos el ella ellos en entre era eres es esa ese eso esta estan estar este esto estos fue ha han hasta hay la las le
les lo los mas me mi mis mucho muy ni no nos nosotros o otra otro para pero poco por porque pues que quien quienes
se segun ser si sin sobre son su sus tambien tan te tengo tiene tienen tienes todo todos tu tus un una uno unas
unos usted ustedes va vamos van vas voy y ya yo
hola buenas buenos dias tardes noches favor gracias quiero quisiera saber puedo puede pueden podria podrian necesito
informacion pregunta duda ayuda
""".split())

PESO_TITULO = 6
PESO_ETIQUETA = 6
PESO_CONTENIDO = 2
UMBRAL_PARECIDAS = 0.7
# Una etiqueta entera escrita en el mensaje manda sobre el conteo de palabras (2027-01-02): «le pago cuando lo
# retire» trae la nota etiquetada «pago cuando retire» aunque el resto del mensaje no se parezca a la nota.
PESO_ETIQUETA_ENTERA = 1000
MIN_PALABRAS_DE_ETIQUETA = 2
MIN_ETIQUETA = 5
MAX_PALABRAS_EN_MEDIO = 3
MIN_PARA_EMPEZAR_IGUAL = 4


def _palabras(texto):
    return re.findall(r'[a-z0-9ñ]+', normalizar(texto))


def _es_la_palabra(de_la_etiqueta, del_mensaje):
    """Igual, o como su comienzo si mide cuatro letras o más («pagar» en «pagarle», «muestra» en «muestras»)."""
    return del_mensaje == de_la_etiqueta or (
        len(de_la_etiqueta) >= MIN_PARA_EMPEZAR_IGUAL and del_mensaje.startswith(de_la_etiqueta))


def _en_orden(buscadas, palabras, desde=0):
    """¿Están las ``buscadas`` en ``palabras``, en ese orden y con pocas palabras (``MAX_PALABRAS_EN_MEDIO``) entre
    una y otra?"""
    if not buscadas:
        return True
    primera = desde == 0
    hasta = len(palabras) if primera else min(len(palabras), desde + MAX_PALABRAS_EN_MEDIO + 1)
    return any(_es_la_palabra(buscadas[0], palabras[i]) and _en_orden(buscadas[1:], palabras, i + 1)
               for i in range(0 if primera else desde, hasta))


def etiqueta_en(texto, etiquetas):
    """El largo de la etiqueta más larga que está escrita en el texto; 0 si ninguna.

    Solo cuentan las etiquetas de dos palabras o más, con sus palabras en orden y hasta tres palabras en medio
    («pago cuando retire» está en «le pago cuando yo lo retire»). Las de una sola palabra («precio», «gracias»)
    no: traerían una nota en casi todos los mensajes. Sin acentos ni mayúsculas, y una palabra de cuatro letras o
    más vale también como comienzo («pagar al motorizado» está en «¿puedo pagarle al motorizado?»). El Worker usa
    la misma regla (``juan/src/dcasa/nota-de-la-tienda.ts``).
    """
    palabras = _palabras(texto)
    mejor = 0
    for etiqueta in str(etiquetas or '').split(','):
        buscadas = _palabras(etiqueta)
        largo = len(' '.join(buscadas))
        if len(buscadas) < MIN_PALABRAS_DE_ETIQUETA or largo < MIN_ETIQUETA or largo <= mejor:
            continue
        if _en_orden(buscadas, palabras):
            mejor = largo
    return mejor


def tokens(texto):
    """Palabras significativas del texto: normalizadas, en singular y sin palabras vacías, sin repetir."""
    vistas, resultado = set(), []
    for palabra in re.findall(r'[a-z0-9]+', normalizar(texto)):
        if palabra in PALABRAS_VACIAS or (len(palabra) < 3 and not palabra.isdigit()):
            continue
        singular = raiz(palabra)
        if singular not in vistas:
            vistas.add(singular)
            resultado.append(singular)
    return resultado


def puntuar(consulta, titulo, etiquetas, contenido):
    """0 si no responde la pregunta; mayor es mejor.

    Cada palabra de la consulta suma si aparece en el título, las etiquetas o el contenido (más en el título y
    las etiquetas). Hace falta que coincida al menos la mitad de las palabras de la consulta.
    """
    buscadas = tokens(consulta)
    if not buscadas:
        return 0
    n_titulo, n_etiquetas, n_contenido = normalizar(titulo), normalizar(etiquetas), normalizar(contenido)
    puntos, coincidencias = 0, 0
    for palabra in buscadas:
        aporte = 0
        if palabra in n_titulo:
            aporte += PESO_TITULO
        if palabra in n_etiquetas:
            aporte += PESO_ETIQUETA
        if palabra in n_contenido:
            aporte += PESO_CONTENIDO
        if aporte:
            coincidencias += 1
            puntos += aporte
    return puntos if coincidencias * 2 >= len(buscadas) else 0


def _comparten(a, b):
    """Dos palabras ya normalizadas son «la misma» si son iguales o empiezan igual (instalan ≈ instalación)."""
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])


def mejor_respuesta(pregunta, candidatos, largo_minimo=25):
    """De los mensajes de una vendedora (``[(id, texto)]``), el que parece contestar la pregunta, o ``None``.

    Es el que comparte más palabras significativas con la pregunta (al menos un tercio de ellas) y no es un saludo
    suelto: tiene ``largo_minimo`` letras. Gana el primero si empatan.
    """
    buscadas = tokens(pregunta)
    if not buscadas:
        return None
    mejor, puntos_mejor = None, 0
    for identificador, texto in candidatos:
        if len(' '.join((texto or '').split())) < largo_minimo:
            continue
        palabras = tokens(texto)
        puntos = sum(1 for b in buscadas if any(_comparten(b, p) for p in palabras))
        if puntos > puntos_mejor and puntos * 3 >= len(buscadas):
            mejor, puntos_mejor = identificador, puntos
    return mejor


_CORREO = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_NUMERO_LARGO = re.compile(r'(?<!\d)\+?\d(?:[\s().-]?\d){6,}(?!\d)')


def limpiar_respuesta(texto, largo=800):
    """Lo que una vendedora le escribió a un cliente, listo para volverse una entrada de conocimiento: sin correos ni
    números largos (celulares, cédulas, cuentas), con los espacios arreglados y recortado en una oración si es largo."""
    limpio = _CORREO.sub('[correo]', texto or '')
    limpio = _NUMERO_LARGO.sub('[número]', limpio)
    limpio = re.sub(r'[ \t]+', ' ', limpio)
    limpio = re.sub(r'\n{3,}', '\n\n', limpio).strip()
    if len(limpio) > largo:
        corte = limpio[:largo]
        fin = max(corte.rfind('. '), corte.rfind('.\n'), corte.rfind('? '), corte.rfind('! '))
        limpio = (corte[:fin + 1] if fin > largo // 2 else corte).rstrip()
    return limpio


def tiene_cifras(texto):
    """¿Menciona dinero o números (precios, plazos, porcentajes)? Quien revisa debe confirmarlos."""
    return bool(re.search(r'[$]|\d', texto or ''))


# Lo que Gerencia revisa antes de que el asistente lo diga (además de los dígitos y el «$»): números en palabras y los
# temas donde no se inventan políticas (garantía, devoluciones, entregas, crédito, apartados, descuentos). Ya sin
# acentos, como los deja ``normalizar``. «un», «una» y «uno» no cuentan: son artículos casi siempre.
PALABRAS_A_REVISAR = frozenset("""
dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho
diecinueve veinte veinti veintiuno veintidos veintitres veinticuatro veinticinco treinta cuarenta cincuenta sesenta
setenta ochenta noventa cien ciento cientos doscientos trescientos cuatrocientos quinientos seiscientos setecientos
ochocientos novecientos mil millon millones medio media mitad doble triple docena porciento porcentaje
dolar dolares balboa balboas precio precios cuesta cuestan costo costos vale valen gratis gratuito gratuita
descuento descuentos rebaja rebajas oferta ofertas promocion promociones cupon contado cuota cuotas inicial abono
abonos interes intereses financiamiento financiar credito creditos apartado apartar apartados separar reembolso
reembolsos devolucion devoluciones devolver garantia garantias flete fletes envio envios entrega entregas delivery
plazo plazos dia dias semana semanas mes meses ano anos hora horas horario horarios manana lunes martes miercoles
jueves viernes sabado sabados domingo domingos feriado feriados abrimos cerramos abierto abiertos cerrado cerrados
pago pagos pagar pagas paga pagan pague paguen
""".split())
# Raíces: con ellas cuentan también los verbos conjugados («te lo enviamos», «lo financiamos», «te lo garantizamos»;
# revisión adversarial 2026-11-09). Mandar de más a revisión es lo seguro.
RAICES_A_REVISAR = ('garanti', 'entreg', 'envi', 'financ', 'devol', 'devuelv', 'reembols', 'cambi', 'cobr', 'credit',
                    'cuot', 'apart', 'separ', 'descuent', 'rebaj', 'flet', 'domicili', 'llev', 'gratu', 'promoc',
                    'ofert', 'abon', 'interes', 'plaz', 'preci', 'cost')


def necesita_revision(texto):
    """¿Lo revisa Gerencia antes de que el asistente lo diga? Si menciona dinero o números (también en palabras o con
    signos anchos: «＄», «quince», «por ciento») o un tema de política (garantía, devoluciones, entregas, crédito…)."""
    limpio = normalizar(texto)
    if tiene_cifras(limpio) or 'por ciento' in limpio:
        return True
    palabras = set(re.findall(r'[a-z]+', limpio))
    return bool(palabras & PALABRAS_A_REVISAR) or any(p.startswith(RAICES_A_REVISAR) for p in palabras)


def clave(texto):
    """Forma canónica de una pregunta: sus palabras significativas, ordenadas."""
    return ' '.join(sorted(tokens(texto)))


def similitud(a, b):
    """0 a 1: qué tanto se parecen dos preguntas (palabras significativas en común sobre las totales)."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta and not tb:
        return 1.0 if normalizar(a).strip() == normalizar(b).strip() else 0.0
    return len(ta & tb) / len(ta | tb)


def son_parecidas(a, b):
    return similitud(a, b) >= UMBRAL_PARECIDAS


# ---------------------------------------------------------------------------
# Búsqueda por significado (opcional): los vectores los calcula el Worker; aquí solo se comparan.
# ---------------------------------------------------------------------------

DIMENSIONES_VECTOR = 1024
UMBRAL_SIGNIFICADO = 0.6   # coseno mínimo para decir «habla de lo mismo» (hay que calibrarlo con preguntas reales)


def huella(texto):
    """Identifica el texto con el que se calculó un vector: si el texto cambia, el vector ya no vale."""
    return hashlib.sha1((texto or '').encode()).hexdigest()


def vector_valido(vector):
    return (isinstance(vector, list) and len(vector) == DIMENSIONES_VECTOR
            and all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in vector))


def coseno(a, b):
    """-1 a 1: qué tanto apuntan al mismo lado dos vectores (0 si alguno es nulo o no miden lo mismo)."""
    if len(a) != len(b):
        return 0.0
    producto = sum(x * y for x, y in zip(a, b, strict=True))
    norma = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return producto / norma if norma else 0.0
