"""Las herramientas que CONFIRMAN la transacción por dentro (``@herramienta(confirma=True)``).

Una herramienta que le escribe a un cliente por WhatsApp hace un COMMIT de verdad antes de llamar al Worker de Juan
(``dcasa_conversaciones.models.transaccion.confirmar``), y un COMMIT destruye los savepoints abiertos: si ``_correr`` la
envolvía en un savepoint, el ``RELEASE`` de después reventaba AUNQUE EL MENSAJE YA HABÍA SALIDO y la acción quedaba como
error. Ahora ``_correr`` no la envuelve (confirma antes lo que ya estaba y, si el método lanza una excepción, deshace de
verdad lo que ella hizo desde su último COMMIT). Dentro de una prueba no se puede cerrar la transacción: ahí sí lleva su
savepoint (``_transaccion_propia`` falso), y aquí se prueba el camino de producción con esa pregunta en verdadero y el
COMMIT y el ROLLBACK anotados.
"""
from contextlib import contextmanager
from unittest.mock import patch

from odoo.addons.dcasa_brian.models.registro import BrianError, herramienta
from odoo.exceptions import UserError
from odoo.sql_db import BaseCursor
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

EVENTOS = []   # lo que pasó, en orden: «confirmar», «metodo:<nombre>», «deshacer»


def _crea_un_contacto(herramientas, nombre):
    EVENTOS.append(f'metodo:{nombre}')
    herramientas.env['res.partner'].create({'name': f'Contacto de {nombre}'})


@herramienta(nombre='prueba_envia_bien', descripcion='Una que manda algo y confirma por dentro.', nivel='construccion',
             confirma=True)
def _h_prueba_envia_bien(self):
    _crea_un_contacto(self, 'prueba_envia_bien')
    return {'enviado': True}


@herramienta(nombre='prueba_envia_y_falla', descripcion='Una que confirma y después lanza el error que se le pida.',
             parametros={'error': {'type': 'string', 'description': 'brian, usuario, tipo o raro.'}},
             requeridos=['error'], nivel='construccion', confirma=True)
def _h_prueba_envia_y_falla(self, error):
    _crea_un_contacto(self, 'prueba_envia_y_falla')
    raise {'brian': BrianError('No se pudo'), 'usuario': UserError('Eso no se puede'),
           'tipo': TypeError('x'), 'raro': RuntimeError('boom')}[error]


@herramienta(nombre='prueba_normal_bien', descripcion='Una de las de siempre (sin confirmar).', nivel='construccion')
def _h_prueba_normal_bien(self):
    _crea_un_contacto(self, 'prueba_normal_bien')
    return {'hecho': True}


@herramienta(nombre='prueba_normal_falla', descripcion='Una de las de siempre que falla después de escribir.',
             nivel='construccion')
def _h_prueba_normal_falla(self):
    _crea_un_contacto(self, 'prueba_normal_falla')
    raise UserError('Eso no se puede')


HERRAMIENTAS_DE_PRUEBA = (_h_prueba_envia_bien, _h_prueba_envia_y_falla, _h_prueba_normal_bien, _h_prueba_normal_falla)


