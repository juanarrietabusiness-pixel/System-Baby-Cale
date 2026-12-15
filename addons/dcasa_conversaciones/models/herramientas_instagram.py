"""Brian y el Instagram del asistente de los clientes (2026-12, «Todo lleva MCP»: lo que se arregló en el Worker para
contestar por Instagram también se ve y se maneja desde Brian, el panel, Telegram y el MCP).

* ``estado_de_instagram`` (lectura, Gerencia o administradores): si Instagram está encendido en Ajustes de Juan, por
  qué puerta va, qué NOMBRES de claves le faltan al Worker, la cuenta (@…), cuándo vence la llave, cuántos días le
  quedan y si se renovó, si Meta tiene la app suscrita, los problemas (incluido «standby»: otra app es la receptora
  principal y el asistente no puede contestar) y, de Odoo, el último mensaje recibido, el último enviado y el último
  «Por qué no salió» por Instagram. Nunca una llave: el Worker no las manda y ``panel_juan`` filtra por nombre.
* ``cambiar_canal_instagram`` (sensible, los mismos permisos): el interruptor «Instagram» de Ajustes de Juan
  (``canal_instagram``, con historial). Pide confirmación con un clic en el panel o en Telegram y, al encenderlo,
  avisa si al Worker le faltan claves. Las llaves se pegan en Cloudflare: Brian no las ve ni las cambia.
"""
import pytz

from odoo import models
from odoo.addons.dcasa_brian.models import herramientas_comun as c
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
PUERTAS = {
    'inicio_sesion_instagram': 'inicio de sesión de Instagram (la app de Instagram, graph.instagram.com)',
    'pagina_facebook': 'la página de Facebook (graph.facebook.com)',
}
RENOVACION = {
    'ok': 'la última renovación salió bien',
    'fallo': 'la última renovación falló: el Worker lo vuelve a intentar cada día',
    'pendiente': 'todavía no se ha renovado: el Worker la renueva solo',
}
SUSCRIPCION = {
    'ok': 'Meta tiene la app suscrita a los mensajes de la cuenta',
    'no': 'Meta NO tiene la app suscrita a los mensajes de la cuenta: los mensajes no le llegan al asistente',
}
# Con el canal apagado, el Worker descarta lo que llega por Instagram (juan/src/rutas.ts, ``guardarYContestar``).
APAGADO_NO_GUARDA = ('mientras esté apagado, los mensajes que lleguen por Instagram no se guardan en Odoo ni se '
                     'contestan')
COMO_LEERLO = (
    '«encendido_en_odoo» es el interruptor «Instagram» de Ajustes de Juan (se cambia con cambiar_canal_instagram). '
    '«le_faltan_en_el_worker» son NOMBRES de claves que faltan en Cloudflare: Brian nunca ve sus valores. «llave»: la '
    'de Instagram vence a los 60 días y el Worker la renueva sola; si vence o Meta la rechaza, hay que generar otra en '
    'Meta y pegarla en Cloudflare. «standby»: otra app es la receptora principal de la cuenta y el asistente no puede '
    'contestar esos mensajes; se arregla en Meta. «en_odoo» sale de las conversaciones (hora de Panamá).'
)


def _hora_panama(valor):
    """Una fecha de Odoo (UTC) como «dd/mm/aaaa hh:mm» de Panamá; vacío: «ninguno todavía»."""
    if not valor:
        return 'ninguno todavía'
    return pytz.utc.localize(valor).astimezone(pytz.timezone(c.ZONA_PANAMA)).strftime('%d/%m/%Y %H:%M')


