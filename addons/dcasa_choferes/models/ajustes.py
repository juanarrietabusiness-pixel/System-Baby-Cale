"""Los ajustes de las entregas de los choferes: una sola ficha (Envíos › Ajustes de los choferes).

Trae:

* **Cuántos minutos puede estar un pedido disponible sin que ningún chofer lo tome** antes de avisar a Bodega
  (``dcasa.chofer.entrega._avisar_sin_tomar``). De fábrica son 20; **0 apaga el aviso**. Bodega sigue pudiendo despachar
  sin chofer: el aviso solo le avisa, no la obliga a nada.
* **Cuántos pedidos puede llevar un chofer a la vez** (``dcasa.chofer.entrega._exigir_cupo``). **0 = sin tope**, y es
  lo de fábrica: nadie ha dado una cifra, así que no hay otra.

* **Qué pedidos ven los choferes** (``modo_ofrecer``): «Solo los que manda quien reparte o Gerencia» (de fábrica:
  decisión
  de la dueña, 2026-12-11) o «Todos los listos y pagados» (como era). En el primero, un pedido listo NO aparece solo
  en la lista del chofer: aparece cuando quien reparte o Gerencia lo manda (botón «Mandar al chofer»).
* **Con un solo chofer, asignárselo directo** (``mandar_asigna_si_hay_uno``): al mandar un pedido, si hay un único
  chofer con ficha activa y PIN, queda asignado a él (y no solo ofrecido).
* **Orden de la lista del chofer** (``orden_lista``): «Por zona; dentro de cada zona, el más antiguo primero» (de
  fábrica desde el 2026-12-12), por cercanía a la bodega (la fábrica de antes), más antiguo primero o más lejos
  primero.
* **Avisar por correo cuando el pedido va en camino** (``avisar_correo_en_camino``): encendido de fábrica. Cuando el
  pedido pasa a lo que la clienta ve como «En camino» y la clienta tiene correo, le llega un correo corto (una sola vez
  por entrega). No manda nada por WhatsApp. Sale por la capa de ``dcasa_correo``: sigue apagado mientras los correos a
  clientes estén apagados y nunca sale de staging.

Los cambian Gerencia y los administradores (nadie más tiene permiso de escribirlos) y cada cambio queda en el rastro
de la ficha.

No hay botones ni métodos públicos: la pantalla es un formulario común y el permiso lo da el ACL del modelo.
"""
from odoo import api, fields, models

from ..motor import reglas

AYUDA_MINUTOS = ('Si un pedido está disponible y ningún chofer lo toma en estos minutos, se le avisa UNA vez (por '
                 'oferta) a Bodega y a Gerencia (un mensaje en la salida de bodega). 0 apaga el aviso. Bodega '
                 'siempre puede despachar sin chofer.')
AYUDA_TOPE = ('Cuántos pedidos puede llevar un chofer a la vez (los que ha tomado y todavía no cierra). 0 = sin '
              'tope. Al llegar al tope, el chofer ve un mensaje claro y tiene que entregar o dejar uno para tomar '
              'otro. Si Gerencia o quien reparte le asignan un pedido, no cuenta como «tomar»: se le puede '
              'asignar aunque '
              'ya esté en el tope.')
AYUDA_MODO = ('«Solo los que manda quien reparte o Gerencia»: un pedido listo y pagado NO aparece solo en la '
              'lista de los '
              'choferes; aparece cuando quien reparte o Gerencia lo manda con el botón «Mandar al chofer». '
              '«Todos los listos y pagados»: como era, todo pedido listo y pagado completo se ofrece a los choferes.')
AYUDA_ASIGNA = ('Al mandar un pedido, si hay UN solo chofer con ficha activa y PIN puesto, el pedido queda asignado a '
                'él (lo ve en «Lo que llevas»). Apagado: solo se le ofrece y él lo toma. Con varios choferes '
                'siempre se ofrece a todos.')
AYUDA_ORDEN = ('Cómo salen ordenados los pedidos que ve el chofer. «Por zona; dentro de cada zona, el más antiguo '
               'primero» junta los pedidos de la misma zona (para llevarlos en un solo viaje) y en cada zona pone '
               'arriba el que lleva más tiempo esperando; los que no tienen zona van al final. Las otras: por '
               'cercanía a la bodega, el que llegó primero arriba, o el más lejos arriba.')
