"""Lo que se guarda de «Entrar con Google»: los frenos (intentos por celular, por conexión y por cuenta de Google), el
código de un solo uso (solo su sello) y el registro de quién ligó qué, cuándo y desde dónde.

Ninguno de los tres se llama por RPC (no tienen permisos para nadie fuera del sistema y todos sus métodos son privados).
"""
import calendar
import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import consteq
from odoo.tools.misc import hmac as firmar

from . import reglas as R

_logger = logging.getLogger(__name__)


def sello_de(env, alcance, valor):
    """Un sello corto y estable de un dato (celular, conexión, cuenta de Google) para llevar cuentas sin guardar el
    dato."""
    return firmar(env(su=True), f'dcasa_google.{alcance}', str(valor))[:32]


class DcasaGoogleFreno(models.Model):
    """Un intento que cuenta contra los topes. La llave es un sello (nunca el celular ni la conexión en claro) y se
    anota IGUAL exista o no el celular: si el freno solo corriera para los celulares de verdad, delataría quién es
    cliente."""
    _name = 'dcasa.google.freno'
    _description = 'Freno de intentos de «Entrar con Google»'

    clave = fields.Char(required=True, index=True)
    accion = fields.Char(required=True)   # 'pedir' (un código) o 'error' (un código equivocado)
    momento = fields.Datetime(required=True, default=fields.Datetime.now, index=True)

    @api.model
    def _clave(self, tipo, valor):
        return f'{tipo}:{sello_de(self.env, "freno", f"{tipo}|{valor}")}'

    @api.model
    def _anotar(self, claves, accion, ahora):
        self.sudo().create([{'clave': clave, 'accion': accion, 'momento': ahora} for clave in claves])

    @api.model
    def _cuenta(self, clave, accion, desde):
        return self.sudo().search_count([('clave', '=', clave), ('accion', '=', accion), ('momento', '>=', desde)])

    @api.model
    def _tope_de_pedidos(self, ahora, **claves):
        """¿Alguna llave ya pidió tantos códigos en la última hora como su tope? ``claves``: ``celular=(clave,
        tope)``…"""
        hace_una_hora = ahora - timedelta(hours=1)
        return any(self._cuenta(clave, 'pedir', hace_una_hora) >= tope for clave, tope in claves.values())

    @api.model
    def _espera_por_errores(self, claves, ahora):
        """Los segundos que todavía hay que esperar por equivocarse con el código (0 si ninguno). La espera crece
        con los
        errores de las últimas 24 horas (``reglas.ESCALONES_DE_ESPERA``) y se cuenta desde el último."""
        desde = ahora - timedelta(hours=R.HORAS_DE_MEMORIA)
        falta = 0
        for clave in claves:
            filas = self.sudo().search([('clave', '=', clave), ('accion', '=', 'error'), ('momento', '>=', desde)],
                                       order='momento desc')
            minutos = R.minutos_de_espera(len(filas))
            if minutos and filas:
                fin = filas[0].momento + timedelta(minutes=minutos)
                falta = max(falta, int((fin - ahora).total_seconds()))
        return max(0, falta)

    @api.model
    def _cron_limpiar(self):
        """Borra lo viejo (frenos y códigos de hace más de dos días): ya no cuenta para nada."""
        antes = fields.Datetime.now() - timedelta(days=2)
        self.sudo().search([('momento', '<', antes)]).unlink()
        self.env['dcasa.google.codigo'].sudo().search([('vence', '<', antes)]).unlink()
        return True


