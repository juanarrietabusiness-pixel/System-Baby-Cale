"""Brian y el MCP con la campaña del sitio (``website_dcasa/models/campana.py``) — plan del dueño del 2026-12-17.

Lo mismo que *Sitio web › Configuración › Campaña del sitio* y su lista «Elegir productos y precios», por el chat,
Telegram y el MCP. Gerencia y administradores, como la pantalla (su acceso y ``_exigir_precios``); todo corre con los
permisos de quien pregunta (sin ``sudo`` para escribir), así que las reglas del modelo valen igual:

* ``ver_campana`` (lectura): nombre, fechas, frase, en qué estado está, si sale en el sitio ahora y sus productos con
  su precio normal y el de campaña. El interruptor «La campaña también rebaja los combos» (``dcasa_rebaja_combos``,
  de los combos cama + colchón que se arman en la cotización) solo se lee: lo deciden Gerencia y los administradores
  en la pantalla.
* ``cambiar_campana`` (construcción): nombre, desde, hasta y frase. Las fechas son días de Panamá, inclusivos (de las
  00:00 de «desde» a las 23:59 de «hasta»); «hasta» no puede ser antes de «desde».
* ``poner_en_campana`` (construcción): mete o saca un producto y le pone o le quita el precio de campaña (sin ITBMS,
  menor que el normal). Un combo puede ir en la campaña pero sin precio de campaña: sale con su precio de siempre.
  Sacar un producto le quita también el precio de campaña.

El precio de campaña lo cobra la tarifa del sitio solo con las dos fechas puestas y dentro de ellas (el modelo crea y
borra las reglas). **El borde se entera solo:** escribir la campaña o la casilla y el precio de un producto ya marca
sus páginas en la tienda del borde (dcasa_tienda_borde, ``marcas.py``), y las reglas de la tarifa la regeneran entera.
"""
from odoo import api, models
from odoo.addons.dcasa_brian.models import herramientas_comun as c
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import float_compare

GERENCIA_O_ADMIN = (('dcasa_base.group_gerencia', 'base.group_system'),)
DONDE = 'Sitio web › Configuración › Campaña del sitio («Elegir productos y precios» para los productos)'
MAX_PRODUCTOS = 50
MAX_NOMBRE = 60
MAX_FRASE = 160
PARA_QUITAR_FECHA = ('sin fecha', 'ninguna', 'ninguno', 'quitar', 'quitarla', 'borrar', 'no')
PARA_QUITAR_FRASE = ('sin frase', 'ninguna', 'quitar', 'quitarla', 'borrar')
NO_CAMBIE = ' No cambié nada.'
PARAM_FECHA = 'Día de Panamá: dd/mm/aaaa o AAAA-MM-DD (también «hoy»). «sin fecha» la quita.'


