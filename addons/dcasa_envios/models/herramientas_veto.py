"""Brian y el MCP: a dónde no enviamos (``models/veto.py``). Verlo, cualquiera de Ventas; vetar y quitar, Gerencia y los
administradores, siempre con su «sí». Un agente de IA no cambia vetos: ni queda por confirmar."""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError, UserError, ValidationError

from ..motor import vetos
from .herramientas_envios import INTERNO
from .veto import ALCANCES, MAX_NOMBRE, NIVELES, limpio

GERENCIA = ('dcasa_base.group_gerencia', 'base.group_system')
QUE_ES = {'provincia': 'provincia', 'distrito': 'distrito', 'corregimiento': 'corregimiento',
          'lugar': 'lugar puntual'}
UN_LUGAR = {
    'lugar': {'type': 'string', 'description': 'El nombre: «Darién», «Chepo», «Isla Grande».'},
    'nivel': {'type': 'string', 'enum': [n for n, _t in NIVELES],
              'description': 'Una provincia, un distrito, un corregimiento o un lugar puntual (barriada, isla). '
                             'Sin decirlo, se busca en la tabla de lugares.'},
    'queda_en': {'type': 'string', 'description': 'En qué provincia queda, o «distrito, provincia»: «Colón», «Chepo, '
                                                  'Panamá». Para no vetar otro lugar que se llama igual.'},
}


