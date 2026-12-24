"""Las reglas de la Zona de Ataque, sin base de datos: en qué orden se atiende y qué se le escribe a cada quien."""
from datetime import datetime, time, timedelta

import pytz

from odoo.addons.dcasa_conversaciones.models.crm_reglas import CALIENTE

ESPERA, COTIZACION, CARRITO, INTERES = 'espera', 'cotizacion', 'carrito', 'interes'
MOTIVOS = [(ESPERA, 'Espera respuesta'), (COTIZACION, 'Cotización sin pagar'), (CARRITO, 'Carrito sin pagar'),
           (INTERES, 'Le interesó y no volvió')]

ABIERTO, VOLVER, GANADO, PERDIDO, CERRADO = 'abierto', 'volver', 'ganado', 'perdido', 'cerrado'
ESTADOS = [(ABIERTO, 'Por atender'), (VOLVER, 'Volver a escribir'), (GANADO, 'Compró'), (PERDIDO, 'No va a comprar'),
           (CERRADO, 'Ya no hacía falta')]
VIVOS = (ABIERTO, VOLVER)

MOTIVOS_DE_PERDIDA = [('no_le_interesa', 'No le interesa'), ('muy_caro', 'Le pareció caro'),
                      ('compro_en_otro_lado', 'Compró en otro lado'), ('no_contesta', 'No contesta'),
                      ('numero_equivocado', 'Número equivocado'), ('otro', 'Otro')]

# Los grupos de la pantalla, en el orden en que se atienden.
HOY_SIN_FALTA, HOY, CON_CALMA, YA_ESCRITAS = 'sin_falta', 'hoy', 'con_calma', 'ya_escritas'
GRUPOS = [(HOY_SIN_FALTA, 'Hoy sin falta'), (HOY, 'Hoy'), (CON_CALMA, 'Cuando puedas'),
          (YA_ESCRITAS, 'Ya le escribiste: espera su respuesta')]

DIAS_MAXIMOS_PARA_VOLVER = 366
HORA_DE_VOLVER = time(8, 0)
ZONA_PANAMA = pytz.timezone('America/Panama')


def grupo(motivo, ahora, *, contesto=False, toca_volver=False, ultimo_contacto=None, dias_entre=2, vence_en=None,
          temperatura=None):
    """En qué grupo va. Quien espera respuesta (o contestó) va primero; a quien ya se le escribió se le da su tiempo
    antes de insistir, salvo que su cotización venza ya."""
    if motivo == ESPERA or contesto or toca_volver:
        return HOY_SIN_FALTA
    vence_ya = vence_en is not None and 0 <= vence_en <= 1
    if ultimo_contacto and ahora - ultimo_contacto < timedelta(days=dias_entre):
        escrito_hoy = local(ultimo_contacto).date() == local(ahora).date()
        return HOY_SIN_FALTA if vence_ya and not escrito_hoy else YA_ESCRITAS
    if vence_ya:
        return HOY_SIN_FALTA
    if motivo == COTIZACION or temperatura == CALIENTE:
        return HOY
    return CON_CALMA


def orden(clave_grupo, contesto, motivo, monto, desde):
    """La llave para ordenar: el grupo, quién contestó, el motivo, lo que vale la venta y quién lleva más esperando."""
    grupos = [clave for clave, _nombre in GRUPOS]
    motivos = [clave for clave, _nombre in MOTIVOS]
    return (grupos.index(clave_grupo), not contesto, motivos.index(motivo), -(monto or 0.0), desde or datetime.min)


def local(momento):
    return pytz.utc.localize(momento).astimezone(ZONA_PANAMA)


def leer_dia(valor, ahora):
    """«AAAA-MM-DD» → las 8:00 a. m. de ese día en Panamá (en UTC, sin zona). ``(momento, error)``."""
    try:
        dia = datetime.strptime(str(valor or '').strip()[:10], '%Y-%m-%d').date()
    except ValueError:
        return None, 'Elige el día en que hay que volver a escribirle.'
    momento = ZONA_PANAMA.localize(datetime.combine(dia, HORA_DE_VOLVER)).astimezone(pytz.utc).replace(tzinfo=None)
    if momento <= ahora:
        return None, 'Ese día ya pasó: elige de mañana en adelante.'
    if momento > ahora + timedelta(days=DIAS_MAXIMOS_PARA_VOLVER):
        return None, 'Elige una fecha dentro del próximo año.'
    return momento, None


def hace_cuanto(momento, ahora):
    """«hace 3 horas», «hace 2 días»."""
    if not momento:
        return ''
    minutos = max(int((ahora - momento).total_seconds() // 60), 0)
    if minutos < 60:
        return 'hace un momento' if minutos < 5 else f'hace {minutos} minutos'
    horas = minutos // 60
    if horas < 24:
        return f'hace {horas} hora{"" if horas == 1 else "s"}'
    dias = horas // 24
    return f'hace {dias} día{"" if dias == 1 else "s"}'


def mensaje(motivo, nombre, vendedora, cotizacion=None):
    """El mensaje que se propone (se revisa y se cambia en el chat antes de enviarlo). Sin precios ni promesas: eso lo
    pone quien escribe. A quien espera respuesta no se le propone nada: hay que leer lo que preguntó."""
    if motivo == ESPERA:
        return ''
    saludo = f'Buenas, {nombre}.' if nombre else 'Buenas.'
    quien = f'Le escribe {vendedora}, de Baby Caleb.' if vendedora else 'Le escribimos de Baby Caleb.'
    cuerpo = {
        COTIZACION: f'Su cotización {cotizacion} sigue lista. ¿Le ayudo a completar su pedido o prefiere cambiarle '
                    'algo?' if cotizacion else 'Su cotización sigue lista. ¿Le ayudo a completar su pedido?',
        CARRITO: 'Vimos que dejó productos en su carrito de la página. ¿Le ayudo a terminar su compra?',
        INTERES: 'Quedamos conversando sobre su pedido. ¿Todavía le interesa? Con gusto le ayudo.',
    }[motivo]
    return f'{saludo} {quien} {cuerpo}'
