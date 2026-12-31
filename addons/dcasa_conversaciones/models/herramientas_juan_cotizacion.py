"""La herramienta ``cotizar`` de Juan: arma la cotización del cliente y le da el resumen corto para mandárselo.

Desde el pedido del jefe (2026-12-04, punto 1.1) la clienta recibe un **resumen corto** (cada producto con su cantidad
y lo que dice Odoo, el envío y el total) en vez del PDF; el PDF va solo si ella lo pide (``con_pdf``). El enlace de
pago va después de que confirma ese resumen (``cobro_del_pedido.py``, 2026-12-24). Y **una cotización por pedido**: si
la clienta cambia lo que lleva, se actualiza la cotización abierta del asistente en esta conversación en vez de armar
otra (S00022 y S00025 eran el mismo pedido). No
se actualiza la que tocó una persona del equipo (la sigue esa persona) ni la que ya está en pago (lo nuevo es otra).

Es la versión sin vendedora de «Cotización» de la pantalla de Conversaciones (``conversacion_panel_catalogo.py``) y
sigue las mismas reglas, más estrictas porque aquí no hay una persona revisando antes:

* Solo productos PUBLICADOS en la tienda, a precio de lista + ITBMS. No hay argumento de precio ni de descuento: lo que
  Odoo calcula (subtotal, ITBMS, total) es lo único que Juan puede decir. El código de algo que se vende sin estar
  publicado no se cotiza, pero tampoco se niega (``sin_publicar``: lo confirma una vendedora).
* Nunca confirma una venta, ni reserva existencias, ni cobra. Deja un borrador en Ventas que una vendedora revisa.
* Una talla agotada (o un producto agotado) no se cotiza (el dueño, 2026-12-17: solo se vende lo que hay): el «no» dice
  cuáles tallas sí hay, con su presentación, para ofrecer la que le sirva por el peso (``herramientas_juan_tallas.py``).
* Un producto «Combo» de Odoo (plan del 2026-12-17) se cotiza con la talla escogida de cada parte en «opcion»
  (``herramientas_juan_combos.py``): la línea del combo y una línea por parte, como la arma Odoo; sin la talla, o con
  una agotada, no se arma nada.
* Se enciende y se apaga en Ajustes de Juan (``cotizacion_automatica``). Apagada, Juan avisa que una vendedora se la
  prepara y pasa la conversación; el botón «Cotización» de la pantalla funciona igual con la opción encendida o apagada.
* Con tope: pocas cotizaciones nuevas por conversación y por día (un bucle o un mal uso no llena Ventas de borradores),
  y la misma cotización pedida otra vez se reutiliza en vez de duplicarse.

El PDF viaja como adjunto de un AVISO del hilo («Juan preparó la cotización…»): así las vendedoras lo ven en la
conversación y el Worker lo baja con la URL firmada de vida corta de siempre (``firma.py``). El Worker se la manda al
cliente junto con la respuesta; esta herramienta NO habla con el canal.
"""
import json
import logging
import re
from datetime import timedelta

from odoo import SUPERUSER_ID, Command, api, fields, models
from odoo.addons.dcasa_base.models.codigo_publico import normalizar_codigo_publico
from odoo.addons.dcasa_base.nombres import nombre_para_cliente
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import UserError

from . import adjuntos as A
from . import publico as P
from .conversacion_panel_catalogo import INFORME_DE_COTIZACION, MAX_CANTIDAD
from .herramientas_juan import GRUPOS, MAX_VARIANTES, NO_NIEGUES, NOTA_AGOTADO, PREFIJO, QUE_HACER_SIN_PUBLICAR
from .mensaje import CLAVE_SISTEMA

_logger = logging.getLogger(__name__)

MAX_LINEAS_AUTOMATICAS = 10
TOPE_NUEVAS_POR_DIA = 5
VIGENCIA_PARA_REUTILIZAR = timedelta(hours=2)
NOTA_DE_COTIZACION = ('Es una cotización: no es una venta ni reserva nada. Las cifras son las de «cotizacion» (Odoo): '
                      'no calcules nada. La cotización lleva siempre el envío (se suma solo en cuanto se sabe a dónde '
                      'va); su costo lo dices solo con lo que devuelvan las herramientas. La fecha de entrega o un '
                      'descuento de esta compra los confirma el equipo.')
NOTA_DEL_PDF = ' El PDF sale junto con tu respuesta: no lo anuncies como enviado, di que va adjunto.'
DI_EL_RESUMEN = ('Mándale a la clienta el resumen («resumen_para_el_cliente») tal cual: puedes darle formato, sin '
                 'cambiar ningún producto, cantidad ni cifra. No le mandes ni le prometas un PDF: solo si lo pide, '
                 'vuelve a llamar con con_pdf=true.')
A_VENDEDORA = 'Una vendedora se la prepara: llama a pasar_a_vendedora y dile al cliente lo que esa herramienta indique.'


class _SoloParaMirar(Exception):
    """Deshace el punto de guardado donde se probó un precio: nada de eso queda escrito."""


def _no_creada(motivo, mensaje, **extra):
    """Un «no» de negocio (no un fallo): el modelo recibe el motivo y lo que debe hacer."""
    return {'creada': False, 'motivo': motivo, 'mensaje': mensaje, **extra}


