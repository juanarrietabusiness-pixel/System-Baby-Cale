"""Kits armables: varias piezas que ya existen, juntas, a un precio especial (dueño de Baby Caleb, 2026-12-14).

Un kit NO es un producto: no tiene foto ni existencias propias. Cada pieza sigue siendo su producto (el inventario baja
bien y los reportes por producto no cambian). Ejemplos del dueño (los crea Gerencia; ninguna cifra vive aquí):
«Kit Primera Navidad» = pañal Nateen de cierre (RN, S o M) + toallitas Dany Baby; «Kit Mamá» = fular Moon + toallitas.

* **El dato** es ``dcasa.kit``: nombre, precio del kit (sin ITBMS, como los precios de lista), vigencia opcional (día
  de Panamá, inclusive) y sus piezas (``dcasa.kit.pieza``: las variantes que sirven y cuántas por kit). Lo cambian solo
  quienes cambian precios (``_puede_cambiar_precios`` de dcasa_base). El precio del kit tiene que ser mayor que 0 y
  menor que la suma de los precios normales de sus piezas (con la variante más barata de cada una): si no, no es kit.
* **Sin líneas negativas** (la factura electrónica de la DGI no las acepta, igual que en los combos): las unidades que
  forman un kit van en sus propias líneas, marcadas con el kit (``dcasa_kit_id``), y cada una cuesta su parte del precio
  del kit: el ahorro se reparte en proporción a los precios normales y los centavos que sobran van en la última pieza,
  así un kit suma exactamente su precio. Entra por ``_get_display_price`` (el camino del precio de lista, como el precio
  en combo y el precio por par) y es el «precio autorizado» del tope de la vendedora (``_dcasa_precio_autorizado``):
  lo autorizó Gerencia, no es una rebaja suya (lo que ella rebaje encima, sí cuenta).
* **Se arma solo** en cada cambio de líneas (junto con los combos, ``_dcasa_recalcular_combos``, que corre antes de
  medir el tope al crear, cambiar o quitar líneas): cuenta cuántos kits completos hay y escoge el reparto que más le
  ahorra a la clienta (dos kits pueden compartir una pieza, como las toallitas). Si una línea trae más unidades de las
  que entran en kits, se parte: la parte del kit en su línea y lo demás en otra. Las unidades de un kit no van por
  pares (la promoción «2 por…» no se suma); las que sobran sí, si hacen par. Quitar una pieza, o que el kit venza o se
  archive, devuelve las demás a su precio normal la próxima vez que cambian las líneas.
* **Lo que no se toca**: ventas confirmadas, bloqueadas o canceladas; los pedidos de la tienda en línea (que en Baby
  Caleb está encendida y recibe pedidos: ahí un kit no se arma solo, ``_dcasa_kits_armables``; para vender un kit por
  la web se usa un producto «Combo» de Odoo, con su precio fijo, probado en ``tests/test_combo_web.py``); líneas
  facturadas o entregadas, con precio puesto a mano, de combos, secciones y anticipos.
* **En el papel** (cotización, página del cliente, factura/comprobante y el resumen de Juan) cada pieza sale a su
  precio normal y, debajo, «Descuento Kit …: −$X» (``_dcasa_combo_en_papel``, el mismo de los combos).
* Las banderas internas valen solo con ``INTERNO`` (website_dcasa); los campos del sistema no se escriben desde afuera.
"""
import itertools
from datetime import datetime

import pytz

from odoo import api, fields, models
from odoo.addons.dcasa_base.models.product import _puede_cambiar_precios
from odoo.addons.website_dcasa.models.campana import INTERNO, es_interno
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare, float_is_zero

from .combo_armable import SIN_RECALCULAR, _combo_en_papel, _moneda

ZONA = 'America/Panama'
CAMPOS_DEL_SISTEMA = frozenset({'dcasa_kit_id', 'dcasa_kit_precio', 'dcasa_kit_ahorro_unitario'})
MAX_CANTIDAD = 20
MAX_COMBINACIONES = 3000


