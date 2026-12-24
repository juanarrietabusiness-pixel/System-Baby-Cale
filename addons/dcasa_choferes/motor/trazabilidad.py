"""Dónde va un pedido a domicilio, en UNA sola cuenta para todos (así en el origen, 19 dic 2026): la venta,
la franja de quien reparte, el panel «Entregas pendientes» y Mi cuenta dicen lo mismo. Python puro, sin base de datos.

La escalera es **Pagado → Listo en bodega → Con el chofer (nombre) → En camino → Entregado**, y los tropiezos **No
estuvo**, **Se devolvió** y **Reprogramada**. Lo que decidió el dueño:

* **Validar la salida de bodega es «Listo en bodega», no «Entregado».** Gerencia valida la salida al facturar (para que
  «Entregas pendientes» no se alargue): eso solo dice que la mercancía está lista y apartada.
* **«Entregado» lo marca el chofer** en su pantalla (con foto si quiere). Si el chofer no lo hizo, Gerencia o la persona
  de quien reparte lo marcan a mano, y se ve «marcado a mano por X».
* «Con el chofer» es que un chofer ya lo tiene (lo tomó o se lo asignaron); «En camino» es que el chofer tocó «Ya voy en
  camino» en su pantalla.

:func:`paso` recibe solo hechos (si está pagado, cómo está la salida, la entrega del chofer) y devuelve la clave;
:func:`texto_equipo` y :func:`texto_cliente`, las palabras (a la clienta, nada del chofer), y :func:`escalera`, los
cinco
pasos con su estado.
"""

POR_PAGAR = 'por_pagar'
PAGADO = 'pagado'
LISTO = 'listo_bodega'
MANDADO = 'mandado'
CON_CHOFER = 'con_chofer'
EN_CAMINO = 'en_camino'
ENTREGADO = 'entregado'
NO_ESTUVO = 'no_estuvo'
DEVUELTO = 'devuelto'
REPROGRAMADA = 'reprogramada'

PASOS = [
    (POR_PAGAR, 'Por pagar'),
    (PAGADO, 'Pagado'),
    (LISTO, 'Listo en bodega'),
    (MANDADO, 'Mandado al chofer'),
    (CON_CHOFER, 'Con el chofer'),
    (EN_CAMINO, 'En camino'),
    (ENTREGADO, 'Entregado'),
    (NO_ESTUVO, 'No estuvo'),
    (DEVUELTO, 'Se devolvió'),
    (REPROGRAMADA, 'Reprogramada'),
]
NOMBRES = dict(PASOS)

# La escalera que se pinta (cinco peldaños) y en cuál va cada clave.
ESCALERA = (PAGADO, LISTO, CON_CHOFER, EN_CAMINO, ENTREGADO)
# (El peldaño que nombra dónde va: los de antes quedan hechos. «Por pagar» no tiene ninguno hecho todavía.)
PELDANO = {
    POR_PAGAR: 0, PAGADO: 1, LISTO: 2, MANDADO: 2, REPROGRAMADA: 2, CON_CHOFER: 3, EN_CAMINO: 4, ENTREGADO: 5,
    NO_ESTUVO: 5, DEVUELTO: 5,
}
PROBLEMAS = (NO_ESTUVO, DEVUELTO)

# Lo que se le dice a la clienta (Mi cuenta): nunca el nombre ni el teléfono del chofer.
CLIENTE = {
    POR_PAGAR: ('Por pagar', 'Cuando termine de pagar, alistamos su pedido.'),
    PAGADO: ('Pagada', 'Estamos alistando su pedido en la bodega.'),
    LISTO: ('Lista en bodega', 'Su pedido ya está listo en nuestra bodega. Pronto sale hacia su casa.'),
    MANDADO: ('Lista en bodega', 'Su pedido ya está listo en nuestra bodega. Pronto sale hacia su casa.'),
    CON_CHOFER: ('Con el chofer', 'Su pedido ya está con el chofer que te lo lleva.'),
    EN_CAMINO: ('En camino', 'Su pedido ya va hacia su casa. Deje su celular a la mano por si hace falta ubicarle.'),
    ENTREGADO: ('Entregada', 'Su pedido ya llegó a su casa. ¡Que lo disfrute!'),
    NO_ESTUVO: ('No pudimos entregarla', 'No pudimos entregar su pedido esta vez. No se preocupe: escríbanos por '
                                         'WhatsApp y lo resolvemos juntos.'),
    DEVUELTO: ('No pudimos entregarla', 'No pudimos entregar su pedido esta vez. No se preocupe: escríbanos por '
                                        'WhatsApp y lo resolvemos juntos.'),
    REPROGRAMADA: ('Lista en bodega', 'Vamos a llevarle su pedido el día que acordamos con usted.'),
}


