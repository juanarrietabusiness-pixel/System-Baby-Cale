"""Brian/MCP: cuánto calla el asistente cuando una persona atiende (Ajustes de Juan; pedido del dueño, 2026-12-19).

«Caleb pelea con Yuli»: cuando una vendedora contestaba desde el teléfono, el asistente callaba 15 minutos y volvía a
hablar encima de ella. ``ver_pausa_del_asistente`` dice cuánto calla en los dos casos (una persona escribe; el asistente
pasa la conversación) y ``cambiar_pausa_del_asistente`` lo cambia: unos minutos, el resto del día o hasta que lo
devuelvan. Solo Gerencia de ventas y los administradores (los mismos que editan Ajustes de Juan); el cambio queda en
el historial de Ajustes de Juan y en el registro de acciones de Brian («Todo lleva MCP», docs/TRAMPAS.md §13).
"""
from odoo import models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import ValidationError

from .ajustes import MAX_PAUSA_MINUTOS

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
MODOS = ('minutos', 'resto_del_dia', 'hasta_devolver')
REGLAS = ('«al_atender»: cuando una vendedora le escribe al cliente (panel, CRM o teléfono) o toma la conversación; '
          'cada mensaje suyo renueva la pausa. «al_pasar»: cuando el asistente mismo la pasa (un comprobante, una '
          'queja, el cliente pidió una persona); «igual» = lo mismo que «al_atender». Modos: «minutos» (los que '
          'digan los minutos), «resto_del_dia» (hasta la medianoche) y «hasta_devolver» (no vuelve a hablar hasta '
          'que alguien toque «Devolver al asistente»). Aunque calle, el asistente sigue mandando lo que le pidan '
          'desde el panel, Telegram o Brian (la factura, el comprobante, el enlace de pago).')


def _texto(modo, minutos):
    if modo == 'hasta_devolver':
        return 'hasta que lo devuelvan'
    if modo == 'resto_del_dia':
        return 'el resto del día (hasta la medianoche)'
    if minutos % 60 == 0:
        horas = minutos // 60
        return f'{horas} hora' + ('s' if horas != 1 else '')
    return f'{minutos} minutos'


