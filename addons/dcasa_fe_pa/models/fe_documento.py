"""El documento electrónico de una factura y su histórico inmutable de intentos.

Un ``dcasa.fe.documento`` por factura o nota de crédito publicada con la FE encendida. Sus
datos fiscales (número, punto, tipo, CUFE autorizado) no se reescriben y el documento no se
borra; cada conversación con el PAC queda en ``dcasa.fe.intento``, que tampoco se edita ni
se borra. Una corrección es una nota de crédito o una anulación registrada, nunca un borrado.

Estados::

    borrador ──► por_enviar ──► enviado (el PAC lo recibió, en proceso) ──► autorizado ──► anulado
                    │  ▲             │
                    │  └─ rechazado ◄┘ (se corrige la factura y se regenera con el mismo número)
                    └──► contingencia (sin PAC tras N intentos o modo contingencia) ──► autorizado
"""
import logging
import secrets
from datetime import timedelta

import psycopg2.errors
from markupsafe import escape

from odoo import api, fields, models, modules
from odoo.exceptions import AccessError, UserError
from odoo.tools import mute_logger

from . import catalogos as C
from . import generador
from . import pac as P

ESTADOS = [
    ('borrador', 'Borrador'),
    ('por_enviar', 'Por enviar'),
    ('enviado', 'Enviado (en proceso)'),
    ('autorizado', 'Autorizado'),
    ('rechazado', 'Rechazado'),
    ('anulado', 'Anulado'),
    ('contingencia', 'Contingencia'),
]
PENDIENTES = ('por_enviar', 'contingencia')
GRUPO_FACTURACION = 'account.group_account_invoice'
# Campos que identifican el documento ante la DGI: una vez puestos no cambian.
INMUTABLES = ('move_id', 'company_id', 'tipo_documento', 'punto', 'numero')
# Antes de tomar número DGI el documento nunca existió ante la DGI: su tipo y su punto todavía se corrigen al regenerar
# (una nota de crédito nacida mientras la original no estaba autorizada pasa de «genérica» a «referida»).
INMUTABLES_SIN_NUMERO = ('move_id', 'company_id')
# Lo único que se escribe en un documento autorizado: su anulación.
EDITABLES_AUTORIZADO = {'estado', 'fecha_anulacion', 'motivo_anulacion', 'error'}
ESPERA_MAXIMA_MIN = 120
ESPERA_CONTINGENCIA_MIN = 60
# Una factura de contado publicada sin pago espera este rato antes de ir a la DGI: el cobro suele registrarse justo
# después de publicar, y así sale con su forma de pago de verdad (Yappy, tarjeta...) y no con la de por defecto.
GRACIA_SIN_PAGO_MIN = 10
PARAM_GRACIA_SIN_PAGO = 'dcasa_fe_pa.minutos_gracia_sin_pago'
# La cola deja de tomar documentos cuando a su vuelta le quedan menos de estos segundos (una llamada al PAC tarda
# hasta 70): lo que falte sigue en la siguiente, que se pide enseguida.
MARGEN_CRON_S = 90
# Un documento que lleva más que esto por enviar o enviado sin autorizarse pide que alguien lo mire.
HORAS_ATASCADO = 1
# Lo que devuelve ``_procesar``.
HECHO, OCUPADO, OTRO_AMBIENTE, NADA = 'hecho', 'ocupado', 'otro_ambiente', 'nada'

_logger = logging.getLogger(__name__)


