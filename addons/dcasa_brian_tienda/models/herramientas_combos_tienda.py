"""Brian y el MCP con los combos de Odoo (productos de tipo «Combo») — plan aprobado por el dueño el 2026-12-17.

Un combo de Odoo es un producto de tipo **Combo** con su precio de venta. Sus **partes** son grupos (``product.combo``:
«Pañal», «Wipes») y cada parte trae sus **opciones** (``product.combo.item``: las tallas, cada una una variante real
del catálogo). Ejemplo del dueño: «Combo Cierre» = un pañal (RN, S o M) + una caja de wipes. Al venderlo, la línea del
combo no lleva importe y debajo va una línea por parte: Odoo reparte el precio del combo entre ellas y la bodega
descuenta las partes, nunca el combo.

* ``ver_combos`` (lectura): cada combo con su código, nombre, precio, si está publicado y activo, si tiene foto, y sus
  partes con sus opciones y la etiqueta de cada una (Disponible, Quedan pocas, Agotado: nunca el número), la misma
  que dicen Caleb y la ficha (``_dcasa_partes_del_combo`` de dcasa_catalogo).
* ``crear_combo`` (sensible): nombre, precio, partes en una línea, publicar (de fábrica no) y la foto por enlace.
  Nace sin ITBMS si el negocio no lo cobra (el mismo interruptor que ``crear_producto``).
* ``editar_combo`` (sensible): precio, partes, publicar o foto. No se llama ``cambiar_combo`` porque ese nombre ya
  es de los combos cama + colchón de D'CASA (``dcasa_brian/models/herramientas_combos.py``) y el registro de Brian no
  admite dos herramientas con el mismo nombre.
* Archivar un combo es ``archivar_producto`` de siempre: el combo deja de venderse y sus partes se quedan como estaban,
  así que las ventas y cotizaciones que ya lo llevan no cambian. Ese mismo ``archivar_producto`` no archiva un producto
  que es opción de un combo a la venta (como con los kits): primero se quita del combo.

**Piden confirmación** (el dueño, 2026-12-17: «crear o editar un combo desde Brian debe pedir confirmación en Telegram,
igual que los cambios de precio»): las dos son ``sensible``, así que Brian no las aplica directo; quedan «por
confirmar» con una tarjeta que dice qué va a pasar (``_resumir_crear_combo`` / ``_resumir_editar_combo``) y la aprueba
una persona en el panel o en Telegram (desde el MCP, el aviso con botones le llega a su Telegram). Lo que se puede
revisar sin bajar nada (nombre repetido, precio, partes, combo archivado, pedidos abiertos) se revisa ANTES de dejarla
por confirmar (``_verificar_…``): el error sale en el acto, no al pulsar «Confirmar». La foto se baja al confirmar.

Quién: quien cambia precios (``_puede_cambiar_precios`` de dcasa_base: Gerencia, quien administra el catálogo y los
administradores); una vendedora no las ve. Todo corre con los permisos de quien pregunta (sin ``sudo`` para escribir).

**Las partes en una línea:** «Pañal: NAT-RN, NAT-S, NAT-M; Wipes: WW-80». «;» separa las partes; cada parte lleva su
nombre (así lo ve la clienta), «:» y sus opciones separadas por comas: el código o el nombre exacto de cada talla. Una
opción que coincide con varias variantes no se adivina: el error dice cuáles son, con su código.

**Cambiar las partes de un combo que está en un pedido abierto lo rompería**: Odoo reparte el precio del combo por sus
grupos, y una línea de un grupo que ya no es del combo revienta al recalcular su precio. Por eso ``editar_combo`` no
cambia las partes mientras haya una cotización, un carrito reciente (30 días, como la campaña) o una venta sin facturar
con el combo: lo dice y propone hacer un combo nuevo y archivar este. Las partes nuevas son grupos nuevos; los viejos
se borran solo si nada los nombra (otro combo, una venta vieja), y si no, se quedan sueltos sin salir en la tienda.

**El borde se entera solo:** crear o cambiar el combo escribe el producto (precio, publicado, foto, ``combo_ids``) y
eso ya marca su página en la tienda del borde (dcasa_tienda_borde, ``marcas.py``), y también las de sus partes.

Viven aquí y no en ``dcasa_brian`` porque bajan la foto con el descargador seguro de dcasa_conversaciones (como
``poner_foto_producto``), y este módulo ya depende de los dos.
"""
import base64
import re
from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.addons.dcasa_base import sin_itbms
from odoo.addons.dcasa_brian.models import herramientas_comun as c
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.addons.dcasa_catalogo.models.product import TEXTOS_DISPONIBILIDAD
from odoo.addons.dcasa_conversaciones.models import adjuntos as A
from odoo.addons.website_dcasa.models.campana import DIAS_DE_CARRITO
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare

