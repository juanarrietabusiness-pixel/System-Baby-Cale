"""La Zona de Ataque por Brian y el MCP: la misma lista, los mismos permisos y las mismas reglas que la pantalla."""
from odoo import api, models
from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import AccessError, UserError

from . import reglas as R

VENTAS = ('sales_team.group_sale_salesman',)
RESULTADOS = ['volver', 'no_compra', 'ya_le_escribi', 'nota']


class BrianHerramientasZona(models.AbstractModel):
    _inherit = 'brian.herramientas'

    @api.model
    def _b_caso_za(self, caso):
        fila = {'caso': caso['id'], 'clienta': caso['clienta'], 'por_que': caso['motivo_nombre'],
                'desde': caso['desde'], 'la_lleva': caso['persona'] or 'nadie'}
        if caso['orden']:
            fila.update(cotizacion=caso['orden'], monto=caso['monto'])
        if caso['conversacion_id']:
            fila['conversacion'] = caso['conversacion_id']
        for clave, valor in (('le_escribimos', caso['ultimo_contacto']), ('volver_el', caso['volver_el']),
                             ('contesto', caso['contesto']), ('nota', caso['nota'])):
            if valor:
                fila[clave] = valor
        return fila

    @herramienta(
        nombre='cola_de_ataque',
        descripcion='La Zona de Ataque: las ventas que se quedaron a medias, en el orden en que hay que atenderlas '
                    '(quien espera respuesta, cotizaciones y carritos sin pagar, clientas interesadas que no '
                    'volvieron) y cuánto se recuperó en el mes.',
        parametros={
            'grupo': {'type': 'string', 'enum': ['todas', *[clave for clave, _n in R.GRUPOS], 'programadas'],
                      'description': 'Opcional: sin_falta, hoy, con_calma, ya_escritas o programadas (las que toca '
                                     'volver a escribir otro día). Por defecto, todas.'},
            'limite': {'type': 'integer', 'description': 'Cuántas mostrar, de 1 a 20. Por defecto 10.'},
        },
        nivel='lectura', categoria='ventas', grupos=VENTAS, texto_externo=True,
        ejemplos=['¿a quién le escribo hoy para cerrar ventas?', '¿cuánto recuperamos este mes en la Zona de Ataque?'],
    )
    def _h_cola_de_ataque(self, grupo='todas', limite=10):
        datos = self.env['dcasa.za.caso'].panel()
        if grupo == 'programadas':
            casos = datos['programados']
        elif grupo == 'todas':
            casos = datos['casos']
        elif grupo in dict(R.GRUPOS):
            casos = [caso for caso in datos['casos'] if caso['grupo'] == grupo]
        else:
            raise BrianError('Ese grupo no existe.')
        limite = max(1, min(limite if isinstance(limite, int) else 10, 20))
        nombres = dict(R.GRUPOS)
        return {
            'cuantas': len(casos), 'programadas': len(datos['programados']),
            'casos': [{'grupo': nombres[caso['grupo']], **self._b_caso_za(caso)} for caso in casos[:limite]],
            'este_mes': datos['resumen'],
        }

    @herramienta(
        nombre='anotar_en_zona_de_ataque',
        descripcion='Anota qué pasó con una clienta de la Zona de Ataque: volver (escribirle otro día), no_compra (la '
                    'saca y cierra su oportunidad), ya_le_escribi (por fuera del sistema) o nota. No le escribe a '
                    'ella.',
        parametros={
            'caso': {'type': 'integer', 'description': 'El número de «caso» que da cola_de_ataque.'},
            'resultado': {'type': 'string', 'enum': RESULTADOS, 'description': 'Qué pasó.'},
            'dia': {'type': 'string', 'description': 'Solo con volver: el día, AAAA-MM-DD.'},
            'motivo': {'type': 'string', 'enum': [clave for clave, _n in R.MOTIVOS_DE_PERDIDA],
                       'description': 'Solo con no_compra: por qué.'},
            'nota': {'type': 'string', 'description': 'Opcional: un detalle corto (obligatorio con nota).'},
        },
        requeridos=['caso', 'resultado'], nivel='construccion', categoria='ventas', grupos=VENTAS,
        ejemplos=['la del caso 12 dice que le escriba el 5 → caso=12, resultado=volver, dia=2027-01-05'],
    )
    def _h_anotar_en_zona_de_ataque(self, caso, resultado, dia=None, motivo=None, nota=None):
        Caso = self.env['dcasa.za.caso']
        try:
            if resultado == 'volver':
                Caso.volver_a_escribir(caso, dia, nota)
            elif resultado == 'no_compra':
                Caso.no_va_a_comprar(caso, motivo, nota)
            elif resultado == 'ya_le_escribi':
                Caso.ya_le_escribi(caso)
            elif resultado == 'nota':
                Caso.anotar_nota(caso, nota)
            else:
                raise BrianError('Ese resultado no existe.')
        except (UserError, AccessError) as error:
            raise BrianError(error.args[0]) from None
        registro = Caso.sudo().browse(caso)
        return {'caso': caso, 'clienta': registro.partner_id.name,
                'estado': dict(R.ESTADOS)[registro.estado]}
