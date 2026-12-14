"""Conciliación bancaria de D'CASA.

Cada movimiento del extracto (account.bank.statement.line) nace con su contrapartida
en la cuenta transitoria del diario. Conciliar es reemplazar esa contrapartida por lo
que de verdad es: el cobro de una o varias facturas, el pago a un proveedor o un gasto
(comisión del banco, cargo por Yappy…), y cruzar los apuntes. Todo queda en asientos
publicados y se puede deshacer con «Deshacer conciliación».

Se asume la moneda de la empresa (USD), que es la de todos los bancos de D'CASA.
"""
import re
from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

GRUPO_CONCILIAR = 'account.group_account_user'  # el del menú Contabilidad › Bancos


def _exigir_contador(env):
    """La conciliación lee y reescribe apuntes: el grupo se exige en el servidor (Odoo expone por
    RPC todo método público; el ACL de account.bank.statement.line es más ancho que el menú)."""
    if not env.su and not env.user.has_group(GRUPO_CONCILIAR):
        raise AccessError(env._('La conciliación bancaria es solo para quien lleva la contabilidad.'))


def _apunte_vals(cuenta, partner, nombre, saldo, moneda, move):
    return {
        'move_id': move.id,
        'account_id': cuenta.id,
        'partner_id': partner.id,
        'name': nombre,
        'currency_id': moneda.id,
        'amount_currency': saldo,
        'debit': saldo if saldo > 0 else 0.0,
        'credit': -saldo if saldo < 0 else 0.0,
    }


class AccountReconcileModel(models.Model):
    """Reglas de conciliación: se usa el modelo de Community (``account.reconcile.model``: condiciones
    y contrapartidas) con un motor propio, porque el que las aplica es de Enterprise.

    Se respetan: diarios, monto (menor/mayor/entre, sobre el valor absoluto), etiqueta (contiene,
    no contiene, expresión regular; sobre la descripción y la referencia), terceros, tercero a
    asignar (regla de «mapeo») y las líneas con cuenta, etiqueta y monto fijo, porcentaje del saldo,
    porcentaje del movimiento o tomado de la descripción. «Automático» concilia solo al importar.
    Impuestos en las líneas aún no (fase 2): la regla se ofrece pero no se aplica sola.
    """
    _inherit = 'account.reconcile.model'

    def _dcasa_texto(self, linea):
        return ' '.join(t for t in (linea.payment_ref, linea.ref, linea.narration and str(linea.narration)) if t)

    def _dcasa_aplica(self, linea):
        self.ensure_one()
        if self.match_journal_ids and linea.journal_id not in self.match_journal_ids:
            return False
        monto = abs(linea.amount)
        if self.match_amount == 'lower' and monto > self.match_amount_max:
            return False
        if self.match_amount == 'greater' and monto < self.match_amount_min:
            return False
        if self.match_amount == 'between' and not (self.match_amount_min <= monto <= self.match_amount_max):
            return False
        if self.match_partner_ids and (linea.partner_id.commercial_partner_id
                                       not in self.match_partner_ids.commercial_partner_id):
            return False
        if self.match_label and self.match_label_param:
            texto = self._dcasa_texto(linea)
            if self.match_label == 'contains' and self.match_label_param.lower() not in texto.lower():
                return False
            if self.match_label == 'not_contains' and self.match_label_param.lower() in texto.lower():
                return False
            if self.match_label == 'match_regex' and not re.search(self.match_label_param, texto, re.IGNORECASE):
                return False
        return bool(self.match_journal_ids or self.match_amount or self.match_partner_ids or self.match_label)

    def _dcasa_contrapartidas(self, linea, pendiente):
        """[(cuenta, monto con el signo de la contrapartida, etiqueta)] según las líneas de la regla."""
        self.ensure_one()
        moneda = linea.company_id.currency_id
        resultado = []
        resto = pendiente
        for regla in self.line_ids.filtered('account_id'):
            if regla.amount_type == 'fixed':
                monto = abs(regla.amount) * (1 if pendiente > 0 else -1)  # p. ej. comisión fija de $1.25
            elif regla.amount_type == 'percentage_st_line':
                monto = -linea.amount * regla.amount / 100
            elif regla.amount_type == 'regex':
                encontrado = re.search(regla.amount_string, self._dcasa_texto(linea))
                if not encontrado:
                    continue
                valor = leer_monto(''.join(encontrado.groups()) if encontrado.groups() else encontrado.group(0))
                monto = abs(valor) * (1 if pendiente > 0 else -1)
            else:  # porcentaje de lo que falta
                monto = resto * regla.amount / 100
            monto = moneda.round(monto)
            if moneda.is_zero(monto):
                continue
            resultado.append((regla.account_id, monto, regla.label or self.name))
            resto = moneda.round(resto - monto)
        return resultado