# Los mismos de ``_puede_cambiar_precios`` (dcasa_base): Gerencia tiene los dos.
QUIEN_CAMBIA_PRECIOS = (('product.group_product_manager', 'base.group_system'),)
MAX_PARTES = 6
MAX_OPCIONES = 12
MAX_NOMBRE_PARTE = 40
MAX_NOMBRE = 120
MAX_PEDIDOS_EN_EL_AVISO = 5
DONDE = 'Ventas › Productos › Productos (abre el combo; las partes están en «Opciones de los combos»)'
PARAM_COMBO = {'type': 'string', 'description': 'El combo: su nombre o su código, p. ej. «Combo Cierre».'}
PARAM_PRECIO = {'type': 'number',
                'description': 'Precio del combo completo, p. ej. 32.50 (si el negocio cobra ITBMS, sin él).'}
PARAM_PARTES = {'type': 'string',
                'description': 'Las partes separadas por «;»: nombre de la parte, «:» y sus opciones (código o nombre '
                               'exacto de cada talla) separadas por comas. P. ej. «Pañal: NAT-RN, NAT-S, NAT-M; '
                               'Wipes: WW-80».'}
PARAM_URL_FOTO = {'type': 'string',
                  'description': 'Enlace https directo a la foto del combo (JPEG, PNG o WebP de hasta 10 MB).'}
EJEMPLO_PARTES = '«Pañal: NAT-RN, NAT-S, NAT-M; Wipes: WW-80»'


