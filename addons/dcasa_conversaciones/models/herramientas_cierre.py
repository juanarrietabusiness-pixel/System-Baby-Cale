"""Pedidos para la quincena y la cancelación de las cotizaciones del asistente, por herramienta (pedido del jefe,
2026-12-04, puntos 1.8 y 3.6; la lógica está en ``cierre_cotizacion.py``).

* ``anotar_fecha_de_pago`` (Juan): la clienta dice que paga en una fecha (la quincena, el 30…). Se anota en su
  cotización abierta: ese día el asistente le escribe con el total y el enlace, y no se cancela antes.
* ``ver_fecha_de_pago`` y ``cambiar_fecha_de_pago`` (Brian y MCP, Ventas): las cotizaciones con fecha de pago y
  cambiarla o quitarla, como lo vería la vendedora en Ventas.
* ``cambiar_dias_de_cotizacion`` (Brian y MCP, Gerencia y administradores): a los cuántos días se cancelan solas
  (``cotizacion_dias_abierta``) y cuántos días espera una con fecha de pago (``cotizacion_dias_tras_fecha_pago``).
  Queda en el historial de Ajustes de Juan. Es **sensible** (cambia cuándo se le escribe a la clienta y cuándo se
  cancela su pedido): pide confirmación con un clic en el panel o en Telegram.
"""
from datetime import timedelta

from markupsafe import escape

from odoo import api, models
from odoo.addons.dcasa_brian.models import herramientas_comun as c
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.exceptions import ValidationError

from .ajustes import MAX_DIAS_TRAS_FECHA_PAGO
from .cierre_cotizacion import MAX_DIAS_FECHA_DE_PAGO, fecha_legible, leer_fecha, proxima_quincena, proxima_vez
from .conversacion import CANALES_CON_VENTANA
from .herramientas_juan import GRUPOS, PREFIJO
from .herramientas_juan_envios import MAX_COTIZACIONES
from .sale_origen import hoy_en_panama

VENTAS = ('sales_team.group_sale_salesman',)
GERENCIA_O_ADMIN = (('sales_team.group_sale_manager', 'base.group_system'),)
COMO_FUNCIONA = ('Las cotizaciones del asistente sin pagar se cancelan solas a los días de Ajustes de Juan (nunca se '
                 'borran). Su último día, en horario laboral, el asistente le manda a la clienta UN último mensaje con '
                 'el total y el enlace de pago. Con fecha de pago acordada (la quincena), le escribe ese día y no '
                 'se cancela hasta los días de espera después. Si la clienta mandó un archivo después de los datos de '
                 'pago (puede ser el comprobante), queda retenida: la revisa una persona.')


