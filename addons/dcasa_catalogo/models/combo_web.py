"""Los productos «Combo» de Odoo en la tienda en línea (plan del dueño de Baby Caleb aprobado el 2026-12-17, puntos 6 a
10: la web). Lo compartido (la disponibilidad de un combo y sus partes) vive en ``product.py``.

* Los combos del sitio: publicados en este sitio y a la venta, con el precio de la tienda (la tarifa del visitante) y el
  texto de sus partes («Pañal (RN, S o M) + Wipes»). Los usan la página ``/combos``, la banda de la portada, el menú
  «Combos» y las sugerencias. Publicar o no es el mismo interruptor de siempre (``is_published``).
* La ficha de una parte (el pañal o los wipes) sugiere el combo que la lleva: «Llévalo en combo: <combo> $<precio>»,
  solo si el combo está publicado en este sitio, se vende y no está agotado.
* El carrito de la web arma el combo solo: si trae sueltas una opción de cada parte de un combo publicado y armarlo
  BAJA lo que paga la clienta, las piezas pasan a ser el combo (la línea del combo y sus piezas, igual que las arma el
  configurador de la tienda) y lo que sobra se queda suelto, con su aviso «Lo pasamos a combo». Si le falta una parte,
  la línea suelta dice «Agrega <parte> y llévalo en combo por $<precio>». Solo en carritos de la web sin confirmar, sin
  apartado y sin un cobro en marcha; nunca en una venta de la tienda ni del chat. No pelea con la promoción por pares
  ni con los kits armables: se ensaya de verdad (con las mismas reglas de precio de todo el sistema) dentro de un
  savepoint que se deshace, y solo se arma la forma que de verdad cuesta menos.

Los montos salen siempre de Odoo (el precio del combo en la tienda y el total del carrito antes y después): nada de
ahorros inventados.
"""
import logging

from odoo import fields, models
from odoo.addons.dcasa_base.disponibilidad import AGOTADO
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.http import request

_logger = logging.getLogger(__name__)

# Memo por petición de los combos del sitio (la página, el menú, la portada y las sugerencias los piden varias veces).
_MEMO_COMBOS = '_dcasa_memo_combos_web'
# Clave de la sesión donde Odoo guarda la cantidad del globo del carrito (website_sale, ``_verify_cart_after_update``).
_SESION_CANTIDAD = 'website_sale_cart_quantity'
# Cuántas veces se arma un combo distinto en un mismo carrito (p. ej. uno con talla RN y otro con talla S).
MAX_VUELTAS = 3
# Tope de combos iguales que se ensayan de una vez (un carrito de la web no lleva más).
MAX_COMBOS_IGUALES = 20


class _Deshacer(Exception):
    """Vuelve atrás un ensayo hecho dentro de un savepoint."""


def unir_con_o(trozos):
    """«RN», «RN o S», «RN, S o M»."""
    trozos = [t for t in trozos if t]
    if len(trozos) < 2:
        return ''.join(trozos)
    return f"{', '.join(trozos[:-1])} o {trozos[-1]}"


def unir_con_y(trozos):
    """«Combo A», «Combo A y Combo B», «A, B y C»."""
    trozos = [t for t in trozos if t]
    if len(trozos) < 2:
        return ''.join(trozos)
    return f"{', '.join(trozos[:-1])} y {trozos[-1]}"


_SIN_GLOBO = object()


def _globo_de_la_sesion():
    """El número del globo del carrito que la tienda guardó en la sesión (un ensayo revisa el carrito y lo cambia)."""
    return request.session.get(_SESION_CANTIDAD, _SIN_GLOBO) if request else _SIN_GLOBO


def _reponer_globo(valor):
    """Deja la sesión como estaba antes de un ensayo que se deshizo."""
    if not request:
        return
    if valor is _SIN_GLOBO:
        request.session.pop(_SESION_CANTIDAD, None)
    else:
        request.session[_SESION_CANTIDAD] = valor


