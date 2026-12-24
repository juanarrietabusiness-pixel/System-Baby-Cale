"""Gerencia mueve tarjetas del tablero de entregas (así en el origen, 20 dic 2026), qué se ve en el tablero y por
cuánto tiempo, y la cuenta de chofer de alguien de la tienda. Todo con datos inventados."""
from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import BaseCase, tagged

from ..models import tablero_mover
from ..models.reprogramar import hoy_panama
from ..motor import reglas
from ..motor import tablero as motor
from .test_tablero import TableroComun


@tagged('post_install', '-at_install')
class TestTablaDeMovidas(BaseCase):

    def test_cada_tarjeta_tiene_su_respuesta_para_cada_columna(self):
        columnas = [clave for clave, _n in motor.ETAPAS]
        for origen, estado in motor.MOVIDAS:
            for destino in columnas:
                with self.subTest(origen=origen, estado=estado, destino=destino):
                    movida = motor.movida(origen, estado, destino)
                    if movida['accion']:
                        self.assertIn(movida['accion'], motor.ACCIONES)
                        self.assertTrue(movida['texto'])
                        self.assertIn(movida['pide'], (None, motor.PIDE_CHOFER, motor.PIDE_NOTA,
                                                       motor.PIDE_CONFIRMAR, motor.PIDE_DIA))
                    else:
                        self.assertTrue(movida['motivo'], 'lo que no se puede dice por qué')

    def test_lo_cerrado_no_se_mueve_y_devuelto_solo_desde_en_camino(self):
        for destino, _n in motor.ETAPAS:
            if destino != 'devuelta':
                self.assertIsNone(motor.movida('devuelta', 'devuelta', destino)['accion'])
        # Lo entregado solo se deshace (con nota) a tres columnas (así en el origen, 20 dic 2026).
        for destino in ('por_mandar', 'devuelta'):
            self.assertIsNone(motor.movida('entregada_hoy', 'entregada', destino)['accion'])
        for destino in ('en_camino', 'sin_tomar', 'reprogramar'):
            movida = motor.movida('entregada_hoy', 'entregada', destino)
            self.assertEqual((movida['accion'], movida['pide']), ('deshacer_' + destino, motor.PIDE_NOTA))
        for origen, estado in (('por_mandar', None), ('sin_tomar', 'disponible'), ('reprogramar', 'no_estuvo'),
                               ('reprogramar', 'pendiente')):
            self.assertIsNone(motor.movida(origen, estado, 'devuelta')['accion'])
        self.assertEqual(motor.movida('en_camino', 'tomada', 'devuelta')['pide'], motor.PIDE_NOTA)
        self.assertEqual(motor.movida('en_camino', 'tomada', 'en_camino')['pide'], motor.PIDE_CHOFER)
        self.assertEqual(motor.movida('sin_tomar', 'disponible', 'entregada_hoy')['pide'], motor.PIDE_CONFIRMAR)
        self.assertEqual(motor.movida('sin_tomar', 'disponible', 'sin_tomar')['motivo'], motor.MISMA_COLUMNA)
        self.assertIsNone(motor.movida('sin_tomar', 'disponible', 'inventada')['accion'])
        self.assertIsNone(motor.movida('inventada', 'tomada', 'sin_tomar')['accion'])

    def test_cada_paso_existe_en_las_reglas(self):
        """Lo que hace cada movida es un paso que las reglas ya permiten (con su tipo cuando hace falta)."""
        pasos = {
            'mandar': ('pendiente', 'disponible', None), 'asignar': ('disponible', 'tomada', None),
            'soltar': ('tomada', 'disponible', None), 'reofrecer': ('no_estuvo', 'disponible', None),
            'retirar': ('disponible', 'pendiente', None), 'devolver': ('tomada', 'devuelta', None),
            'entregar': ('disponible', 'entregada', reglas.TIPO_ENTREGA_MANO),
            'reprogramar': ('tomada', 'pendiente', reglas.TIPO_REPROGRAMA),
        }
        for accion, (de, a, tipo) in pasos.items():
            with self.subTest(accion=accion):
                self.assertTrue(reglas.puede_pasar(de, a, tipo=tipo))
        self.assertFalse(reglas.puede_pasar('entregada', 'disponible'))
        self.assertFalse(reglas.puede_pasar('devuelta', 'disponible'))


