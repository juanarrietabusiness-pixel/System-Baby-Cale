"""Deshacer un «Entregado» marcado por error (así en el origen, 20 dic 2026; docs/CHOFERES.md › «Deshacer
entregado»).

«Gerencia SÍ puede deshacer un "Entregado" marcado por error.» Desde «Entregado hoy» en el tablero (arrastrar o «Mover
a…») o con el botón **«Deshacer entregado»** de la entrega (su ficha o la lista del «Historial»), Gerencia o un
administrador devuelve la entrega a una de tres columnas, con una **nota obligatoria** (la ventana chica de siempre,
``dcasa.chofer.mover``):

* **En camino** con el mismo chofer (si lo tenía; lo marcado a mano sin chofer no va aquí);
* **Mandado, sin tomar** (vuelve a la lista de los choferes, como mandado por quien lo deshizo);
* **La clienta no estaba / reprogramar** (``no_estuvo``, con el chofer que lo llevaba).

**El libro no se reescribe**: la fila «Entregada» se queda y se suma «Se deshizo la entrega» (``deshace``) por
``_transicion``, con origen Gerencia, quién y la nota. Se limpia lo de «entregada» (``cerrada_el`` lo pone
``_transicion``; «marcada a mano por») y se pone al día lo que dependía de la entrega:

* el tablero (la fila sale de «Entregado hoy» en el mismo momento) y la escalera de la venta, de quien reparte y de Mi
  cuenta
  (se cuentan en vivo con la entrega: ``sale.order._dcasa_logistica``);
* la **etiqueta de venta** que el SISTEMA había puesto por la entrega («📦 Ya tiene su pedido» o «🏁 Completado») en los
  chats y en el caso de quien reparte de esa venta vuelve a lo que diga la entrega ahora («🚚 Espera envío»); la que
  puso una
  persona no se toca;
* la cuenta del chofer y «Pagar al chofer» (``dcasa_choferes_cuentas``) leen el estado en vivo: el envío vuelve a «En
  camino o por decidir» o a «Por pagar» sin chofer propuesto.

**Lo que lo impide** (dice por qué y no cambia nada): que ya se le **pagó al chofer** el envío de esa venta
(``dcasa.envio.por.pagar`` «Pagado»: ese dinero ya salió); que la entrega ya no esté «Entregada»; volver a «En camino»
sin chofer; volver a «Mandado, sin tomar» lo que la sincronía cerraría enseguida (salida validada con «Listo en bodega»
apagado y sin chofer antes); la venta o la salida canceladas; y, para Gerencia, lo cerrado hace más de 7 días
(«pídeselo a un administrador»; un administrador siempre puede).

**Nunca toca inventario, facturas ni pagos de la clienta**: solo la entrega, su libro, una nota interna en la venta y
las
etiquetas.
"""
import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..motor import reglas
from ..motor import tablero as motor
from .tablero_mover import exigir_mover, puede_mover

_logger = logging.getLogger(__name__)


def es_admin(env):
    """Un administrador (o el servidor): deshace sin la ventana de 7 días."""
    return env.su or env.user.has_group('base.group_system')