def _cantidades_a_probar(maximo):
    """Cuántos combos iguales se ensayan: el máximo, uno menos (la promoción por pares cambia con la paridad), dos y
    uno. El mejor no siempre es el máximo: con 3 wipes en par + suelta y 2 pañales, armar uno cuesta menos que armar
    dos."""
    maximo = min(int(maximo), MAX_COMBOS_IGUALES)
    return sorted({n for n in (maximo, maximo - 1, 2, 1) if 1 <= n <= maximo}, reverse=True)


class Website(models.Model):
    _inherit = 'website'

    def _dcasa_combos_dominio(self):
        """Los combos que un visitante puede comprar en este sitio: publicados y a la venta (el mismo interruptor de
        todo el catálogo, ``_dcasa_dominio_publicado``)."""
        self.ensure_one()
        return Domain.AND([self._dcasa_dominio_publicado(), [('type', '=', 'combo'), ('sale_ok', '=', True)]])

    def _dcasa_combos(self):
        """Los productos «Combo» de este sitio, en el orden de la tienda. Se piden una vez por petición."""
        self.ensure_one()
        memo = getattr(request, _MEMO_COMBOS, None) if request else None
        if memo is not None and self.id in memo:
            return memo[self.id]
        combos = self.env['product.template'].search(self._dcasa_combos_dominio(),
                                                    order='website_sequence asc, id asc')
        if request:
            if memo is None:
                memo = {}
                setattr(request, _MEMO_COMBOS, memo)
            memo[self.id] = combos
        return combos

    def _dcasa_combos_hay(self):
        """¿Hay al menos un combo en este sitio? (el menú «Combos» y la banda de la portada solo salen así)."""
        return bool(self._dcasa_combos())

    def _dcasa_combos_items(self, combos):
        """Cada combo como lo pintan la tarjeta, ``/combos``, la portada y las sugerencias.

        ``producto``, ``precio`` (el de la tienda con la tarifa del visitante, el mismo de la ficha; si alguna opción
        cuesta más, el más bajo posible y ``desde``), ``moneda``, ``directo`` (siempre falso: en un combo se escogen
        las opciones en su ficha), ``partes`` («Pañal (RN, S o M) + Wipes») y ``disponibilidad`` (``{'estado',
        'texto'}``, la misma regla que la ficha). Los agotados van al final.
        """
        self.ensure_one()
        if not combos:
            return []
        con_tarifa = bool(request) and hasattr(request, 'pricelist')
        precios = combos._get_sales_prices(self) if con_tarifa else {}
        moneda = (request.pricelist.currency_id if con_tarifa else None) or self.currency_id
        items = []
        for combo in combos:
            precio = precios.get(combo.id, {}).get('price_reduce', combo.list_price)
            extras = combo.sudo()._dcasa_combo_extras_minimos()
            items.append({
                'producto': combo,
                'precio': precio + sum(extras),
                'desde': combo.sudo()._dcasa_combo_tiene_extras(),
                'moneda': moneda,
                'directo': False,
                'partes': combo._dcasa_partes_texto(),
                'disponibilidad': combo._dcasa_disponibilidad_ficha(),
            })
        items.sort(key=lambda item: item['disponibilidad']['estado'] == AGOTADO)
        return items

    def _dcasa_combos_web(self, limit=None):
        """Los combos del sitio listos para pintar (``_dcasa_combos_items``)."""
        self.ensure_one()
        items = self._dcasa_combos_items(self._dcasa_combos())
        return items[:limit] if limit else items

    def _dcasa_combos_firma(self):
        """Lo que define el menú «Combos» y la banda de la portada (qué combos, sus partes y opciones y cuándo cambió
        cada uno): va en la clave de la página que Odoo guarda (``WebsitePage._get_cache_key``), así publicar, cambiar o
        archivar un combo se ve al momento y no a la hora."""
        self.ensure_one()
        combos = self._dcasa_combos().sudo()
        grupos = combos.combo_ids
        return (tuple((c.id, c.write_date, c.list_price) for c in combos),
                tuple((g.id, g.write_date, g.name) for g in grupos),
                tuple((i.id, i.write_date, i.product_id.id, i.extra_price) for i in grupos.combo_item_ids))


