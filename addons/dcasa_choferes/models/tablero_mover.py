"""Gerencia mueve una tarjeta del tablero de entregas de una columna a otra (así en el origen, 20 dic 2026).

«Los choferes le van cambiando el estado desde el panel, pero gerencia también debería por encima de ellos hacer ajustes
respecto a los estados de los envíos… arrastrarlo de un lugar a otro, cambiarle el estado a un pedido de forma
práctica». En la computadora se **arrastra** la tarjeta; en el celular (o con el teclado) cada tarjeta tiene
**«Mover a…»** con las mismas opciones (``static/src/tablero/``).

* **Nada nuevo por debajo**: cada movida es una de las acciones que ya existían (``motor/tablero.MOVIDAS``): «Mandar al
  chofer», asignar (``_asignar``), soltar (``_soltar``), volver a ofrecer (``_reofrecer``), «Reprogramar», «Entregado»
  a mano (``_marcar_a_mano``) y, desde «En camino», «Se devolvió» (como si lo marcara el chofer, pero con la nota de
  Gerencia). La única nueva es **quitar de la lista de los choferes** lo mandado que nadie ha tomado (``retira``:
  vuelve a «Por mandar»). Todas pasan por ``_transicion`` (compara y cambia en un solo ``UPDATE``) y dejan su fila en
  el libro con **origen Gerencia** y quién lo hizo.
* **Solo Gerencia y los administradores** (``puede_mover``); quien reparte, Bodega y las vendedoras ven el tablero
  como antes
  y el teléfono de los choferes no cambia.
* Lo que pide algo antes abre una ventana chica (``dcasa.chofer.mover``): escoger el chofer, escribir por qué se
  devolvió, confirmar «Entregado» o decir por qué se deshace un «Entregado». «Reprogramar» abre su ventana de siempre.
* Lo imposible no se hace y dice por qué (lo devuelto no se mueve, «Devuelto» solo desde «En camino»…).
* **Deshacer «Entregado»** (así en el origen, 20 dic 2026; ``models/deshacer.py``): desde «Entregado hoy» solo a
  «En camino» (el mismo chofer), «Mandado, sin tomar» o «La clienta no estaba / reprogramar», con nota obligatoria. Lo
  que lo impide (ya se le pagó el envío al chofer…) se dice antes de abrir la ventana.
* **Nunca toca inventario, facturas ni pagos**: solo la entrega del chofer y su libro (y una nota interna en la venta).
"""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from ..motor import reglas
from ..motor import tablero as motor
from .entrega import origen_del_panel
from .reprogramar import hoy_panama
from .tablero import SEGUNDOS_ENTRE_FOTOS, dia_panama


def puede_mover(env):
    """¿Mueve tarjetas del tablero? Gerencia y los administradores (y el servidor)."""
    return env.su or env.user._dcasa_es_gerencia()


def exigir_mover(env):
    if not puede_mover(env):
        raise AccessError(env._('Mover pedidos entre columnas del tablero es de Gerencia y de los administradores.'))