class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    dcasa_id_importacion = fields.Char(
        'Identificador del banco', readonly=True, copy=False, index='btree_not_null',
        help='Identificador único que trae el extracto (FITID del OFX, referencia del CAMT): evita importar dos '
             'veces el mismo movimiento.')

    _dcasa_id_importacion_unico = models.Constraint(
        'UNIQUE(journal_id, dcasa_id_importacion)',
        'Ese movimiento del banco ya fue importado en este diario.',
    )

    def _dcasa_reglas(self):
        """Reglas de conciliación que aplican a este movimiento, en su orden."""
        self.ensure_one()
        reglas = self.env['account.reconcile.model'].search([('company_id', '=', self.company_id.id)])
        return reglas.filtered(lambda r: r._dcasa_aplica(self))

    @api.private
    def dcasa_aplicar_regla(self, regla):
        """Aplica una regla: asigna el tercero (regla de mapeo) y/o registra sus contrapartidas."""
        _exigir_contador(self.env)
        self.ensure_one()
        if regla.mapped_partner_id:
            self.partner_id = regla.mapped_partner_id
            return True
        if regla.line_ids.tax_ids:
            raise UserError(self.env._('La regla «%s» lleva impuestos: aplícala a mano en Contabilidad (los '
                                       'impuestos en reglas llegan en la fase 2).', regla.name))
        _liquidez, transitoria, _otras = self._seek_for_lines()
        pendiente = self.company_id.currency_id.round(sum(transitoria.mapped('balance')))
        contrapartidas = regla._dcasa_contrapartidas(self, pendiente)
        if not contrapartidas:
            raise UserError(self.env._('La regla «%s» no tiene cuentas para registrar.', regla.name))
        partner = regla.line_ids.partner_id[:1]
        return self.dcasa_conciliar(contrapartidas=contrapartidas, partner_id=partner.id or None)

    @api.private
    def dcasa_candidatos(self, busqueda=None, limite=30):
        """Apuntes abiertos que pueden explicar este movimiento, los más probables primero."""
        _exigir_contador(self.env)
        self.ensure_one()
        entra = self.amount > 0
        # Facturas abiertas (por cobrar / por pagar) y pagos ya registrados que esperan el banco
        # (cuentas de recibos y pagos pendientes). Nunca la cuenta del propio banco ni su transitoria.
        propias = (self.journal_id.default_account_id | self.journal_id.suspense_account_id).ids
        dominio = Domain.AND([
            self._get_default_amls_matching_domain(),
            [('account_id', 'not in', propias),
             ('account_id.account_type', 'not in', ('asset_cash', 'liability_credit_card')),
             ('amount_residual', '>' if entra else '<', 0)],
        ])
        if busqueda:
            dominio = Domain.AND([dominio, ['|', '|', ('move_id.name', 'ilike', busqueda),
                                            ('partner_id.name', 'ilike', busqueda), ('ref', 'ilike', busqueda)]])
        apuntes = self.env['account.move.line'].search(dominio, limit=200, order='date desc, id desc')
        moneda = self.company_id.currency_id
        texto = (self.payment_ref or '').upper()

        def puntaje(apunte):
            p = 0
            if moneda.is_zero(abs(apunte.amount_residual) - abs(self.amount)):
                p += 4
            if self.partner_id and apunte.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id:
                p += 3
            referencias = {apunte.move_id.name, apunte.move_id.ref, apunte.move_id.payment_reference}
            if any(r and len(r) > 3 and r.upper() in texto for r in referencias):
                p += 5
            return p

        return sorted(apuntes, key=lambda a: (-puntaje(a), -a.date.toordinal()))[:limite], puntaje

    @api.private
    def dcasa_conciliar(self, apunte_ids=(), cuenta_id=None, etiqueta=None, partner_id=None, contrapartidas=()):
        """Explica lo que falta del movimiento con apuntes abiertos y, si sobra, con una cuenta.

        ``contrapartidas`` [(cuenta, monto, etiqueta)] son líneas ya calculadas (las de una regla
        de conciliación), con el signo de la contrapartida; van después de los apuntes.
        Solo se reemplaza la línea transitoria (lo pendiente): lo ya conciliado antes, en una
        conciliación parcial, se conserva tal cual.
        """
        _exigir_contador(self.env)
        self.ensure_one()
        moneda = self.company_id.currency_id
        move = self.move_id
        _liquidez, transitoria, otras = self._seek_for_lines()
        pendiente = moneda.round(sum(transitoria.mapped('balance')))
        if self.is_reconciled or moneda.is_zero(pendiente):
            raise UserError(self.env._('Este movimiento ya está conciliado.'))
        partner = self.env['res.partner'].browse(partner_id) if partner_id else self.partner_id
        if partner != self.partner_id and not otras:
            self.partner_id = partner
            _liquidez, transitoria, otras = self._seek_for_lines()
        apuntes = self.env['account.move.line'].browse(apunte_ids)
        nuevas, pares = [], []
        for apunte in apuntes:
            if moneda.is_zero(pendiente):
                break
            saldo = -apunte.amount_residual
            if abs(saldo) > abs(pendiente):
                saldo = pendiente  # conciliación parcial: se aplica solo lo que se movió
            nuevas.append(_apunte_vals(apunte.account_id, apunte.partner_id, apunte.move_id.name or apunte.name,
                                       moneda.round(saldo), moneda, move))
            pares.append(apunte)
            pendiente = moneda.round(pendiente - saldo)
        for cuenta, propuesto, texto in contrapartidas:
            if moneda.is_zero(pendiente):
                break
            monto = propuesto
            if abs(monto) > abs(pendiente) or (monto > 0) != (pendiente > 0):
                monto = pendiente  # nunca más de lo que falta ni al revés
            nuevas.append(_apunte_vals(cuenta, partner, texto or self.payment_ref, moneda.round(monto), moneda, move))
            pendiente = moneda.round(pendiente - monto)
        if cuenta_id and not moneda.is_zero(pendiente):
            nuevas.append(_apunte_vals(self.env['account.account'].browse(cuenta_id), partner,
                                       etiqueta or self.payment_ref, pendiente, moneda, move))
            pendiente = 0.0
        if not nuevas:
            raise UserError(self.env._('Elige al menos una factura o pago, o una cuenta para el movimiento.'))
        if not moneda.is_zero(pendiente):
            # Lo que no se explicó sigue en la cuenta transitoria, a la espera.
            nuevas.append(_apunte_vals(self.journal_id.suspense_account_id, partner, self.payment_ref,
                                       pendiente, moneda, move))

        antes = set(move.line_ids.ids)
        # Se reescriben los apuntes del asiento (no del movimiento: eso los regeneraría).
        move.with_context(force_delete=True, skip_readonly_check=True).write({
            'line_ids': [Command.delete(t.id) for t in transitoria] + [Command.create(v) for v in nuevas],
        })
        creadas = move.line_ids.filtered(lambda ln: ln.id not in antes)
        for apunte in pares:
            contrapartida = creadas.filtered(lambda ln, a=apunte: (
                ln.account_id == a.account_id and ln.partner_id == a.partner_id and not ln.reconciled
                and ln.name == (a.move_id.name or a.name)))[:1]
            (contrapartida | apunte).reconcile()
        return True

    @api.private
    def dcasa_conciliar_automatico(self, exacto=False, motivos=None):
        """Concilia solo lo inequívoco: un único candidato con el mismo monto y referencia o cliente,
        o una regla marcada «Automático» (sin impuestos). Las reglas de «tercero» solo lo asignan.

        ``exacto`` (la conciliación automática de cada hora, ``conciliacion_auto.py``): el único candidato tiene que
        cubrir JUSTO lo que falta del movimiento (nunca un cruce parcial) y, si hay alguno que no se usó, no se prueban
        reglas (lo decide una persona). ``motivos`` ({id del movimiento: texto}) recibe por qué quedó cada uno.
        """
        _exigir_contador(self.env)
        hechos = self.browse()
        motivos = {} if motivos is None else motivos
        for linea in self.filtered(lambda ln: not ln.is_reconciled):
            reglas = linea._dcasa_reglas()
            mapeo = reglas.filtered('mapped_partner_id')[:1]
            if mapeo and not linea.partner_id:
                linea.dcasa_aplicar_regla(mapeo)
            candidatos, puntaje = linea.dcasa_candidatos(limite=5)
            seguros = [c for c in candidatos if puntaje(c) >= 7]
            if exacto and seguros:
                moneda = linea.company_id.currency_id
                _liquidez, transitoria, _otras = linea._seek_for_lines()
                pendiente = moneda.round(sum(transitoria.mapped('balance')))
                if len(seguros) > 1:
                    motivos[linea.id] = self.env._('Hay varias facturas o pagos que podrían ser: lo decide una '
                                                   'persona.')
                    continue
                if not moneda.is_zero(-seguros[0].amount_residual - pendiente):
                    motivos[linea.id] = self.env._(
                        'La factura o pago que coincide (%s) es por otro monto: sería un cruce parcial y lo decide '
                        'una persona.', seguros[0].move_id.name)
                    continue
            if len(seguros) == 1:
                linea.dcasa_conciliar([seguros[0].id])
                hechos |= linea
                continue
            automatica = reglas.filtered(lambda r: r.trigger == 'auto_reconcile' and not r.mapped_partner_id
                                         and r.line_ids.account_id and not r.line_ids.tax_ids)[:1]
            if automatica:
                linea.dcasa_aplicar_regla(automatica)
                if linea.is_reconciled:
                    hechos |= linea
                else:
                    motivos[linea.id] = self.env._('La regla «%s» no lo explica completo.', automatica.name)
            else:
                motivos[linea.id] = self.env._('Ninguna factura o pago coincide con claridad (monto, cliente o '
                                               'referencia).')
        return hechos


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    @api.model
    def _dcasa_esperan_su_movimiento(self, hasta=None, diarios=None):
        """Cobros y pagos registrados con «Registrar pago» que el banco o la caja todavía no tienen.

        Quedan en «Recibos/Pagos pendientes» y no suman al dinero del banco hasta que se cruzan con su movimiento. Es la
        misma regla que usa la tarjeta «Todo conciliado» (``dcasa.reporte.contable._pagos_sin_cruzar``, que da la
        cuenta y el monto); aquí salen los registros para poder cruzarlos. Una prueba vigila que las dos den siempre
        lo mismo.
        """
        dominio = [('company_id', 'in', self.env.companies.ids), ('is_matched', '=', False),
                   ('state', 'in', ('in_process', 'paid')), ('journal_id.type', 'in', ('bank', 'cash'))]
        if hasta:
            dominio.append(('date', '<=', hasta))
        if diarios:
            dominio.append(('journal_id', 'in', diarios.ids))
        return self.search(dominio, order='date, id')


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    def open_action(self):
        """«Transacciones» de un banco, Yappy, tarjeta o caja abre la conciliación de D'CASA."""
        if (len(self) == 1 and self.type in ('bank', 'cash', 'credit')
                and not self.env.context.get('action_name')
                and self.env.user.has_group('account.group_account_user')):
            return {
                'type': 'ir.actions.client',
                'tag': 'dcasa_conciliacion',
                'name': self.env._('Conciliación bancaria'),
                'params': {'journal_id': self.id},
            }
        return super().open_action()