class WebsitePage(models.Model):
    _inherit = 'website.page'

    def _get_cache_key(self, request):
        clave = super()._get_cache_key(request)
        website = getattr(request, 'website', None)
        if website:
            clave += (website._dcasa_combos_firma(),)
        return clave


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _dcasa_combo_extras_minimos(self):
        """Por cada parte, lo menos que suma escoger una de sus opciones a la venta (casi siempre 0)."""
        self.ensure_one()
        minimos = []
        for grupo in self.combo_ids:
            extras = [item.extra_price for item in grupo.combo_item_ids
                      if item.product_id.active and item.product_id.sale_ok]
            minimos.append(min(extras) if extras else 0.0)
        return minimos

    def _dcasa_combo_tiene_extras(self):
        """¿Alguna opción cambia el precio del combo? Entonces el precio se dice «desde»."""
        self.ensure_one()
        return any(item.extra_price for item in self.combo_ids.combo_item_ids)

    def _dcasa_partes_lista(self):
        """Una frase por parte del combo: el nombre de la parte y, si hay que escoger, sus opciones a la venta en el
        orden de la tienda («Pañal (RN, S o M)»; las agotadas no se ofrecen, salvo que todas lo estén). ``[]`` si no es
        un combo."""
        self.ensure_one()
        frases = []
        for parte in self._dcasa_partes_del_combo():
            opciones = [o for o in parte['opciones'] if o['disponibilidad'] != AGOTADO] or parte['opciones']
            nombres = []
            for opcion in opciones:
                nombre = opcion['talla'] or opcion['variante'].product_tmpl_id._dcasa_nombre_cliente()
                if nombre not in nombres:
                    nombres.append(nombre)
            if len(parte['opciones']) > 1 and nombres:
                frases.append(f"{parte['nombre']} ({unir_con_o(nombres)})")
            else:
                frases.append(parte['nombre'])
        return frases

    def _dcasa_partes_texto(self):
        """Las partes del combo en una línea: «Pañal (RN, S o M) + Wipes» (vacío si no es un combo)."""
        return ' + '.join(self._dcasa_partes_lista())

    def _dcasa_combos_sugeridos(self, website, limite=2):
        """Para la ficha de una parte: los combos de este sitio (publicados, a la venta y no agotados) que llevan alguna
        de sus variantes, como los pinta ``Website._dcasa_combos_items``."""
        self.ensure_one()
        if not website or self.type == 'combo':
            return []
        candidatos = self.sudo().product_variant_ids._dcasa_combos_que_lo_llevan()
        if not candidatos:
            return []
        del_sitio = website._dcasa_combos().filtered(lambda c: c.id in candidatos.ids)
        items = [item for item in website._dcasa_combos_items(del_sitio)
                 if item['disponibilidad']['estado'] != AGOTADO]
        return items[:limite]


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    dcasa_aviso_combo = fields.Char(
        'Combos armados en el carrito', copy=False, readonly=True,
        help='Los combos que la tienda armó sola con piezas sueltas del carrito (uno por renglón). El carrito lo dice '
             'una vez («Lo pasamos a combo») y lo borra.')
    dcasa_aviso_combo_ahorro = fields.Monetary(
        'Ahorro de los combos armados', copy=False, readonly=True, currency_field='currency_id',
        help='Lo que bajó el total del carrito al armar esos combos (el total de antes menos el de después).')

    # --- ¿Se puede tocar este carrito? -------------------------------------------------------------------------

    def _dcasa_combos_web_permitido(self):
        """Solo carritos de la web, sin confirmar ni bloquear, sin apartado y sin un cobro en marcha o hecho."""
        self.ensure_one()
        if not self.website_id or self.state != 'draft' or self.locked:
            return False
        if 'dcasa_apartado_vence' in self._fields and self.dcasa_apartado_vence:
            return False
        return not self.transaction_ids.filtered(lambda tx: tx.state in ('pending', 'authorized', 'done'))

    def _dcasa_combo_sueltas(self):
        """``{variante: unidades}`` de las líneas sueltas que pueden pasar a un combo."""
        cantidades = {}
        for linea in self.order_line:
            if linea._dcasa_combo_suelta():
                cantidades[linea.product_id] = cantidades.get(linea.product_id, 0) + int(linea.product_uom_qty)
        return cantidades

    def _dcasa_combos_candidatos(self, sueltas):
        """Los combos de este sitio (publicados y a la venta) que llevan alguna de las variantes sueltas."""
        variantes = self.env['product.product'].concat(*sueltas)
        combos = variantes._dcasa_combos_que_lo_llevan()
        if not combos:
            return combos
        dominio = Domain.AND([self.website_id._dcasa_combos_dominio(), [('id', 'in', combos.ids)]])
        return self.env['product.template'].sudo().search(dominio, order='website_sequence asc, id asc')

    @staticmethod
    def _dcasa_plan_combo(combo, sueltas):
        """Qué opción de cada parte se usa (la que más unidades sueltas tiene; a igualdad, la que menos suma al precio)
        o ``None`` si a alguna parte no le queda ninguna suelta. Una misma variante no cubre dos partes."""
        plan = []
        for grupo in combo.sudo().combo_ids:
            opciones = [item for item in grupo.combo_item_ids if item.product_id in sueltas]
            if not opciones:
                return None
            plan.append(max(opciones, key=lambda it: (sueltas[it.product_id], -it.extra_price, -it.id)))
        if not plan or len({item.product_id for item in plan}) != len(plan):
            return None
        return plan

    # --- Armar el combo -----------------------------------------------------------------------------------------

    def _dcasa_combos_web_al_dia(self):
        """Arma los combos que le convienen a la clienta con las piezas sueltas de su carrito de la web.

        Por cada combo posible se ensaya (dentro de un savepoint que se deshace) armar varias cantidades y se mide el
        total que pagaría (con el carrito revisado como al agregar: envío, premios, promociones); solo se arma la que
        de verdad lo baja. Devuelve las líneas de combo que se armaron (vacío si nada cambió)."""
        armadas = self.env['sale.order.line']
        for orden in self.sudo():
            if not orden._dcasa_combos_web_permitido():
                continue
            for _vuelta in range(MAX_VUELTAS):
                linea = orden._dcasa_armar_el_mejor_combo()
                if not linea:
                    break
                armadas |= linea
        return armadas

    def _dcasa_armar_el_mejor_combo(self):
        """Arma (de verdad) el combo y la cantidad que más bajan el total, o nada. Devuelve la línea del combo."""
        self.ensure_one()
        sueltas = self._dcasa_combo_sueltas()
        if not sueltas:
            return None
        planes = []
        for combo in self._dcasa_combos_candidatos(sueltas):
            plan = self._dcasa_plan_combo(combo, sueltas)
            if plan:
                planes.append((combo, plan))
        if not planes:
            return None
        antes = self._dcasa_ensayar(None, None, 0)
        if antes is None:
            return None
        mejor = None
        for combo, plan in planes:
            for cuantos in _cantidades_a_probar(min(sueltas[item.product_id] for item in plan)):
                total = self._dcasa_ensayar(combo, plan, cuantos)
                if total is None or self.currency_id.compare_amounts(total, antes) >= 0:
                    continue
                if mejor is None or self.currency_id.compare_amounts(total, mejor[0]) < 0:
                    mejor = (total, combo, plan, cuantos)
        if not mejor:
            return None
        _total, combo, plan, cuantos = mejor
        return self._dcasa_armar_combo(combo, plan, cuantos, antes)

    def _dcasa_total_de_la_clienta(self):
        """Lo que pagaría la clienta: el total del pedido después de revisar el carrito como lo hace la tienda al
        agregar algo (precio del envío, premios de puntos, promociones de envío)."""
        self._verify_cart_after_update()
        self.env.flush_all()
        self.invalidate_recordset(['amount_total'])
        return self.amount_total

    def _dcasa_ensayar(self, combo, plan, cuantos):
        """El total que pagaría la clienta con ``cuantos`` combos armados con sus piezas sueltas (sin ``combo``: con el
        carrito como está). Nada queda hecho: todo se deshace. ``None`` si no se puede armar."""
        resultado = []
        globo = _globo_de_la_sesion()
        try:
            with self.env.cr.savepoint():
                if combo is None or self._dcasa_poner_combo(combo, plan, cuantos):
                    resultado.append(self._dcasa_total_de_la_clienta())
                raise _Deshacer
        except _Deshacer:
            pass
        except UserError as error:
            _logger.info('Carrito %s: no se pudo ensayar el combo %s: %s', self.id, combo and combo.id, error)
        finally:
            _reponer_globo(globo)
        return resultado[0] if resultado else None

    def _dcasa_armar_combo(self, combo, plan, cuantos, antes):
        """Arma de verdad ``cuantos`` combos (dentro de un savepoint: si algo no cuadra o el total no baja, nada
        cambia) y deja el aviso para el carrito. Devuelve la línea del combo o ``None``."""
        self.ensure_one()
        globo = _globo_de_la_sesion()
        try:
            with self.env.cr.savepoint():
                linea = self._dcasa_poner_combo(combo, plan, cuantos)
                despues = self._dcasa_total_de_la_clienta() if linea else None
                if despues is None or self.currency_id.compare_amounts(despues, antes) >= 0:
                    raise _Deshacer
        except _Deshacer:
            _reponer_globo(globo)
            return None
        except UserError as error:
            _logger.info('Carrito %s: no se pudo armar el combo %s: %s', self.id, combo.id, error)
            _reponer_globo(globo)
            return None
        nombres = [n for n in (self.dcasa_aviso_combo or '').split('\n') if n]
        nombre = combo._dcasa_nombre_cliente()
        if nombre not in nombres:
            nombres.append(nombre)
        self.write({
            'dcasa_aviso_combo': '\n'.join(nombres),
            'dcasa_aviso_combo_ahorro': self.dcasa_aviso_combo_ahorro + self.currency_id.round(antes - despues),
        })
        return linea

    def _dcasa_poner_combo(self, combo, plan, cuantos):
        """Pasa ``cuantos`` unidades sueltas de cada opción de ``plan`` a ``cuantos`` combos, con las mismas llamadas
        que usa la tienda al agregar un combo desde su configurador (la línea del combo y una línea por pieza, colgadas
        de ella). Devuelve la línea del combo o ``None`` si algo no cuadra (quien llama deshace)."""
        orden = self.with_context(skip_cart_verification=True)
        for item in plan:
            if not orden._dcasa_quitar_sueltas(item.product_id, cuantos):
                return None
        respuesta = orden._cart_add(product_id=combo.product_variant_id.id, quantity=cuantos)
        linea = self.order_line.filtered(lambda ln: ln.id == respuesta.get('line_id'))
        if not linea or respuesta.get('quantity') != cuantos:
            return None
        for item in plan:
            pieza = orden._cart_add(product_id=item.product_id.id, quantity=cuantos, linked_line_id=linea.id,
                                    combo_item_id=item.id)
            if not pieza.get('line_id') or pieza.get('quantity') != cuantos:
                return None
        linea._check_validity()
        if self._check_combo_quantities(linea):
            return None
        return linea

    def _dcasa_quitar_sueltas(self, variante, cuantas):
        """Baja ``cuantas`` unidades de las líneas sueltas de ``variante`` (la promoción por pares vuelve a acomodar
        las que quedan). ¿Se pudo?"""
        objetivo = None
        for _intento in range(6):
            lineas = self.order_line.filtered(lambda ln: ln.product_id == variante and ln._dcasa_combo_suelta())
            hay = int(sum(lineas.mapped('product_uom_qty')))
            if objetivo is None:
                objetivo = hay - cuantas
                if objetivo < 0:
                    return False
            if hay == objetivo:
                return True
            if hay < objetivo or not lineas:
                return False
            linea = lineas.sorted(lambda ln: (ln.product_uom_qty, ln.id))[0]
            nueva = max(0, int(linea.product_uom_qty) - (hay - objetivo))
            self._cart_update_line_quantity(line_id=linea.id, quantity=nueva)
        return False

    # --- Lo que lee el carrito ----------------------------------------------------------------------------------

    def _dcasa_aviso_combo_leer(self, limpiar=True):
        """El aviso «Lo pasamos a combo» (``{'texto': 'Combo A y Combo B', 'ahorro': 1.0}``) o ``None``. Se dice una
        vez: al leerlo se borra (como el aviso de existencias de Odoo, ``_get_shop_warning``)."""
        self.ensure_one()
        if not self.dcasa_aviso_combo:
            return None
        aviso = {'texto': unir_con_y([n for n in self.dcasa_aviso_combo.split('\n') if n]),
                 'ahorro': self.dcasa_aviso_combo_ahorro}
        if limpiar:
            self.sudo().write({'dcasa_aviso_combo': False, 'dcasa_aviso_combo_ahorro': 0.0})
        return aviso

    def _dcasa_sugerencias_combo(self):
        """``{id de línea: sugerencia}`` para las líneas sueltas del carrito que son parte de un combo de este sitio
        (publicado, a la venta y no agotado) al que le falta alguna parte.

        Cada sugerencia: ``combo``, ``precio`` y ``desde`` (los de la tienda), ``moneda``, ``falta`` (el nombre de la
        parte que falta, si es una sola) y lo que se ofrece: ``agregar`` (el producto que se agrega de un clic, si la
        parte que falta es uno solo y se compra directo) o ``url`` y ``enlace`` (su ficha o la del combo). Si al combo
        no le falta nada, no se sugiere: es que armarlo no le baja el total a la clienta."""
        self.ensure_one()
        if not self._dcasa_combos_web_permitido():
            return {}
        sueltas = self._dcasa_combo_sueltas()
        if not sueltas:
            return {}
        website = self.website_id
        candidatos = self._dcasa_combos_candidatos(sueltas)
        if not candidatos:
            return {}
        items = {item['producto'].id: item for item in website._dcasa_combos_items(candidatos)
                 if item['disponibilidad']['estado'] != AGOTADO}
        sugerencias = {}
        for linea in self.website_order_line:
            if linea.product_id not in sueltas or not linea._dcasa_combo_suelta():
                continue
            for combo in candidatos:
                item = items.get(combo.id)
                grupos = combo.combo_ids
                if not item or linea.product_id not in grupos.combo_item_ids.product_id:
                    continue
                faltan = grupos.filtered(lambda g: not any(it.product_id in sueltas for it in g.combo_item_ids))
                if not faltan:
                    continue
                sugerencias[linea.id] = self._dcasa_sugerencia(combo, item, faltan)
                break
        return sugerencias

    def _dcasa_sugerencia(self, combo, item, faltan):
        website = self.website_id
        sugerencia = {'combo': combo, 'precio': item['precio'], 'desde': item['desde'], 'moneda': item['moneda'],
                      'falta': faltan.name if len(faltan) == 1 else '', 'agregar': None,
                      'url': combo.website_url, 'enlace': 'Ver el combo'}
        if len(faltan) != 1:
            return sugerencia
        opciones = faltan.combo_item_ids.product_id.filtered(
            lambda v: v.active and v.sale_ok and v.product_tmpl_id._dcasa_disponibilidad(v) != AGOTADO)
        plantillas = self.env['product.template'].search(Domain.AND([
            website._dcasa_dominio_publicado(), [('id', 'in', opciones.product_tmpl_id.ids)]]))
        if len(plantillas) != 1:
            return sugerencia
        if len(opciones) == 1 and website._dcasa_compra_directa(plantillas):
            sugerencia['agregar'] = plantillas
        else:
            sugerencia.update(url=plantillas.website_url, enlace=f'Ver {faltan.name}')
        return sugerencia


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _dcasa_combo_suelta(self):
        """¿Puede esta línea pasar a un combo? Una línea simple (como las de los kits y los pares: no combo ni pieza de
        combo, sin atributos escritos, en la unidad del producto), un número entero de unidades, sin facturar ni
        entregar, al precio del sistema, y que no sea el envío, un premio de puntos ni parte de un kit."""
        self.ensure_one()
        if not self._dcasa_kit_simple() or self.dcasa_kit_id:
            return False
        if ('is_delivery' in self._fields and self.is_delivery) \
                or ('dcasa_canje_id' in self._fields and self.dcasa_canje_id) \
                or ('is_reward_line' in self._fields and self.is_reward_line):
            return False
        cantidad = self.product_uom_qty
        if cantidad <= 0 or cantidad != int(cantidad) or self.qty_invoiced or self.qty_delivered:
            return False
        return not self._dcasa_par_a_mano()