class DcasaChoferEntregaDeshacer(models.Model):
    _inherit = 'dcasa.chofer.entrega'

    puede_deshacer = fields.Boolean('Puede deshacer «Entregado»', compute='_compute_puede_deshacer')

    @api.depends('estado', 'cerrada_el')
    @api.depends_context('uid')
    def _compute_puede_deshacer(self):
        quien = puede_mover(self.env)
        admin = es_admin(self.env)
        ahora = fields.Datetime.now()
        for entrega in self:
            entrega.puede_deshacer = bool(
                quien and entrega.estado == 'entregada'
                and (admin or (entrega.cerrada_el and ahora - entrega.cerrada_el <= timedelta(
                    days=motor.DIAS_DESHACER))))

    # ------------------------------------------------------------------------
    # Qué lo impide
    # ------------------------------------------------------------------------

    def _pagado_al_chofer(self):
        """El texto de lo que ya se le pagó al chofer por el envío de esta venta (vacío si nada). Lo contesta quien
        lleve la cuenta por chofer; aquí el envío se le paga solo al motorizado (``dcasa_envios``) y no se deshace."""
        self.ensure_one()
        return ''

    def _texto_quita_el_viaje(self, cola='', corto=False):
        """«Esto le quita el viaje (y el pago) a Luis.» «(y el pago)» solo si la tienda lleva los envíos por pagar."""
        self.ensure_one()
        entrega = self.sudo()
        que = self.env._('el viaje (y el pago)') if entrega._envios_por_pagar_encendidos() else self.env._('el viaje')
        if corto:
            return self.env._('Le quita %(que)s a %(chofer)s.', que=que, chofer=entrega.chofer_id.name)
        return self.env._('Esto le quita %(que)s a %(chofer)s.', que=que, chofer=entrega.chofer_id.name) + cola

    def _se_cerraria_sola(self):
        """¿Al volver a «Mandado, sin tomar» la sincronía la cerraría como «Bodega la despachó sin chofer»? (Salida
        validada, «Listo en bodega» apagado y ningún chofer la llevó antes.)"""
        self.ensure_one()
        return (self.picking_id.state == 'done' and not self._ya_salio_antes() and not self._listo_en_bodega())

    def _problema_de_deshacer(self, destino, nota=None):
        """Por qué no se puede deshacer hacia la columna ``destino`` (``None`` si se puede). ``nota`` ``None``: no se
        revisa todavía (antes de abrir la ventana)."""
        self.ensure_one()
        entrega = self.sudo()
        problema = motor.problema_de_deshacer(
            entrega.estado, destino, cerrada_el=entrega.cerrada_el, ahora=fields.Datetime.now(),
            es_admin=es_admin(self.env), tiene_chofer=bool(entrega.chofer_id), nota=nota,
            pagado=entrega._pagado_al_chofer() if entrega.estado == 'entregada' else '')
        if problema:
            return problema
        picking, orden = entrega.picking_id, entrega.order_id
        if picking.state == 'cancel' or orden.state == 'cancel':
            return self.env._('La venta o la salida de bodega se cancelaron: no hay entrega que deshacer.')
        if destino == 'sin_tomar' and entrega._se_cerraria_sola():
            return self.env._('Con «Listo en bodega» apagado, una salida validada que ningún chofer llevó se cierra '
                              'sola como «Bodega la despachó sin chofer». Devuélvelo a «La clienta no estaba / '
                              'reprogramar».')
        return None

    # ------------------------------------------------------------------------
    # Deshacer
    # ------------------------------------------------------------------------

    def _deshacer_entregado(self, destino, nota, usuario=None):
        """Devuelve esta entrega «Entregada» a la columna ``destino`` (``en_camino``, ``sin_tomar`` o
        ``reprogramar``) con ``nota`` (obligatoria). Todo o nada. Devuelve ``{'mensaje', 'avisos'}``."""
        self.ensure_one()
        exigir_mover(self.env)
        usuario = usuario or self.env.user
        nota = reglas.nota_limpia(nota or '')
        entrega = self.sudo()
        entrega.invalidate_recordset()
        problema = entrega.with_env(self.env)._problema_de_deshacer(destino, nota)
        if problema:
            raise UserError(problema)
        a = motor.DESHACER[destino]
        chofer = entrega.chofer_id
        antes = {'tomada_el': entrega.tomada_el, 'en_camino_el': entrega.en_camino_el}
        nombre = motor.NOMBRES_ETAPA[destino]
        # Queda escrito a quién se le quitó el viaje (y, con él, lo que se le paga) y quién lo hizo.
        quita = ' ' + entrega._texto_quita_el_viaje(corto=True) if chofer and a != 'tomada' else ''
        texto = self.env._('Se deshizo «Entregado» (lo hizo %(quien)s): vuelve a «%(adonde)s».%(quita)s Motivo: '
                           '%(nota)s', quien=usuario.name, adonde=nombre, quita=quita, nota=nota)
        with self.env.cr.savepoint():
            entrega._transicion(
                a, 'entregada', tipo=reglas.TIPO_DESHACE, origen='gerencia', chofer_de=chofer,
                chofer_a=chofer if a in ('tomada', 'no_estuvo') else None, usuario=usuario, nota=texto,
                aviso=self.env._('Esta entrega cambió mientras la deshacías: vuelve a mirarla.'))
            marcas = {'entregada_a_mano_por_id': False}
            ahora = fields.Datetime.now()
            if a == 'tomada':
                # Sigue con su chofer como iba: desde cuándo la tenía y si ya había salido.
                marcas.update(tomada_el=antes['tomada_el'] or ahora, en_camino_el=antes['en_camino_el'])
            elif a == 'disponible':
                # Otra vez en la lista de los choferes, como mandada por quien lo deshizo (en «solo lo que manda la
                # Zona o Gerencia» la sincronía no la quita).
                marcas.update(tomada_el=False, en_camino_el=False, mandada_el=ahora, mandada_por_id=usuario.id)
            entrega.write(marcas)
        entrega._anotar_en_la_venta(self.env._('«Entregado» deshecho (vuelve a «%s»)', nombre), usuario.name, nota)
        entrega._deshacer_lo_que_siguio()
        if a == 'tomada':
            mensaje = self.env._('Listo: %(numero)s ya no está entregado; sigue «En camino» con %(chofer)s.',
                                 numero=entrega.name, chofer=chofer.name)
        else:
            mensaje = self.env._('Listo: %(numero)s ya no está entregado; quedó en «%(adonde)s».',
                                 numero=entrega.name, adonde=nombre)
        avisos = self.env['dcasa.chofer.entrega']._avisos_whatsapp(entrega, chofer) if a == 'tomada' and chofer \
            else []
        return {'mensaje': mensaje, 'avisos': avisos}

    def _deshacer_lo_que_siguio(self):
        """Lo que se puso al marcar «Entregado» y depende de él: la foto del tablero y la etiqueta de venta automática
        («Ya tiene su pedido» / «Completado») de los chats y del caso de quien reparte de esta venta. Nunca hace
        fallar el
        deshacer (cada parte en su savepoint); lo que no se pudo, lo arregla el cron del tablero."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                self.env['dcasa.chofer.tablero']._refrescar_entregas(self)
        except Exception:  # noqa: BLE001 - el tablero es una foto
            _logger.warning('Choferes: no se pudo poner al día el tablero tras deshacer %s.', self.name, exc_info=True)

    # ------------------------------------------------------------------------
    # El botón «Deshacer entregado» (ficha de la entrega y lista del Historial)
    # ------------------------------------------------------------------------

    def action_deshacer_entregado(self):
        """Abre la ventana chica (``dcasa.chofer.mover``) para escoger adónde vuelve y escribir por qué. Lo que lo
        impide se dice antes de abrirla."""
        exigir_mover(self.env)
        self.ensure_one()
        self.check_access('read')
        entrega = self.sudo()
        if entrega.estado != 'entregada':
            raise UserError(motor.NO_DESHACER_NO_ENTREGADA)
        # Lo que no depende de la columna escogida (ni de la nota) se dice ya.
        destino = 'en_camino' if entrega.chofer_id else 'sin_tomar'
        problema = motor.problema_de_deshacer(
            entrega.estado, destino, cerrada_el=entrega.cerrada_el, ahora=fields.Datetime.now(),
            es_admin=es_admin(self.env), tiene_chofer=bool(entrega.chofer_id), pagado=entrega._pagado_al_chofer())
        if problema:
            raise UserError(problema)
        return {'type': 'ir.actions.act_window', 'name': self.env._('%s: deshacer «Entregado»', self.name),
                'res_model': 'dcasa.chofer.mover', 'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new',
                'context': {'default_entrega_id': self.id, 'default_deshacer_a': destino}}