class DcasaConciliacion(models.AbstractModel):
    """API de la pantalla «Conciliación bancaria». Pública (la llama el JS), pero cada método
    exige ``account.group_account_user`` en el servidor: es un AbstractModel sin ACL."""
    _name = 'dcasa.conciliacion'
    _description = "Conciliación bancaria de D'CASA"

    @api.model
    def _apunte(self, apunte):
        return {
            'id': apunte.id, 'asiento': apunte.move_id.name, 'fecha': str(apunte.date),
            'vence': str(apunte.date_maturity or apunte.date), 'tercero': apunte.partner_id.display_name or '',
            'referencia': next((r for r in (apunte.move_id.ref, apunte.move_id.payment_reference)
                                if r and r != apunte.move_id.name), ''),
            'pendiente': apunte.amount_residual, 'cuenta': apunte.account_id.display_name,
            'tipo': 'pago' if apunte.payment_id else 'factura',
        }

    @api.model
    def diarios(self):
        _exigir_contador(self.env)
        diarios = self.env['account.journal'].search([('type', 'in', ('bank', 'cash')),
                                                      ('company_id', 'in', self.env.companies.ids)])
        Linea = self.env['account.bank.statement.line']
        esperando = self.env['account.payment']._dcasa_esperan_su_movimiento(diarios=diarios).grouped('journal_id')
        return [{'id': d.id, 'nombre': d.name, 'tipo': d.type,
                 'pendientes': Linea.search_count([('journal_id', '=', d.id), ('is_reconciled', '=', False)]),
                 'pagos_sin_cruzar': len(esperando.get(d, ()))}
                for d in diarios]

    @api.model
    def pendientes(self, journal_id):
        _exigir_contador(self.env)
        lineas = self.env['account.bank.statement.line'].search(
            [('journal_id', '=', journal_id), ('is_reconciled', '=', False)], order='date desc, id desc', limit=300)
        return [{'id': ln.id, 'fecha': str(ln.date), 'concepto': ln.payment_ref or '', 'monto': ln.amount,
                 'tercero': ln.partner_id.display_name or '', 'tercero_id': ln.partner_id.id,
                 'pendiente': -ln.amount_residual} for ln in lineas]

    @api.model
    def _pago_fila(self, pago):
        facturas = (pago.reconciled_invoice_ids | pago.reconciled_bill_ids).mapped('name')
        return {
            'id': pago.id, 'fecha': str(pago.date), 'documento': pago.name or '',
            'tercero': pago.partner_id.display_name or '', 'facturas': ', '.join(n for n in facturas if n),
            'monto': pago.amount_signed, 'tipo': 'cobro' if pago.payment_type == 'inbound' else 'pago',
            'metodo': pago.payment_method_line_id.name or '', 'referencia': pago.memo or '',
        }

    @api.model
    def pagos_por_cruzar(self, journal_id):
        """Cobros y pagos registrados («Registrar pago» en una factura) que esperan su movimiento en este diario.

        Sin movimiento de la caja o del banco no tienen con qué cruzarse en la lista de arriba: aquí se ven y se cruzan.
        """
        _exigir_contador(self.env)
        diario = self.env['account.journal'].browse(journal_id)
        pagos = self.env['account.payment']._dcasa_esperan_su_movimiento(diarios=diario)
        return [self._pago_fila(p) for p in pagos.sorted(lambda p: (p.date, p.id), reverse=True)[:300]]

    @api.model
    def cruzar_pago(self, pago_id):
        """Crea el movimiento de la caja o del banco por lo que dice el cobro o pago y lo cruza con él.

        Es lo mismo que hacer a mano «Movimiento» + «Conciliar»: entra (o sale) el dinero de la cuenta del diario y sale
        de «Recibos/Pagos pendientes». Si el mes de la fecha del pago ya está cerrado, el movimiento lleva el primer día
        abierto (no se toca un mes cerrado).
        """
        _exigir_contador(self.env)
        Pago = self.env['account.payment']
        pago = Pago.browse(pago_id).exists()
        if not pago or pago not in Pago._dcasa_esperan_su_movimiento(diarios=pago.journal_id):
            raise UserError(self.env._('Este cobro o pago ya no está esperando su movimiento: actualiza la pantalla.'))
        empresa = pago.company_id
        if pago.currency_id != empresa.currency_id:
            raise UserError(self.env._('Este pago está en otra moneda (%s): cruza su movimiento desde el extracto.',
                                       pago.currency_id.name))
        pendientes = pago.move_id.line_ids.filtered(
            lambda ln: ln.account_id == pago.outstanding_account_id and not ln.reconciled)
        if not pendientes:
            raise UserError(self.env._('Este pago no tiene nada pendiente de cruzar.'))
        fecha = pago.date
        bloqueos = [d for d in (empresa.fiscalyear_lock_date, empresa.hard_lock_date) if d]
        if bloqueos and fecha <= max(bloqueos):
            fecha = max(bloqueos) + timedelta(days=1)
        detalle = ' · '.join(t for t in (pago.memo, pago.partner_id.name) if t) or pago.name
        linea = self.env['account.bank.statement.line'].with_company(empresa).create({
            'journal_id': pago.journal_id.id, 'date': fecha, 'amount': pago.amount_signed,
            'payment_ref': detalle, 'partner_id': pago.partner_id.id})
        linea.dcasa_conciliar(apunte_ids=pendientes.ids)
        return {'conciliado': linea.is_reconciled, 'fecha': str(fecha), 'fecha_ajustada': fecha != pago.date,
                'movimiento': linea.move_id.name}

    @api.model
    def candidatos(self, linea_id, busqueda=None):
        _exigir_contador(self.env)
        linea = self.env['account.bank.statement.line'].browse(linea_id)
        apuntes, puntaje = linea.dcasa_candidatos(busqueda=busqueda)
        return [{**self._apunte(a), 'sugerido': puntaje(a) >= 7} for a in apuntes]

    @api.model
    def cuentas_rapidas(self):
        """Cuentas para registrar un movimiento sin factura (comisiones, cargos, intereses, otros)."""
        _exigir_contador(self.env)
        cuentas = self.env['account.account'].search([
            ('company_ids', 'in', self.env.company.ids),
            ('account_type', 'in', ('expense', 'expense_other', 'income_other', 'liability_current',
                                    'asset_current', 'equity')),
        ], order='code')
        grupos = {'expense': 'Gastos', 'expense_other': 'Gastos', 'income_other': 'Otros ingresos'}
        orden = ['Gastos', 'Otros ingresos', 'Otras cuentas']
        filas = [{'id': c.id, 'nombre': c.display_name, 'tipo': c.account_type,
                  'grupo': grupos.get(c.account_type, 'Otras cuentas')} for c in cuentas]
        return [{'grupo': g, 'cuentas': [f for f in filas if f['grupo'] == g]}
                for g in orden if any(f['grupo'] == g for f in filas)]

    @api.model
    def conciliar(self, linea_id, apunte_ids=(), cuenta_id=None, etiqueta=None):
        _exigir_contador(self.env)
        linea = self.env['account.bank.statement.line'].browse(linea_id)
        linea.dcasa_conciliar(apunte_ids=apunte_ids, cuenta_id=cuenta_id, etiqueta=etiqueta)
        return {'conciliado': linea.is_reconciled}

    @api.model
    def automatico(self, journal_id):
        _exigir_contador(self.env)
        lineas = self.env['account.bank.statement.line'].search(
            [('journal_id', '=', journal_id), ('is_reconciled', '=', False)])
        return len(lineas.dcasa_conciliar_automatico())

    @api.model
    def reglas(self, linea_id):
        """Reglas de conciliación que aplican al movimiento (para ofrecerlas con un clic)."""
        _exigir_contador(self.env)
        linea = self.env['account.bank.statement.line'].browse(linea_id)
        return [{'id': r.id, 'nombre': r.name, 'automatica': r.trigger == 'auto_reconcile',
                 'tercero': r.mapped_partner_id.display_name or '',
                 'cuentas': ', '.join(r.line_ids.account_id.mapped('display_name')),
                 'con_impuestos': bool(r.line_ids.tax_ids)}
                for r in linea._dcasa_reglas()]

    @api.model
    def aplicar_regla(self, linea_id, regla_id):
        _exigir_contador(self.env)
        linea = self.env['account.bank.statement.line'].browse(linea_id)
        regla = self.env['account.reconcile.model'].browse(regla_id)
        if regla not in linea._dcasa_reglas():
            raise UserError(self.env._('Esa regla no aplica a este movimiento.'))
        linea.dcasa_aplicar_regla(regla)
        return {'conciliado': linea.is_reconciled}

    @api.model
    def deshacer(self, linea_id):
        _exigir_contador(self.env)
        self.env['account.bank.statement.line'].browse(linea_id).action_undo_reconciliation()
        return True


