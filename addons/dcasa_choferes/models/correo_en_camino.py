"""El aviso «su pedido va en camino» por correo (así en el origen, 2026-12-12; docs/CHOFERES.md, «Aviso por correo».

**Cuándo.** En cuanto una entrega pasa a «tomada» (lo que la clienta ve en Mi cuenta como «En camino»): la toma el
chofer, la toma con otras en un lote o Gerencia o quien reparte se la asignan. El gancho está en el libro
(``correo_ganchos.py``), igual que el del aviso push: ``entrega.py`` no tiene ni una línea de correo. Un cambio de
chofer (``tomada → tomada``) NO avisa otra vez.

**Cómo.** Usa la capa de correo que ya existe (``dcasa_correo``): no hay otra. Aquí solo se ESCRIBE una fila en la
cola ``dcasa.correo.envio`` (tipo «camino», dentro de la misma transacción de quien toca el botón y en un savepoint);
después el cron de la cola arma el correo con el marco Baby Caleb (logo, titular, un botón, pie) y la cola de Odoo lo
manda por Resend. Así:

* **Un solo correo por entrega**, aunque el chofer toque dos veces o entre desde dos teléfonos: la llave de la cola es
  única (``camino:<entrega>``) y los segundos toques ni siquiera llegan al libro (el candado de ``_transicion``).
* **Si algo falla, la acción del chofer sigue**: encolar nunca lanza (savepoint, ``try`` y una advertencia en el
  registro); armar el correo se reintenta solo (hasta 3 veces) y, si no se puede, la fila queda «Falló» con su motivo
  (Ventas › Configuración › Correos a clientes); si Resend no responde, lo reintenta la cola de correo de Odoo.
  Ninguno de esos pasos toca la entrega, el pago ni el inventario.
* **Sin correo, no pasa nada**: una clienta sin correo bien escrito no recibe nada y tampoco queda ruido.
* **Interruptores**: el de Envíos › Ajustes de los choferes («Avisar por correo cuando el pedido va en camino»,
  encendido de fábrica) y los de siempre de ``dcasa_correo``: sin la clave de Resend, con «Enviar correos a clientes»
  apagado o fuera de producción (staging) no se encola ni sale nada. Si se apagan después de encolar, el correo no
  sale («Se apagó…»).
* **No sale si el pedido ya cambió** (ya lo entregaron, lo soltaron, se canceló): no se manda un aviso viejo. Si el
  chofer lo toma otra vez y el correo nunca salió, se vuelve a armar; uno que ya salió, nunca se repite.

Lo que dice sale de ``motor/correo_en_camino.py`` (las mismas palabras de Mi cuenta; sin chofer, sin dinero). Nada de
esto se manda por WhatsApp.
"""
import logging

from odoo import api, fields, models
from odoo.addons.dcasa_correo.models import correo_envio as cola

from ..motor import correo_en_camino as motor
from ..motor import entrega_visible as visible

_logger = logging.getLogger(__name__)

TIPO = 'camino'
# El botón del marco del correo: «Ver mi pedido» en Mi cuenta (ver ``DcasaCorreoEnCamino._boton``).
BOTON_PEDIDO = 'pedido'
CONTEXTO_BOTON = 'dcasa_correo_boton'
CONTEXTO_ENTREGA = 'dcasa_chofer_entrega_id'