class BrianHerramientasVeto(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @staticmethod
    def _veto_fila(veto):
        fila = {'lugar': veto.name, 'que_es': QUE_ES[veto.nivel], 'queda_en': veto.donde_txt or None,
                'como_queda': dict(ALCANCES)[veto.alcance]}
        if veto.motivo:
            fila['motivo_interno'] = veto.motivo
        return fila

    @herramienta(
        nombre='ver_lugares_sin_envio',
        descripcion='A dónde no enviamos (Envíos › Lugares a donde no enviamos): cada provincia, distrito, '
                    'corregimiento o lugar vetado, y si por la agencia sí se puede.',
        parametros={'lugar': {'type': 'string', 'description': 'Opcional: ¿se envía a este lugar?'}},
        nivel='lectura', categoria='ventas', grupos=INTERNO,
        ejemplos=['¿a dónde no enviamos? → ver_lugares_sin_envio()',
                  '¿enviamos a Chepo? → ver_lugares_sin_envio(lugar=Chepo)'],
    )
    def _h_ver_lugares_sin_envio(self, lugar=None):
        Veto = self.env['dcasa.envio.veto']
        if limpio(lugar):
            suyos = Veto.browse([v['id'] for v in Veto._de_un_texto(limpio(lugar), estricto=True)])
            return {'lugar': limpio(lugar), 'enviamos_a_domicilio': not suyos,
                    'enviamos_por_la_agencia': 'todo' not in suyos.mapped('alcance'),
                    'lo_veta': [self._veto_fila(veto) for veto in suyos]}
        return {'no_enviamos_a': [self._veto_fila(veto) for veto in Veto.search([])],
                'donde_se_cambia': 'Envíos › Lugares a donde no enviamos (Gerencia y administradores).'}

    @api.model
    def _veto_pedido(self, lugar, nivel=None, queda_en=None, alcance=None, motivo=None):
        """Los valores del veto que se pide, revisados. Lo usan la herramienta y su tarjeta «¿Lo hago?»."""
        nombre = limpio(lugar)
        if not vetos.clave(nombre) or len(nombre) > MAX_NOMBRE:
            raise BrianError(f'Dime qué lugar (un nombre, hasta {MAX_NOMBRE} letras).')
        Veto = self.env['dcasa.envio.veto']
        if nivel and nivel not in dict(NIVELES):
            raise BrianError('«nivel» es provincia, distrito, corregimiento o lugar.')
        if alcance and alcance not in dict(ALCANCES):
            raise BrianError('«alcance» es «todo» (de ninguna forma) o «domicilio» (por la agencia sí).')
        nivel = nivel or Veto._nivel_del_nombre(nombre)
        distrito, provincia = self._veto_queda_en(queda_en)
        valores = {'name': nombre, 'nivel': nivel, 'alcance': alcance or 'todo', 'motivo': limpio(motivo) or False,
                   'dist': distrito or False if nivel in ('corregimiento', 'lugar') else False,
                   'prov': provincia or False if nivel != 'provincia' else False}
        return Veto._completar(valores)

    @staticmethod
    def _veto_queda_en(queda_en):
        """«Chepo, Panamá» → (distrito, provincia); «Colón» → la provincia; «Chepo» → el distrito."""
        partes = [limpio(p) for p in str(queda_en or '').split(',') if vetos.clave(p)]
        provincias = {vetos.clave(p): p for p in vetos.PROVINCIAS}
        provincia = provincias.get(vetos.clave(partes[-1]), '') if partes else ''
        if provincia:
            partes = partes[:-1]
        if len(partes) > 1:
            raise BrianError('«queda_en» es la provincia, o «distrito, provincia».')
        return partes[0] if partes else '', provincia

    @herramienta(
        nombre='vetar_lugar_de_envio',
        descripcion='Veta un lugar a donde no enviamos: una provincia, un distrito, un corregimiento o un lugar '
                    'puntual. Desde ahí nadie puede pagar ese envío y el asistente lo dice. Pide confirmación.',
        parametros={
            **UN_LUGAR,
            'alcance': {'type': 'string', 'enum': [a for a, _t in ALCANCES],
                        'description': '«todo»: no enviamos de ninguna forma. «domicilio»: a domicilio no, por la '
                                       'agencia sí. Por defecto, «todo».'},
            'motivo': {'type': 'string', 'description': 'Opcional, interno: a la clienta no se le dice.'},
        },
        requeridos=['lugar'], nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['no enviemos más a Isla Grande → vetar_lugar_de_envio(lugar=Isla Grande, nivel=lugar, '
                  'queda_en=Colón)',
                  'a Chepo solo por la agencia → vetar_lugar_de_envio(lugar=Chepo, nivel=distrito, '
                  'alcance=domicilio)'],
    )
    def _h_vetar_lugar_de_envio(self, lugar, nivel=None, queda_en=None, alcance=None, motivo=None):
        valores = self._veto_pedido(lugar, nivel, queda_en, alcance, motivo)
        try:
            veto = self.env['dcasa.envio.veto']._vetar(valores)
        except (AccessError, UserError, ValidationError) as error:
            raise BrianError(error.args[0] if error.args else str(error)) from error
        return {'vetado': self._veto_fila(veto), 'en_la_tabla': veto.alcanza_txt,
                'nota': 'Vale desde ya. Los pedidos ya pagados no cambian.'}

    @api.model
    def _veto_para_quitar(self, lugar, nivel=None):
        """El veto activo con ese nombre. Si hay varios, pide el nivel."""
        llave = vetos.clave(lugar)
        suyos = self.env['dcasa.envio.veto'].search([]).filtered(
            lambda v: vetos.clave(v.name) == llave and (not nivel or v.nivel == nivel))
        if not suyos:
            raise BrianError(f'«{limpio(lugar)}» no está vetado con ese nombre. Mira la lista con '
                             'ver_lugares_sin_envio.')
        if len(suyos) > 1:
            raise BrianError('Hay varios con ese nombre: ' + '; '.join(
                f'{v.name} ({QUE_ES[v.nivel]}{", " + v.donde_txt if v.donde_txt else ""})' for v in suyos)
                + '. Quítalo en Envíos › Lugares a donde no enviamos, o dime el nivel.')
        return suyos

    @herramienta(
        nombre='quitar_veto_de_envio',
        descripcion='Quita el veto de un lugar: vuelve a enviarse ahí como siempre. Queda en el historial. Pide '
                    'confirmación.',
        parametros={'lugar': UN_LUGAR['lugar'], 'nivel': UN_LUGAR['nivel']},
        requeridos=['lugar'], nivel='sensible', categoria='ventas', grupos=GERENCIA,
        ejemplos=['ya enviamos a Yaviza → quitar_veto_de_envio(lugar=Yaviza)'],
    )
    def _h_quitar_veto_de_envio(self, lugar, nivel=None):
        veto = self._veto_para_quitar(lugar, nivel)
        try:
            veto.write({'active': False})
        except (AccessError, UserError, ValidationError) as error:
            raise BrianError(error.args[0] if error.args else str(error)) from error
        otros = self.env['dcasa.envio.veto']._de_un_lugar(
            {'nombre': veto.name, 'corr': veto.corr, 'dist': veto.dist, 'prov': veto.prov})
        respuesta = {'quitado': veto.name}
        if otros:
            respuesta['ojo'] = f"Sigue vetado porque queda dentro de «{otros[0]['nombre']}»."
        return respuesta


class BrianPoliticaVeto(models.AbstractModel):
    _inherit = 'brian.politica'

    def _veto_exigir_persona(self):
        try:
            self.env['dcasa.envio.veto']._exigir_persona_de_gerencia()
        except AccessError as error:
            raise BrianError(error.args[0]) from error

    def _verificar_vetar_lugar_de_envio(self, argumentos):
        self._veto_exigir_persona()
        self.env['brian.herramientas']._veto_pedido(**argumentos)

    def _resumir_vetar_lugar_de_envio(self, argumentos):
        valores = self.env['brian.herramientas']._veto_pedido(**argumentos)
        queda = ', '.join(p for p in (valores.get('dist'), valores.get('prov')) if p)
        return (f"No enviar más a {valores['name']} ({QUE_ES[valores['nivel']]}{', ' + queda if queda else ''}).\n"
                f"• {dict(ALCANCES)[valores['alcance']]}\n• Nadie podrá pagar ese envío en la tienda ni con un enlace. "
                'Los pedidos ya pagados no cambian.')

    def _verificar_quitar_veto_de_envio(self, argumentos):
        self._veto_exigir_persona()
        self.env['brian.herramientas']._veto_para_quitar(argumentos.get('lugar'), argumentos.get('nivel'))

    def _resumir_quitar_veto_de_envio(self, argumentos):
        veto = self.env['brian.herramientas']._veto_para_quitar(argumentos.get('lugar'), argumentos.get('nivel'))
        return (f'Volver a enviar a {veto.name} ({QUE_ES[veto.nivel]}'
                f'{", " + veto.donde_txt if veto.donde_txt else ""}): se quita de «Lugares a donde no enviamos».')