# ---------------------------------------------------------------------------
# Lectura de extractos (CSV)
# ---------------------------------------------------------------------------

_FORMATOS_FECHA = ('%d/%m/%Y', '%d/%m/%y', '%Y-%m-%d', '%d-%m-%Y', '%m/%d/%Y', '%Y%m%d', '%d/%b/%Y')


def leer_fecha(texto, formato=None):
    """Fecha de un extracto. Con ``formato`` (strptime) solo se prueba ese; si no, los comunes.

    Acepta también fecha y hora («15/03/2030 10:22», «2030-03-15T10:22:00»): la hora se descarta.
    """
    from datetime import datetime
    texto = (texto or '').strip()
    candidatos = [texto, re.split(r'[ T]', texto, maxsplit=1)[0]] if texto else []
    for valor in candidatos:
        for f in (formato,) if formato else _FORMATOS_FECHA:
            try:
                return datetime.strptime(valor, f).date()
            except ValueError:
                continue
    raise ValueError(texto)


def leer_monto(texto, decimal=None):
    """'1,234.56' · '1.234,56' · '(45.00)' · '-45' · '$ 45.00' · '45.00-' → número.

    ``decimal`` (',' o '.') fuerza el separador decimal; sin él se deduce.
    """
    texto = (texto or '').strip().replace('$', '').replace('B/.', '').replace('USD', '').replace(' ', '')
    texto = texto.replace('\xa0', '')
    if not texto:
        return 0.0
    negativo = (texto.startswith('(') and texto.endswith(')')) or texto.startswith('-') or texto.endswith('-')
    texto = texto.strip('()-+')
    if decimal == ',' or (decimal is None and re.search(r',\d{1,2}$', texto)):  # coma decimal
        texto = texto.replace('.', '').replace(',', '.')
    else:
        texto = texto.replace(',', '')
    valor = float(texto)
    return -valor if negativo else valor