AYUDA_CORREO_EN_CAMINO = (
    'Viene apagado: es un correo a las clientas y lo enciende Gerencia. '
    'Cuando el pedido pasa a «En camino» (el chofer lo toma o Gerencia o quien reparte se lo asignan), la '
    'clienta que tiene '
    'correo en su ficha recibe un correo corto que dice que su pedido va en camino. Una sola vez por entrega. No lleva '
    'el nombre ni el teléfono del chofer ni dinero. Si falla el envío, el chofer no se entera: su pedido sigue igual. '
    'No sale si los correos a clientes están apagados (Ventas › Configuración › Correo a clientes).')
AYUDA_LISTO_EN_BODEGA = (
    'Encendido (así en el origen, 19 dic 2026): validar la salida de bodega quiere decir que el pedido está LISTO EN '
    'BODEGA, no entregado. Si el pedido va a domicilio y está pagado completo, su entrega del chofer sigue abierta '
    '(no se cierra como «Bodega la despachó sin chofer») y «Mandar al chofer» funciona aunque la salida ya esté '
    'validada. «Entregado» lo marca el chofer en su pantalla; si no lo hizo, Gerencia o quien reparte lo '
    'marcan a mano con '
    'una nota. Apagado: como era antes (validar la salida cerraba la entrega del chofer).')
AYUDA_VENDEDORAS_VEN_ENVIOS = (
    'Apagado de fábrica: solo quien reparte, Gerencia y los administradores ven en la venta y en «Entregas '
    'pendientes» dónde va cada envío (Pagado → Listo en bodega → Con el chofer → En camino → Entregado) y usan «Mandar '
    'al chofer». Encendido: las vendedoras también lo ven y también mandan pedidos al chofer.')


AYUDA_DIAS_HISTORIAL = (
    'Cuántos días atrás ve el chofer, en la pestaña «Historial» de su celular, los viajes que ya cerró (sin dirección '
    'ni teléfono). De fábrica 7. Solo cambia lo que él ve: en el sistema no se borra nada.')


