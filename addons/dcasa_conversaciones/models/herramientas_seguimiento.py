"""Brian/MCP: los seguimientos a quien preguntó y no volvió a escribir (Ajustes de Juan › Seguimiento; 2026-12-17).

``ver_seguimientos`` lee cómo están y cuántos esperan; ``cambiar_seguimientos`` los apaga (máximo 0), los prende
o cambia cuándo salen; ``cambiar_dias_de_mas_adelante``, a los cuántos días se le escribe a quien dijo «más adelante»
(aparte: cada herramienta lleva cinco parámetros como mucho). Solo Gerencia de ventas y los administradores (los
mismos que editan Ajustes de Juan). El cambio queda en el historial de Ajustes de Juan y en el registro de acciones de
Brian. Antes de esto solo se apagaban desde el panel («Todo lleva MCP», docs/TRAMPAS.md §13).
"""
from odoo import fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import ValidationError

from . import horario as H
from .conversacion_otro_dia import MAX_DIAS_OTRO_DIA

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
MAX_HORAS_PRIMERO = 24 * 30
MAX_DIAS_SEGUNDO = 365
MAX_ATRASO_HORAS = 72
REGLAS = ('El primero sale a las horas de «primero_horas» desde el último mensaje, si la persona preguntó y no '
          'volvió a escribir; el segundo, a los días de «segundo_dias» después del primero. «maximo» dice cuántos '
          'recibe como mucho: 0 los apaga, 1 manda solo el primero, 2 los dos. Nunca a quien pidió que no lo '
          'contacten, a quien atiende una persona ni a quien ya volvió a escribir. Lo que se atrasa más de '
          '«atraso_maximo_horas» ya no sale tarde. El mensaje lo escribe el asistente con la conversación completa; '
          'si no pasa su revisión, no sale. A quien dice que compra otro día se le escribe ese día, una sola vez; si '
          'dice «luego» o «más adelante» sin decir cuál, a los días de «mas_adelante_dias» (0 = no se le escribe).')