def hoy_en_panama():
    """El día de hoy en Panamá (la vigencia de un kit es por día de Panamá, inclusive)."""
    return datetime.now(pytz.timezone(ZONA)).date()


def _aviso_gerencia(env):
    return AccessError(env._('Solo Gerencia crea o cambia los kits y su precio.'))


def _entero(cantidad):
    if float_is_zero(cantidad - round(cantidad), precision_digits=6):
        return int(round(cantidad))
    return None


def _mejor_reparto(candidatos, armar):
    """El reparto más barato para la clienta: ``armar(cuantos)`` → ``(costo, kits, instancias)`` o ``None``. Se prueban
    todas las combinaciones (un pedido normal tiene pocas); a igual costo, más kits (la clienta ve el kit que pidió y
    paga lo mismo). Con demasiadas, se suma un kit a la vez mientras no encarezca."""
    if not candidatos:
        return None
    mejor = armar([0] * len(candidatos))
    rangos = [range(maximo + 1) for _kit, maximo in candidatos]
    total = 1
    for rango in rangos:
        total *= len(rango)
    if total <= MAX_COMBINACIONES:
        for cuantos in itertools.product(*rangos):
            prueba = armar(list(cuantos))
            if prueba and (prueba[0], -prueba[1]) < (mejor[0], -mejor[1]):
                mejor = prueba
        return mejor
    cuantos = [0] * len(candidatos)
    while True:
        pruebas = []
        for i, (_kit, maximo) in enumerate(candidatos):
            if cuantos[i] < maximo:
                prueba = armar(cuantos[:i] + [cuantos[i] + 1] + cuantos[i + 1:])
                if prueba and prueba[0] <= mejor[0]:
                    pruebas.append((prueba, i))
        if not pruebas:
            return mejor
        mejor, elegido = min(pruebas, key=lambda x: (x[0][0], -x[0][1]))
        cuantos[elegido] += 1


