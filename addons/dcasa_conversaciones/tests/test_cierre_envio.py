"""El envío siempre en la cotización, el envío por agencia y el pago con tarjeta (pedido del jefe, 2026-12-04, con las
decisiones del dueño del 2026-12-08), de punta a punta en Odoo (``herramientas_cierre_envio.py``):

* La cotización lleva siempre el envío: el que ya se eligió en la conversación se suma solo (al cotizar, al dar el
  enlace, los datos de transferencia, la tarjeta, la fecha de pago y el último aviso) y, sin él, ningún total.
* ``envio_por_agencia`` (3.5): al interior, lo que cobra el motorizado por llevarlo a la agencia va como el envío.
* ``pagar_con_tarjeta``: el enlace del portal de SU cotización, solo con una pasarela de tarjeta activa.
* Brian y MCP: ver y cambiar el envío por agencia (sensible) y poner el envío de un lugar fuera de la calculadora.
* 1.8: un comprobante por validar frena el último aviso y la cancelación.

La agencia, los lugares, los montos y los nombres son de prueba (inventados)."""
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.dcasa_envios.motor.texto import dinero
from odoo.tests import tagged

from ..models.ajustes import ENVIO_AGENCIA_MONTO, ENVIO_AGENCIA_NOMBRE
from ..models.herramientas_cierre_envio import envio_dicho
from ..models.sale_origen import hoy_en_panama
from .test_cierre_venta import CierreCase
from .test_pago_yappy import ENLACE

AGENCIA = 'Agencia Inventada'
TARJETA = 'odoo.addons.dcasa_conversaciones.models.herramientas_cierre_envio.BrianHerramientasCierreEnvio.' \
          '_j_tarjeta_disponible'


class CierreEnvioCase(CierreCase):

    def setUp(self):
        super().setUp()
        self.ajustes.write({'envio_agencia_nombre': AGENCIA, 'envio_agencia_monto': 3.0})

    def agencia(self, destino='Pueblo Simulado', **argumentos):
        return self.salida('envio_por_agencia', dict(argumentos, destino=destino))

    def tarjeta(self, **argumentos):
        return self.salida('pagar_con_tarjeta', argumentos)

    def brian(self, usuario, nombre, argumentos=None):
        return self.env['brian.herramientas'].with_user(usuario).ejecutar(nombre, argumentos or {})

    def poner_envio(self, usuario, **argumentos):
        """poner_envio_en_cotizacion es sensible (cambia lo que paga la clienta): la propuesta y su confirmación."""
        propuesta = self.brian(usuario, 'poner_envio_en_cotizacion', argumentos)
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        return propuesta, self.env['brian.herramientas'].with_user(usuario).confirmar(propuesta['accion_id'])

    @staticmethod
    def envio_de(orden):
        return orden.order_line.filtered(lambda linea: linea.is_delivery and not linea.dcasa_promocion_envio_id)