class BrianHerramientasCampana(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------ lo común

    @api.model
    def _cp_sitio(self):
        return self.env['website'].get_current_website()

    @api.model
    def _cp_campana(self, sitio):
        """La campaña del sitio con los permisos de quien pregunta (vacía si todavía no existe)."""
        return self.env['dcasa.campana'].search([('website_id', '=', sitio.id)], limit=1)

    @api.model
    def _cp_fecha(self, texto, nombre):
        """``None`` = no cambia; ``False`` = quitarla; si no, la fecha."""
        if texto is None:
            return None
        limpio = ' '.join(str(texto).split()).lower()
        if not limpio:
            return None
        if limpio in PARA_QUITAR_FECHA:
            return False
        try:
            return c.leer_fecha(limpio, nombre, self._b_hoy())
        except BrianError:
            raise BrianError(self.env._('No entendí «%(texto)s» en «%(campo)s»: escríbela como dd/mm/aaaa (p. ej. '
                                        '28/11/2026) o «sin fecha» para quitarla.', texto=texto, campo=nombre)
                             + NO_CAMBIE) from None

    @api.model
    def _cp_fila(self, producto, sitio):
        fila = {'producto': producto.display_name, 'codigo': producto.default_code or '',
                'precio_normal': c.moneda(producto.list_price), 'publicado_en_web': bool(producto.is_published)}
        if producto.dcasa_campana_precio:
            fila['precio_de_campana'] = c.moneda(producto.dcasa_campana_precio)
            fila['descuento'] = f'{producto.dcasa_campana_descuento:.1f} %'
            fila['se_cobra_ahora'] = sitio._dcasa_campana_precio_vigente(producto) is not None
        else:
            fila['precio_de_campana'] = '—'
        if producto.type == 'combo':
            fila['es_combo'] = True
        return fila

    @api.model
    def _cp_resumen(self, sitio, campana):
        """Lo de la campaña en sí: nombre, fechas, frase, estado y si sale en el sitio ahora."""
        if campana:
            estados = dict(campana._fields['estado']._description_selection(self.env))
            estado = estados.get(campana.estado, campana.estado)
        else:
            estado = self.env._('Apagada (todavía no tiene nombre ni fechas)')
        return {
            'nombre': campana.name or '',
            'desde': c.fecha(campana.fecha_inicio),
            'hasta': c.fecha(campana.fecha_fin),
            'frase': campana.frase or '',
            'estado': estado,
            'sale_en_el_sitio_ahora': bool(sitio._dcasa_black_weekend_activo()),
        }

    @api.model
    def _cp_avisos(self, campana, productos=None):
        avisos = []
        if campana and campana.tarifas_apagadas:
            avisos.append(self.env._('Las tarifas de Odoo están apagadas: los productos salen en la campaña con su '
                                     'precio normal hasta que un administrador encienda «Tarifas» en Ajustes › '
                                     'Ventas.'))
        if campana and bool(campana.fecha_inicio) != bool(campana.fecha_fin):
            avisos.append(self.env._('Falta una de las dos fechas: sin las dos no se cobra ningún precio de campaña.'))
        elif not (campana and campana.fecha_inicio):
            avisos.append(self.env._('La campaña no tiene fechas: no sale en el sitio hasta ponerlas '
                                     '(cambiar_campana).'))
        sin_publicar = (productos or self.env['product.template']).filtered(lambda p: not p.is_published)
        if sin_publicar:
            nombres = ', '.join(sin_publicar[:5].mapped('display_name'))
            avisos.append(self.env._('%(n)s en la campaña sin publicar en la web: no salen hasta publicarlos '
                                     '(%(nombres)s).', n=c.plural(len(sin_publicar), 'producto'), nombres=nombres))
        return avisos

    @api.model
    def _cp_estado(self, mensaje=None):
        sitio = self._cp_sitio()
        campana = self._cp_campana(sitio)
        productos = self.env['product.template'].search([('dcasa_black_weekend', '=', True)],
                                                        order='dcasa_bw_orden, name, id')
        datos = {
            **self._cp_resumen(sitio, campana),
            'productos_en_la_campana': len(productos),
            'con_precio_de_campana': len(productos.filtered('dcasa_campana_precio')),
            'productos': [self._cp_fila(producto, sitio) for producto in productos[:MAX_PRODUCTOS]],
            'la_campana_tambien_rebaja_combos_armados': bool(campana.dcasa_rebaja_combos),
            'donde_se_ve': self.env._('En sus fechas: la sección de la campaña en la portada, su página '
                                      '(/promociones), la etiqueta en las tarjetas y «Promociones» en el menú.'),
            'donde_se_cambia': DONDE,
            'como_leerlo': self.env._(
                'Fechas en hora de Panamá, inclusivas (de las 00:00 de «desde» a las 23:59 de «hasta»). El precio de '
                'campaña va sin ITBMS, como el precio de venta, y solo se cobra con las dos fechas puestas y dentro '
                'de ellas. Un combo va en la campaña con su precio de siempre. «la_campana_tambien_rebaja_combos_'
                'armados» es de los combos que se arman en la cotización y solo se cambia en la pantalla.'),
        }
        if len(productos) > MAX_PRODUCTOS:
            datos['nota'] = self.env._('Muestro los primeros %s productos.', MAX_PRODUCTOS)
        avisos = self._cp_avisos(campana, productos)
        if avisos:
            datos['avisos'] = avisos
        if mensaje:
            datos['mensaje'] = mensaje
        return datos

    @api.model
    def _cp_valores(self, nombre, desde, hasta, frase):
        """Lo que cambia ``cambiar_campana``: solo lo que vino (vacío = no cambia)."""
        valores = {}
        nombre = ' '.join(str(nombre or '').split())
        if nombre:
            if len(nombre) > MAX_NOMBRE:
                raise BrianError(self.env._('El nombre va corto: hasta %s letras.', MAX_NOMBRE) + NO_CAMBIE)
            valores['name'] = nombre
        for campo, texto, etiqueta in (('fecha_inicio', desde, 'desde'), ('fecha_fin', hasta, 'hasta')):
            fecha = self._cp_fecha(texto, etiqueta)
            if fecha is not None:
                valores[campo] = fecha
        frase = ' '.join(str(frase or '').split())
        if frase and frase.lower() in PARA_QUITAR_FRASE:
            valores['frase'] = False
        elif len(frase) > MAX_FRASE:
            raise BrianError(self.env._('La frase va corta: hasta %s letras.', MAX_FRASE) + NO_CAMBIE)
        elif frase:
            valores['frase'] = frase
        return valores

    @api.model
    def _cp_precio(self, plantilla, precio_campana):
        """El precio de campaña que se guarda (``False`` = sin precio), con las reglas de la pantalla: no negativo,
        menor que el normal y nunca en un combo."""
        try:
            precio = round(float(precio_campana), 2)
        except (TypeError, ValueError):
            raise BrianError(self.env._('«%s» no es un precio: escríbelo como 15.50.', precio_campana)
                             + NO_CAMBIE) from None
        if precio < 0:
            raise BrianError(self.env._('El precio de campaña no puede ser negativo.') + NO_CAMBIE)
        if precio and plantilla.type == 'combo':
            raise BrianError(self.env._(
                '«%s» es un combo: va en la campaña sin precio de campaña, con su precio de siempre. Si quieres '
                'rebajarlo, cámbiale el precio con editar_combo.', plantilla.display_name) + NO_CAMBIE)
        if precio and float_compare(precio, plantilla.list_price, precision_digits=2) >= 0:
            raise BrianError(self.env._(
                'El precio de campaña (%(campana)s) tiene que ser menor que el normal de «%(producto)s» '
                '(%(normal)s).', campana=c.moneda(precio), producto=plantilla.display_name,
                normal=c.moneda(plantilla.list_price)) + NO_CAMBIE)
        return precio or False

    # ------------------------------------------------------------------ las herramientas

    @api.model
    @herramienta(
        nombre='ver_campana',
        descripcion='La campaña del sitio (Black Friday, Navidad…): nombre, fechas, frase, si sale ahora en el sitio y '
                    'sus productos con su precio normal y el de campaña. Solo lectura.',
        nivel='lectura', categoria='catalogo', grupos=GERENCIA_O_ADMIN,
        ejemplos=['¿cómo está la campaña de la web?', '¿qué productos están en el Black Friday?',
                  '¿hasta cuándo va la campaña?'],
    )
    def _h_ver_campana(self):
        try:
            return self._cp_estado()
        except AccessError as error:
            raise BrianError(str(error)) from None

    @api.model
    @herramienta(
        nombre='cambiar_campana',
        descripcion='Cambia la campaña del sitio: su nombre, sus fechas (días de Panamá, inclusivos) o su frase. Los '
                    'productos y sus precios de campaña: poner_en_campana.',
        parametros={
            'nombre': {'type': 'string', 'description': 'Nombre de la campaña, p. ej. «Navidad».'},
            'desde': {'type': 'string', 'description': f'Primer día. {PARAM_FECHA}'},
            'hasta': {'type': 'string', 'description': f'Último día (inclusive). {PARAM_FECHA}'},
            'frase': {'type': 'string',
                      'description': 'Frase corta debajo del título, sin cifras inventadas. «sin frase» la quita.'},
        },
        nivel='construccion', categoria='catalogo', grupos=GERENCIA_O_ADMIN,
        ejemplos=['la campaña de Navidad va del 20 al 24 de diciembre → nombre=Navidad, desde=20/12/2026, '
                  'hasta=24/12/2026', 'apaga la campaña → desde=sin fecha, hasta=sin fecha'],
    )
    def _h_cambiar_campana(self, nombre=None, desde=None, hasta=None, frase=None):
        valores = self._cp_valores(nombre, desde, hasta, frase)
        if not valores:
            raise BrianError(self.env._('Dime qué cambio de la campaña: nombre, desde, hasta o frase. Los productos y '
                                        'sus precios van con poner_en_campana.') + NO_CAMBIE)
        sitio = self._cp_sitio()
        try:
            campana = self._cp_campana(sitio)
            primero = valores.get('fecha_inicio', campana.fecha_inicio if campana else False)
            ultimo = valores.get('fecha_fin', campana.fecha_fin if campana else False)
            if primero and ultimo and primero > ultimo:
                raise BrianError(self.env._('«hasta» (%(fin)s) no puede ser antes de «desde» (%(inicio)s).',
                                            fin=c.fecha(ultimo), inicio=c.fecha(primero)) + NO_CAMBIE)
            if campana:
                campana.write(valores)
            else:
                campana = self.env['dcasa.campana'].create({'website_id': sitio.id, **valores})
        except AccessError as error:
            raise BrianError(str(error) + NO_CAMBIE) from None
        except ValidationError as error:
            raise BrianError(str(error.args[0] if error.args else error) + NO_CAMBIE) from None
        cambios = {'name': self.env._('el nombre'), 'fecha_inicio': self.env._('desde'),
                   'fecha_fin': self.env._('hasta'), 'frase': self.env._('la frase')}
        mensaje = self.env._('Cambié la campaña «%(nombre)s»: %(que)s.', nombre=campana.name,
                             que=', '.join(cambios[campo] for campo in valores))
        if campana.estado == 'terminada':
            mensaje += self.env._(' Ojo: con esas fechas ya terminó.')
        return self._cp_estado(mensaje)

    @api.model
    @herramienta(
        nombre='poner_en_campana',
        descripcion='Mete o saca un producto de la campaña del sitio y le pone o le quita su precio de campaña (sin '
                    'ITBMS, menor que el normal; 0 lo quita). Un combo va sin precio de campaña.',
        parametros={
            'producto': {'type': 'string', 'description': 'Nombre o código del producto, p. ej. «NAT-M» o «Combo '
                                                          'Cierre».'},
            'en_campana': {'type': 'boolean', 'description': 'true lo mete en la campaña; false lo saca (y le quita '
                                                             'el precio de campaña).'},
            'precio_campana': {'type': 'number',
                               'description': 'Precio de campaña (opcional), p. ej. 15.50: menor que el normal. 0 lo '
                                              'quita y el producto sale con su precio normal.'},
        },
        requeridos=['producto', 'en_campana'],
        nivel='construccion', categoria='catalogo', grupos=GERENCIA_O_ADMIN,
        ejemplos=['mete el NAT-M en la campaña a 15.50 → producto=NAT-M, en_campana=true, precio_campana=15.50',
                  'saca el Combo Cierre de la campaña → en_campana=false'],
    )
    def _h_poner_en_campana(self, producto, en_campana, precio_campana=None):
        if not isinstance(en_campana, bool):
            raise BrianError(self.env._('«en_campana» es true (meterlo) o false (sacarlo).') + NO_CAMBIE)
        plantilla = self._b_plantilla(producto)
        valores = {'dcasa_black_weekend': en_campana}
        if not en_campana:
            if precio_campana:
                raise BrianError(self.env._('Para ponerle precio de campaña, el producto va en la campaña '
                                            '(en_campana=true).') + NO_CAMBIE)
            valores['dcasa_campana_precio'] = False
        elif precio_campana is not None:
            valores['dcasa_campana_precio'] = self._cp_precio(plantilla, precio_campana)
        try:
            plantilla.write(valores)
        except AccessError as error:
            raise BrianError(str(error) + NO_CAMBIE) from None
        except ValidationError as error:
            raise BrianError(str(error.args[0] if error.args else error) + NO_CAMBIE) from None
        sitio = self._cp_sitio()
        campana = self._cp_campana(sitio)
        if en_campana:
            mensaje = self.env._('«%s» está en la campaña', plantilla.display_name)
            mensaje += (self.env._(' con precio de campaña %s.', c.moneda(plantilla.dcasa_campana_precio))
                        if plantilla.dcasa_campana_precio else self.env._(' con su precio normal.'))
        else:
            mensaje = self.env._('Saqué «%s» de la campaña (sin precio de campaña).', plantilla.display_name)
        respuesta = {'mensaje': mensaje, 'producto': self._cp_fila(plantilla, sitio),
                     'campana': self._cp_resumen(sitio, campana)}
        avisos = self._cp_avisos(campana, plantilla if en_campana else None)
        if avisos:
            respuesta['avisos'] = avisos
        return respuesta
