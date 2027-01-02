"""Juan y las novedades por correo (etapa 1b; decisión de la dueña del 2026-11-06: se activan solas al agregar el
correo, y quien atiende las quita si el cliente dice que no).

Juan nunca las activa por su cuenta ni pregunta si las quiere. Dos herramientas:

1. **guardar_correo** (en Brian: ``juan_guardar_correo``): guarda en la ficha el correo que el cliente ESCRIBIÓ en el
   chat (tiene que estar en sus mensajes de las últimas horas: la IA no lo inventa), solo si la ficha no tiene uno bien
   escrito y con las reglas de contactos de siempre (errores de dedo, correos del equipo, otra ficha con ese correo).
   En Baby Caleb (decisión del dueño, 2027-01-02) ese correo es SOLO para lo que se pidió (la factura, el comprobante,
   la cotización): guardarlo NO activa las novedades y Juan no las menciona. Solo si la clienta pidió con sus palabras
   recibir novedades o promociones por correo (``quiere_novedades`` y se comprueba en lo que ella escribió), se activan
   (origen «Se activó sola al agregar su correo», con Juan como quien lo agregó y su mensaje como referencia), salvo
   baja, «no contactar» o un «no»; ahí la respuesta le dice a Juan que le avise que puede decir que no cuando quiera.
2. **no_quiere_novedades** (``juan_no_quiere_novedades``): si el cliente dice que no (claro o con dudas), se quitan y
   queda el «no» (origen «Se lo dijo a Juan en el chat»); con él ya no se activan solas. Siempre se honra un «no».
3. **El correo que llega cuando atiende una persona** (2026-12-02): al mandar el comprobante, el asistente le pide su
   correo (si la ficha no tiene) y pasa la conversación a una vendedora en el mismo turno. Si el cliente lo escribe
   mientras la atiende una persona, se guarda solo en su ficha: un mensaje con UN correo bien escrito y una ficha sin
   correo, con las mismas reglas que ``guardar_correo``. No contesta nada y no activa las novedades (nadie se lo dijo
   al cliente): queda un aviso en el hilo, una nota en la ficha y una línea en el registro. Nunca frena el mensaje.

En lo que Odoo le contesta al Worker (``/mensaje`` y ``/estado``) va ``permiso_correo``: «activo» (recibe las
novedades: si dice que no, la herramienta), «sin_correo» (si da su correo, guardarlo) o «sin_permiso» (tiene correo
pero no las recibe: igual, un «no» se anota); para el equipo o una empresa, la clave no va. Un error aquí nunca frena
un mensaje.
"""
import logging
import re
import unicodedata
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_contactos.models import claves
from odoo.addons.dcasa_conversaciones.models.brian_juan import GRUPO_JUAN
from odoo.addons.dcasa_correo.models.correo import correo_valido
from odoo.addons.dcasa_sofia.models import reglas as reglas_sofia
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

HORAS_PARA_EL_CORREO = 24   # el correo tiene que estar en lo que escribió el cliente en estas horas
# La clienta pidió las novedades con sus palabras («mándeme las promociones al correo», «quiero suscribirme»).
PIDE_NOVEDADES = re.compile(
    r'\b(?:novedad(?:es)?|promocion(?:es)?|promos?|ofertas?|suscrib\w*|suscrip\w*|boletin|newsletter|noticias)\b')
NIEGA_NOVEDADES = re.compile(
    r'\b(?:no|sin|nada de|ni)\b[^.!?\n]{0,30}'
    r'\b(?:novedad(?:es)?|promocion(?:es)?|promos?|ofertas?|publicidad|correos?)\b')


def _sin_acentos(texto):
    plano = unicodedata.normalize('NFD', (texto or '').lower())
    return ''.join(letra for letra in plano if unicodedata.category(letra) != 'Mn')


def pide_novedades(textos):
    """¿Alguno de esos mensajes de la clienta pide recibir novedades o promociones (y ninguno dice que no)?"""
    planos = [_sin_acentos(texto) for texto in textos]
    if any(NIEGA_NOVEDADES.search(plano) for plano in planos):
        return False
    return any(PIDE_NOVEDADES.search(plano) for plano in planos)