@tagged('post_install', '-at_install')
class TestEnvioSiempreEnLaCotizacion(CierreEnvioCase):

    def test_de_fabrica_la_agencia_es_la_del_conocimiento(self):
        self.assertEqual((ENVIO_AGENCIA_NOMBRE, ENVIO_AGENCIA_MONTO), ('Ferguson', 2.5))
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form')
        for campo in ('envio_agencia_nombre', 'envio_agencia_monto'):
            self.assertIn(f'name="{campo}"', vista.arch)
            self.assertTrue(self.ajustes._fields[campo].tracking, 'cada cambio queda en el historial')

    def test_cotizar_suma_el_envio_que_ya_se_dio_sin_preguntar(self):
        self.envio_a(self.costa)          # primero el precio del envío, todavía sin cotización
        datos = self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.costa)
        self.assertTrue(datos['cotizacion']['envio'])
        self.assertIn('Costa Inventada', datos['resumen_para_el_cliente'])
        self.assertIn('pregunta_para_confirmar', datos, 'con el envío, que confirme antes de cobrar')
        self.assertNotIn(ENLACE, json.dumps(datos))
        self.assertEqual(self.pedir_pago()['total'], datos['cotizacion']['total'])
        self.assertIn('se sumó solo', datos['instruccion'])
        self.assertIn('no le preguntes si lo sumas', datos['instruccion'])
        respaldo = datos['respaldo_envio']
        self.assertEqual(respaldo['total'], round(orden.amount_total, 2), 'para la guardia del Worker')
        self.assertTrue(any('Costa Inventada' in lugar['nombres'] for lugar in respaldo['lugares']))
        self.assertTrue(self.avisos('🚚'))

    def test_sin_saber_a_donde_va_ninguna_da_un_total(self):
        datos = self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.assertNotIn('pago', datos)
        self.assertIn('todavía no lleva el envío', datos['instruccion'])
        self.assertIn('envio_por_agencia', datos['instruccion'])
        for nombre in ('enlace_de_pago', 'pagar_con_tarjeta'):
            with self.subTest(herramienta=nombre):
                sin = self.salida(nombre, {})
                self.assertEqual(sin['estado'], 'sin_envio')
                self.assertNotIn('$', json.dumps(sin))
                self.assertIn(nombre, sin['instruccion'], 'que vuelva a llamar con el envío')
        self.assertEqual(self.anotar(dias=5)['estado'], 'sin_envio')
        self.assertFalse(orden.dcasa_fecha_pago_acordada)
        self.assertFalse(self.conv.recordatorio_pago_en)

    def test_lo_ultimo_que_se_decidio_es_lo_que_cuenta(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.envio_a(self.costa)
        self.envio(lugar='pruebaxx zzz')      # después preguntó por otro lugar, que no está
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'sin_envio')
        self.assertFalse(self.envio_de(orden))
        # Otra conversación no le presta su envío.
        otra = self.conversacion(nombre='Otra', id_externo='50769990077')
        self.envio_a(self.costa, conv=otra)
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'sin_envio')
        # Con los envíos apagados, ni el que ya se dio.
        self.envio_a(self.costa)
        self.ajustes.cotizar_envios = False
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'sin_envio')
        self.ajustes.cotizar_envios = True
        datos = self.salida('enlace_de_pago', {})
        self.assertEqual(datos['estado'], 'falta_confirmar', 'recién sumado: primero el resumen con el envío')
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.costa)
        self.assertIn('Costa Inventada', datos['resumen_para_el_cliente'])
        self.assertTrue(datos['respaldo_envio']['lugares'])

    def test_la_fecha_de_pago_suma_el_envio_que_ya_se_dio(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.envio_a(self.costa)
        datos = self.anotar(dias=5)
        self.assertEqual(datos['estado'], 'anotada')
        self.assertTrue(self.envio_de(orden))
        self.assertEqual(datos['total_texto'], dinero(orden.amount_total), 'ese día, productos más envío')
        self.assertIn(datos['total_texto'], datos['frase_para_el_cliente'])


@tagged('post_install', '-at_install')
class TestEnvioPorAgencia(CierreEnvioCase):

    def test_las_dos_herramientas_estan_publicadas_para_juan_y_no_son_sensibles(self):
        catalogo = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        todas = self.env['brian.herramientas']._todas()
        for nombre in ('juan_envio_por_agencia', 'juan_pagar_con_tarjeta'):
            self.assertIn(nombre, catalogo)
            self.assertNotEqual(catalogo[nombre]['nivel'], 'sensible')
            # Como el guardián de dcasa_brian: la descripción sola (el catálogo le suma los ejemplos).
            self.assertLess(len(todas[nombre]['descripcion']), 260)
        self.assertNotIn('cambiar_envio_por_agencia', catalogo)

    def test_sin_cotizacion_se_anota_y_al_cotizar_se_suma(self):
        datos = self.agencia(destino='Pueblo Simulado, casa 45')
        self.assertEqual((datos['estado'], datos['sumado']), ('anotado', False))
        self.assertEqual(datos['agencia'], {'nombre': AGENCIA, 'destino': 'Pueblo Simulado', 'monto': 3.0,
                                            'monto_texto': '$3'})
        frase = datos['frase_para_el_cliente']
        for dato in (AGENCIA, '$3', 'la paga usted al retirarlo'):
            self.assertIn(dato, frase)
        self.assertNotIn('pasar_a_vendedora', datos['instruccion'], 'no pasa a una persona por esto')
        (lugar,) = datos['respaldo_envio']['lugares']
        self.assertIn(AGENCIA, lugar['nombres'])
        self.assertEqual(lugar['normal'], 3.0)
        cotizada = self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        envio = self.envio_de(orden)
        self.assertEqual((envio.price_unit, envio.dcasa_envio_agencia), (3.0, AGENCIA))
        self.assertIn('Pueblo Simulado', envio.name)
        self.assertNotIn('casa 45', envio.name, 'nunca la dirección exacta')
        self.assertFalse(orden.order_line.filtered('dcasa_promocion_envio_id'), 'la promoción es de la tabla')
        self.assertEqual(self.pedir_pago()['enlace'], ENLACE)
        self.assertIn(AGENCIA, json.dumps(cotizada['respaldo_envio'], ensure_ascii=False))

    def test_con_la_cotizacion_lo_suma_con_el_resumen_y_el_pago(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        datos = self.agencia()
        self.assertEqual((datos['estado'], datos['sumado'], datos['ya_estaba']), ('sumado', True, False))
        self.assertEqual(datos['cotizacion']['numero'], orden.name)
        self.assertIn(AGENCIA, datos['resumen_para_el_cliente'])
        self.assertEqual(self.pedir_pago()['total'], datos['cotizacion']['total'])
        self.assertEqual(datos['respaldo_envio']['total'], round(orden.amount_total, 2))
        self.assertTrue(self.avisos('🚚'))
        otra_vez = self.agencia()
        self.assertTrue(otra_vez['ya_estaba'])
        self.assertEqual(len(self.envio_de(orden)), 1)
        # Un lugar de la tabla después la reemplaza (lo último que se decidió).
        self.sumar(self.costa)
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.costa)
        self.assertFalse(orden.order_line.filtered('dcasa_envio_agencia'))

    def test_apagado_no_da_ninguna_cifra_y_pasa_a_una_persona(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        for apagado in ({'envio_agencia_monto': 0.0}, {'envio_agencia_nombre': False, 'envio_agencia_monto': 3.0}):
            with self.subTest(ajustes=apagado):
                self.ajustes.write(apagado)
                datos = self.agencia()
                self.assertEqual((datos['estado'], datos['sumado']), ('apagado', False))
                self.assertNotIn('$', json.dumps(datos))
                self.assertIn('pasar_a_vendedora', datos['instruccion'])
                self.assertFalse(self.envio_de(self.ordenes()))

    def test_el_envio_que_puso_una_persona_no_se_cambia(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        _propuesta, hecho = self.poner_envio(self.vendedora, cotizacion=orden.name, monto=9, lugar='Pueblo Lejano')
        self.assertTrue(hecho['ok'], hecho)
        datos = self.agencia()
        self.assertEqual((datos['estado'], datos['motivo']), ('no_sumado', 'ajeno'))
        self.assertEqual(self.envio_de(orden).price_unit, 9.0)

    def test_sin_destino_pide_la_ciudad(self):
        self.assertIn('ciudad o pueblo', self.error('envio_por_agencia', {'destino': '  , '}))


@tagged('post_install', '-at_install')
class TestPagarConTarjeta(CierreEnvioCase):

    def test_sin_pasarela_de_tarjeta_la_invita_a_la_tienda_en_linea(self):
        orden = self.pedido_completo()
        self.assertFalse(self.env['brian.herramientas']._j_tarjeta_disponible(orden),
                         'en esta base no hay ninguna pasarela de tarjeta activa')
        datos = self.tarjeta()
        self.assertEqual(datos['estado'], 'sin_tarjeta')
        self.assertNotIn('enlace', datos)
        for palabra in ('tienda en línea', 'enlace_de_pago', 'transferencia'):
            self.assertIn(palabra, datos['instruccion'])
        self.assertTrue(self.conv.recordatorio_pago_en, 'el recordatorio de Yappy sigue: no se le dio otro enlace')

    def test_con_pasarela_el_enlace_de_su_cotizacion_con_su_llave(self):
        orden = self.pedido_completo()
        self.assertTrue(self.conv.recordatorio_pago_en)
        orden.sudo().write({'require_signature': True, 'prepayment_percent': 0.5})
        with patch(TARJETA, return_value=True):
            datos = self.tarjeta()
        self.assertEqual(datos['estado'], 'listo')
        enlace = datos['enlace']
        self.assertTrue(enlace.startswith(orden.get_base_url().rstrip('/') + f'/my/orders/{orden.id}'), enlace)
        self.assertIn(f'access_token={orden.access_token}', enlace)
        self.assertTrue(orden.access_token)
        self.assertEqual((orden.require_payment, orden.prepayment_percent, orden.require_signature),
                         (True, 1.0, False), 'se paga entera, sin firma y sin abono')
        self.assertEqual((datos['cotizacion'], datos['total']), (orden.name, round(orden.amount_total, 2)))
        self.assertIs(datos['envio_incluido'], True)
        for dato in (enlace, datos['total_texto'], orden.name):
            self.assertIn(dato, datos['frase_para_el_cliente'])
        self.assertIn('nunca le digas que está pagado', datos['instruccion'])
        self.assertIn('no escribas otro', datos['instruccion'])
        self.assertFalse(self.conv.recordatorio_pago_en, 'sin el recordatorio de Yappy encima')
        self.assertTrue(self.avisos('💳'))

    def test_sin_cotizacion_o_ya_confirmada(self):
        with patch(TARJETA, return_value=True):
            self.assertEqual(self.tarjeta()['estado'], 'sin_cotizacion')
            orden = self.pedido_completo()
            orden.sudo().action_confirm()
            datos = self.tarjeta()
        self.assertEqual(datos['estado'], 'ya_pago')
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        self.assertNotIn('enlace', datos)

    def test_con_el_envio_recien_sumado_trae_el_resumen(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.envio_a(self.costa)
        with patch(TARJETA, return_value=True):
            datos = self.tarjeta()
            self.assertEqual(self.pedir_pago('pagar_con_tarjeta')['estado'], 'listo')
        self.assertEqual(datos['estado'], 'falta_confirmar')
        self.assertIn('Costa Inventada', datos['resumen_para_el_cliente'])
        self.assertTrue(datos['respaldo_envio']['lugares'])


@tagged('post_install', '-at_install')
class TestEnvioPorBrian(CierreEnvioCase):

    def test_ver_el_envio_por_agencia_es_de_ventas(self):
        visto = self.brian(self.vendedora, 'ver_envio_por_agencia')
        self.assertTrue(visto['ok'], visto)
        self.assertEqual((visto['datos']['activo'], visto['datos']['agencia'], visto['datos']['monto_del_motorizado']),
                         (True, AGENCIA, 3.0))
        self.assertNotIn('ver_envio_por_agencia', {h['name'] for h in self.env['brian.herramientas'].with_user(
            self.interno).catalogo()})
        self.ajustes.envio_agencia_monto = 0
        self.assertIs(self.brian(self.gerente, 'ver_envio_por_agencia')['datos']['activo'], False)

    def test_cambiar_el_envio_por_agencia_pide_confirmacion_y_queda_en_el_historial(self):
        catalogo = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        self.assertEqual(catalogo['cambiar_envio_por_agencia']['nivel'], 'sensible')
        self.assertNotIn('cambiar_envio_por_agencia', {h['name'] for h in self.env['brian.herramientas'].with_user(
            self.vendedora).catalogo()}, 'lo cambia Gerencia')
        self.assertFalse(self.brian(self.vendedora, 'cambiar_envio_por_agencia', {'monto': 4})['ok'])
        propuesta = self.brian(self.gerente, 'cambiar_envio_por_agencia', {'monto': 4})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn(f'Ahora: {AGENCIA}, $3\n', propuesta['resumen'])
        self.assertIn(f'Nuevo: {AGENCIA}, $4\n', propuesta['resumen'])
        self.assertEqual(self.ajustes.envio_agencia_monto, 3.0, 'sin confirmar, no cambia nada')
        hecho = self.env['brian.herramientas'].with_user(self.gerente).confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.ajustes.envio_agencia_monto, 4.0)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'cambiar_envio_por_agencia'))
        self.assertTrue(self.ajustes.message_ids.filtered(lambda m: 'envío por agencia' in (m.body or '')))
        for malo in ({'monto': -1}, {'monto': 'mucho'}, {'monto': True}, {'agencia': 'x' * 61}, {}):
            with self.subTest(argumentos=malo):
                resultado = self.brian(self.gerente, 'cambiar_envio_por_agencia', malo)
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'), 'no llega ni a la tarjeta')

    def test_poner_el_envio_de_un_lugar_fuera_de_la_calculadora(self):
        orden = self.pedido_completo()            # con el envío del sistema a Costa Inventada y su promoción
        total = dinero(orden.amount_total)
        propuesta = self.brian(self.vendedora, 'poner_envio_en_cotizacion',
                               {'cotizacion': orden.name.lower(), 'monto': '$12.50', 'lugar': 'Pueblo Lejano, casa 8'})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        for dato in (orden.name, 'Costa Inventada', 'Pueblo Lejano, $12.50', f'Total de ahora: {total}', 'la clienta'):
            self.assertIn(dato, propuesta['resumen'], 'la tarjeta «¿Lo hago?» dice el de ahora y el nuevo')
        self.assertNotIn('casa 8', propuesta['resumen'], 'nunca la dirección exacta')
        self.assertTrue(self.envio_de(orden).dcasa_envio_lugar_id, 'sin confirmar, no cambia nada')
        hecho = self.env['brian.herramientas'].with_user(self.vendedora).confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        accion = self.env['brian.accion'].browse(propuesta['accion_id'])
        self.assertEqual((accion.estado, accion.herramienta), ('hecha', 'poner_envio_en_cotizacion'))
        envio = self.envio_de(orden)
        self.assertEqual(len(envio), 1, 'reemplaza el que tenía')
        self.assertEqual(envio.price_unit, 12.5)
        self.assertEqual(envio.name, 'Envío a domicilio: Pueblo Lejano')
        self.assertFalse(envio.dcasa_envio_lugar_id or envio.dcasa_envio_agencia, 'es de la persona')
        self.assertFalse(orden.order_line.filtered('dcasa_promocion_envio_id'))
        self.assertTrue(self.avisos('Pueblo Lejano'), 'el equipo lo ve en el hilo')
        self.assertIn('Pueblo Lejano', self.notas(orden))
        # El asistente lo respeta: con ese envío da el total y no lo cambia.
        datos = self.pedir_pago()
        self.assertEqual((datos['estado'], datos['total']), ('listo', round(orden.amount_total, 2)))
        self.assertEqual(self.sumar(self.costa)['motivo'], 'ya_tiene_envio', 'Juan no cambia el de la persona')
        self.assertEqual(self.envio_de(orden).price_unit, 12.5)

    def test_poner_el_envio_lo_que_no_se_puede(self):
        orden = self.pedido_completo()
        for malo in ({'monto': 0}, {'monto': True}, {'monto': 'mucho'}, {'lugar': ' , '},
                     {'cotizacion': 'S99999'}):
            with self.subTest(argumentos=malo):
                argumentos = {'cotizacion': orden.name, 'monto': 8, 'lugar': 'Pueblo Lejano', **malo}
                resultado = self.brian(self.vendedora, 'poner_envio_en_cotizacion', argumentos)
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'), 'no llega ni a la tarjeta')
        self.assertFalse(self.brian(self.interno, 'poner_envio_en_cotizacion',
                                    {'cotizacion': orden.name, 'monto': 8, 'lugar': 'Pueblo Lejano'})['ok'])
        orden.sudo().action_confirm()
        resultado = self.brian(self.vendedora, 'poner_envio_en_cotizacion',
                               {'cotizacion': orden.name, 'monto': 8, 'lugar': 'Pueblo Lejano'})
        self.assertFalse(resultado['ok'])
        self.assertFalse(resultado.get('requiere_confirmacion'))
        self.assertIn('ya no es una cotización abierta', resultado['error'])
        catalogo = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.vendedora).catalogo()}
        self.assertEqual(catalogo['poner_envio_en_cotizacion']['nivel'], 'sensible', 'cambia lo que paga la clienta')