class DcasaChoferTableroMover(models.Model):
    _inherit = 'dcasa.chofer.tablero'

    # ------------------------------------------------------------------------
    # Lo que pide la pantalla
    # ------------------------------------------------------------------------

    @api.model
    def mover_opciones(self):
        """Lo que la pantalla necesita para arrastrar y para «Mover a…»: ``{'puede_mover', 'columnas', 'tabla'}``.
        A quien no es Gerencia ni administrador: ``puede_mover`` falso y nada más (ve el tablero como siempre)."""
        self.check_access('read')
        if not puede_mover(self.env):
            return {'puede_mover': False, 'columnas': [], 'tabla': {}}
        return {'puede_mover': True,
                'columnas': [{'clave': clave, 'nombre': nombre} for clave, nombre in motor.ETAPAS],
                'tabla': motor.tabla_de_movidas()}

    def mover(self, destino):
        """Soltar esta tarjeta en la columna ``destino``. Lo que no pide nada se hace ya; lo que pide algo devuelve la
        ventana que lo pide. ``{'hecho', 'mensaje', 'tipo', 'accion'}`` (``accion``: la ventana o el aviso a mostrar).
        Lo imposible no cambia nada y dice por qué (``hecho`` falso, ``tipo`` ``warning``)."""
        exigir_mover(self.env)
        if not isinstance(destino, str) or destino not in motor.NOMBRES_ETAPA:
            raise UserError(self.env._('Esa columna no existe.'))
        fila = self.exists()
        if len(fila) != 1:
            raise UserError(self.env._('Ese pedido ya no está en el tablero: actualiza.'))
        fila.check_access('read')
        etapa, estado, entrega = fila._donde_esta()
        movida = motor.movida(etapa, estado, destino)
        if not movida['accion']:
            return {'hecho': False, 'tipo': 'warning', 'mensaje': movida['motivo'], 'accion': False}
        if movida['accion'] in motor.ACCION_DESHACER:
            # Deshacer «Entregado»: lo que lo impide (el pago al chofer, la ventana de días…) se dice antes de abrir.
            problema = entrega.with_env(self.env)._problema_de_deshacer(motor.ACCION_DESHACER[movida['accion']])
            if problema:
                return {'hecho': False, 'tipo': 'warning', 'mensaje': problema, 'accion': False}
        if movida['pide'] == motor.PIDE_DIA:
            accion = fila.action_reprogramar() if not entrega else entrega.action_reprogramar()
            accion['context'] = dict(accion.get('context') or {}, dcasa_reprogramar_hoy=(
                movida['accion'] == 'reprogramar_hoy'))
            return {'hecho': False, 'tipo': 'info', 'mensaje': '', 'accion': accion}
        if movida['pide']:
            return {'hecho': False, 'tipo': 'info', 'mensaje': '', 'accion': {
                'type': 'ir.actions.act_window', 'name': self.env._('%(pedido)s: %(que)s', pedido=fila.pedido,
                                                                    que=movida['texto']),
                'res_model': 'dcasa.chofer.mover', 'view_mode': 'form', 'views': [(False, 'form')],
                'target': 'new', 'context': {'default_fila_id': fila.id, 'default_destino': destino}}}
        resultado = fila._mover_hacer(destino)
        return {'hecho': True, 'tipo': 'success', 'mensaje': resultado['mensaje'],
                'accion': fila._aviso_de_mover(resultado, cerrar=False)}

    # ------------------------------------------------------------------------
    # Dónde está de verdad y qué se hace
    # ------------------------------------------------------------------------

    def _donde_esta(self):
        """``(columna, estado, entrega)`` con lo que dice la entrega AHORA (no la foto, que puede tener un minuto)."""
        self.ensure_one()
        Entrega = self.env['dcasa.chofer.entrega'].sudo()
        entrega = self.entrega_id.sudo() or Entrega.search([('picking_id', '=', self.picking_id.id)], limit=1)
        if not entrega:
            return 'por_mandar', None, Entrega
        entrega.invalidate_recordset()
        columna = motor.etapa(entrega.estado, hoy=hoy_panama(self.env), reprogramada_para=entrega.reprogramada_para,
                              recibida=bool(entrega.recibida_en_bodega_el), cerrada_dia=dia_panama(entrega.cerrada_el))
        return columna, entrega.estado, entrega

    def _mover_hacer(self, destino, chofer=None, nota=''):
        """Hace la movida (``chofer`` y ``nota`` si los pide). Devuelve ``{'mensaje', 'avisos'}``. Todo o nada."""
        exigir_mover(self.env)
        self.ensure_one()
        etapa, estado, entrega = self._donde_esta()
        movida = motor.movida(etapa, estado, destino)
        if not movida['accion']:
            raise UserError(movida['motivo'])
        if movida['pide'] == motor.PIDE_DIA:
            raise UserError(self.env._('El día acordado se pone en la ventana de «Reprogramar».'))
        chofer = (chofer or self.env['dcasa.chofer']).sudo()
        nota = reglas.nota_limpia(nota or '')
        if movida['pide'] == motor.PIDE_CHOFER and not chofer:
            raise UserError(self.env._('Escoge el chofer.'))
        if movida['pide'] == motor.PIDE_NOTA:
            problema = (None if motor.nota_suficiente(nota) else motor.NO_DESHACER_NOTA) \
                if movida['accion'] in motor.ACCION_DESHACER else reglas.problema_de_nota('devuelta', nota)
            if problema:
                raise UserError(problema)
        with self.env.cr.savepoint():
            resultado = getattr(self, '_mover_' + movida['accion'])(entrega, chofer, nota)
        resultado.setdefault('avisos', [])
        return resultado

    def _firma(self, nota=''):
        texto = self.env._('Movido en el tablero por %s.', self.env.user.name)
        return f'{texto} {nota}' if nota else texto

    def _mover_mandar(self, entrega, chofer, nota):
        usuario = self.env.user
        if entrega:
            return entrega.with_env(self.env)._mandar_entrega(usuario)
        return self.env['dcasa.chofer.entrega']._mandar_orden(self.order_id, usuario)

    def _entrega_de_la_salida(self):
        entrega = self.env['dcasa.chofer.entrega'].sudo().search([('picking_id', '=', self.picking_id.id)], limit=1)
        entrega.invalidate_recordset()
        return entrega

    def _dar_a(self, entrega, chofer, nota):
        """Se la da a ``chofer`` (si ya la lleva él, no hace nada)."""
        if entrega.estado == 'tomada' and entrega.chofer_id == chofer:
            return
        if entrega.estado not in ('disponible', 'tomada'):
            raise UserError(self.env._('%(numero)s está «%(estado)s»: no se le puede dar a un chofer.',
                                       numero=entrega.name, estado=reglas.NOMBRES.get(entrega.estado, '')))
        entrega.with_env(self.env)._asignar(chofer, self._firma(nota))

    def _con_chofer(self, entrega, chofer):
        return {'mensaje': self.env._('Listo: %(numero)s quedó con %(chofer)s.', numero=entrega.name,
                                      chofer=chofer.name),
                'avisos': self.env['dcasa.chofer.entrega']._avisos_whatsapp(entrega, chofer)}

    def _mover_mandar_asignar(self, entrega, chofer, nota):
        self._mover_mandar(entrega, chofer, nota)
        entrega = self._entrega_de_la_salida()
        if not entrega:
            raise UserError(self.env._('No se pudo mandar este pedido al chofer: vuelve a intentarlo.'))
        self._dar_a(entrega, chofer, nota)
        return self._con_chofer(entrega, chofer)

    def _mover_asignar(self, entrega, chofer, nota):
        if entrega.estado == 'tomada' and entrega.chofer_id == chofer:
            raise UserError(self.env._('%s ya lleva este pedido.', chofer.name))
        self._dar_a(entrega, chofer, nota)
        return self._con_chofer(entrega, chofer)

    def _mover_reofrecer(self, entrega, chofer, nota):
        entrega.with_env(self.env)._reofrecer(self._firma(nota))
        return {'mensaje': self.env._('Listo: %s está otra vez en la lista de los choferes (otro intento).',
                                      entrega.name)}

    def _mover_reofrecer_asignar(self, entrega, chofer, nota):
        entrega.with_env(self.env)._reofrecer(self._firma(nota))
        self._dar_a(entrega, chofer, nota)
        return self._con_chofer(entrega, chofer)

    def _mover_soltar(self, entrega, chofer, nota):
        antes = entrega.chofer_id.name
        entrega.with_env(self.env)._soltar(self._firma(nota))
        return {'mensaje': self.env._('Listo: %(chofer)s ya no lleva %(numero)s; está en la lista para que lo tome '
                                      'otro.', chofer=antes, numero=entrega.name)}

    def _mover_retirar(self, entrega, chofer, nota):
        """Lo mandado que nadie ha tomado vuelve a «Por mandar»: los choferes dejan de verlo. Solo con «Solo los que
        manda quien reparte o Gerencia» (con «todos los listos» la sincronía lo volvería a ofrecer en cinco minutos)."""
        if self.env['dcasa.chofer.ajustes']._modo_ofrecer_vigente() != reglas.MODO_ZONA:
            raise UserError(self.env._(
                'Con «Todos los listos y pagados» (Envíos › Ajustes de los choferes) lo listo se les ofrece solo a los '
                'choferes: volvería a su lista en unos minutos. Para que no salga, reprogramalo.'))
        entrega._transicion(
            'pendiente', 'disponible', tipo='retira', origen=origen_del_panel(self.env), usuario=self.env.user,
            nota=self._firma(nota), aviso=self.env._('Este pedido cambió mientras lo movías: vuelve a mirarlo.'))
        entrega.write({'mandada_el': False, 'mandada_por_id': False})
        return {'mensaje': self.env._('Listo: %s salió de la lista de los choferes y está en «Por mandar».',
                                      entrega.name)}

    def _mover_devolver(self, entrega, chofer, nota):
        """«Se devolvió» desde Gerencia (el chofer no lo marcó): lo mismo que si lo marcara él (aviso a Bodega y a
        Gerencia, nota en la venta), con quién lo hizo."""
        quien = entrega.chofer_id
        entrega._transicion(
            'devuelta', 'tomada', tipo='devuelve', origen=origen_del_panel(self.env), chofer_de=quien,
            chofer_a=quien, usuario=self.env.user, nota=self._firma(nota),
            aviso=self.env._('Este pedido cambió mientras lo movías: vuelve a mirarlo.'))
        entrega._anotar_en_la_venta(reglas.RESULTADOS['devuelta']['texto'], self.env.user.name, nota)
        entrega._avisar_devuelta(quien.name or self.env.user.name, nota)
        return {'mensaje': self.env._('Listo: %s quedó «Devuelto». Se avisó a Bodega: cuando llegue, «Recibido en '
                                      'bodega».', entrega.name)}

    def _mover_entregar(self, entrega, chofer, nota):
        """«Entregado» a mano (el mismo de la venta): la salida de bodega tiene que estar validada."""
        if not entrega:
            salida = self.picking_id.sudo()
            if salida.state != 'done':
                raise UserError(self.env._('Primero Bodega tiene que validar la salida %s (Listo en bodega).',
                                           salida.name))
            entrega = self.env['dcasa.chofer.entrega'].sudo().create({
                'picking_id': salida.id, 'order_id': salida.sale_id.id, 'company_id': salida.company_id.id,
                'estado': 'pendiente'})
            self.env['dcasa.chofer.evento']._asentar(
                entrega, 'ofrece', de=False, a='pendiente', origen=origen_del_panel(self.env), usuario=self.env.user,
                nota=self.env._('Nunca se mandó al chofer.'))
        entrega.with_env(self.env)._marcar_a_mano(self._firma(nota), usuario=self.env.user)
        return {'mensaje': self.env._('Listo: %s quedó entregado, marcado a mano por ti.', entrega.name)}

    def _mover_deshacer(self, entrega, destino, nota):
        """Deshacer «Entregado» desde «Entregado hoy» (``models/deshacer.py``), con la nota de Gerencia."""
        return entrega.with_env(self.env)._deshacer_entregado(destino, nota, usuario=self.env.user)

    def _mover_deshacer_en_camino(self, entrega, chofer, nota):
        return self._mover_deshacer(entrega, 'en_camino', nota)

    def _mover_deshacer_sin_tomar(self, entrega, chofer, nota):
        return self._mover_deshacer(entrega, 'sin_tomar', nota)

    def _mover_deshacer_reprogramar(self, entrega, chofer, nota):
        return self._mover_deshacer(entrega, 'reprogramar', nota)

    @api.model
    def _aviso_de_mover(self, resultado, cerrar=True):
        """El aviso (con los enlaces de WhatsApp, que no envían nada solos)."""
        enlaces = [{'label': self.env._('Avisar a %s por WhatsApp', aviso['chofer']), 'url': aviso['enlace']}
                   for aviso in resultado.get('avisos') or []]
        mensaje = resultado['mensaje']
        if enlaces:
            mensaje = mensaje.replace('%', '%%') + ''.join(' %s' for _ in enlaces)
        params = {'title': self.env._('Tablero de entregas'), 'message': mensaje, 'links': enlaces,
                  'sticky': bool(enlaces), 'type': 'success'}
        if cerrar:
            params['next'] = {'type': 'ir.actions.act_window_close'}
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': params}

    # ------------------------------------------------------------------------
    # El historial y la foto al cambiar el día
    # ------------------------------------------------------------------------

    @api.model
    def action_historial(self):
        """«Historial»: lo que ya salió del tablero (entregado, devuelto y recibido, «ya no hace falta»), del más
        reciente al más viejo, con su libro. Nada se borra: el tablero solo deja de mostrarlo."""
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': self.env._('Historial de entregas'),
                'res_model': 'dcasa.chofer.entrega', 'view_mode': 'list,form',
                'views': [(False, 'list'), (False, 'form')], 'target': 'current',
                'search_view_id': [self.env.ref('dcasa_choferes.vista_chofer_entrega_buscar').id],
                'context': {'search_default_cerradas': 1}}

    @api.model
    def _foto_de_otro_dia(self):
        """¿La foto quedó del día anterior? (Algo de «Entregado hoy» que ya no es de hoy, o lo reprogramado cuyo día
        llegó.) Así, a la medianoche de Panamá, el primero que abre el tablero lo ve limpio aunque el cron no haya
        pasado."""
        hoy = hoy_panama(self.env)
        return bool(self.sudo().search_count([
            '|', '&', ('etapa', '=', 'entregada_hoy'), ('dia', '<', hoy),
            '&', '&', ('etapa', '=', 'reprogramar'), ('estado', '=', 'pendiente'), ('reprogramada_para', '<=', hoy)],
            limit=1))

    @api.model
    def _refrescar_si_hace_falta(self, cada=SEGUNDOS_ENTRE_FOTOS):
        if self._foto_de_otro_dia():
            return self._refrescar()
        return super()._refrescar_si_hace_falta(cada)