class DcasaConversacionPermiso(models.Model):
    _inherit = 'dcasa.conversacion'

    def _estado_para_worker(self, ajustes=None):
        estado = super()._estado_para_worker(ajustes)
        self.env.cr.flush()   # lo pendiente del mensaje, AFUERA del try: un error suyo no se traga
        try:
            with self.env.cr.savepoint():
                permiso = self._dcasa_camila_permiso_para_juan()
        except Exception:   # Juan contesta igual, sin el dato
            _logger.warning('Camila: no se pudo armar el dato del permiso para Juan (chat %s)', self.id, exc_info=True)
            permiso = None
        if permiso:
            estado['permiso_correo'] = permiso
        return estado

    def _despues_de_mensaje(self, mensaje):
        super()._despues_de_mensaje(mensaje)
        # Primero lo barato (sin tocar la base): solo un mensaje del cliente con una arroba, con una persona atendiendo.
        if mensaje.autor != 'cliente' or mensaje.tipo != 'mensaje' or '@' not in (mensaje.texto or '') \
                or self._controla_bot():
            return
        self.env.cr.flush()   # lo pendiente de quien llama, AFUERA del try: un error suyo no se traga
        try:
            with self.env.cr.savepoint():
                self._dcasa_camila_guardar_correo_solo(mensaje)
        except ValidationError as error:   # las reglas de contactos (un error de dedo): se queda como estaba
            _logger.info('DCASA_CAMILA el correo del chat %s no se guardó solo: %s', self.id, error)
        except Exception:
            _logger.warning('Camila: no se pudo guardar solo el correo del chat %s', self.id, exc_info=True)

    def _dcasa_camila_guardar_correo_solo(self, mensaje):
        """Guarda en la ficha el ÚNICO correo bien escrito del mensaje si la ficha no tiene uno (``True`` si lo
        guardó)."""
        self.ensure_one()
        ficha = self.sudo().partner_id.commercial_partner_id
        if not ficha or correo_valido(ficha.email) \
                or ficha._dcasa_promos_motivo_para_no_activar() in ('empresa', 'equipo'):
            return False
        correos = {correo for correo in map(correo_valido, reglas_sofia.correos_en(mensaje.texto)) if correo}
        if len(correos) != 1:   # dos correos (el suyo y el de su esposo): que lo vea una persona
            return False
        (dado,) = correos
        llave = claves.llave_correo(dado)
        if dado in ficha._dcasa_correos_del_equipo() or (llave and ficha._dcasa_otra_ficha('correo', llave)):
            return False
        # Sin la marca de «una persona lo agregó»: las novedades no se activan (nadie se lo dijo al cliente).
        ficha.with_context(dcasa_promos_auto=False).write({'email': dado})
        nota = self.env._('✉️ El cliente escribió su correo en el chat (%(correo)s) y se guardó solo en su ficha. Las '
                          'novedades por correo no se activaron.', correo=dado)
        self._aviso(nota)
        ficha.message_post(body=nota, subtype_xmlid='mail.mt_note')
        _logger.info('DCASA_CAMILA correo guardado solo en la ficha %s (chat %s, mensaje %s)', ficha.id, self.id,
                     mensaje.id)
        return True

    def _dcasa_camila_permiso_para_juan(self):
        """«activo» si recibe las novedades con su correo de hoy; «sin_correo» si su ficha no tiene un correo bien
        escrito; «sin_permiso» si tiene correo pero no las recibe (un cliente de antes, un «no», una baja): así Juan
        siempre sabe que un «no» se honra. ``None`` para el equipo o una empresa."""
        self.ensure_one()
        ficha = self.sudo().partner_id.commercial_partner_id
        if not ficha:
            return None
        motivo = ficha._dcasa_promos_motivo_para_no_activar()
        if motivo in ('empresa', 'equipo'):
            return None
        if ficha.dcasa_promos_estado == 'si':
            return 'activo'
        if not correo_valido(ficha.email):
            return 'sin_correo'
        return 'sin_permiso'


