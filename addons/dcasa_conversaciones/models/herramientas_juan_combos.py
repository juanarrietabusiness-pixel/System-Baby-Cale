"""Los productos «Combo» de Odoo para Caleb (plan del dueño del 2026-12-17, puntos 1 a 5).

Un combo es un producto de tipo ``combo`` con sus partes (``product.combo``, p. ej. «Pañal» y «Wipes») y, en cada parte,
las opciones que escoge la clienta (``product.combo.item``: las tallas del pañal). Un precio por todo. Lo que ve Caleb:

* ``buscar_productos`` y ``ver_producto`` de un combo publicado traen su precio, foto y enlace como cualquier producto,
  ``es_combo``, sus ``partes`` (cada una con sus opciones y la etiqueta de cada una: ``disponible``/``pocas``/
  ``agotado``, nunca el número) y, si alguna parte tiene varias tallas, ``variantes``: una por talla, con el precio del
  combo con esa talla y la etiqueta del combo con esa talla. Así Caleb, su guardia y el seguimiento tratan la talla de
  un combo como la de cualquier producto con tallas (el «agotado» real sale de ``_dcasa_disponibilidad_combo`` de
  dcasa_catalogo, la misma función que la ficha de la tienda).
* ``ver_producto`` de una parte (el pañal o las toallitas) trae ``combos``: los combos publicados, a la venta y no
  agotados que la llevan, para que Caleb los ofrezca.
* Cada talla de un producto que es la PRIMERA parte de un combo (la principal: el pañal en «Combo … + Wipes», las
  toallitas en la «Promo Wipes») trae ``combo_sugerido``: ese combo con su precio con esa talla, de Odoo (auditoría del
  2026-12-19, pedido del dueño: «precios con un solo dueño»). Un producto de una sola presentación, en su ficha. El
  Worker lo dice junto al precio de la caja (``juan/src/dcasa/combo-sugerido.ts``); el conocimiento ya no trae cifras.
* ``cotizar`` acepta el combo con la talla escogida en «opcion» (``_j_combo_para_cotizar``): sin la talla, o con una
  agotada, no se arma nada y se le dice por qué. La cotización lleva la línea del combo y una línea por parte, como la
  arma Odoo (``sale.order._dcasa_agregar_producto`` de dcasa_catalogo, el mismo total que la web).
"""
import re

from odoo import api, models
from odoo.addons.dcasa_base.disponibilidad import AGOTADO
from odoo.fields import Domain
from odoo.http import request

from . import publico as P
from .herramientas_juan import MAX_VARIANTES
from .herramientas_juan_cotizacion import _no_creada, _opcion_palabra_por_palabra

NOTA_COMBO = ('Es un combo: un solo precio por todo lo que lleva (sus «partes»). Di su precio_texto tal cual; no '
              'sumes ni restes el precio de las partes. Si una parte tiene varias tallas, la clienta escoge UNA (por '
              'el peso de su bebé): de esa talla dices lo suyo (en «variantes») y la cotizas con cotizar, con el '
              'codigo del combo y «opcion» = la talla. Una talla «agotado» no se ofrece.')
NOTA_COMBOS_DE_LA_PARTE = ('Este producto también viene en estos combos (un solo precio por todo lo que llevan): si '
                           'le conviene a la clienta, ofréceselo con su precio_texto tal cual. Antes de dar sus tallas '
                           'o lo que lleva, ver_producto con el codigo del combo.')
MAX_COMBOS_DE_LA_PARTE = 3
# «S, Aloe», «S y Aloe», «S / Aloe»: una opción por parte cuando hay más de una parte con opciones.
SEPARADORES = re.compile(r'\s*(?:,|;|/|\+|\by\b)\s*')
NO_ARME = 'No armé ninguna cotización.'


def _sin_talla(texto):
    """«Talla S» → «s»; «RN» → «rn» (para comparar la opción dicha con la del catálogo)."""
    return re.sub(r'^tallas?\s+', '', P.normalizar(texto).strip())