class BrianHerramientasCierre(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Juan: anotar_fecha_de_pago
    # ------------------------------------------------------------------

    @herramienta(
        nombre=PREFIJO + 'anotar_fecha_de_pago',
        descripcion='Si el cliente quiere pagar o comprar otro día (el viernes, la quincena, el día 30…): anota esa '
                    'fecha, tenga o no cotización, y ese día se le escribe (con el total y el enlace de pago si hay '
                    'cotización, que no se cancela antes). Ofrécele hacerlo ya o ese día.',
        parametros={
            'fecha': {'type': 'string', 'description': 'El día que dijo, como AAAA-MM-DD (mira la fecha de hoy). '
                                                       'Si solo dijo «la quincena», pon «quincena».'},
            'cotizacion': {'type': 'string', 'description': 'Solo si tiene más de una cotización abierta: el número de '
                                                            'la que va a pagar (p. ej. S00042).'},
        },
        requeridos=['fecha'], nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«le pago el 15 cuando cobre» → anotar_fecha_de_pago(fecha=<el próximo día 15, AAAA-MM-DD>)'],
    )
    def _juan_anotar_fecha_de_pago(self, fecha, cotizacion=None):
        conv = self._j_conversacion()
        hoy = hoy_en_panama()
        dia = proxima_quincena(hoy) if 'quincena' in str(fecha or '').lower() else leer_fecha(fecha)
        if not dia:
            raise BrianError('«fecha» es el día que dijo el cliente, como AAAA-MM-DD (p. ej. 2026-12-15).')
        dia = proxima_vez(dia, hoy, MAX_DIAS_FECHA_DE_PAGO)
        if dia <= hoy:
            return {'estado': 'no_es_futura', 'instruccion': 'Esa fecha es hoy o ya pasó: no anoté nada. Si quiere '
                                                             'pagar hoy, llama a enlace_de_pago.'}
        if dia > hoy + timedelta(days=MAX_DIAS_FECHA_DE_PAGO):
            return {'estado': 'muy_lejos', 'instruccion': f'Solo anoto fechas de pago de los próximos '
                                                          f'{MAX_DIAS_FECHA_DE_PAGO} días: no anoté nada. Pregúntale '
                                                          'si le queda bien una fecha más cercana.'}
        abiertas = self._j_abiertas_por_cobrar(conv, limite=MAX_COTIZACIONES + 1)
        if not abiertas:
            return self._j_anotar_otro_dia(conv, dia)
        orden, no = self._j_pago_cotizacion_elegida(abiertas, cotizacion, herramienta='anotar_fecha_de_pago',
                                                    que='compromiso de fecha')
        if no:
            return no
        orden = orden.sudo()
        cuando = fecha_legible(dia)
        if orden.dcasa_origen != 'chatbot':
            conv._aviso(self.env._('📅 La clienta dice que pagará el %(dia)s la cotización %(n)s. La armó una persona '
                                   'del equipo: el asistente no le escribe ese día.', dia=cuando, n=orden.name))
            return {'estado': 'de_una_persona', 'cotizacion': orden.name,
                    'instruccion': 'Esa cotización la preparó una persona del equipo: le dejé la fecha anotada en el '
                                   'hilo. Dile que con gusto y que queda anotado, sin prometerle que le escribirás '
                                   'ese día.'}
        # Ese día se le escribe con el total: siempre productos más envío (decisión del dueño, 2026-12-08). La de una
        # persona no se toca: por eso va después.
        envio = self._j_asegurar_envio(conv, orden)
        if envio['estado'] in ('falta', 'no_se_pudo'):
            return self._j_sin_envio('anotar_fecha_de_pago', que='compromiso de fecha', envio=envio)
        orden.write({'dcasa_fecha_pago_acordada': dia, 'dcasa_aviso_cierre': False, 'dcasa_aviso_cierre_el': False})
        orden._dcasa_alargar_vencimiento()
        if conv.pago_enlace_orden_id == orden:
            conv._recordatorio_pago_cancelar(self.env._('pagará el %s (fecha acordada): ese día se le escribe', cuando))
        total = dinero(orden.amount_total)
        texto = self.env._('📅 La clienta pagará el %(dia)s la cotización %(n)s (%(total)s). Ese día, en horario '
                           'laboral, el asistente le escribe con el total y el enlace de pago; no se cancela antes.',
                           dia=cuando, n=orden.name, total=total)
        conv._aviso(texto)
        orden.message_post(body=escape(texto), subtype_xmlid='mail.mt_note')
        con_enlace = self._j_hay_como_cobrar()
        return {
            'estado': 'anotada', 'cotizacion': orden.name, 'fecha': dia.isoformat(), 'fecha_texto': cuando,
            'total_texto': total,
            'frase_para_el_cliente': (
                f'Con gusto, le dejo anotado su pedido {orden.name} para el {cuando}'
                + (f': ese día le escribo con el total ({total}) y el enlace de pago.' if con_enlace else '.')
                + ' Si prefiere dejarlo pagado desde ya, también puede: solo me avisa.'),
            'instruccion': 'Dile la frase (puedes acortarla, sin cambiar la fecha ni el total) y no le insistas: ese '
                           'día el sistema le escribe solo. Si dice que prefiere pagar ya, llama a enlace_de_pago.',
        }

    @api.model
    def _j_anotar_otro_dia(self, conv, dia):
        """Todavía sin cotización: ese día el asistente le escribe una vez (``conversacion_otro_dia.py``)."""
        conv._anotar_otro_dia(dia)
        cuando = fecha_legible(dia)
        datos = {'estado': 'anotada_sin_cotizacion', 'fecha': dia.isoformat(), 'fecha_texto': cuando}
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        if conv.canal in CANALES_CON_VENTANA or ajustes.seguimiento_maximo <= 0:
            # Por ese canal no se le puede escribir pasadas 24 horas de su último mensaje: no se le promete.
            return {**datos, 'instruccion': f'Quedó anotado, pero no le prometas que le escribirás: dile con cariño '
                                            f'que con gusto y que nos escriba por aquí el {cuando} para dejarle listo '
                                            'su pedido.'}
        return {**datos, 'frase_para_el_cliente': f'Con gusto, le escribo el {cuando} para ayudarle con su pedido. Si '
                                                  'lo quiere antes, solo me avisa por aquí.',
                'instruccion': 'Dile la frase (puedes acortarla, sin cambiar la fecha) y no le insistas: ese día el '
                               'sistema le escribe solo, una vez.'}

    # ------------------------------------------------------------------
    # Brian y MCP
    # ------------------------------------------------------------------

    def _cierre_fila(self, orden):
        estado = dict(orden._fields['dcasa_aviso_cierre']._description_selection(self.env))
        return {
            'numero': orden.name, 'cliente': orden.partner_id.display_name or '',
            'total': c.moneda(orden.amount_total), 'estado': orden.state,
            'fecha_de_pago': c.fecha(orden.dcasa_fecha_pago_acordada) or None,
            'valida_hasta': c.fecha(orden.validity_date) or None,
            'ultimo_aviso': estado.get(orden.dcasa_aviso_cierre) or 'todavía no',
        }

    def _cierre_dias(self):
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        return {'dias_que_queda_abierta': ajustes.cotizacion_dias_abierta or 'apagado: no se cancela ninguna sola',
                'dias_tras_la_fecha_de_pago': ajustes.cotizacion_dias_tras_fecha_pago}

    @api.model
    def _cierre_buscar(self, cotizacion):
        """La cotización por su número, como la ve quien pregunta (sus reglas de Ventas)."""
        numero = ' '.join(str(cotizacion or '').split()).upper()[:30]
        if not numero:
            raise BrianError('Dime el número de la cotización (p. ej. S00042).')
        orden = self.env['sale.order'].search([('name', '=ilike', numero)], limit=1)
        if not orden:
            raise BrianError(f'No encuentro la cotización «{numero}» (o no la puedes ver).')
        return orden

    @herramienta(
        nombre='ver_fecha_de_pago',
        descripcion='Las cotizaciones del asistente con fecha de pago acordada (la quincena): cuándo paga la clienta, '
                    'hasta cuándo es válida y si ya salió su último aviso. Con «cotizacion», solo esa.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'El número de una cotización (p. ej. S00042).'},
            'limite': c.PARAM_LIMITE,
        },
        nivel='lectura', categoria='ventas', grupos=VENTAS, texto_externo=True,   # el nombre lo dio el cliente
        ejemplos=['¿quién paga en la quincena?', '¿qué día paga la cotización S00042?'],
    )
    def _h_ver_fecha_de_pago(self, cotizacion=None, limite=10):
        if cotizacion:
            ordenes = self._cierre_buscar(cotizacion)
        else:
            ordenes = self.env['sale.order'].search(
                [('dcasa_fecha_pago_acordada', '!=', False), ('state', 'in', ('draft', 'sent'))],
                order='dcasa_fecha_pago_acordada asc, id asc', limit=min(c.limite(limite), MAX_COTIZACIONES * 4))
        return {'cotizaciones': [self._cierre_fila(o) for o in ordenes], **self._cierre_dias(),
                'como_funciona': COMO_FUNCIONA}

    @herramienta(
        nombre='cambiar_fecha_de_pago',
        descripcion='Cambia o quita la fecha de pago acordada de una cotización abierta del asistente: ese día se le '
                    'escribe a la clienta con el total y el enlace, y no se cancela antes. Queda en su historial.',
        parametros={
            'cotizacion': {'type': 'string', 'description': 'El número de la cotización (p. ej. S00042).'},
            'fecha': {'type': 'string', 'description': f'El día nuevo, AAAA-MM-DD (hasta {MAX_DIAS_FECHA_DE_PAGO} '
                                                       'días adelante).'},
            'quitar': {'type': 'boolean', 'description': 'true para quitar la fecha (vuelve a sus días de siempre).'},
        },
        requeridos=['cotizacion'], nivel='construccion', categoria='ventas', grupos=VENTAS,
        ejemplos=['la de S00042 paga el 30 → cambiar_fecha_de_pago(cotizacion="S00042", fecha="2026-12-30")',
                  'quítale la fecha a S00042 → cambiar_fecha_de_pago(cotizacion="S00042", quitar=true)'],
    )
    def _h_cambiar_fecha_de_pago(self, cotizacion, fecha=None, quitar=False):
        orden = self._cierre_buscar(cotizacion)
        if orden.state not in ('draft', 'sent'):
            raise BrianError(f'{orden.name} ya no es una cotización abierta.')
        if orden.dcasa_origen != 'chatbot':
            raise BrianError(f'{orden.name} no la armó el asistente: no se cancela sola ni lleva fecha de pago.')
        if quitar is True:
            dia = False
        else:
            dia = leer_fecha(fecha)
            hoy = hoy_en_panama()
            if not dia or not hoy < dia <= hoy + timedelta(days=MAX_DIAS_FECHA_DE_PAGO):
                raise BrianError(f'«fecha» es un día de mañana en adelante (hasta {MAX_DIAS_FECHA_DE_PAGO} días), '
                                 'como AAAA-MM-DD; o quitar=true.')
        orden.check_access('write')     # como la vendedora en Ventas
        orden = orden.sudo()
        orden.write({'dcasa_fecha_pago_acordada': dia, 'dcasa_aviso_cierre': False, 'dcasa_aviso_cierre_el': False})
        orden.write({'validity_date': orden._dcasa_vence_el(self.env['dcasa.juan.ajustes'].obtener())
                     or orden.validity_date})
        conv = orden._dcasa_conversacion_de_la_cotizacion()
        if conv:
            conv._aviso(self.env._('📅 %(quien)s cambió la fecha de pago de la cotización %(n)s: %(dia)s.',
                                   quien=self.env.user.name, n=orden.name,
                                   dia=fecha_legible(dia) if dia else self.env._('sin fecha')))
        return {'cambiado': True, **self._cierre_fila(orden), **self._cierre_dias()}

    @staticmethod
    def _cierre_dias_pedidos(dias=None, dias_tras_fecha_de_pago=None):
        """Los cambios pedidos, revisados: ``{campo: valor}``. Lo usan la herramienta y su tarjeta «¿Lo hago?»."""
        valores = {}
        for clave, campo, tope in (('dias', 'cotizacion_dias_abierta', 60),
                                   ('dias_tras_fecha_de_pago', 'cotizacion_dias_tras_fecha_pago',
                                    MAX_DIAS_TRAS_FECHA_PAGO)):
            valor = dias if clave == 'dias' else dias_tras_fecha_de_pago
            if valor is None:
                continue
            if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= tope:
                raise BrianError(f'«{clave}» es un número de 0 a {tope}.')
            valores[campo] = valor
        if not valores:
            raise BrianError('Dime qué cambiar: «dias» (0 a 60) o «dias_tras_fecha_de_pago» '
                             f'(0 a {MAX_DIAS_TRAS_FECHA_PAGO}).')
        return valores

    @herramienta(
        nombre='cambiar_dias_de_cotizacion',
        descripcion='A los cuántos días se cancelan solas las cotizaciones del asistente y de la web sin pagar (0 a '
                    '60; 0 = nunca) y cuántos días espera una con fecha de pago (0 a 15). Pide confirmación y queda '
                    'en el historial de Ajustes de Juan.',
        parametros={
            'dias': {'type': 'integer', 'description': 'Días que queda abierta (0 a 60). De fábrica, 5.'},
            'dias_tras_fecha_de_pago': {'type': 'integer', 'description': 'Días después de la fecha de pago acordada '
                                                                          f'(0 a {MAX_DIAS_TRAS_FECHA_PAGO}). De '
                                                                          'fábrica, 2.'},
        },
        nivel='sensible', categoria='ventas', grupos=GERENCIA_O_ADMIN,
        ejemplos=['que las cotizaciones duren 7 días → cambiar_dias_de_cotizacion(dias=7)',
                  'que espere 3 días después de la quincena → cambiar_dias_de_cotizacion(dias_tras_fecha_de_pago=3)'],
    )
    def _h_cambiar_dias_de_cotizacion(self, dias=None, dias_tras_fecha_de_pago=None):
        valores = self._cierre_dias_pedidos(dias, dias_tras_fecha_de_pago)
        try:
            # Como quien llama (el historial de Ajustes de Juan dice quién lo cambió): ya es solo de Gerencia y admin.
            self.env['dcasa.juan.ajustes'].obtener().write(valores)
        except ValidationError as error:
            raise BrianError(error.args[0] if error.args else str(error)) from None
        return {'cambiado': True, **self._cierre_dias(), 'nota': 'Vale para las cotizaciones nuevas y las que se '
                'reabran o cambien; las que ya tienen su «válida hasta» la conservan.', 'como_funciona': COMO_FUNCIONA}


class BrianPoliticaCierre(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_dias_de_cotizacion(self, argumentos):
        """Unos días que no sirven no llegan ni a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._cierre_dias_pedidos(argumentos.get('dias'),
                                                            argumentos.get('dias_tras_fecha_de_pago'))

    def _resumir_cambiar_dias_de_cotizacion(self, argumentos):
        """La tarjeta «¿Lo hago?»: los días de ahora y los nuevos."""
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        valores = self.env['brian.herramientas']._cierre_dias_pedidos(argumentos.get('dias'),
                                                                     argumentos.get('dias_tras_fecha_de_pago'))
        filas = ['Cambiar cuándo se cancelan solas las cotizaciones del asistente y de la web sin pagar.']
        for campo, nombre in (('cotizacion_dias_abierta', 'Días que queda abierta (0 = nunca)'),
                              ('cotizacion_dias_tras_fecha_pago', 'Días después de la fecha de pago acordada')):
            if campo in valores:
                filas.append(f'• {nombre}: {ajustes[campo]} → {valores[campo]}')
        filas.append('Antes de cancelarla, la clienta recibe un último mensaje con el total y el enlace de pago.')
        return '\n'.join(filas)
