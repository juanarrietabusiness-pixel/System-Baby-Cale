"""Brian/MCP: «Volver a pedir» (Ajustes de Juan; decisión del dueño, 2026-12-02; ver ``recompra.py``).

``ver_recompra`` lee cómo está y a quién le toca; ``cambiar_recompra`` lo enciende, lo apaga o cambia los días. Solo
Gerencia de ventas y los administradores (los mismos que editan Ajustes de Juan). El cambio queda en el historial de
Ajustes de Juan y en el registro de acciones de Brian.
"""
from collections import Counter
from datetime import timedelta

from odoo import fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import ValidationError

from . import horario as H
from .ajustes import MAX_DIAS_RECOMPRA, MIN_DIAS_RECOMPRA
from .recompra import HORAS_SIN_ESCRIBIR, MAX_POR_VUELTA, VENTANA_DIAS, texto_de_recompra

GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
REGLAS = (f'Un mensaje por compra pagada (de una venta confirmada), a los días de Ajustes de Juan contados desde el '
          f'pago, solo en horario laboral y solo por WhatsApp (QR): la API oficial pide una plantilla de Meta que no '
          f'tenemos. Nunca a quien pidió que no lo contacten, a quien volvió a comprar, a quien atiende una persona ni '
          f'a quien escribió en las últimas {HORAS_SIN_ESCRIBIR} horas. Si no se pudo en {VENTANA_DIAS} días, ya no '
          f'sale. A lo más {MAX_POR_VUELTA} por hora. Empieza con las compras pagadas desde que existe la opción.')


class BrianHerramientasRecompra(models.AbstractModel):
    _inherit = 'brian.herramientas'

    def _recompra_estado(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        Conversacion = self.env['dcasa.conversacion']
        ahora = fields.Datetime.now()
        listas, motivos = 0, Counter()
        for factura in Conversacion._recompra_candidatas(ahora, ajustes):
            conv, motivo = Conversacion._recompra_revisar(factura, ahora, ajustes)
            if conv:
                listas += 1
            else:
                motivos[motivo] += 1
        datos = {
            'activa': ajustes.recompra_activa,
            'dias_despues_del_pago': ajustes.recompra_dias,
            'en_horario_ahora': H.dentro_de_horario(ahora, ajustes.horario()),
            'mensajes_ultimos_30_dias': self.env['account.move'].sudo().search_count(
                [('move_type', '=', 'out_invoice'), ('dcasa_recompra_en', '>=', ahora - timedelta(days=30))]),
            'les_toca_ahora': listas,
            'en_la_ventana_pero_no_van': dict(motivos),
            'asi_suena': texto_de_recompra('Ana', ajustes.nombre_asistente, ajustes.nombre_publico,
                                           ['(lo que se llevó, como está en Odoo)']),
            'reglas': REGLAS,
        }
        menu = self.env.ref('dcasa_conversaciones.menu_dcasa_juan_ajustes', raise_if_not_found=False)
        destino = self._b_destino_de_menu(menu, 'Ajustes de Juan') if menu and self._b_menu_visible(menu) else None
        if destino:
            datos['abrir'] = destino
        return datos

    @herramienta(
        nombre='ver_recompra',
        descripcion='«Volver a pedir»: si el asistente le escribe a quien compró, a los cuántos días del pago, cuántos '
                    'mensajes salieron en 30 días, a cuántos les toca ahora y cómo suena el mensaje.',
        nivel='lectura', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿está encendido el recordatorio de volver a comprar?', '¿a cuántos días les escribe Caleb?'],
    )
    def _h_ver_recompra(self):
        return self._recompra_estado()

    @herramienta(
        nombre='cambiar_recompra',
        descripcion='Enciende o apaga «Volver a pedir» o cambia a los cuántos días del pago se le escribe al cliente '
                    '(7 a 90). Queda en el historial de Ajustes de Juan.',
        parametros={
            'activa': {'type': 'boolean', 'description': 'true: encendido; false: apagado.'},
            'dias': {'type': 'integer', 'description': 'Días después del pago (7 a 90). De fábrica, 20.'},
        },
        nivel='construccion', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['apaga el recordatorio de volver a pedir', 'que les escriba a los 25 días'],
    )
    def _h_cambiar_recompra(self, activa=None, dias=None):
        valores = {}
        if activa is not None:
            if not isinstance(activa, bool):
                raise BrianError('«activa» es true (encender) o false (apagar).')
            valores['recompra_activa'] = activa
        if dias is not None:
            if isinstance(dias, bool) or not isinstance(dias, int) \
                    or not MIN_DIAS_RECOMPRA <= dias <= MAX_DIAS_RECOMPRA:
                raise BrianError(f'«dias» es un número de {MIN_DIAS_RECOMPRA} a {MAX_DIAS_RECOMPRA}.')
            valores['recompra_dias'] = dias
        if not valores:
            raise BrianError(f'Dime qué cambiar: «activa» (true o false) o «dias» ({MIN_DIAS_RECOMPRA} a '
                             f'{MAX_DIAS_RECOMPRA}).')
        try:
            # Con sudo, como quien llama (el historial de Ajustes de Juan dice quién lo cambió): la herramienta ya es
            # solo de Gerencia y administradores.
            self.env['dcasa.juan.ajustes'].obtener().write(valores)
        except ValidationError as error:
            raise BrianError(error.args[0] if error.args else str(error)) from None
        return {'cambiado': True, **self._recompra_estado()}
