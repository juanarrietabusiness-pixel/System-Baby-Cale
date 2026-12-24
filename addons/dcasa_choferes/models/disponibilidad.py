"""La disponibilidad mínima de los choferes (así en el origen, 23 dic 2026). Ver docs/CHOFERES.md › «Disponibilidad».

* **En la ficha del chofer**: ``disponible`` (sí de fábrica; lo mueve el chofer con un interruptor en su pantalla, o
  Gerencia en la ficha), ``ultima_vez_el`` (cuándo abrió la aplicación por última vez; se anota a lo más una vez por
  minuto y sin rastro) y ``sin_aplicacion`` (no tiene PIN: lo maneja Gerencia a mano).
* **«No estoy» nunca le cierra la puerta**: ve la lista y puede tomar; al tomar un pedido vuelve solo a «Disponible».
  Lo que cambia es a quién se avisa: los avisos push de pedido nuevo van solo a los disponibles, y si al entrar un
  pedido no hay NINGUNO, Gerencia se entera al instante.
* **Dejar un pedido que ya salió** («Ya voy en camino»): no vuelve a la lista. Queda esperando (``pendiente``) con la
  marca ``regresa_a_tienda_el`` hasta que Bodega o Gerencia tocan «Recibido en bodega»; ahí vuelve a ofrecerse. No
  toca inventario ni dinero.
* **Avisos a Gerencia cuando algo se traba** (tres ajustes en horas; 0 apaga): nadie lo toma, lo tomó y no sale, va en
  camino y no cierra. Cada uno, una sola vez por entrega. Salen por la bandeja de Odoo y por el Telegram de Gerencia
  que ya usa el sistema; si la venta es de quien reparte, también por el bot de quien reparte. Un aviso que falla nunca
  rompe la entrega.
"""
import logging
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import UserError

from ..motor import reglas
from .entrega import EntregaNoDisponible, puede_asignar, ve_envios

_logger = logging.getLogger(__name__)

SEGUNDOS_ENTRE_VISTOS = 60
MAX_AVISOS_TRABADOS = 30
AYUDA_HORAS = ('En horas. 0 apaga este aviso. Sale una sola vez por entrega, a la bandeja de Odoo y al Telegram de '
               'Gerencia (y al de quien reparte si la venta es de quien reparte).')
# (campo de la marca, ajuste, dominio extra, campo del reloj, texto)
TRABADOS = (
    ('aviso_g_sin_tomar_el', 'horas_sin_tomar', [('estado', '=', 'disponible')], 'disponible_desde',
     'nadie lo ha tomado en %(horas)s h'),
    ('aviso_g_sin_salir_el', 'horas_sin_salir', [('estado', '=', 'tomada'), ('en_camino_el', '=', False)], 'tomada_el',
     'lo tomó %(chofer)s y no ha salido en %(horas)s h'),
    ('aviso_g_sin_cerrar_el', 'horas_sin_cerrar', [('estado', '=', 'tomada')], 'en_camino_el',
     'va en camino con %(chofer)s y no se ha cerrado en %(horas)s h'),
)


