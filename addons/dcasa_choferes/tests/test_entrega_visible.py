"""La entrega a domicilio del último pedido, visible (solo lectura) en el caso de quien reparte y en la venta
(así en el origen, 2026-12-11): las MISMAS palabras de Mi cuenta (preparando, en camino, entregada, no pudimos
entregarla), sin el nombre ni el teléfono del chofer, sin sus notas y sin que nada se pueda cambiar desde ahí."""
import importlib.util
import json
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from odoo.tests import BaseCase, new_test_user, tagged

from ..motor import entrega_visible as motor
from .common import CELULAR_LUIS, ChoferesComun

MI_CUENTA = Path(__file__).resolve().parents[2] / 'dcasa_mi_cuenta' / 'motor' / 'envio.py'

def parte(estado, intento=1, cerrada_el=None):
    return {'estado': estado, 'intento': intento, 'cerrada_el': cerrada_el}


@tagged('post_install', '-at_install')
class TestLasPalabrasSonLasDeMiCuenta(BaseCase):
    """Mi cuenta y el panel dicen lo mismo: ambos usan ``dcasa_base/entrega_palabras.py`` (antes eran dos copias). Si
    alguien vuelve a separarlos o cambia a uno solo sus palabras o su forma de juntar entregas, esta prueba falla."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not MI_CUENTA.exists():
            raise unittest.SkipTest('dcasa_mi_cuenta no está en esta copia del código')
        especificacion = importlib.util.spec_from_file_location('mi_cuenta_envio_de_prueba', MI_CUENTA)
        cls.mi_cuenta = importlib.util.module_from_spec(especificacion)
        especificacion.loader.exec_module(cls.mi_cuenta)

    def test_titulos_textos_y_estados_son_los_mismos(self):
        mc = self.mi_cuenta
        self.assertEqual(motor.TITULOS, mc.TITULOS)
        self.assertEqual(motor.TEXTOS, mc.TEXTOS)
        self.assertEqual(motor.DEL_CHOFER, mc.DEL_CHOFER)
        self.assertEqual((motor.TEXTO_OTRA_VEZ, motor.TEXTO_VARIAS), (mc.TEXTO_OTRA_VEZ, mc.TEXTO_VARIAS))
        self.assertEqual((motor.PREPARANDO, motor.EN_CAMINO, motor.ENTREGADA, motor.NO_PUDIMOS),
                         (mc.PREPARANDO, mc.EN_CAMINO, mc.ENTREGADA, mc.NO_PUDIMOS))

    def test_juntar_varias_entregas_da_lo_mismo_que_mi_cuenta(self):
        casos = [
            [parte('pendiente')], [parte('disponible', intento=2)], [parte('tomada')], [parte('entregada')],
            [parte('no_estuvo')], [parte('devuelta')], [parte('cancelada')],
            [parte('entregada'), parte('entregada')], [parte('entregada'), parte('tomada')],
            [parte('tomada'), parte('no_estuvo')], [parte('disponible'), parte('pendiente', intento=3)],
            [parte('entregada'), parte('cancelada')], [],
        ]
        for partes in casos:
            esperado, propio = self.mi_cuenta.resumir(partes), motor.resumir(partes)
            if esperado is None:
                self.assertIsNone(propio, partes)
                continue
            for clave in ('estado', 'titulo', 'texto', 'fecha', 'partes', 'hay_que_escribir'):
                self.assertEqual(propio[clave], esperado[clave], f'{clave} de {partes}')


@tagged('post_install', '-at_install')
class TestResumirSinBaseDeDatos(BaseCase):

    def test_las_cuatro_palabras(self):
        self.assertEqual(motor.resumir([parte('pendiente')])['titulo'], 'Preparando su pedido')
        self.assertEqual(motor.resumir([parte('disponible')])['titulo'], 'Preparando su pedido')
        self.assertEqual(motor.resumir([parte('tomada')])['titulo'], 'En camino')
        self.assertEqual(motor.resumir([parte('entregada')])['titulo'], 'Entregada')
        self.assertEqual(motor.resumir([parte('no_estuvo')])['titulo'], 'No pudimos entregarla')
        self.assertEqual(motor.resumir([parte('devuelta')])['titulo'], 'No pudimos entregarla')

    def test_lo_cancelado_o_desconocido_no_cuenta(self):
        self.assertIsNone(motor.resumir([parte('cancelada')]))
        self.assertIsNone(motor.resumir([parte('un_estado_nuevo')]))
        self.assertIsNone(motor.resumir([]))

    def test_como_salio_es_el_nombre_del_estado_no_la_nota(self):
        self.assertEqual(motor.resumir([parte('no_estuvo')])['como_salio'], 'No estuvo en casa')
        self.assertEqual(motor.resumir([parte('devuelta')])['como_salio'], 'Se devolvió')
        self.assertEqual(motor.resumir([parte('tomada')])['como_salio'], '')
        doble = motor.resumir([parte('no_estuvo'), parte('devuelta')])
        self.assertEqual(doble['como_salio'], 'No estuvo en casa · Se devolvió')

    def test_la_fecha_de_entrega_sale_como_en_mi_cuenta(self):
        resumen = motor.resumir([parte('entregada', cerrada_el=date(2026, 12, 10))], motor.fecha_corta)
        self.assertEqual((resumen['titulo'], resumen['fecha']), ('Entregada el 10 dic 2026', '10 dic 2026'))

    def test_lo_que_no_esta_en_la_lista_blanca_no_sale(self):
        """Aunque alguien le pase el nombre o el teléfono del chofer a la función, no llegan al resultado."""
        sucio = [{'estado': 'tomada', 'intento': 1, 'cerrada_el': None, 'chofer': 'Luis Inventado',
                  'telefono': '6000-1111', 'nota': 'dejé la llave en el buzón', 'codigo': 'abc123'}]
        resumen = motor.resumir(sucio)
        self.assertLessEqual(set(resumen), set(motor.CLAVES))
        texto = json.dumps(resumen, ensure_ascii=False)
        for secreto in ('Luis', '6000-1111', 'llave', 'abc123'):
            self.assertNotIn(secreto, texto)
        self.assertEqual(motor.recortar({'estado': 'x', 'chofer': 'Luis'}, motor.CLAVES), {'estado': 'x'})


@tagged('post_install', '-at_install')
class TestLaEntregaDelUltimoPedido(ChoferesComun):

    def visible(self, pedido=None):
        pedido = pedido or self.pedido_envio
        return self.Entrega._visible_de_ordenes(pedido).get(pedido.id)

    def titulo_de_la_venta(self, pedido):
        pedido.invalidate_recordset(['dcasa_entrega_estado', 'dcasa_entrega_titulo'])
        return pedido.dcasa_entrega_estado, pedido.dcasa_entrega_titulo

    def test_sin_entrega_con_chofer_no_dice_nada(self):
        self.assertFalse(self.Entrega.search([('order_id', '=', self.pedido_envio.id)]))
        self.assertIsNone(self.visible())
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio), (False, False))

    def test_preparando_en_camino_y_entregada(self):
        entrega = self.disponible()
        visible = self.visible()
        self.assertEqual((visible['estado'], visible['titulo']),
                         ('preparando', 'Preparando su pedido'))
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio), ('preparando', 'Preparando su pedido'))
        entrega._tomar(self.luis)
        self.assertEqual(self.visible()['titulo'], 'En camino')
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio), ('en_camino', 'En camino'))
        entrega._marcar(self.luis, 'entregada')
        visible = self.visible()
        self.assertEqual((visible['estado'], visible['hay_que_escribir']), ('entregada', False))
        self.assertTrue(visible['titulo'].startswith('Entregada el '), visible['titulo'])
        self.assertTrue(visible['fecha'])
        self.assertTrue(self.titulo_de_la_venta(self.pedido_envio)[1].startswith('Entregada el '))

    def test_no_estuvo_dice_como_salio_pero_no_la_nota_ni_al_chofer(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', nota='Nadie contestó, dejé aviso con la vecina Rosita')
        visible = self.visible()
        self.assertEqual((visible['estado'], visible['titulo'], visible['como_salio'], visible['hay_que_escribir']),
                         ('no_pudimos', 'No pudimos entregarla', 'No estuvo en casa', True))
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio),
                         ('no_pudimos', 'No pudimos entregarla (No estuvo en casa)'))
        # Nada del chofer ni de su nota en ningún lado.
        todo = json.dumps(visible, ensure_ascii=False)
        for secreto in (self.luis.name, 'Luis', CELULAR_LUIS, 'Rosita', 'vecina', entrega.name, entrega.codigo):
            self.assertNotIn(secreto, todo)
        self.assertEqual(set(visible), set(motor.CLAVES))

    def test_una_entrega_cancelada_no_cuenta(self):
        """Bodega la despachó sin chofer: la compra se cuenta con lo de siempre, aquí no se dice nada."""
        entrega = self.disponible()
        entrega._transicion('cancelada', 'disponible', tipo='cancela', origen='sistema', nota='Bodega la despachó.')
        self.assertIsNone(self.visible())
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio), (False, False))

    def test_con_dos_pedidos_cada_venta_dice_lo_suyo(self):
        primera = self.disponible()
        primera._tomar(self.luis)
        primera._marcar(self.luis, 'entregada')
        segundo, _salida = self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio)
        self.sincronizar()
        self.assertEqual(self.titulo_de_la_venta(self.pedido_envio)[0], 'entregada', 'cada venta dice lo suyo')
        self.assertEqual(self.titulo_de_la_venta(segundo)[0], 'preparando')

    def test_un_error_al_leer_no_tumba_la_venta(self):
        with patch.object(type(self.Entrega), '_visible_de_ordenes', side_effect=RuntimeError('se cayó')):
            self.assertEqual(self.titulo_de_la_venta(self.pedido_envio), (False, False))

    def test_es_solo_lectura_nada_cambia_en_la_entrega(self):
        entrega = self.disponible()
        antes = (entrega.estado, entrega.chofer_id.id, len(entrega.evento_ids), self.pedido_envio.state)
        self.visible()
        self.titulo_de_la_venta(self.pedido_envio)
        entrega.invalidate_recordset()
        despues = (entrega.estado, entrega.chofer_id.id, len(entrega.evento_ids), self.pedido_envio.state)
        self.assertEqual(despues, antes)

    def test_la_venta_lo_muestra_en_su_formulario(self):
        vista = self.env['sale.order'].get_view(self.env.ref('sale.view_order_form').id)
        self.assertIn('dcasa_entrega_titulo', vista['arch'])

    def test_quien_ve_la_venta_sin_ver_las_entregas_igual_lo_lee(self):
        """Una vendedora no tiene acceso a la tabla de entregas de los choferes, pero sí ve la venta y su estado."""
        entrega = self.disponible()
        entrega._tomar(self.luis)
        pura = new_test_user(self.env, login='vend_pura_choferes', name='Vendedora Pura',
                             groups='base.group_user,sales_team.group_sale_salesman')
        self.pedido_envio.user_id = pura      # es su venta: la ve
        self.assertFalse(self.Entrega.with_user(pura).has_access('read'), 'ella no ve la tabla de entregas')
        pedido = self.pedido_envio.with_user(pura)
        pedido.invalidate_recordset(['dcasa_entrega_titulo'])
        self.assertEqual(pedido.read(['dcasa_entrega_titulo'])[0]['dcasa_entrega_titulo'], 'En camino')