class BrianHerramientasJuanPermiso(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _permiso_ficha(self, conversacion):
        ficha = conversacion.sudo().partner_id.commercial_partner_id
        if not ficha:
            raise BrianError('Esta conversación no tiene ficha de cliente: pásala a una vendedora si hace falta.')
        if ficha._dcasa_promos_motivo_para_no_activar() in ('empresa', 'equipo'):
            raise BrianError('Esta ficha es de una empresa o del equipo: su correo lo cambia una vendedora.')
        return ficha

    @api.model
    def _permiso_ultimo_del_cliente(self, conversacion):
        return self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', conversacion.id), ('autor', '=', 'cliente'), ('tipo', '=', 'mensaje')],
            order='ts desc, id desc', limit=1)

    @herramienta(
        nombre='juan_guardar_correo',
        descripcion='Guarda en su ficha el correo que el cliente te escribió en el chat (solo si su ficha no tiene '
                    'uno). Es solo para lo que se le pidió (su factura, su comprobante o su cotización): guardarlo NO '
                    'lo suscribe a las novedades y no se le habla de ellas. La respuesta te dice qué contarle.',
        parametros={
            'correo': {'type': 'string',
                       'description': 'El correo TAL COMO lo escribió el cliente en el chat (nunca uno inventado).'},
            'quiere_novedades': {'type': 'boolean',
                                 'description': 'true SOLO si el cliente pidió con sus palabras, en este chat, recibir '
                                                'novedades o promociones por correo. Si no lo pidió, no lo mandes.'},
        },
        requeridos=['correo'], nivel='construccion', categoria='clientes', grupos=(GRUPO_JUAN,),
        ejemplos=['el cliente escribe «mi correo es ana@gmail.com» → guardar_correo(correo="ana@gmail.com")'],
    )
    def _juan_guardar_correo(self, correo, quiere_novedades=False):
        conv = self._j_conversacion().sudo()
        ficha = self._permiso_ficha(conv)
        dado = correo_valido(correo)
        if not dado:
            raise BrianError('Ese correo no está bien escrito: pídele que lo revise.')
        desde = fields.Datetime.now() - timedelta(hours=HORAS_PARA_EL_CORREO)
        escritos = self.env['dcasa.mensaje'].sudo().search([
            ('conversacion_id', '=', conv.id), ('autor', '=', 'cliente'), ('tipo', '=', 'mensaje'),
            ('ts', '>=', desde), ('texto', 'ilike', '@')], order='ts desc, id desc', limit=50)
        donde = escritos.filtered(
            lambda m: dado in {correo_valido(c) for c in reglas_sofia.correos_en(m.texto)})[:1]
        if not donde:
            raise BrianError('Ese correo no lo escribió el cliente en el chat: pídeselo y usa el que escriba.')
        actual = correo_valido(ficha.email)
        if actual and actual != dado:
            raise BrianError('Su ficha ya tiene otro correo: no lo cambies tú. Dile que una vendedora lo confirma y '
                             'pásala si hace falta.')
        if not actual:
            if dado in ficha._dcasa_correos_del_equipo():
                raise BrianError('Ese es un correo del equipo, no del cliente.')
            llave = claves.llave_correo(dado)
            if llave and ficha._dcasa_otra_ficha('correo', llave):
                raise BrianError('Ese correo ya está en otra ficha de cliente: una vendedora lo revisa. Pásala si '
                                 'hace falta.')
            try:
                # Sin la marca de «se agregó su correo»: el correo para la factura no la suscribe (dueño, 2027-01-02).
                # (con las reglas de contactos de siempre).
                ficha.with_context(dcasa_promos_auto=False).write({'email': dado})
            except ValidationError as error:
                raise BrianError(str(error.args[0] if error.args else error)) from None
            # Solo si ELLA pidió las novedades: no basta con que el asistente lo diga; tiene que estar en lo que
            # escribió.
            recientes = self.env['dcasa.mensaje'].sudo().search([
                ('conversacion_id', '=', conv.id), ('autor', '=', 'cliente'), ('tipo', '=', 'mensaje'),
                ('ts', '>=', desde)], order='ts desc, id desc', limit=50)
            if quiere_novedades and pide_novedades(recientes.mapped('texto')):
                ficha._dcasa_promos_activar_al_agregar_correo(
                    None, usuario=self.env.user, referencia=f'Chat {conv.id} · mensaje {donde.id}')
                if ficha.dcasa_promos_estado == 'si':
                    return {'guardado': True, 'novedades': True, 'correo': dado,
                            'nota': f'Guardaste su correo {dado} y, como lo pidió, ahí le van a llegar las novedades '
                                    'de la empresa. Díselo con claridad y que si no las quiere te lo diga cuando '
                                    'quiera.'}
        return {'guardado': True, 'novedades': ficha.dcasa_promos_estado == 'si', 'correo': dado,
                'nota': f'Guardaste su correo {dado}. Dile con claridad que lo guardaste y para qué es (su factura, su '
                        'comprobante o su cotización: lo que se le pidió). Es solo para eso: no le hables de '
                        'novedades ni de promociones por correo, y no se las ofrezcas.'}

    @herramienta(
        nombre='juan_no_quiere_novedades',
        descripcion='El cliente no quiere recibir novedades por correo (lo dijo claro o con dudas): se quitan y queda '
                    'anotado. Úsala siempre que diga que no; nunca las activa.',
        nivel='construccion', categoria='clientes', grupos=(GRUPO_JUAN,),
        ejemplos=['«no me manden correos» o «mejor no» a las novedades → no_quiere_novedades'],
    )
    def _juan_no_quiere_novedades(self):
        conv = self._j_conversacion().sudo()
        ficha = conv.partner_id.commercial_partner_id
        if not ficha:
            raise BrianError('Esta conversación no tiene ficha de cliente: pásala a una vendedora para que lo anote.')
        ficha._dcasa_promos_anotar_no('juan_whatsapp', self.env.user)
        ultimo = self._permiso_ultimo_del_cliente(conv)
        _logger.info('DCASA_CAMILA el cliente le dijo que no a Juan (chat %s, mensaje %s)', conv.id, ultimo.id)
        return {'anotado': True,
                'nota': 'Confírmale que ya no le llegan las novedades por correo (sus cotizaciones y facturas sí).'}
