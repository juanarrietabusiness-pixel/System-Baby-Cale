"""Herramientas de kits armables (pedido del dueño de Baby Caleb, 2026-12-14; reglas en dcasa_catalogo/models/kit.py).

Un kit junta productos que ya existen a un precio especial (sin ITBMS) que pone Gerencia, con vigencia opcional. No es
un producto: la cotización lo arma sola cuando van todas sus piezas, y cada pieza va a su parte del precio del kit.

* ``ver_kits`` (lectura): los kits, sus piezas, su precio, hasta cuándo y si hay de todo.
* ``crear_kit`` / ``cambiar_kit`` (solo quien cambia precios, como ``poner_precio_por_par``).
* ``armar_kit``: pone las piezas de un kit en una cotización (el precio del kit sale solo).

Las piezas se escriben en una sola línea: «NAT-RN / NAT-S / NAT-M + DANY-AW600»; «/» separa las opciones de una pieza
(las tallas que sirven) y «+» separa las piezas; «2 x CODIGO» pide 2 de esa pieza por kit.
"""
import re
from datetime import date

from odoo import Command, api, models
from odoo.exceptions import UserError, ValidationError

from . import herramientas_comun as c
from .herramientas_ventas import GERENCIA, PARAM_VENTA, VENDEDOR
from .registro import BrianError, herramienta

PARAM_KIT = {'type': 'string', 'description': 'El kit: su nombre, p. ej. «Kit Primera Navidad».'}
PARAM_PIEZAS = {'type': 'string',
                'description': 'Las piezas con sus códigos: «+» entre piezas, «/» entre opciones (tallas) de una '
                               'pieza; «2 x COD» = 2 por kit. P. ej. «NAT-RN / NAT-S / NAT-M + DANY-AW600».'}
PARAM_FECHA = 'AAAA-MM-DD, día de Panamá, inclusive.'


def _fecha(texto, campo):
    texto = str(texto or '').strip()
    if not texto or texto.lower() in ('sin fin', 'sin fecha', 'ninguna', 'no'):
        return False
    try:
        return date.fromisoformat(texto)
    except ValueError as error:
        raise BrianError(f'«{texto}» no es una fecha para «{campo}»: escríbela como AAAA-MM-DD.') from error


def _precio(valor):
    try:
        return float(str(valor).replace('$', '').replace(',', '').strip())
    except ValueError as error:
        raise BrianError(f'«{valor}» no es un precio. Escríbelo como 65.00.') from error