class BrianHerramientasInstagram(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @herramienta(
        nombre='estado_de_instagram',
        descripcion='Cómo está Instagram del asistente: si está encendido, qué claves le faltan, la cuenta, cuándo '
                    'vence la llave, la suscripción de Meta, los problemas (como «standby») y el último mensaje '
                    'recibido, enviado y el último que no salió. Solo lectura.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿cómo está Instagram?', '¿por qué el asistente no contesta por Instagram?',
                  '¿cuándo vence la llave de Instagram?', '¿le falta algo a Instagram para encenderlo?',
                  '¿por qué no salió el último mensaje de Instagram?'],
    )
    def _h_estado_de_instagram(self):
        try:
            d = self.env['dcasa.juan.panel']._estado_instagram()   # Gerencia o administrador, antes de cualquier sudo
        except AccessError as error:
            raise BrianError(str(error)) from None
        Ajustes = self.env['dcasa.juan.ajustes']
        asistente = Ajustes._nombre_ante_el_equipo()
        datos = {'encendido_en_odoo': d['encendido_en_odoo'], 'en_odoo': self._ig_en_odoo(d['odoo'])}
        if not d['asistente_encendido']:
            datos['ojo_asistente_apagado'] = (f'{Ajustes._nombre_ante_el_equipo(inicio=True)} está apagado en todos '
                                              'los canales (Ajustes de Juan): aunque Instagram esté encendido, no '
                                              'contesta.')
        if not d['ok']:
            # Sin el Worker no hay llave, cuenta ni suscripción: se dice, no se inventan.
            datos['sin_datos_del_worker'] = (f"{d['mensaje']} Sin eso no se sabe la llave, la cuenta ni la "
                                             'suscripción de Meta; no se inventan.')
            datos['como_leerlo'] = COMO_LEERLO
            return self._con_boton_de_conexiones(datos)
        w = d['worker']
        datos.update({
            'estado': self._ig_resumen(w, d['encendido_en_odoo']),
            'puerta': PUERTAS.get(w['puerta'], 'sin dato'),
            'le_faltan_en_el_worker': w['faltan'],
            'cuenta': w['cuenta'] or 'todavía no se sabe (Meta no ha contestado quién es la cuenta)',
            'llave': self._ig_llave(w['llave']),
            'suscripcion': SUSCRIPCION.get(w['suscripcion'], 'sin dato todavía'),
            'problemas': w['problemas'],
        })
        if w['avisos']:
            datos['avisos'] = w['avisos']
        standby = w['standby'] or {}
        if standby.get('cantidad'):
            datos['standby'] = {
                'que_pasa': (f"otra app es la receptora principal de {c.plural(standby['cantidad'], 'mensaje')}; "
                             f'{asistente} no puede contestarlos'),
                'ultimo': c.fecha(standby['ultimo']) if standby.get('ultimo') else 'sin dato',
            }
        ignorados = w['ignorados'] or {}
        if ignorados.get('cantidad'):
            datos['avisos_de_otra_cuenta'] = {
                'cuantos': ignorados['cantidad'], 'cuenta': ignorados.get('cuenta') or 'sin dato',
                'ultimo': c.fecha(ignorados['ultimo']) if ignorados.get('ultimo') else 'sin dato',
            }
        datos['como_leerlo'] = COMO_LEERLO
        return self._con_boton_de_conexiones(datos)

    @staticmethod
    def _ig_resumen(w, encendido):
        """Una frase con lo primero que hay que saber."""
        if not w['configurado']:
            faltan = ', '.join(w['faltan']) or 'claves'
            return f'al Worker le faltan {faltan}: hasta que estén en Cloudflare, no sale nada por Instagram'
        if w['problemas']:
            return 'hay problemas: mira «problemas»'
        if not encendido:
            return f'listo en el Worker, pero apagado en Ajustes de Juan: {APAGADO_NO_GUARDA}'
        return 'en orden'

    @staticmethod
    def _ig_llave(llave):
        if not llave or not llave.get('vence'):
            return 'sin dato (por la página de Facebook no hay llave de Instagram, o el Worker aún no la anotó)'
        return {
            'vence': c.fecha(llave['vence']) + ('' if llave.get('vence_seguro') else ' (a más tardar)'),
            'dias_que_quedan': llave.get('dias_restantes'),
            'renovada_el': c.fecha(llave['renovada']) if llave.get('renovada') else 'todavía no',
            'renovacion': RENOVACION.get(llave.get('renovacion'), 'sin dato'),
        }

    @staticmethod
    def _ig_en_odoo(odoo):
        no_salio = odoo['ultimo_no_salio']
        return {
            'ultimo_mensaje_recibido': _hora_panama(odoo['ultimo_recibido']),
            'ultimo_mensaje_enviado': _hora_panama(odoo['ultimo_enviado']),
            'ultimo_por_que_no_salio': {
                'cuando': _hora_panama(no_salio['cuando']), 'motivo': no_salio['motivo'],
                'se_reintenta': no_salio['estado'] == 'por_enviar',
            } if no_salio else 'ninguno',
        }

    @staticmethod
    def _ig_encendido_pedido(encendido):
        """Lo pedido, revisado. Lo usan la herramienta y su tarjeta «¿Lo hago?»."""
        if not isinstance(encendido, bool):
            raise BrianError('«encendido» es true (encender Instagram) o false (apagarlo).')
        return encendido

    def _ig_ojo_al_encender(self):
        """Si al Worker le faltan claves de Instagram (o no contesta), la frase que lo dice; si no, ``None``. Nunca
        frena el cambio: el interruptor es de Odoo y las claves se pegan aparte, en Cloudflare."""
        try:
            d = self.env['dcasa.juan.panel']._estado_instagram()
        except AccessError:
            return None
        if not d['ok']:
            return f"No pude revisar el Worker ({d['mensaje']}): no sé si tiene las claves de Instagram."
        if d['worker']['faltan']:
            return (f"Al Worker le faltan {', '.join(d['worker']['faltan'])}: aunque lo enciendas, no sale nada por "
                    'Instagram hasta que estén en Cloudflare.')
        return None

    @herramienta(
        nombre='cambiar_canal_instagram',
        descripcion='Enciende o apaga Instagram en el asistente de los clientes (el interruptor «Instagram» de Ajustes '
                    'de Juan). Pide confirmación, avisa si al Worker le faltan claves y queda en el historial.',
        parametros={'encendido': {'type': 'boolean',
                                  'description': 'true: el asistente contesta por Instagram; false: lo apaga.'}},
        requeridos=['encendido'],
        nivel='sensible', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['enciende Instagram → cambiar_canal_instagram(encendido=true)',
                  'que el asistente deje de contestar por Instagram → cambiar_canal_instagram(encendido=false)'],
    )
    def _h_cambiar_canal_instagram(self, encendido):
        encendido = self._ig_encendido_pedido(encendido)
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        palabra = 'encendido' if encendido else 'apagado'
        if ajustes.canal_instagram == encendido:
            return {'cambiado': False, 'instagram': f'ya estaba {palabra}'}
        # Como quien llama: el historial de Ajustes de Juan dice quién lo cambió (solo Gerencia y administradores).
        ajustes.write({'canal_instagram': encendido})
        datos = {'cambiado': True, 'instagram': palabra,
                 'nota': 'El asistente lo toma en cerca de un minuto. Queda en el historial de Ajustes de Juan.'}
        if encendido:
            if ojo := self._ig_ojo_al_encender():
                datos['ojo'] = ojo
            if not ajustes.bot_activo_global:
                datos['ojo_asistente_apagado'] = ('El asistente está apagado en todos los canales (Ajustes de Juan): '
                                                  'no contesta por Instagram hasta que lo enciendan.')
        return datos


class BrianPoliticaInstagram(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_canal_instagram(self, argumentos):
        """Un «encendido» que no es sí/no no llega ni a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._ig_encendido_pedido(argumentos.get('encendido'))

    def _resumir_cambiar_canal_instagram(self, argumentos):
        """La tarjeta «¿Lo hago?»: lo de ahora, lo nuevo y, al encender, si al Worker le faltan claves."""
        Herramientas = self.env['brian.herramientas']
        encendido = Herramientas._ig_encendido_pedido(argumentos.get('encendido'))
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        palabra = {True: 'encendido', False: 'apagado'}
        filas = [f"{'Encender' if encendido else 'Apagar'} Instagram en el asistente de los clientes.",
                 f'• Instagram: {palabra[bool(ajustes.canal_instagram)]} → {palabra[encendido]}']
        if encendido:
            filas.append('El asistente contesta a quien escriba por Instagram.')
            if ojo := Herramientas._ig_ojo_al_encender():
                filas.append(f'Ojo: {ojo}')
        else:
            filas.append(f'El asistente deja de contestar por Instagram: {APAGADO_NO_GUARDA}.')
        return '\n'.join(filas)