class BrianHerramientasSeguimiento(models.AbstractModel):
    _inherit = 'brian.herramientas'

    def _seguimiento_estado(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        ahora = fields.Datetime.now()
        Conversacion = self.env['dcasa.conversacion'].sudo()
        datos = {
            'encendidos': ajustes.seguimiento_maximo > 0,
            'maximo': ajustes.seguimiento_maximo,
            'primero_horas': ajustes.seguimiento_primero_horas,
            'segundo_dias': ajustes.seguimiento_segundo_dias,
            'mas_adelante_dias': ajustes.seguimiento_mas_adelante_dias,
            'solo_horario_laboral': ajustes.seguimiento_solo_horario_laboral,
            'atraso_maximo_horas': ajustes.seguimiento_atraso_maximo_horas,
            'en_horario_ahora': H.dentro_de_horario(ahora, ajustes.horario()),
            'programados': Conversacion.search_count([('seguimiento_proximo', '!=', False)]),
            'vencidos_ahora': Conversacion.search_count([('seguimiento_proximo', '<=', ahora)]),
            'con_un_dia_anotado': [
                {'conversacion': conv.id, 'escribirle_el': conv.escribirle_el.isoformat()}
                for conv in Conversacion.search([('escribirle_el', '!=', False)], order='escribirle_el, id', limit=30)],
            'reglas': REGLAS,
        }
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_juan_ajustes', raise_if_not_found=False)
        destino = self._b_destino_de_menu(menu, 'Ajustes de Juan') if menu and self._b_menu_visible(menu) else None
        if destino:
            datos['abrir'] = destino
        return datos

    @herramienta(
        nombre='ver_seguimientos',
        descripcion='Los seguimientos a quien preguntó y no volvió a escribir: si están encendidos, cuántos recibe '
                    'como mucho cada persona, a las cuántas horas y días salen, y cuántos están programados.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿están encendidos los seguimientos?', '¿a las cuántas horas le escribe Caleb a quien no contestó?'],
    )
    def _h_ver_seguimientos(self):
        return self._seguimiento_estado()

    @herramienta(
        nombre='cambiar_seguimientos',
        descripcion='Apaga o prende los seguimientos (maximo 0 = apagados; 1 = solo el primero; 2 = los dos) o cambia '
                    'cuándo salen. Queda en el historial de Ajustes de Juan.',
        parametros={
            'maximo': {'type': 'integer',
                       'description': 'Cuántos seguimientos recibe como mucho: 0 (apagados), 1 o 2.'},
            'primero_horas': {'type': 'number',
                              'description': 'Horas después del último mensaje para el primero '
                                             f'(0 a {MAX_HORAS_PRIMERO}).'},
            'segundo_dias': {'type': 'number',
                             'description': f'Días después del primero para el segundo (0 a {MAX_DIAS_SEGUNDO}).'},
            'solo_horario_laboral': {'type': 'boolean', 'description': 'true: solo en horario laboral.'},
            'atraso_maximo_horas': {'type': 'integer',
                                    'description': 'No mandar uno atrasado más de estas horas '
                                                   f'(0 a {MAX_ATRASO_HORAS}; 0 = mandarlo igual).'},
        },
        nivel='construccion', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['apaga los seguimientos', 'prende los seguimientos', 'que el primer seguimiento salga a las 3 horas'],
    )
    def _h_cambiar_seguimientos(self, maximo=None, primero_horas=None, segundo_dias=None, solo_horario_laboral=None,
                                atraso_maximo_horas=None):
        valores = {}
        if maximo is not None:
            if isinstance(maximo, bool) or not isinstance(maximo, int) or not 0 <= maximo <= 2:
                raise BrianError('«maximo» es 0 (apagados), 1 o 2.')
            valores['seguimiento_maximo'] = maximo
        for nombre, campo, tope in (('primero_horas', 'seguimiento_primero_horas', MAX_HORAS_PRIMERO),
                                    ('segundo_dias', 'seguimiento_segundo_dias', MAX_DIAS_SEGUNDO)):
            valor = {'primero_horas': primero_horas, 'segundo_dias': segundo_dias}[nombre]
            if valor is None:
                continue
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0 <= valor <= tope:
                raise BrianError(f'«{nombre}» es un número de 0 a {tope}.')
            valores[campo] = float(valor)
        if solo_horario_laboral is not None:
            if not isinstance(solo_horario_laboral, bool):
                raise BrianError('«solo_horario_laboral» es true o false.')
            valores['seguimiento_solo_horario_laboral'] = solo_horario_laboral
        if atraso_maximo_horas is not None:
            valores['seguimiento_atraso_maximo_horas'] = self._seguimiento_entero(
                'atraso_maximo_horas', atraso_maximo_horas, MAX_ATRASO_HORAS)
        if not valores:
            raise BrianError('Dime qué cambiar: «maximo» (0 apaga, 1 o 2), «primero_horas», «segundo_dias», '
                             '«solo_horario_laboral» o «atraso_maximo_horas».')
        return self._seguimiento_guardar(valores)

    @herramienta(
        nombre='cambiar_dias_de_mas_adelante',
        descripcion='A quien dice «luego» o «más adelante» sin decir el día, a los cuántos días se le escribe, una '
                    'sola vez (0 = no se le escribe). Queda en el historial de Ajustes de Juan.',
        parametros={
            'dias': {'type': 'integer',
                     'description': f'Días desde su último mensaje (0 a {MAX_DIAS_OTRO_DIA}; 0 = no se le escribe).'},
        },
        requeridos=['dias'],
        nivel='construccion', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['a quien diga «más adelante», escríbele a los 10 días → dias=10'],
    )
    def _h_cambiar_dias_de_mas_adelante(self, dias):
        return self._seguimiento_guardar({
            'seguimiento_mas_adelante_dias': self._seguimiento_entero('dias', dias, MAX_DIAS_OTRO_DIA)})

    def _seguimiento_entero(self, nombre, valor, tope):
        if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= tope:
            raise BrianError(f'«{nombre}» es un número entero de 0 a {tope}.')
        return valor

    def _seguimiento_guardar(self, valores):
        try:
            # Con sudo, como quien llama (el historial de Ajustes de Juan dice quién lo cambió): la herramienta ya es
            # solo de Gerencia y administradores.
            self.env['dcasa.juan.ajustes'].obtener().write(valores)
        except ValidationError as error:
            raise BrianError(error.args[0] if error.args else str(error)) from None
        return {'cambiado': True, **self._seguimiento_estado()}