class DcasaChoferAjustes(models.Model):
    _name = 'dcasa.chofer.ajustes'
    _description = 'Ajustes de las entregas de los choferes (una sola ficha)'
    _inherit = ['mail.thread']

    name = fields.Char('Ajustes', default='Ajustes de los choferes', readonly=True)
    minutos_sin_tomar = fields.Integer(
        'Minutos antes de avisar a Bodega', required=True, tracking=True,
        default=reglas.MINUTOS_SIN_TOMAR_DE_FABRICA, help=AYUDA_MINUTOS)

    max_pedidos_a_la_vez = fields.Integer(
        'Pedidos que un chofer puede llevar a la vez', required=True, tracking=True,
        default=reglas.TOPE_PEDIDOS_DE_FABRICA, help=AYUDA_TOPE)

    modo_ofrecer = fields.Selection(
        reglas.MODOS_OFRECER, 'Qué pedidos ven los choferes', required=True, tracking=True,
        default=reglas.MODO_OFRECER_DE_FABRICA, help=AYUDA_MODO)
    mandar_asigna_si_hay_uno = fields.Boolean(
        'Con un solo chofer, asignárselo directo', default=True, tracking=True, help=AYUDA_ASIGNA)
    orden_lista = fields.Selection(
        reglas.ORDENES_LISTA, 'Orden de la lista del chofer', required=True, tracking=True,
        default=reglas.ORDEN_LISTA_DE_FABRICA, help=AYUDA_ORDEN)
    avisar_correo_en_camino = fields.Boolean(
        'Avisar por correo cuando el pedido va en camino', default=False, tracking=True, help=AYUDA_CORREO_EN_CAMINO)
    # «Listo en bodega» (así en el origen, 19 dic 2026): validar la salida no es «Entregado».
    listo_en_bodega = fields.Boolean(
        'Validar la salida de bodega es «Listo en bodega»', default=True, tracking=True, help=AYUDA_LISTO_EN_BODEGA)
    listo_en_bodega_desde = fields.Datetime(
        'Vale para las salidas validadas desde', readonly=True, default=fields.Datetime.now,
        help='Las salidas validadas antes de esta fecha no se ofrecen solas a los choferes (son de antes del cambio). '
             'Igual se pueden mandar con «Mandar al chofer».')
    vendedoras_ven_envios = fields.Boolean(
        'Las vendedoras ven y organizan envíos', default=False, tracking=True,
        help=AYUDA_VENDEDORAS_VEN_ENVIOS)

    dias_historial = fields.Integer(
        'Días de historial que ve el chofer', required=True, tracking=True, default=reglas.DIAS_HISTORIAL,
        help=AYUDA_DIAS_HISTORIAL)

    _dias_historial_validos = models.Constraint(
        f'CHECK(dias_historial >= 1 AND dias_historial <= {reglas.MAX_DIAS_HISTORIAL})',
        f'Los días de historial van de 1 a {reglas.MAX_DIAS_HISTORIAL}.')
    _tope_valido = models.Constraint(
        f'CHECK(max_pedidos_a_la_vez >= 0 AND max_pedidos_a_la_vez <= {reglas.MAX_TOPE_PEDIDOS})',
        f'El tope va de 0 (sin tope) a {reglas.MAX_TOPE_PEDIDOS} pedidos.')
    _minutos_validos = models.Constraint(
        f'CHECK(minutos_sin_tomar >= 0 AND minutos_sin_tomar <= {reglas.MAX_MINUTOS_SIN_TOMAR})',
        'Los minutos van de 0 (aviso apagado) a 1440 (un día).')

    @api.model
    def _minutos_sin_tomar_vigentes(self):
        """Los minutos que valen hoy: los de la ficha o, si la ficha no está, los de fábrica (20). Con ``sudo``: lo
        lee el sistema, no quien llama."""
        ficha = self.sudo().search([], order='id', limit=1)
        return ficha.minutos_sin_tomar if ficha else reglas.MINUTOS_SIN_TOMAR_DE_FABRICA

    @api.model
    def _tope_pedidos_vigente(self):
        """El tope que vale hoy (0 = sin tope): el de la ficha o, si la ficha no está o trae algo que no sirve, sin
        tope. Con ``sudo``: lo lee el sistema, no quien llama."""
        ficha = self.sudo().search([], order='id', limit=1)
        tope = ficha.max_pedidos_a_la_vez if ficha else reglas.TOPE_PEDIDOS_DE_FABRICA
        return tope if reglas.tope_valido(tope) else reglas.TOPE_PEDIDOS_DE_FABRICA

    @api.model
    def _modo_ofrecer_vigente(self):
        """«zona» o «todos»: el de la ficha o, si la ficha no está o trae algo que no sirve, el de fábrica (solo los que
        manda quien reparte). Con ``sudo``: lo lee el sistema, no quien llama."""
        ficha = self.sudo().search([], order='id', limit=1)
        return reglas.modo_ofrecer_vigente(ficha.modo_ofrecer if ficha else None)

    @api.model
    def _orden_lista_vigente(self):
        """El orden de la lista del chofer que vale hoy (por cercanía si la ficha no está o no sirve)."""
        ficha = self.sudo().search([], order='id', limit=1)
        return reglas.orden_lista_vigente(ficha.orden_lista if ficha else None)

    @api.model
    def _dias_historial_vigentes(self):
        """Cuántos días de historial ve el chofer: los de la ficha o, si la ficha no está o trae algo que no sirve, los
        de fábrica (7). Con ``sudo``: lo lee el sistema, no quien llama."""
        ficha = self.sudo().search([], order='id', limit=1)
        return reglas.dias_historial_vigentes(ficha.dias_historial if ficha else None)

    @api.model
    def _avisar_correo_en_camino_vigente(self):
        """¿Se le avisa por correo a la clienta cuando su pedido va en camino? Apagado de fábrica y si la ficha no está.
        Con ``sudo``: lo lee el sistema, no quien llama."""
        ficha = self.sudo().search([], order='id', limit=1)
        return bool(ficha.avisar_correo_en_camino) if ficha else False

    @api.model
    def _listo_en_bodega_vigente(self):
        """``(encendido, desde)``: si validar la salida es «Listo en bodega» y desde cuándo vale para lo que se ofrece
        solo. Mientras no haya ningún chofer registrado, apagado: la salida validada se sigue contando como entregada,
        como siempre, y nada cambia en las ventas (Baby Caleb, 2026-12-24). Con ``sudo``."""
        if not self.env['dcasa.chofer'].sudo().search_count([], limit=1):
            return False, None
        ficha = self.sudo().search([], order='id', limit=1)
        if not ficha:
            return True, None
        return bool(ficha.listo_en_bodega), ficha.listo_en_bodega_desde

    @api.model
    def _vendedoras_ven_envios_vigente(self):
        """¿Las vendedoras ven y organizan los envíos? Apagado de fábrica y si la ficha no está."""
        ficha = self.sudo().search([], order='id', limit=1)
        return bool(ficha.vendedoras_ven_envios) if ficha else False

    @api.model
    def _asigna_si_hay_uno_vigente(self):
        ficha = self.sudo().search([], order='id', limit=1)
        return bool(ficha.mandar_asigna_si_hay_uno) if ficha else True