class DcasaChoferDisponible(models.Model):
    _inherit = 'dcasa.chofer'

    disponible = fields.Boolean(
        'Disponible', default=True, copy=False, tracking=True,
        help='Lo mueve el chofer en su pantalla («Disponible» / «No estoy»). Apagado no le llegan avisos de pedidos '
             'nuevos, pero puede entrar y tomar; al tomar uno vuelve solo a «Disponible».')
    ultima_vez_el = fields.Datetime(
        'Última vez que abrió la aplicación', readonly=True, copy=False,
        help='Cuándo abrió /choferes por última vez. No dice dónde estaba ni con qué celular.')
    sin_aplicacion = fields.Boolean(
        'Sin aplicación', compute='_compute_sin_aplicacion',
        help='No tiene PIN: no usa la aplicación. Gerencia le asigna los pedidos y los marca por él.')

    @api.depends('pin_hash')
    def _compute_sin_aplicacion(self):
        for chofer in self:
            chofer.sin_aplicacion = not chofer.sudo().pin_hash

    def _marcar_visto(self):
        """Anota que el chofer abrió la aplicación: a lo más una vez por minuto y con un ``UPDATE`` directo (no llena
        el rastro de la ficha ni escribe en cada página)."""
        self.ensure_one()
        ahora = fields.Datetime.now()
        ultima = self.sudo().ultima_vez_el
        if ultima and (ahora - ultima).total_seconds() < SEGUNDOS_ENTRE_VISTOS:
            return False
        self.env.cr.execute('UPDATE dcasa_chofer SET ultima_vez_el = %s WHERE id = %s', [ahora, self.id])
        self.invalidate_recordset(['ultima_vez_el'])
        return True

    def _poner_disponible(self, valor):
        """El chofer mueve su interruptor. Devuelve si cambió algo."""
        self.ensure_one()
        chofer = self.sudo()
        if chofer.disponible == bool(valor):
            return False
        chofer.write({'disponible': bool(valor)})
        return True

    @api.model
    def _disponibles_ahora(self):
        """Los choferes a los que hoy se les puede avisar: ficha activa, sin suspender, con PIN y «Disponible»."""
        return self.sudo().search([('active', '=', True), ('estado', '=', 'activo'), ('pin_hash', '!=', False),
                                   ('disponible', '=', True)], order='name, id')

    @api.model
    def choferes_hoy(self):
        """La línea «Choferes hoy» del Tablero de entregas (solo para quien ve los envíos; los choferes nunca la ven):
        una ficha por chofer (disponible · lleva N, sin app o no está) y, si nadie está disponible y hay pedidos
        esperando, la alerta con cuántos esperan."""
        if not ve_envios(self.env):
            return {'fichas': [], 'alerta': False}
        Entrega = self.env['dcasa.chofer.entrega'].sudo()
        choferes = self.sudo().search([('active', '=', True), ('estado', '=', 'activo')], order='name, id')
        lleva = {chofer.id: cuantos for chofer, cuantos in Entrega._read_group(
            [('estado', '=', 'tomada'), ('chofer_id', 'in', choferes.ids)], ['chofer_id'], ['__count'])}
        fichas, hay = [], False
        for chofer in choferes:
            estado = 'sin_app' if not chofer.pin_hash else ('disponible' if chofer.disponible else 'no_esta')
            hay = hay or estado == 'disponible'
            texto = {'sin_app': 'sin app', 'disponible': 'disponible', 'no_esta': 'no está'}[estado]
            if lleva.get(chofer.id):
                texto += f' · lleva {lleva[chofer.id]}'
            fichas.append({'id': chofer.id, 'nombre': chofer.name, 'estado': estado, 'texto': texto,
                           'ultima': reglas.hace_txt((fields.Datetime.now() - chofer.ultima_vez_el).total_seconds())
                           if chofer.ultima_vez_el else ''})
        esperan = Entrega.search_count([('estado', '=', 'disponible')])
        return {'fichas': fichas, 'puede_asignar': puede_asignar(self.env),
                'alerta': {'esperan': esperan} if choferes and not hay and esperan else False}


class DcasaChoferAjustesDisponibilidad(models.Model):
    _inherit = 'dcasa.chofer.ajustes'

    horas_sin_tomar = fields.Integer('Avisar a Gerencia si nadie lo toma en (horas)', required=True, tracking=True,
                                     default=reglas.HORAS_SIN_TOMAR, help=AYUDA_HORAS)
    horas_sin_salir = fields.Integer('Avisar si lo tomó y no sale en (horas)', required=True, tracking=True,
                                     default=reglas.HORAS_SIN_SALIR, help=AYUDA_HORAS)
    horas_sin_cerrar = fields.Integer('Avisar si va en camino y no cierra en (horas)', required=True, tracking=True,
                                      default=reglas.HORAS_SIN_CERRAR, help=AYUDA_HORAS)

    _horas_validas = models.Constraint(
        f'CHECK(horas_sin_tomar BETWEEN 0 AND {reglas.MAX_HORAS_AVISO} AND horas_sin_salir BETWEEN 0 AND '
        f'{reglas.MAX_HORAS_AVISO} AND horas_sin_cerrar BETWEEN 0 AND {reglas.MAX_HORAS_AVISO})',
        f'Las horas de cada aviso van de 0 (apagado) a {reglas.MAX_HORAS_AVISO}.')

    @api.model
    def _horas_de_aviso(self):
        """``{ajuste: horas}`` que valen hoy (los de fábrica si la ficha no está; lo que no sirve cuenta como
        apagado)."""
        ficha = self.sudo().search([], order='id', limit=1)
        fabrica = {'horas_sin_tomar': reglas.HORAS_SIN_TOMAR, 'horas_sin_salir': reglas.HORAS_SIN_SALIR,
                   'horas_sin_cerrar': reglas.HORAS_SIN_CERRAR}
        return {campo: reglas.horas_de_aviso(ficha[campo] if ficha else valor) for campo, valor in fabrica.items()}