class BrianHerramientasCombosTienda(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------ lo común

    @api.model
    def _cb_combo(self, texto):
        """El combo (``product.template`` de tipo Combo) por su nombre o su código. Primero los activos; si ninguno
        coincide, los archivados (para decir que lo está). Un combo nuevo puede llamarse como uno archivado: gana el
        activo, sin preguntar."""
        dominio = [('type', '=', 'combo')]
        try:
            return self._b_resolver('product.template', texto, 'combo', exactos=('default_code',), dominio=dominio)
        except BrianError:
            texto_limpio = str(texto or '').strip()
            if not texto_limpio or self.env['product.template'].search_count(dominio + [
                    '|', ('name', 'ilike', texto_limpio), ('default_code', '=ilike', texto_limpio)], limit=1):
                raise   # la duda es entre combos activos: se pregunta, no se salta a un archivado
            try:
                archivado = self.with_context(active_test=False)._b_resolver(
                    'product.template', texto_limpio, 'combo', exactos=('default_code',),
                    dominio=dominio + [('active', '=', False)])
            except BrianError:
                archivado = None
            if not archivado:
                raise
            return archivado.with_env(self.env)

    @api.model
    def _cb_precio(self, valor):
        try:
            precio = float(str(valor).replace('$', '').replace(',', '').strip())
        except ValueError:
            raise BrianError(self.env._('«%s» no es un precio: escríbelo como 32.50.', valor)) from None
        if float_compare(precio, 0.0, precision_digits=2) <= 0:
            raise BrianError(self.env._('El precio del combo tiene que ser mayor que cero.'))
        return round(precio, 2)

    @api.model
    def _cb_publicar(self, publicar):
        if publicar is not None and not isinstance(publicar, bool):
            raise BrianError(self.env._('«publicar» es true (en la tienda web) o false (fuera de la web).'))
        return publicar

    @api.model
    def _cb_opcion(self, texto):
        """La variante exacta de una opción (código, código de barras o nombre que no deja dudas). Solo lo que se
        vende y no es otro combo (Odoo no deja meter un combo dentro de otro)."""
        return self._b_resolver('product.product', texto, 'producto', exactos=('default_code', 'barcode'),
                                dominio=[('sale_ok', '=', True), ('type', '!=', 'combo')])

    @api.model
    def _cb_leer_partes(self, texto):
        """``[(nombre de la parte, variantes)]`` de «Pañal: NAT-RN, NAT-S; Wipes: WW-80», en ese orden. Si algo no se
        entiende o no se encuentra, un solo ``BrianError`` con todo lo que falló, para corregirlo de una vez."""
        trozos = [t.strip(' -•\t') for t in re.split(r'[;\n]+', str(texto or '')) if t.strip(' -•\t')]
        if not trozos:
            raise BrianError(self.env._('Dime las partes del combo, así: %s.', EJEMPLO_PARTES))
        if len(trozos) > MAX_PARTES:
            raise BrianError(self.env._('Un combo lleva como mucho %(maximo)s partes (me diste %(n)s).',
                                        maximo=MAX_PARTES, n=len(trozos)))
        partes, nombres, errores = [], set(), []
        for trozo in trozos:
            nombre, dos_puntos, resto = trozo.partition(':')
            nombre = ' '.join(nombre.split())
            opciones = [o.strip() for o in re.split(r'[,/|]', resto) if o.strip()]
            if not dos_puntos or not nombre or not opciones:
                raise BrianError(self.env._(
                    'No entendí la parte «%(trozo)s». Cada parte lleva su nombre, «:» y sus opciones separadas por '
                    'comas: %(ejemplo)s.', trozo=trozo, ejemplo=EJEMPLO_PARTES))
            if len(nombre) > MAX_NOMBRE_PARTE:
                raise BrianError(self.env._('El nombre de la parte «%(nombre)s» es muy largo (hasta %(maximo)s '
                                            'letras).', nombre=nombre, maximo=MAX_NOMBRE_PARTE))
            if c.normalizar_texto(nombre) in nombres:
                raise BrianError(self.env._('La parte «%s» está dos veces: junta sus opciones en una sola.', nombre))
            nombres.add(c.normalizar_texto(nombre))
            if len(opciones) > MAX_OPCIONES:
                raise BrianError(self.env._('La parte «%(nombre)s» tiene %(n)s opciones: el máximo es %(maximo)s.',
                                            nombre=nombre, n=len(opciones), maximo=MAX_OPCIONES))
            variantes = self.env['product.product']
            for opcion in opciones:
                try:
                    variante = self._cb_opcion(opcion)
                except BrianError as error:
                    errores.append(f'«{opcion}» ({nombre}): {error}')
                    continue
                if variante in variantes:
                    errores.append(self.env._('«%(opcion)s» está dos veces en «%(nombre)s».', opcion=opcion,
                                              nombre=nombre))
                    continue
                variantes |= variante
            partes.append((nombre, variantes))
        if errores:
            raise BrianError(self.env._('No pude armar las partes (no cambié nada): %s', ' | '.join(errores)))
        return partes

    @api.model
    def _cb_crear_grupos(self, partes):
        """Un grupo nuevo por parte (``product.combo``), con el orden en que se escribieron."""
        return self.env['product.combo'].create([{
            'name': nombre,
            'sequence': posicion * 10,
            'combo_item_ids': [Command.create({'product_id': variante.id}) for variante in variantes],
        } for posicion, (nombre, variantes) in enumerate(partes, start=1)])

    @api.model
    def _cb_foto(self, url):
        """La foto bajada con la descarga segura (como ``poner_foto_producto``), en base64."""
        datos = self._m_bajar(url, A.MAX_BYTES, self.env._('la foto'))
        if not A.tipo_de_imagen(datos):
            raise BrianError(self.env._('Ese enlace no es una foto JPEG, PNG o WebP (miré el archivo, no el nombre). '
                                        'Si es una página, abre la foto y copia el enlace de la imagen.'))
        return base64.b64encode(datos)

    @api.model
    def _cb_pedidos_abiertos(self, plantilla):
        """Los pedidos que se romperían si el combo cambia de partes: cotizaciones y ventas de la tienda o del panel
        que todavía recalculan precios (borrador o enviada; un carrito de la web, si se tocó en los últimos 30 días) y
        ventas confirmadas con alguna parte sin facturar. Con sudo: solo se cuentan y se nombran."""
        variantes = plantilla.with_context(active_test=False).product_variant_ids
        lineas = self.env['sale.order.line'].sudo().search([
            ('product_id', 'in', variantes.ids), ('order_id.state', 'in', ('draft', 'sent', 'sale'))])
        limite = fields.Datetime.now() - timedelta(days=DIAS_DE_CARRITO)

        def abierta(linea):
            orden = linea.order_id
            if orden.state == 'sale':
                partes = orden.order_line.filtered(lambda ln: ln.linked_line_id == linea and ln.combo_item_id)
                return not partes or any(
                    float_compare(ln.qty_invoiced, ln.product_uom_qty, precision_digits=2) < 0 for ln in partes)
            return not (orden.website_id and orden.write_date and orden.write_date < limite)

        return lineas.filtered(abierta).order_id

    @api.model
    def _cb_grupo_en_uso(self, grupo):
        """¿Algo nombra este grupo o sus opciones (otro combo, una línea de venta, un pedido del punto de venta)?"""
        if self.env['product.template'].sudo().with_context(active_test=False).search_count(
                [('combo_ids', 'in', grupo.ids)], limit=1):
            return True
        campos = self.env['ir.model.fields'].sudo().search([
            ('ttype', '=', 'many2one'), ('store', '=', True),
            ('relation', 'in', ('product.combo', 'product.combo.item')), ('model', '!=', 'product.combo.item')])
        for campo in campos:
            if campo.model not in self.env:
                continue
            valores = grupo.ids if campo.relation == 'product.combo' else grupo.combo_item_ids.ids
            if valores and self.env[campo.model].sudo().with_context(active_test=False).search_count(
                    [(campo.name, 'in', valores)], limit=1):
                return True
        return False

    @api.model
    def _cb_borrar_grupos_sueltos(self, grupos):
        """Borra los grupos viejos que ya nada nombra (si no, en la pantalla saldría «Pañal» repetido). Los que una
        venta vieja u otro combo todavía nombran se quedan: no salen en la tienda porque ningún combo los lleva."""
        for grupo in grupos.exists():
            if self._cb_grupo_en_uso(grupo):
                continue
            try:
                with self.env.cr.savepoint():
                    grupo.unlink()
            except (AccessError, UserError, ValidationError):
                continue   # se queda suelto: no estorba

    @api.model
    def _cb_partes(self, plantilla):
        """Las partes con sus opciones y etiquetas (nunca el número), en el orden de la tienda."""
        partes = []
        for parte in plantilla._dcasa_partes_del_combo():
            opciones = []
            for opcion in parte['opciones']:
                variante = opcion['variante']
                fila = {'producto': variante.display_name, 'codigo': variante.default_code or '',
                        'disponibilidad': TEXTOS_DISPONIBILIDAD[opcion['disponibilidad']]}
                if opcion['talla']:
                    fila['talla'] = opcion['talla']
                if opcion['extra']:
                    fila['extra'] = c.moneda(opcion['extra'])
                if not (variante.active and variante.product_tmpl_id.active):
                    fila['ojo'] = self.env._('archivado: no sale para escoger')
                elif not variante.sale_ok:
                    fila['ojo'] = self.env._('no se vende: no sale para escoger')
                opciones.append(fila)
            partes.append({'parte': parte['nombre'], 'disponibilidad': TEXTOS_DISPONIBILIDAD[parte['disponibilidad']],
                           'opciones': opciones})
        return partes

    @api.model
    def _cb_precio_sueltas(self, plantilla):
        """Lo que costarían sus partes sueltas, con la opción más barata de cada una (que se pueda escoger). ``None``
        si a alguna parte no le queda ninguna opción."""
        total = 0.0
        for grupo in plantilla.sudo().combo_ids:
            precios = [item.product_id.lst_price + item.extra_price for item in grupo.combo_item_ids
                       if item.product_id.active and item.product_id.product_tmpl_id.active and item.product_id.sale_ok]
            if not precios:
                return None
            total += min(precios)
        return total

    @api.model
    def _cb_ficha(self, plantilla):
        disponibilidad = TEXTOS_DISPONIBILIDAD[plantilla._dcasa_disponibilidad()]
        ficha = {
            'combo': plantilla.display_name,
            'codigo': plantilla.default_code or '',
            **self._b_precios(plantilla),
            'publicado_en_web': bool(plantilla.is_published),
            'activo': bool(plantilla.active),
            'se_vende': bool(plantilla.sale_ok),
            'tiene_foto': bool(plantilla.image_1920),
            'disponibilidad': disponibilidad if plantilla.active else self.env._('Archivado'),
            'partes': self._cb_partes(plantilla),
        }
        sueltas = self._cb_precio_sueltas(plantilla)
        if sueltas is not None:
            ficha['partes_sueltas_desde'] = c.moneda(sueltas)
            ahorro = round(sueltas - plantilla.list_price, 2)
            if ahorro > 0:
                ficha['ahorro_desde'] = c.moneda(ahorro)
            else:
                ficha['ojo_precio'] = self.env._('El combo cuesta lo mismo o más que sus partes sueltas más baratas.')
        return ficha

    @api.model
    def _cb_avisos(self, plantilla):
        avisos = []
        if plantilla.is_published and not plantilla.image_1920:
            avisos.append(self.env._('No tiene foto: en la tienda se verá sin imagen (ponla con url_foto).'))
        if plantilla.is_published and plantilla._dcasa_disponibilidad() == 'agotado':
            avisos.append(self.env._('Está publicado pero agotado: a alguna parte no le queda ninguna opción.'))
        if not plantilla.is_published and plantilla.active:
            avisos.append(self.env._('No está publicado: la clienta no lo ve en la tienda hasta publicarlo '
                                     '(publicar=true).'))
        return {'avisos': avisos} if avisos else {}

    @api.model
    def _cb_revisar_crear(self, nombre, precio, partes, publicar=False):
        """``(nombre, precio, publicar, partes leídas)`` o ``BrianError``: todo lo de ``crear_combo`` que se revisa sin
        bajar nada. Lo usa también ``_verificar_crear_combo``, antes de dejarla por confirmar."""
        nombre = ' '.join(str(nombre or '').split())
        if not nombre:
            raise BrianError(self.env._('Dime el nombre del combo.'))
        if len(nombre) > MAX_NOMBRE:
            raise BrianError(self.env._('El nombre es muy largo (hasta %s letras).', MAX_NOMBRE))
        if self.env['product.template'].search_count([('name', '=ilike', nombre)], limit=1):
            raise BrianError(self.env._('Ya hay un producto llamado «%s»: míralo con ver_combos o usa otro nombre.',
                                        nombre))
        precio = self._cb_precio(precio)
        publicar = bool(self._cb_publicar(publicar))
        return nombre, precio, publicar, self._cb_leer_partes(partes)

    @api.model
    def _cb_revisar_editar(self, combo, precio=None, partes=None, publicar=None, url_foto=None):
        """``(combo, precio nuevo o None, partes leídas o None, publicar)`` o ``BrianError``: lo de ``editar_combo``
        que se revisa sin bajar nada (también desde ``_verificar_editar_combo``)."""
        plantilla = self._cb_combo(combo)
        if not plantilla.active:
            raise BrianError(self.env._(
                '«%s» está archivado: se desarchiva en Inventario › Productos › Filtros › Archivados (o haz uno nuevo '
                'con crear_combo). No cambié nada.', plantilla.display_name))
        publicar = self._cb_publicar(publicar)
        partes = str(partes).strip() if partes is not None else ''
        if precio is None and not partes and publicar is None and not url_foto:
            raise BrianError(self.env._('Dime qué cambio del combo: precio, partes, publicar o url_foto.'))
        nuevo = self._cb_precio(precio) if precio is not None else None
        leidas = self._cb_leer_partes(partes) if partes else None
        if leidas:
            abiertos = self._cb_pedidos_abiertos(plantilla)
            if abiertos:
                nombres = ', '.join(abiertos[:MAX_PEDIDOS_EN_EL_AVISO].mapped('name'))
                mas = self.env._(' y %s más', len(abiertos) - MAX_PEDIDOS_EN_EL_AVISO) \
                    if len(abiertos) > MAX_PEDIDOS_EN_EL_AVISO else ''
                raise BrianError(self.env._(
                    '«%(combo)s» está en pedidos abiertos (%(pedidos)s%(mas)s): cambiarle las partes les dejaría el '
                    'precio mal repartido. Haz un combo nuevo con las partes nuevas (crear_combo) y archiva este '
                    '(archivar_producto), o termina o cancela esos pedidos primero. No cambié nada.',
                    combo=plantilla.display_name, pedidos=nombres, mas=mas))
        if publicar and not plantilla.is_published and not plantilla.sale_ok:
            raise BrianError(self.env._('«%s» no está marcado como vendible: no se publica.', plantilla.display_name))
        return plantilla, nuevo, leidas, publicar

    # ------------------------------------------------------------------ las herramientas

    @herramienta(
        nombre='ver_combos',
        descripcion='Los combos de la tienda (productos de tipo Combo): código, precio, si están publicados y activos, '
                    'si tienen foto y sus partes con cada talla y si hay (Disponible, Quedan pocas, Agotado).',
        parametros={
            'combo': {'type': 'string', 'description': 'Solo este combo (nombre o código). Sin él, todos.'},
            'todos': {'type': 'boolean', 'description': 'true: también los archivados. Por defecto, los activos.'},
        },
        nivel='lectura', categoria='catalogo', grupos=QUIEN_CAMBIA_PRECIOS,
        ejemplos=['¿qué combos hay?', '¿hay Combo Cierre en talla S? → combo=Combo Cierre'],
    )
    def _h_ver_combos(self, combo=None, todos=False):
        if combo:
            combos = self._cb_combo(combo)
        else:
            combos = self.env['product.template'].with_context(active_test=not todos).search(
                [('type', '=', 'combo')], order='name, id')
        respuesta = {
            'encontrados': len(combos),
            'combos': [self._cb_ficha(plantilla) for plantilla in combos[:c.MAX_FILAS]],
            'como_leerlo': self.env._(
                'Precio del combo completo; Odoo lo reparte entre las partes al venderlo. Cada parte es lo que la '
                'clienta escoge (por ejemplo la talla); el combo está disponible si a cada parte le queda alguna '
                'opción. «partes_sueltas_desde» suma la opción más barata de cada parte.'),
            'donde_se_cambia': DONDE,
        }
        if len(combos) > c.MAX_FILAS:
            respuesta['nota'] = self.env._('Muestro los primeros %s: pide uno con «combo».', c.MAX_FILAS)
        return respuesta

    @herramienta(
        nombre='crear_combo',
        descripcion='Crea un combo (producto de tipo Combo): nombre, precio del combo completo y sus partes con sus '
                    'opciones (tallas). Nace sin publicar salvo publicar=true; la foto, por enlace https.',
        parametros={
            'nombre': {'type': 'string', 'description': 'Nombre del combo, p. ej. «Combo Cierre».'},
            'precio': PARAM_PRECIO,
            'partes': PARAM_PARTES,
            'publicar': {'type': 'boolean',
                         'description': 'true lo publica en la tienda web al crearlo. Por defecto false.'},
            'url_foto': PARAM_URL_FOTO,
        },
        requeridos=['nombre', 'precio', 'partes'],
        nivel='sensible', categoria='catalogo', grupos=QUIEN_CAMBIA_PRECIOS,
        ejemplos=['Combo Cierre: pañal RN, S o M + wipes a 32.50 → nombre=Combo Cierre, precio=32.50, '
                  'partes=Pañal: NAT-RN, NAT-S, NAT-M; Wipes: WW-80'],
    )
    def _h_crear_combo(self, nombre, precio, partes, publicar=False, url_foto=None):
        nombre, precio, publicar, leidas = self._cb_revisar_crear(nombre, precio, partes, publicar)
        foto = self._cb_foto(url_foto) if url_foto else None
        grupos = self._cb_crear_grupos(leidas)
        impuesto = self.env['account.tax'] if sin_itbms(self.env) else self._b_itbms_venta()
        valores = {
            'name': nombre, 'type': 'combo', 'sale_ok': True, 'purchase_ok': False, 'list_price': precio,
            'combo_ids': [Command.set(grupos.ids)], 'taxes_id': [Command.set(impuesto.ids)],
            'is_published': publicar,
        }
        if foto:
            valores['image_1920'] = foto
        plantilla = self.env['product.template'].create(valores)
        estado = self.env._('publicado en la web') if publicar else self.env._('sin publicar en la web')
        return {
            'mensaje': self.env._('Combo «%(combo)s» creado (%(estado)s).', combo=plantilla.display_name,
                                  estado=estado),
            'itbms': self._b_como_va_el_itbms(plantilla),
            **self._cb_ficha(plantilla),
            **self._cb_avisos(plantilla),
            'abrir': {'modelo': 'product.template', 'res_id': plantilla.id, 'titulo': plantilla.display_name},
        }

    @herramienta(
        nombre='editar_combo',
        descripcion='Cambia un combo (producto de tipo Combo): su precio, sus partes y opciones, si sale en la web '
                    '(publicar) o su foto (enlace https). Para archivarlo: archivar_producto.',
        parametros={
            'combo': PARAM_COMBO,
            'precio': PARAM_PRECIO,
            'partes': {**PARAM_PARTES,
                       'description': 'Todas las partes nuevas (reemplazan las de antes), como en crear_combo: '
                                      '«Pañal: NAT-RN, NAT-S; Wipes: WW-80».'},
            'publicar': {'type': 'boolean', 'description': 'true lo publica en la tienda web; false lo quita.'},
            'url_foto': PARAM_URL_FOTO,
        },
        requeridos=['combo'],
        nivel='sensible', categoria='catalogo', grupos=QUIEN_CAMBIA_PRECIOS,
        ejemplos=['el Combo Cierre ahora a 30 → combo=Combo Cierre, precio=30',
                  'publica el Combo Cierre → publicar=true',
                  'agrega la talla L al pañal del Combo Cierre → partes=Pañal: NAT-RN, NAT-S, NAT-M, NAT-L; '
                  'Wipes: WW-80'],
    )
    def _h_editar_combo(self, combo, precio=None, partes=None, publicar=None, url_foto=None):
        plantilla, nuevo, leidas, publicar = self._cb_revisar_editar(combo, precio, partes, publicar, url_foto)
        valores, hecho = {}, []
        if nuevo is not None:
            hecho.append(self.env._('precio %(antes)s → %(nuevo)s', antes=c.moneda(plantilla.list_price),
                                    nuevo=c.moneda(nuevo)))
            valores['list_price'] = nuevo
        if publicar is not None and publicar != plantilla.is_published:
            valores['is_published'] = publicar
            hecho.append(self.env._('publicado en la web') if publicar else self.env._('quitado de la web'))
        elif publicar is not None:
            hecho.append(self.env._('ya estaba publicado') if publicar else self.env._('ya estaba fuera de la web'))
        if url_foto:
            valores['image_1920'] = self._cb_foto(url_foto)
            hecho.append(self.env._('foto nueva'))
        viejos = self.env['product.combo']
        if leidas:
            viejos = plantilla.combo_ids
            valores['combo_ids'] = [Command.set(self._cb_crear_grupos(leidas).ids)]
            hecho.append(self.env._('partes nuevas'))
        if valores:
            plantilla.write(valores)
        if viejos:
            self._cb_borrar_grupos_sueltos(viejos)
        return {
            'mensaje': self.env._('Combo «%(combo)s»: %(hecho)s.', combo=plantilla.display_name,
                                  hecho=', '.join(hecho)),
            **self._cb_ficha(plantilla),
            **self._cb_avisos(plantilla),
        }


class BrianPoliticaCombosTienda(models.AbstractModel):
    """Crear y editar un combo piden confirmación (dueño, 2026-12-17): se revisan antes de quedar por confirmar y la
    tarjeta de Telegram o del panel dice qué va a pasar, con el precio y las partes."""
    _inherit = 'brian.politica'

    @api.model
    def _verificar_crear_combo(self, argumentos):
        self.env['brian.herramientas']._cb_revisar_crear(
            argumentos.get('nombre'), argumentos.get('precio'), argumentos.get('partes'),
            argumentos.get('publicar', False))

    @api.model
    def _verificar_editar_combo(self, argumentos):
        self.env['brian.herramientas']._cb_revisar_editar(
            argumentos.get('combo'), argumentos.get('precio'), argumentos.get('partes'), argumentos.get('publicar'),
            argumentos.get('url_foto'))

    @api.model
    def _cb_lineas_de_partes(self, leidas):
        return [f'• {nombre}: ' + ', '.join(variantes.mapped('display_name')) for nombre, variantes in leidas]

    @api.model
    def _resumir_crear_combo(self, argumentos):
        try:
            nombre, precio, publicar, leidas = self.env['brian.herramientas']._cb_revisar_crear(
                argumentos.get('nombre'), argumentos.get('precio'), argumentos.get('partes'),
                argumentos.get('publicar', False))
        except BrianError:
            return ''
        estado = self.env._('y publicarlo en la web') if publicar else self.env._('sin publicar en la web')
        lineas = [self.env._('Crear el combo «%(nombre)s» a %(precio)s, %(estado)s. Partes:', nombre=nombre,
                             precio=c.moneda(precio), estado=estado)]
        lineas += self._cb_lineas_de_partes(leidas)
        if argumentos.get('url_foto'):
            lineas.append(self.env._('Foto: la del enlace (se baja al confirmar).'))
        return '\n'.join(lineas)

    @api.model
    def _resumir_editar_combo(self, argumentos):
        try:
            plantilla, nuevo, leidas, publicar = self.env['brian.herramientas']._cb_revisar_editar(
                argumentos.get('combo'), argumentos.get('precio'), argumentos.get('partes'),
                argumentos.get('publicar'), argumentos.get('url_foto'))
        except BrianError:
            return ''
        lineas = [self.env._('Cambiar el combo «%s»:', plantilla.display_name)]
        if nuevo is not None:
            lineas.append(self.env._('• Precio: %(antes)s → %(nuevo)s', antes=c.moneda(plantilla.list_price),
                                     nuevo=c.moneda(nuevo)))
        if publicar is not None and publicar != plantilla.is_published:
            lineas.append(self.env._('• Publicarlo en la web') if publicar else self.env._('• Quitarlo de la web'))
        if leidas:
            lineas.append(self.env._('• Partes nuevas (reemplazan las de ahora):'))
            lineas += ['  ' + linea for linea in self._cb_lineas_de_partes(leidas)]
        if argumentos.get('url_foto'):
            lineas.append(self.env._('• Foto nueva: la del enlace (se baja al confirmar).'))
        if len(lineas) == 1:
            lineas.append(self.env._('• Nada cambia: ya estaba así.'))
        return '\n'.join(lineas)
