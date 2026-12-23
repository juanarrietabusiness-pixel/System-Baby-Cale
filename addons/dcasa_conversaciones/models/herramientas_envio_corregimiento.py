"""El precio por el corregimiento, para no preguntar tanto a dónde va el envío (pedido del dueño, 2026-12-23).

La clienta decía «PH tal, corregimiento tal», su edificio no estaba en la tabla y el asistente le mostraba otros
edificios del mismo corregimiento, le volvía a preguntar y al final la perdía. Como mucho, una pregunta:

* **Nombró su corregimiento y su edificio no está en la tabla:** el precio es el del corregimiento que ella escribió. Si
  lo escribió aparte («PH tal, Juan Ejemplo», «en Juan Ejemplo»), sale de una vez; si va pegado a otra palabra («Villa
  Juan Ejemplo» puede ser el nombre de una barriada), primero «¿El envío es para …?».
* **Dijo que no es ninguno de la lista** y ya había nombrado su corregimiento: también el del corregimiento, no la misma
  pregunta otra vez.
* **Todos los parecidos son del mismo corregimiento y cuestan lo mismo que él:** no se le hace escoger de una lista.

Sigue en pie lo del 2026-12-14 (``herramientas_juan_envios.py``): nunca se adivina un lugar. Aquí solo entra un
corregimiento que está escrito en el mensaje, uno solo, revisado por Gerencia y con precio; si no, todo sigue como
antes.
"""
import re

from odoo import api, models
from odoo.addons.dcasa_envios.motor import buscador

from . import envio_regiones as ER
from .herramientas_juan_envios import MAX_COINCIDENCIAS

ANTES_DEL_CORREGIMIENTO = r'(?:^|[,;.(\n-]|\ben|\bcorregimiento(?:\s+de)?)\s*'
YA_DIJO_SU_CORREGIMIENTO = (' El precio es el de su corregimiento, el que ya dijo: no le pidas otra referencia para '
                            'cotizar.')


def _contiene(palabras, buscadas):
    """¿``buscadas`` está, entera y seguida, en ``palabras``?"""
    largo = len(buscadas)
    return bool(largo) and any(palabras[i:i + largo] == buscadas for i in range(len(palabras) - largo + 1))


def _escrito_aparte(texto, lugar):
    """¿El corregimiento está escrito como la zona («PH tal, Juan Ejemplo») y no como parte de otro nombre («Villa Juan
    Ejemplo»)?"""
    nombre = r'\W+'.join(re.escape(p) for p in ER.palabras(lugar['nombre']))
    zona = '|'.join(re.escape(p) for p in {*ER.palabras(lugar.get('dist')), *ER.palabras(lugar.get('prov'))} if p)
    despues = r'\s*(?:$|[,;.)\n-]' + (rf'|\b(?:{zona})\b' if zona else '') + ')'
    return bool(re.search(ANTES_DEL_CORREGIMIENTO + nombre + despues, buscador.sin_tildes(texto)))