class DcasaKit(models.Model):
    _name = 'dcasa.kit'
    _description = 'Kit armable'
    _inherit = ['mail.thread']
    _order = 'sequence, id'

    name = fields.Char('Nombre del kit', required=True, tracking=True,
                       help='Así sale en la cotización: «Descuento Kit Primera Navidad».')
    active = fields.Boolean('Activo', default=True, tracking=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company', 'Empresa', default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    precio_kit = fields.Float(
        'Precio del kit', digits='Product Price', required=True, tracking=True,
        help='Lo que cuesta un kit completo, sin ITBMS (como los precios de lista). Menor que la suma de sus piezas.')
    vigente_desde = fields.Date('Desde', tracking=True, help='Primer día del kit (Panamá). Vacío: desde ya.')
    vigente_hasta = fields.Date('Hasta (inclusive)', tracking=True,
                                help='Último día del kit (Panamá), inclusive. Vacío: sin fecha de fin.')
    pieza_ids = fields.One2many('dcasa.kit.pieza', 'kit_id', 'Piezas', copy=True)
    nota = fields.Char('Nota para el equipo')
    precio_normal = fields.Float('Precio normal (lo más barato)', digits='Product Price',
                                 compute='_compute_precios',
                                 help='La suma de las piezas a su precio normal, con la opción más barata de cada una.')
    ahorro = fields.Float('Ahorra (al menos)', digits='Product Price', compute='_compute_precios')
    estado = fields.Selection([('vigente', 'Vigente'), ('por_empezar', 'Por empezar'), ('vencido', 'Vencido'),
                               ('archivado', 'Archivado')], compute='_compute_estado', string='Estado')

    @api.depends('pieza_ids.product_ids.lst_price', 'pieza_ids.cantidad', 'precio_kit')
    def _compute_precios(self):
        for kit in self:
            kit.precio_normal = kit._precio_normal_minimo()
            kit.ahorro = kit.precio_normal - kit.precio_kit if kit.precio_normal else 0.0

    @api.depends('active', 'vigente_desde', 'vigente_hasta')
    def _compute_estado(self):
        hoy = hoy_en_panama()
        for kit in self:
            if not kit.active:
                kit.estado = 'archivado'
            elif kit.vigente_desde and kit.vigente_desde > hoy:
                kit.estado = 'por_empezar'
            elif kit.vigente_hasta and kit.vigente_hasta < hoy:
                kit.estado = 'vencido'
            else:
                kit.estado = 'vigente'

    def _precio_normal_minimo(self):
        self.ensure_one()
        return sum(min(pieza.product_ids.mapped('lst_price') or [0.0]) * pieza.cantidad for pieza in self.pieza_ids)

    @api.constrains('precio_kit', 'pieza_ids', 'vigente_desde', 'vigente_hasta')
    def _check_kit(self):
        for kit in self:
            kit._validar()

    def _validar(self):
        self.ensure_one()
        digitos = self.env['decimal.precision'].precision_get('Product Price')
        if float_compare(self.precio_kit, 0.0, precision_digits=digitos) <= 0:
            raise ValidationError(self.env._('El precio del kit «%s» tiene que ser mayor que 0.', self.name))
        if len(self.pieza_ids) < 2:
            raise ValidationError(self.env._('Un kit lleva al menos 2 piezas («%s»).', self.name))
        if any(not pieza.product_ids for pieza in self.pieza_ids):
            raise ValidationError(self.env._('Cada pieza del kit «%s» necesita al menos un producto.', self.name))
        normal = self._precio_normal_minimo()
        if float_compare(self.precio_kit, normal, precision_digits=digitos) >= 0:
            raise ValidationError(self.env._(
                'El precio del kit «%(kit)s» tiene que ser menor que sus piezas a precio normal (%(normal)s); si no, '
                'no es un kit.', kit=self.name, normal=_moneda(self.currency_id or self.env.company.currency_id,
                                                               normal)))
        if self.vigente_desde and self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            raise ValidationError(self.env._('La fecha «Hasta» del kit «%s» va después de «Desde».', self.name))

    @api.model
    def _vigentes(self, fecha=None, compania=None):
        """Los kits que valen ese día (Panamá) en esa empresa."""
        fecha = fecha or hoy_en_panama()
        compania = compania or self.env.company
        return self.sudo().search([
            ('active', '=', True), ('company_id', 'in', [False, compania.id]),
            '|', ('vigente_desde', '=', False), ('vigente_desde', '<=', fecha),
            '|', ('vigente_hasta', '=', False), ('vigente_hasta', '>=', fecha)])

    # --- Solo Gerencia --------------------------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        return super().create(vals_list)

    def write(self, vals):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        return super().write(vals)

    def unlink(self):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        if self.env['sale.order.line'].sudo().search_count([('dcasa_kit_id', 'in', self.ids)], limit=1):
            raise UserError(self.env._('Este kit ya se usó en ventas: archívalo en vez de borrarlo.'))
        return super().unlink()

    # --- Textos (los mismos para Juan, Brian y el panel) -----------------------------------------------------

    def _texto_piezas(self):
        self.ensure_one()
        return ' + '.join(pieza._texto() for pieza in self.pieza_ids)

    def _texto_vigencia(self):
        self.ensure_one()
        if self.vigente_hasta:
            return self.env._('hasta el %s', self.vigente_hasta.strftime('%d/%m/%Y'))
        return self.env._('sin fecha de fin')