def nombre_de_pila(nombre):
    nombre = ' '.join(str(nombre or '').split())
    return nombre.split()[0] if nombre else ''


def paso(*, pagado, salida, entrega=None):
    """La clave del paso en que va el pedido (``None`` si no hay nada que contar: sin salida de bodega).

    * ``pagado``: ¿pagado completo? (un abono no basta);
    * ``salida``: ``'pendiente'`` (Bodega no la ha validado), ``'hecha'`` (validada: lista en bodega) o ``None``;
    * ``entrega``: ``None`` o ``{'estado', 'en_camino', 'reprogramada'}`` (el estado de ``dcasa.chofer.entrega``).
    """
    estado = (entrega or {}).get('estado')
    if estado == 'entregada':
        return ENTREGADO
    if estado == 'devuelta':
        return DEVUELTO
    if estado == 'no_estuvo':
        return NO_ESTUVO
    if estado == 'tomada':
        return EN_CAMINO if entrega.get('en_camino') else CON_CHOFER
    if estado == 'pendiente' and entrega.get('reprogramada'):
        return REPROGRAMADA
    if estado == 'disponible':
        return MANDADO
    if salida is None:
        return None
    if not pagado:
        return POR_PAGAR
    if salida == 'hecha':
        return LISTO
    return PAGADO


def escalera(clave):
    """Los cinco peldaños con su estado (``hecho``, ``actual``, ``pendiente`` o ``problema``)."""
    if clave is None:
        return []
    donde = PELDANO[clave]
    filas = []
    for numero, peldano in enumerate(ESCALERA, start=1):
        if clave in PROBLEMAS and numero == len(ESCALERA):
            estado = 'problema'
        elif numero < donde or (clave == ENTREGADO and numero == donde):
            estado = 'hecho'
        elif numero == donde:
            estado = 'actual'
        else:
            estado = 'pendiente'
        nombre = NOMBRES[peldano]
        if clave in PROBLEMAS and numero == len(ESCALERA):
            nombre = NOMBRES[clave]
        filas.append({'clave': peldano, 'nombre': nombre, 'estado': estado})
    return filas


def texto_equipo(clave, *, chofer='', a_mano_por='', para=''):
    """La frase corta para la gente del panel: «Con el chofer · Alejandro», «Entregado · marcado a mano por Jorge»."""
    if clave is None:
        return ''
    pila = nombre_de_pila(chofer)
    if clave == CON_CHOFER:
        return f'Con el chofer · {pila}' if pila else NOMBRES[CON_CHOFER]
    if clave == EN_CAMINO:
        return f'En camino · {pila}' if pila else NOMBRES[EN_CAMINO]
    if clave == ENTREGADO:
        if a_mano_por:
            return f'Entregado · marcado a mano por {nombre_de_pila(a_mano_por)}'
        return f'Entregado · {pila}' if pila else NOMBRES[ENTREGADO]
    if clave == MANDADO:
        return 'Listo en bodega · mandado, ningún chofer lo ha tomado'
    if clave == PAGADO:
        return 'Pagado · Bodega lo alista'
    if clave == REPROGRAMADA and para:
        return f'Reprogramada · {para}'
    return NOMBRES[clave]


def texto_cliente(clave):
    """``(título, frase)`` para la clienta, sin nada del chofer."""
    return CLIENTE.get(clave, ('', ''))
