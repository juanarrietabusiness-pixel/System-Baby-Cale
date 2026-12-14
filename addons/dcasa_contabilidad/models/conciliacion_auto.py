"""Conciliación automática con interruptor («Conciliar solo», pedido del dueño, 2026-12-14).

«Que la conciliación sea automática para no hacerla a mano, y que se pueda apagar.» Con el interruptor de la empresa
encendido, cada hora (``ir.cron`` de ``data/conciliacion_auto_cron.xml``) y con los permisos de quien lo encendió:

a) Los movimientos del extracto sin conciliar (bancos, Yappy, caja) pasan por la conciliación automática de siempre
   (``dcasa_conciliar_automatico``) en modo ``exacto``: solo un único candidato que cubre justo lo que falta, o una
   regla «Automático» que lo deja conciliado del todo. Lo ambiguo, lo parcial y los cobros agrupados se quedan para
   una persona (con su motivo). Un savepoint por movimiento: si algo falla, ese queda intacto y los demás siguen.
b) En los diarios marcados «Crear y cruzar solo los pagos de este diario» (Yappy, efectivo… diarios SIN extracto),
   cada cobro o pago registrado que espera su movimiento se cruza como el botón «Crear el movimiento y cruzar»
   (``dcasa.conciliacion.cruzar_pago``). Un pago de un mes cerrado no se toca (el botón le movería la fecha): queda
   para una persona. Tampoco uno con fecha futura.

Nada se edita ni se borra: todo son asientos publicados que se deshacen con «Deshacer conciliación». Volver a correr
no hace nada nuevo (lo conciliado ya no está pendiente). El resumen de la última vuelta queda en la empresa
(``dcasa_conciliar_auto_resumen``, lo lee la herramienta ``ver_conciliacion_automatica``) y, si se concilió o cruzó
algo, en una nota de la ficha de la empresa. Cada cambio del interruptor o de los diarios, también (antes → ahora).
"""
import logging

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import AccessError

from .conciliacion import GRUPO_CONCILIAR

_logger = logging.getLogger(__name__)

LIMITE_POR_VUELTA = 300     # movimientos y pagos por vuelta (cada hora); lo que pase de ahí sigue en la próxima
MAX_PARA_REVISAR = 50       # filas de «lo que quedó para una persona» que se guardan en el resumen
AYUDA_CRUZAR_SOLO = (
    'Con «Conciliar solo» encendido, cada hora el sistema crea el movimiento de este diario por cada cobro o pago '
    'registrado y lo cruza con él (lo mismo que el botón «Crear el movimiento y cruzar»). Úsalo solo en diarios a los '
    'que NO se les importa extracto, como Yappy o efectivo: si después importas un extracto en este diario, los '
    'movimientos quedarían repetidos.')


class _SeQueda(Exception):
    """Deshace el savepoint de un movimiento o pago que no quedó conciliado del todo (se queda para una persona)."""


def puede_conciliar(usuario):
    """Los mismos permisos que la pantalla de Conciliación bancaria (``account.group_account_user``)."""
    return bool(usuario) and usuario.active and (usuario._is_superuser() or usuario.has_group(GRUPO_CONCILIAR))


class AccountJournalConciliarSolo(models.Model):
    _inherit = 'account.journal'

    dcasa_cruzar_solo = fields.Boolean(
        'Crear y cruzar solo los pagos de este diario (no se importan extractos aquí)', default=False, copy=False,
        tracking=True, help=AYUDA_CRUZAR_SOLO)