def _dinero(valor):
    return P.precio_texto(valor, mas_itbms=False)


def _par(par):
    """Lo que se cotiza de un producto: ``(variante, cantidad, opciones del combo)``. Las opciones
    (``product.combo.item``) van vacías en un producto normal; ``(variante, cantidad)`` también vale."""
    variante, cantidad, *resto = par
    return variante, cantidad, (resto[0] if resto else variante.env['product.combo.item'])


def _opcion_palabra_por_palabra(variantes, opcion):
    """Las variantes que traen cada palabra de la «opcion» entera, también las de una letra (las tallas S y M de los
    kits, 2026-12-14): ``P.puntuar`` no cuenta las palabras de una letra y «talla S» no se distinguía de «talla M»."""
    buscadas = re.findall(r'[a-z0-9]+', P.normalizar(opcion))

    def coincide(variante):
        valores = variante.product_template_attribute_value_ids
        texto = ' '.join([variante.with_context(display_default_code=False).display_name,
                          *valores.mapped('name'), *valores.attribute_id.mapped('name')])
        return set(buscadas) <= set(re.findall(r'[a-z0-9]+', P.normalizar(texto)))

    return variantes.filtered(coincide) if buscadas else variantes.browse()


class BrianHerramientasJuanCotizacion(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Entender lo que pidió el modelo
    # ------------------------------------------------------------------

    @api.model
    def _j_cantidad_de_linea(self, valor, codigo):
        if valor is None:
            return 1
        if isinstance(valor, str) and valor.strip().isdigit():
            valor = int(valor.strip())
        if isinstance(valor, float) and valor.is_integer():
            valor = int(valor)
        if isinstance(valor, bool) or not isinstance(valor, int) or not 1 <= valor <= MAX_CANTIDAD:
            raise BrianError(f'La cantidad de «{codigo}» tiene que ser un número entero de 1 a {MAX_CANTIDAD}.')
        return valor

    @api.model
    def _j_variante_para_cotizar(self, codigo, opcion, publicadas):
        """``(variante, None)`` o ``(None, rechazo)``: el producto exacto que se cotiza, o por qué todavía no."""
        codigo = ' '.join(str(codigo or '').split())[:60]
        if not codigo:
            raise BrianError('A cada línea le hace falta el «codigo» del producto (el que devolvió buscar_productos).')
        Variante = self.env['product.product'].sudo()
        # El código que conoce el cliente es el público (DC-K7M4PX), del producto; la medida o el color va en «opcion».
        publico = normalizar_codigo_publico(codigo)
        plantilla = publicadas.filtered(lambda p: p.dcasa_codigo_publico == publico)[:1] if publico \
            else publicadas.browse()
        if not plantilla:
            # Por si trae la referencia del proveedor (de una foto o una conversación vieja).
            # ``ilike`` solo acota; el código se compara exacto (los «%» y «_» que escriba un cliente no son comodines).
            de_codigo = Variante.search([('product_tmpl_id', 'in', publicadas.ids), ('default_code', 'ilike', codigo)])
            exacta = de_codigo.filtered(lambda v: (v.default_code or '').lower() == codigo.lower())[:1]
            if exacta:
                return exacta, None
            plantilla = publicadas.filtered(lambda p: (p.default_code or '').lower() == codigo.lower())[:1]
        if not plantilla:
            sin_publicar = self._j_plantilla_por_codigo(codigo, self._j_plantillas_sin_publicar())
            if sin_publicar and not self._j_con_existencias(sin_publicar):
                return None, _no_creada('agotado', f'El código «{codigo}» no se cotiza. {NOTA_AGOTADO}')
            if sin_publicar:
                # Se vende pero no está en la tienda en línea: su precio no está revisado para clientes; no se cotiza.
                return None, _no_creada(
                    'sin_publicar',
                    f'El código «{codigo}» es de un producto que SÍ trabajamos, pero no está publicado en la tienda en '
                    f'línea: no se cotiza aquí y su precio no está revisado para clientes. {QUE_HACER_SIN_PUBLICAR}',
                    motivo_para_la_vendedora=self._j_sin_publicar(
                        f'el código «{codigo}»', sin_publicar)['motivo_para_la_vendedora'])
            return None, _no_creada(
                'producto_no_encontrado',
                f'No encuentro el código «{codigo}» en el sistema: no lo cotices. Búscalo con '
                f'buscar_productos y cotiza con el código que devuelva. {NO_NIEGUES}')
        if plantilla.type == 'combo':
            # Sus tallas se escogen en ``_j_lineas_para_cotizar`` (``_j_combo_para_cotizar``), no aquí.
            return plantilla.sudo().product_variant_id, None
        variantes = plantilla.sudo().product_variant_ids
        opcion = ' '.join(str(opcion or '').split())[:80]
        if len(variantes) > 1 and opcion:
            nombres = {v.id: v.with_context(display_default_code=False).display_name for v in variantes}
            variantes = variantes.filtered(lambda v: P.puntuar(opcion, nombres[v.id], '', ''))
        if len(variantes) != 1 and opcion:
            # Solo si la búsqueda de siempre no decidió: la opción dicha palabra por palabra («S», «talla M»).
            exacta = _opcion_palabra_por_palabra(plantilla.sudo().product_variant_ids, opcion)
            if len(exacta) == 1:
                variantes = exacta
        if len(variantes) == 1:
            return variantes, None
        todas = plantilla.sudo().product_variant_ids[:MAX_VARIANTES]
        nombre = plantilla._dcasa_nombre_cliente()
        return None, _no_creada(
            'elegir_opcion',
            f'«{nombre}» tiene varias opciones. Pregúntale al cliente cuál quiere y vuelve a llamar a cotizar '
            'con el campo «opcion» (por ejemplo el tamaño o el color).',
            opciones=[v._dcasa_nombre_cliente() for v in todas])

    @api.model
    def _j_lineas_para_cotizar(self, lineas):
        """``([(variante, cantidad, opciones del combo)], None)`` o ``(None, rechazo)``. Lo mal escrito es
        ``BrianError``. Un combo lleva las opciones escogidas de cada parte (la talla); un producto normal, ninguna."""
        if isinstance(lineas, str):      # los modelos chicos a veces mandan la lista como texto JSON
            try:
                lineas = json.loads(lineas)
            except ValueError:
                pass
        if not isinstance(lineas, (list, tuple)) or not 0 < len(lineas) <= MAX_LINEAS_AUTOMATICAS:
            raise BrianError(f'«lineas» es una lista de 1 a {MAX_LINEAS_AUTOMATICAS} productos, cada uno con su '
                             '«codigo» y su «cantidad».')
        publicadas = self._j_plantillas_publicadas()
        Opcion = self.env['product.combo.item'].sudo()
        cantidades = {}
        for linea in lineas:
            if not isinstance(linea, dict):
                raise BrianError('Cada línea lleva el «codigo» del producto y su «cantidad».')
            variante, rechazo = self._j_variante_para_cotizar(linea.get('codigo'), linea.get('opcion'), publicadas)
            if rechazo:
                return None, rechazo
            opciones = Opcion
            if variante.type == 'combo':
                elecciones, rechazo = self._j_combo_para_cotizar(variante.product_tmpl_id, linea.get('opcion'))
                if rechazo:
                    return None, rechazo
                opciones = Opcion.browse([item.id for item in elecciones.values()])
            elif agotada := self._j_talla_agotada(variante):
                # Solo se vende lo que hay (el dueño, 2026-12-17): una talla agotada no se cotiza
                # (herramientas_juan_tallas.py).
                return None, _no_creada(agotada.pop('motivo'), agotada.pop('mensaje'), **agotada)
            cantidad = self._j_cantidad_de_linea(linea.get('cantidad'), linea.get('codigo'))
            cantidades[(variante, opciones)] = cantidades.get((variante, opciones), 0) + cantidad
        if any(c > MAX_CANTIDAD for c in cantidades.values()):
            raise BrianError(f'Son demasiadas unidades de un mismo producto (máximo {MAX_CANTIDAD}).')
        return [(variante, cantidad, opciones) for (variante, opciones), cantidad in cantidades.items()], None

    # ------------------------------------------------------------------
    # La cotización en Ventas
    # ------------------------------------------------------------------

    @api.model
    def _j_cotizacion_igual(self, conv, pares):
        """Una cotización que Juan armó hace poco, todavía abierta y con exactamente estas líneas (o vacía)."""
        Orden = self.env['sale.order'].sudo()
        desde = fields.Datetime.now() - VIGENCIA_PARA_REUTILIZAR
        for orden in Orden.search([
                ('partner_id', '=', conv.partner_id.id), ('state', 'in', ('draft', 'sent')),
                ('create_uid', '=', self.env.uid), ('create_date', '>=', desde)], order='id desc', limit=5):
            if self._j_mismas_lineas(orden, pares):
                return orden
        return Orden

    @api.model
    def _j_mismas_lineas(self, orden, pares):
        """¿La cotización tiene exactamente estos productos y cantidades (y, en un combo, las mismas tallas)?"""
        # El envío (y su promoción) no cuenta: la misma compra con el envío ya sumado es la misma cotización.
        # Por producto: la promoción por pares (dcasa_catalogo) parte 3 cajas en dos líneas (2 + 1). Las partes de un
        # combo cuentan aparte (con su opción): la talla S del combo no es la talla S suelta.
        cantidades = {}
        for linea in orden.order_line:
            if not linea.display_type and not linea._dcasa_es_envio():
                clave = (linea.product_id.id, linea.combo_item_id.id or 0)
                cantidades[clave] = cantidades.get(clave, 0.0) + linea.product_uom_qty
        esperadas = {}
        for variante, cantidad, opciones in map(_par, pares):
            for clave in [(variante.id, 0), *((item.product_id.id, item.id) for item in opciones)]:
                esperadas[clave] = esperadas.get(clave, 0.0) + cantidad
        hay = sorted((clave, float(c)) for clave, c in cantidades.items())
        return hay == sorted((clave, float(c)) for clave, c in esperadas.items())

    # ------------------------------------------------------------------
    # Una cotización por pedido (pedido del jefe, 2026-12-04, punto 1.1)
    # ------------------------------------------------------------------

    @api.model
    def _j_cotizacion_del_pedido(self, conv):
        """La cotización abierta del asistente en ESTA conversación (la más reciente), o vacía: la del pedido."""
        return self._j_cotizaciones_de_la_conversacion(conv).filtered(
            lambda orden: orden.create_uid.id == self.env.uid)[:1]

    @api.model
    def _j_por_que_no_se_actualiza(self, orden, conv):
        """``None`` si el asistente puede cambiarle los productos; si no, ``'persona'`` (alguien del equipo la tocó:
        la sigue esa persona) o ``'en_pago'`` (bloqueada, con un pago en curso, una factura o un comprobante por
        validar). Un archivo de la clienta, solo, no es un pago (2026-12-24): se sigue corrigiendo la misma."""
        orden = orden.sudo()
        if orden.locked or orden.state not in ('draft', 'sent') or orden._dcasa_cobro_en_marcha():
            return 'en_pago'
        # Las líneas las escriben el asistente y, al reacomodar promociones, el sistema; nadie más.
        sistema = {self.env.uid, SUPERUSER_ID, self.env.ref('base.user_root').id}
        if orden.order_line.filtered(lambda linea: linea.create_uid.id not in sistema
                                     or linea.write_uid.id not in sistema):
            return 'persona'
        # Lo que las líneas ya no cuentan: una que borró, o la lista de precios o el cliente que cambió en el pedido.
        if orden.dcasa_tocada_por_id and orden.dcasa_tocada_por_id.id not in sistema:
            return 'persona'
        return None

    @api.model
    def _j_poner_productos(self, orden, pares):
        """Cambia los productos de la cotización por estos, al precio de hoy. El envío no se toca."""
        productos = orden.order_line.filtered(lambda linea: not linea.display_type and not linea._dcasa_es_envio())
        normales = [(v, c) for v, c, opciones in map(_par, pares) if not opciones]
        orden.write({'order_line': [Command.unlink(linea.id) for linea in productos]
                     + [Command.create({'product_id': v.id, 'product_uom_qty': c}) for v, c in normales]})
        self._j_agregar_combos(orden, pares)

    @api.model
    def _j_montos_por_producto(self, orden):
        """Lo que se cobra por cada producto. Las partes de un combo cuentan aparte, con su opción."""
        montos = {}
        for linea in orden.order_line:
            if not linea.display_type and not linea._dcasa_es_envio():
                clave = (linea.product_id.id, linea.combo_item_id.id or 0)
                montos[clave] = montos.get(clave, 0.0) + linea.price_total
        return montos

    @api.model
    def _j_pares_de(self, orden):
        """Lo que lleva la cotización, como lo recibe ``_j_poner_productos``."""
        cantidades, combos = {}, []
        for linea in orden.order_line:
            if linea.display_type or linea._dcasa_es_envio() or (linea.combo_item_id and linea.linked_line_id):
                continue
            if linea.product_type == 'combo':
                partes = orden.order_line.filtered(
                    lambda ln, combo=linea: ln.linked_line_id == combo and ln.combo_item_id)
                combos.append((linea.product_id, linea.product_uom_qty, partes.combo_item_id))
            else:
                cantidades[linea.product_id] = cantidades.get(linea.product_id, 0.0) + linea.product_uom_qty
        return [*((v, c, self.env['product.combo.item']) for v, c in cantidades.items()), *combos]

    @api.model
    def _j_subio_lo_que_se_queda(self, orden, pares):
        """¿Algo que la clienta conserva cuesta hoy más que cuando se le cotizó? Corregir rehace las líneas al precio de
        hoy: cambiar un producto le subía el precio a otro que no tocó (lo vio MIDA, 2026-12-28).

        Se rearma LA MISMA compra de antes al precio de hoy, se compara y se deshace. Así perder una promoción porque
        ella cambió las cantidades (de 2 cajas a 1) no cuenta como subida: eso sí es por lo que pidió."""
        orden = orden.sudo()
        se_quedan = set()
        for variante, _cantidad, opciones in map(_par, pares):
            se_quedan |= {(item.product_id.id, item.id) for item in opciones} or {(variante.id, 0)}
        antes = self._j_montos_por_producto(orden)
        se_quedan &= set(antes)
        if not se_quedan:
            return False
        moneda, hoy = orden.currency_id, {}
        try:
            with self.env.cr.savepoint():
                self._j_poner_productos(orden, self._j_pares_de(orden))
                hoy = self._j_montos_por_producto(orden)
                raise _SoloParaMirar
        except _SoloParaMirar:
            pass
        except UserError:
            return True   # ya no se puede armar igual (una parte del combo cambió): lo mira una persona
        return any(moneda.compare_amounts(hoy.get(clave, 0.0), antes[clave]) > 0 for clave in se_quedan)

    @api.model
    def _j_actualizar_cotizacion(self, orden, pares):
        """Le cambia los productos (el envío se queda) y le da sus días otra vez, con una nota del antes y el después.
        La promoción por pares se reacomoda sola (dcasa_catalogo) y la del envío se quita si ya no vale o se vuelve a
        poner si la compra vuelve a dar para ella."""
        orden = orden.sudo()
        orden._dcasa_apartar_cotizacion()   # si está entrando su pago, esta petición se repite y ya lo ve
        antes = _dinero(orden.amount_total)
        self._j_poner_productos(orden, pares)
        orden._dcasa_promocion_volver_a_ofrecer()
        orden.write({'dcasa_aviso_cierre': False, 'dcasa_aviso_cierre_el': False})
        orden._dcasa_alargar_vencimiento()
        orden.message_post(
            body=self.env._('El asistente actualizó esta cotización con el pedido nuevo de la clienta (antes '
                            '%(antes)s, ahora %(ahora)s): una cotización por pedido.', antes=antes,
                            ahora=_dinero(orden.amount_total)),
            subtype_xmlid='mail.mt_note')
        return orden

    @api.model
    def _j_cotizacion_para_el_pedido(self, conv, pares, aparte=False):
        """``(orden, como)`` con ``como`` en ``reutilizada``/``actualizada``/``creada``, o ``(vacía, rechazo)``.
        ``aparte``: la clienta ya pagó la anterior y confirmó que esta es otra compra."""
        Orden = self.env['sale.order']
        abierta = self._j_cotizacion_del_pedido(conv)
        porque = self._j_por_que_no_se_actualiza(abierta, conv) if abierta else None
        if abierta and porque != 'en_pago':
            if self._j_mismas_lineas(abierta, pares):
                return abierta, 'reutilizada'
            if porque is None and self._j_subio_lo_que_se_queda(abierta, pares):
                return Orden, _no_creada(
                    'cambio_el_precio',
                    f'Algo que ya estaba en la cotización {abierta.name} cambió de precio desde que se la diste: no la '
                    f'cambié ni armé otra, sigue igual. No le des precios nuevos. {A_VENDEDORA}')
            if porque is None:
                return self._j_actualizar_cotizacion(abierta, pares), 'actualizada'
            return Orden, _no_creada(
                'cotizacion_de_una_persona',
                f'Una persona del equipo ya ajustó la cotización {abierta.name} de este cliente: no la cambio ni '
                f'armo otra. {A_VENDEDORA}')
        # Lo que ya pagó no se cambia ni se duplica en silencio: lo resuelve una persona (2026-12-24).
        pagada = abierta or self._j_compra_de_ahora(conv)
        if pagada and not aparte:
            return Orden, {**self._j_ya_pago(pagada), 'creada': False, 'motivo': 'ya_pago'}
        ajena = self._j_cotizacion_de_una_persona(conv)
        if ajena:
            return Orden, _no_creada(
                'cotizacion_de_una_persona',
                f'Una persona del equipo ya le armó la cotización {ajena.name} a este cliente: no armo otra al lado. '
                f'{A_VENDEDORA}')
        orden = self._j_cotizacion_igual(conv, pares)
        if orden and not orden._dcasa_cobro_en_marcha():
            return orden, 'reutilizada'
        if self._j_cotizaciones_nuevas_hoy(conv) >= TOPE_NUEVAS_POR_DIA:
            return Orden, _no_creada('tope_diario', 'Ya armé varias cotizaciones para este cliente hoy. ' + A_VENDEDORA)
        return self._j_crear_cotizacion(conv, pares), 'creada'

    @api.model
    def _j_cotizaciones_nuevas_hoy(self, conv):
        return self.env['sale.order'].sudo().search_count([
            ('partner_id', '=', conv.partner_id.id), ('create_uid', '=', self.env.uid),
            ('create_date', '>=', fields.Datetime.now() - timedelta(days=1))])

    @api.model
    def _j_crear_cotizacion(self, conv, pares):
        origen = self.env._('Conversación %s', conv.name or conv.id_externo)
        orden = self.env['sale.order'].sudo().with_context(mail_create_nosubscribe=True).create({
            'partner_id': conv.partner_id.id,
            # Sin vendedora fija: si alguien ya atiende la conversación, es suya; si no, queda sin asignar
            # (el usuario del asistente no debe figurar como vendedor en los reportes).
            'user_id': conv.asignada_a.id or False,
            'origin': origen,
            'order_line': [(0, 0, {'product_id': v.id, 'product_uom_qty': c})
                           for v, c, opciones in map(_par, pares) if not opciones]})
        self._j_agregar_combos(orden, pares)
        # Una cotización que arma Juan nace por un flujo digital: es venta online mientras ninguna vendedora intervenga
        # (``dcasa_base.models.venta_online``; la comprobación se hace al confirmar). Solo esta herramienta la marca,
        # con la llave interna: ni por contexto ni por un campo que alguien pueda mandar.
        orden._dcasa_escribir_marca(dcasa_nacio_en_web=True, dcasa_creada_por_id=self.env.uid)
        orden.message_post(
            body=self.env._('Cotización armada por Juan (automática) desde la conversación de %s. '
                            'Sin confirmar: una vendedora la revisa.', dict(conv._fields['canal'].selection).get(
                                conv.canal, conv.canal)),
            subtype_xmlid='mail.mt_note')
        # Queda en borrador: pasa a «Enviada» solo cuando el PDF de verdad salió (ver ``_juan_cotizar``).
        return orden

    @api.model
    def _j_agregar_combos(self, orden, pares):
        """Cada combo con las opciones escogidas, como lo arma Odoo: la línea del combo (en 0) y, debajo, una línea por
        parte con su parte del precio (``sale.order._dcasa_agregar_producto`` de dcasa_catalogo)."""
        for variante, cantidad, opciones in map(_par, pares):
            if opciones:
                orden._dcasa_agregar_producto(
                    variante, cantidad, elecciones={item.combo_id.id: item.product_id.id for item in opciones})
        if any(opciones for _variante, _cantidad, opciones in map(_par, pares)):
            self._j_ordenar_lineas(orden)

    @api.model
    def _j_ordenar_lineas(self, orden):
        """Cada combo con sus piezas justo debajo y el envío (con su promoción) al final. Las piezas nacen en +1, +2 de
        su combo: al corregir una que ya lleva envío, o con dos combos, quedaban intercaladas en el PDF."""
        lineas = orden.order_line.sorted(lambda ln: (ln.sequence, ln.id))
        envio = lineas.filtered(lambda ln: ln._dcasa_es_envio())
        piezas = (lineas - envio).filtered(lambda ln: ln.combo_item_id and ln.linked_line_id)
        en_orden = []
        for linea in lineas - envio - piezas:
            en_orden += [linea, *piezas.filtered(lambda ln, combo=linea: ln.linked_line_id == combo)]
        for numero, linea in enumerate([*en_orden, *envio], start=10):
            if linea.sequence != numero:
                linea.sequence = numero

    @api.model
    def _j_combo_como_fila(self, orden, linea):
        """La línea de un combo para la clienta: su precio (la suma de sus partes, lo que cobra Odoo), su etiqueta con
        las tallas escogidas y lo que lleva. Ninguna cifra la calcula el modelo de IA."""
        plantilla = linea.product_id.product_tmpl_id
        partes = orden.order_line.filtered(lambda ln: ln.linked_line_id == linea and ln.combo_item_id)
        mas_itbms = self._j_mas_itbms(plantilla)
        cantidad = linea.product_uom_qty
        return {
            'codigo': plantilla.dcasa_codigo_publico or '',
            'producto': nombre_para_cliente(linea.product_id.with_context(display_default_code=False).display_name
                                            or linea.name),
            'cantidad': int(cantidad) if float(cantidad).is_integer() else cantidad,
            'precio_unitario_texto': P.precio_texto(sum(partes.mapped('price_unit')), mas_itbms),
            'subtotal_texto': _dinero(sum(partes.mapped('price_subtotal'))),
            'disponibilidad': plantilla._dcasa_disponibilidad_combo(partes.product_id),
            'es_combo': True,
            'lleva': [nombre_para_cliente(p.product_id.with_context(display_default_code=False).display_name)
                      for p in partes],
        }

    @api.model
    def _j_cotizacion_como_dict(self, orden):
        lineas = []
        # El envío va aparte (``envio``): sus cifras no son precios de producto y no llevan «+ ITBMS» por sí solas.
        for linea in orden.order_line.filtered(lambda linea: not linea.display_type and not linea._dcasa_es_envio()):
            if linea.product_type == 'combo':
                lineas.append(self._j_combo_como_fila(orden, linea))
                continue
            if linea.combo_item_id and linea.linked_line_id:
                continue   # una parte de un combo: va dentro de la fila del combo
            plantilla = linea.product_id.product_tmpl_id
            mas_itbms = self._j_mas_itbms(plantilla)
            fila = {
                'codigo': plantilla.dcasa_codigo_publico or '',   # el del cliente, no la referencia del proveedor
                'producto': nombre_para_cliente(
                    linea.product_id.with_context(display_default_code=False).display_name or linea.name),
                'cantidad': int(linea.product_uom_qty) if float(linea.product_uom_qty).is_integer()
                else linea.product_uom_qty,
                'precio_unitario_texto': P.precio_texto(linea.price_unit, mas_itbms),
                'subtotal_texto': _dinero(linea.price_subtotal),
                'disponibilidad': self._j_existencias(plantilla, linea.product_id),
            }
            papel = linea._dcasa_combo_en_papel()
            if papel:
                # Un precio especial que pone el sistema (el combo armable de dcasa_catalogo o un kit, models/kit.py):
                # Caleb dice lo mismo que el PDF que manda, la pieza a su precio normal y el descuento aparte
                # («Descuento Kit …»). No calcula nada.
                fila['precio_unitario_texto'] = P.precio_texto(papel['precio'], mas_itbms)
                fila['subtotal_texto'] = _dinero(papel['importe'])
                texto = papel.get('texto') or 'Descuento combo'
                fila['combo'] = f'{texto}: −{_dinero(papel["descuento"])}'
                if linea.dcasa_kit_id:
                    fila['kit'] = linea.dcasa_kit_id.name
            elif linea.dcasa_combo_con_precio and linea.dcasa_combo_ahorro > 0:
                fila['combo'] = 'Precio de combo'
            promocion = linea._dcasa_par_etiqueta()
            if promocion:
                # La promoción por pares (dcasa_catalogo): «Promoción: 2 cajas por $35.00» en la línea del par y «Caja
                # suelta: precio normal» en la que sobra. Lo mismo que dice el PDF; Juan no calcula nada.
                fila['promocion'] = promocion
            lineas.append(fila)
        return {
            'numero': orden.name, 'lineas': lineas, 'envio': self._j_envio_como_dict(orden),
            'subtotal': round(orden.amount_untaxed, 2), 'subtotal_texto': _dinero(orden.amount_untaxed),
            'itbms': round(orden.amount_tax, 2), 'itbms_texto': _dinero(orden.amount_tax),
            'total': round(orden.amount_total, 2), 'total_texto': _dinero(orden.amount_total),
            'valida_hasta': fields.Date.to_string(orden.validity_date) if orden.validity_date else None,
        }

    @api.model
    def _j_resumen_de_cotizacion(self, datos):
        """El resumen corto que recibe la clienta en vez del PDF (punto 1.1): cada producto con su cantidad, lo que
        dice Odoo y su promoción, el envío y el total. Ninguna cifra la calcula el modelo de IA."""
        filas = [f'Su pedido {datos["numero"]}:']
        for linea in datos['lineas']:
            extra = linea.get('promocion') or linea.get('combo')
            if linea.get('lleva'):   # un combo: lo que lleva, con la talla escogida
                extra = 'lleva ' + ' + '.join(linea['lleva'])
            filas.append(f'• {linea["cantidad"]} × {linea["producto"]}: {linea["subtotal_texto"]}'
                         + (f' ({extra})' if extra else ''))
        for linea in (datos.get('envio') or {}).get('lineas', []):
            filas.append(f'• {linea["descripcion"]}: {linea["monto_texto"]}')
        if datos['itbms']:
            filas.append(f'ITBMS: {datos["itbms_texto"]}')
        # Sin el envío no es «el total» (chat 46, 2026-12-31): se dice claro, y Caleb no lo da como lo que se paga.
        filas.append(f'{"Total" if datos.get("envio") else "Total sin el envío"}: {datos["total_texto"]}')
        return '\n'.join(filas)

    @api.model
    def _j_pdf_de_cotizacion(self, orden):
        informe = self.env['ir.actions.report'].sudo().with_context(force_report_rendering=True)
        try:
            pdf, tipo = informe._render_qweb_pdf(INFORME_DE_COTIZACION, [orden.id])
        except Exception:   # noqa: BLE001 — wkhtmltopdf ausente o roto: se avisa a una vendedora, no se cae el chat
            _logger.exception('Juan: no se pudo armar el PDF de la cotización %s', orden.name)
            return None
        return pdf if tipo == 'pdf' and pdf and pdf.startswith(b'%PDF') else None

    @api.model
    def _j_dejar_pdf_en_el_hilo(self, conv, orden, pdf, total_texto, aviso=None):
        """El PDF queda en un aviso del hilo y se devuelve como lo espera el Worker: ``{tipo, url, nombre, mime}``."""
        aviso = conv._aviso(aviso or self.env._(
            'Juan armó la cotización %(n)s (total %(total)s) y se la manda al cliente en PDF. Está en Ventas como '
            'borrador, sin confirmar.', n=orden.name, total=total_texto))
        adjunto = self.env['ir.attachment'].sudo().create({
            'name': A.nombre_seguro(f'Cotizacion-{orden.name}.pdf'), 'raw': pdf, 'mimetype': 'application/pdf',
            'res_model': 'dcasa.mensaje', 'res_id': aviso.id, 'public': False})
        aviso.with_context(**{CLAVE_SISTEMA: True}).sudo().write({'adjunto_ids': [(4, adjunto.id)]})
        conv._notificar_panel('mensaje', aviso)
        return aviso._datos_adjuntos_para_worker()[0]

    # ------------------------------------------------------------------
    # La herramienta
    # ------------------------------------------------------------------

    @api.model
    def _j_cotizar_pago_y_envio(self, respuesta, conv, orden, envio, como):
        """El final de ``cotizar``: que confirme si ya lleva el envío y, si no, que no dé ese total."""
        self._j_pedir_confirmacion(conv, orden, respuesta)
        if envio.get('motivo') == 'vetado':
            no = self._j_sin_envio('cotizar', envio=envio)
            respuesta['no_enviamos'] = no['frase_para_el_cliente']
            respuesta['instruccion'] += (' OJO: ahí no enviamos. Antes que nada dile «no_enviamos» tal cual y no le '
                                         'des ningún total ni con qué pagar. ' + no['instruccion'])
        elif not respuesta['cotizacion']['envio']:
            respuesta['instruccion'] += (' Ese total todavía no lleva el envío: no se lo des como el total a pagar. '
                                         'Pregúntale en qué barriada o sector se lo entregamos (si es al interior, a '
                                         'qué ciudad) y cotízalo con cotizar_envio (si dice que va por la agencia, '
                                         'con envio_por_agencia; si da a escoger, pregúntale cuál prefiere): el envío '
                                         'se suma solo a esta cotización.')
        if envio['estado'] == 'sumado':
            respuesta['instruccion'] += (' El envío que ya le habías dado se sumó solo: va en el resumen; no le '
                                         'preguntes si lo sumas.')
        if como == 'actualizada':
            respuesta['instruccion'] += (' Es la MISMA cotización, actualizada con lo que pidió ahora: dile que se la '
                                         'actualizaste, no que es otra.')

    @herramienta(
        nombre=PREFIJO + 'cotizar',
        # Menos de 260 letras: lo exige el contrato para modelos pequeños (dcasa_brian, test_herramientas).
        descripcion='Arma o actualiza la cotización de ESTA conversación (una por pedido) y devuelve el resumen: '
                    'productos, envío y total, para que lo confirme antes de pagar. Un combo lleva su talla en '
                    '«opcion». PDF solo si lo pide. Sin descuentos.',
        parametros={
            'lineas': {
                'type': 'array', 'minItems': 1, 'maxItems': MAX_LINEAS_AUTOMATICAS,
                'description': 'TODO lo que lleva el cliente ahora (si cambió el pedido, la lista completa nueva), con '
                               'el código que devolvieron buscar_productos o ver_producto.',
                'items': {
                    'type': 'object', 'additionalProperties': False, 'required': ['codigo'],
                    'properties': {
                        'codigo': {'type': 'string', 'description': 'Código del producto, p. ej. «NAT-M».'},
                        'cantidad': {'type': 'integer', 'description': 'Cuántas unidades. Por defecto 1.'},
                        'opcion': {'type': 'string', 'description': 'Solo si el producto tiene varias opciones: el '
                                                                    'tamaño, el color o la talla que eligió el '
                                                                    'cliente (en un combo, la talla de su parte con '
                                                                    'tallas, p. ej. «S»).'},
                    }},
            },
            'con_pdf': {'type': 'boolean', 'description': 'true SOLO si el cliente pidió el PDF de la cotización. Por '
                                                          'defecto, el resumen sin PDF.'},
            'compra_aparte': {'type': 'boolean', 'description': 'true SOLO si ya pagó su compra anterior y confirmó '
                                                                'que esta es otra, aparte. Nunca para cambiar algo '
                                                                'de lo que ya pagó.'},
        },
        requeridos=['lineas'], nivel='construccion', categoria='ventas', grupos=GRUPOS,
        ejemplos=['«quiero estos dos» → cotizar(lineas=[{codigo: …}, {codigo: …}])',
                  '«mejor que sean 3» (ya cotizado) → cotizar(lineas=[{codigo: …, cantidad: 3}]): actualiza la misma',
                  '«quiero el combo en talla S» → cotizar(lineas=[{codigo: <el del combo>, opcion: "S"}])',
                  '«mándame el PDF» → cotizar(lineas=[…lo mismo…], con_pdf=true)'],
    )
    def _juan_cotizar(self, lineas, con_pdf=False, compra_aparte=False):
        conv = self._j_conversacion()
        # El Worker la repite una vez si Odoo tardó (la primera pudo quedar hecha o seguir corriendo): la segunda espera
        # a la primera y Odoo la repite con una foto nueva, que ya ve la cotización (ver ``_dcasa_apartar_cotizacion``).
        self.env.cr.execute('UPDATE dcasa_conversacion SET write_date = write_date WHERE id = %s', [conv.id])
        if not self.env['dcasa.juan.ajustes'].obtener().cotizacion_automatica:
            return _no_creada('apagada', 'Las cotizaciones las prepara una vendedora. ' + A_VENDEDORA)
        if not conv.partner_id:
            return _no_creada('sin_cliente', 'Todavía no tengo la ficha de este cliente. ' + A_VENDEDORA)
        pares, rechazo = self._j_lineas_para_cotizar(lineas)
        if rechazo:
            return rechazo
        orden, como = self._j_cotizacion_para_el_pedido(conv, pares, aparte=compra_aparte is True)
        if not orden:
            return como
        lead = conv._ligar_cotizacion(orden)   # pedir una cotización es interés concreto: oportunidad y temperatura
        # La cotización lleva siempre el envío (decisión del dueño, 2026-12-08): el que ya se eligió aquí se suma solo.
        envio = self._j_asegurar_envio(conv, orden)
        datos = self._j_cotizacion_como_dict(orden)
        respuesta = {'creada': True, 'reutilizada': como == 'reutilizada', 'actualizada': como == 'actualizada',
                     'cotizacion': datos, 'resumen_para_el_cliente': self._j_resumen_de_cotizacion(datos),
                     'nota': NOTA_DE_COTIZACION}
        if datos['envio']:
            respuesta['respaldo_envio'] = self._j_respaldo_de_la_cotizacion(orden)   # para la guardia del Worker
        if con_pdf is True:
            pdf = self._j_pdf_de_cotizacion(orden)
            if not pdf:
                conv._aviso(self.env._(
                    'Juan armó la cotización %s pero no pudo generar el PDF. Ábrela en Ventas y mándala a mano.',
                    orden.name))
                return {**_no_creada('sin_pdf', 'Armé la cotización pero no pude generar el PDF. Dile al cliente el '
                                                'total tal cual aparece abajo y que una vendedora le manda el '
                                                'documento. ' + A_VENDEDORA), 'cotizacion': datos}
            respuesta['documento'] = self._j_dejar_pdf_en_el_hilo(conv, orden, pdf, datos['total_texto'])
            respuesta['nota'] += NOTA_DEL_PDF
            respuesta['instruccion'] = ('Dile que el PDF de su cotización va adjunto y el total (puedes darle el '
                                        'resumen, sin cambiar ninguna cifra).')
        else:
            conv._aviso(self.env._(
                'El asistente %(hizo)s la cotización %(n)s (total %(total)s) y le manda el resumen a la clienta. Está '
                'en Ventas sin confirmar.', n=orden.name, total=datos['total_texto'],
                hizo=self.env._('actualizó') if como == 'actualizada' else self.env._('armó')))
            respuesta['instruccion'] = DI_EL_RESUMEN
        self._j_cotizar_pago_y_envio(respuesta, conv, orden, envio, como)
        if orden.state == 'draft':
            orden.sudo().action_quotation_sent()   # recién ahora es cierto que se envió
        if lead:
            lead._dcasa_al_cotizar(orden)   # «Propuesta» y temperatura: solo con una cotización que sí salió
        return respuesta
