"""Herramientas del catálogo: productos, precios, medidas, web y existencias."""
from odoo import api, models
from odoo.addons.dcasa_base import itbms_de_venta
from odoo.addons.dcasa_catalogo.models.product import orden_de_variante

from . import herramientas_comun as c
from .registro import BrianError, herramienta

INTERNO = ('base.group_user',)
GERENTE_VENTAS = ('sales_team.group_sale_manager',)
GERENTE_INVENTARIO = ('stock.group_stock_manager',)
GERENCIA_O_ADMIN = (('dcasa_base.group_gerencia', 'base.group_system'),)
MAX_MOTIVO = 300
# Productos que el sistema usa por su identificador (el flete del envío, el premio del canje de Socios): no se archivan.
PRODUCTOS_DEL_SISTEMA = ('dcasa_invoice.product_flete', 'dcasa_socios.product_premio_canje')
PARAM_PRODUCTO = {'type': 'string', 'description': 'Nombre o código del producto, p. ej. «NAT-M» o «pañal talla M».'}
PARAM_CATEGORIA = {'type': 'string', 'description': 'Categoría, p. ej. «Pañales» o «Toallitas».'}
CAMPOS_EDITABLES = {'precio': 'list_price', 'nombre': 'name', 'descripcion': 'description_sale',
                    'medidas': 'dcasa_medidas', 'codigo': 'default_code'}


