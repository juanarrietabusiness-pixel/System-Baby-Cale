"""Brian y «Conciliar solo»: la conciliación automática con interruptor (pedido del dueño, 2026-12-14).

Un dato, un solo dueño: el interruptor, quién lo encendió y desde cuándo, el resumen de la última vuelta
(``res.company.dcasa_conciliar_auto*``) y la marca de cada diario (``account.journal.dcasa_cruzar_solo``) viven en
``dcasa_contabilidad/models/conciliacion_auto.py``, que también exige los permisos. Aquí solo se leen y se cambian:

* ``ver_conciliacion_automatica`` (lectura): si está encendida, quién y desde cuándo, los diarios marcados, la última
  vuelta y lo que quedó para una persona (con su motivo).
* ``cambiar_conciliacion_automatica`` (sensible): encender/apagar y marcar/desmarcar diarios por su nombre. Pide
  confirmación; por MCP nunca corre sola.

Los mismos grupos que ``conciliar_movimiento``: quien lleva la contabilidad.
"""
from odoo import api, models

from . import herramientas_comun as c
from .registro import BrianError, herramienta

CONTADOR = ('account.group_account_user',)
DONDE = 'Contabilidad › Bancos › Conciliar solo'


class BrianHerramientasConciliarSolo(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _cs_diarios(self, texto):
        """«Yappy, Efectivo» → diarios de banco o efectivo de la empresa (un nombre que no se encuentra se dice)."""
        diarios = self.env['account.journal']
        for nombre in (t.strip() for t in str(texto or '').replace(';', ',').split(',')):
            if nombre:
                diarios |= self._b_diario_pago(nombre)
        return diarios

    @api.model
    def _cs_cambios(self, argumentos):
        """(encender, marcar, desmarcar) validados; sin ningún cambio pedido, se dice qué falta."""
        encender = argumentos.get('encender')
        if encender is not None and not isinstance(encender, bool):
            encender = str(encender).strip().lower() in ('true', 'si', 'sí', '1', 'encender', 'encendida')
        marcar = self._cs_diarios(argumentos.get('cruzar_solo_en'))
        desmarcar = self._cs_diarios(argumentos.get('dejar_de_cruzar_en'))
        if encender is None and not marcar and not desmarcar:
            raise BrianError('Dime qué cambio: encender o apagar «Conciliar solo», o en qué diarios (Yappy, '
                             'efectivo…) crear y cruzar solos los pagos.')
        if marcar & desmarcar:
            raise BrianError('Un mismo diario no puede marcarse y desmarcarse a la vez: '
                             + ', '.join((marcar & desmarcar).mapped('name')) + '.')
        return encender, marcar, desmarcar

    @api.model
    def _cs_datos(self, limite=10):
        empresa = self.env.company.sudo()
        resumen = empresa.dcasa_conciliar_auto_resumen or {}
        diarios = empresa._dcasa_diarios_conciliables()
        datos = {
            'encendida': 'sí' if empresa.dcasa_conciliar_auto else 'no',
            'encendida_por': empresa.dcasa_conciliar_auto_por.name or '',
            'desde': c.fecha(empresa.dcasa_conciliar_auto_desde),
            'crea_y_cruza_solo_en': diarios.filtered('dcasa_cruzar_solo').mapped('name'),
            'otros_diarios': diarios.filtered(lambda d: not d.dcasa_cruzar_solo).mapped('name'),
            'como_trabaja': 'Cada hora concilia lo inequívoco (un solo candidato del mismo monto, o una regla '
                            '«Automático») y, en los diarios marcados, crea el movimiento de cada cobro o pago y lo '
                            'cruza. Lo dudoso, lo parcial y los meses cerrados quedan para una persona.',
            'donde_se_cambia': DONDE,
        }
        if not resumen:
            datos['ultima_vuelta'] = 'todavía no ha corrido'
            return datos
        datos['ultima_vuelta'] = {
            'fecha_utc': resumen.get('fecha', ''), 'con_permisos_de': resumen.get('usuario', ''),
            'conciliados': resumen.get('conciliados', 0), 'cruzados': resumen.get('cruzados', 0),
            'quedan_para_una_persona': sum((resumen.get('quedan') or {}).values()),
            'por_motivo': resumen.get('quedan') or {},
            **({'aviso': resumen['aviso']} if resumen.get('aviso') else {}),
        }
        datos['para_revisar'] = [{
            'tipo': f.get('tipo'), 'documento': f.get('documento'), 'diario': f.get('diario'),
            'fecha': c.fecha(f.get('fecha')), 'monto': c.moneda(f.get('monto')), 'tercero': f.get('tercero'),
            'motivo': f.get('motivo')} for f in (resumen.get('para_revisar') or [])[:c.limite(limite)]]
        return datos

    @api.model
    @herramienta(
        nombre='ver_conciliacion_automatica',
        descripcion='«Conciliar solo»: si la conciliación automática de cada hora está encendida, quién y desde '
                    'cuándo, en qué diarios crea y cruza solos los pagos, la última vuelta y lo que quedó para una '
                    'persona, con su motivo.',
        parametros={'limite': c.PARAM_LIMITE},
        nivel='lectura', categoria='contabilidad', grupos=CONTADOR,
        ejemplos=['¿la conciliación automática está prendida?', '¿qué no pudo conciliar solo el sistema?'],
    )
    def _h_ver_conciliacion_automatica(self, limite=10):
        return self._cs_datos(limite)

    @api.model
    @herramienta(
        nombre='cambiar_conciliacion_automatica',
        descripcion='Enciende o apaga «Conciliar solo» (conciliación automática cada hora, con tus permisos) y '
                    'marca o desmarca por nombre los diarios sin extracto (Yappy, efectivo) donde crea y cruza solos '
                    'los pagos. Pide confirmación.',
        parametros={
            'encender': {'type': 'boolean', 'description': 'true para encenderla, false para apagarla. Opcional.'},
            'cruzar_solo_en': {'type': 'string', 'description': 'Diarios a marcar, separados por coma, p. ej. '
                                                                '«Yappy, Efectivo». No marques uno al que le '
                                                                'importas extracto. Opcional.'},
            'dejar_de_cruzar_en': {'type': 'string', 'description': 'Diarios a desmarcar, separados por coma. '
                                                                    'Opcional.'},
        },
        nivel='sensible', categoria='contabilidad', grupos=CONTADOR,
        ejemplos=['prende la conciliación automática y que cruce solo Yappy → encender=true, cruzar_solo_en=Yappy',
                  'apaga la conciliación automática → encender=false'],
    )
    def _h_cambiar_conciliacion_automatica(self, encender=None, cruzar_solo_en=None, dejar_de_cruzar_en=None):
        encender, marcar, desmarcar = self._cs_cambios({
            'encender': encender, 'cruzar_solo_en': cruzar_solo_en, 'dejar_de_cruzar_en': dejar_de_cruzar_en})
        # Como quien pide: la empresa exige contabilidad ANTES de escribir con sudo y deja la nota (antes → ahora).
        ahora = self.env.company._dcasa_conciliar_auto_cambiar(activo=encender, cruzar_si=marcar, cruzar_no=desmarcar)
        return {'cambiado': True, 'ahora': ahora, **self._cs_datos()}


class BrianPoliticaConciliarSolo(models.AbstractModel):
    _inherit = 'brian.politica'

    def _verificar_cambiar_conciliacion_automatica(self, argumentos):
        """Un diario que no existe o un pedido sin cambios no llega a la tarjeta «¿Lo hago?»."""
        self.env['brian.herramientas']._cs_cambios(argumentos)

    def _resumir_cambiar_conciliacion_automatica(self, argumentos):
        herramientas = self.env['brian.herramientas']
        encender, marcar, desmarcar = herramientas._cs_cambios(argumentos)
        lineas = ['Cambiar «Conciliar solo» (la conciliación automática de cada hora).',
                  f'• Ahora: {self.env.company._dcasa_conciliar_auto_estado()}']
        if encender is not None:
            lineas.append('• Encenderla: correrá cada hora con tus permisos.' if encender else '• Apagarla.')
        if marcar:
            lineas.append('• Crear y cruzar solos los pagos de: ' + ', '.join(marcar.mapped('name'))
                          + ' (no les importes extracto: quedarían repetidos).')
        if desmarcar:
            lineas.append('• Dejar de cruzar solos los de: ' + ', '.join(desmarcar.mapped('name')))
        return '\n'.join(lineas)