class ResCompanyConciliarSolo(models.Model):
    _inherit = 'res.company'

    dcasa_conciliar_auto = fields.Boolean(
        'Conciliar solo', default=False, copy=False, readonly=True,
        help='Encendido: cada hora el sistema concilia lo que está claro y cruza los pagos de los diarios marcados. '
             'Se cambia en Contabilidad › Bancos › Conciliar solo (quien lleva la contabilidad).')
    dcasa_conciliar_auto_por = fields.Many2one('res.users', 'Encendida por', readonly=True, copy=False,
                                               ondelete='set null')
    dcasa_conciliar_auto_desde = fields.Datetime('Encendida desde', readonly=True, copy=False)
    dcasa_conciliar_auto_ultima = fields.Datetime('Última vuelta de «Conciliar solo»', readonly=True, copy=False)
    dcasa_conciliar_auto_resumen = fields.Json('Resumen de la última vuelta', readonly=True, copy=False)

    # ------------------------------------------------------------------
    # El interruptor y los diarios
    # ------------------------------------------------------------------

    def _dcasa_diarios_conciliables(self):
        self.ensure_one()
        return self.env['account.journal'].sudo().search(
            [('company_id', '=', self.id), ('type', 'in', ('bank', 'cash'))], order='sequence, id')

    def _dcasa_conciliar_auto_estado(self):
        """El estado en palabras (para la nota de antes → ahora y para Brian)."""
        self.ensure_one()
        empresa = self.sudo()
        diarios = empresa._dcasa_diarios_conciliables().filtered('dcasa_cruzar_solo')
        if empresa.dcasa_conciliar_auto:
            estado = self.env._('encendida (por %s)', empresa.dcasa_conciliar_auto_por.name or '?')
        else:
            estado = self.env._('apagada')
        return self.env._('%(estado)s; crea y cruza solo en: %(diarios)s', estado=estado,
                          diarios=', '.join(diarios.mapped('name')) or self.env._('ningún diario'))

    def _dcasa_conciliar_auto_cambiar(self, activo=None, cruzar_si=None, cruzar_no=None):
        """Enciende/apaga «Conciliar solo» y marca/desmarca diarios. Solo quien lleva la contabilidad (los permisos
        de la pantalla de Conciliación), comprobado ANTES del ``sudo`` (escribir en la empresa es de administradores).
        Quien lo enciende queda como «Encendida por»: la vuelta de cada hora corre con SUS permisos. Deja una nota
        con el antes y el ahora en la ficha de la empresa. Devuelve el estado nuevo en palabras."""
        self.ensure_one()
        if not puede_conciliar(self.env.user):
            raise AccessError(self.env._('«Conciliar solo» lo encienden, lo apagan y lo ajustan solo quienes llevan '
                                         'la contabilidad.'))
        if self not in self.env.user.company_ids:
            raise AccessError(self.env._('Solo se cambia en una empresa en la que trabajas.'))
        empresa = self.sudo()
        diarios = empresa._dcasa_diarios_conciliables()
        for grupo in (cruzar_si, cruzar_no):
            if grupo and grupo - diarios:
                raise AccessError(self.env._('Solo se marcan diarios de banco o de efectivo de esta empresa.'))
        antes = self._dcasa_conciliar_auto_estado()
        if cruzar_si:
            cruzar_si.sudo().filtered(lambda d: not d.dcasa_cruzar_solo).write({'dcasa_cruzar_solo': True})
        if cruzar_no:
            cruzar_no.sudo().filtered('dcasa_cruzar_solo').write({'dcasa_cruzar_solo': False})
        if activo is not None and bool(activo) != empresa.dcasa_conciliar_auto:
            empresa.write({
                'dcasa_conciliar_auto': bool(activo),
                'dcasa_conciliar_auto_por': self.env.user.id if activo else False,
                'dcasa_conciliar_auto_desde': fields.Datetime.now() if activo else False,
            })
        ahora = self._dcasa_conciliar_auto_estado()
        if antes != ahora:
            self._dcasa_conciliar_auto_nota(self.env._(
                '«Conciliar solo» cambiado por %(quien)s. Antes: %(antes)s. Ahora: %(ahora)s.',
                quien=self.env.user.name, antes=antes, ahora=ahora))
        return ahora

    def _dcasa_conciliar_auto_nota(self, texto):
        self.ensure_one()
        self.sudo().partner_id.message_post(body=Markup('<p>%s</p>') % escape(texto), subtype_xmlid='mail.mt_note')

    # ------------------------------------------------------------------
    # La vuelta de cada hora
    # ------------------------------------------------------------------

    @api.model
    def _dcasa_conciliar_auto_cron(self):
        """El ``ir.cron`` de cada hora: no hace nada con el interruptor apagado. Una empresa que falle no frena a
        las demás (savepoint por empresa)."""
        for empresa in self.sudo().search([('dcasa_conciliar_auto', '=', True)]):
            try:
                with self.env.cr.savepoint():
                    empresa._dcasa_conciliar_auto_correr()
            except Exception:
                _logger.exception('Conciliar solo: falló la vuelta de la empresa %s', empresa.id)

    def _dcasa_conciliar_auto_aviso(self):
        """Por qué no se puede correr (vacío si se puede): quien la encendió ya no lleva la contabilidad."""
        self.ensure_one()
        por = self.sudo().dcasa_conciliar_auto_por
        if not por:
            return self.env._('Nadie de contabilidad la ha encendido: apágala y vuelve a encenderla desde '
                              'Contabilidad › Bancos › Conciliar solo.')
        if not puede_conciliar(por) or self not in por.company_ids:
            return self.env._('%s ya no lleva la contabilidad de esta empresa: no se concilió nada. Que la vuelva a '
                              'encender alguien de contabilidad.', por.name)
        return ''

    def _dcasa_conciliar_auto_correr(self):
        """Una vuelta para esta empresa, con los permisos de quien encendió el interruptor. Devuelve el resumen."""
        self.ensure_one()
        empresa = self.sudo()
        previo = empresa.dcasa_conciliar_auto_resumen or {}
        resumen = {'fecha': fields.Datetime.to_string(fields.Datetime.now()), 'aviso': '', 'conciliados': 0,
                   'cruzados': 0, 'para_revisar': [], 'quedan': {}, 'usuario': ''}
        aviso = self._dcasa_conciliar_auto_aviso()
        if aviso:
            resumen['aviso'] = aviso
            empresa.write({'dcasa_conciliar_auto_ultima': fields.Datetime.now(),
                           'dcasa_conciliar_auto_resumen': resumen})
            if previo.get('aviso') != aviso:        # una sola nota, no una cada hora
                self._dcasa_conciliar_auto_nota(self.env._('«Conciliar solo» no corrió: %s', aviso))
            return resumen
        por = empresa.dcasa_conciliar_auto_por
        resumen['usuario'] = por.name
        yo = self.with_user(por).with_company(empresa)
        revisar, quedan = [], {}

        def queda(tipo, registro, motivo, clave):
            quedan[clave] = quedan.get(clave, 0) + 1
            if len(revisar) < MAX_PARA_REVISAR:
                revisar.append({
                    'tipo': tipo, 'documento': registro.move_id.name or registro.display_name,
                    'diario': registro.journal_id.name, 'fecha': fields.Date.to_string(registro.date),
                    'monto': registro.amount if tipo == 'movimiento' else registro.amount_signed,
                    'tercero': registro.partner_id.display_name or '', 'motivo': motivo})

        resumen['conciliados'] = yo._dcasa_conciliar_auto_movimientos(empresa, queda)
        resumen['cruzados'] = yo._dcasa_conciliar_auto_pagos(empresa, queda)
        resumen.update(para_revisar=revisar, quedan=quedan)
        empresa.write({'dcasa_conciliar_auto_ultima': fields.Datetime.now(), 'dcasa_conciliar_auto_resumen': resumen})
        if resumen['conciliados'] or resumen['cruzados']:
            pendientes = sum(quedan.values())
            self._dcasa_conciliar_auto_nota(self.env._(
                '«Conciliar solo» (con los permisos de %(quien)s): movimientos conciliados: %(conciliados)s; cobros '
                'o pagos cruzados: %(cruzados)s; quedan para una persona: %(quedan)s.',
                quien=por.name, conciliados=resumen['conciliados'], cruzados=resumen['cruzados'], quedan=pendientes))
        return resumen

    def _dcasa_bloqueo(self, empresa, diario):
        """Último día cerrado para ese diario (fecha de bloqueo fiscal o definitiva; sin excepciones)."""
        return empresa._get_user_fiscal_lock_date(diario, ignore_exceptions=True)

    def _dcasa_conciliar_auto_movimientos(self, empresa, queda):
        """a) Movimientos del extracto sin conciliar: solo lo inequívoco, uno por savepoint. Los más nuevos primero:
        unos viejos que nadie concilia no tapan a los que van llegando."""
        Linea = self.env['account.bank.statement.line']
        lineas = Linea.search([('company_id', '=', empresa.id), ('journal_id.type', 'in', ('bank', 'cash')),
                               ('is_reconciled', '=', False)], order='date desc, id desc', limit=LIMITE_POR_VUELTA)
        hechos = 0
        for linea in lineas:
            if linea.date <= self._dcasa_bloqueo(empresa, linea.journal_id):
                queda('movimiento', linea, self.env._('Es de un mes cerrado: lo concilia una persona.'),
                      'mes_cerrado')
                continue
            motivos = {}
            try:
                with self.env.cr.savepoint():
                    linea.dcasa_conciliar_automatico(exacto=True, motivos=motivos)
                    if not linea.is_reconciled:
                        raise _SeQueda()
                hechos += 1
            except _SeQueda:
                queda('movimiento', linea, motivos.get(linea.id) or self.env._('No quedó claro: lo decide una '
                                                                               'persona.'), 'para_una_persona')
            except Exception as error:      # noqa: BLE001 — un movimiento malo no frena la vuelta
                _logger.warning('Conciliar solo: el movimiento %s no se pudo conciliar: %s', linea.id, error)
                queda('movimiento', linea, self.env._('No se pudo conciliar: %s', str(error)[:200]), 'errores')
        return hechos

    def _dcasa_conciliar_auto_pagos(self, empresa, queda):
        """b) Cobros y pagos que esperan su movimiento, solo en los diarios marcados: uno por savepoint."""
        diarios = self.env['account.journal'].search([('company_id', '=', empresa.id), ('dcasa_cruzar_solo', '=', True),
                                                      ('type', 'in', ('bank', 'cash'))])
        if not diarios:
            return 0
        pagos = self.env['account.payment']._dcasa_esperan_su_movimiento(diarios=diarios)
        Conciliacion = self.env['dcasa.conciliacion']
        hoy = fields.Date.context_today(self)
        hechos = 0
        for pago in pagos:
            if hechos >= LIMITE_POR_VUELTA:     # saltar los de meses cerrados es barato; cruzar, no tanto
                break
            tipo = 'cobro' if pago.payment_type == 'inbound' else 'pago'
            if pago.date <= self._dcasa_bloqueo(empresa, pago.journal_id):
                queda(tipo, pago, self.env._('Es de un mes cerrado: lo cruza una persona (el movimiento iría con '
                                             'otra fecha).'), 'mes_cerrado')
                continue
            if pago.date > hoy:
                queda(tipo, pago, self.env._('Tiene fecha futura: lo cruza una persona cuando llegue el dinero.'),
                      'fecha_futura')
                continue
            try:
                with self.env.cr.savepoint():
                    if not Conciliacion.cruzar_pago(pago.id)['conciliado']:
                        raise _SeQueda()
                hechos += 1
            except _SeQueda:
                queda(tipo, pago, self.env._('No quedó cruzado del todo: lo revisa una persona.'), 'para_una_persona')
            except Exception as error:      # noqa: BLE001 — un pago malo no frena la vuelta
                _logger.warning('Conciliar solo: el pago %s no se pudo cruzar: %s', pago.id, error)
                queda(tipo, pago, self.env._('No se pudo cruzar: %s', str(error)[:200]), 'errores')
        return hechos