@tagged('post_install', '-at_install')
class TestHerramientasQueConfirman(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        clase = type(cls.env['brian.herramientas'])
        for metodo in HERRAMIENTAS_DE_PRUEBA:
            cls.startClassPatcher(patch.object(clase, metodo.__name__, metodo, create=True))
        cls.usuario = new_test_user(cls.env, login='conf_usuario', name='Quien Confirma',
                                    groups='base.group_user,base.group_partner_manager')

    def setUp(self):
        super().setUp()
        EVENTOS.clear()

    def herramientas(self):
        return self.env['brian.herramientas'].with_user(self.usuario)

    def contactos(self, nombre):
        return self.env['res.partner'].search_count([('name', '=', f'Contacto de {nombre}')])

    @contextmanager
    def en_produccion(self):
        """El camino de producción: la ejecución SÍ puede confirmar y deshacer. El COMMIT y el ROLLBACK se anotan en
        ``EVENTOS`` (no se hacen: la prueba no puede cerrar su transacción); cuenta los savepoints que se abrieron."""
        clase = type(self.env['brian.herramientas'])
        savepoints = []
        original = BaseCursor.savepoint

        def savepoint(cr, flush=True):
            savepoints.append(1)
            return original(cr, flush)

        with patch.object(clase, '_transaccion_propia', lambda s: True), \
                patch.object(clase, '_confirmar_transaccion', lambda s: EVENTOS.append('confirmar')), \
                patch.object(clase, '_deshacer_transaccion', lambda s: EVENTOS.append('deshacer')), \
                patch.object(BaseCursor, 'savepoint', savepoint):
            yield savepoints

    # ------------------------------------------------------------------

    def test_la_ficha_lleva_la_marca_y_por_omision_no(self):
        todas = self.env['brian.herramientas']._todas()
        self.assertIs(todas['prueba_envia_bien']['confirma'], True)
        self.assertIs(todas['prueba_normal_bien']['confirma'], False)
        self.assertIs(todas['propuestas_de_sofia']['confirma'], False)   # una de las de siempre
        # (la marca no se cuela al esquema que ven los modelos)
        self.assertNotIn('confirma', self.env['brian.herramientas'].esquema(todas['prueba_envia_bien']))

    def test_en_produccion_la_que_confirma_corre_sin_savepoint_y_confirma_antes_del_metodo(self):
        with self.en_produccion() as savepoints:
            normal = self.herramientas().ejecutar('prueba_normal_bien', {})
            usados_por_la_normal = len(savepoints)
            savepoints.clear()
            EVENTOS.clear()
            resultado = self.herramientas().ejecutar('prueba_envia_bien', {})
        self.assertEqual((normal['ok'], resultado['ok']), (True, True))
        self.assertEqual(EVENTOS, ['confirmar', 'metodo:prueba_envia_bien'], 'confirma lo anterior y corre el método')
        self.assertEqual(len(savepoints), usados_por_la_normal - 1, 'la que confirma no lleva el savepoint de _correr')
        self.assertEqual(self.contactos('prueba_envia_bien'), 1)
        accion = self.env['brian.accion'].search([('herramienta', '=', 'prueba_envia_bien')], limit=1)
        self.assertEqual(accion.estado, 'hecha')

    def test_la_normal_sigue_con_su_savepoint_y_nunca_confirma_ni_deshace(self):
        with self.en_produccion() as savepoints:
            resultado = self.herramientas().ejecutar('prueba_normal_falla', {})
        self.assertEqual(resultado, {'ok': False, 'error': 'Eso no se puede'})
        self.assertEqual(EVENTOS, ['metodo:prueba_normal_falla'], 'ni confirma antes ni deshace después')
        self.assertTrue(savepoints, 'corrió dentro de su savepoint')
        self.assertEqual(self.contactos('prueba_normal_falla'), 0, 'el savepoint deshizo lo escrito')

    def test_si_la_que_confirma_lanza_un_error_se_deshace_de_verdad_y_el_error_sale_como_siempre(self):
        esperado = {'brian': 'No se pudo', 'usuario': 'Eso no se puede',
                    'tipo': 'Parámetros inválidos para «prueba_envia_y_falla»',
                    'raro': 'Ocurrió un error inesperado'}
        for error, texto in esperado.items():
            EVENTOS.clear()
            with self.en_produccion(), mute_logger('odoo.addons.dcasa_brian.models.registro'):
                resultado = self.herramientas().ejecutar('prueba_envia_y_falla', {'error': error})
            self.assertFalse(resultado['ok'], error)
            self.assertIn(texto, resultado['error'], error)
            self.assertEqual(EVENTOS, ['confirmar', 'metodo:prueba_envia_y_falla', 'deshacer'], error)
            accion = self.env['brian.accion'].search([('herramienta', '=', 'prueba_envia_y_falla')], limit=1)
            self.assertEqual(accion.estado, 'error', error)

    def test_la_que_confirma_en_una_prueba_sigue_atomica_con_su_savepoint(self):
        """Fuera de producción (no se puede cerrar la transacción) el comportamiento de siempre: savepoint, nada de
        COMMIT ni ROLLBACK, y lo que escribió una herramienta que falló se va."""
        EVENTOS.clear()
        resultado = self.herramientas().ejecutar('prueba_envia_y_falla', {'error': 'usuario'})
        self.assertEqual(resultado, {'ok': False, 'error': 'Eso no se puede'})
        self.assertEqual(EVENTOS, ['metodo:prueba_envia_y_falla'])
        self.assertEqual(self.contactos('prueba_envia_y_falla'), 0)
        self.assertTrue(self.herramientas().ejecutar('prueba_envia_bien', {})['ok'])

    def test_lo_que_bloquea_la_politica_no_confirma_ni_deshace_nada(self):
        with self.en_produccion():
            resultado = self.herramientas().ejecutar('prueba_envia_bien', {'cosa_que_no_existe': 1})
        self.assertFalse(resultado['ok'])
        self.assertEqual(EVENTOS, [], 'nunca llegó a correr')
