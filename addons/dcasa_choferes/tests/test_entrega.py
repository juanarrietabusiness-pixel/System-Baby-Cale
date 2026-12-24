"""Las entregas de los choferes: cuándo un pedido queda disponible, que dos choferes no tomen el mismo, cómo sale un
viaje, el libro que nadie edita, «se devolvió» (avisa y no mueve nada), quién asigna y qué ve cada quien en el
panel."""
import base64
import io

from PIL import Image
from psycopg2 import IntegrityError

from odoo import Command
from odoo.addons.dcasa_choferes.models.entrega import EntregaNoDisponible
from odoo.addons.dcasa_ubicacion.motor import casa
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..motor import reglas
from .common import ChoferesComun


def foto_con_gps():
    """Un JPEG de verdad con el GPS escondido en su EXIF (como el de un teléfono)."""
    imagen = Image.new('RGB', (64, 48), (200, 40, 40))
    exif = Image.Exif()
    exif[0x010F] = 'Marca de prueba'
    exif[0x8825] = {1: 'N', 2: (8.0, 54.0, 4.32), 3: 'W', 4: (79.0, 48.0, 4.68)}          # el GPS
    salida = io.BytesIO()
    imagen.save(salida, 'JPEG', exif=exif.tobytes())
    return salida.getvalue()