class MoverComun(TableroComun):

    def setUp(self):
        super().setUp()
        self.ajustes.modo_ofrecer = reglas.MODO_ZONA

    def despachar(self, salida=None):
        salida = salida or self.entrega_envio
        for movimiento in salida.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        salida.move_ids.picked = True
        salida.with_context(skip_backorder=True).button_validate()
        self.assertEqual(salida.state, 'done')

    def mover(self, destino, usuario=None, salida=None):
        self.foto()
        fila = self.fila(salida)
        self.assertTrue(fila, 'la tarjeta está en el tablero')
        return fila.with_user(usuario or self.ger).mover(destino)

    def ventana(self, destino, usuario=None, **valores):
        resultado = self.mover(destino, usuario)
        self.assertFalse(resultado['hecho'])
        self.assertEqual(resultado['accion']['res_model'], 'dcasa.chofer.mover', resultado)
        contexto = resultado['accion']['context']
        Ventana = self.env['dcasa.chofer.mover'].with_user(usuario or self.ger)
        ventana = Ventana.create({'fila_id': contexto['default_fila_id'], 'destino': contexto['default_destino'],
                                  **valores})
        return ventana

    def mandada(self):
        """Mandada al chofer desde el tablero (sin tomar)."""
        resultado = self.mover('sin_tomar')
        self.assertTrue(resultado['hecho'], resultado)
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.estado, 'disponible')
        return entrega

    def ultimo(self, entrega):
        return entrega.evento_ids.sorted('id')[-1]