class DcasaGoogleCodigo(models.Model):
    """El código de un solo uso para ligar (o cambiar) el Google de una ficha. Solo se guarda su sello: ni el código ni
    nada con que se pueda adivinar. Vence a los 10 minutos, sirve una vez y deja de servir al quinto error."""
    _name = 'dcasa.google.codigo'
    _description = 'Código de un solo uso para ligar Google'
    _order = 'id desc'

    partner_id = fields.Many2one('res.partner', string='Ficha', required=True, index=True, ondelete='cascade')
    proposito = fields.Selection(R.PROPOSITOS, required=True)
    canal = fields.Selection(R.CANALES, required=True)
    # Atado a la cuenta de Google que lo pidió (sello): con otra cuenta no sirve. Vacío en el de mostrador: la vendedora
    # lo genera antes de que se sepa qué cuenta de Google va a usar el cliente.
    google_sello = fields.Char()
    creado_por_id = fields.Many2one('res.users', string='Lo generó', ondelete='set null')
    huella = fields.Char()
    emitido = fields.Datetime(required=True)
    vence = fields.Datetime(required=True, index=True)
    intentos = fields.Integer(default=0)
    usado_en = fields.Datetime()

    def _sello(self, codigo):
        """El sello (HMAC-SHA256 con la llave de la base y la pimienta del PIN, que vive fuera de la base) de ESTE
        código,
        atado a la ficha, al propósito, al Google y a la hora en que vence."""
        self.ensure_one()
        return firmar(self.env(su=True), 'dcasa_google.codigo', (
            self.id, self.partner_id.id, self.proposito, self.google_sello or '',
            calendar.timegm(self.vence.utctimetuple()), str(codigo),
            self.env['res.partner']._dcasa_pimienta()))

    @api.model
    def _emitir(self, ficha, proposito, canal, google_sello='', creado_por=None, ahora=None):
        """Crea el código de la ficha (y mata el que hubiera) y lo devuelve: es lo ÚNICO que sirve para usarlo y no se
        guarda en ningún sitio."""
        ahora = (ahora or fields.Datetime.now()).replace(microsecond=0)
        self._matar_los_vivos(ficha, ahora)
        codigo = R.nuevo_codigo()
        registro = self.sudo().create({
            'partner_id': ficha.id, 'proposito': proposito, 'canal': canal, 'google_sello': google_sello or False,
            'creado_por_id': creado_por.id if creado_por else False, 'emitido': ahora,
            'vence': ahora + R.dentro_de(R.MINUTOS_CODIGO)})
        registro.huella = registro._sello(codigo)
        return codigo

    @api.model
    def _vivo(self, ficha, ahora):
        """El código sin usar y sin vencer de la ficha, o vacío."""
        return self.sudo().search([('partner_id', '=', ficha.id), ('usado_en', '=', False), ('vence', '>=', ahora)],
                                  order='id desc', limit=1)

    @api.model
    def _matar_los_vivos(self, ficha, ahora):
        self.sudo().search([('partner_id', '=', ficha.id), ('usado_en', '=', False), ('vence', '>=', ahora)]).write(
            {'usado_en': ahora})

    @api.model
    def _salieron_en_la_ultima_hora(self, ahora):
        """Cuántos códigos por correo salieron en la última hora en todo el sitio."""
        return self.sudo().search_count([('canal', '=', 'correo'), ('emitido', '>', ahora - timedelta(hours=1))])

    @api.model
    def _emitido_hace_menos_de(self, ficha, segundos, ahora):
        """¿Ya se le emitió un código a esta ficha hace menos de ``segundos``? (Cuenta también los que ya se gastaron o
        murieron: pedir otro seguido no vale.)"""
        return bool(self.sudo().search_count([('partner_id', '=', ficha.id),
                                              ('emitido', '>', ahora - timedelta(seconds=segundos))], limit=1))

    def _comprobar(self, escrito, google_sello, ahora):
        """¿Este es el código que la persona escribió? Cuenta el intento: al quinto error, el código muere. Si acierta,
        se
        gasta (un solo uso). Devuelve si acertó."""
        self.ensure_one()
        registro = self.sudo()
        # Dos intentos a la vez con el mismo código (dos pestañas, o dos personas con el código de la tienda) se
        # ponen en fila: el segundo ya ve el código gastado.
        registro.flush_recordset()
        self.env.cr.execute('SELECT id FROM dcasa_google_codigo WHERE id = %s FOR UPDATE', [registro.id])
        registro.invalidate_recordset(['usado_en', 'intentos'])
        if registro.usado_en or ahora > registro.vence or not R.codigo_escrito(escrito):
            return False
        if registro.google_sello and registro.google_sello != (google_sello or ''):
            registro._fallar(ahora)
            return False
        try:
            esperado = registro._sello(R.codigo_escrito(escrito))
        except Exception:  # noqa: BLE001 — sin pimienta (FaltaConfigurar) no hay código que valga: nunca acierta
            _logger.warning('Google: no se pudo calcular el sello de un código (¿falta DCASA_PIN_PEPPER?).')
            return False
        if registro.huella and consteq(esperado, registro.huella):
            registro.write({'usado_en': ahora})
            return True
        registro._fallar(ahora)
        return False

    def _fallar(self, ahora):
        self.ensure_one()
        registro = self.sudo()
        intentos = registro.intentos + 1
        registro.write({'intentos': intentos, 'usado_en': ahora if intentos >= R.INTENTOS_POR_CODIGO else False})


class DcasaGoogleVinculo(models.Model):
    """El registro de lo que pasó con el Google de una ficha: quién se ligó, cuándo, por qué canal y desde dónde. No se
    edita ni se borra."""
    _name = 'dcasa.google.vinculo'
    _description = 'Registro de Google ligado a una ficha'
    _order = 'id desc'

    partner_id = fields.Many2one('res.partner', string='Ficha', required=True, readonly=True, index=True,
                                 ondelete='restrict')
    user_id = fields.Many2one('res.users', string='Usuario de la tienda', readonly=True, ondelete='set null')
    accion = fields.Selection(R.ACCIONES, string='Qué pasó', required=True, readonly=True)
    canal = fields.Char(string='Con qué código', readonly=True,
                        help='correo, mostrador o WhatsApp; vacío si no hubo código.')
    google_correo = fields.Char(string='Correo de Google', readonly=True)
    google_sello = fields.Char(string='Sello de la cuenta de Google', readonly=True)
    ip = fields.Char(string='Desde la conexión', readonly=True)
    agente = fields.Char(string='Navegador', readonly=True)
    actor_id = fields.Many2one('res.users', string='Persona del equipo', readonly=True, ondelete='set null',
                               help='Quien generó el código o quitó el Google, si fue alguien del equipo.')
    nota = fields.Char(readonly=True)
    momento = fields.Datetime(string='Cuándo', required=True, readonly=True, default=fields.Datetime.now)

    def write(self, vals):
        raise UserError(self.env._('El registro de Google no se edita.'))

    def unlink(self):
        raise UserError(self.env._('El registro de Google no se borra.'))
