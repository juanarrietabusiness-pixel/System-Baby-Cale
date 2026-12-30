"""Las tallas de HOY para Caleb, y que no se cotice una talla agotada (pedido del dueño, 2026-12-17).

Casos del 2026-12-17 (sin datos de las clientas): la RN de cierre y la L de Pants estaban en 0 y Caleb las ofreció igual
en seis conversaciones (en la lista de tallas, como la que le sirve por el peso o como segunda opción). La regla del
conocimiento ya decía que solo se vende lo que hay; el modelo las nombraba sin haber consultado el inventario en ese
turno (la tabla de pesos del conocimiento no dice qué hay). Con esto:

* ``tallas_de_hoy`` (lectura): todas las tallas de la tienda, de cada producto publicado con tallas, con su precio, su
  presentación (lo que trae la caja y el peso para el que es) y su etiqueta (Disponible, Quedan pocas, Agotado: nunca
  el número), más la lista corta de las agotadas. El Worker la pide antes de cada respuesta (con unos segundos de
  memoria) para que la guardia sepa qué hay aunque el modelo no consulte nada; el modelo también la puede llamar.
* ``cotizar`` no arma una cotización con una talla agotada (como ya pasaba con la de un combo) de un producto que no se
  vende sin existencias (la misma regla de la tienda en línea): dice cuál está agotada y cuáles sí hay, con su
  presentación, para ofrecer la que le sirva por el peso.
"""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import herramienta

from .herramientas_juan import GRUPOS, PREFIJO

MAX_PRODUCTOS_CON_TALLAS = 12
MAX_AGOTADOS_SIN_TALLAS = 12   # los de una sola presentación que hoy no hay (solo el nombre)
AGOTADO = 'agotado'
COMO_USARLAS = ('Una talla «agotado» no se ofrece, no se nombra como opción y no se cotiza: si la clienta la pide o '
                'por su peso le tocaría, dile que se agotó y ofrécele la talla que sí hay y le sirve por su peso, con '
                'su rango de peso (sale de su presentacion). Si ninguna que haya le sirve, dile que se agotó; cuándo '
                'llega se lo confirma el equipo.')


class BrianHerramientasJuanTallas(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _j_tallas_de_hoy(self):
        """``[{'nombre', 'codigo', 'variantes': [...]}]`` de los productos publicados con tallas (también los combos
        con tallas que escoger), cada talla con lo suyo, como la ficha de ``buscar_productos``. También los de una sola
        presentación que son la parte principal de un combo (las toallitas de la «Promo Wipes»), con su precio y su
        ``combo_sugerido`` (2026-12-19): así el Worker sabe el combo aunque el modelo no consulte nada."""
        filas = []
        sugeridos = None
        for plantilla in self._j_plantillas_publicadas():
            if len(filas) >= MAX_PRODUCTOS_CON_TALLAS:
                break
            if not self._j_con_variantes(plantilla):
                if plantilla.type == 'combo' or plantilla.product_variant_count != 1:
                    continue
                if sugeridos is None:
                    sugeridos = self._j_combos_por_variante()
                if plantilla.product_variant_id.id not in sugeridos:
                    continue
                ficha = self._j_ficha_corta(plantilla, self._j_base_url())
                filas.append({clave: ficha[clave] for clave in ('nombre', 'codigo', 'precio', 'precio_texto',
                                                                'mas_itbms', 'disponibilidad', 'presentacion',
                                                                'combo_sugerido') if clave in ficha})
                continue
            ficha = self._j_ficha_corta(plantilla, self._j_base_url())
            if not ficha.get('variantes'):
                continue
            filas.append({clave: ficha[clave] for clave in ('nombre', 'codigo', 'precio', 'precio_texto', 'mas_itbms',
                                                            'disponibilidad', 'variantes') if clave in ficha})
        return filas

    @api.model
    def _j_agotados_de_hoy(self):
        """Los productos publicados de una sola presentación que hoy están agotados (y no se venden sin existencias),
        solo con su nombre: el fular vendido se ofreció en un saludo porque aquí no aparecía (2026-12-30). El Worker los
        usa para no ofrecerlos."""
        agotados = self._j_plantillas_publicadas().filtered(
            lambda p: p.type != 'combo' and p.product_variant_count == 1 and not self._j_con_variantes(p)
            and not p.allow_out_of_stock_order and self._j_existencias(p) == AGOTADO)
        return [{'nombre': p._dcasa_nombre_cliente(), 'codigo': p.dcasa_codigo_publico, 'disponibilidad': AGOTADO}
                for p in agotados[:MAX_AGOTADOS_SIN_TALLAS]]

    @herramienta(
        nombre=PREFIJO + 'tallas_de_hoy',
        descripcion='Todas las tallas de la tienda HOY: de cada producto con tallas, cada talla con su precio, su '
                    'presentacion (la caja y el peso para el que es) y si hay (disponible, quedan pocas o agotado). '
                    'Antes de ofrecer o cotizar una talla.',
        nivel='lectura', categoria='catalogo', grupos=GRUPOS,
        ejemplos=['«mi bebé pesa 18 libras, ¿qué talla?» → tallas_de_hoy',
                  '«¿tienen talla RN?» → tallas_de_hoy (o ver_producto del producto)'],
    )
    def _juan_tallas_de_hoy(self):
        productos = self._j_tallas_de_hoy()
        agotadas = [f'{p["nombre"]} talla {v["opcion"]}' for p in productos for v in p.get('variantes', [])
                    if v.get('disponibilidad') == AGOTADO]
        agotados = self._j_agotados_de_hoy()
        agotadas += [p['nombre'] for p in agotados]
        return {'productos': productos, 'agotados': agotados, 'agotadas': agotadas, 'nota': COMO_USARLAS}

    @api.model
    def _j_talla_agotada(self, variante):
        """El «no» de ``cotizar`` si ``variante`` es una talla agotada de un producto con tallas que no se vende sin
        existencias (``allow_out_of_stock_order`` apagado: la misma regla que la tienda en línea, decisión del dueño del
        2026-11-24); ``None`` si se puede cotizar. Trae las tallas del mismo producto que sí hay, con su presentación,
        para ofrecer la que le sirva por el peso. Un producto de una sola presentación sigue como antes."""
        plantilla = variante.product_tmpl_id.sudo()
        if plantilla.product_variant_count <= 1 or plantilla.allow_out_of_stock_order:
            return None
        if self._j_existencias(plantilla, variante) != AGOTADO:
            return None
        nombre = plantilla._dcasa_nombre_cliente()
        quedan = [v for v in self._j_variantes(plantilla, self._j_mas_itbms(plantilla))
                  if v.get('disponibilidad') != AGOTADO]
        talla = (variante.product_template_attribute_value_ids._get_combination_name()
                 or variante._dcasa_nombre_cliente())
        return {
            'motivo': 'talla_agotada',
            'mensaje': f'La talla {talla} de «{nombre}» está agotada: no la cotices ni digas que hay. Dile a la '
                       'clienta que esa talla se agotó y ofrécele la que sí hay y le sirve por el peso de su bebé '
                       '(abajo, con su presentacion y su rango de peso). Si ninguna le sirve, dile que se agotó; '
                       'cuándo llega se lo confirma el equipo.',
            'talla_agotada': talla,
            'tallas_que_hay': [{k: v[k] for k in ('opcion', 'precio_texto', 'disponibilidad', 'presentacion') if k in v}
                               for v in quedan],
        }