class BrianHerramientasKits(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_kit(self, texto):
        return self._b_resolver('dcasa.kit', texto, 'kit', exactos=('name',),
                                dominio=['|', ('active', '=', True), ('active', '=', False)])

    @api.model
    def _b_piezas_kit(self, texto):
        """``[Command.create(...)]`` de las piezas escritas en una línea (ver el docstring del módulo)."""
        piezas, errores = [], []
        for crudo in re.split(r'[+;]', str(texto or '')):
            trozo = crudo.strip()
            if not trozo:
                continue
            cantidad = 1
            conteo = re.match(r'^(\d+)\s*[x×]\s+(.+)$', trozo, re.IGNORECASE)
            if conteo:
                cantidad, trozo = int(conteo.group(1)), conteo.group(2)
            variantes = self.env['product.product']
            for escrita in re.split(r'[/|]', trozo):
                opcion = escrita.strip()
                if not opcion:
                    continue
                try:
                    variantes |= self._b_resolver('product.product', opcion, 'producto',
                                                  exactos=('default_code', 'barcode'), dominio=[('sale_ok', '=', True)])
                except BrianError as error:
                    errores.append(f'«{opcion}»: {error}')
            if variantes:
                piezas.append(Command.create({'product_ids': [Command.set(variantes.ids)], 'cantidad': cantidad}))
        if errores:
            raise BrianError('No pude resolver estas piezas (no hice nada): ' + ' | '.join(errores))
        if len(piezas) < 2:
            raise BrianError('Un kit lleva al menos 2 piezas, separadas con «+».')
        return piezas

    @api.model
    def _b_fila_kit(self, kit):
        piezas = []
        todo = True
        for pieza in kit.pieza_ids:
            opciones = []
            for variante in pieza.product_ids:
                fila = {'producto': variante.display_name, 'codigo': variante.default_code or '',
                        'precio_normal': c.moneda(variante.lst_price)}
                if variante.is_storable:
                    fila['disponibles'] = c.cantidad(variante.free_qty)
                opciones.append(fila)
            hay = sum(v.free_qty for v in pieza.product_ids if v.is_storable) >= pieza.cantidad \
                or not all(v.is_storable for v in pieza.product_ids)
            todo = todo and hay
            piezas.append({'pieza': pieza._texto(), 'cantidad': pieza.cantidad, 'opciones': opciones})
        return {'kit': kit.name, 'estado': dict(kit._fields['estado']._description_selection(self.env))[kit.estado],
                'precio_kit': c.moneda(kit.precio_kit), 'precio_normal_desde': c.moneda(kit.precio_normal),
                'ahorro_desde': c.moneda(kit.ahorro), 'desde': str(kit.vigente_desde or ''),
                'hasta': str(kit.vigente_hasta or ''), 'vigencia': kit._texto_vigencia(),
                'hay_de_todo': todo, 'piezas': piezas}

    @api.model
    def _b_guardar_kit(self, kit, valores):
        try:
            if kit:
                kit.write(valores)
            else:
                kit = self.env['dcasa.kit'].create(valores)
        except (ValidationError, UserError) as error:
            raise BrianError(str(error.args[0] if error.args else error)) from error
        return kit

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------

    @herramienta(
        nombre='ver_kits',
        descripcion='Los kits armables (productos juntos a un precio especial): piezas y opciones, precio del kit, '
                    'precio normal, ahorro, hasta cuándo valen y si hay de todo. Precios sin ITBMS.',
        parametros={'todos': {'type': 'boolean',
                              'description': 'También los vencidos, por empezar y archivados. Por defecto, los '
                                             'vigentes.'}},
        nivel='lectura', categoria='catalogo', grupos=VENDEDOR,
        ejemplos=['¿qué kits hay?', '¿hasta cuándo vale el Kit Primera Navidad?'],
    )
    def _h_ver_kits(self, todos=False):
        Kit = self.env['dcasa.kit']
        kits = Kit.with_context(active_test=False).search([]) if todos else Kit._vigentes().with_env(self.env)
        return {'encontrados': len(kits), 'kits': [self._b_fila_kit(kit) for kit in kits[:c.MAX_FILAS]],
                'nota': 'En una cotización el kit se arma solo cuando van todas sus piezas (armar_kit las pone): cada '
                        'pieza va a su parte del precio del kit y el papel dice «Descuento Kit …».'}

    # ------------------------------------------------------------------
    # Construcción (Gerencia)
    # ------------------------------------------------------------------

    @herramienta(
        nombre='crear_kit',
        descripcion='Crea un kit armable: varios productos juntos a un precio especial (sin ITBMS, menor que las '
                    'piezas sueltas), con fecha de fin opcional. No crea un producto: la cotización lo arma sola.',
        parametros={'nombre': {'type': 'string', 'description': 'Nombre del kit, p. ej. «Kit Primera Navidad».'},
                    'precio': {'type': 'number', 'description': 'Precio de un kit completo, sin ITBMS, p. ej. 65.'},
                    'piezas': PARAM_PIEZAS,
                    'hasta': {'type': 'string', 'description': f'Último día del kit (opcional): {PARAM_FECHA}'},
                    'desde': {'type': 'string',
                              'description': f'Primer día (opcional, por defecto hoy): {PARAM_FECHA}'}},
        requeridos=['nombre', 'precio', 'piezas'],
        nivel='construccion', categoria='catalogo', grupos=GERENCIA,
        ejemplos=['Kit Primera Navidad: Nateen RN, S o M + DANY-AW600 a $65 hasta el 24 de diciembre → '
                  'nombre=Kit Primera Navidad, precio=65, piezas=NAT-RN / NAT-S / NAT-M + DANY-AW600, '
                  'hasta=2026-12-24'],
    )
    def _h_crear_kit(self, nombre, precio, piezas, hasta=None, desde=None):
        nombre = ' '.join(str(nombre or '').split())
        if not nombre:
            raise BrianError('Dime el nombre del kit.')
        if self.env['dcasa.kit'].with_context(active_test=False).search_count([('name', '=ilike', nombre)]):
            raise BrianError(f'Ya hay un kit «{nombre}»: cámbialo con cambiar_kit.')
        kit = self._b_guardar_kit(None, {
            'name': nombre, 'precio_kit': _precio(precio), 'pieza_ids': self._b_piezas_kit(piezas),
            'vigente_hasta': _fecha(hasta, 'hasta'), 'vigente_desde': _fecha(desde, 'desde')})
        return {'mensaje': f'Kit «{kit.name}» creado.', **self._b_fila_kit(kit),
                'abrir': {'modelo': 'dcasa.kit', 'res_id': kit.id, 'titulo': kit.name}}

    @herramienta(
        nombre='cambiar_kit',
        descripcion='Cambia un kit: su precio (sin ITBMS), su fecha de fin («sin fin» la quita), sus piezas o lo '
                    'apaga/enciende (activo). Las cotizaciones abiertas se ponen al día cuando cambian sus líneas.',
        parametros={'kit': PARAM_KIT,
                    'precio': {'type': 'number', 'description': 'Precio nuevo del kit, sin ITBMS.'},
                    'hasta': {'type': 'string', 'description': f'Último día nuevo: {PARAM_FECHA} «sin fin» la quita.'},
                    'activo': {'type': 'boolean',
                               'description': 'false lo apaga (archiva); true lo vuelve a encender.'},
                    'piezas': PARAM_PIEZAS},
        requeridos=['kit'],
        nivel='construccion', categoria='catalogo', grupos=GERENCIA,
        ejemplos=['el Kit Mamá ahora a $58 → kit=Kit Mamá, precio=58', 'apaga el Kit Primera Navidad → activo=false'],
    )
    def _h_cambiar_kit(self, kit, precio=None, hasta=None, activo=None, piezas=None):
        registro = self._b_kit(kit)
        valores = {}
        if precio is not None:
            valores['precio_kit'] = _precio(precio)
        if hasta is not None:
            valores['vigente_hasta'] = _fecha(hasta, 'hasta')
        if activo is not None:
            valores['active'] = bool(activo)
        if piezas:
            valores['pieza_ids'] = [(5, 0, 0)] + self._b_piezas_kit(piezas)
        if not valores:
            raise BrianError('Dime qué cambio: precio, hasta, activo o piezas.')
        antes = c.moneda(registro.precio_kit)
        registro = self._b_guardar_kit(registro, valores)
        mensaje = f'Kit «{registro.name}» cambiado.'
        if 'precio_kit' in valores:
            mensaje += f' Precio: {antes} → {c.moneda(registro.precio_kit)}.'
        return {'mensaje': mensaje, **self._b_fila_kit(registro)}

    @herramienta(
        nombre='armar_kit',
        descripcion='Pone las piezas de un kit en una cotización (el precio del kit sale solo). Si una pieza tiene '
                    'opciones (tallas), di cuál en «opciones». Sin «venta», crea una cotización para «cliente».',
        parametros={'kit': PARAM_KIT, 'venta': PARAM_VENTA,
                    'cliente': {'type': 'string', 'description': 'Para una cotización nueva: nombre, celular o RUC.'},
                    'opciones': {'type': 'string',
                                 'description': 'La opción de cada pieza que tiene varias, p. ej. «S» o «NAT-S».'},
                    'cantidad': {'type': 'integer', 'description': 'Cuántos kits (1 a 20). Por defecto 1.'}},
        requeridos=['kit'],
        nivel='construccion', categoria='ventas', grupos=VENDEDOR,
        ejemplos=['agrega a S00012 el Kit Primera Navidad talla S → kit=Kit Primera Navidad, venta=S00012, '
                  'opciones=S'],
    )
    def _h_armar_kit(self, kit, venta=None, cliente=None, opciones=None, cantidad=1):
        registro = self._b_kit(kit)
        if registro.estado != 'vigente':
            raise BrianError(f'El kit «{registro.name}» no está vigente ({registro.estado}): no se arma.')
        cantidad = cantidad or 1
        if not isinstance(cantidad, int) or not 1 <= cantidad <= 20:
            raise BrianError('La cantidad de kits va de 1 a 20.')
        palabras = [p.strip().lower() for p in re.split(r'[,/+;]| y ', str(opciones or '')) if p.strip()]
        elegidas = []
        for pieza in registro.pieza_ids:
            variantes = pieza.product_ids
            if len(variantes) > 1:
                def coincide(variante):
                    nombre = (variante.product_template_attribute_value_ids._get_combination_name() or '').lower()
                    return any(p in ((variante.default_code or '').lower(), nombre) for p in palabras)
                variantes = variantes.filtered(coincide)
            if len(variantes) != 1:
                lista = ', '.join(f'{v.display_name} ({v.default_code or "sin código"})' for v in pieza.product_ids)
                raise BrianError(f'«{pieza._texto()}» tiene varias opciones: dime cuál en «opciones» ({lista}).')
            elegidas.append((variantes, pieza.cantidad * cantidad))
        if venta:
            orden = self._b_cotizacion_editable(venta)
        elif cliente:
            orden = self.env['sale.order'].create({'partner_id': self._b_contacto(cliente).id})
        else:
            raise BrianError('Dime la cotización («venta», p. ej. S00012) o el «cliente» para una nueva.')
        orden.write({'order_line': [(0, 0, {'product_id': v.id, 'product_uom_qty': n}) for v, n in elegidas]})
        respuesta = {'mensaje': f'Piezas del kit «{registro.name}» agregadas a {orden.name}.',
                     **self._b_resumen_orden(orden),
                     'abrir': {'modelo': 'sale.order', 'res_id': orden.id, 'titulo': orden.name}}
        ahorro = orden._dcasa_ahorro_kits()
        if ahorro:
            respuesta['el_cliente_ahorra_sin_itbms'] = c.moneda(ahorro)
        return respuesta