@tagged('post_install', '-at_install')
class TestUltimoAvisoConElEnvio(CierreEnvioCase):
    """1.8 con el envío siempre en la cotización y con un comprobante por validar."""

    def test_el_aviso_suma_antes_el_envio_que_ya_se_dio(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.envio_a(self.costa)          # le dio el precio, pero no se sumó todavía
        self.assertFalse(self.envio_de(orden))
        self.vencer(orden, dias=0)
        self.cron()
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.costa)
        (aviso,) = self.del_asistente(ENLACE)
        self.assertIn(self.conv.pago_enlace_total, aviso.texto, 'con el total que ya lleva el envío')
        self.assertEqual(orden.dcasa_aviso_cierre, 'enviado')

    def test_sin_el_envio_no_hay_aviso_y_se_cancela_con_la_nota(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.vencer(orden, dias=0)
        self.cron()
        self.assertFalse(self.del_asistente(orden.name), 'sin el envío no se le da un total')
        self.vencer(orden, dias=1)
        self.assertEqual(self.cron(), 1)
        self.assertEqual(orden.state, 'cancel')
        self.assertIn('no lleva el envío', self.notas(orden))

    def test_un_comprobante_por_validar_frena_el_aviso_y_la_cancelacion(self):
        orden = self.pedido_completo()
        # El comprobante llegó por la conversación y todavía no se sabe de qué cotización es.
        self.env['dcasa.pago.validacion'].sudo().create({'conversacion_id': self.conv.id,
                                                         'partner_id': self.conv.partner_id.id})
        self.assertEqual(orden._dcasa_aviso_de_cierre_motivo(self.conv, fields.Datetime.now(), self.ajustes),
                         ('esperar', 'tiene un comprobante por validar'))
        self.vencer(orden, dias=0)
        self.cron()
        self.assertFalse(self.del_asistente('por si todavía lo desea'))
        self.vencer(orden, dias=3)
        self.assertEqual(self.cron(), 0)
        self.assertIn(orden.state, ('draft', 'sent'), 'quizás ya pagó: no se cancela sola')
        # Con la de esta cotización, tampoco: ni entra en la lista de los avisos.
        validacion = self.env['dcasa.pago.validacion'].sudo().search([('conversacion_id', '=', self.conv.id)])
        validacion.write({'orden_id': orden.id})
        self.vencer(orden, dias=0)
        dominio = self.env['sale.order']._dcasa_dominio_avisos_de_cierre(self.ajustes, hoy_en_panama())
        self.assertFalse(self.env['sale.order'].sudo().search([('id', '=', orden.id)] + dominio))
        validacion.write({'estado': 'no_llego'})      # (así la resuelve una persona: aquí, a mano)
        self.assertTrue(self.env['sale.order'].sudo().search([('id', '=', orden.id)] + dominio),
                        'resuelta la validación, vuelve a la lista')


@tagged('post_install', '-at_install')
class TestEnvioQueDioElEquipo(CierreEnvioCase):
    """Conversaciones 241 y 497 (2026-12-19): el asistente pasó la conversación para cotizar un envío lejano, la
    vendedora le dio el precio en el chat y la cotización que armó después el asistente salió sin él."""

    def del_equipo(self, texto, horas=0, tipo='mensaje'):
        return self.env['dcasa.mensaje'].sudo().with_context(dcasa_mensaje_sistema=True).create({
            'conversacion_id': self.conv.id, 'id_mensaje': f'wamid.equipo{len(self.conv.mensaje_ids)}', 'tipo': tipo,
            'direccion': 'saliente' if tipo == 'mensaje' else 'interna', 'autor': 'vendedora', 'texto': texto,
            'ts': fields.Datetime.now() - timedelta(hours=horas), 'estado_envio': 'enviado'})

    def test_lo_que_dice_claro_un_mensaje_del_equipo(self):
        self.assertEqual(envio_dicho('Buen día, le saluda Yuli 🙋🏻‍♀️ El envío a Pueblo Lejano es de $9'),
                         (9.0, 'Pueblo Lejano'))
        self.assertEqual(envio_dicho('Delivery: B/. 9.50'), (9.5, ''))
        self.assertEqual(envio_dicho('El envío sale en $7,50 hasta su casa'), (7.5, ''))
        self.assertEqual(envio_dicho('El envío a Pueblo Lejano es de $9. Con su pedido, el total queda en $64.'),
                         (9.0, 'Pueblo Lejano'), 'el total de otra oración no es el envío')
        for nada in ('El envío es gratis en compras de $50', 'El envío a Pueblo Lejano es de $9 o $12 por agencia',
                     'Su pedido sale en $55', 'El envío desde $5', '', None):
            with self.subTest(texto=nada):
                self.assertIsNone(envio_dicho(nada))

    def test_la_cotizacion_del_asistente_lleva_el_envio_que_dio_la_vendedora(self):
        self.envio(lugar='pruebaxx zzz')          # el asistente no lo tiene en la calculadora y pasa a una persona
        self.del_equipo('Buen día, un gusto atenderle 🙋🏻‍♀️ El envío a Pueblo Lejano es de $9')
        self.ajustes.cotizar_envios = False       # con los envíos del asistente apagados, tampoco este
        self.assertNotIn('pago', self.cotizar({'codigo': 'ZZ-SOFA'}))
        self.assertFalse(self.envio_de(self.ordenes()))
        self.ajustes.cotizar_envios = True
        datos = self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        envio = self.envio_de(orden)
        self.assertEqual((envio.price_unit, envio.name), (9.0, 'Envío a domicilio: Pueblo Lejano'))
        self.assertFalse(envio.dcasa_envio_lugar_id or envio.dcasa_envio_agencia, 'es de la persona: no se cambia solo')
        self.assertTrue(datos['cotizacion']['envio'])
        self.assertEqual(self.pedir_pago()['total'], datos['cotizacion']['total'], 'productos más envío')
        self.assertEqual(datos['cotizacion']['total'], round(orden.amount_total, 2))
        self.assertEqual(datos['respaldo_envio']['total'], round(orden.amount_total, 2), 'para la guardia del Worker')
        self.assertTrue(self.avisos('el envío que el equipo le dio'), 'el equipo lo ve en el hilo')
        self.assertEqual(self.sumar(self.costa)['motivo'], 'ya_tiene_envio', 'el asistente no lo reemplaza')

    def test_el_envio_dado_en_el_mismo_segundo_que_el_asistente_no_se_pierde(self):
        """``ts`` viene en segundos enteros y ``create_date`` con fracciones: en el mismo segundo, la respuesta de la
        vendedora parecía anterior a la búsqueda del asistente y la cotización salía sin su envío."""
        self.envio(lugar='pruebaxx zzz')
        accion = self.env['brian.accion'].sudo().search([('dcasa_conversacion_id', '=', self.conv.id)],
                                                        order='id desc', limit=1)
        segundo = fields.Datetime.now() - timedelta(minutes=5)
        mensaje = self.del_equipo('El envío a Pueblo Lejano es de $9')
        mensaje.ts = segundo

        def guardados(del_asistente, del_mensaje):
            for registro, fraccion in ((accion, del_asistente), (mensaje, del_mensaje)):
                self.env.cr.execute(f'UPDATE {registro._table} SET create_date = %s WHERE id = %s',
                                    (segundo + timedelta(microseconds=fraccion), registro.id))
                registro.invalidate_recordset(['create_date'])
            return self.env['brian.herramientas']._j_envio_del_equipo(self.conv)

        self.assertEqual(guardados(400_000, 900_000), (9.0, 'Pueblo Lejano'), 'contestó después, en el mismo segundo')
        self.assertIsNone(guardados(900_000, 400_000), 'la respuesta de antes no vale: el asistente buscó otro lugar')

    def test_si_no_lo_dice_claro_o_ya_no_vale_no_se_suma_nada(self):
        casos = (('El envío a Pueblo Lejano es de $9 o $12 por agencia', 0, 'mensaje'),   # dos montos
                 ('El envío a Pueblo Lejano es de $9', 80, 'mensaje'),                     # de hace más de 72 h
                 ('El envío a Pueblo Lejano es de $9', 0, 'nota'))                         # nota interna: no se le dijo
        for texto, horas, tipo in casos:
            with self.subTest(texto=texto, horas=horas, tipo=tipo):
                mensaje = self.del_equipo(texto, horas=horas, tipo=tipo)
                datos = self.cotizar({'codigo': 'ZZ-SOFA'})
                self.assertNotIn('pago', datos)
                self.assertFalse(self.envio_de(self.ordenes()))
                mensaje.unlink()
        # Lo último que se decidió manda: si después el asistente cotizó otro lugar sin precio, ese mensaje ya no vale.
        self.del_equipo('El envío a Pueblo Lejano es de $9', horas=1)
        self.envio(lugar='pruebaxx zzz')
        self.assertNotIn('pago', self.cotizar({'codigo': 'ZZ-SOFA'}))
        # Y si el asistente calculó uno con precio, ese es el que va.
        self.envio_a(self.costa)
        self.cotizar({'codigo': 'ZZ-SOFA'})
        self.assertEqual(self.envio_de(self.ordenes()).dcasa_envio_lugar_id, self.costa)
