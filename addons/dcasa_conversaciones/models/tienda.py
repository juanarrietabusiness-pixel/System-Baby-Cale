"""Datos verificados de la tienda (dirección, horario, WhatsApp, cómo llegar), sacados de donde ya viven.

Una sola fuente para la herramienta ``horario_y_tienda`` y para las entradas automáticas de conocimiento con
fuente «tienda»: la dirección (calle, ciudad y provincia) y la ubicación en el mapa salen de la empresa
(*Ajustes › Empresas*: su dirección y la latitud y longitud de su contacto), el WhatsApp del sitio
(``website_dcasa``) y el horario de los ajustes de Juan. Si la dueña cambia cualquiera de ellos, el asistente lo dice
al día. Aquí no se escribe ningún dato de una empresa en particular (pedido del dueño, 2026-11-18: el conocimiento
del bot arranca en cero): lo que la empresa no haya llenado, el asistente no lo dice.

Negocio sin tienda física (el interruptor de la web, ``website_dcasa.sin_tienda_fisica``; Baby Caleb vende 100 % en
línea, pedido del dueño): no hay dirección, ni «cómo llegar», ni ruta en el mapa, ni página «Visítanos». La herramienta
y el conocimiento dicen la frase oficial (``FRASE_SOLO_EN_LINEA``, palabra por palabra la del dueño) y el horario es el
del equipo que contesta por mensaje, no el de un local.
"""
import re

from odoo.addons.website_dcasa.models.tienda import sin_tienda_fisica

# La frase oficial del dueño (2026-12-04): «Baby Caleb Panamá vende únicamente por internet, con entrega a domicilio
# en Panamá. No tenemos local ni atención en persona.» La marca sale del nombre público de Ajustes de Juan.
FRASE_SOLO_EN_LINEA = ('{marca} vende únicamente por internet, con entrega a domicilio en Panamá. '
                       'No tenemos local ni atención en persona.')


def website_publico(env):
    return env['website'].sudo().search([], order='sequence, id', limit=1)


def url_base(env, website=None):
    website = website if website is not None else website_publico(env)
    base = website._dcasa_url_publica() if website else ''
    return (base or env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')


def marca(env):
    """El nombre público de Ajustes de Juan sin «el equipo de» (como ``marcaDe`` del Worker); si no hay, el de la
    empresa."""
    nombre = (env['dcasa.juan.ajustes'].obtener().nombre_publico or '').strip()
    nombre = re.sub(r'^\s*el equipo de\s+', '', nombre, flags=re.IGNORECASE).strip()
    return nombre or env.company.sudo().name or ''


def frase_solo_en_linea(env):
    """La frase oficial si el negocio no tiene tienda física; vacía si la tiene (D'CASA, las pruebas de siempre)."""
    return FRASE_SOLO_EN_LINEA.format(marca=marca(env)) if sin_tienda_fisica(env) else ''


def datos_tienda(env):
    """``{tienda, solo_en_linea, direccion, como_llegar, horario, whatsapp, correo, sitio}`` con lo que ya está en Odoo.

    Sin tienda física, ``direccion`` y ``como_llegar`` van vacíos (nunca la página «Visítanos» ni una ruta) y
    ``solo_en_linea`` trae la frase oficial; con tienda, ``solo_en_linea`` va vacío."""
    ajustes = env['dcasa.juan.ajustes'].obtener()
    horario = ajustes.horario()
    empresa = env.company.sudo()
    website = website_publico(env)
    base = url_base(env, website)
    telefono = (website.dcasa_whatsapp_number if website and website.dcasa_whatsapp_number else empresa.phone) or ''
    solo_en_linea = frase_solo_en_linea(env)
    if solo_en_linea:
        direccion = llegar = ''
    else:
        direccion = ', '.join(p for p in (empresa.street, empresa.street2, empresa.city, empresa.state_id.name) if p)
        llegar = como_llegar(empresa, direccion, base)
    return {
        'tienda': marca(env) if solo_en_linea else empresa.name,
        'solo_en_linea': solo_en_linea,
        'direccion': direccion,
        'como_llegar': llegar,
        'horario': {
            'texto': f'{horario.texto()} (hora de Panamá)',
            **horario.como_json(),
        },
        'whatsapp': telefono,
        'correo': empresa.email or '',
        'sitio': base,
    }


def como_llegar(empresa, direccion, base):
    """La dirección, la ruta en Google Maps (solo si la empresa tiene su latitud y longitud) y la página «Visítanos»."""
    contacto = empresa.partner_id
    partes = [direccion] if direccion else []
    if contacto.partner_latitude or contacto.partner_longitude:
        partes.append('Ruta en Google Maps: https://www.google.com/maps/dir/?api=1&destination='
                      f'{contacto.partner_latitude}%2C{contacto.partner_longitude}')
    if base:
        partes.append(f'Más datos en {base}/visitanos')
    return '. '.join(partes) + '.' if partes else ''


def texto_tienda(datos, asistente=''):
    """Los mismos datos como párrafos para la base de conocimiento, de usted (como habla el asistente). ``asistente``
    es el nombre de Ajustes de Juan › Nombre del asistente; vacío, no se nombra a nadie."""
    lineas = []
    if datos.get('solo_en_linea'):
        lineas.append(datos['solo_en_linea'])
    if datos['direccion']:
        lineas.append(f"{datos['tienda']} está en {datos['direccion']}.")
    if datos['como_llegar']:
        lineas.append(f"Cómo llegar: {datos['como_llegar']}")
    horario = datos['horario']['texto']
    quien = (asistente or '').strip()
    siempre = f'{quien} le contesta a cualquier hora.' if quien else 'Por mensaje se le contesta a cualquier hora.'
    lineas.append(f"El equipo atiende por mensaje {horario[:1].lower() + horario[1:]}. {siempre}")
    if datos['whatsapp']:
        lineas.append(f"WhatsApp: {datos['whatsapp']}.")
    if datos['correo']:
        lineas.append(f"Correo: {datos['correo']}.")
    return '\n'.join(lineas)