class DcasaKitPieza(models.Model):
    _name = 'dcasa.kit.pieza'
    _description = 'Pieza de un kit armable'
    _order = 'sequence, id'

    kit_id = fields.Many2one('dcasa.kit', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_ids = fields.Many2many(
        'product.product', 'dcasa_kit_pieza_producto_rel', 'pieza_id', 'product_id', string='Sirve cualquiera de',
        required=True, domain=[('sale_ok', '=', True)],
        help='Las variantes que sirven para esta pieza (por ejemplo, las tallas RN, S y M del mismo pañal).')
    cantidad = fields.Integer('Cuántas por kit', default=1, required=True)

    _cantidad_valida = models.Constraint('CHECK(cantidad >= 1 AND cantidad <= 20)',
                                         'Cada pieza va de 1 a 20 unidades por kit.')

    @api.constrains('product_ids', 'cantidad')
    def _check_pieza(self):
        for kit in self.kit_id:
            kit._validar()

    @api.model_create_multi
    def create(self, vals_list):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        return super().create(vals_list)

    def write(self, vals):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        return super().write(vals)

    def unlink(self):
        if not _puede_cambiar_precios(self.env):
            raise _aviso_gerencia(self.env)
        return super().unlink()

    def _texto(self):
        """«Pañales Nateen de cierre (RN, S o M)» o «2 × Fular Moon»."""
        self.ensure_one()
        productos = self.product_ids.with_context(display_default_code=False).sorted(
            lambda p: (p.product_tmpl_id.id, p.product_template_attribute_value_ids.mapped(
                'product_attribute_value_id.sequence'), p.product_template_attribute_value_ids.ids, p.id))
        plantillas = productos.product_tmpl_id
        if len(plantillas) == 1 and len(productos) > 1:
            opciones = [p.product_template_attribute_value_ids._get_combination_name() or p.display_name
                        for p in productos]
            texto = f"{plantillas.name} ({', '.join(opciones[:-1])} {self.env._('o')} {opciones[-1]})"
        else:
            texto = f" {self.env._('o')} ".join(productos.mapped('display_name'))
        return f'{self.cantidad} × {texto}' if self.cantidad > 1 else texto


# =====================================================================================================================
# La venta
# =====================================================================================================================

class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _dcasa_recalcular_combos(self, sin=None):
        # Corre antes de medir el tope (dcasa_base) y antes de revisar la promoción del envío (dcasa_envios): cada pieza
        # de un kit queda con su parte del precio del kit, o vuelve a la normal. Con ``sin`` (líneas que se van a
        # quitar) no: se arma después, ya sin ellas.
        super()._dcasa_recalcular_combos(sin=sin)
        if not sin:
            self._dcasa_kits_al_dia()

    def _dcasa_kits_armables(self):
        self.ensure_one()
        return not self.website_id and self.state in ('draft', 'sent') and not self.locked

    def _dcasa_kits_al_dia(self):
        """Arma (o desarma) los kits de cada venta abierta según lo que traen sus líneas. ¿Cambió algo?"""
        if es_interno(self.env, SIN_RECALCULAR):
            return False
        cambio = False
        Kit = self.env['dcasa.kit']
        for orden in self.exists():
            if not orden._dcasa_kits_armables():
                continue
            lineas = orden.order_line.filtered(lambda ln: ln._dcasa_kit_elegible())
            if not lineas:
                continue
            kits = Kit._vigentes(compania=orden.company_id)
            if not kits and not lineas.filtered('dcasa_kit_id'):
                continue
            deseado = orden._dcasa_reparto_de_kits(lineas, kits)
            cambio = orden._dcasa_acomodar_kits(lineas, deseado) or cambio
        return cambio

    # --- El reparto que más ahorra --------------------------------------------------------------------------

    def _dcasa_reparto_de_kits(self, lineas, kits):
        """``{producto: {(kit, precio_unitario, ahorro_unitario): unidades}}``: las unidades de cada producto que van en
        kits, con su parte del precio. Se escoge el reparto con el que la clienta paga menos (contando la promoción por
        pares de las unidades que sobran)."""
        self.ensure_one()
        moneda = self.currency_id or self.company_id.currency_id
        unidades, normal, par = {}, {}, {}
        for linea in lineas:
            producto = linea.product_id
            unidades[producto] = unidades.get(producto, 0) + _entero(linea.product_uom_qty)
            if producto not in normal:
                normal[producto] = linea._get_pricelist_price()
                precio_par = linea._dcasa_par_en_moneda() if producto.dcasa_precio_par > 0 else 0.0
                par[producto] = precio_par if precio_par and moneda.compare_amounts(
                    precio_par / 2, normal[producto]) < 0 else 0.0
        precio_kit = {kit: self.company_id.currency_id._convert(
            kit.precio_kit, moneda, self.company_id, self.date_order or fields.Datetime.now(), round=False)
            for kit in kits}
        candidatos = []
        for kit in kits:
            maximo = min((sum(unidades.get(p, 0) for p in pieza.product_ids) // pieza.cantidad
                          for pieza in kit.pieza_ids), default=0)
            if maximo > 0:
                candidatos.append((kit, min(maximo, MAX_CANTIDAD)))

        def costo_suelto(producto, cuantas):
            if par.get(producto):
                return (cuantas // 2) * par[producto] + (cuantas % 2) * normal[producto]
            return cuantas * normal[producto]

        def armar(cuantos):
            """Arma ``cuantos[i]`` kits del candidato i. ``(costo, kits, instancias)`` o ``None`` si no alcanza."""
            quedan = dict(unidades)
            instancias = []
            for (kit, _max), veces in zip(candidatos, cuantos, strict=True):
                for _vez in range(veces):
                    piezas = []
                    for pieza in kit.pieza_ids:
                        falta = pieza.cantidad
                        usadas = []
                        opciones = sorted((p for p in pieza.product_ids if quedan.get(p)),
                                          key=lambda p: (-normal[p], -quedan[p], p.id))
                        for producto in opciones:
                            toma = min(falta, quedan[producto])
                            quedan[producto] -= toma
                            falta -= toma
                            usadas.append((producto, toma))
                            if not falta:
                                break
                        if falta:
                            return None
                        piezas.extend(usadas)
                    instancias.append((kit, piezas))
            costo = sum(precio_kit[kit] for kit, _piezas in instancias)
            costo += sum(costo_suelto(p, n) for p, n in quedan.items() if n)
            return moneda.round(costo), len(instancias), instancias

        mejor = _mejor_reparto(candidatos, armar)
        deseado = {}
        for kit, piezas in (mejor[2] if mejor else []):
            for producto, precio, cuantas in self._dcasa_partes_del_kit(piezas, normal, precio_kit[kit], moneda):
                clave = (kit, precio, moneda.round(normal[producto] - precio))
                deseado.setdefault(producto, {})
                deseado[producto][clave] = deseado[producto].get(clave, 0) + cuantas
        return deseado

    @api.model
    def _dcasa_partes_del_kit(self, piezas, normal, precio_kit, moneda):
        """Reparte el precio de UN kit entre sus piezas en proporción a sus precios normales; los centavos que sobran
        van en la última pieza de una sola unidad (o en la última). ``[(producto, precio_unitario, unidades)]``."""
        total_normal = sum(normal[p] * n for p, n in piezas)
        if total_normal <= 0:
            return []
        ultima = max((i for i, (_p, n) in enumerate(piezas) if n == 1), default=len(piezas) - 1)
        partes = []
        acumulado = 0.0
        for i, (producto, cuantas) in enumerate(piezas):
            if i == ultima:
                continue
            precio = moneda.round(normal[producto] * precio_kit / total_normal)
            acumulado += precio * cuantas
            partes.append((i, producto, precio, cuantas))
        producto, cuantas = piezas[ultima]
        partes.append((ultima, producto, moneda.round(max(precio_kit - acumulado, 0.0) / cuantas), cuantas))
        return [(p, precio, n) for _i, p, precio, n in sorted(partes, key=lambda x: x[0])]

    # --- Acomodar las líneas ---------------------------------------------------------------------------------

    def _dcasa_acomodar_kits(self, lineas, deseado):
        """Deja en líneas propias las unidades de cada kit (con su parte del precio) y devuelve lo demás a líneas
        normales. Nunca borra una línea: parte, junta o desmarca (la promoción por pares junta después las sueltas).
        ¿Cambió algo?"""
        self.ensure_one()
        moneda = self.currency_id or self.company_id.currency_id
        Linea = self.env['sale.order.line'].sudo().with_context(**{SIN_RECALCULAR: INTERNO})
        cambio = False
        for producto in lineas.product_id:
            del_producto = lineas.filtered(lambda ln, p=producto: ln.product_id == p).sorted(lambda ln: (ln.sequence,
                                                                                                         ln.id))
            falta = dict(deseado.get(producto, {}))
            normales = Linea.browse()
            for linea_kit in del_producto.filtered('dcasa_kit_id'):
                linea = Linea.browse(linea_kit.id)
                cuantas = _entero(linea.product_uom_qty)
                clave = next((c for c in falta if c[0] == linea.dcasa_kit_id and falta[c] > 0
                              and not moneda.compare_amounts(c[1], linea.dcasa_kit_precio)), None)
                if clave is None:
                    linea.write({'dcasa_kit_id': False, 'dcasa_kit_precio': 0.0, 'dcasa_kit_ahorro_unitario': 0.0})
                    linea._dcasa_reponer_precio()
                    normales |= linea
                    cambio = True
                    continue
                if moneda.compare_amounts(clave[2], linea.dcasa_kit_ahorro_unitario):
                    linea.write({'dcasa_kit_ahorro_unitario': clave[2]})
                if cuantas > falta[clave]:
                    sobran = cuantas - falta[clave]
                    linea.write({'product_uom_qty': falta[clave]})
                    linea._dcasa_reponer_precio()
                    normales |= self._dcasa_copiar_linea(linea, sobran, False)
                    falta[clave] = 0
                    cambio = True
                else:
                    falta[clave] -= cuantas
                    if moneda.compare_amounts(linea.price_unit, linea.technical_price_unit) == 0 \
                            and moneda.compare_amounts(linea.price_unit, linea._dcasa_kit_precio_con_impuestos()):
                        linea._dcasa_reponer_precio()
                        cambio = True
            normales |= Linea.browse(del_producto.filtered(lambda ln: not ln.dcasa_kit_id).ids)
            for clave, pedidas in falta.items():
                cuantas = pedidas
                while cuantas > 0:
                    origen = next((ln for ln in normales if _entero(ln.product_uom_qty) == cuantas), None) \
                        or next((ln for ln in normales if _entero(ln.product_uom_qty) > cuantas), None) \
                        or next(iter(normales), None)
                    if not origen:
                        break   # no debería pasar: el reparto salió de estas mismas unidades
                    tiene = _entero(origen.product_uom_qty)
                    if tiene <= cuantas:
                        origen.write({'dcasa_kit_id': clave[0].id, 'dcasa_kit_precio': clave[1],
                                      'dcasa_kit_ahorro_unitario': clave[2]})
                        origen._dcasa_reponer_precio()
                        normales -= origen
                        cuantas -= tiene
                    else:
                        origen.write({'product_uom_qty': tiene - cuantas})
                        origen._dcasa_reponer_precio()
                        self._dcasa_copiar_linea(origen, cuantas, clave)
                        cuantas = 0
                    cambio = True
        return cambio

    def _dcasa_copiar_linea(self, linea, cuantas, clave):
        """Una línea nueva igual a ``linea`` con ``cuantas`` unidades: del kit ``clave`` o, sin clave, normal. Nace
        con su precio (el del kit o el normal) para que el tope no vea una rebaja que no es."""
        valores = {'order_id': self.id, 'product_uom_qty': cuantas, 'sequence': linea.sequence,
                   'dcasa_kit_id': clave[0].id if clave else False,
                   'dcasa_kit_precio': clave[1] if clave else 0.0,
                   'dcasa_kit_ahorro_unitario': clave[2] if clave else 0.0}
        if 'shop_warning' in linea._fields:
            valores['shop_warning'] = False
        if clave:
            precio = linea._dcasa_con_impuestos(clave[1])
        else:
            precio = linea._dcasa_con_impuestos(linea._get_pricelist_price())
        valores.update(price_unit=precio, technical_price_unit=precio)
        nueva = linea.copy(valores)
        nueva._dcasa_reponer_precio()
        return nueva

    def _dcasa_ahorro_kits(self):
        """Lo que la clienta ahorra por kits en esta venta (sin ITBMS)."""
        self.ensure_one()
        return sum(ln.dcasa_kit_ahorro_unitario * ln.product_uom_qty for ln in self.order_line if ln.dcasa_kit_id)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    dcasa_kit_id = fields.Many2one('dcasa.kit', 'Kit', copy=False, readonly=True, index='btree_not_null',
                                   ondelete='restrict', help='Esta línea es parte de un kit (lo pone el sistema).')
    dcasa_kit_precio = fields.Float('Precio en el kit', digits='Product Price', copy=False, readonly=True,
                                    help='Lo que cuesta cada unidad dentro del kit (su parte del precio del kit).')
    dcasa_kit_ahorro_unitario = fields.Float('Ahorro por unidad (kit)', digits='Product Price', copy=False,
                                             readonly=True)

    def _dcasa_kit_simple(self):
        """Una línea de producto que puede entrar en un kit (como las de la promoción por pares)."""
        self.ensure_one()
        producto = self.product_id
        return bool(producto and not self.display_type and not self.is_downpayment and producto.type != 'combo'
                    and not self.combo_item_id and not self.linked_line_id
                    and self.product_uom_id == producto.uom_id and not self.product_custom_attribute_value_ids
                    and not self.product_no_variant_attribute_value_ids
                    and not self.dcasa_combo_cama_id and not self.dcasa_combo_colchon_ids)

    def _dcasa_kit_elegible(self):
        """¿Cuentan sus unidades para armar kits? Línea simple, un número entero de unidades, sin facturar ni entregar
        y al precio del sistema (lo puesto a mano no se toca; en una línea del kit, un % encima sí se respeta)."""
        self.ensure_one()
        if not self._dcasa_kit_simple() or self.product_uom_qty <= 0 or _entero(self.product_uom_qty) is None \
                or self.qty_invoiced or self.qty_delivered:
            return False
        moneda = self.currency_id or self.order_id.currency_id or self.env.company.currency_id
        if moneda.compare_amounts(self.technical_price_unit, self.price_unit):
            return False
        return bool(self.dcasa_kit_id) or not self.discount or self.pricelist_item_id._show_discount()

    def _dcasa_par_simple(self):
        # Las unidades de un kit no van por pares (la promoción no se suma al kit).
        return super()._dcasa_par_simple() and not self.dcasa_kit_id

    def _dcasa_kit_precio_en_venta(self):
        self.ensure_one()
        return self.dcasa_kit_precio if self.dcasa_kit_id and self.dcasa_kit_precio > 0 else None

    def _dcasa_kit_precio_con_impuestos(self):
        precio = self._dcasa_kit_precio_en_venta()
        return self._dcasa_con_impuestos(precio) if precio is not None else None

    def _get_display_price(self):
        precio = self._dcasa_kit_precio_en_venta()
        if precio is not None:
            return precio
        return super()._get_display_price()

    def _compute_discount(self):
        super()._compute_discount()
        for linea in self:
            if linea.discount and linea.dcasa_kit_id and linea.pricelist_item_id._show_discount():
                linea.discount = 0.0

    def _dcasa_precio_autorizado(self):
        """El precio del kit lo autorizó Gerencia: no cuenta como rebaja de la vendedora (sí lo que rebaje encima)."""
        autorizado = super()._dcasa_precio_autorizado()
        kit = self._dcasa_kit_precio_con_impuestos()
        return autorizado if kit is None else min(autorizado, kit)

    @api.model_create_multi
    def create(self, vals_list):
        if not es_interno(self.env, SIN_RECALCULAR):
            vals_list = [{k: v for k, v in vals.items() if k not in CAMPOS_DEL_SISTEMA} for vals in vals_list]
        return super().create(vals_list)

    def write(self, vals):
        if CAMPOS_DEL_SISTEMA & set(vals) and not es_interno(self.env, SIN_RECALCULAR):
            vals = {k: v for k, v in vals.items() if k not in CAMPOS_DEL_SISTEMA}
            if not vals:
                return True
        return super().write(vals)

    def _prepare_invoice_line(self, **optional_values):
        valores = super()._prepare_invoice_line(**optional_values)
        if not self.display_type and self.dcasa_kit_id:
            valores['dcasa_kit_id'] = self.dcasa_kit_id.id
            valores['dcasa_kit_ahorro_unitario'] = self.dcasa_kit_ahorro_unitario
        return valores

    # --- Lo que se lee ----------------------------------------------------------------------------------------

    def _dcasa_kit_texto_descuento(self):
        self.ensure_one()
        return self.env._('Descuento Kit %s', self.dcasa_kit_id.name.removeprefix('Kit ').strip())

    def _dcasa_kit_al_precio_del_sistema(self):
        self.ensure_one()
        if self.display_type or not self.dcasa_kit_id:
            return False
        moneda = self.currency_id or self.order_id.currency_id
        return bool(moneda) and not moneda.compare_amounts(self.technical_price_unit, self.price_unit)

    def _dcasa_combo_en_papel(self, campo_importe='price_subtotal'):
        """Una pieza de kit en el papel: a su precio normal y, debajo, «Descuento Kit …: −$X» (como los combos)."""
        self.ensure_one()
        if self._dcasa_kit_al_precio_del_sistema():
            papel = _combo_en_papel(self, self.dcasa_kit_ahorro_unitario, campo_importe)
            if papel:
                papel['texto'] = self._dcasa_kit_texto_descuento()
            return papel
        return super()._dcasa_combo_en_papel(campo_importe)

    def _dcasa_etiqueta(self):
        etiqueta = super()._dcasa_etiqueta()
        if etiqueta or self.display_type or not self.dcasa_kit_id:
            return etiqueta
        return self.dcasa_kit_id.name


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    dcasa_kit_id = fields.Many2one('dcasa.kit', 'Kit', copy=False, readonly=True, ondelete='restrict')
    dcasa_kit_ahorro_unitario = fields.Float('Ahorro por unidad (kit)', digits='Product Price', copy=False,
                                             readonly=True)

    def _dcasa_kit_de_su_venta(self):
        """¿Sigue siendo la pieza del kit que vino de la venta, al mismo precio? Lo cambiado a mano sale tal cual."""
        self.ensure_one()
        venta = self.sudo().sale_line_ids
        return bool(self.dcasa_kit_id) and self.display_type == 'product' \
            and self.move_id.move_type == 'out_invoice' and len(venta) == 1 and venta.product_id == self.product_id \
            and venta._dcasa_kit_al_precio_del_sistema() \
            and not self.currency_id.compare_amounts(self.price_unit, venta.price_unit)

    def _dcasa_combo_en_papel(self, campo_importe='price_subtotal'):
        self.ensure_one()
        if self._dcasa_kit_de_su_venta():
            papel = _combo_en_papel(self, self.dcasa_kit_ahorro_unitario, campo_importe)
            if papel:
                papel['texto'] = self.sudo().sale_line_ids._dcasa_kit_texto_descuento()
            return papel
        return super()._dcasa_combo_en_papel(campo_importe)

    def _dcasa_etiqueta(self):
        etiqueta = super()._dcasa_etiqueta()
        if etiqueta or not self._dcasa_kit_de_su_venta():
            return etiqueta
        return self.dcasa_kit_id.name