class BrianHerramientasJuanCombos(models.AbstractModel):
    _inherit = 'brian.herramientas'

    # ------------------------------------------------------------------
    # Lo que se lee
    # ------------------------------------------------------------------

    @api.model
    def _j_partes_con_opciones(self, plantilla):
        """``[(grupo, parte)]``: cada ``product.combo`` del combo con lo que dice de él ``_dcasa_partes_del_combo``
        (mismo orden: secuencia del grupo)."""
        grupos = plantilla.sudo().combo_ids.sorted(lambda g: (g.sequence, g.id))
        return list(zip(grupos, plantilla._dcasa_partes_del_combo(), strict=False))

    @api.model
    def _j_opcion_del_combo(self, opcion):
        """Cómo se llama una opción de una parte: su talla («S») o, sin atributos, el nombre del producto."""
        return opcion['talla'] or opcion['variante']._dcasa_nombre_cliente()

    @api.model
    def _j_presentacion_de(self, variante):
        return (variante.sudo().dcasa_presentacion or '').strip()

    @api.model
    def _j_partes_para_caleb(self, plantilla):
        """Las partes del combo como las lee Caleb: una sola opción → el producto, su presentación y su etiqueta; varias
        → las opciones (la talla de cada una) con su etiqueta. Nunca el número de existencias."""
        partes = []
        for _grupo, parte in self._j_partes_con_opciones(plantilla):
            opciones = parte['opciones']
            fila = {'nombre': parte['nombre'], 'disponibilidad': parte['disponibilidad']}
            if len(opciones) == 1:
                variante = opciones[0]['variante']
                fila['producto'] = variante._dcasa_nombre_cliente()
                if presentacion := self._j_presentacion_de(variante):
                    fila['presentacion'] = presentacion
            elif opciones:
                plantillas = {o['variante'].product_tmpl_id for o in opciones}
                if len(plantillas) == 1:
                    fila['producto'] = next(iter(plantillas))._dcasa_nombre_cliente()
                fila['opciones'] = [{
                    'opcion': self._j_opcion_del_combo(o) if len(plantillas) == 1
                    else o['variante']._dcasa_nombre_cliente(),
                    'disponibilidad': o['disponibilidad'],
                    **({'presentacion': p} if (p := self._j_presentacion_de(o['variante'])) else {}),
                } for o in opciones[:MAX_VARIANTES]]
            partes.append(fila)
        return partes

    @api.model
    def _j_con_variantes(self, plantilla):
        if plantilla.type == 'combo':
            return any(len(parte['opciones']) > 1 for parte in plantilla._dcasa_partes_del_combo())
        return super()._j_con_variantes(plantilla)

    @api.model
    def _j_variantes(self, plantilla, mas_itbms, completa=False):
        """En un combo, una «variante» por cada talla que se escoge: el precio del combo con esa talla (más el recargo
        de esa opción, si tiene), la etiqueta del combo con esa talla (la peor de sus partes, con la escogida) y lo que
        lleva (la presentación de esa talla y la de las partes de una sola opción). Así la guardia de Caleb y el
        seguimiento la tratan como la talla de cualquier producto."""
        if plantilla.type != 'combo':
            return super()._j_variantes(plantilla, mas_itbms, completa=completa)
        plantilla = plantilla.sudo()
        precio, normal, _campana = self._j_precio(plantilla)
        partes = self._j_partes_con_opciones(plantilla)
        fijas = [self._j_presentacion_de(parte['opciones'][0]['variante'])
                 for _grupo, parte in partes if len(parte['opciones']) == 1]
        filas = []
        for _grupo, parte in partes:
            if len(parte['opciones']) < 2:
                continue
            for opcion in parte['opciones'][:MAX_VARIANTES]:
                variante = opcion['variante']
                con_opcion = round(precio + opcion['extra'], 2)
                fila = {'opcion': self._j_opcion_del_combo(opcion)}
                if completa:
                    fila['nombre'] = variante._dcasa_nombre_cliente()
                fila.update(precio=con_opcion, precio_texto=P.precio_texto(con_opcion, mas_itbms),
                            disponibilidad=plantilla._dcasa_disponibilidad_combo(variante))
                if normal is not None:
                    fila['precio_normal'] = round(normal + opcion['extra'], 2)
                lleva = [t for t in (self._j_presentacion_de(variante), *fijas) if t]
                if lleva:
                    fila['presentacion'] = ' + '.join(lleva)
                filas.append(fila)
        return filas

    @api.model
    def _j_presentacion(self, plantilla):
        """Un combo sin tallas que escoger: lo que lleva, la presentación de cada parte («… caja de 600 + …»)."""
        if plantilla.type != 'combo':
            return super()._j_presentacion(plantilla)
        textos = [self._j_presentacion_de(parte['opciones'][0]['variante'])
                  for _grupo, parte in self._j_partes_con_opciones(plantilla) if len(parte['opciones']) == 1]
        texto = ' + '.join(t for t in textos if t)
        return {'presentacion': texto} if texto else {}

    @api.model
    def _j_ficha_corta(self, plantilla, base):
        ficha = super()._j_ficha_corta(plantilla, base)
        if plantilla.type == 'combo':
            ficha.update(es_combo=True, partes=self._j_partes_para_caleb(plantilla), nota_combo=NOTA_COMBO)
        elif plantilla.product_variant_count == 1:
            # Una sola presentación (las toallitas): su combo va en la ficha (con tallas, en cada talla).
            sugerido = self._j_combo_sugerido(plantilla.product_variant_id, self._j_combos_por_variante())
            if sugerido:
                ficha['combo_sugerido'] = sugerido
        return ficha

    @api.model
    def _j_ficha_completa(self, plantilla):
        ficha = super()._j_ficha_completa(plantilla)
        if plantilla.type != 'combo':
            combos = self._j_combos_de_la_parte(plantilla, ficha['mas_itbms'])
            if combos:
                ficha['combos'] = combos
                ficha['nota_combos'] = NOTA_COMBOS_DE_LA_PARTE
        return ficha

    @api.model
    def _j_combos_de_la_parte(self, plantilla, mas_itbms):
        """Los combos publicados, a la venta y no agotados que llevan este producto (alguna de sus tallas), con su
        precio y las tallas de este producto que se pueden escoger en el combo (las no agotadas)."""
        variantes = plantilla.sudo().product_variant_ids
        combos = variantes._dcasa_combos_que_lo_llevan()
        if not combos:
            return []
        combos = self.env['product.template'].sudo().search(
            Domain.AND([self._j_dominio_publicado(), [('id', 'in', combos.ids)]]))
        base = self._j_base_url()
        salida = []
        for combo in combos.sorted(lambda c: (c.name or '', c.id)):
            disponibilidad = combo._dcasa_disponibilidad()
            if disponibilidad == AGOTADO:
                continue
            precio, _normal, _campana = self._j_precio(combo)
            fila = {'nombre': combo._dcasa_nombre_cliente(), 'codigo': combo.dcasa_codigo_publico or '',
                    'precio': round(precio, 2), 'precio_texto': P.precio_texto(precio, mas_itbms),
                    'disponibilidad': disponibilidad,
                    'url': f'{base}{combo.website_url}' if combo.website_url else None}
            if len(variantes) > 1:
                tallas = [self._j_opcion_del_combo(o) for parte in combo._dcasa_partes_del_combo()
                          for o in parte['opciones'] if o['variante'] in variantes and o['disponibilidad'] != AGOTADO]
                if tallas:
                    fila['tallas_de_este_producto'] = tallas
            salida.append(fila)
            if len(salida) >= MAX_COMBOS_DE_LA_PARTE:
                break
        return salida

    # ------------------------------------------------------------------
    # El combo de cada talla (combo_sugerido)
    # ------------------------------------------------------------------

    @api.model
    def _j_combos_por_variante(self):
        """``{variante.id: (combo, recargo)}``: el combo publicado y a la venta cuya PRIMERA parte (la de menor
        secuencia) trae esa variante y que, con ella, no está agotado. Si dos combos la traen primero, el de nombre
        menor (siempre el mismo). Una vez por pedido HTTP (la vitrina de la tienda arma 12 fichas, ``buscar_productos``
        varias); sin pedido (crons, pruebas), cada vez."""
        guardado = getattr(request, '_dcasa_combos_por_variante', None) if request else None
        if guardado and guardado[0] is self.env.cr:
            return guardado[1]
        combos = self.env['product.template'].sudo().search(
            Domain.AND([self._j_dominio_publicado(), [('type', '=', 'combo')]]))
        mapa = {}
        for combo in combos.sorted(lambda c: (c.name or '', c.id)):
            partes = combo._dcasa_partes_del_combo()
            if not partes:
                continue
            for opcion in partes[0]['opciones']:
                variante = opcion['variante']
                if variante.id in mapa or opcion['disponibilidad'] == AGOTADO:
                    continue
                if combo._dcasa_disponibilidad_combo(variante) == AGOTADO:
                    continue
                mapa[variante.id] = (combo, opcion['extra'])
        if request:
            request._dcasa_combos_por_variante = (self.env.cr, mapa)
        return mapa

    @api.model
    def _j_combo_sugerido(self, variante, mapa):
        """``{'nombre', 'codigo', 'precio', 'precio_texto'}`` del combo de esa variante (ver ``_j_combos_por_variante``)
        con el precio del combo con ella, o ``None``."""
        par = mapa.get(variante.id)
        if not par:
            return None
        combo, recargo = par
        precio, _normal, _campana = self._j_precio(combo)
        con_opcion = round(precio + recargo, 2)
        return {'nombre': combo._dcasa_nombre_cliente(), 'codigo': combo.dcasa_codigo_publico or '',
                'precio': con_opcion, 'precio_texto': P.precio_texto(con_opcion, self._j_mas_itbms(combo))}

    @api.model
    def _j_extra_de_variantes(self, variantes):
        extra = super()._j_extra_de_variantes(variantes)
        if not variantes or variantes[0].product_tmpl_id.type == 'combo':
            return extra
        mapa = self._j_combos_por_variante()
        for variante in variantes:
            if sugerido := self._j_combo_sugerido(variante, mapa):
                extra.setdefault(variante.id, {})['combo_sugerido'] = sugerido
        return extra

    # ------------------------------------------------------------------
    # Cotizar un combo con la talla escogida
    # ------------------------------------------------------------------

    @api.model
    def _j_opcion_escogida(self, opciones, opcion):
        """La opción de una parte que dijo la clienta en «opcion» (o ``None``): la talla exacta («S», «talla S»), o
        cada palabra de lo que dijo; con dos partes con opciones, «S, Aloe» (una para cada parte)."""
        texto = ' '.join(str(opcion or '').split())[:80]
        if not texto:
            return None
        pedazos = [texto, *(p for p in SEPARADORES.split(texto) if p and p != texto)]
        for pedazo in pedazos:
            exactas = [o for o in opciones if _sin_talla(self._j_opcion_del_combo(o)) == _sin_talla(pedazo)]
            if len(exactas) == 1:
                return exactas[0]
        variantes = self.env['product.product'].sudo().browse([o['variante'].id for o in opciones])
        for pedazo in pedazos:
            elegida = _opcion_palabra_por_palabra(variantes, pedazo)
            if len(elegida) == 1:
                return next(o for o in opciones if o['variante'] == elegida)
        return None

    @api.model
    def _j_opciones_con_etiqueta(self, opciones):
        return [{'opcion': self._j_opcion_del_combo(o), 'disponibilidad': o['disponibilidad']}
                for o in opciones[:MAX_VARIANTES]]

    @api.model
    def _j_combo_para_cotizar(self, plantilla, opcion):
        """``(elecciones, None)`` con ``{id del grupo: product.combo.item}`` para cada parte, o ``(None, rechazo)``:
        falta la talla de una parte (con sus opciones y sus etiquetas), la escogida está agotada o una parte no tiene
        nada. Nunca se arma una cotización a medias."""
        nombre = plantilla._dcasa_nombre_cliente()
        agotado = (f'«{nombre}» está agotado ahora. {NO_ARME} Dile a la clienta que ese combo está agotado y ofrécele '
                   'lo que sí hay.')
        elecciones = {}
        for grupo, parte in self._j_partes_con_opciones(plantilla):
            opciones = parte['opciones']
            if not opciones:
                return None, _no_creada('combo_agotado', agotado, parte=parte['nombre'])
            if len(opciones) == 1:
                escogida = opciones[0]
            else:
                escogida = self._j_opcion_escogida(opciones, opcion)
                if escogida is None:
                    return None, _no_creada(
                        'falta_la_talla',
                        f'Para cotizar «{nombre}» falta la talla de «{parte["nombre"]}»: pregúntale a la clienta '
                        'cuál quiere (por el peso de su bebé) y vuelve a llamar a cotizar con el codigo del combo y '
                        f'«opcion» = esa talla. {NO_ARME} Una talla «agotado» no se ofrece.',
                        parte=parte['nombre'], opciones=self._j_opciones_con_etiqueta(opciones))
            if escogida['disponibilidad'] == AGOTADO:
                quedan = [o for o in opciones if o['disponibilidad'] != AGOTADO]
                if len(opciones) == 1 or not quedan:
                    return None, _no_creada('combo_agotado', agotado, parte=parte['nombre'])
                talla = self._j_opcion_del_combo(escogida)
                return None, _no_creada(
                    'talla_agotada',
                    f'En «{nombre}», la talla {talla} de «{parte["nombre"]}» está agotada: no la cotices ni digas '
                    f'que hay. {NO_ARME} Dile a la clienta que esa talla está agotada y ofrécele las que sí hay '
                    '(abajo), si son para el peso de su bebé.',
                    parte=parte['nombre'], talla_agotada=talla, opciones=self._j_opciones_con_etiqueta(quedan))
            item = grupo.combo_item_ids.filtered(lambda i, v=escogida['variante']: i.product_id == v)[:1]
            elecciones[grupo.id] = item
        return elecciones, None