@tagged('post_install', '-at_install')
class TestMoverTarjetas(MoverComun):

    def test_por_mandar_a_sin_tomar_manda_al_chofer(self):
        self.foto()
        self.assertEqual(self.fila().etapa, 'por_mandar')
        entrega = self.mandada()
        self.assertEqual(self.fila().etapa, 'sin_tomar', 'el tablero se pone al día en el mismo momento')
        manda = entrega.evento_ids.filtered(lambda e: e.tipo == 'manda')
        self.assertEqual((manda.origen, manda.usuario_id), ('gerencia', self.ger))

    def test_a_en_camino_pide_el_chofer_y_queda_en_el_libro(self):
        entrega = self.mandada()
        ventana = self.ventana('en_camino')
        self.assertEqual(ventana.pide, motor.PIDE_CHOFER)
        with self.assertRaisesRegex(UserError, 'Escoge el chofer'):
            ventana.action_mover()
        ventana.chofer_id = self.luis
        aviso = ventana.action_mover()
        self.assertEqual(aviso['tag'], 'display_notification')
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        evento = self.ultimo(entrega)
        self.assertEqual((evento.tipo, evento.origen, evento.usuario_id, evento.chofer_id),
                         ('asigna', 'gerencia', self.ger, self.luis))
        self.assertIn('Movido en el tablero por Gerencia Choferes', evento.nota)
        self.assertEqual(self.fila().etapa, 'en_camino')
        # Otro chofer: dentro de la misma columna (el menú «Mover a…»).
        ventana = self.ventana('en_camino', chofer_id=self.luis.id)
        with self.assertRaisesRegex(UserError, 'ya lleva'):
            ventana.action_mover()
        self.ventana('en_camino', chofer_id=self.mario.id).action_mover()
        self.assertEqual(entrega.chofer_id, self.mario)

    def test_de_en_camino_a_sin_tomar_lo_suelta(self):
        entrega = self.mandada()
        entrega.with_user(self.ger)._asignar(self.luis)
        resultado = self.mover('sin_tomar')
        self.assertTrue(resultado['hecho'])
        self.assertIn('Luis Inventado ya no lleva', resultado['mensaje'])
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False))
        self.assertEqual((self.ultimo(entrega).tipo, self.ultimo(entrega).origen), ('libera', 'gerencia'))

    def test_de_sin_tomar_a_por_mandar_lo_quita_de_los_choferes(self):
        entrega = self.mandada()
        resultado = self.mover('por_mandar')
        self.assertTrue(resultado['hecho'], resultado)
        self.assertEqual(entrega.estado, 'pendiente')
        self.assertFalse(entrega.mandada_el, 'en modo «Zona» no se vuelve a ofrecer solo')
        self.assertEqual((self.ultimo(entrega).tipo, self.ultimo(entrega).usuario_id), ('retira', self.ger))
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        self.foto()
        self.assertEqual(self.fila().etapa, 'por_mandar')

    def test_quitar_de_los_choferes_no_va_en_modo_todos(self):
        entrega = self.mandada()
        self.ajustes.modo_ofrecer = reglas.MODO_TODOS
        with self.assertRaisesRegex(UserError, 'Todos los listos'):
            self.mover('por_mandar')
        self.assertEqual(entrega.estado, 'disponible', 'no cambió nada')

    def test_de_en_camino_a_devuelto_pide_la_nota_y_avisa(self):
        entrega = self.mandada()
        entrega.with_user(self.ger)._asignar(self.luis)
        ventana = self.ventana('devuelta')
        self.assertEqual(ventana.pide, motor.PIDE_NOTA)
        with self.assertRaises(UserError):
            ventana.action_mover()
        self.assertEqual(entrega.estado, 'tomada')
        ventana.nota = 'La clienta no quiso recibir la mesa'
        ventana.action_mover()
        self.assertEqual(entrega.estado, 'devuelta')
        evento = self.ultimo(entrega)
        self.assertEqual((evento.tipo, evento.origen, evento.usuario_id, evento.chofer_id),
                         ('devuelve', 'gerencia', self.ger, self.luis))
        self.assertIn('no quiso recibir', evento.nota)
        self.assertTrue(self.entrega_envio.activity_ids, 'Bodega y Gerencia tienen su aviso para recibirlo')
        self.assertEqual(self.fila().etapa, 'devuelta')

    def test_no_estuvo_vuelve_a_ofrecerse(self):
        entrega = self.mandada()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', 'No abrieron la puerta')
        self.assertEqual(self.mover('sin_tomar')['hecho'], True)
        self.assertEqual((entrega.estado, entrega.intento), ('disponible', 2))
        self.assertEqual(self.ultimo(entrega).tipo, 'reofrece')

    def test_entregado_a_mano_confirma_y_exige_la_salida_validada(self):
        entrega = self.mandada()
        ventana = self.ventana('entregada_hoy')
        self.assertEqual(ventana.pide, motor.PIDE_CONFIRMAR)
        with self.assertRaisesRegex(UserError, 'validar la salida'):
            ventana.action_mover()
        self.assertEqual(entrega.estado, 'disponible')
        self.despachar()
        self.ventana('entregada_hoy', nota='La clienta confirmó por WhatsApp').action_mover()
        self.assertEqual((entrega.estado, entrega.entregada_a_mano_por_id), ('entregada', self.ger))
        evento = self.ultimo(entrega)
        self.assertEqual((evento.tipo, evento.origen, evento.usuario_id), ('entrega_mano', 'gerencia', self.ger))
        self.assertIn('confirmó por WhatsApp', evento.nota)
        self.assertEqual(self.fila().etapa, 'entregada_hoy')

    def test_entregado_a_mano_de_lo_que_nunca_se_mando(self):
        self.despachar()
        self.foto()
        self.assertFalse(self.fila().entrega_id)
        self.ventana('entregada_hoy').action_mover()
        entrega = self.entrega_de(self.entrega_envio)
        self.assertEqual(entrega.estado, 'entregada')
        self.assertEqual([e.tipo for e in entrega.evento_ids], ['ofrece', 'entrega_mano'])

    def test_reprogramar_abre_su_ventana_y_para_hoy_propone_hoy(self):
        resultado = self.mover('reprogramar')
        self.assertEqual(resultado['accion']['res_model'], 'dcasa.chofer.reprogramar')
        self.assertFalse(resultado['accion']['context']['dcasa_reprogramar_hoy'])
        entrega = self.mandada()
        entrega.with_user(self.ger)._reprogramar(self.hoy + timedelta(days=3), 'otro_dia')
        self.foto()
        self.assertEqual(self.fila().etapa, 'reprogramar')
        resultado = self.mover('por_mandar')
        contexto = resultado['accion']['context']
        self.assertTrue(contexto['dcasa_reprogramar_hoy'])
        ventana = self.env['dcasa.chofer.reprogramar'].with_user(self.ger).with_context(contexto).create({})
        self.assertEqual((ventana.fecha, ventana.motivo), (self.hoy, 'otro_dia'))
        ventana.action_reprogramar()
        self.foto()
        self.assertEqual(self.fila().etapa, 'por_mandar')

    def test_lo_imposible_dice_por_que_y_no_cambia_nada(self):
        entrega = self.mandada()
        libro = len(entrega.evento_ids)
        resultado = self.mover('devuelta')
        self.assertEqual((resultado['hecho'], resultado['tipo']), (False, 'warning'))
        self.assertIn('En camino', resultado['mensaje'])
        with self.assertRaisesRegex(UserError, 'En camino'):
            self.fila().with_user(self.ger)._mover_hacer('devuelta')
        self.assertEqual(self.mover('sin_tomar')['mensaje'], motor.MISMA_COLUMNA)
        self.assertEqual((entrega.estado, len(entrega.evento_ids)), ('disponible', libro))
        with self.assertRaisesRegex(UserError, 'no existe'):
            self.fila().with_user(self.ger).mover('inventada')
        # Lo entregado no vuelve a «Por mandar» ni a «Devuelto» (deshacerlo va a otras tres columnas, con nota).
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        for destino in ('por_mandar', 'devuelta'):
            resultado = self.mover(destino)
            self.assertFalse(resultado['hecho'])
            self.assertIn('Gerencia lo deshace', resultado['mensaje'])
        self.assertEqual(entrega.estado, 'entregada')

    def test_la_foto_vieja_no_engana(self):
        """Si la foto dice otra cosa que la entrega (cambió hace un momento), manda la entrega."""
        entrega = self.mandada()
        self.foto()
        fila = self.fila()
        entrega._tomar(self.luis)
        self.env.cr.execute("UPDATE dcasa_chofer_tablero SET etapa = 'sin_tomar' WHERE id = %s", [fila.id])
        fila.invalidate_recordset()
        resultado = fila.with_user(self.ger).mover('sin_tomar')
        self.assertTrue(resultado['hecho'], 'la tarjeta está «En camino» de verdad: soltarla en «sin tomar» la suelta')
        self.assertEqual(entrega.estado, 'disponible')

    def test_mover_nunca_toca_inventario_facturas_ni_pagos(self):
        pedido = self.pedido_envio
        antes = (self.entrega_envio.state, sorted(self.entrega_envio.move_ids.mapped('state')),
                 [(f.state, f.payment_state, f.amount_residual) for f in pedido.invoice_ids],
                 sorted(pedido.order_line.mapped('qty_delivered')))
        entrega = self.mandada()
        self.ventana('en_camino', chofer_id=self.luis.id).action_mover()
        self.mover('sin_tomar')
        self.mover('por_mandar')
        self.mover('reprogramar')
        despues = (self.entrega_envio.state, sorted(self.entrega_envio.move_ids.mapped('state')),
                   [(f.state, f.payment_state, f.amount_residual) for f in pedido.invoice_ids],
                   sorted(pedido.order_line.mapped('qty_delivered')))
        self.assertEqual(antes, despues)
        self.assertEqual(entrega.estado, 'pendiente')


