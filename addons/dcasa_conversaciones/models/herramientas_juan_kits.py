"""Los kits armables para Juan (dcasa_catalogo, ``models/kit.py``; pedido del dueño de Baby Caleb, 2026-12-14).

Un kit junta productos publicados a un precio especial que puso Gerencia. Juan los conoce de dos maneras:

* ``kits_vigentes`` (lectura): los kits que valen hoy con sus piezas, las opciones de cada pieza (la talla) con su
  disponibilidad (etiqueta, nunca el número), el precio del kit ya escrito y hasta cuándo vale.
* la ficha de ``ver_producto`` trae ``kits``: los kits vigentes en los que entra ese producto (lo mismo).

Para cotizar un kit, Juan llama a ``cotizar`` con TODAS sus piezas (con la «opcion» de la talla): el precio del kit lo
pone el servidor solo y el resumen dice «Descuento Kit …». Juan no calcula nada. Solo salen kits cuyas piezas están
todas publicadas en la tienda (la misma regla de lo que Juan puede cotizar).
"""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import herramienta

from . import publico as P
from .herramientas_juan import GRUPOS, PREFIJO

COMO_COTIZAR = ('Para cotizar el kit llama a cotizar con TODAS sus piezas (su codigo y, si la pieza tiene opciones, '
                'la «opcion» que escogió el cliente; si no la dijo, pregúntale cuál). El precio del kit lo pone el '
                'sistema solo: no lo calcules ni lo restes tú; di el total que devuelva cotizar.')


class BrianHerramientasJuanKits(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _j_kit_como_dict(self, kit, publicadas):
        """El kit para el cliente, o ``None`` si alguna pieza no está publicada."""
        piezas = []
        todo_disponible = True
        mas_itbms = False
        for pieza in kit.pieza_ids:
            variantes = pieza.product_ids.filtered(lambda v: v.product_tmpl_id in publicadas and v.active)
            if not variantes:
                return None
            plantilla = variantes.product_tmpl_id[:1]
            mas_itbms = mas_itbms or self._j_mas_itbms(plantilla)
            fila = {'producto': plantilla._dcasa_nombre_cliente(), 'codigo': plantilla.dcasa_codigo_publico or '',
                    'cantidad': pieza.cantidad}
            if len(variantes) > 1 or plantilla.product_variant_count > 1:
                fila['opciones'] = [{'opcion': v._dcasa_nombre_cliente(),
                                     'disponibilidad': self._j_existencias(v.product_tmpl_id, v)} for v in variantes]
            else:
                fila['disponibilidad'] = self._j_existencias(plantilla, variantes)
            controladas = variantes.filtered('is_storable')
            if controladas == variantes and sum(max(v.free_qty, 0.0) for v in variantes) < pieza.cantidad:
                todo_disponible = False
            piezas.append(fila)
        return {
            'nombre': kit.name, 'precio_texto': P.precio_texto(kit.precio_kit, mas_itbms),
            'hasta': str(kit.vigente_hasta) if kit.vigente_hasta else None, 'vigencia': kit._texto_vigencia(),
            'piezas': piezas, 'todo_disponible': todo_disponible,
        }

    @api.model
    def _j_kits(self, plantilla=None):
        publicadas = self._j_plantillas_publicadas()
        kits = self.env['dcasa.kit']._vigentes()
        if plantilla:
            kits = kits.filtered(lambda k: plantilla in k.pieza_ids.product_ids.product_tmpl_id)
        return [fila for fila in (self._j_kit_como_dict(kit, publicadas) for kit in kits) if fila]

    @api.model
    def _j_ficha_completa(self, plantilla):
        ficha = super()._j_ficha_completa(plantilla)
        kits = self._j_kits(plantilla)
        if kits:
            ficha['kits'] = kits
            ficha['nota_kits'] = COMO_COTIZAR
        return ficha

    @herramienta(
        nombre=PREFIJO + 'kits_vigentes',
        descripcion='Los kits de la tienda que valen hoy (productos juntos a un precio especial): sus piezas con las '
                    'opciones (tallas) y su disponibilidad, el precio del kit y hasta cuándo vale.',
        nivel='lectura', categoria='catalogo', grupos=GRUPOS,
        ejemplos=['«¿tienen kits?» o «¿qué promociones hay?» → kits_vigentes',
                  '«quiero el kit de Navidad talla S» → kits_vigentes y luego cotizar con sus piezas'],
    )
    def _juan_kits_vigentes(self):
        kits = self._j_kits()
        if not kits:
            return {'kits': [], 'nota': 'Hoy no hay kits vigentes: no ofrezcas ninguno.'}
        return {'kits': kits, 'nota': COMO_COTIZAR + ' Disponibilidad: solo la etiqueta; si una pieza está agotada, '
                                                     'el kit no se puede armar con ella.'}
