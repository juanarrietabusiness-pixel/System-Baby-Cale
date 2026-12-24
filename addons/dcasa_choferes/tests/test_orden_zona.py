"""El orden de la lista del chofer de fábrica (así en el origen, 2026-12-12): «Por zona; dentro de cada zona, el más
antiguo primero». Los pedidos de la misma zona van juntos (el chofer los lleva por lote), en cada zona sale primero el
que lleva más tiempo esperando y los que no tienen zona van al final. Las otras opciones siguen existiendo. Y la
migración que cambia la fábrica de antes («Por cercanía») en una base ya instalada, SOLO si nadie la había tocado."""

from odoo.tests import HttpCase, tagged

from .common import CELULAR_LUIS, PIN, ChoferesComun
from .test_rutas import LISTA


@tagged('post_install', '-at_install')
class TestLaListaVaPorZonaYAntiguedad(ChoferesComun, HttpCase):

    def setUp(self):
        super().setUp()
        self.sofa = self.producto('Zzsofa del orden', 'ZZT-SOFA-ORD', unidades=30)
        self.celulares = 0

    def lista(self):
        self.opener.cookies.clear()
        token = self.csrf_de(self.url_open('/choferes').text)
        self.url_open('/choferes/entrar', data={'csrf_token': token, 'celular': CELULAR_LUIS, 'pin': PIN},
                      allow_redirects=False)
        return self.url_open(LISTA).text

    def pedido_en(self, nombre, barriada, hora):
        """Un pedido a domicilio, pagado y listo, de una casa en esa barriada; llegó a las ``hora`` del 11 dic."""
        self.celulares += 1                      # un celular, una persona: cada cliente trae el suyo
        cliente = self.cliente(nombre, telefono=f'6001-{self.celulares:04d}', calle='Calle de prueba 7')
        cliente.write({'dcasa_barriada': barriada, 'dcasa_distrito': 'La Chorrera'})
        _pedido, salida = self.venta(cliente, [(self.sofa, 1)], metodo=self.metodo_envio)
        self.sincronizar()
        entrega = self.entrega_de(salida)
        self.assertEqual(entrega.estado, 'disponible')
        entrega.sudo().disponible_desde = f'2026-12-11 {hora}:00:00'
        return entrega

    def armar(self):
        """Zonas y antigüedades mezcladas (ninguna zona queda junta en el orden en que llegaron)."""
        self.ajustes.modo_ofrecer = 'todos'
        zeta_nuevo = self.pedido_en('Zz cliente zeta nuevo', 'Zeta Norte', '11')
        alfa_nuevo = self.pedido_en('Zz cliente alfa nuevo', 'Alfa Sur', '10')
        zeta_viejo = self.pedido_en('Zz cliente zeta viejo', 'Zeta Norte', '09')
        alfa_viejo = self.pedido_en('Zz cliente alfa viejo', 'Alfa Sur', '08')
        inventado = self.disponible(self.entrega_envio)          # «Barrio Inventado, La Chorrera»
        inventado.sudo().disponible_desde = '2026-12-11 12:00:00'
        sin_zona = self.disponible(self.entrega_flete)           # sin zona: la casa no se sabe
        sin_zona.sudo().disponible_desde = '2026-12-11 07:00:00'   # el más antiguo de todos, y aun así va al final
        return {'zeta_nuevo': zeta_nuevo, 'alfa_nuevo': alfa_nuevo, 'zeta_viejo': zeta_viejo,
                'alfa_viejo': alfa_viejo, 'inventado': inventado, 'sin_zona': sin_zona}

    def posiciones(self, pagina, entregas, claves):
        return [pagina.index(entregas[clave].name) for clave in claves]

    def assertEnOrden(self, pagina, entregas, claves):
        posiciones = self.posiciones(pagina, entregas, claves)
        self.assertEqual(posiciones, sorted(posiciones), f'el orden esperado era {claves}')

    def test_de_fabrica_las_zonas_juntas_y_en_cada_zona_el_mas_antiguo_primero(self):
        entregas = self.armar()
        self.assertEqual(self.ajustes.orden_lista, 'zona_antiguo')
        pagina = self.lista()
        # Zonas por orden alfabético; dentro de cada una, la que más espera arriba; sin zona, al final.
        self.assertEnOrden(pagina, entregas, ['alfa_viejo', 'alfa_nuevo', 'inventado', 'zeta_viejo', 'zeta_nuevo',
                                              'sin_zona'])
        self.assertEqual(entregas['alfa_viejo']._zona_txt(), 'Alfa Sur, La Chorrera')
        self.assertEqual(entregas['sin_zona']._zona_txt(), '')

    def test_lo_que_llevas_sigue_el_mismo_orden(self):
        entregas = self.armar()
        for clave in ('zeta_nuevo', 'alfa_nuevo', 'zeta_viejo'):
            entregas[clave]._tomar(self.luis)
        pagina = self.lista()
        self.assertEnOrden(pagina, entregas, ['alfa_nuevo', 'zeta_viejo', 'zeta_nuevo'])

    def test_las_otras_opciones_siguen_existiendo_y_ordenan_como_siempre(self):
        entregas = self.armar()
        self.ajustes.orden_lista = 'antiguo'
        self.assertEnOrden(self.lista(), entregas, ['sin_zona', 'alfa_viejo', 'zeta_viejo', 'alfa_nuevo', 'zeta_nuevo',
                                                    'inventado'])
        self.ajustes.orden_lista = 'cercania'
        pagina = self.lista()
        self.assertLess(pagina.index(entregas['inventado'].name), pagina.index(entregas['alfa_viejo'].name),
                        'por cercanía: la única con km sale primero')
        self.ajustes.orden_lista = 'lejos'
        pagina = self.lista()
        self.assertLess(pagina.index(entregas['inventado'].name), pagina.index(entregas['alfa_viejo'].name))
        self.ajustes.orden_lista = 'zona_antiguo'
        self.assertEnOrden(self.lista(), entregas, ['alfa_viejo', 'alfa_nuevo', 'inventado', 'zeta_viejo', 'zeta_nuevo',
                                                    'sin_zona'])

    def test_la_zona_no_cambia_por_mayusculas_ni_acentos(self):
        self.ajustes.modo_ofrecer = 'todos'
        a = self.pedido_en('Zz cliente a', 'ÁRBOL', '11')
        b = self.pedido_en('Zz cliente b', 'zeta', '10')
        c = self.pedido_en('Zz cliente c', 'Árbol', '09')
        self.assertEqual(sorted([a, b, c], key=lambda e: e._clave_de_orden('zona_antiguo')), [c, a, b])