class BrianHerramientasCatalogo(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    @api.model
    def _b_categoria(self, texto):
        return self._b_resolver('product.category', texto, 'categoría',
                                buscar=[('complete_name', 'ilike', texto)])

    @api.model
    def _b_itbms_venta(self):
        """El mismo ITBMS que usa el catálogo de D'CASA: el 7 % que se suma al precio."""
        return itbms_de_venta(self.env, self.env.company)

    @api.model
    def _b_precios(self, plantilla, precio=None):
        """Precio con y sin ITBMS según los impuestos del producto (en D'CASA el precio es sin ITBMS)."""
        precio = plantilla.list_price if precio is None else precio
        impuestos = plantilla.taxes_id.filtered(lambda t: t.company_id in self.env.companies or not t.company_id)
        if not impuestos:
            return {'precio': c.moneda(precio)}
        calculo = impuestos.compute_all(precio, currency=self.env.company.currency_id, quantity=1.0,
                                        product=plantilla.product_variant_id)
        return {'precio_con_itbms': c.moneda(calculo['total_included']),
                'precio_sin_itbms': c.moneda(calculo['total_excluded'])}

    @api.model
    def _b_fila_producto(self, plantilla):
        fila = {'producto': plantilla.display_name, 'codigo': plantilla.default_code or '',
                'categoria': plantilla.categ_id.name or '', 'precio': c.moneda(plantilla.list_price)}
        if plantilla.is_storable:
            fila['existencias'] = c.cantidad(plantilla.qty_available)
        variantes = plantilla.product_variant_ids
        if len(variantes) > 1 and len(set(variantes.mapped(lambda v: round(v.lst_price, 2)))) > 1:
            # Lo mismo que ve Caleb (2026-12-15): con tallas de distinto precio, «precio» es el de la plantilla y no el
            # de todas; el de cada una va aquí (y su presentación y existencias, en ver_producto).
            fila['precio_varia_por_variante'] = True
            fila['precios_por_variante'] = [
                {'variante': v.product_template_attribute_value_ids._get_combination_name() or v.display_name,
                 'precio': c.moneda(v.lst_price)}
                for v in variantes.sorted(orden_de_variante)[:c.MAX_FILAS]]
        return fila

    @api.model
    def _b_promocion(self, variante):
        """La promoción por pares de una variante, ya escrita (no se calcula nada)."""
        return {'precio_por_par': c.moneda(variante.dcasa_precio_par),
                'texto': f'{variante._dcasa_par_texto()}. {variante._dcasa_par_nota()}'}

    @api.model
    def _b_ficha_producto(self, plantilla):
        ficha = {
            'producto': plantilla.display_name,
            'codigo': plantilla.default_code or '',
            'categoria': plantilla.categ_id.complete_name or '',
            **self._b_precios(plantilla),
            'medidas': plantilla.dcasa_medidas or '',
            'publicado_en_web': bool(plantilla.is_published),
            'tiene_foto': bool(plantilla.image_1920),
        }
        if plantilla.dcasa_combo:
            ficha['combo'] = plantilla.dcasa_combo
        if plantilla.product_variant_count == 1 and plantilla.product_variant_id.dcasa_precio_par > 0:
            # La promoción «2 por…» (dcasa_catalogo, precio_par.py); con tallas, va en cada variante.
            ficha['promocion'] = self._b_promocion(plantilla.product_variant_id)
        if plantilla.description_sale:
            ficha['descripcion'] = plantilla.description_sale[:500]
        if plantilla.product_variant_count > 1:
            ficha['variantes'] = [{
                'variante': v.display_name, 'codigo': v.default_code or '',
                'precio': c.moneda(v.lst_price),
                'existencias': c.cantidad(v.qty_available) if plantilla.is_storable else None,
                # Lo que trae su caja, como lo ve Caleb en la misma talla (2026-12-15).
                **({'presentacion': v.dcasa_presentacion.strip()} if (v.dcasa_presentacion or '').strip() else {}),
                **({'promocion': self._b_promocion(v)} if v.dcasa_precio_par > 0 else {}),
            } for v in plantilla.product_variant_ids[:c.MAX_FILAS]]
        if plantilla.is_storable:
            ficha['existencias_total'] = c.cantidad(plantilla.qty_available)
            if self.env['stock.quant'].has_access('read'):
                grupos = self.env['stock.quant']._read_group(
                    [('product_id', 'in', plantilla.product_variant_ids.ids), ('location_id.usage', '=', 'internal')],
                    ['warehouse_id'], ['quantity:sum'])
                ficha['existencias_por_almacen'] = [
                    {'almacen': almacen.name if almacen else 'Sin almacén', 'cantidad': c.cantidad(qty)}
                    for almacen, qty in grupos]
        return ficha

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------

    @herramienta(
        nombre='buscar_productos',
        descripcion='Busca productos por nombre o código, categoría, rango de precio y disponibilidad.',
        parametros={
            'texto': {'type': 'string',
                      'description': 'Palabras del nombre o el código, p. ej. «pañal talla M». Opcional.'},
            'categoria': PARAM_CATEGORIA,
            'precio_min': {'type': 'number', 'description': 'Precio mínimo (sin ITBMS), p. ej. 100.'},
            'precio_max': {'type': 'number', 'description': 'Precio máximo (sin ITBMS), p. ej. 500.'},
            'disponibilidad': {'type': 'string', 'enum': ['todos', 'disponibles', 'agotados'],
                               'description': 'Solo con existencias o solo agotados. Por defecto «todos».'},
        },
        nivel='lectura', categoria='catalogo', grupos=INTERNO, agentes=True,
        ejemplos=['pañales de menos de $30 → categoria=Pañales, precio_max=30', '¿qué tallas están agotadas?'],
    )
    def _h_buscar_productos(self, texto=None, categoria=None, precio_min=None, precio_max=None,
                            disponibilidad='todos'):
        dominio = [('sale_ok', '=', True)]
        if texto:
            variantes = self.env['product.product'].search([('display_name', 'ilike', texto)])
            dominio.append(('id', 'in', variantes.product_tmpl_id.ids))
        if categoria:
            dominio.append(('categ_id', 'child_of', self._b_categoria(categoria).id))
        if precio_min is not None:
            dominio.append(('list_price', '>=', precio_min))
        if precio_max is not None:
            dominio.append(('list_price', '<=', precio_max))
        if disponibilidad == 'disponibles':
            dominio += ['|', ('is_storable', '=', False), ('qty_available', '>', 0)]
        elif disponibilidad == 'agotados':
            dominio += [('is_storable', '=', True), ('qty_available', '<=', 0)]
        Template = self.env['product.template']
        total = Template.search_count(dominio)
        productos = Template.search(dominio, limit=c.MAX_FILAS, order='name')
        return {'encontrados': total, 'mostrados': len(productos),
                'productos': [self._b_fila_producto(p) for p in productos]}

    @herramienta(
        nombre='ver_producto',
        descripcion='Ficha de un producto: precio con y sin ITBMS, medidas, variantes, si está en la web y '
                    'existencias por almacén.',
        parametros={'producto': PARAM_PRODUCTO}, requeridos=['producto'],
        nivel='lectura', categoria='catalogo', grupos=INTERNO, agentes=True,
        ejemplos=['¿qué trae la caja del NAT-M?', '¿cuántos pañales talla M hay?'],
    )
    def _h_ver_producto(self, producto):
        return self._b_ficha_producto(self._b_plantilla(producto))

    @herramienta(
        nombre='ver_existencias_por_variante',
        descripcion='Cuánto hay de cada talla, medida o color: lo mismo que la lista de Productos con «Por variante». '
                    'De un producto, o de los que tienen variantes (por categoría).',
        parametros={'producto': {'type': 'string', 'description': 'Nombre o código del producto, p. ej. «Nateen» o '
                                                                  '«NAT-M». Sin él, todos los que tienen variantes.'},
                    'categoria': PARAM_CATEGORIA,
                    'limite': c.PARAM_LIMITE},
        nivel='lectura', categoria='catalogo', grupos=INTERNO,
        ejemplos=['¿cuánto hay de cada talla de Nateen? → producto=Nateen', '¿qué tallas se están acabando?'],
    )
    def _h_ver_existencias_por_variante(self, producto=None, categoria=None, limite=10):
        """Las mismas cifras de la pantalla (``product.template._dcasa_existencias_por_variante``, dcasa_catalogo):
        todas las bodegas, una lectura para todos los productos. La suma de las variantes es la columna Stock."""
        if producto:
            plantillas = self._b_plantilla(producto)
            encontrados = 1
        else:
            dominio = [('is_storable', '=', True)]
            if categoria:
                dominio.append(('categ_id', 'child_of', self._b_categoria(categoria).id))
            # Las que tienen dos variantes activas o más, contadas de una vez (sin leer producto por producto).
            grupos = self.env['product.product']._read_group(dominio, ['product_tmpl_id'], having=[('__count', '>', 1)])
            todas = self.env['product.template'].browse([plantilla.id for (plantilla,) in grupos]).sorted('name')
            encontrados = len(todas)
            plantillas = todas[:c.limite(limite)]
        por_variante = plantillas._dcasa_existencias_por_variante()
        filas = []
        for plantilla in plantillas:
            fila = {'producto': plantilla.display_name, 'codigo': plantilla.default_code or ''}
            if not plantilla.is_storable:
                fila['nota'] = 'No controla inventario: no tiene existencias que contar.'
            elif plantilla.id not in por_variante:
                fila['existencias'] = c.cantidad(plantilla.dcasa_stock)
                fila['nota'] = 'Tiene una sola variante: lo que hay es su total.'
            else:
                variantes = por_variante[plantilla.id]
                fila['existencias_total'] = c.cantidad(sum(v['stock'] for v in variantes))
                fila['variantes'] = [{'variante': v['nombre'], 'codigo': v['codigo'],
                                      'existencias': c.cantidad(v['stock'])} for v in variantes]
                fila['sin_existencias'] = [v['nombre'] for v in variantes if v['stock'] <= 0]
            filas.append(fila)
        return {'encontrados': encontrados, 'mostrados': len(filas), 'productos': filas,
                'como_se_cuenta': 'Unidades en todas las bodegas, como la columna Stock de Productos; la suma de las '
                                  'variantes es el total del producto.'}

    @herramienta(
        nombre='existencias_bajas',
        descripcion='Productos inventariables con pocas unidades (o agotados), para reponer.',
        parametros={'umbral': {'type': 'integer',
                               'description': 'Mostrar los que tienen esta cantidad o menos. Por defecto 2.'},
                    'limite': c.PARAM_LIMITE},
        nivel='lectura', categoria='catalogo', grupos=INTERNO,
        ejemplos=['¿qué hay que reponer?', 'productos con 5 o menos → umbral=5'],
    )
    def _h_existencias_bajas(self, umbral=2, limite=20):
        umbral = 2 if umbral is None else umbral
        dominio = [('is_storable', '=', True), ('sale_ok', '=', True), ('qty_available', '<=', umbral)]
        Product = self.env['product.product']
        # qty_available no se guarda: se ordena en Python (primero los agotados).
        todas = Product.search(dominio).sorted(lambda v: (v.qty_available, v.display_name))
        variantes = todas[:c.limite(limite, 20)]
        return {'umbral': umbral, 'encontrados': len(todas), 'productos': [
            {'producto': v.display_name, 'codigo': v.default_code or '', 'existencias': c.cantidad(v.qty_available)}
            for v in variantes]}

    @herramienta(
        nombre='listar_categorias',
        descripcion='Las categorías de productos con cuántos productos tiene cada una.',
        nivel='lectura', categoria='catalogo', grupos=INTERNO, agentes=True,
        ejemplos=['¿qué categorías hay?'],
    )
    def _h_listar_categorias(self):
        conteo = dict(self.env['product.template']._read_group(
            [('sale_ok', '=', True)], ['categ_id'], ['__count']))
        categorias = self.env['product.category'].search([], order='complete_name')
        return {'categorias': [{'categoria': cat.complete_name, 'productos': conteo.get(cat, 0)}
                               for cat in categorias[:50]]}

    # ------------------------------------------------------------------
    # Construcción
    # ------------------------------------------------------------------

    @herramienta(
        nombre='crear_producto',
        descripcion='Crea un producto inventariable con precio sin ITBMS (se suma el 7 %). Queda sin publicar '
                    'en la web; para publicarlo usa publicar_producto_web.',
        parametros={
            'nombre': {'type': 'string',
                       'description': 'Nombre que distingue el producto, p. ej. «Pañales talla 3 paquete grande».'},
            'precio': {'type': 'number', 'description': 'Precio de venta sin ITBMS (se suma el 7 %), p. ej. 499.99.'},
            'categoria': PARAM_CATEGORIA,
            'codigo': {'type': 'string', 'description': 'Código interno o del proveedor, p. ej. «PAN-T3». Opcional.'},
            'medidas': {'type': 'string', 'description': 'Medidas, p. ej. «Ancho × Fondo × Alto: 200 × 90 × 85 cm».'},
        },
        requeridos=['nombre', 'precio'],
        nivel='construccion', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['crea el producto «Mesa de centro roble» a $149.99 en Salas'],
    )
    def _h_crear_producto(self, nombre, precio, categoria=None, codigo=None, medidas=None):
        nombre = (nombre or '').strip()
        if not nombre:
            raise BrianError('El producto necesita un nombre.')
        if precio is None or precio < 0:
            raise BrianError('El precio tiene que ser un número mayor o igual que cero.')
        if codigo and self.env['product.product'].search_count([('default_code', '=ilike', codigo.strip())]):
            raise BrianError(f'Ya existe un producto con el código «{codigo}». Usa ese o elige otro código.')
        if self.env['product.template'].search_count([('name', '=ilike', nombre)]):
            raise BrianError(f'Ya existe un producto llamado «{nombre}». Revísalo con ver_producto o usa otro nombre.')
        valores = {'name': nombre, 'type': 'consu', 'is_storable': True, 'list_price': precio,
                   'is_published': False}
        impuesto = self._b_itbms_venta()
        if impuesto:
            valores['taxes_id'] = [(6, 0, impuesto.ids)]
        if categoria:
            valores['categ_id'] = self._b_categoria(categoria).id
        if codigo:
            valores['default_code'] = codigo.strip()
        if medidas:
            valores['dcasa_medidas'] = medidas.strip()
        plantilla = self.env['product.template'].create(valores)
        return {'mensaje': f'Producto «{plantilla.name}» creado (sin publicar en la web).',
                **self._b_ficha_producto(plantilla)}

    @herramienta(
        nombre='actualizar_producto',
        descripcion='Cambia el precio (sin ITBMS), el nombre, la descripción, las medidas o el código de un producto.',
        parametros={
            'producto': PARAM_PRODUCTO,
            'campo': {'type': 'string', 'enum': list(CAMPOS_EDITABLES), 'description': 'Qué cambiar.'},
            'valor': {'type': 'string', 'description': 'El valor nuevo, p. ej. «399.99» para el precio.'},
        },
        requeridos=['producto', 'campo', 'valor'],
        nivel='construccion', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['sube el SOF-001 a $529.99 → campo=precio, valor=529.99'],
    )
    def _h_actualizar_producto(self, producto, campo, valor):
        if campo not in CAMPOS_EDITABLES:
            raise BrianError(f'Solo puedo cambiar: {", ".join(CAMPOS_EDITABLES)}.')
        plantilla = self._b_plantilla(producto)
        valor = str(valor if valor is not None else '').strip()
        if campo == 'precio':
            try:
                nuevo = float(valor.replace('$', '').replace(',', ''))
            except ValueError as error:
                raise BrianError(f'«{valor}» no es un precio. Escríbelo como 399.99.') from error
            if nuevo < 0:
                raise BrianError('El precio no puede ser negativo.')
            anterior = c.moneda(plantilla.list_price)
            plantilla.list_price = nuevo
            return {'mensaje': f'Precio de «{plantilla.display_name}»: {anterior} → {c.moneda(nuevo)}.',
                    **self._b_precios(plantilla)}
        if campo in ('nombre', 'codigo') and not valor:
            raise BrianError(f'El {campo} no puede quedar vacío.')
        if campo == 'codigo' and plantilla.product_variant_count > 1:
            raise BrianError('Este producto tiene variantes (tamaños): cada una lleva su propio código.')
        if campo == 'codigo' and self.env['product.product'].search_count(
                [('default_code', '=ilike', valor), ('product_tmpl_id', '!=', plantilla.id)]):
            raise BrianError(f'El código «{valor}» ya es de otro producto.')
        plantilla[CAMPOS_EDITABLES[campo]] = valor or False
        return {'mensaje': f'Actualicé {campo} de «{plantilla.display_name}».', **self._b_ficha_producto(plantilla)}

    @herramienta(
        nombre='poner_precio_por_par',
        descripcion='Pone o quita (con 0) la promoción «2 por…» de un producto: lo que cuestan 2 juntas, sin ITBMS. '
                    'Cada par va a ese precio y una suelta a su precio normal (3 = un par + una normal).',
        parametros={
            'producto': {'type': 'string',
                         'description': 'El producto con su talla si tiene varias: nombre o código, p. ej. '
                                        '«DANY-AW600».'},
            'precio': {'type': 'number',
                       'description': 'Lo que cuestan 2 juntas, sin ITBMS, p. ej. 35. Menor que 2 sueltas. 0 la '
                                      'quita.'},
        },
        requeridos=['producto', 'precio'],
        nivel='construccion', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['2 cajas de DANY-AW600 por $35 → producto=DANY-AW600, precio=35'],
    )
    def _h_poner_precio_por_par(self, producto, precio):
        variante = self._b_resolver('product.product', str(producto or '').strip(), 'producto',
                                    exactos=('default_code', 'barcode'), dominio=[('sale_ok', '=', True)])
        try:
            nuevo = float(str(precio).replace('$', '').replace(',', '').strip())
        except ValueError as error:
            raise BrianError(f'«{precio}» no es un precio. Escríbelo como 35.00 (0 para quitarlo).') from error
        if nuevo < 0:
            raise BrianError('El precio por par no puede ser negativo (0 quita la promoción).')
        anterior = variante.dcasa_precio_par
        variante.dcasa_precio_par = nuevo
        antes = c.moneda(anterior) if anterior else 'sin promoción'
        despues = c.moneda(nuevo) if nuevo else 'sin promoción'
        respuesta = {'mensaje': f'Precio por par de «{variante.display_name}»: {antes} → {despues}.',
                     'producto': variante.display_name, 'codigo': variante.default_code or '',
                     'precio_normal': c.moneda(variante.lst_price)}
        if nuevo:
            respuesta['promocion'] = self._b_promocion(variante)
        return respuesta

    # ------------------------------------------------------------------
    # Sensibles
    # ------------------------------------------------------------------

    @herramienta(
        nombre='publicar_producto_web',
        descripcion='Publica o despublica un producto en la tienda web de la empresa.',
        parametros={'producto': PARAM_PRODUCTO,
                    'publicar': {'type': 'boolean',
                                 'description': 'true para publicar, false para retirarlo de la web.'}},
        requeridos=['producto', 'publicar'],
        nivel='sensible', categoria='catalogo', grupos=GERENTE_VENTAS,
        ejemplos=['publica el SOF-120 en la web → publicar=true', 'quita de la web la mesa roble → publicar=false'],
    )
    def _h_publicar_producto_web(self, producto, publicar):
        plantilla = self._b_plantilla(producto)
        if publicar and not plantilla.sale_ok:
            raise BrianError(f'«{plantilla.display_name}» no está marcado como vendible: no se publica.')
        plantilla.is_published = bool(publicar)
        estado = 'publicado en la web' if publicar else 'retirado de la web'
        aviso = {} if not publicar or plantilla.image_1920 else {
            'aviso': 'No tiene foto: en la tienda se verá sin imagen. Súbele una foto desde el producto.'}
        return {'mensaje': f'«{plantilla.display_name}» {estado}.', **aviso}

    @herramienta(
        nombre='ajustar_existencias',
        descripcion='Ajuste de inventario: deja la cantidad contada de un producto en un almacén.',
        parametros={
            'producto': {'type': 'string', 'description': 'Nombre o código de la variante exacta, '
                                                          'p. ej. «colchón ortopédico (Queen)».'},
            'cantidad': {'type': 'number', 'description': 'Cantidad contada que debe quedar, p. ej. 4.'},
            'almacen': {'type': 'string', 'description': 'Nombre del almacén. Opcional si solo hay uno.'},
            'motivo': {'type': 'string', 'description': 'Por qué se ajusta (queda en la bitácora de bodega), p. ej. '
                                                        '«conteo de fin de mes» o «llegó uno dañado». Pregúntalo.'},
        },
        requeridos=['producto', 'cantidad', 'motivo'],
        nivel='sensible', categoria='catalogo', grupos=GERENTE_INVENTARIO,
        ejemplos=['conté 4 SOF-001 en la tienda → cantidad=4, motivo=«conteo físico»'],
    )
    def _h_ajustar_existencias(self, producto, cantidad, almacen=None, motivo=None):
        if cantidad is None or cantidad < 0:
            raise BrianError('La cantidad contada no puede ser negativa.')
        motivo = (motivo or '').strip()
        if not motivo:
            raise BrianError('Dime el motivo del ajuste (p. ej. «conteo de fin de mes»): queda en la bitácora.')
        variante = self._b_producto(producto)
        if not variante.is_storable:
            raise BrianError(f'«{variante.display_name}» no lleva inventario.')
        dominio = [('company_id', 'in', self.env.companies.ids)]
        if almacen:
            bodega = self._b_resolver('stock.warehouse', almacen, 'almacén', exactos=('code',), dominio=dominio)
        else:
            bodegas = self.env['stock.warehouse'].search(dominio)
            if len(bodegas) > 1:
                raise BrianError('Hay varios almacenes: ' + '; '.join(bodegas.mapped('name')) + '. Dime en cuál.')
            bodega = bodegas
        ubicacion = bodega.lot_stock_id
        antes = variante.with_context(location=ubicacion.id).qty_available
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': variante.id, 'location_id': ubicacion.id, 'inventory_quantity': cantidad})
        # El motivo va a la bitácora de bodega (dcasa_existencias); sin él, Odoo pediría la ventana del motivo.
        quant.with_context(inventory_name=motivo, dcasa_origen='brian').action_apply_inventory()
        despues = variante.with_context(location=ubicacion.id).qty_available
        return {'mensaje': f'Existencias de «{variante.display_name}» en {bodega.name}: '
                           f'{c.cantidad(antes)} → {c.cantidad(despues)}.'}

    # ------------------------------------------------------------------
    # Archivar un producto (pedido del dueño, 2026-12-15: los «KIT …» que se crearon como productos sueltos)
    # ------------------------------------------------------------------

    @api.model
    def _b_motivo_de_archivo(self, texto):
        motivo = ' '.join(str(texto or '').split())
        if not motivo:
            raise BrianError('Dime el motivo: queda escrito en la ficha del producto.')
        return motivo[:MAX_MOTIVO]

    @api.model
    def _b_producto_para_archivar(self, producto):
        """La ficha que se archiva, revisada ANTES de la tarjeta y otra vez al confirmar. No se archiva lo que el
        sistema usa (el producto del envío u otro puesto en la empresa), lo que es pieza de un kit vigente ni lo que
        tiene existencias: archivado dejaría de verse con unidades en la bodega."""
        plantilla = self._b_plantilla(producto)
        variantes = plantilla.with_context(active_test=False).product_variant_ids
        del_sistema = self.env['product.product']
        for xmlid in PRODUCTOS_DEL_SISTEMA:
            del_sistema |= self.env.ref(xmlid, raise_if_not_found=False) or self.env['product.product']
        empresa = self.env.company.sudo()
        for nombre, campo in empresa._fields.items():   # un producto puesto en la empresa (si algún módulo lo trae)
            if campo.type == 'many2one' and campo.comodel_name == 'product.product':
                del_sistema |= empresa[nombre]
        anticipo = self.env['ir.config_parameter'].sudo().get_param('sale.default_deposit_product_id')
        if anticipo and anticipo.isdigit():
            del_sistema |= self.env['product.product'].browse(int(anticipo))
        if del_sistema & variantes:
            raise BrianError(f'«{plantilla.display_name}» lo usa el sistema (envío, canje o anticipo): no se archiva.')
        if 'delivery.carrier' in self.env and self.env['delivery.carrier'].sudo().with_context(
                active_test=False).search_count([('product_id', 'in', variantes.ids)]):
            raise BrianError(f'«{plantilla.display_name}» es el producto de un método de envío: no se archiva.')
        kits = self.env['dcasa.kit.pieza'].sudo().search([('product_ids', 'in', variantes.ids)]).kit_id
        if kits:
            raise BrianError(f'«{plantilla.display_name}» es pieza del kit {", ".join(kits.mapped("name"))}: quítalo '
                             'del kit (cambiar_kit) o archiva el kit antes.')
        hay = sum(variantes.mapped('qty_available'))
        if hay > 0:
            raise BrianError(f'«{plantilla.display_name}» tiene {c.cantidad(hay)} en existencias: archivado dejaría de '
                             'verse con unidades en la bodega. Ajusta las existencias a 0 primero o quítalo de la web '
                             '(publicar_producto_web).')
        return plantilla

    @api.model
    def _b_ventas_abiertas_con(self, plantilla):
        """Lo abierto que lo lleva (no cambia al archivar; sale en la tarjeta para verlo antes del clic)."""
        variantes = plantilla.with_context(active_test=False).product_variant_ids
        lineas = self.env['sale.order.line'].sudo().search([('product_id', 'in', variantes.ids),
                                                            ('order_id.state', 'in', ('draft', 'sent', 'sale'))])
        cotizaciones = lineas.filtered(lambda ln: ln.order_id.state in ('draft', 'sent')).order_id
        por_entregar = lineas.filtered(
            lambda ln: ln.order_id.state == 'sale' and ln.qty_delivered < ln.product_uom_qty).order_id
        ligado = []
        if cotizaciones:
            nombres = ', '.join(cotizaciones[:5].mapped('name'))
            ligado.append(f'{len(cotizaciones)} cotización(es) abierta(s): {nombres}')
        if por_entregar:
            ligado.append(f'{len(por_entregar)} venta(s) por entregar: {", ".join(por_entregar[:5].mapped("name"))}')
        return ligado

    @herramienta(
        nombre='archivar_producto',
        descripcion='Archiva un producto (se deshace en Inventario › Productos › Archivados): deja de salir al buscar, '
                    'al vender y en la web. No si tiene existencias, si es pieza de un kit o si lo usa el sistema.',
        parametros={'producto': PARAM_PRODUCTO,
                    'motivo': {'type': 'string', 'description': 'Por qué se archiva; queda escrito en la ficha.'}},
        requeridos=['producto', 'motivo'],
        nivel='sensible', categoria='catalogo', grupos=GERENCIA_O_ADMIN,
        ejemplos=['archiva el producto «KIT MAMÁ», ahora es un kit armable → motivo=«repetido: ya es un kit»',
                  'quita del sistema el producto de prueba'],
    )
    def _h_archivar_producto(self, producto, motivo):
        plantilla = self._b_producto_para_archivar(producto)
        motivo = self._b_motivo_de_archivo(motivo)
        ligado = self._b_ventas_abiertas_con(plantilla)
        nombre = plantilla.display_name
        plantilla.write({'active': False})   # con los permisos de quien confirma; Odoo archiva también sus variantes
        cuerpo = f'Archivado desde Brian. Motivo: {motivo}'
        if ligado:
            cuerpo += f' Tenía abierto: {"; ".join(ligado)}.'
        plantilla.message_post(body=cuerpo, message_type='comment', subtype_xmlid='mail.mt_note')
        return {
            'archivado': nombre, 'motivo': motivo, 'tenia_abierto': ligado or ['nada'],
            'como_deshacerlo': 'Inventario › Productos › Filtros › Archivados › abrir el producto › Acción › '
                               'Desarchivar (sus tallas o variantes se desarchivan aparte, en Variantes).',
        }


class BrianPoliticaCatalogo(models.AbstractModel):
    _inherit = 'brian.politica'

    @api.model
    def _verificar_archivar_producto(self, argumentos):
        """Lo que no se puede (existencias, kit, del sistema, sin motivo) se dice antes de la tarjeta, no después."""
        Herramientas = self.env['brian.herramientas']
        Herramientas._b_producto_para_archivar(argumentos.get('producto'))
        Herramientas._b_motivo_de_archivo(argumentos.get('motivo'))

    @api.model
    def _resumir_archivar_producto(self, argumentos):
        Herramientas = self.env['brian.herramientas']
        try:
            plantilla = Herramientas._b_producto_para_archivar(argumentos.get('producto'))
        except BrianError:
            return ''
        web = 'publicado en la web' if plantilla.sudo().is_published else 'sin publicar en la web'
        lineas = [f'Archivar el producto «{plantilla.display_name}» ({web}, sin existencias): deja de salir al buscar, '
                  'al vender y en la web (se deshace en Inventario › Productos › Archivados).']
        ligado = Herramientas._b_ventas_abiertas_con(plantilla)
        lineas += ['Lo llevan (no cambian, siguen igual):'] + [f'• {linea}' for linea in ligado] if ligado \
            else ['Ninguna cotización ni venta abierta lo lleva.']
        lineas.append(f'• Motivo: {" ".join(str(argumentos.get("motivo") or "").split()) or "—"}')
        return '\n'.join(lineas)