class BrianHerramientasPausa(models.AbstractModel):
    _inherit = 'brian.herramientas'

    def _pausa_estado(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        datos = {}
        for clave, cuando in (('al_atender', 'atender'), ('al_pasar', 'pasar')):
            modo, minutos = ajustes.pausa_de(cuando)
            datos[clave] = {'modo': modo, 'minutos': minutos if modo == 'minutos' else 0,
                            'texto': _texto(modo, minutos)}
        datos['al_pasar']['igual_que_al_atender'] = ajustes.pausa_al_pasar_modo == 'igual'
        datos['reglas'] = REGLAS
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_juan_ajustes', raise_if_not_found=False)
        destino = self._b_destino_de_menu(menu, 'Ajustes de Juan') if menu and self._b_menu_visible(menu) else None
        if destino:
            datos['abrir'] = destino
        return datos

    @herramienta(
        nombre='ver_pausa_del_asistente',
        descripcion='Cuánto calla el asistente cuando una persona del equipo le escribe al cliente (también desde el '
                    'teléfono) y cuando él mismo pasa la conversación: unos minutos, el resto del día o hasta que lo '
                    'devuelvan.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿cuánto se calla Caleb cuando Yuli contesta?', '¿Caleb vuelve a hablar después de pasar un '
                  'comprobante?'],
    )
    def _h_ver_pausa_del_asistente(self):
        return self._pausa_estado()

    @herramienta(
        nombre='cambiar_pausa_del_asistente',
        descripcion='Cambia cuánto calla el asistente cuando una persona escribe («al_atender») o cuando él pasa la '
                    'conversación («al_pasar»): «minutos» (con minutos u horas), «resto_del_dia» o «hasta_devolver». '
                    'Queda en el historial de Ajustes de Juan.',
        parametros={
            'al_atender': {'type': 'string', 'enum': list(MODOS),
                           'description': 'Cuando una persona escribe o toma la conversación.'},
            'al_atender_minutos': {'type': 'integer',
                                   'description': f'Con «minutos»: cuántos (1 a {MAX_PAUSA_MINUTOS}).'},
            'al_atender_horas': {'type': 'number', 'description': 'Con «minutos»: en horas, en vez de minutos.'},
            'al_pasar': {'type': 'string', 'enum': ['igual', *MODOS],
                         'description': 'Cuando el asistente pasa la conversación; «igual» = lo de «al_atender».'},
            'al_pasar_minutos': {'type': 'integer',
                                 'description': f'Con «minutos»: cuántos (1 a {MAX_PAUSA_MINUTOS}).'},
            'al_pasar_horas': {'type': 'number', 'description': 'Con «minutos»: en horas, en vez de minutos.'},
        },
        nivel='construccion', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['que Caleb no vuelva a hablar hasta que Yuli le devuelva el chat → al_atender=hasta_devolver',
                  'que Caleb calle 2 horas cuando Yuli contesta → al_atender=minutos, al_atender_horas=2',
                  'después de pasar un comprobante, que espere a que lo devuelvan → al_pasar=hasta_devolver'],
    )
    def _h_cambiar_pausa_del_asistente(self, al_atender=None, al_atender_minutos=None, al_atender_horas=None,
                                       al_pasar=None, al_pasar_minutos=None, al_pasar_horas=None):
        valores = {}
        for clave, modo, minutos, horas, campo_modo, campo_minutos, modos in (
                ('al_atender', al_atender, al_atender_minutos, al_atender_horas,
                 'pausa_al_atender_modo', 'pausa_por_defecto_minutos', MODOS),
                ('al_pasar', al_pasar, al_pasar_minutos, al_pasar_horas,
                 'pausa_al_pasar_modo', 'pausa_al_pasar_minutos', ('igual', *MODOS))):
            if modo is None:
                if minutos is not None or horas is not None:
                    raise BrianError(f'Para cambiar los minutos de «{clave}», pon también {clave}=minutos.')
                continue
            if modo not in modos:
                raise BrianError(f'«{clave}» es uno de: {", ".join(modos)}.')
            valores[campo_modo] = modo
            if modo != 'minutos':
                if minutos is not None or horas is not None:
                    raise BrianError(f'Los minutos u horas solo van con {clave}=minutos.')
                continue
            valores[campo_minutos] = self._minutos_de_la_pausa(clave, minutos, horas)
        if not valores:
            raise BrianError('Dime qué cambiar: «al_atender» o «al_pasar» (minutos, resto_del_dia o hasta_devolver).')
        try:
            # Con los permisos de quien llama: la herramienta ya es solo de Gerencia y administradores, y el historial
            # de Ajustes de Juan dice quién lo cambió.
            self.env['dcasa.juan.ajustes'].obtener().write(valores)
        except ValidationError as error:
            raise BrianError(error.args[0] if error.args else str(error)) from None
        return {'cambiado': True, **self._pausa_estado()}

    @staticmethod
    def _minutos_de_la_pausa(clave, minutos, horas):
        """Los minutos de una pausa «minutos», dichos en minutos o en horas (uno de los dos), de 1 a 14 días."""
        if (minutos is None) == (horas is None):
            raise BrianError(f'Con {clave}=minutos, di cuántos: {clave}_minutos o {clave}_horas (uno de los dos).')
        if horas is not None:
            if isinstance(horas, bool) or not isinstance(horas, (int, float)):
                raise BrianError(f'«{clave}_horas» es un número.')
            total = round(horas * 60)
        elif isinstance(minutos, bool) or not isinstance(minutos, int):
            raise BrianError(f'«{clave}_minutos» es un número entero.')
        else:
            total = minutos
        if not 1 <= total <= MAX_PAUSA_MINUTOS:
            raise BrianError(f'La pausa va de 1 a {MAX_PAUSA_MINUTOS} minutos (14 días); para que no vuelva a '
                             f'hablar, usa {clave}=hasta_devolver.')
        return total