@tagged('post_install', '-at_install')
class TestCuandoQuedaDisponible(ChoferesComun):

    def test_solo_sale_lo_que_esta_listo_pagado_completo_y_va_a_domicilio(self):
        self.sincronizar()
        self.assertEqual(self.entrega_de(self.entrega_envio).estado, 'disponible', 'envío con método, pagada, lista')
        self.assertEqual(self.entrega_de(self.entrega_flete).estado, 'disponible', 'envío por la línea de flete')
        self.assertFalse(self.entrega_de(self.entrega_retiro), 'retira en tienda: no hay a dónde llevarla')
        self.assertFalse(self.entrega_de(self.entrega_sin), 'ni envío ni retiro: no se adivina')
        self.assertEqual(self.libro(self.entrega_de(self.entrega_envio)), [('ofrece', False, 'disponible', 'sistema')])

    def test_un_abono_no_basta_y_al_completar_el_pago_aparece(self):
        pedido, salida = self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio, pago=0.6)
        self.sincronizar()
        self.assertFalse(self.entrega_de(salida), 'con un abono todavía no sale (así en el origen)')
        factura = pedido.invoice_ids
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids).create({})._create_payments()
        self.sincronizar()
        self.assertEqual(self.entrega_de(salida).estado, 'disponible', 'ya pagada completa')

    def test_sin_pago_o_sin_todo_apartado_tampoco(self):
        _sin_pago, sin_pago = self.venta(self.cliente_envio, [(self.mesa, 1)], metodo=self.metodo_envio, pago=0)
        # Un producto con 1 en bodega y nada apartado: se puede vender 99 (lo apartado para otros sí no se vende).
        escaso = self.producto('Zzbanco de prueba', 'ZZT-BANCO-8', unidades=1)
        _parcial, parcial = self.venta(self.cliente_envio, [(escaso, 99)], metodo=self.metodo_envio)
        self.sincronizar()
        self.assertFalse(self.entrega_de(sin_pago))
        self.assertFalse(self.entrega_de(parcial), 'falta mercancía en bodega: la salida no está lista')

    def test_sincronizar_dos_veces_no_repite_nada(self):
        self.sincronizar()
        antes = self.Entrega.search([])
        self.sincronizar()
        self.assertEqual(self.Entrega.search([]), antes)
        for entrega in antes:
            self.assertEqual(len(entrega.evento_ids), 1)
        # Si otro proceso la creó a la vez, queda una sola y no se anota dos veces.
        salida = self.entrega_envio
        with mute_logger('odoo.sql_db'):
            otra = self.Entrega._crear_de(salida)
        self.assertEqual(otra, self.entrega_de(salida))
        self.assertEqual(len(otra.evento_ids), 1)

    def test_si_la_salida_deja_de_estar_lista_vuelve_a_esperar(self):
        entrega = self.disponible()
        self.entrega_envio.do_unreserve()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'pendiente')
        self.assertEqual(self.libro(entrega)[-1], ('espera', 'disponible', 'pendiente', 'sistema'))
        self.entrega_envio.action_assign()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'disponible')
        self.assertEqual(self.libro(entrega)[-1], ('ofrece', 'pendiente', 'disponible', 'sistema'))

    def test_bodega_puede_despachar_sin_chofer(self):
        self.ajustes.listo_en_bodega = False     # como era antes del 19 dic 2026 (test_logistica.py: lo de ahora)
        entrega = self.disponible()
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.assertIn('Bodega la despachó sin chofer', entrega.evento_ids[-1].nota)
        # Nadie la puede tomar ya.
        with self.assertRaises(EntregaNoDisponible):
            entrega._tomar(self.luis)

    def test_lo_que_ya_lleva_un_chofer_no_se_cierra_cuando_bodega_valida_la_salida(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.despachar(self.entrega_envio)
        self.sincronizar()
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis), 'sigue en la calle')
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual(entrega.estado, 'entregada')

    def test_si_se_cancela_la_salida_ya_no_hace_falta_aunque_la_llevara_un_chofer(self):
        entrega = self.disponible()
        otra = self.disponible(self.entrega_flete)
        otra._tomar(self.mario)
        self.entrega_envio.action_cancel()
        self.entrega_flete.action_cancel()
        self.sincronizar()
        self.assertEqual(entrega.estado, 'cancelada')
        self.assertEqual((otra.estado, otra.chofer_id), ('cancelada', self.mario), 'él sabe por qué se le fue')
        self.assertEqual(self.libro(otra)[-1], ('cancela', 'tomada', 'cancelada', 'sistema'))

    def test_una_disponible_con_la_salida_ya_cancelada_no_se_toma(self):
        entrega = self.disponible()
        self.entrega_envio.action_cancel()      # la lista del chofer todavía no se enteraba
        try:
            entrega._tomar(self.luis)
        except EntregaNoDisponible:
            pass        # (sin assertRaises: él deshace lo hecho y aquí se quiere ver que la entrega se cerró)
        else:
            self.fail('no debió dejar tomar una salida cancelada')
        self.assertEqual(entrega.estado, 'cancelada')
        self.assertEqual(self.libro(entrega)[-1], ('cancela', 'disponible', 'cancelada', 'sistema'))

    def test_la_sincronia_no_corre_mas_de_una_vez_por_minuto(self):
        self.assertTrue(self.Entrega._sincronizar_si_hace_falta())
        self.assertFalse(self.Entrega._sincronizar_si_hace_falta(), 'la segunda, un segundo después, no')
        self.assertTrue(self.Entrega._sincronizar_si_hace_falta(cada=0))
        self.Entrega._cron_sincronizar()

    def despachar(self, salida):
        for movimiento in salida.move_ids:
            movimiento.quantity = movimiento.product_uom_qty
        salida.move_ids.picked = True
        salida.with_context(skip_backorder=True).button_validate()
        self.assertEqual(salida.state, 'done')