@tagged('post_install', '-at_install')
class TestQuienMueve(MoverComun):

    def test_solo_gerencia_y_administradores(self):
        self.mandada()
        admin = self.env.ref('base.user_admin')
        self.assertTrue(self.Tablero.with_user(admin).mover_opciones()['puede_mover'])
        opciones = self.Tablero.with_user(self.ger).mover_opciones()
        self.assertTrue(opciones['puede_mover'])
        self.assertEqual(opciones['tabla']['sin_tomar:disponible']['en_camino']['pide'], motor.PIDE_CHOFER)
        for usuario in (self.zona, self.jefe_bodega):
            with self.subTest(usuario=usuario.login):
                self.assertEqual(self.Tablero.with_user(usuario).mover_opciones(),
                                 {'puede_mover': False, 'columnas': [], 'tabla': {}})
                with self.assertRaisesRegex(AccessError, 'Gerencia'):
                    self.mover('en_camino', usuario=usuario)
                with self.assertRaises(AccessError):
                    self.fila().with_user(usuario)._mover_hacer('por_mandar')
                with self.assertRaises(AccessError):
                    self.env['dcasa.chofer.mover'].with_user(usuario).create(
                        {'fila_id': self.fila().id, 'destino': 'por_mandar'})
        for usuario in (self.vend, self.sin_rol, self.portal):
            with self.subTest(usuario=usuario.login), self.assertRaises(AccessError):
                self.Tablero.with_user(usuario).mover_opciones()
        self.assertEqual(self.entrega_de(self.entrega_envio).estado, 'disponible', 'nadie cambió nada')

    def test_la_ventana_tambien_revisa_quien(self):
        self.mandada()
        ventana = self.ventana('en_camino', chofer_id=self.luis.id)
        with patch.object(tablero_mover, 'puede_mover', return_value=False), \
                self.assertRaises(AccessError):
            ventana.action_mover()