class BrianHerramientasEnvioCorregimiento(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _j_envio_corregimiento_nombrado(self, texto):
        """El corregimiento que está escrito en ``texto``: ``{'tarjeta', 'resto', 'aparte'}`` (``resto``: lo que
        nombra otra cosa, el edificio o la barriada), o ``None`` si no hay uno solo, revisado y con precio."""
        dichas = buscador.tokens(texto)
        if not dichas:
            return None
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        indice, ids = Lugar._indice()
        nombrados = [(lugar_id, lugar) for lugar_id, lugar in zip(ids, indice.lugares, strict=True)
                     if lugar.get('tipo') == 'corregimiento'
                     and _contiene(dichas, buscador.tokens(lugar.get('nombre')))]
        # «Burunga, Arraiján»: el distrito también es el nombre de un corregimiento, pero ahí solo dice la zona.
        nombrados = [(i, lugar) for i, lugar in nombrados
                     if not any(otro is not lugar and otro.get('dist') == lugar['nombre'] for _i, otro in nombrados)]
        sirven = []
        for lugar_id, lugar in nombrados:
            tarjeta = self._j_envio_tarjeta(Lugar.browse(lugar_id))
            region = self._j_envio_region(self._j_envio_donde_queda(tarjeta))[0]
            if region in (None, ER.AMBAS) and not self._j_envio_sin_precio_para_el_cliente(tarjeta):
                sirven.append((tarjeta, lugar))
        if len(sirven) != 1:
            return None
        tarjeta, lugar = sirven[0]
        de_la_zona = {*buscador.tokens(lugar['nombre']), *buscador.tokens(lugar.get('dist')),
                      *buscador.tokens(lugar.get('prov')), 'corregimiento', 'ciudad'}
        resto = [p for p in dichas if p not in de_la_zona and p not in buscador.GENERICAS and not p.isdigit()]
        return {'tarjeta': tarjeta, 'resto': resto, 'aparte': _escrito_aparte(texto, lugar)}

    @api.model
    def _j_envio_esta_en_la_tabla(self, texto, nombrado):
        """¿Lo que nombró además del corregimiento puede ser un lugar de la tabla? Entonces se busca como siempre. Si
        solo escribió el corregimiento: ¿hay otro lugar con precio que se llame igual en otra zona?"""
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        resultados = Lugar.buscar_para_cotizar(texto, limite=MAX_COINCIDENCIAS)['resultados']
        if not nombrado['resto']:
            suyo = nombrado['tarjeta']
            nombre = buscador.tokens(suyo['nombre'])
            return any(t['con_precio'] and buscador.tokens(t['nombre']) == nombre
                       and (t['dist'], t['prov']) != (suyo['dist'], suyo['prov']) for t in resultados)
        for tarjeta in resultados:
            lugar = Lugar.browse(tarjeta['id'])._como_motor()
            conocidas = {p for n in [lugar['nombre'], *(lugar.get('alias') or [])] for p in buscador.tokens(n)}
            if all(any(buscador.calidad(p, c, 1 if len(p) >= 4 else 0) for c in conocidas) for p in nombrado['resto']):
                return True
        return False

    @api.model
    def _j_envio_por_su_corregimiento(self, conv, memoria, texto):
        """La respuesta con el corregimiento que nombró, o ``None`` si toca buscar el lugar como siempre."""
        nombrado = self._j_envio_corregimiento_nombrado(texto)
        if not nombrado or self._j_envio_esta_en_la_tabla(texto, nombrado):
            return None
        # Solo el corregimiento: si ya se le había preguntado por otro lugar, no se le pregunta otra vez.
        seguro = nombrado['aparte'] if nombrado['resto'] else bool(memoria.get('buscado'))
        return self._j_envio_con_el_corregimiento(conv, memoria, nombrado['tarjeta'], seguro, texto)

    @api.model
    def _j_envio_con_el_corregimiento(self, conv, memoria, tarjeta, seguro, texto):
        """El precio del corregimiento (``seguro``: ella lo escribió) o, si no, la única pregunta."""
        elegido = self._j_envio_candidato(tarjeta)
        if not seguro and (memoria.get('confirmado') or {}).get('lugar_id') != elegido['lugar_id']:
            self._j_envio_recordar(conv, opciones=None, pendiente=elegido, buscado=texto)
            return self._j_envio_confirmar_lugar(tarjeta, elegido)
        datos = self._j_envio_precio(conv, tarjeta)
        if datos.get('estado') in ('precio', 'elegir_via'):
            self._j_envio_recordar(conv, opciones=None, pendiente=None, confirmado=elegido, buscado=texto)
            datos['instruccion'] += YA_DIJO_SU_CORREGIMIENTO
        return datos

    @api.model
    def _j_envio_ninguno_pero_dijo_su_corregimiento(self, conv, memoria):
        """No es ninguno de los mostrados, pero al principio nombró su corregimiento: ese precio. ``None`` si no lo
        nombró o si lo que dijo que no es, justamente, ese corregimiento."""
        texto = memoria.get('buscado')
        nombrado = self._j_envio_corregimiento_nombrado(texto) if texto else None
        if not nombrado or not nombrado['aparte']:
            return None
        ya_preguntados = {(memoria.get(c) or {}).get('lugar_id') for c in ('pendiente', 'confirmado')}
        if nombrado['tarjeta']['id'] in ya_preguntados:
            return None
        return self._j_envio_con_el_corregimiento(conv, memoria, nombrado['tarjeta'], True, texto)

    @api.model
    def _j_envio_todos_en_un_corregimiento(self, conv, memoria, texto):
        """Todos los parecidos son del mismo corregimiento y cuestan lo mismo que él: no hay nada que escoger. La
        respuesta con el corregimiento, o ``None`` si hay que preguntar cuál."""
        Lugar = self.env['dcasa.envio.lugar'].sudo()
        datos = Lugar.buscar_para_cotizar(texto, limite=MAX_COINCIDENCIAS)
        encontrados = datos['resultados']
        zonas = {(t['corr'], t['dist'], t['prov'], t.get('total')) for t in encontrados}
        if len(encontrados) < 2 or len(encontrados) < datos['total'] or len(zonas) != 1 \
                or not all(t['con_precio'] for t in encontrados):
            return None
        corr, dist, prov, total = zonas.pop()
        if not corr or Lugar.search_count([('id', 'in', [t['id'] for t in encontrados]), ('revisado', '=', False)]):
            return None
        lugar = Lugar.search([('tipo', '=', 'corregimiento'), ('name', '=', corr), ('dist', '=', dist),
                              ('prov', '=', prov)], limit=2)
        if len(lugar) != 1:
            return None
        tarjeta = self._j_envio_tarjeta(lugar)
        if tarjeta.get('total') != total or self._j_envio_sin_precio_para_el_cliente(tarjeta):
            return None
        nombrado = self._j_envio_corregimiento_nombrado(texto)
        seguro = bool(nombrado and nombrado['aparte'] and nombrado['tarjeta']['id'] == tarjeta['id'])
        return self._j_envio_con_el_corregimiento(conv, memoria, tarjeta, seguro, texto)
