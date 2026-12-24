"""La pantalla de la Zona de Ataque. Cada acción revisa quién la pide: la vendedora trabaja lo suyo y lo que nadie
lleva; Gerencia, todo. Nada de aquí le escribe a la clienta."""
import re

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_amount

from . import reglas as R

GRUPO_VENDEDORA = 'sales_team.group_sale_salesman'
GRUPO_GERENCIA = 'sales_team.group_sale_manager'
MAX_LETRAS_NOTA = 1000
MAX_EN_PANTALLA = 200
CELULAR_PA = re.compile(r'^(?:507)?(6\d{7})$')


class ZonaPanel(models.Model):
    _inherit = 'dcasa.za.caso'

    # ------------------------------------------------------------------ permisos

    @api.model
    def _exigir_vendedora(self):
        if not self.env.user.has_group(GRUPO_VENDEDORA):
            raise AccessError(self.env._('La Zona de Ataque es para el equipo de ventas.'))

    @api.model
    def _es_gerencia(self):
        return self.env.user.has_group(GRUPO_GERENCIA)

    @api.model
    def _dominio_mio(self):
        return [] if self._es_gerencia() else [('persona_id', 'in', (False, self.env.uid))]

    @api.model
    def _pedir(self, caso_id, estados=R.VIVOS):
        """El caso pedido, que esta persona puede trabajar, bloqueado para que dos no lo resuelvan a la vez."""
        self._exigir_vendedora()
        if isinstance(caso_id, bool) or not isinstance(caso_id, int) or caso_id < 1:
            raise UserError(self.env._('Ese caso no es válido.'))
        caso = self.sudo().search([('id', '=', caso_id), *self._dominio_mio()])
        if not caso:
            raise UserError(self.env._('Ese caso no está en tu lista. Recarga la pantalla.'))
        caso.lock_for_update()
        caso.invalidate_recordset()
        if not self._es_gerencia() and caso.persona_id and caso.persona_id != self.env.user:
            raise UserError(self.env._('%s acaba de tomar a esta clienta.', caso.persona_id.name))
        if caso.estado not in estados:
            raise UserError(self.env._('Ese caso ya salió de la lista. Recarga la pantalla.'))
        return caso

    # ------------------------------------------------------------------ lo que se ve

    @api.model
    def panel(self):
        self._exigir_vendedora()
        ahora = fields.Datetime.now()
        ajustes = self.env['dcasa.juan.ajustes'].obtener()
        vivos = self.sudo().search([('estado', 'in', R.VIVOS), *self._dominio_mio()])
        # La que ya mandó su comprobante espera en «Pagos por validar»: aquí no se le insiste.
        vivos = vivos.filtered(lambda c: not c.conversacion_id or not self._pago_en_camino(c.conversacion_id))
        programados = vivos.filtered(lambda c: c.estado == R.VOLVER and c.volver_el > ahora)
        filas = sorted(((caso._llave(ahora, ajustes), caso) for caso in vivos - programados), key=lambda f: f[0])
        mostrados = [caso for _llave, caso in filas[:MAX_EN_PANTALLA]]
        return {
            'es_gerencia': self._es_gerencia(), 'yo': self.env.uid, 'activa': ajustes.za_activa,
            'grupos': [{'clave': clave, 'nombre': nombre} for clave, nombre in R.GRUPOS],
            'motivos': [{'clave': clave, 'nombre': nombre} for clave, nombre in R.MOTIVOS],
            'perdidas': [{'clave': clave, 'nombre': nombre} for clave, nombre in R.MOTIVOS_DE_PERDIDA],
            'casos': [caso._para_pantalla(ahora, ajustes) for caso in mostrados],
            'no_caben': len(filas) - len(mostrados),
            'programados': [caso._para_pantalla(ahora, ajustes)
                            for caso in programados.sorted('volver_el')[:MAX_EN_PANTALLA]],
            'resumen': self._resumen(ahora),
        }

    def _grupo(self, ahora, ajustes):
        self.ensure_one()
        vence = self.orden_id.validity_date if self.orden_id.state in ('draft', 'sent') else None
        return R.grupo(
            self.motivo if self.motivo != R.ESPERA or not self.contactos else R.INTERES, ahora,
            contesto=self._contesto(), toca_volver=self.estado == R.VOLVER,
            ultimo_contacto=self.ultimo_contacto, dias_entre=ajustes.za_dias_entre,
            vence_en=(vence - R.local(ahora).date()).days if vence else None,
            temperatura=self.lead_id.dcasa_temperatura)

    def _contesto(self):
        """¿Lo último fue de la clienta (después de lo que le escribió el equipo)?"""
        return bool(self.contesto_el and (not self.ultimo_contacto or self.contesto_el > self.ultimo_contacto))

    def _llave(self, ahora, ajustes):
        monto = self.orden_id.amount_total
        return (*R.orden(self._grupo(ahora, ajustes), self._contesto(), self.motivo, monto, self.desde), self.id)

    def _para_pantalla(self, ahora, ajustes):
        self.ensure_one()
        orden, conv = self.orden_id, self.conversacion_id
        nombre = conv._nombre_de_pila() if conv else (self.partner_id.name or '').split(' ')[0]
        abierta = orden and orden.state in ('draft', 'sent')
        return {
            'id': self.id, 'clienta': self.partner_id.name or self.env._('Sin nombre'),
            'grupo': self._grupo(ahora, ajustes), 'motivo': self.motivo,
            'motivo_nombre': dict(R.MOTIVOS)[self.motivo], 'contesto': self._contesto(),
            'toca_volver': self.estado == R.VOLVER,
            'desde': R.hace_cuanto(self.desde, ahora),
            'interes': conv._interes() if conv and self.motivo != R.ESPERA else '',
            'conversacion_id': conv.id or False, 'canal': dict(conv._fields['canal'].selection).get(conv.canal, '')
            if conv else '',
            'celular': '' if conv else self._celular_wa(),
            'orden': orden.name if abierta else '', 'orden_id': orden.id if abierta else False,
            'monto': format_amount(self.env, orden.amount_total, orden.currency_id) if abierta else '',
            'vence': fields.Date.to_string(orden.validity_date) if abierta and orden.validity_date else '',
            'persona_id': self.persona_id.id or False, 'persona': self.persona_id.name or '',
            'contactos': self.contactos,
            'ultimo_contacto': R.hace_cuanto(self.ultimo_contacto, ahora) if self.contactos else '',
            'volver_el': fields.Date.to_string(R.local(self.volver_el).date()) if self.volver_el else '',
            'nota': self.evento_ids.filtered(lambda e: e.tipo in ('nota', 'volver') and e.texto)[:1].texto or '',
            'mensaje': R.mensaje(self.motivo, nombre, (self.env.user.name or '').split(' ')[0],
                                 orden.name if abierta else None),
        }

    def _celular_wa(self):
        """El celular de Panamá de la ficha para escribirle por WhatsApp, o ``''``."""
        numero = CELULAR_PA.match(re.sub(r'\D', '', self.partner_id.phone or ''))
        return f'507{numero.group(1)}' if numero else ''

    @api.model
    def _resumen(self, ahora):
        """Lo del mes en curso (hora de Panamá). La vendedora ve lo suyo."""
        primero = R.local(ahora).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        desde = primero.astimezone(R.pytz.utc).replace(tzinfo=None)
        mio = [] if self._es_gerencia() else [('persona_id', '=', self.env.uid)]
        recuperadas = self.sudo().search([('recuperada', '=', True), ('cerrado_el', '>=', desde), *mio])
        escritas = self.env['dcasa.za.evento'].sudo().search([
            ('tipo', '=', 'escribio'), ('create_date', '>=', desde),
            *([] if self._es_gerencia() else [('usuario_id', '=', self.env.uid)])]).caso_id
        monto = sum(recuperadas.venta_id.filtered(lambda v: v.state == 'sale').mapped('amount_total'))
        return {'escritas': len(escritas), 'recuperadas': len(recuperadas),
                'monto': format_amount(self.env, monto, self.env.company.currency_id)}

    # ------------------------------------------------------------------ lo que se hace

    @api.model
    def revisar(self):
        """«Revisar ahora»: pone la lista al día. No le escribe a nadie."""
        self._exigir_vendedora()
        self.sudo()._barrer()
        return self.panel()

    @api.model
    def tomar(self, caso_id):
        caso = self._pedir(caso_id)
        if caso.persona_id != self.env.user:
            caso.persona_id = self.env.user
            caso._anotar('tomo', usuario=self.env.user)
        return self.panel()

    @api.model
    def soltar(self, caso_id):
        caso = self._pedir(caso_id)
        if caso.persona_id:
            caso.persona_id = False
            caso._anotar('solto', usuario=self.env.user)
        return self.panel()

    @api.model
    def abrir_chat(self, caso_id):
        """La acción que abre su chat. El mensaje propuesto lo pone la pantalla en la caja; nadie lo envía."""
        caso = self._pedir(caso_id)
        conv = self.env['dcasa.conversacion'].search([('id', '=', caso.conversacion_id.id)])
        if not conv:
            raise UserError(self.env._('Esta clienta no tiene un chat que puedas abrir.'))
        return conv._accion_abrir_en_panel()

    @api.model
    def ya_le_escribi(self, caso_id):
        """Le escribieron por fuera de los chats del sistema (o la llamaron): cuenta como un contacto."""
        caso = self._pedir(caso_id)
        caso.write({'contactos': caso.contactos + 1, 'ultimo_contacto': fields.Datetime.now(), 'estado': R.ABIERTO,
                    'volver_el': False, 'persona_id': (caso.persona_id or self.env.user).id})
        caso._anotar('escribio', self.env._('Por fuera del sistema.'), self.env.user)
        return self.panel()

    @api.model
    def anotar_nota(self, caso_id, texto):
        caso = self._pedir(caso_id)
        caso._anotar('nota', self._texto_de_nota(texto, obligatorio=True), self.env.user)
        return self.panel()

    @api.model
    def _texto_de_nota(self, texto, obligatorio=False):
        limpio = str(texto or '').strip()
        if obligatorio and not limpio:
            raise UserError(self.env._('Escribe la nota.'))
        if len(limpio) > MAX_LETRAS_NOTA:
            raise UserError(self.env._('La nota es muy larga (máximo %s letras).', MAX_LETRAS_NOTA))
        return limpio

    @api.model
    def volver_a_escribir(self, caso_id, dia, nota=None):
        caso = self._pedir(caso_id)
        cuando, error = R.leer_dia(dia, fields.Datetime.now())
        if error:
            raise UserError(error)
        nota = self._texto_de_nota(nota)
        caso.write({'estado': R.VOLVER, 'volver_el': cuando, 'persona_id': (caso.persona_id or self.env.user).id})
        texto = self.env._('Volver a escribirle el %s.', R.local(cuando).strftime('%d/%m/%Y'))
        caso._anotar('volver', f'{texto} {nota}'.strip(), self.env.user)
        return self.panel()

    @api.model
    def no_va_a_comprar(self, caso_id, motivo, nota=None):
        """La saca de la lista y cierra su oportunidad como perdida. Se deshace con «Deshacer»."""
        caso = self._pedir(caso_id)
        nombre = dict(R.MOTIVOS_DE_PERDIDA).get(motivo)
        if not nombre:
            raise UserError(self.env._('Elige por qué no va a comprar.'))
        nota = self._texto_de_nota(nota)
        lead = caso.lead_id
        if lead.active and lead.won_status == 'pending':
            lead.action_set_lost()
        caso._cerrar(R.PERDIDO, 'perdio', f'{nombre}. {nota}'.strip(), self.env.user, perdida=motivo,
                     persona_id=(caso.persona_id or self.env.user).id)
        return self.panel()

    @api.model
    def deshacer(self, caso_id):
        """Devuelve a la lista un caso que se marcó «No va a comprar» por error."""
        caso = self._pedir(caso_id, estados=(R.PERDIDO,))
        if self._vivo_de(caso.partner_id):
            raise UserError(self.env._('Esa clienta ya volvió a entrar a la lista.'))
        if caso.lead_id and not caso.lead_id.active:
            caso.lead_id.action_restore()
        caso.write({'estado': R.ABIERTO, 'perdida': False, 'cerrado_el': False})
        caso._anotar('reabrio', usuario=self.env.user)
        return self.panel()
