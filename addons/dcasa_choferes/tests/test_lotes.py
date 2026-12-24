"""Viajes por lote, «dejar» un pedido y el tope de pedidos a la vez (docs/CHOFERES.md): tomar varios pedidos juntos
(cada uno con su propio estado y su propio libro), la ruta sugerida de paradas, el chofer que deja un pedido (con su
motivo, y se vuelve a ofrecer con UN solo aviso nuevo) y el tope que pone Gerencia (0 = sin tope: de fábrica). Todo
inventado y sin depender de la hora del día: el reloj se mueve escribiendo ``disponible_desde``."""
from datetime import timedelta
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..models.entrega import EntregaNoDisponible, TopeDePedidos
from ..motor import reglas
from .common import ChoferesComun

CERCANO = ('CLIENTE DE PRUEBA CERCANO', '6000-3001', 'Barrio Cercano', 3, 8.8800, -79.7900)
CERCANO_2 = ('CLIENTE DE PRUEBA CERCANO DOS', '6000-3002', 'Barrio Cercano', 3, 8.8805, -79.7905)
LEJANO = ('CLIENTE DE PRUEBA LEJANO', '6000-3003', 'Zona Lejana', 40, 8.9600, -79.8600)


class LotesComun(ChoferesComun):
    """Cinco pedidos listos: tres con su punto en el mapa a distintas distancias de la tienda, el de siempre
    (``entrega_envio``, a 12,5 km) y uno sin dirección (``entrega_flete``)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def pedido(datos):
            nombre, telefono, zona, km, lat, lon = datos
            Lugar = cls.env['dcasa.envio.lugar']
            lugar = Lugar.search([('name', '=', zona)], limit=1) or Lugar.create(
                {'name': zona, 'dist': 'La Chorrera', 'km': km})
            cliente = cls.cliente(nombre, telefono=telefono, calle='Calle de prueba 9')
            cliente.write({'partner_latitude': lat, 'partner_longitude': lon, 'dcasa_ubic_origen': 'pin',
                           'dcasa_ubic_confirmada': True, 'dcasa_barriada': zona, 'dcasa_distrito': 'La Chorrera',
                           'dcasa_ubic_lugar_id': lugar.id})
            return cls.venta(cliente, [(cls.cama, 1)], metodo=cls.metodo_envio)[1]
        cls.salida_cerca = pedido(CERCANO)
        cls.salida_cerca_2 = pedido(CERCANO_2)
        cls.salida_lejos = pedido(LEJANO)

    def setUp(self):
        super().setUp()
        self.ajustes = self.env.ref('dcasa_choferes.ajustes_choferes')
        self.sincronizar()
        self.cerca = self.entrega_de(self.salida_cerca)
        self.cerca_2 = self.entrega_de(self.salida_cerca_2)
        self.lejos = self.entrega_de(self.salida_lejos)
        self.medio = self.entrega_de(self.entrega_envio)
        self.sin_punto = self.entrega_de(self.entrega_flete)
        self.todas = self.cerca | self.cerca_2 | self.lejos | self.medio | self.sin_punto
        self.assertEqual(set(self.todas.mapped('estado')), {'disponible'})

    def poner_tope(self, tope):
        self.ajustes.with_user(self.ger).write({'max_pedidos_a_la_vez': tope})

    def hace(self, entrega, minutos):
        entrega.sudo().write({'disponible_desde': fields.Datetime.now() - timedelta(minutes=minutos)})

    def avisos(self, salida):
        return salida.message_ids.filtered(lambda m: 'Nadie ha tomado el pedido' in (m.body or ''))


@tagged('post_install', '-at_install')
class TestViajesPorLote(LotesComun):

    def test_tomar_varias_juntas_cada_una_con_su_estado_y_su_libro(self):
        juntas = self.cerca | self.lejos | self.medio
        tomadas, perdidas = juntas._tomar_varias(self.luis)
        self.assertEqual(tomadas, juntas)
        self.assertFalse(perdidas)
        for entrega in juntas:
            with self.subTest(entrega.name):
                self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
                self.assertTrue(entrega.tomada_el)
                self.assertEqual(self.libro(entrega), [('ofrece', False, 'disponible', 'sistema'),
                                                       ('toma', 'disponible', 'tomada', 'chofer')],
                                 'cada pedido con su propio libro, una línea de toma cada uno')
                self.assertEqual(entrega.evento_ids[-1].nota, 'Tomó 3 pedidos a la vez.')
                self.assertEqual(entrega.evento_ids[-1].chofer_id, self.luis)
        # Los que no marcó siguen disponibles y sin tocar.
        for entrega in self.cerca_2 | self.sin_punto:
            self.assertEqual((entrega.estado, len(entrega.evento_ids)), ('disponible', 1))

    def test_cada_pedido_se_marca_aparte(self):
        """El viaje no junta nada: entregar uno no cierra los demás ni su libro."""
        juntas = self.cerca | self.lejos
        juntas._tomar_varias(self.luis)
        self.cerca._marcar(self.luis, 'entregada')
        self.lejos._marcar(self.luis, 'no_estuvo', nota='No contestaron')
        self.assertEqual((self.cerca.estado, self.lejos.estado), ('entregada', 'no_estuvo'))
        self.assertEqual(self.libro(self.cerca)[-1], ('entrega', 'tomada', 'entregada', 'chofer'))
        self.assertEqual(self.libro(self.lejos)[-1], ('no_estuvo', 'tomada', 'no_estuvo', 'chofer'))

    def test_uno_solo_marcado_no_dice_que_tomo_varios(self):
        tomadas, perdidas = self.cerca._tomar_varias(self.luis)
        self.assertEqual((tomadas, perdidas), (self.cerca, self.Entrega))
        self.assertFalse(self.cerca.evento_ids[-1].nota)

    def test_lo_que_otro_chofer_gano_no_frena_a_las_demas(self):
        self.cerca._tomar(self.mario)
        tomadas, perdidas = (self.cerca | self.lejos)._tomar_varias(self.luis)
        self.assertEqual(tomadas, self.lejos)
        self.assertEqual(perdidas, self.cerca)
        self.assertEqual((self.cerca.chofer_id, self.lejos.chofer_id), (self.mario, self.luis))
        self.assertEqual(len(self.cerca.evento_ids), 2, 'a la de Mario no se le agregó nada')

    def test_si_otro_chofer_las_gano_todas_avisa_y_no_toma_nada(self):
        self.cerca._tomar(self.mario)
        with self.assertRaises(EntregaNoDisponible):
            self.cerca._tomar_varias(self.luis)
        self.assertEqual(self.cerca.chofer_id, self.mario)

    def test_lo_cancelado_no_se_toma_y_se_cierra(self):
        self.entrega_flete.action_cancel()
        tomadas, perdidas = (self.sin_punto | self.cerca)._tomar_varias(self.luis)
        self.assertEqual(tomadas, self.cerca)
        self.assertEqual(self.sin_punto.estado, 'cancelada')
        self.assertFalse(perdidas - self.sin_punto)

    def test_una_cuenta_suspendida_no_toma(self):
        self.luis.with_user(self.ger).action_suspender()
        with self.assertRaises(AccessError):
            (self.cerca | self.lejos)._tomar_varias(self.luis)
        self.assertEqual({self.cerca.estado, self.lejos.estado}, {'disponible'})

    def test_la_toma_de_a_una_sigue_igual(self):
        self.cerca._tomar(self.luis)
        self.assertEqual(self.libro(self.cerca)[-1], ('toma', 'disponible', 'tomada', 'chofer'))
        self.assertFalse(self.cerca.evento_ids[-1].nota)
        with self.assertRaises(EntregaNoDisponible):
            self.cerca._tomar(self.mario)

    # -- la ruta sugerida ---------------------------------------------------------------------------------------------

    def test_la_ruta_sugerida_va_de_lo_mas_cerca_a_lo_mas_lejos_y_lo_que_no_tiene_punto_al_final(self):
        todas = self.todas
        todas._tomar_varias(self.luis)
        # Mezcladas a propósito: sale cerca, cerca, medio, lejos y, sin punto en el mapa, al final.
        revuelta = self.lejos | self.sin_punto | self.cerca_2 | self.medio | self.cerca
        orden = revuelta._ruta_sugerida()
        self.assertEqual(orden, self.cerca | self.cerca_2 | self.medio | self.lejos | self.sin_punto)
        self.assertEqual(list(orden.ids), [self.cerca.id, self.cerca_2.id, self.medio.id, self.lejos.id,
                                           self.sin_punto.id])

    def test_la_ruta_no_cambia_nada_ni_agrega_libro(self):
        self.todas._tomar_varias(self.luis)
        antes = [(e.estado, e.chofer_id.id, len(e.evento_ids), e.write_date) for e in self.todas]
        self.todas._ruta_sugerida()
        self.assertEqual([(e.estado, e.chofer_id.id, len(e.evento_ids), e.write_date) for e in self.todas], antes)

    def test_una_casa_escrita_a_mano_no_tiene_punto_y_va_al_final(self):
        self.cliente_envio.write({'dcasa_ubic_origen': 'escrita'})
        orden = (self.medio | self.lejos | self.cerca)._ruta_sugerida()
        self.assertEqual(orden, self.cerca | self.lejos | self.medio)

    def test_sin_ningun_punto_va_por_cercania_y_zona(self):
        sin = (self.medio | self.lejos | self.cerca)
        for entrega in sin:
            entrega._destino().write({'dcasa_ubic_origen': 'escrita'})
        self.assertEqual(sin._ruta_sugerida(), self.cerca | self.medio | self.lejos, 'por los km de cada zona')

    def test_la_ruta_de_nada_es_nada(self):
        self.assertFalse(self.Entrega._ruta_sugerida())


@tagged('post_install', '-at_install')
class TestDejarUnPedido(LotesComun):

    def test_deja_el_pedido_y_vuelve_a_disponible_con_su_motivo_en_el_libro(self):
        self.cerca._tomar(self.luis)
        self.assertTrue(self.cerca._dejar(self.luis, '  Se me dañó\nel carro '))
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id), ('disponible', self.Entrega.chofer_id))
        linea = self.cerca.evento_ids[-1]
        self.assertEqual((linea.tipo, linea.de_estado, linea.a_estado, linea.origen),
                         ('libera', 'tomada', 'disponible', 'chofer'))
        self.assertEqual(linea.chofer_id, self.luis, 'queda con el nombre de quien lo dejó')
        self.assertFalse(linea.usuario_id, 'no lo hizo nadie del panel')
        self.assertEqual(linea.nota, 'El chofer lo dejó. Motivo: Se me dañó el carro')
        self.assertFalse(self.cerca.tomada_el)
        self.assertEqual(self.cerca.intento, 1, 'dejarlo no es un intento nuevo: nadie falló')
        self.assertEqual(self.libro(self.cerca), [('ofrece', False, 'disponible', 'sistema'),
                                                  ('toma', 'disponible', 'tomada', 'chofer'),
                                                  ('libera', 'tomada', 'disponible', 'chofer')])

    def test_sin_motivo_no_deja_nada(self):
        self.cerca._tomar(self.luis)
        for malo in ('', '   ', 'ab', None):
            with self.subTest(malo=malo):
                with self.assertRaises(UserError) as error:
                    self.cerca._dejar(self.luis, malo)
                self.assertNotIsInstance(error.exception, EntregaNoDisponible)
                self.assertEqual(error.exception.args[0], reglas.MENSAJE_MOTIVO)
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id), ('tomada', self.luis))
        self.assertEqual(len(self.cerca.evento_ids), 2)

    def test_el_motivo_se_recorta_a_su_largo(self):
        self.cerca._tomar(self.luis)
        self.cerca._dejar(self.luis, 'x' * 900)
        self.assertEqual(self.cerca.evento_ids[-1].nota, 'El chofer lo dejó. Motivo: ' + 'x' * reglas.MAX_MOTIVO)

    def test_solo_lo_deja_quien_lo_lleva(self):
        self.cerca._tomar(self.luis)
        with self.assertRaises(EntregaNoDisponible):
            self.cerca._dejar(self.mario, 'No es mío pero lo dejo')
        self.assertEqual((self.cerca.estado, self.cerca.chofer_id), ('tomada', self.luis))
        with self.assertRaises(EntregaNoDisponible):
            self.lejos._dejar(self.luis, 'Ni lo tomé')           # disponible, no es suyo
        self.assertEqual(self.lejos.estado, 'disponible')

    def test_dejarlo_dos_veces_no_repite_nada(self):
        self.cerca._tomar(self.luis)
        self.cerca._dejar(self.luis, 'Se me dañó el carro')
        lineas = len(self.cerca.evento_ids)
        with self.assertRaises(EntregaNoDisponible):
            self.cerca._dejar(self.luis, 'Se me dañó el carro')
        self.assertEqual(len(self.cerca.evento_ids), lineas)

    def test_lo_que_ya_cerro_no_se_deja(self):
        self.cerca._tomar(self.luis)
        self.cerca._marcar(self.luis, 'entregada')
        with self.assertRaises(EntregaNoDisponible):
            self.cerca._dejar(self.luis, 'Ya no lo quiero')
        self.assertEqual(self.cerca.estado, 'entregada')

    def test_si_se_cancelo_no_resucita_como_disponible(self):
        self.cerca._tomar(self.luis)
        self.salida_cerca.action_cancel()
        try:        # sin ``assertRaises``: este deshace lo que pasó adentro, y aquí lo que cuenta es que se cerró
            self.cerca._dejar(self.luis, 'Se me dañó el carro')
        except EntregaNoDisponible:
            pass
        else:
            self.fail('debió avisar que ya no hace falta')
        self.assertEqual(self.cerca.estado, 'cancelada')

    def test_una_cuenta_suspendida_no_deja(self):
        self.cerca._tomar(self.luis)
        self.luis.with_user(self.ger).action_suspender()
        self.env.invalidate_all()
        with self.assertRaises(UserError):          # la cuenta no está activa (AccessError) o ya no lo lleva
            self.cerca._dejar(self.luis, 'Se me dañó el carro')

    def test_pasa_por_soltar_una_sola_vez_como_cualquier_oferta_nueva(self):
        """El mismo camino de «Soltar» del panel: así lo que se cuelga de una oferta nueva (el aviso a Bodega, los
        avisos a los choferes) corre una sola vez."""
        self.cerca._tomar(self.luis)
        original = type(self.cerca)._soltar
        with patch.object(type(self.cerca), '_soltar', autospec=True, side_effect=original) as soltar:
            self.cerca._dejar(self.luis, 'Se me dañó el carro')
        self.assertEqual(soltar.call_count, 1)
        self.assertEqual(soltar.call_args.kwargs['origen'], 'chofer')
        # Y el nombre de las piezas de las que cuelgan otros agentes sigue siendo el mismo.
        for metodo in ('_crear_de', '_transicion', '_soltar', '_reofrecer'):
            self.assertTrue(callable(getattr(self.Entrega, metodo)), metodo)

    def test_otro_chofer_la_puede_tomar_y_gerencia_asignar(self):
        self.cerca._tomar(self.luis)
        self.cerca._dejar(self.luis, 'Se me dañó el carro')
        self.cerca._tomar(self.mario)
        self.assertEqual(self.cerca.chofer_id, self.mario)
        self.lejos._tomar(self.luis)
        self.lejos._dejar(self.luis, 'Se me dañó el carro')
        self.lejos.with_user(self.zona)._asignar(self.mario)
        self.assertEqual(self.lejos.chofer_id, self.mario)

    def test_dejarlo_no_mueve_inventario_ni_dinero(self):
        self.cerca._tomar(self.luis)
        contar = lambda: (self.env['stock.move'].search_count([]), self.env['account.move'].search_count([]),   # noqa: E731
                          self.env['account.payment'].search_count([]), self.salida_cerca.state)
        antes = contar()
        self.cerca._dejar(self.luis, 'Se me dañó el carro')
        self.assertEqual(contar(), antes)

    def test_al_dejarlo_deja_de_ver_la_direccion_y_se_libera_su_cupo(self):
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        with self.assertRaises(TopeDePedidos):
            self.lejos._tomar(self.luis)
        self.cerca._dejar(self.luis, 'Se me dañó el carro')
        self.lejos._tomar(self.luis)
        self.assertEqual(self.lejos.chofer_id, self.luis)

    # -- «un solo aviso nuevo» por oferta -------------------------------------------------------------------------

    def test_al_dejarlo_se_vuelve_a_ofrecer_con_un_solo_aviso_nuevo(self):
        entrega = self.cerca
        self.hace(entrega, 60)
        self.assertEqual(entrega.sudo()._avisar_sin_tomar(), entrega, 'primera oferta: avisó')
        self.assertEqual(len(self.avisos(self.salida_cerca)), 1)
        entrega._tomar(self.luis)
        entrega._dejar(self.luis, 'Se me dañó el carro')            # oferta nueva
        self.assertEqual(entrega.estado, 'disponible')
        self.assertFalse(entrega.sin_tomar_avisada_el, 'la oferta nueva empieza sin aviso')
        self.assertFalse(self.Entrega._avisar_sin_tomar(), 'recién la dejaron: nadie ha tenido tiempo')
        self.hace(entrega, 60)
        self.assertEqual(self.Entrega._avisar_sin_tomar(), entrega, 'pasados los minutos, UN aviso nuevo')
        self.assertEqual(len(self.avisos(self.salida_cerca)), 2)
        self.hace(entrega, 600)
        for _vez in range(3):
            self.assertFalse(self.Entrega._avisar_sin_tomar())
            self.Entrega._cron_sincronizar()
        self.assertEqual(len(self.avisos(self.salida_cerca)), 2, 'una sola vez en esa oferta')

    def test_dejarlo_dos_veces_no_ofrece_dos_veces(self):
        entrega = self.cerca
        entrega._tomar(self.luis)
        entrega._dejar(self.luis, 'Se me dañó el carro')
        desde = entrega.disponible_desde
        ofertas = len(entrega.evento_ids)
        with self.assertRaises(EntregaNoDisponible):
            entrega._dejar(self.luis, 'Se me dañó el carro')
        self.assertEqual((entrega.disponible_desde, len(entrega.evento_ids)), (desde, ofertas))


@tagged('post_install', '-at_install')
class TestTopeDePedidosALaVez(LotesComun):

    def test_de_fabrica_no_hay_tope_y_nadie_se_frena(self):
        self.assertEqual(self.ajustes.max_pedidos_a_la_vez, 0)
        self.assertEqual(self.env['dcasa.chofer.ajustes']._tope_pedidos_vigente(), 0)
        tomadas, perdidas = self.todas._tomar_varias(self.luis)
        self.assertEqual((tomadas, len(perdidas)), (self.todas, 0))
        self.assertEqual(self.Entrega._lleva_ahora(self.luis), 5)

    def consultas_al(self, accion):
        """Todo lo que se le pide a la base de datos mientras corre ``accion``."""
        consultas, original = [], type(self.env.cr).execute

        def espiar(cr, query, *args, **kwargs):
            consultas.append(str(query))
            return original(cr, query, *args, **kwargs)
        with patch.object(type(self.env.cr), 'execute', espiar):
            accion()
        return consultas

    def apartan_la_ficha(self, consultas):
        """Los ``UPDATE`` de la ficha del chofer que no cambian nada (el candado de verdad: ver ``_exigir_cupo``)."""
        return [q for q in consultas if q.startswith('UPDATE dcasa_chofer SET id = id')]

    def test_sin_tope_no_se_aparta_la_ficha_del_chofer(self):
        """Sin tope no hace falta el candado: ni se mira."""
        self.assertFalse(self.apartan_la_ficha(self.consultas_al(lambda: self.cerca._tomar(self.luis))))

    def test_con_tope_se_aparta_la_ficha_del_chofer_para_que_dos_toques_no_se_pasen(self):
        self.poner_tope(3)
        consultas = self.consultas_al(lambda: self.cerca._tomar(self.luis))
        self.assertTrue(self.apartan_la_ficha(consultas), 'la segunda petición espera a la primera y cuenta bien')

    def test_el_candado_del_tope_es_un_update_no_un_select_for_update(self):
        """Odoo corre en REPEATABLE READ: con ``SELECT … FOR UPDATE`` la segunda petición despertaba con la «foto» de
        antes de lo que la primera tomó y las dos pasaban del tope (medido con dos conexiones: 2 pedidos con tope 1).
        Solo un ``UPDATE`` de la fila le da a la segunda un «could not serialize access» y Odoo la repite con una foto
        nueva."""
        self.poner_tope(3)
        consultas = self.consultas_al(lambda: self.cerca._tomar(self.luis))
        self.assertFalse([q for q in consultas if 'FOR UPDATE' in q and 'dcasa_chofer ' in q])
        self.assertTrue(self.apartan_la_ficha(consultas))

    def test_al_llegar_al_tope_dice_claro_y_no_toma_el_siguiente(self):
        self.poner_tope(2)
        self.cerca._tomar(self.luis)
        self.cerca_2._tomar(self.luis)
        with self.assertRaises(TopeDePedidos) as error:
            self.lejos._tomar(self.luis)
        self.assertEqual(error.exception.args[0], 'Ya llevas 2 pedidos y lo más que se puede llevar a la vez son 2. '
                                                  'Entrega o deja uno para poder tomar otro.')
        self.assertEqual((self.lejos.estado, len(self.lejos.evento_ids)), ('disponible', 1))

    def test_el_tope_es_de_cada_chofer(self):
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        self.lejos._tomar(self.mario)           # Mario lleva cero: la suya no cuenta contra Luis
        with self.assertRaises(TopeDePedidos):
            self.medio._tomar(self.luis)
        with self.assertRaises(TopeDePedidos):
            self.medio._tomar(self.mario)

    def test_lo_que_ya_cerro_no_cuenta_para_el_tope(self):
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        self.cerca._marcar(self.luis, 'entregada')
        self.lejos._tomar(self.luis)
        self.lejos._marcar(self.luis, 'no_estuvo', nota='No contestaron')
        self.medio._tomar(self.luis)
        self.assertEqual(self.medio.chofer_id, self.luis)

    def test_varios_juntos_caben_o_no_se_toma_ninguno(self):
        self.poner_tope(2)
        with self.assertRaises(TopeDePedidos) as error:
            (self.cerca | self.cerca_2 | self.lejos)._tomar_varias(self.luis)
        self.assertIn('Marcaste 3 pedidos, pero solo puedes tomar 2 pedidos más: llevas 0 de 2 a la vez',
                      error.exception.args[0])
        for entrega in self.cerca | self.cerca_2 | self.lejos:
            self.assertEqual((entrega.estado, len(entrega.evento_ids)), ('disponible', 1), 'ninguno se tomó')
        self.cerca._tomar(self.luis)
        with self.assertRaises(TopeDePedidos) as error:
            (self.cerca_2 | self.lejos)._tomar_varias(self.luis)
        self.assertIn('solo puedes tomar 1 pedido más: llevas 1 de 2', error.exception.args[0])
        self.assertEqual((self.cerca_2.estado, self.lejos.estado), ('disponible', 'disponible'))
        tomadas, _perdidas = self.cerca_2._tomar_varias(self.luis)
        self.assertEqual(tomadas, self.cerca_2)

    def test_justo_en_el_tope_si_cabe(self):
        self.poner_tope(3)
        tomadas, _perdidas = (self.cerca | self.cerca_2 | self.lejos)._tomar_varias(self.luis)
        self.assertEqual(len(tomadas), 3)
        with self.assertRaises(TopeDePedidos):
            self.medio._tomar(self.luis)

    def test_gerencia_y_la_zona_pueden_asignar_aunque_este_en_el_tope(self):
        """El tope frena lo que el chofer toma por su cuenta; asignar es una decisión de una persona del panel."""
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        self.lejos.with_user(self.ger)._asignar(self.luis)
        self.medio.with_user(self.zona)._asignar(self.luis)
        self.assertEqual(self.Entrega._lleva_ahora(self.luis), 3)
        with self.assertRaises(TopeDePedidos):
            self.cerca_2._tomar(self.luis)
        self.cerca._marcar(self.luis, 'entregada')       # y siguen pudiendo cerrar lo que llevan
        self.assertEqual(self.cerca.estado, 'entregada')

    def test_si_bajan_el_tope_no_se_le_quita_nada_al_chofer(self):
        self.cerca._tomar(self.luis)
        self.cerca_2._tomar(self.luis)
        self.lejos._tomar(self.luis)
        self.poner_tope(2)
        with self.assertRaises(TopeDePedidos) as error:
            self.medio._tomar(self.luis)
        self.assertIn('Ya llevas 3 pedidos y lo más que se puede llevar a la vez son 2', error.exception.args[0])
        self.assertEqual(self.Entrega._lleva_ahora(self.luis), 3)

    def test_cero_vuelve_a_quitar_el_tope(self):
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        with self.assertRaises(TopeDePedidos):
            self.lejos._tomar(self.luis)
        self.poner_tope(0)
        self.lejos._tomar(self.luis)
        self.assertEqual(self.lejos.chofer_id, self.luis)

    def test_un_ajuste_que_no_sirve_cuenta_como_sin_tope(self):
        self.ajustes.sudo().unlink()
        self.assertEqual(self.env['dcasa.chofer.ajustes']._tope_pedidos_vigente(), 0)
        tomadas, _perdidas = self.todas._tomar_varias(self.luis)
        self.assertEqual(len(tomadas), 5)

    def test_el_mensaje_del_tope_no_lleva_dinero_ni_datos_del_cliente(self):
        self.poner_tope(1)
        self.cerca._tomar(self.luis)
        with self.assertRaises(TopeDePedidos) as error:
            self.medio._tomar(self.luis)
        texto = error.exception.args[0]
        for prohibido in ('$', 'CLIENTE', '6000-', 'Calle de prueba', self.pedido_envio.name):
            self.assertNotIn(prohibido, texto)


@tagged('post_install', '-at_install')
class TestAjustesDelTope(ChoferesComun):

    def setUp(self):
        super().setUp()
        self.ajustes = self.env.ref('dcasa_choferes.ajustes_choferes')

    def test_de_fabrica_es_cero_sin_tope(self):
        self.assertEqual(self.ajustes.max_pedidos_a_la_vez, 0)
        self.assertEqual(reglas.TOPE_PEDIDOS_DE_FABRICA, 0)

    def test_gerencia_y_administradores_lo_cambian_y_queda_su_rastro(self):
        self.ajustes.with_user(self.ger).write({'max_pedidos_a_la_vez': 4})
        self.assertEqual(self.env['dcasa.chofer.ajustes']._tope_pedidos_vigente(), 4)
        self.env.flush_all()
        self.env.cr.precommit.run()
        rastro = self.ajustes.message_ids.tracking_value_ids
        self.assertIn('max_pedidos_a_la_vez', rastro.field_id.mapped('name'), 'quién y cuándo lo cambió')
        self.ajustes.with_user(self.env.ref('base.user_admin')).write({'max_pedidos_a_la_vez': 0})
        self.assertEqual(self.ajustes.max_pedidos_a_la_vez, 0)

    def test_nadie_mas_lo_cambia(self):
        for usuario in (self.zona, self.vend, self.bodeguero, self.sin_rol, self.portal):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.ajustes.with_user(usuario).write({'max_pedidos_a_la_vez': 1})
        self.assertEqual(self.ajustes.max_pedidos_a_la_vez, 0)

    def test_el_tope_va_de_cero_al_maximo(self):
        for malo in (-1, reglas.MAX_TOPE_PEDIDOS + 1):
            with self.subTest(malo=malo), mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), \
                    self.env.cr.savepoint():
                self.ajustes.sudo().write({'max_pedidos_a_la_vez': malo})
        for bueno in (0, 1, reglas.MAX_TOPE_PEDIDOS):
            self.ajustes.sudo().write({'max_pedidos_a_la_vez': bueno})
            self.assertEqual(self.ajustes.max_pedidos_a_la_vez, bueno)

    def test_la_pantalla_trae_el_campo_y_lo_explica(self):
        vista = self.env['dcasa.chofer.ajustes'].with_user(self.ger).get_view(view_type='form')
        self.assertIn('max_pedidos_a_la_vez', vista['arch'])
        self.assertIn('sin tope', vista['arch'])

    def test_la_guia_lo_explica_para_gerencia(self):
        from odoo.addons.dcasa_guia.models import guia as G
        tareas = {t['id']: t for t in G.cargar_catalogo()['tareas']}
        tarea = tareas['choferes-tope-de-pedidos']
        self.assertEqual(tarea['destino'], {'menu': 'dcasa_choferes.menu_envios_choferes_ajustes'})
        self.assertNotIn('$', ' '.join((tarea['titulo'], tarea['logras'], tarea.get('nota', ''))))
        if 'dcasa.guia' not in self.env:
            self.skipTest('dcasa_guia no está instalado en esta base')
        Guia = self.env['dcasa.guia']
        self.assertIn('choferes-tope-de-pedidos',
                      {t['id'] for t in Guia.with_user(self.ger).buscar('pedidos a la vez')})
        self.assertNotIn('choferes-tope-de-pedidos',
                         {t['id'] for t in Guia.with_user(self.vend).buscar('pedidos a la vez')},
                         'el tope es de Gerencia')
