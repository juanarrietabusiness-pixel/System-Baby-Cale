"""La ruta sugerida de un viaje con varias paradas, el tope de pedidos a la vez y el motivo de dejar un pedido: las
reglas solas (Python puro, sin base de datos). Todo con puntos inventados cerca de la bodega."""
import itertools
import random

from odoo.tests import BaseCase, tagged

from ..motor import reglas, ruta

TIENDA_PUNTO = ruta.punto_de_texto('8.98,-79.52')   # un punto de salida inventado


def parada(numero, este=0.0, norte=0.0, km=None, zona='', sin_punto=False):
    """Una parada inventada: ``este`` y ``norte`` en grados (0,01° ≈ 1,1 km) a partir de la tienda."""
    punto = None if sin_punto else (TIENDA_PUNTO[0] + norte, TIENDA_PUNTO[1] + este)
    return {'id': numero, 'punto': punto, 'km': km, 'zona': zona, 'desempate': numero}


def largo(paradas, orden):
    por_id = {p['id']: p for p in paradas}
    return ruta.largo_del_recorrido(TIENDA_PUNTO, [por_id[i]['punto'] for i in orden])   # sin el regreso


@tagged('post_install', '-at_install')
class TestRutaSugerida(BaseCase):

    def test_la_tienda_es_un_punto_de_panama(self):
        self.assertIsNotNone(TIENDA_PUNTO)
        self.assertEqual(ruta.punto_de_texto('8.5,-79.5'), (8.5, -79.5))

    def test_un_texto_que_no_es_un_punto_no_sirve(self):
        for malo in (None, '', 'hola', '8.5', '8.5,-79.5,3', 'a,b', '0,0', '40,-79', 5, True, 'nan,nan'):
            self.assertIsNone(ruta.punto_de_texto(malo), malo)

    def test_en_linea_va_de_lo_mas_cerca_a_lo_mas_lejos(self):
        paradas = [parada(1, este=0.03), parada(2, este=0.01), parada(3, este=0.02)]
        self.assertEqual(ruta.ordenar_paradas(paradas, TIENDA_PUNTO), [2, 3, 1])

    def test_dos_barrios_quedan_juntos_aunque_lleguen_mezclados(self):
        este = [parada(1, este=0.050), parada(3, este=0.051, norte=0.001), parada(5, este=0.052)]
        oeste = [parada(2, este=-0.030), parada(4, este=-0.031, norte=0.001)]
        orden = ruta.ordenar_paradas(este + oeste, TIENDA_PUNTO)
        self.assertCountEqual(orden, [1, 2, 3, 4, 5])
        lugares = ['este' if i in (1, 3, 5) else 'oeste' for i in orden]
        cambios = sum(1 for a, b in itertools.pairwise(lugares) if a != b)
        self.assertEqual(cambios, 1, f'cada barrio de un tirón, no a saltos: {orden}')
        # Y dentro de cada barrio, de lo más cerca de la bodega a lo más lejos (o al revés al volver, pero seguido).
        self.assertEqual(largo(este + oeste, orden), min(largo(este + oeste, p) for p in itertools.permutations(orden)))

    def test_lo_que_no_tiene_punto_va_al_final_por_cercania_y_zona(self):
        paradas = [parada(1, sin_punto=True, km=8, zona='Zona Ocho'), parada(2, este=0.02),
                   parada(3, sin_punto=True, km=3, zona='Zona Tres'), parada(4, este=0.01),
                   parada(5, sin_punto=True, km=None, zona='Sin km')]
        self.assertEqual(ruta.ordenar_paradas(paradas, TIENDA_PUNTO), [4, 2, 3, 1, 5])

    def test_sin_ningun_punto_todo_va_por_cercania_y_zona(self):
        paradas = [parada(1, sin_punto=True, km=40, zona='Lejana'), parada(2, sin_punto=True, km=3, zona='Cercana'),
                   parada(3, sin_punto=True, km=12.5, zona='Media'), parada(4, sin_punto=True, km=3, zona='Atrás')]
        esperado = [p['id'] for p in sorted(
            paradas, key=lambda p: reglas.clave_de_cercania(p['km'], p['zona'], p['desempate']))]
        self.assertEqual(ruta.ordenar_paradas(paradas, TIENDA_PUNTO), esperado)
        self.assertEqual(esperado, [4, 2, 3, 1])

    def test_si_no_se_sabe_donde_esta_la_tienda_va_por_cercania_y_zona(self):
        paradas = [parada(1, este=0.03, km=9, zona='B'), parada(2, este=0.01, km=2, zona='A')]
        self.assertEqual(ruta.ordenar_paradas(paradas, None), [2, 1])
        self.assertEqual(ruta.ordenar_paradas(paradas, (0, 0)), [2, 1], 'un origen que no es de Panamá tampoco sirve')

    def test_un_punto_malo_cuenta_como_sin_punto(self):
        malas = [(0.0, 0.0), (float('nan'), -79.8), (True, False), ('8.9', '-79.8'), (40.0, -79.8), (8.9, None)]
        paradas = [parada(10 + n, km=n + 1, zona=f'Z{n}') | {'punto': punto} for n, punto in enumerate(malas)]
        paradas.append(parada(1, este=0.01))
        orden = ruta.ordenar_paradas(paradas, TIENDA_PUNTO)
        self.assertEqual(orden[0], 1, 'la única con un punto de verdad va primero')
        self.assertEqual(orden[1:], [10 + n for n in range(len(malas))], 'las demás, por cercanía (km)')

    def test_nada_y_una_sola_parada(self):
        self.assertEqual(ruta.ordenar_paradas([], TIENDA_PUNTO), [])
        self.assertEqual(ruta.ordenar_paradas([parada(7, este=0.5)], TIENDA_PUNTO), [7])
        self.assertEqual(ruta.ordenar_paradas([parada(7, sin_punto=True)], TIENDA_PUNTO), [7])
        self.assertEqual(ruta.largo_del_recorrido(TIENDA_PUNTO, []), 0.0)

    def test_el_mismo_conjunto_da_siempre_el_mismo_orden(self):
        azar = random.Random(11)
        paradas = [parada(n, este=azar.uniform(-0.1, 0.1), norte=azar.uniform(-0.05, 0.05)) for n in range(1, 9)]
        paradas.append(parada(20, sin_punto=True, km=5, zona='Sin punto'))
        base = ruta.ordenar_paradas(paradas, TIENDA_PUNTO)
        for _vez in range(10):
            barajadas = paradas[:]
            azar.shuffle(barajadas)
            self.assertEqual(ruta.ordenar_paradas(barajadas, TIENDA_PUNTO), base)

    def test_dos_paradas_en_el_mismo_punto_se_desempatan_por_orden_de_llegada(self):
        paradas = [parada(5, este=0.02), parada(2, este=0.02), parada(9, este=0.02), parada(1, este=0.01)]
        self.assertEqual(ruta.ordenar_paradas(paradas, TIENDA_PUNTO), [1, 2, 5, 9])

    def test_afinar_nunca_empeora_y_queda_cerca_de_lo_mejor(self):
        """Con puntos al azar: el orden de la ruta nunca es más largo que el del vecino más cercano ni que el de
        llegada, y con pocas paradas queda cerca del mejor recorrido posible (probado contra todos los órdenes)."""
        azar = random.Random(2026)
        for caso in range(30):
            cuantas = azar.randint(2, 7)
            paradas = [parada(n, este=azar.uniform(-0.15, 0.15), norte=azar.uniform(-0.08, 0.08))
                       for n in range(1, cuantas + 1)]
            con = [(p['desempate'], p['punto']) for p in paradas]
            vecino = [paradas[i]['id'] for i in ruta._vecino_mas_cercano(TIENDA_PUNTO, con)]
            orden = ruta.ordenar_paradas(paradas, TIENDA_PUNTO)
            with self.subTest(caso=caso, cuantas=cuantas):
                self.assertCountEqual(orden, [p['id'] for p in paradas])
                self.assertLessEqual(largo(paradas, orden), largo(paradas, vecino) + 1e-6)
                self.assertLessEqual(largo(paradas, orden), largo(paradas, [p['id'] for p in paradas]) + 1e-6)
                if cuantas <= 6:
                    mejor = min(largo(paradas, p) for p in itertools.permutations(p['id'] for p in paradas))
                    self.assertLessEqual(largo(paradas, orden), mejor * 1.25)

    def test_un_cruce_se_deshace(self):
        """El vecino más cercano cae en trampas: aquí empieza por la parada más cercana y cruza su propio camino. El
        afinado lo corrige hasta quedar en el mejor recorrido."""
        paradas = [parada(1, este=0.010, norte=0.000), parada(2, este=0.030, norte=0.020),
                   parada(3, este=0.040, norte=-0.020), parada(4, este=0.060, norte=0.000)]
        con = [(p['desempate'], p['punto']) for p in paradas]
        vecino = [paradas[i]['id'] for i in ruta._vecino_mas_cercano(TIENDA_PUNTO, con)]
        orden = ruta.ordenar_paradas(paradas, TIENDA_PUNTO)
        mejor = min(largo(paradas, p) for p in itertools.permutations(p['id'] for p in paradas))
        self.assertAlmostEqual(largo(paradas, orden), mejor, places=3)
        self.assertLessEqual(largo(paradas, orden), largo(paradas, vecino) + 1e-6)

    def test_muchas_paradas_terminan_rapido(self):
        azar = random.Random(5)
        paradas = [parada(n, este=azar.uniform(-0.2, 0.2), norte=azar.uniform(-0.1, 0.1)) for n in range(1, 61)]
        orden = ruta.ordenar_paradas(paradas, TIENDA_PUNTO)
        self.assertCountEqual(orden, range(1, 61))

    def test_la_distancia_es_en_linea_recta_y_en_metros(self):
        centesima_de_grado = ruta.largo_del_recorrido(TIENDA_PUNTO, [(TIENDA_PUNTO[0], TIENDA_PUNTO[1] + 0.01)])
        self.assertTrue(1000 < centesima_de_grado < 1200, centesima_de_grado)    # unos 1,1 km
        ida_y_vuelta = ruta.largo_del_recorrido(TIENDA_PUNTO, [(TIENDA_PUNTO[0], TIENDA_PUNTO[1] + 0.01)], vuelve=True)
        self.assertAlmostEqual(ida_y_vuelta, 2 * centesima_de_grado, places=3)