@tagged('post_install', '-at_install')
class TestCuantoDuraEnElTablero(MoverComun):

    def test_entregado_hoy_sale_al_dia_siguiente_y_queda_en_el_historial(self):
        entrega = self.mandada()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(self.fila().etapa, 'entregada_hoy')
        manana = self.hoy + timedelta(days=1)
        with patch('odoo.addons.dcasa_choferes.models.tablero.hoy_panama', return_value=manana), \
                patch('odoo.addons.dcasa_choferes.models.tablero_mover.hoy_panama', return_value=manana):
            self.assertTrue(self.Tablero._foto_de_otro_dia(), 'la foto quedó de ayer')
            # Aunque la foto se haya tomado hace un segundo, abrir el tablero la limpia.
            self.Tablero._refrescar_si_hace_falta()
            self.assertFalse(self.fila(), '«Entregado hoy» se vacía al cambiar el día de Panamá')
        historial = self.Tablero.with_user(self.ger).action_historial()
        self.assertEqual(historial['res_model'], 'dcasa.chofer.entrega')
        self.assertTrue(historial['context']['search_default_cerradas'])
        filtro = ['|', ('estado', 'in', ('entregada', 'cancelada')), '&', ('estado', '=', 'devuelta'),
                  ('recibida_en_bodega_el', '!=', False)]
        self.assertIn(entrega, self.Entrega.with_user(self.ger).search(filtro), 'nada se borra: está en el historial')
        self.assertTrue(entrega.evento_ids, 'con su libro')

    def test_entregado_otro_dia_no_sale_y_lo_abierto_si(self):
        entrega = self.mandada()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        ayer = entrega.cerrada_el - timedelta(days=1)
        self.env.cr.execute('UPDATE dcasa_chofer_entrega SET cerrada_el = %s WHERE id = %s', [ayer, entrega.id])
        entrega.invalidate_recordset()
        self.foto()
        self.assertFalse(self.fila())
        # Lo abierto se queda hasta que alguien actúe (eso es lo que hay que mover).
        otra = self.mandada_de(self.entrega_flete)
        otra._tomar(self.mario)
        otra._marcar(self.mario, 'no_estuvo', 'No contestaron')
        self.foto()
        self.assertEqual(self.fila(self.entrega_flete).etapa, 'reprogramar')

    def mandada_de(self, salida):
        self.foto()
        self.assertTrue(self.fila(salida).with_user(self.ger).mover('sin_tomar')['hecho'])
        return self.entrega_de(salida)

    def test_lo_devuelto_espera_a_bodega_y_lo_que_ya_no_hace_falta_no_sale(self):
        entrega = self.mandada()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'devuelta', 'No era la dirección')
        self.foto()
        self.assertEqual(self.fila().etapa, 'devuelta')
        entrega.with_user(self.ger)._recibir_en_bodega()
        self.foto()
        self.assertFalse(self.fila(), 'recibido en bodega: sale del tablero')


@tagged('post_install', '-at_install')
class TestLaCuentaDeChoferDeLaTienda(MoverComun):

    def test_entregado_desde_la_cuenta_de_chofer_del_dueno_queda_bien(self):
        """El dueño también tiene su cuenta de chofer (celular y PIN, sin usuario de Odoo): lo que marca desde ahí es
        «Entregado» del chofer, con su nombre, y el tablero lo pone en «Entregado hoy»."""
        dueno = self.env['dcasa.chofer'].create({'name': 'Gerencia Choferes', 'celular': '6000-3333'})
        dueno._guardar_pin('482915')
        entrega = self.mandada()
        entrega._tomar(dueno)
        entrega._marcar(dueno, 'entregada')
        evento = self.ultimo(entrega)
        self.assertEqual((evento.tipo, evento.origen, evento.chofer_id, evento.usuario_id.id),
                         ('entrega', 'chofer', dueno, False))
        self.assertFalse(entrega.entregada_a_mano_por_id, 'no es «a mano»: lo marcó un chofer')
        self.assertEqual(entrega.estado, 'entregada')
        self.assertEqual(hoy_panama(self.env), self.hoy)
        fila = self.fila()
        self.assertEqual((fila.etapa, fila.chofer), ('entregada_hoy', 'Gerencia Choferes'))
        panel = self.Tablero.with_user(self.ger).panel_logistica()
        hoy = next(g for g in panel['grupos'] if g['clave'] == 'entregada_hoy')
        self.assertEqual(hoy['cuenta'], 1)
        self.assertNotIn('a mano', hoy['filas'][0]['detalle'])
