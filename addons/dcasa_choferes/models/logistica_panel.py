"""Inicio › «Entregas pendientes» partido en dos (así en el origen, 19 dic 2026).

Al tocar la cifra «Entregas pendientes» (por despachar o retirar) se abría solo la lista de salidas que Gerencia valida.
Ahora, para quien ve los envíos (``ve_envios``: quien reparte, Gerencia, administradores, la jefatura de Inventario y,
con su
ajuste, las vendedoras), la misma lista sale a la IZQUIERDA tal cual y a la DERECHA un mini tablero de lo que ya
pasó a los choferes: listo en bodega por mandar, mandado sin tomar, con el chofer, en camino, la clienta no estaba,
devuelto y entregado hoy, con su cuenta y sus pedidos. El borde entre las dos se arrastra (``static/src/logistica``)
y el ancho se recuerda por persona en ese navegador; en el celular van una debajo de la otra.

* ``dcasa.tablero._entregas``: la cifra y el panel del Inicio abren la vista partida (``vista_lista``).
* ``dcasa.chofer.tablero.panel_logistica()``: lo que pinta el lado derecho (solo lectura, con la foto del tablero de
  entregas, que se pone al día a lo más una vez por minuto). ``panel_abrir(fila_id)``: abre la entrega, la venta o la
  salida de una fila.
"""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from ..motor import trazabilidad as traza
from .entrega import puede_mandar, ve_envios

FILAS_POR_GRUPO = 6
GRUPOS = [
    ('por_mandar', 'Listo en bodega: por mandar', 'fa-cubes'),
    ('sin_tomar', 'Mandado al chofer, sin tomar', 'fa-paper-plane'),
    ('con_chofer', 'Con el chofer', 'fa-user'),
    ('en_camino', 'En camino', 'fa-truck'),
    ('reprogramar', 'La clienta no estaba / reprogramar', 'fa-calendar'),
    ('devuelta', 'Devuelto', 'fa-undo'),
    ('entregada_hoy', 'Entregado hoy', 'fa-check'),
]


class DcasaTableroEntregasDivididas(models.AbstractModel):
    _inherit = 'dcasa.tablero'

    def _entregas(self, datos, hoy):
        super()._entregas(datos, hoy)
        if not datos.get('entregas') or not ve_envios(self.env):
            return
        vista = self.env.ref('dcasa_choferes.vista_entregas_pendientes_dividida', raise_if_not_found=False)
        if not vista:
            return
        datos['entregas']['accion']['vista_lista'] = vista.id
        for cifra in datos['cifras']:
            if cifra['clave'] == 'entregas':
                cifra['accion']['vista_lista'] = vista.id


class DcasaChoferTableroPanel(models.Model):
    _inherit = 'dcasa.chofer.tablero'

    @api.model
    def panel_logistica(self):
        """El mini tablero del lado derecho de «Entregas pendientes»: ``{'grupos': [{'clave', 'nombre', 'icono',
        'cuenta', 'filas'}], 'total', 'hora', 'puede_mandar'}``. Cada fila: el número de la venta, el nombre de pila, la
        zona, el chofer (nombre de pila), cuánto lleva y si va en rojo. Sin dinero, sin dirección ni teléfono."""
        if not ve_envios(self.env):
            raise AccessError(self.env._('Este tablero es de quien reparte, Gerencia y administración.'))
        Tablero = self.sudo()
        Tablero._refrescar_si_hace_falta()
        filas = Tablero.search([], order='desde asc, id asc')
        grupos = {clave: [] for clave, _n, _i in GRUPOS}
        for fila in filas:
            clave = fila.etapa
            if clave == 'en_camino':
                clave = 'en_camino' if fila.entrega_id.en_camino_el else 'con_chofer'
            if clave not in grupos:
                continue
            grupos[clave].append(fila)
        salida = []
        for clave, nombre, icono in GRUPOS:
            suyas = grupos[clave]
            salida.append({
                'clave': clave, 'nombre': nombre, 'icono': icono, 'cuenta': len(suyas),
                'filas': [self._panel_fila(fila, clave) for fila in suyas[:FILAS_POR_GRUPO]],
                'mas': max(len(suyas) - FILAS_POR_GRUPO, 0),
            })
        ahora = fields.Datetime.context_timestamp(self.with_context(tz='America/Panama'), fields.Datetime.now())
        usuario = self.env.user
        puede_tablero = usuario._dcasa_es_gerencia() or any(usuario.has_group(grupo) for grupo in (
            'base.group_system', 'dcasa_choferes.group_reparte', 'stock.group_stock_manager'))
        return {'grupos': salida, 'total': sum(g['cuenta'] for g in salida), 'hora': ahora.strftime('%H:%M'),
                'puede_mandar': puede_mandar(self.env), 'puede_tablero': puede_tablero}

    @api.model
    def _panel_fila(self, fila, clave):
        detalle = fila.falta or ''
        if clave == 'entregada_hoy' and fila.entrega_id.entregada_a_mano_por_id:
            detalle = self.env._('Marcado a mano por %s',
                                 traza.nombre_de_pila(fila.entrega_id.entregada_a_mano_por_id.name))
        elif clave == 'reprogramar' and fila.estado == 'no_estuvo':
            detalle = self.env._('No estuvo en casa')
        elif clave == 'por_mandar' and fila.picking_id.state == 'done' and not detalle:
            detalle = self.env._('Listo en bodega')
        return {
            'id': fila.id, 'pedido': fila.pedido or '', 'cliente': fila.cliente or '', 'zona': fila.zona or '',
            'chofer': traza.nombre_de_pila(fila.chofer), 'tiempo': fila.tiempo_txt or '', 'alerta': bool(fila.alerta),
            'detalle': detalle, 'para': fila.para_txt or '', 'web': bool(fila.web),
        }

    @api.model
    def panel_abrir(self, fila_id):
        """Abre lo de una fila del mini tablero: la entrega con su libro (si quien mira la puede leer), la venta o la
        salida de bodega."""
        if not ve_envios(self.env):
            raise AccessError(self.env._('Este tablero es de quien reparte, Gerencia y administración.'))
        if isinstance(fila_id, bool) or not isinstance(fila_id, int):
            raise UserError(self.env._('Ese pedido ya no está en el tablero.'))
        fila = self.sudo().browse(fila_id).exists()
        if not fila:
            raise UserError(self.env._('Ese pedido ya no está en el tablero: actualiza.'))
        for modelo, registro in (('dcasa.chofer.entrega', fila.entrega_id), ('sale.order', fila.order_id),
                                 ('stock.picking', fila.picking_id)):
            if registro and registro.with_env(self.env).has_access('read'):
                return {'type': 'ir.actions.act_window', 'res_model': modelo, 'res_id': registro.id,
                        'views': [(False, 'form')], 'target': 'current'}
        raise AccessError(self.env._('No tienes acceso a ese pedido.'))