class DcasaCorreoEnvioEnCamino(models.Model):
    _inherit = 'dcasa.correo.envio'

    tipo = fields.Selection(selection_add=[(TIPO, 'Pedido en camino')], ondelete={TIPO: 'cascade'})
    chofer_entrega_id = fields.Many2one(
        'dcasa.chofer.entrega', string='Entrega del chofer', readonly=True, index='btree_not_null',
        ondelete='set null', help='La entrega de la que sale el aviso «su pedido va en camino».')

    # ------------------------------------------------------------------
    # Encolar (dentro de la transacción de quien toma o asigna el pedido: solo una fila, nada más)
    # ------------------------------------------------------------------

    @api.model
    def _encolar_en_camino(self, entrega):
        """Deja en la cola el aviso «va en camino» de esta entrega. Devuelve el envío nuevo o un vacío (no hacía falta,
        ya estaba o falló). **Nunca lanza**: va en un savepoint con ``try`` y, si algo sale mal, deja una advertencia en
        el registro; quien toca el botón no se entera."""
        try:
            with self.env.cr.savepoint():
                return self._encolar_en_camino_o_fallar(entrega.sudo())
        except Exception:  # noqa: BLE001 - un correo nunca hace fallar la acción del chofer
            _logger.warning('DCASA_CORREO no se pudo encolar el aviso «va en camino» de la entrega %s: la entrega '
                            'sigue su curso.', entrega.id, exc_info=True)
            return self.browse()

    @api.model
    def _encolar_en_camino_o_fallar(self, entrega):
        vacio = self.browse()
        if not self.env['dcasa.chofer.ajustes']._avisar_correo_en_camino_vigente():
            return vacio
        correo = self.env['dcasa.correo']
        if not correo._activo_para_clientes():
            return vacio
        orden = entrega.order_id.sudo()
        if not correo._destino(orden):       # sin correo bien escrito: no pasa nada (y no queda ruido)
            return vacio
        envio = self.sudo()._crear_si_no_existe({
            'tipo': TIPO, 'huella': f'{TIPO}:{entrega.id}', 'order_id': orden.id, 'chofer_entrega_id': entrega.id,
            'partner_id': orden.partner_id.commercial_partner_id.id,
        }, rearmar=self._causas_que_se_rearman_en_camino())
        if envio:
            self.env.ref('dcasa_correo.ir_cron_dcasa_correo_cola').sudo()._trigger()
        return envio

    @api.model
    def _causas_que_se_rearman_en_camino(self):
        """Un aviso que NUNCA salió (se omitió porque el pedido cambió, porque se apagó el interruptor o porque faltaba
        el correo) vuelve a la cola si la entrega se toma otra vez. Uno que ya salió, nunca."""
        return tuple(cola.CAUSAS_DE_PAGO_QUE_SE_REARMAN) + tuple(cola.CAUSAS_QUE_SE_REARMAN)

    # ------------------------------------------------------------------
    # Procesar (cron, como superusuario)
    # ------------------------------------------------------------------

    def _procesar_uno(self):
        self.ensure_one()
        if self.tipo == TIPO:
            return self._procesar_en_camino()
        return super()._procesar_uno()

    def _procesar_en_camino(self):
        """Arma el correo y lo deja en la cola de Odoo. Lo que no corresponde (apagado, el pedido ya cambió, la clienta
        sin correo) se marca «No se envió» con su motivo; un error de verdad lo reintenta ``_procesar``."""
        correo = self.env['dcasa.correo']
        if not correo._activo_para_clientes():
            return self._omitir('apagado', self.env._('Se apagaron los correos antes de enviarlo.'))
        if not self.env['dcasa.chofer.ajustes']._avisar_correo_en_camino_vigente():
            return self._omitir('apagado', self.env._(
                'Se apagó «Avisar por correo cuando el pedido va en camino» antes de enviarlo.'))
        entrega, orden = self.chofer_entrega_id.sudo(), self.order_id.sudo()
        if not entrega or not orden or entrega.estado != 'tomada' or orden.state not in ('sale', 'done'):
            return self._omitir('cambio', self.env._(
                'El pedido cambió antes de avisar (ya se entregó, lo soltaron o se canceló): no se manda un aviso '
                'viejo.'))
        destino = correo._destino(orden)
        if not destino:
            return self._omitir('sin_correo', self.env._(
                'No se envió el aviso: falta el correo de %s o está mal escrito.', orden.partner_id.display_name))
        plantilla = self.env.ref('dcasa_choferes.plantilla_en_camino').with_context(**{CONTEXTO_ENTREGA: entrega.id})
        mensaje = correo._postear(
            orden.with_context(**{CONTEXTO_BOTON: BOTON_PEDIDO}), plantilla, destino, tipo=TIPO,
            titular=self.env._('SU PEDIDO VA EN CAMINO'))
        self.write({'estado': 'enviado', 'message_id': mensaje.id, 'correo': destino.email_normalized,
                    'causa': False, 'motivo': False})
        correo._disparar_cola()
        return True


class SaleOrderCorreoEnCamino(models.Model):
    _inherit = 'sale.order'

    def _dcasa_correo_en_camino_valores(self):
        """Lo que lee la plantilla «va en camino»: la lista blanca de ``motor/correo_en_camino.py`` (nada del chofer,
        nada de dinero). La entrega de la que sale el aviso viene en el contexto de la plantilla."""
        self.ensure_one()
        orden = self.sudo()
        entregas = self.env['dcasa.chofer.entrega'].sudo().search(
            [('order_id', '=', orden.id), ('estado', 'in', list(visible.ESTADOS_QUE_CUENTAN))], order='id')
        entrega_id = self.env.context.get(CONTEXTO_ENTREGA)
        posicion = entregas.ids.index(entrega_id) + 1 if entrega_id in entregas.ids else 1
        correo = self.env['dcasa.correo']
        return motor.contenido(correo._primer_nombre(orden.partner_id), orden.name, posicion, len(entregas))


class DcasaCorreoEnCamino(models.AbstractModel):
    _inherit = 'dcasa.correo'

    @api.model
    def _boton(self, registro):
        """El único botón del correo. Los de este módulo («va en camino») piden «Ver mi pedido» (el pedido en Mi
        cuenta); el contexto solo escoge entre los botones que ya existen, nunca trae una dirección. Lo demás, como
        siempre."""
        if (self.env.context.get(CONTEXTO_BOTON) == BOTON_PEDIDO and registro is not None
                and getattr(registro, '_name', '') == 'sale.order' and registro):
            enlaces = self._enlaces()
            url = f"{enlaces['compras']}/{registro[:1].id}" if enlaces.get('compras') else enlaces['cuenta']
            return {'texto': self.env._('Ver mi pedido'), 'url': url}
        return super()._boton(registro)