class DcasaFeDocumento(models.Model):
    _name = 'dcasa.fe.documento'
    _description = 'Documento electrónico (DGI)'
    _order = 'id desc'
    _rec_name = 'name'

    name = fields.Char(string='Documento', compute='_compute_name', store=True)
    move_id = fields.Many2one('account.move', string='Factura', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', string='Empresa', required=True, index=True)
    partner_id = fields.Many2one(related='move_id.partner_id', string='Cliente')
    estado = fields.Selection(ESTADOS, string='Estado', default='borrador', required=True, index=True)
    tipo_documento = fields.Selection(C.TIPOS_DOCUMENTO, string='Tipo de documento', required=True)
    tipo_emision = fields.Selection(C.TIPOS_EMISION, string='Tipo de emisión', default=C.EMISION_NORMAL)
    ambiente = fields.Selection(C.AMBIENTES, string='Ambiente')
    punto = fields.Char(string='Punto de facturación', size=3)
    numero = fields.Char(string='Número DGI', size=10, index=True)
    seguridad = fields.Char(string='Código de seguridad', size=9, groups='account.group_account_manager')
    fecha_emision = fields.Datetime(string='Emitido')
    cufe = fields.Char(string='CUFE', size=66, index=True)
    qr = fields.Char(string='Contenido del QR')
    protocolo = fields.Char(string='Protocolo de autorización')
    fecha_autorizacion = fields.Datetime(string='Autorizado el')
    pac_id = fields.Char(string='Id en el PAC',
                         help='El identificador del documento en el PAC (Factura Fácil: su UUID).')
    cafe_url = fields.Char(string='CAFE del PAC', help='Dirección del PDF oficial (CAFE) que generó el PAC.')
    payload = fields.Text(string='Documento (XML)')
    validacion_xsd = fields.Selection(
        [('sin_xsd', 'Sin XSD oficial cargado'), ('valido', 'Válido según XSD'), ('invalido', 'No valida')],
        string='Validación XSD')
    respuesta = fields.Text(string='Última respuesta del PAC')
    error = fields.Text(string='Error')
    intentos = fields.Integer(string='Fallos de comunicación seguidos', default=0)
    proximo_intento = fields.Datetime(string='Próximo intento', index=True)
    contingencia_inicio = fields.Datetime(string='Contingencia desde')
    contingencia_motivo = fields.Char(string='Motivo de la contingencia')
    contingencia_vencida = fields.Boolean(
        string='Contingencia pasada de plazo', compute='_compute_contingencia_vencida',
        help=f'Lleva más de {C.HORAS_AVISO_CONTINGENCIA} h en contingencia sin autorizarse '
             '(plazo SEGÚN FUENTE SECUNDARIA: confírmalo con el PAC).')
    referencia_id = fields.Many2one('dcasa.fe.documento', string='FE que corrige', ondelete='restrict')
    adaptador = fields.Char(string='PAC usado')
    fecha_anulacion = fields.Datetime(string='Anulado el')
    motivo_anulacion = fields.Char(string='Motivo de la anulación')
    intento_ids = fields.One2many('dcasa.fe.intento', 'documento_id', string='Intentos')

    _numero_unico = models.Constraint(
        'UNIQUE(company_id, punto, tipo_documento, numero)',
        'Ese número DGI ya existe en este punto de facturación.')
    _una_por_factura = models.Constraint('UNIQUE(move_id)', 'La factura ya tiene su documento electrónico.')

    @api.depends('tipo_documento', 'punto', 'numero', 'move_id.name')
    def _compute_name(self):
        for doc in self:
            doc.name = f'FE {doc.tipo_documento or ""}-{doc.punto or ""}-{doc.numero or ""} ({doc.move_id.name or ""})'

    @api.depends('estado', 'contingencia_inicio')
    def _compute_contingencia_vencida(self):
        limite = fields.Datetime.now() - timedelta(hours=C.HORAS_AVISO_CONTINGENCIA)
        for doc in self:
            doc.contingencia_vencida = bool(
                doc.estado == 'contingencia' and doc.contingencia_inicio and doc.contingencia_inicio < limite)

    # ------------------------------------------------------------------
    # Inmutabilidad
    # ------------------------------------------------------------------

    def write(self, vals):
        for doc in self:
            inmutables = INMUTABLES if doc.numero else INMUTABLES_SIN_NUMERO
            if any(campo in vals and doc._valor(campo) and doc._valor(campo) != vals[campo] for campo in inmutables):
                raise UserError(self.env._('El número, punto, tipo y factura de un documento electrónico no cambian.'))
            if doc.estado == 'anulado':
                raise UserError(self.env._('Un documento electrónico anulado ya no se modifica.'))
            if doc.estado == 'autorizado' and set(vals) - EDITABLES_AUTORIZADO:
                raise UserError(self.env._('Un documento autorizado por la DGI no se modifica: '
                                           'se corrige con una nota de crédito o se anula.'))
        return super().write(vals)

    def _valor(self, campo):
        valor = self[campo]
        return valor.id if isinstance(valor, models.BaseModel) else valor

    def unlink(self):
        raise UserError(self.env._('Los documentos electrónicos no se borran: se anulan o se corrigen '
                                   'con una nota de crédito.'))

    # ------------------------------------------------------------------
    # Botones (comprueban el grupo ANTES de trabajar con sudo)
    # ------------------------------------------------------------------

    def _exigir_facturacion(self):
        if not self.env.user.has_group(GRUPO_FACTURACION):
            raise AccessError(self.env._('Solo Facturación puede enviar o corregir documentos electrónicos.'))

    def action_procesar(self):
        """Botón «Enviar / consultar ahora»."""
        self._exigir_facturacion()
        for doc in self.sudo():
            resultado = doc._procesar()
            if resultado == OCUPADO and len(self) == 1:
                raise UserError(self.env._('Este documento ya se está enviando a la DGI en este momento: vuelve a '
                                           'mirarlo en un minuto (no se manda dos veces).'))
            if resultado == OTRO_AMBIENTE and len(self) == 1:
                raise UserError(self.env._('Este documento es del ambiente de PRUEBAS y la empresa ya está en otro '
                                           'ambiente: no se manda. Si era una prueba, cancela su factura.'))
        return True

    def action_reintentar(self):
        """Botón de un rechazado: vuelve a generar con los datos corregidos (mismo número) y lo encola."""
        self._exigir_facturacion()
        for doc in self.sudo():
            if doc.estado not in ('rechazado', 'borrador'):
                raise UserError(self.env._('Solo se regenera un documento rechazado o en borrador.'))
            problemas = doc.move_id._l10n_pa_fe_problemas()
            if problemas:
                raise UserError(self.env._('Todavía falta corregir en la factura %(f)s:\n- %(lista)s',
                                           f=doc.move_id.name, lista='\n- '.join(problemas)))
            doc._regenerar(self.env._('Regenerado tras corregir los datos.'))
        return True

    def action_anular(self):
        """Abre el asistente de anulación (el asistente comprueba el grupo)."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': 'dcasa.fe.anular.wizard', 'view_mode': 'form',
            'target': 'new', 'name': self.env._('Anular factura electrónica'),
            'context': {'default_documento_id': self.id},
        }

    # ------------------------------------------------------------------
    # Servicio (privado; se llama ya con sudo)
    # ------------------------------------------------------------------

    @api.model
    def _crear_para(self, move):
        """Crea (o regenera, si fue rechazado) el documento de una factura recién publicada. Nunca hace fallar la
        publicación: si faltan datos o el documento no se puede armar, nace «Rechazado» con el motivo y una nota en la
        factura (``_regenerar``)."""
        existente = self.sudo().search([('move_id', '=', move.id)], limit=1)
        if existente:
            if existente.estado in ('rechazado', 'borrador'):
                existente._regenerar(self.env._('Regenerado al volver a publicar.'))
            return existente
        tipo, referencia = move._l10n_pa_fe_tipo_documento()
        doc = self.sudo().create({
            'move_id': move.id, 'company_id': move.company_id.id, 'tipo_documento': tipo,
            'punto': move.journal_id.l10n_pa_fe_punto, 'referencia_id': referencia.id,
        })
        doc._regenerar(self.env._('Documento generado.'))
        return doc

    def _regenerar(self, nota):
        """Toma el número DGI (si aún no tiene) y arma el documento; si la factura tiene problemas o el armado falla,
        lo deja rechazado con el motivo, sin gastar número. Un rechazado nunca existió ante la DGI: se emite con la
        fecha de ahora, no con la del primer intento."""
        self.ensure_one()
        if self._de_otro_ambiente():
            # Una factura de PRUEBA rechazada no se vuelve una factura de verdad (cobrada) al cambiar a producción.
            return self._rechazar('generar', self.env._(
                'Este documento se hizo en el ambiente de PRUEBAS y la empresa ya está en otro ambiente: no se '
                'regenera. Si era una prueba, cancela su factura.'))
        problemas = self.move_id._l10n_pa_fe_problemas()
        if problemas:
            return self._rechazar('generar', self.env._(
                'Falta corregir en la factura antes de emitirla:\n- %s', '\n- '.join(problemas)))
        try:
            with self.env.cr.savepoint():
                if not self.numero:
                    tipo, referencia = self.move_id._l10n_pa_fe_tipo_documento()
                    self.write({'tipo_documento': tipo, 'referencia_id': referencia.id,
                                'punto': self.move_id.journal_id.l10n_pa_fe_punto})
                    self.numero = self.move_id.journal_id._l10n_pa_fe_siguiente_numero(self.tipo_documento)
                if self.estado in ('rechazado', 'borrador') and self.tipo_emision != C.EMISION_CONTINGENCIA:
                    self.fecha_emision = False
                self._generar()
        except Exception as error:  # noqa: BLE001 — un dato raro no frena la publicación ni el cobro
            _logger.exception('FE: no se pudo armar el documento de la factura %s', self.move_id.id)
            return self._rechazar('generar', self.env._('No se pudo armar el documento electrónico: %s', error))
        self._registrar('generar', 'ok', nota)
        if self.estado == 'rechazado':
            self._avisar_en_factura()
        elif self.estado in PENDIENTES:
            # Que la cola lo mande en cuanto se confirme la transacción, sin esperar su vuelta de 5 minutos: el
            # comprobante (WhatsApp y correo) espera la autorización (``account.move._dcasa_fe_retenido``).
            cola = self.env.ref('dcasa_fe_pa.ir_cron_fe_cola', raise_if_not_found=False)
            if cola:
                cola.sudo()._trigger()
        return True

    def _rechazar(self, operacion, motivo):
        self.write({'estado': 'rechazado', 'error': motivo, 'proximo_intento': False})
        self._registrar(operacion, P.RECHAZADO, motivo)
        self._avisar_en_factura()
        return False

    def _avisar_en_factura(self):
        """Nota en la factura: un rechazo no se queda escondido en el panel de la FE."""
        self.move_id.sudo().message_post(body=escape(self.env._(
            'La factura electrónica (DGI) quedó RECHAZADA: %s\nCorrígelo y usa «Regenerar» en su documento '
            'electrónico (Contabilidad › Factura electrónica).', self.error or '')),
            message_type='comment', subtype_xmlid='mail.mt_note')

    def _generar(self):
        """Arma el XML, el CUFE y lo deja listo para enviar (o en contingencia)."""
        self.ensure_one()
        company = self.company_id
        en_contingencia = company.l10n_pa_fe_contingencia or self.estado == 'contingencia'
        valores = {
            'ambiente': company.l10n_pa_fe_ambiente,
            'seguridad': str(secrets.randbelow(900_000_000) + 100_000_000),
            'fecha_emision': self.fecha_emision or fields.Datetime.now(),
            'tipo_emision': C.EMISION_CONTINGENCIA if en_contingencia else C.EMISION_NORMAL,
            'estado': 'contingencia' if en_contingencia else 'por_enviar',
            'error': False, 'intentos': 0, 'proximo_intento': False,
            'adaptador': company.l10n_pa_fe_adaptador,
        }
        if en_contingencia and not self.contingencia_inicio:
            valores['contingencia_inicio'] = company.l10n_pa_fe_contingencia_inicio or fields.Datetime.now()
            valores['contingencia_motivo'] = company.l10n_pa_fe_contingencia_motivo or self.env._(
                'Sin comunicación con el proveedor autorizado (PAC).')
        self.write(valores)
        datos = self.move_id._l10n_pa_fe_datos(self)
        xml = generador.generar_xml(datos)
        errores_xsd = generador.validar_xsd(xml)
        self.write({
            'cufe': datos['cufe'], 'payload': xml.decode(),
            'validacion_xsd': 'sin_xsd' if errores_xsd is None else ('invalido' if errores_xsd else 'valido'),
        })
        if errores_xsd:
            self.write({'estado': 'rechazado', 'error': self.env._('No valida contra el XSD de la DGI:\n%s',
                                                                   '\n'.join(errores_xsd[:20]))})

    def _cufe_propio(self):
        """¿El CUFE que armó Odoo es el que tendrá ante la DGI? (Ver ``dcasa.fe.pac._cufe_propio``.)"""
        self.ensure_one()
        modelo = f'dcasa.fe.pac.{self.adaptador or self.company_id.l10n_pa_fe_adaptador}'
        return modelo not in self.env or self.env[modelo]._cufe_propio()

    def _pac(self):
        nombre = self.company_id.l10n_pa_fe_adaptador
        if not nombre:
            raise UserError(self.env._('No hay PAC configurado.'))
        return self.env[f'dcasa.fe.pac.{nombre}'].sudo()

    def _de_otro_ambiente(self):
        """¿Se hizo en un ambiente DGI distinto del que tiene hoy la empresa? (Pruebas → producción: las credenciales
        ya son las otras y ese documento nunca debe salir con ellas.)"""
        self.ensure_one()
        return bool(self.ambiente and self.ambiente != self.company_id.l10n_pa_fe_ambiente)

    def _tomar_turno(self):
        """Bloquea la fila del documento (``FOR UPDATE NOWAIT``) para que la cola y el botón «Enviar a la DGI ahora» (o
        una pantalla abierta dos veces, o un reintento por mala señal) no llamen al PAC dos veces a la vez. False si
        otro proceso lo tiene o lo acaba de cambiar: ese proceso se encarga."""
        self.ensure_one()
        try:
            with mute_logger('odoo.sql_db'), self.env.cr.savepoint():
                self.env.cr.execute('SELECT estado FROM dcasa_fe_documento WHERE id = %s FOR UPDATE NOWAIT',
                                    [self.id])
                fila = self.env.cr.fetchone()
        except (psycopg2.errors.LockNotAvailable, psycopg2.errors.SerializationFailure):
            return False
        self.invalidate_recordset(['estado'])
        return bool(fila)

    def _procesar(self):
        """Un paso de la cola: envía lo pendiente o consulta lo que está en proceso. Nunca dos a la vez
        (``_tomar_turno``) ni con las credenciales de otro ambiente (``_de_otro_ambiente``).

        Regla: la llamada al PAC va en una transacción DISTINTA de la que tomó el número DGI (el número se confirma al
        publicar; la cola manda después). Si fueran juntas y la transacción se deshiciera, el número volvería a la
        secuencia con la factura ya emitida en el PAC y otra factura lo recibiría."""
        self.ensure_one()
        if self.estado not in PENDIENTES + ('enviado',):
            return NADA
        if self._de_otro_ambiente():
            return OTRO_AMBIENTE
        if not self._tomar_turno():
            return OCUPADO
        if self.estado in PENDIENTES:
            self._aplicar('enviar', self._llamar(lambda pac: pac._enviar(self)))
        elif self.estado == 'enviado':
            self._aplicar('consultar', self._llamar(lambda pac: pac._consultar(self)))
        return HECHO

    def _llamar(self, operacion):
        """Llama al PAC; cualquier excepción del adaptador se trata como falla de comunicación."""
        try:
            return operacion(self._pac())
        except UserError:
            raise
        except Exception as error:  # noqa: BLE001 — un PAC caído no tumba la cola
            return {'resultado': P.ERROR_COMUNICACION, 'mensaje': f'{type(error).__name__}: {error}'}

    def _aplicar(self, operacion, respuesta):
        resultado = respuesta.get('resultado')
        mensaje = respuesta.get('mensaje') or ''
        self._registrar(operacion, resultado, mensaje, respuesta.get('respuesta'))
        valores = {'respuesta': respuesta.get('respuesta') or mensaje}
        if resultado == P.AUTORIZADO:
            valores.update({
                'estado': 'autorizado', 'error': False, 'intentos': 0, 'proximo_intento': False,
                'cufe': respuesta.get('cufe') or self.cufe, 'qr': respuesta.get('qr'),
                'protocolo': respuesta.get('protocolo'),
                'fecha_autorizacion': respuesta.get('fecha') or fields.Datetime.now(),
                'pac_id': respuesta.get('pac_id') or self.pac_id,
                'cafe_url': respuesta.get('cafe_url') or self.cafe_url,
            })
        elif resultado == P.RECIBIDO:
            valores.update({'estado': 'enviado', 'error': False, 'intentos': 0,
                            'proximo_intento': fields.Datetime.now() + timedelta(minutes=5)})
        elif resultado == P.RECHAZADO:
            valores.update({'estado': 'rechazado', 'error': mensaje, 'proximo_intento': False})
        else:
            valores.update(self._valores_fallo(mensaje))
        self.write(valores)
        if resultado == P.RECHAZADO:
            self._avisar_en_factura()
        if valores.get('estado') == 'contingencia' and self.tipo_emision != C.EMISION_CONTINGENCIA:
            # Nunca se autorizó: se vuelve a emitir como contingencia (cambia iTpEmis y, con él, el CUFE).
            self._generar()
            self.write({'proximo_intento': valores['proximo_intento'], 'error': mensaje})
            self._registrar('generar', 'ok', self.env._('Regenerado para emisión en contingencia.'))

    def _valores_fallo(self, mensaje):
        """Falla de comunicación: espera creciente; tras N fallos seguidos, contingencia."""
        intentos = self.intentos + 1
        ahora = fields.Datetime.now()
        if self.estado == 'contingencia' or intentos >= max(self.company_id.l10n_pa_fe_reintentos, 1):
            return {'estado': 'contingencia', 'intentos': intentos, 'error': mensaje,
                    'contingencia_inicio': self.contingencia_inicio or ahora,
                    'contingencia_motivo': self.contingencia_motivo or self.env._(
                        'Sin comunicación con el proveedor autorizado (PAC): %s', mensaje)[:C.MOTIVO_MAX],
                    'proximo_intento': ahora + timedelta(minutes=ESPERA_CONTINGENCIA_MIN)}
        espera = min(5 * 2 ** (intentos - 1), ESPERA_MAXIMA_MIN)
        return {'intentos': intentos, 'error': mensaje, 'proximo_intento': ahora + timedelta(minutes=espera)}

    def _anular_en_pac(self, motivo):
        self.ensure_one()
        if self.estado != 'autorizado':
            raise UserError(self.env._('Solo se anula un documento autorizado por la DGI.'))
        if not self._tomar_turno():
            raise UserError(self.env._('Este documento se está enviando o anulando en este momento: vuelve a '
                                       'intentarlo en un minuto.'))
        respuesta = self._llamar(lambda pac: pac._anular(self, motivo))
        self._registrar('anular', respuesta.get('resultado'), respuesta.get('mensaje') or '',
                        respuesta.get('respuesta'))
        if respuesta.get('resultado') == P.ERROR_COMUNICACION:
            # Mala señal o el PAC tardó: la anulación pudo quedar registrada aunque no llegó la respuesta.
            raise UserError(self.env._(
                'No llegó una respuesta clara de Factura Fácil (%s). Puede que la anulación SÍ haya quedado: revísala '
                'en el panel de Factura Fácil antes de intentarla otra vez.', respuesta.get('mensaje') or ''))
        if respuesta.get('resultado') != P.ANULADO:
            raise UserError(self.env._('El PAC no registró la anulación: %s', respuesta.get('mensaje') or ''))
        self.write({'estado': 'anulado', 'motivo_anulacion': motivo,
                    'fecha_anulacion': respuesta.get('fecha') or fields.Datetime.now()})

    def _registrar(self, operacion, resultado, mensaje, respuesta=None):
        self.env['dcasa.fe.intento'].sudo().create({
            'documento_id': self.id, 'operacion': operacion, 'resultado': resultado or 'desconocido',
            'mensaje': mensaje, 'respuesta': respuesta, 'cufe': self.cufe, 'estado': self.estado,
        })

    @api.model
    def _cron_procesar(self, limite=50):
        """Cola: lo pendiente cuyo turno llegó, en orden de llegada. Solo empresas con la FE operando."""
        ahora = fields.Datetime.now()
        companias = self.env['res.company'].sudo().search([('l10n_pa_fe_activo', '=', True),
                                                           ('l10n_pa_fe_adaptador', '!=', False)])
        if not companias:
            return
        docs = self.sudo().search([
            ('company_id', 'in', companias.ids), ('estado', 'in', PENDIENTES + ('enviado',)),
            '|', ('proximo_intento', '=', False), ('proximo_intento', '<=', ahora),
        ], order='id', limit=limite)
        en_prueba = modules.module.current_test
        Cron = self.env['ir.cron']
        for doc in docs:
            if doc._de_otro_ambiente() or doc._esperar_el_pago(ahora):
                continue
            try:
                with self.env.cr.savepoint():
                    doc._procesar()
            except Exception as error:  # noqa: BLE001 — un documento raro no frena a los demás
                _logger.exception('FE: falló el paso de la cola del documento %s', doc.id)
                with self.env.cr.savepoint():
                    doc._aplicar('enviar', {'resultado': P.ERROR_COMUNICACION,
                                            'mensaje': f'{type(error).__name__}: {error}'})
            # Cada documento queda confirmado aparte: si el cron se corta, lo ya autorizado no se pierde.
            if not en_prueba and Cron._commit_progress(1) < MARGEN_CRON_S:
                self.env.ref('dcasa_fe_pa.ir_cron_fe_cola').sudo()._trigger()
                return
        if len(docs) == limite:
            self.env.ref('dcasa_fe_pa.ir_cron_fe_cola').sudo()._trigger()

    def _esperar_el_pago(self, ahora):
        """Factura de contado recién publicada y sin pago: espera ``GRACIA_SIN_PAGO_MIN`` (parámetro
        ``PARAM_GRACIA_SIN_PAGO``) a que se registre el cobro. El botón «Enviar a la DGI ahora» no espera."""
        move = self.move_id
        try:
            minutos = int(self.env['ir.config_parameter'].sudo().get_param(PARAM_GRACIA_SIN_PAGO, GRACIA_SIN_PAGO_MIN))
        except ValueError:
            minutos = GRACIA_SIN_PAGO_MIN
        limite = self.create_date + timedelta(minutes=minutos)
        a_plazo = bool(move.invoice_date_due and move.invoice_date and move.invoice_date_due > move.invoice_date)
        if (minutos <= 0 or limite <= ahora or a_plazo or self.estado != 'por_enviar'
                or move.move_type != 'out_invoice' or move.payment_state != 'not_paid'):
            return False
        return True   # sin tocar ``proximo_intento``: en cuanto se registre el pago, la siguiente vuelta lo manda


    @api.model
    def _resumen(self, dias=30):
        """Solo lectura (Brian y tablero): conteo por estado y lo que pide atención. Corre como el usuario."""
        docs = self.search([('create_date', '>=', fields.Datetime.now() - timedelta(days=dias))])
        conteo = dict.fromkeys((codigo for codigo, _etiqueta in ESTADOS), 0)
        for doc in docs:
            conteo[doc.estado] += 1
        atascado = fields.Datetime.now() - timedelta(hours=HORAS_ATASCADO)
        atencion = docs.filtered(lambda d: d.estado == 'rechazado' or d.contingencia_vencida or (
            d.estado in ('por_enviar', 'enviado') and d.create_date < atascado) or (
            d.estado in PENDIENTES + ('enviado',) and d._de_otro_ambiente()))
        return {'conteo': conteo, 'atencion': atencion}


class DcasaFeIntento(models.Model):
    """Histórico de cada operación con el PAC. Solo se agrega: no se edita ni se borra."""
    _name = 'dcasa.fe.intento'
    _description = 'Intento con el PAC (histórico)'
    _order = 'id desc'

    documento_id = fields.Many2one('dcasa.fe.documento', required=True, ondelete='restrict', index=True)
    move_id = fields.Many2one(related='documento_id.move_id', string='Factura')
    fecha = fields.Datetime(default=fields.Datetime.now, required=True)
    usuario_id = fields.Many2one('res.users', string='Usuario', default=lambda self: self.env.user)
    operacion = fields.Selection([('generar', 'Generar'), ('enviar', 'Enviar'), ('consultar', 'Consultar'),
                                  ('anular', 'Anular')], required=True)
    resultado = fields.Char(required=True)
    estado = fields.Char(string='Estado antes')
    cufe = fields.Char(string='CUFE')
    mensaje = fields.Text()
    respuesta = fields.Text()

    def write(self, vals):
        raise UserError(self.env._('El histórico de la factura electrónica no se edita.'))

    def unlink(self):
        raise UserError(self.env._('El histórico de la factura electrónica no se borra.'))