class DcasaChoferMover(models.TransientModel):
    _name = 'dcasa.chofer.mover'
    _description = 'Mover un pedido del tablero de entregas (Gerencia)'

    # Una tarjeta del tablero (``fila_id`` + ``destino``) o, para «Deshacer entregado» desde la ficha de la entrega o el
    # «Historial» (lo entregado otro día ya no está en el tablero), la entrega (``entrega_id`` + ``deshacer_a``).
    fila_id = fields.Many2one('dcasa.chofer.tablero', 'Tarjeta del tablero', readonly=True, ondelete='cascade')
    destino = fields.Selection(motor.ETAPAS, 'A la columna', readonly=True)
    entrega_id = fields.Many2one('dcasa.chofer.entrega', 'Entrega', readonly=True, ondelete='cascade')
    deshacer_a = fields.Selection(motor.DESHACER_OPCIONES, 'Vuelve a')
    deshace = fields.Boolean(compute='_compute_movida')
    pide = fields.Char(compute='_compute_movida')
    que = fields.Char('Qué se hace', compute='_compute_movida')
    pedido = fields.Char(compute='_compute_movida')
    chofer_ahora = fields.Char('Lo lleva', compute='_compute_movida')
    # Deshacer un «Entregado» le quita el viaje (y lo que se le paga por él) al chofer que lo entregó: se dice antes.
    aviso_quita = fields.Char(compute='_compute_movida')
    chofer_id = fields.Many2one('dcasa.chofer', 'Chofer', domain=[('estado', '=', 'activo')])
    nota = fields.Text('Nota')

    @api.depends('fila_id', 'destino', 'entrega_id', 'deshacer_a')
    def _compute_movida(self):
        for ventana in self:
            pide = que = False
            deshace = False
            pedido = chofer = False
            entregada = self.env['dcasa.chofer.entrega']
            adonde = False
            if ventana.fila_id:
                fila = ventana.fila_id.sudo()
                pedido, chofer = fila.pedido, fila.chofer
                if ventana.destino:
                    etapa, estado, entrega = fila._donde_esta()
                    movida = motor.movida(etapa, estado, ventana.destino)
                    pide, que = movida['pide'] or False, movida['texto'] or movida.get('motivo') or False
                    deshace = movida['accion'] in motor.ACCION_DESHACER
                    entregada = entrega if deshace else entregada
                    adonde = motor.ACCION_DESHACER.get(movida['accion'])
            elif ventana.entrega_id:
                entrega = ventana.entrega_id.sudo()
                pedido, chofer = entrega.order_id.name or entrega.name, entrega.chofer_id.name or False
                pide, deshace = motor.PIDE_NOTA, True
                que = self.env._('Deshacer «Entregado» de %s', entrega.name)
                entregada, adonde = entrega, ventana.deshacer_a
            quita = False
            # Solo cuando de verdad pierde el viaje: a «En camino» lo conserva. El pago se nombra si la tienda lleva
            # los envíos por pagar (un envío ya pagado no llega aquí: deshacerlo está bloqueado antes).
            if entregada.estado == 'entregada' and entregada.chofer_id and adonde and adonde != 'en_camino':
                quita = entregada._texto_quita_el_viaje(' ' + self.env._('Queda escrito que lo hiciste tú.'))
            ventana.update({'pide': pide, 'que': que, 'deshace': deshace, 'pedido': pedido, 'chofer_ahora': chofer,
                            'aviso_quita': quita})

    def action_mover(self):
        exigir_mover(self.env)
        self.ensure_one()
        if self.fila_id:
            self.fila_id.check_access('read')
            resultado = self.fila_id._mover_hacer(self.destino, chofer=self.chofer_id, nota=self.nota or '')
            return self.fila_id._aviso_de_mover(resultado)
        if not self.entrega_id:
            raise UserError(self.env._('Ese pedido ya no está: actualiza.'))
        self.entrega_id.check_access('read')
        if not self.deshacer_a:
            raise UserError(motor.NO_DESHACER_DESTINO)
        resultado = self.entrega_id._deshacer_entregado(self.deshacer_a, self.nota or '', usuario=self.env.user)
        aviso = self.env['dcasa.chofer.tablero']._aviso_de_mover(resultado)
        aviso['params']['title'] = self.env._('Deshacer «Entregado»')
        return aviso