@tagged('post_install', '-at_install')
class TestLoQueVeElChofer(ChoferesComun):

    def test_antes_de_tomarla_solo_zona_kilometros_y_que_lleva(self):
        vista = self.disponible()._vista_disponible()
        # «peaje» y «ruta_zona» (23 dic 2026) son de la ZONA (el catálogo de lugares), no de la clienta:
        # test_rediseno.py.
        self.assertEqual(set(vista), {'codigo', 'numero', 'zona', 'km', 'productos', 'fecha', 'llego', 'piezas',
                                      'peaje', 'ruta_zona'})
        self.assertEqual((vista['peaje'], vista['ruta_zona']), (False, ''))
        self.assertEqual(vista['zona'], 'Barrio Inventado, La Chorrera')
        self.assertEqual(vista['km'], '12,5 km')
        self.assertRegex(vista['numero'], r'^ENT-\d{5}$')
        self.assertEqual({(p['cantidad'], p['nombre']) for p in vista['productos']},
                         {('2', 'ZZCAMA DE PRUEBA'), ('1', 'ZZMESA DE PRUEBA')})
        texto = str(vista)
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        for privado in ('Calle de prueba', '6000-0001', '60000001', 'Rosa', 'portón', 'waze', 'google', '6000-9999'):
            self.assertNotIn(privado, texto)

    def test_la_fecha_prometida_solo_si_alguien_la_prometio(self):
        entrega = self.disponible()
        self.assertEqual(entrega._vista_disponible()['fecha'], '')
        self.pedido_envio.commitment_date = '2026-12-20 15:00:00'
        self.assertEqual(entrega._vista_disponible()['fecha'], '20/12/2026')

    def test_sin_zona_ni_punto_dice_zona_por_confirmar_en_vez_de_inventar(self):
        vista = self.disponible(self.entrega_flete)._vista_disponible()
        self.assertEqual((vista['zona'], vista['km']), ('', ''))

    def test_al_tomarla_ve_adonde_ir_y_a_quien_avisar_pero_nunca_dinero_ni_venta(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        vista = entrega._vista_tomada()
        self.assertEqual(vista['cliente'], 'CLIENTE', 'solo el nombre de pila')
        self.assertIn('Calle de prueba 1', vista['direccion'])
        self.assertEqual(vista['referencia'], 'Casa verde de portón negro')
        self.assertEqual(vista['recibe'], 'Rosa, su mamá')
        self.assertEqual(vista['telefono'], '6000-0001')
        self.assertEqual(vista['telefono_tel'], '60000001')
        self.assertTrue(vista['waze'].startswith('https://waze.com/ul?ll='))
        self.assertTrue(vista['google'].startswith('https://www.google.com/maps/dir/'))
        self.assertTrue(vista['tiene_punto'] and vista['confiable'])
        self.assertTrue(vista['avisar_llegue'].startswith('https://api.whatsapp.com/send?phone=50760000001'))
        self.assertIn('+507 6000-9999', vista['respaldo'])
        self.assertTrue(vista['respaldo_whatsapp'].startswith('https://api.whatsapp.com/send?phone=50760009999'))
        self.assertLessEqual(set(vista), set(reglas.CLAVES_TOMADA))
        texto = str(vista)
        for que, centinela in self.sentinelas_de_dinero_y_venta().items():
            self.assertNotIn(centinela, texto, que)
        # El mensaje de «avisar que llegué» tampoco lleva el número de la venta.
        self.assertNotIn(self.pedido_envio.name, vista['avisar_llegue'])

    def test_un_pedido_sin_direccion_no_rompe_la_pagina(self):
        entrega = self.disponible(self.entrega_flete)
        entrega._tomar(self.luis)
        vista = entrega._vista_tomada()
        self.assertFalse(vista['tiene_punto'])
        self.assertEqual(vista['waze'], '')
        self.assertEqual(vista['avisar_llegue'], '', 'sin celular, no hay WhatsApp')

    def test_lo_que_cerro_no_trae_direccion_ni_telefono(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        vista = entrega._vista_historial()
        self.assertEqual(set(vista), {'codigo', 'numero', 'zona', 'estado', 'estado_texto', 'cuando'})
        self.assertEqual(vista['estado_texto'], 'Entregada')
        self.assertNotIn('Calle de prueba', str(vista))
        self.assertNotIn('6000', str(vista))


@tagged('post_install', '-at_install')
class TestTomarYCerrar(ChoferesComun):

    def test_toma_una_sola_persona(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertTrue(entrega.tomada_el)
        with self.assertRaises(EntregaNoDisponible) as error:
            entrega._tomar(self.mario)
        self.assertIn('Ya la tomó otro chofer', str(error.exception))
        self.assertEqual(entrega.chofer_id, self.luis)
        self.assertEqual([t[0] for t in self.libro(entrega)], ['ofrece', 'toma'])

    def test_toma_atomica_aunque_el_registro_se_haya_leido_antes(self):
        """Dos conexiones a la vez: la segunda ya leyó «disponible», pero el UPDATE compara y cambia en un solo paso."""
        entrega = self.disponible()
        self.assertEqual(entrega.estado, 'disponible')           # lo que la segunda conexión tiene en su caché
        self.env.cr.execute(
            "UPDATE dcasa_chofer_entrega SET estado = 'tomada', chofer_id = %s WHERE id = %s",
            [self.mario.id, entrega.id])                          # la primera conexión ya la tomó
        with self.assertRaises(EntregaNoDisponible):
            entrega._tomar(self.luis)
        entrega.invalidate_recordset()
        self.assertEqual(entrega.chofer_id, self.mario)
        self.assertEqual([t[0] for t in self.libro(entrega)], ['ofrece'], 'la segunda no dejó nada en el libro')

    def test_un_chofer_suspendido_o_archivado_no_toma_nada(self):
        entrega = self.disponible()
        self.mario.sudo().write({'estado': 'suspendido'})
        with self.assertRaises(AccessError):
            entrega._tomar(self.mario)
        self.mario.sudo().write({'estado': 'activo', 'active': False})
        with self.assertRaises(AccessError):
            entrega._tomar(self.mario)
        self.assertEqual(entrega.estado, 'disponible')

    def test_entregada_con_nota_y_foto_opcionales(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        self.assertEqual((entrega.estado, entrega.chofer_id), ('entregada', self.luis))
        self.assertTrue(entrega.cerrada_el)
        self.assertEqual(self.libro(entrega)[-1], ('entrega', 'tomada', 'entregada', 'chofer'))
        self.assertFalse(entrega.evento_ids[-1].nota)
        self.assertFalse(entrega.evento_ids[-1].foto)
        otra = self.disponible(self.entrega_flete)
        otra._tomar(self.luis)
        otra._marcar(self.luis, 'entregada', nota='  Lo recibió\nRosa  ', foto=foto_con_gps())
        evento = otra.evento_ids[-1]
        self.assertEqual(evento.nota, 'Lo recibió Rosa')
        self.assertTrue(evento.foto)
        guardada = Image.open(io.BytesIO(base64.b64decode(evento.foto)))
        self.assertEqual(guardada.format, 'JPEG')
        self.assertFalse(dict(guardada.getexif()), 'la foto no conserva el GPS ni nada del EXIF')
        self.assertFalse(guardada.info.get('exif'))

    def test_la_venta_queda_con_una_nota_de_como_salio(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada', nota='Todo bien')
        notas = ' '.join(self.pedido_envio.message_ids.mapped('body'))
        self.assertIn(entrega.name, notas)
        self.assertIn('Entregado por Luis Inventado', notas)
        self.assertIn('Todo bien', notas)

    def test_no_estuvo_y_se_devolvio_piden_decir_que_paso(self):
        for resultado in ('no_estuvo', 'devuelta'):
            entrega = self.disponible(self.entrega_envio if resultado == 'no_estuvo' else self.entrega_flete)
            entrega._tomar(self.luis)
            for nota in ('', '   ', 'ab'):
                with self.subTest(resultado=resultado, nota=nota), self.assertRaises(UserError):
                    entrega._marcar(self.luis, resultado, nota=nota)
            self.assertEqual(entrega.estado, 'tomada', 'sin nota no se cierra')
            entrega._marcar(self.luis, resultado, nota='No contestaron el teléfono')
            self.assertEqual(entrega.estado, resultado)

    def test_un_resultado_inventado_no_cierra_nada(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        for malo in ('cancelada', 'tomada', 'disponible', '', None, 'entregada; DROP'):
            with self.subTest(malo), self.assertRaises(UserError):
                entrega._marcar(self.luis, malo, nota='nota válida')
        self.assertEqual(entrega.estado, 'tomada')

    def test_una_foto_que_no_sirve_no_cambia_nada(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        with self.assertRaises(casa.FotoInvalida):
            entrega._marcar(self.luis, 'entregada', foto=b'esto no es una foto')
        self.assertEqual(entrega.estado, 'tomada')
        self.assertEqual(len(entrega.evento_ids), 2)

    def test_solo_marca_quien_la_lleva_y_una_sola_vez(self):
        entrega = self.disponible()
        with self.assertRaises(EntregaNoDisponible):
            entrega._marcar(self.luis, 'entregada')        # nadie la tomó
        entrega._tomar(self.luis)
        with self.assertRaises(EntregaNoDisponible):
            entrega._marcar(self.mario, 'entregada')       # es de Luis
        self.assertEqual(entrega.estado, 'tomada')
        entrega._marcar(self.luis, 'entregada')
        antes = len(entrega.evento_ids)
        with self.assertRaises(EntregaNoDisponible):
            entrega._marcar(self.luis, 'no_estuvo', nota='cambié de idea')
        with self.assertRaises(EntregaNoDisponible):
            entrega._marcar(self.luis, 'entregada')        # el doble toque no repite nada
        self.assertEqual((entrega.estado, len(entrega.evento_ids)), ('entregada', antes))

    def test_se_devolvio_avisa_a_bodega_y_gerencia_y_no_mueve_inventario_ni_dinero(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        factura = self.pedido_envio.invoice_ids
        antes = {
            'movimientos': self.env['stock.move'].search_count([]),
            'asientos': self.env['account.move'].search_count([]),
            'pagos': self.env['account.payment'].search_count([]),
            'cama': self.existencia(self.cama), 'mesa': self.existencia(self.mesa),
            'residual': factura.amount_residual, 'total': factura.amount_total, 'estado_factura': factura.payment_state,
            'salida': self.entrega_envio.state, 'venta': self.pedido_envio.amount_total,
            'cuentas': self.env['account.move.line'].search_count([]),
        }
        entrega._marcar(self.luis, 'devuelta', nota='La clienta se mudó <b>y</b> no recibe')
        self.assertEqual(entrega.estado, 'devuelta')
        self.assertEqual(self.libro(entrega)[-1], ('devuelve', 'tomada', 'devuelta', 'chofer'))
        despues = {
            'movimientos': self.env['stock.move'].search_count([]),
            'asientos': self.env['account.move'].search_count([]),
            'pagos': self.env['account.payment'].search_count([]),
            'cama': self.existencia(self.cama), 'mesa': self.existencia(self.mesa),
            'residual': factura.amount_residual, 'total': factura.amount_total, 'estado_factura': factura.payment_state,
            'salida': self.entrega_envio.state, 'venta': self.pedido_envio.amount_total,
            'cuentas': self.env['account.move.line'].search_count([]),
        }
        self.assertEqual(despues, antes, 'ni inventario ni dinero se tocaron')
        # El aviso: un mensaje en la salida, con su bandeja para Gerencia y la jefatura de Inventario, y una tarea
        # cada una.
        salida = self.entrega_envio
        aviso = salida.message_ids.filtered(lambda m: 'se devolvió' in (m.body or ''))
        self.assertTrue(aviso, 'hay un mensaje en la salida')
        self.assertIn(self.ger.partner_id, aviso[0].partner_ids)
        self.assertNotIn('<b>y</b>', aviso[0].body, 'la nota del chofer va escapada')
        tareas = salida.activity_ids.filtered(lambda a: 'devolvió' in (a.summary or ''))
        self.assertIn(self.ger, tareas.user_id)
        self.assertNotIn(self.vend, tareas.user_id, 'una vendedora no es Bodega ni Gerencia')

    def test_no_estuvo_no_avisa_a_bodega_porque_nada_volvio(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', nota='Nadie abrió')
        self.assertFalse(self.entrega_envio.activity_ids.filtered(lambda a: 'devolvió' in (a.summary or '')))


@tagged('post_install', '-at_install')
class TestAsignarYSoltar(ChoferesComun):

    def test_gerencia_y_la_zona_asignan_y_sueltan(self):
        entrega = self.disponible()
        entrega.with_user(self.ger).action_asignar()           # abre la ventana
        asistente = self.env['dcasa.chofer.asignar'].with_user(self.ger).with_context(
            default_entrega_id=entrega.id).create({'chofer_id': self.luis.id, 'nota': 'Vive cerca'})
        self.assertEqual(asistente.action_asignar(), {'type': 'ir.actions.act_window_close'})
        self.assertEqual((entrega.estado, entrega.chofer_id), ('tomada', self.luis))
        self.assertEqual(self.libro(entrega)[-1], ('asigna', 'disponible', 'tomada', 'gerencia'))
        self.assertEqual((entrega.evento_ids[-1].usuario_id, entrega.evento_ids[-1].nota), (self.ger, 'Vive cerca'))
        # Quien reparte se la pasa a otro.
        zona = self.env['dcasa.chofer.asignar'].with_user(self.zona).with_context(
            default_entrega_id=entrega.id).create({'chofer_id': self.mario.id})
        zona.action_asignar()
        self.assertEqual(entrega.chofer_id, self.mario)
        self.assertEqual(self.libro(entrega)[-1], ('asigna', 'tomada', 'tomada', 'zona'))
        self.assertEqual(entrega.evento_ids[-1].chofer_id, self.mario)
        # Y la suelta.
        entrega.with_user(self.zona).action_liberar()
        self.assertEqual((entrega.estado, entrega.chofer_id.id), ('disponible', False))
        self.assertFalse(entrega.tomada_el)
        self.assertEqual(self.libro(entrega)[-1], ('libera', 'tomada', 'disponible', 'zona'))

    def test_una_vendedora_bodega_o_un_portal_no_asignan(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        for usuario in (self.vend, self.vend_solo_suyo, self.bodeguero, self.portal, self.sin_rol):
            with self.subTest(usuario.login):
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).action_asignar()
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).action_liberar()
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario)._asignar(self.mario)
                with self.assertRaises(AccessError):
                    self.env['dcasa.chofer.asignar'].with_user(usuario).create({
                        'entrega_id': entrega.id, 'chofer_id': self.mario.id})
        self.assertEqual(entrega.chofer_id, self.luis)

    def test_no_se_asigna_a_un_chofer_suspendido_ni_dos_veces_al_mismo(self):
        entrega = self.disponible()
        self.mario.sudo().write({'estado': 'suspendido'})
        with self.assertRaises(UserError):
            entrega.with_user(self.ger)._asignar(self.mario)
        entrega.with_user(self.ger)._asignar(self.luis)
        with self.assertRaises(UserError):
            entrega.with_user(self.ger)._asignar(self.luis)

    def test_no_se_asigna_lo_que_ya_cerro(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'entregada')
        with self.assertRaises(UserError):
            entrega.with_user(self.ger)._asignar(self.mario)
        with self.assertRaises(EntregaNoDisponible):
            entrega.with_user(self.ger).action_liberar()
        self.assertEqual(entrega.estado, 'entregada')

    def test_tras_un_no_estuvo_gerencia_decide_si_vuelve_a_ofrecerla(self):
        entrega = self.disponible()
        entrega._tomar(self.luis)
        entrega._marcar(self.luis, 'no_estuvo', nota='Nadie abrió')
        self.assertEqual(entrega.intento, 1)
        for usuario in (self.vend, self.bodeguero, self.portal):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                entrega.with_user(usuario).action_reofrecer()
        entrega.with_user(self.zona).action_reofrecer()
        self.assertEqual((entrega.estado, entrega.intento, entrega.chofer_id.id), ('disponible', 2, False))
        self.assertFalse(entrega.cerrada_el)
        self.assertEqual(self.libro(entrega)[-1], ('reofrece', 'no_estuvo', 'disponible', 'zona'))
        # Una entregada o devuelta no se vuelve a ofrecer por este camino.
        otra = self.disponible(self.entrega_flete)
        otra._tomar(self.luis)
        otra._marcar(self.luis, 'devuelta', nota='Se devolvió completa')
        with self.assertRaises(EntregaNoDisponible):
            otra.with_user(self.ger).action_reofrecer()


@tagged('post_install', '-at_install')
class TestElLibroYLosPermisos(ChoferesComun):

    def test_nadie_escribe_el_estado_ni_el_chofer_ni_el_libro_a_mano(self):
        entrega = self.disponible()
        for usuario in (self.ger, self.zona, self.vend, self.bodeguero, self.portal):
            with self.subTest(usuario.login):
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).write({'estado': 'entregada'})
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).write({'chofer_id': self.luis.id})
                with self.assertRaises(AccessError):
                    entrega.with_user(usuario).unlink()
                with self.assertRaises(AccessError):
                    self.env['dcasa.chofer.entrega'].with_user(usuario).create({
                        'picking_id': self.entrega_retiro.id, 'order_id': self.pedido_retiro.id,
                        'company_id': self.env.company.id})
                with self.assertRaises(AccessError):
                    self.Evento.with_user(usuario).create({
                        'entrega_id': entrega.id, 'tipo': 'toma', 'origen': 'gerencia'})
        self.assertEqual(entrega.estado, 'disponible')

    def test_el_libro_no_se_edita_ni_se_borra_ni_con_sudo(self):
        entrega = self.disponible()
        evento = entrega.evento_ids[0]
        with self.assertRaises(UserError):
            evento.write({'nota': 'cambiada'})
        with self.assertRaises(UserError):
            evento.unlink()
        with self.assertRaises(UserError):
            evento.sudo().write({'tipo': 'toma'})
        with self.assertRaises(UserError):
            evento.sudo().unlink()
        self.assertIsNone(evento.nota or None)

    def test_el_estado_solo_cambia_por_los_pasos_permitidos(self):
        entrega = self.disponible()
        with self.assertRaises(UserError):
            entrega._transicion('entregada', 'disponible', tipo='entrega', origen='chofer')
        with self.assertRaises(UserError):
            entrega._transicion('devuelta', 'disponible', tipo='devuelve', origen='chofer')
        self.assertEqual(entrega.estado, 'disponible')

    def test_una_salida_y_un_codigo_una_sola_vez(self):
        entrega = self.disponible()
        self.assertGreaterEqual(len(entrega.codigo), 8)
        otra = self.disponible(self.entrega_flete)
        self.assertNotEqual(entrega.codigo, otra.codigo)
        codigos = self.Entrega.search([]).mapped('codigo')
        self.assertEqual(len(codigos), len(set(codigos)))
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            otra.sudo().codigo = entrega.codigo
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.Entrega.sudo().create({'picking_id': self.entrega_envio.id, 'order_id': self.pedido_envio.id,
                                        'company_id': self.env.company.id})

    def test_quien_ve_las_entregas_en_el_panel(self):
        self.sincronizar()
        todas = self.Entrega.search([])
        self.assertGreaterEqual(len(todas), 2)
        for usuario in (self.ger, self.zona, self.bodeguero):
            with self.subTest(usuario.login):
                self.assertEqual(self.Entrega.with_user(usuario).search([]), todas)
        for usuario in (self.portal, self.sin_rol):
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.Entrega.with_user(usuario).search([])
            with self.subTest(usuario.login), self.assertRaises(AccessError):
                self.Evento.with_user(usuario).search([])

    def test_la_vendedora_de_solo_lo_suyo_ve_las_entregas_de_sus_ventas(self):
        self.sincronizar()
        self.pedido_envio.user_id = self.vend_solo_suyo
        self.pedido_flete.user_id = self.ger
        mias = self.Entrega.with_user(self.vend_solo_suyo).search([])
        self.assertEqual(mias.picking_id, self.entrega_envio)
        self.assertEqual(self.Evento.with_user(self.vend_solo_suyo).search([]).entrega_id, mias)
        with self.assertRaises(AccessError):
            self.Entrega.with_user(self.vend_solo_suyo).browse(self.entrega_de(self.entrega_flete).id).read(['name'])
        # Quien reparte, Gerencia y Caja ven todas.
        caja = self.env['res.users'].create({'name': 'Caja Choferes', 'login': 'caja_choferes', 'group_ids': [
            Command.set([self.env.ref('base.group_user').id, self.env.ref('dcasa_base.group_caja').id])]})
        for usuario in (self.zona, self.ger, caja):
            self.assertEqual(len(self.Entrega.with_user(usuario).search([])), len(self.Entrega.search([])),
                             usuario.login)

    def test_el_boton_actualizar_pone_al_dia_y_exige_poder_leer(self):
        accion = self.Entrega.with_user(self.ger).action_actualizar()
        self.assertEqual(accion, {'type': 'ir.actions.client', 'tag': 'reload'})
        self.assertTrue(self.entrega_de(self.entrega_envio))
        with self.assertRaises(AccessError):
            self.Entrega.with_user(self.portal).action_actualizar()