class DcasaConciliacionAutoAjustes(models.TransientModel):
    """Contabilidad › Bancos › Conciliar solo: el interruptor y los diarios (quien lleva la contabilidad)."""
    _name = 'dcasa.conciliacion.auto.ajustes'
    _description = 'Ajustes de «Conciliar solo»'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    activo = fields.Boolean('Conciliar solo', default=lambda self: self.env.company.sudo().dcasa_conciliar_auto)
    diario_ids = fields.Many2many(
        'account.journal', string='Crear y cruzar solo los pagos de estos diarios',
        domain="[('company_id', '=', company_id), ('type', 'in', ('bank', 'cash'))]",
        default=lambda self: self.env.company._dcasa_diarios_conciliables().filtered('dcasa_cruzar_solo').ids,
        help=AYUDA_CRUZAR_SOLO)
    estado = fields.Text('Cómo está', compute='_compute_estado')
    ultima = fields.Text('Última vuelta', compute='_compute_estado')

    @api.depends('company_id')
    def _compute_estado(self):
        for ajustes in self:
            empresa = ajustes.company_id.sudo()
            ajustes.estado = ajustes.company_id._dcasa_conciliar_auto_estado() if empresa else ''
            resumen = empresa.dcasa_conciliar_auto_resumen or {}
            if not resumen:
                ajustes.ultima = self.env._('Todavía no ha corrido.')
                continue
            lineas = [resumen.get('aviso')] if resumen.get('aviso') else [self.env._(
                '%(fecha)s (UTC): %(conciliados)s conciliados, %(cruzados)s cruzados, %(quedan)s para una persona.',
                fecha=resumen.get('fecha', ''), conciliados=resumen.get('conciliados', 0),
                cruzados=resumen.get('cruzados', 0), quedan=sum((resumen.get('quedan') or {}).values()))]
            lineas += [f"• {f['documento']} ({f['diario']}, {f['fecha']}, {f['monto']:.2f}): {f['motivo']}"
                       for f in (resumen.get('para_revisar') or [])[:10]]
            ajustes.ultima = '\n'.join(lineas)

    def action_guardar(self):
        """Guarda el interruptor y los diarios. Los permisos los exige la empresa (``_dcasa_conciliar_auto_cambiar``:
        contabilidad, comprobado ANTES del ``sudo``)."""
        self.ensure_one()
        empresa = self.env.company
        if self.company_id != empresa:
            raise AccessError(self.env._('Solo se cambian los ajustes de la empresa en que estás.'))
        marcados = empresa._dcasa_diarios_conciliables().filtered('dcasa_cruzar_solo')
        empresa._dcasa_conciliar_auto_cambiar(activo=self.activo, cruzar_si=self.diario_ids - marcados,
                                              cruzar_no=marcados - self.diario_ids)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success', 'sticky': False, 'next': {'type': 'ir.actions.act_window_close'},
            'message': self.env._('«Conciliar solo» encendido: corre cada hora.') if self.activo
            else self.env._('«Conciliar solo» apagado.')}}