class DcasaChoferEntregaDisponibilidad(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    regresa_a_tienda_el = fields.Datetime(
        'Regresa a la tienda desde', readonly=True, copy=False, index='btree_not_null',
        help='El chofer ya había salido con el pedido y lo dejó: lo regresa a la bodega. No se vuelve a ofrecer hasta '
             'que Bodega o Gerencia tocan «Recibido en bodega».')
    regresa_chofer_id = fields.Many2one('dcasa.chofer', 'Lo regresa', readonly=True, copy=False, ondelete='set null')
    aviso_g_sin_tomar_el = fields.Datetime('Se avisó a Gerencia: nadie lo toma', readonly=True, copy=False)
    aviso_g_sin_salir_el = fields.Datetime('Se avisó a Gerencia: no sale', readonly=True, copy=False)
    aviso_g_sin_cerrar_el = fields.Datetime('Se avisó a Gerencia: no cierra', readonly=True, copy=False)

    # ------------------------------------------------------------------------
    # Avisar a Gerencia (bandeja + Telegram), sin romper nada
    # ------------------------------------------------------------------------

    def _avisar_a_gerencia(self, texto):
        """Un aviso corto a Gerencia sobre esta entrega: mensaje en la salida de bodega con su bandeja (como «pedido
        sin tomar»), el Telegram de Gerencia que ya usa el sistema y, si la venta es de quien reparte, el bot de
        quien reparte. Sin cliente, dirección, teléfono ni dinero: solo el número, la zona y qué pasa. Nunca falla: lo
        que
        no se pueda mandar se anota como advertencia y la entrega sigue igual. Devuelve si quedó en la bandeja."""
        self.ensure_one()
        entrega = self.sudo()
        try:
            with self.env.cr.savepoint():
                destinatarios = entrega._quienes_reciben_la_devolucion()
                entrega.picking_id.message_post(
                    body=Markup('<p>🚚 <b>%s</b></p>') % escape(texto), partner_ids=destinatarios.partner_id.ids,
                    subtype_xmlid='mail.mt_note', message_type='comment',
                    author_id=self.env.ref('base.partner_root').id)
        except Exception:  # noqa: BLE001 - un aviso nunca rompe la entrega
            _logger.warning('Choferes: no se pudo dejar en la bandeja el aviso de %s.', entrega.name, exc_info=True)
            return False
        try:
            Venta = self.env['sale.order'].sudo()
            gerencia = self.env['res.users'].sudo().search(
                [('all_group_ids', 'in', self.env.ref('dcasa_base.group_gerencia').ids), ('share', '=', False)],
                limit=20)
            Venta._dcasa_telegram_despues(gerencia, texto)
        except Exception:  # noqa: BLE001 - sin Telegram queda la bandeja
            _logger.warning('Choferes: no se pudo mandar por Telegram el aviso de %s.', entrega.name, exc_info=True)
        return True

    def _texto_de_aviso(self, que):
        """«Choferes: ENT-00042 (Barrio Colón, La Chorrera): <qué pasa>.»"""
        self.ensure_one()
        zona = self._zona_txt()
        return self.env._('Choferes: %(entrega)s%(zona)s: %(que)s.', entrega=self.name,
                          zona=f' ({zona})' if zona else '', que=que)

    def _avisar_si_nadie_esta_disponible(self):
        """Un pedido acaba de quedar disponible: si no hay NINGÚN chofer disponible, Gerencia se entera ya (no espera
        el aviso de «nadie lo toma»). El pedido se queda en la lista igual."""
        self.ensure_one()
        try:
            if self.env['dcasa.chofer']._disponibles_ahora():
                return False
        except Exception:  # noqa: BLE001
            _logger.warning('Choferes: no se pudo mirar quién está disponible.', exc_info=True)
            return False
        return self._avisar_a_gerencia(self._texto_de_aviso(self.env._(
            'hay un pedido nuevo y ningún chofer está disponible. Asígnalo a mano en Envíos › Tablero de entregas')))

    @api.model
    def _avisar_trabados(self):
        """Los tres avisos de «algo se trabó» (nadie lo toma, lo tomó y no sale, va en camino y no cierra), cada uno
        UNA sola vez por entrega: la marca se pone con un ``UPDATE … WHERE marca IS NULL`` (dos cron a la vez no
        avisan doble). Devuelve cuántos avisó. Un fallo no frena a los demás."""
        horas = self.env['dcasa.chofer.ajustes']._horas_de_aviso()
        ahora, avisados = fields.Datetime.now(), 0
        for marca, ajuste, dominio, reloj, texto in TRABADOS:
            if not horas[ajuste]:
                continue
            limite = ahora - timedelta(hours=horas[ajuste])
            candidatas = self.sudo().search(
                dominio + [(marca, '=', False), (reloj, '!=', False), (reloj, '<=', limite)], order='id',
                limit=MAX_AVISOS_TRABADOS)
            for entrega in candidatas:
                try:
                    with self.env.cr.savepoint():
                        self.env.cr.execute(  # (el nombre de la columna sale de TRABADOS, no de quien llama)
                            f"UPDATE dcasa_chofer_entrega SET {marca} = (NOW() AT TIME ZONE 'UTC') "
                            f'WHERE id = %s AND {marca} IS NULL', [entrega.id])
                        if self.env.cr.rowcount != 1:
                            continue
                        entrega.invalidate_recordset([marca])
                        que = texto % {'chofer': entrega.chofer_id.name or '', 'horas': horas[ajuste]}
                        if entrega._avisar_a_gerencia(entrega._texto_de_aviso(que)):
                            avisados += 1
                except Exception:  # noqa: BLE001
                    _logger.warning('Choferes: no se pudo avisar a Gerencia de %s.', entrega.name, exc_info=True)
        return avisados

    @api.model
    def _cron_sincronizar(self):
        resultado = super()._cron_sincronizar()
        try:
            self._avisar_trabados()
        except Exception:  # noqa: BLE001
            _logger.warning('Choferes: no se pudieron revisar los pedidos trabados.', exc_info=True)
        return resultado

    # ------------------------------------------------------------------------
    # Tomar: vuelve solo a «Disponible»
    # ------------------------------------------------------------------------

    def _volver_a_disponible(self, chofer):
        """Quien toma un pedido estando en «No estoy» vuelve solo a «Disponible»."""
        try:
            return chofer.sudo()._poner_disponible(True)
        except Exception:  # noqa: BLE001
            _logger.warning('Choferes: no se pudo volver a «Disponible» a %s.', chofer.id, exc_info=True)
            return False

    def _tomar(self, chofer, nota=''):
        resultado = super()._tomar(chofer, nota=nota)
        self._volver_a_disponible(chofer)
        return resultado

    def _tomar_varias(self, chofer):
        resultado = super()._tomar_varias(chofer)
        self._volver_a_disponible(chofer)
        return resultado

    # ------------------------------------------------------------------------
    # Dejar un pedido que ya salió: regresa a la bodega
    # ------------------------------------------------------------------------

    def _dejar(self, chofer, motivo=''):
        """Como siempre (vuelve a «disponible»), salvo si el chofer ya había salido con el pedido («Ya voy en
        camino»): entonces el mueble va en su carro y NO se ofrece hasta que Bodega lo reciba."""
        self.ensure_one()
        entrega = self.sudo()
        if not (entrega.estado == 'tomada' and entrega.chofer_id == chofer.sudo() and entrega.en_camino_el):
            return super()._dejar(chofer, motivo)
        chofer = self._chofer_activo(chofer)
        problema = reglas.problema_de_motivo(motivo)
        if problema:
            raise UserError(problema)
        if entrega._ya_no_hace_falta():
            raise EntregaNoDisponible(self.env._('Ese pedido ya no hace falta (se canceló).'))
        # La marca va ANTES del cambio de estado (el tablero se refresca al asentar el libro) y en un savepoint: si
        # el cambio no se da (doble toque), la marca tampoco queda.
        with self.env.cr.savepoint():
            entrega.write({'regresa_a_tienda_el': fields.Datetime.now(), 'regresa_chofer_id': chofer.id})
            entrega._transicion(
                'pendiente', 'tomada', tipo=reglas.TIPO_REGRESA, origen='chofer', chofer_de=chofer, chofer_a=None,
                nota=self.env._('El chofer lo dejó cuando ya había salido: lo regresa a la bodega. Motivo: %s',
                                reglas.motivo_limpio(motivo)),
                aviso=self.env._('Este pedido ya no lo llevas tú o ya lo dejaste. Mira tu lista.'))
            entrega.write({'tomada_el': False})
        entrega._avisar_a_gerencia(entrega._texto_de_aviso(self.env._(
            '%s lo dejó cuando ya había salido y lo regresa a la bodega. Cuando llegue, toca «Recibido en bodega» '
            'para que vuelva a la lista', chofer.name)))
        return True

    def _recibir_en_bodega(self, nota='', usuario=None):
        """Además de lo devuelto: lo que un chofer regresó sin entregar. Bodega lo recibe y vuelve a la lista."""
        self.ensure_one()
        entrega = self.sudo()
        if not (entrega.estado == 'pendiente' and entrega.regresa_a_tienda_el):
            return super()._recibir_en_bodega(nota=nota, usuario=usuario)
        from .reprogramar import exigir_recibidor
        exigir_recibidor(self.env)
        usuario = usuario or self.env.user
        self.env.cr.execute(
            """UPDATE dcasa_chofer_entrega SET regresa_a_tienda_el = NULL
                WHERE id = %s AND estado = 'pendiente' AND regresa_a_tienda_el IS NOT NULL""", [entrega.id])
        if self.env.cr.rowcount != 1:
            entrega.invalidate_recordset(['regresa_a_tienda_el'])
            raise EntregaNoDisponible(self.env._('Ya estaba recibido en bodega.'))
        entrega.invalidate_recordset(['regresa_a_tienda_el'])
        texto = self.env._('Lo recibió %s en bodega (el chofer lo regresó sin entregar). Vuelve a la lista de los '
                           'choferes. No se movió inventario ni dinero.', usuario.name)
        if reglas.nota_limpia(nota):
            texto += ' ' + reglas.nota_limpia(nota)
        origen = 'gerencia' if self.env.su or self.env.user._dcasa_es_gerencia() else 'bodega'
        self.env['dcasa.chofer.evento']._asentar(
            entrega, 'recibe_bodega', de='pendiente', a='pendiente', origen=origen, usuario=usuario, nota=texto)
        entrega._transicion('disponible', 'pendiente', tipo='ofrece', origen=origen, usuario=usuario)
        return True


class DcasaChoferEventoDisponibilidad(models.Model):
    _inherit = 'dcasa.chofer.evento'

    @api.model
    def _asentar(self, entrega, tipo, **datos):
        evento = super()._asentar(entrega, tipo, **datos)
        if datos.get('a') == 'disponible' and datos.get('de') != 'disponible':
            entrega._avisar_si_nadie_esta_disponible()
        return evento


class SaleOrderTelegramDespues(models.Model):
    _inherit = 'sale.order'

    @api.model
    def _dcasa_telegram_despues(self, usuarios, texto):
        """Manda ``texto`` al Telegram de Brian de esos usuarios DESPUÉS del commit y con su propia conexión: Telegram
        puede tardar y no debe retener la entrega. Nunca falla. Devuelve a cuántos chats."""
        if 'brian.telegram.enlace' not in self.env or not usuarios or not texto:
            return 0
        chats = self.env['brian.telegram.enlace'].sudo().search(
            [('activo', '=', True), ('user_id', 'in', usuarios.ids)], limit=10).mapped('chat_id')
        if not chats:
            return 0
        registro = self.env.registry

        def mandar():
            try:
                with registro.cursor() as cr:
                    Enlace = api.Environment(cr, SUPERUSER_ID, {})['brian.telegram.enlace']
                    for chat_id in chats:
                        try:
                            Enlace._enviar(chat_id, texto)
                        except Exception:  # noqa: BLE001 - un aviso que falla no afecta nada
                            _logger.warning('Choferes: no se pudo avisar por Telegram.', exc_info=True)
            except Exception:  # noqa: BLE001
                _logger.warning('Choferes: no se pudieron mandar los avisos de Telegram.', exc_info=True)
        self.env.cr.postcommit.add(mandar)
        return len(chats)