@tagged('post_install', '-at_install')
class TestReglasDeLotes(BaseCase):

    def test_de_fabrica_no_hay_tope(self):
        """Nadie ha dado una cifra: de fábrica el tope es 0 (sin tope) y no frena a nadie."""
        self.assertEqual(reglas.TOPE_PEDIDOS_DE_FABRICA, 0)
        self.assertFalse(reglas.hay_tope(reglas.TOPE_PEDIDOS_DE_FABRICA))
        for lleva, quiere in ((0, 1), (7, 1), (100, 30)):
            self.assertTrue(reglas.cabe(reglas.TOPE_PEDIDOS_DE_FABRICA, lleva, quiere))

    def test_los_topes_validos(self):
        for bueno in (0, 1, 3, reglas.MAX_TOPE_PEDIDOS):
            self.assertTrue(reglas.tope_valido(bueno), bueno)
        for malo in (-1, reglas.MAX_TOPE_PEDIDOS + 1, 2.5, '3', None, True, False):
            self.assertFalse(reglas.tope_valido(malo), malo)
            self.assertFalse(reglas.hay_tope(malo), 'un ajuste que no sirve cuenta como sin tope')

    def test_cuando_cabe_y_cuando_no(self):
        self.assertTrue(reglas.cabe(3, 0, 3))
        self.assertTrue(reglas.cabe(3, 2, 1))
        self.assertFalse(reglas.cabe(3, 3, 1), 'ya llegó al tope')
        self.assertFalse(reglas.cabe(3, 2, 2), 'marcó más de los que le caben')
        self.assertFalse(reglas.cabe(1, 1))
        self.assertTrue(reglas.cabe(0, 50, 50), '0 = sin tope')
        self.assertFalse(reglas.cabe(3, 4, 1), 'si ya llevaba de más (se lo asignaron), no toma otro')

    def test_el_mensaje_es_claro_y_sin_dinero(self):
        self.assertEqual(reglas.mensaje_tope(3, 3),
                         'Ya llevas 3 pedidos y lo más que se puede llevar a la vez son 3. '
                         'Entrega o deja uno para poder tomar otro.')
        self.assertIn('Ya llevas 1 pedido y', reglas.mensaje_tope(1, 1))
        self.assertIn('Ya llevas 4 pedidos y lo más que se puede llevar a la vez son 3', reglas.mensaje_tope(3, 4))
        varios = reglas.mensaje_tope(3, 1, 4)
        self.assertIn('Marcaste 4 pedidos, pero solo puedes tomar 2 pedidos más: llevas 1 de 3 a la vez', varios)
        self.assertIn('solo puedes tomar 1 pedido más', reglas.mensaje_tope(3, 2, 2))
        for texto in (varios, reglas.mensaje_tope(3, 3)):
            self.assertNotIn('$', texto)

    def test_el_motivo_de_dejar_un_pedido(self):
        for malo in ('', '  ', 'ab', None, 7, b'bytes', ' \n\t '):
            self.assertEqual(reglas.problema_de_motivo(malo), reglas.MENSAJE_MOTIVO, repr(malo))
        for bueno in ('Se me dañó el carro', 'abc', '  se  me\ndañó '):
            self.assertIsNone(reglas.problema_de_motivo(bueno), bueno)
        self.assertEqual(reglas.motivo_limpio('  se  me\ndañó  '), 'se me dañó')
        self.assertEqual(len(reglas.motivo_limpio('x' * 1000)), reglas.MAX_MOTIVO)
        self.assertEqual(reglas.motivo_limpio(None), '')

    def test_la_lista_blanca_no_cambia_con_los_viajes_por_lote(self):
        """Ni la ruta ni el tope le dan al chofer un dato nuevo en la lista blanca."""
        for clave in ('tope', 'lleva', 'cupo', 'punto', 'lat', 'lon', 'latitud', 'longitud', 'distancia'):
            for claves in (reglas.CLAVES_DISPONIBLE, reglas.CLAVES_TOMADA, reglas.CLAVES_HISTORIAL):
                self.assertNotIn(clave, claves)
