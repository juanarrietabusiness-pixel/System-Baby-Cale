"""Por dónde va el envío según la región (decisión del dueño, 2026-12-17: «las provincias van por Ferguson»).

* El interior: ``cotizar_envio`` contesta directo con la agencia (estado ``agencia``) y el monto de Ajustes de Juan,
  sin pedir la barriada ni pasar a una persona; la cotización y el enlace de pago lo llevan como el envío.
* Panamá Oeste: el motorizado o la agencia, lo que prefiera la clienta (estado ``elegir_via``); lo que escoja va a la
  cotización.
* Darién: «por el momento no enviamos» (estado ``no_enviamos``), sin cifras. Desde el 2026-12-30 esa lista son los
  vetos de Envíos › Lugares a donde no enviamos (``test_envio_vetado.py``).
* La ciudad de Panamá: solo el motorizado, como siempre.
* Las tres listas se cambian en Ajustes de Juan y por MCP (``ver_envio_por_agencia`` / ``cambiar_envio_por_agencia``).

La agencia, los montos y los lugares de la tabla son de prueba (inventados); los nombres de las provincias y ciudades
son las listas de fábrica que dio el dueño."""
import json

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

from ..models import envio_regiones as ER
from .test_cierre_envio import CierreEnvioCase
from .test_pago_yappy import ENLACE

AGENCIA = 'Transportes Inventados'      # sin la palabra «agencia», para ver que la frase nunca la dice
FERGUSON_DE_FABRICA = {
    ER.AGENCIA: ['Bocas del Toro', 'Chiriquí', 'Coclé', 'Colón', 'Herrera', 'Los Santos', 'Veraguas', 'Isla Colón',
                 'Changuinola', 'Almirante', 'David', 'Boquete', 'Penonomé', 'Aguadulce', 'Chitré', 'Las Tablas',
                 'Santiago', 'Chepo'],
    ER.AMBAS: ['Panamá Oeste', 'La Chorrera', 'Chorrera', 'Arraiján', 'Capira', 'Chame', 'San Carlos', 'Vista Alegre',
               'Vacamonte'],
    ER.SIN_ENVIO: ['Darién', 'Metetí', 'Yaviza', 'La Palma'],
}
CAMPOS = {ER.AGENCIA: 'envio_agencia_lugares', ER.AMBAS: 'envio_ambas_lugares',
          ER.SIN_ENVIO: 'envio_sin_envio_lugares'}


@tagged('post_install', '-at_install')
class TestComoSeReconoceElLugar(TransactionCase):
    """Palabras enteras, sin importar mayúsculas ni tildes, y sin confundir una calle con la provincia."""

    def region(self, texto):
        return ER.region(texto, FERGUSON_DE_FABRICA)

    def test_el_interior(self):
        for texto, esperado in (
                ('Colón', 'Colón'), ('vivo en Colón', 'Colón'), ('colon', 'Colón'), ('David, Chiriquí', 'David'),
                ('Las Tablas', 'Las Tablas'), ('LAS TABLAS, los santos', 'Las Tablas'), ('Isla Colón', 'Isla Colón'),
                ('en chitre cerca del parque', 'Chitré'), ('Penonome', 'Penonomé')):
            with self.subTest(texto=texto):
                self.assertEqual(self.region(texto), (ER.AGENCIA, esperado))

    def test_a_donde_no_enviamos(self):
        for texto in ('Metetí', 'meteti, darien', 'Yaviza', 'Darién'):
            with self.subTest(texto=texto):
                self.assertEqual(self.region(texto)[0], ER.SIN_ENVIO)

    def test_panama_oeste(self):
        self.assertEqual(self.region('Arraiján'), (ER.AMBAS, 'Arraiján'))
        self.assertEqual(self.region('Barrio Colón, La Chorrera'), (ER.AMBAS, 'La Chorrera'),
                         'un barrio que se llama Colón no es Colón')

    def test_una_calle_o_un_edificio_con_el_nombre_de_una_provincia_no_es_la_provincia(self):
        for texto in ('Calle Colón, Bella Vista', 'Plaza Herrera, Casco Antiguo', 'Avenida Chile, Calidonia',
                      'Vía Boquete', 'PH Torre Veraguas, Obarrio', 'Colonia', 'Bella Vista', 'Santiaguito', ''):
            with self.subTest(texto=texto):
                self.assertEqual(self.region(texto), (None, None))

    def test_si_nombra_dos_manda_no_enviamos_y_despues_el_interior(self):
        self.assertEqual(self.region('vivo en La Chorrera pero es para Santiago')[0], ER.AGENCIA)
        self.assertEqual(self.region('Chepo o Yaviza')[0], ER.SIN_ENVIO)

    def test_leer_una_lista(self):
        self.assertEqual(ER.leer_lista(' Colón, colon ,\nDavid;; COLÓN\n  Las   Tablas '), ['Colón', 'David',
                                                                                     'Las Tablas'])
        self.assertEqual(ER.leer_lista(False), [])
        self.assertEqual(ER.repetidos({ER.AGENCIA: ['Colón'], ER.AMBAS: ['colon', 'Arraiján']}), ['colon'])


@tagged('post_install', '-at_install')
class TestEnvioPorRegion(CierreEnvioCase):

    def setUp(self):
        super().setUp()
        self.ajustes.write({'envio_agencia_nombre': AGENCIA, 'envio_agencia_monto': 3.0,
                            **{campo: ER.escribir_lista(FERGUSON_DE_FABRICA[region])
                               for region, campo in CAMPOS.items()}})
        self.villa = self.env['dcasa.envio.lugar'].search([('name', '=', 'Villa Prueba')])

    def assertSinAgencia(self, frase):
        self.assertNotIn('agencia', frase.lower(), 'dice «al Ferguson», nunca «la agencia» (decisión del dueño)')

    # ------------------------------------------------------------------
    # De fábrica y la pantalla
    # ------------------------------------------------------------------

    def test_de_fabrica_las_listas_del_dueno(self):
        valores = self.env['dcasa.juan.ajustes'].default_get(list(CAMPOS.values()))
        for region, campo in CAMPOS.items():
            with self.subTest(lista=campo):
                self.assertEqual(ER.leer_lista(valores[campo]), FERGUSON_DE_FABRICA[region])
                self.assertTrue(self.ajustes._fields[campo].tracking)
        vista = self.env.ref('dcasa_conversaciones.view_dcasa_juan_ajustes_form').arch
        for campo in CAMPOS.values():
            self.assertIn(f'name="{campo}"', vista)

    def test_un_lugar_va_en_una_sola_lista(self):
        with self.assertRaises(ValidationError):
            self.ajustes.envio_ambas_lugares = 'Arraiján, colon'
        with self.assertRaises(ValidationError):
            self.ajustes.envio_sin_envio_lugares = 'x' * (ER.MAX_LISTA + 1)
        with self.assertRaises(ValidationError):
            self.ajustes.envio_sin_envio_lugares = 'Darién, ' + 'y' * (ER.MAX_ENTRADA + 1)
        self.ajustes.envio_sin_envio_lugares = ''
        self.assertEqual(self.ajustes._envio_regiones()[ER.SIN_ENVIO], [])

    # ------------------------------------------------------------------
    # El interior: directo por la agencia
    # ------------------------------------------------------------------

    def test_el_interior_va_por_la_agencia_sin_pedir_la_barriada(self):
        for texto, destino in (('Colón', 'Colón'), ('vivo en Colón', 'Colón'), ('David, Chiriquí', 'David'),
                               ('Las Tablas', 'Las Tablas')):
            with self.subTest(texto=texto):
                datos = self.una(lugar=texto)
                self.assertEqual((datos['estado'], datos['motivo']), ('agencia', 'interior'))
                self.assertEqual(datos['agencia'], {'nombre': AGENCIA, 'destino': destino, 'monto': 3.0,
                                                    'monto_texto': '$3'})
                frase = datos['frase_para_el_cliente']
                self.assertEqual(frase, f'A {destino} se lo enviamos por {AGENCIA}: el motorizado lo lleva al '
                                        f'{AGENCIA} por $3, que va en su cotización como el envío, y la tarifa de '
                                        f'{AGENCIA} la paga usted al retirarlo allá.')
                self.assertSinAgencia(frase)
                self.assertNotIn('pasar_a_vendedora', json.dumps(datos), 'no pasa a una persona')
                self.assertNotIn('barriada', frase)
                self.assertNotIn('precio', json.dumps(list(datos)), 'ninguna clave dice «precio»')
                (lugar,) = datos['respaldo_envio']['lugares']
                self.assertEqual((lugar['normal'], lugar['lleva_itbms']), (3.0, False))
                self.assertIn(AGENCIA, lugar['nombres'])
                self.assertIn(destino, lugar['nombres'])

    def test_el_interior_sin_cotizacion_se_suma_al_cotizar_con_el_enlace_de_pago(self):
        datos = self.una(lugar='es para Chitré')
        self.assertEqual(datos['estado'], 'agencia')
        self.assertIsNone(datos['cotizacion'])
        self.assertIn('cotizar', datos['instruccion'])
        cotizada = self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        envio = self.envio_de(orden)
        self.assertEqual((envio.price_unit, envio.dcasa_envio_agencia), (3.0, AGENCIA))
        self.assertEqual(envio.name, f'Envío al {AGENCIA} (para Chitré)')
        pago = self.pedir_pago()
        self.assertEqual(pago['enlace'], ENLACE, 'con el envío y confirmado, el enlace de pago')
        self.assertEqual(pago['total'], cotizada['cotizacion']['total'])
        self.assertIn(AGENCIA, json.dumps(cotizada['respaldo_envio'], ensure_ascii=False))

    def test_el_interior_con_cotizacion_lo_pone_envio_por_agencia(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        datos = self.una(lugar='Chitré')
        self.assertEqual(datos['cotizacion'], {'numero': orden.name, 'envio_ya_sumado': False})
        self.assertIn('envio_por_agencia con destino="Chitré"', datos['instruccion'])
        self.assertFalse(self.envio_de(orden), 'cotizar_envio no escribe nada')
        # agregar_envio (el del motorizado) no lo pone: va por la agencia.
        self.assertEqual(self.agregar(self.costa)['motivo'], 'por_agencia')
        puesto = self.agencia(destino='Chitré')
        self.assertEqual((puesto['estado'], puesto['sumado']), ('sumado', True))
        self.assertSinAgencia(puesto['frase_para_el_cliente'])
        self.assertEqual(self.envio_de(orden).name, f'Envío al {AGENCIA} (para Chitré)')
        pago = self.pedir_pago()
        self.assertEqual((pago['estado'], pago['enlace']), ('listo', ENLACE))
        self.assertEqual(self.una(lugar='Chitré')['cotizacion']['envio_ya_sumado'], True)

    def test_un_lugar_de_la_tabla_en_el_interior_tambien_va_por_la_agencia(self):
        datos = self.una(lugar='Barrio Simulado')            # en la provincia de Colón
        self.assertEqual((datos['estado'], datos['motivo']), ('agencia', 'interior'), 'sin «¿El envío es para…?»')
        self.assertEqual(datos['agencia']['destino'], 'Barrio Simulado')
        self.assertNotIn('$105', json.dumps(datos), 'ni el precio del motorizado de la tabla')

    def test_con_la_agencia_apagada_el_interior_se_cotiza_como_antes(self):
        self.ajustes.envio_agencia_monto = 0
        self.assertEqual(self.envio(lugar='Barrio Simulado')['estado'], 'precio')
        self.assertNotIn(self.una(lugar='Chitré')['estado'], ('agencia', 'elegir_via'))
        self.assertEqual(self.envio_a(self.villa)['estado'], 'precio', 'Panamá Oeste, solo el motorizado')

    # ------------------------------------------------------------------
    # Darién: no enviamos
    # ------------------------------------------------------------------

    def test_a_darien_no_enviamos(self):
        self.cotizar({'codigo': 'ZZ-SOFA'})
        for texto, nombre in (('Metetí', 'Metetí'), ('vivo en Darién', 'Darién'), ('yaviza', 'Yaviza')):
            with self.subTest(texto=texto):
                datos = self.una(lugar=texto)
                self.assertEqual(datos['estado'], 'no_enviamos')
                self.assertEqual(datos['frase_para_el_cliente'], f'Por el momento no enviamos a {nombre}.')
                self.assertNotIn('$', json.dumps(datos))
                self.assertNotIn('pasar_a_vendedora', datos['instruccion'])
        puesto = self.agencia(destino='La Palma')
        self.assertEqual((puesto['estado'], puesto['sumado']), ('no_enviamos', False))
        self.assertFalse(self.envio_de(self.ordenes()))
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'sin_envio', 'sin envío, ningún total')
        # Aunque la agencia esté apagada, a Darién no se envía.
        self.ajustes.envio_agencia_monto = 0
        self.assertEqual(self.una(lugar='Metetí')['estado'], 'no_enviamos')

    # ------------------------------------------------------------------
    # Panamá Oeste: el motorizado o la agencia
    # ------------------------------------------------------------------

    def test_panama_oeste_da_las_dos_opciones(self):
        datos = self.envio_a(self.villa)                     # en La Chorrera, Panamá Oeste ($15 en la tabla)
        self.assertEqual(datos['estado'], 'elegir_via')
        self.assertEqual(datos['lugar']['lugar_id'], self.villa.id)
        motorizado, agencia = datos['opciones_envio']
        self.assertEqual((motorizado['via'], motorizado['monto'], motorizado['monto_texto'], motorizado['lugar_id']),
                         ('motorizado', 15.0, '$15', self.villa.id))
        self.assertEqual((agencia['via'], agencia['agencia'], agencia['monto'], agencia['monto_texto'],
                          agencia['destino']), ('agencia', AGENCIA, 3.0, '$3', 'Villa Prueba'))
        self.assertTrue(datos['frase_para_el_cliente'].startswith(
            f'¿Prefiere que se lo lleve el motorizado ($15) o enviarlo por {AGENCIA} ($3)?'))
        self.assertSinAgencia(datos['frase_para_el_cliente'])
        self.assertEqual([lugar['normal'] for lugar in datos['respaldo_envio']['lugares']], [15.0, 3.0])
        self.assertNotIn('precio', json.dumps(list(datos)))
        self.assertIn('lugar="motorizado"', datos['instruccion'])
        self.assertIn(f'lugar="{AGENCIA}"', datos['instruccion'])
        self.assertNotIn('pasar_a_vendedora', json.dumps(datos))

    def test_panama_oeste_escoge_el_motorizado(self):
        self.envio_a(self.villa)
        self.cotizar({'codigo': 'ZZ-SOFA'})
        (orden,) = self.ordenes()
        self.assertFalse(self.envio_de(orden), 'sin escoger, no se suma nada')
        self.assertEqual(self.agregar(self.villa)['motivo'], 'elegir_via')
        self.assertEqual(self.salida('enlace_de_pago', {})['estado'], 'sin_envio')
        datos = self.una(lugar='el motorizado')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', self.villa.id))
        self.assertIn('agregar_envio', datos['instruccion'])
        sumado = self.agregar(self.villa)
        self.assertTrue(sumado['sumado'], sumado)
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.villa)
        self.assertEqual(self.pedir_pago()['enlace'], ENLACE)

    def test_panama_oeste_escoge_la_agencia(self):
        self.envio_a(self.villa)
        datos = self.una(lugar=f'mejor por {AGENCIA}')
        self.assertEqual((datos['estado'], datos['motivo']), ('agencia', 'eligio'))
        self.assertEqual(datos['agencia']['destino'], 'Villa Prueba')
        self.cotizar({'codigo': 'ZZ-SOFA'})          # sin cotización antes: se suma sola
        (orden,) = self.ordenes()
        self.assertEqual(self.envio_de(orden).name, f'Envío al {AGENCIA} (para Villa Prueba)')
        self.assertEqual(self.pedir_pago()['enlace'], ENLACE)
        # Cambia de idea: el motorizado reemplaza a la agencia.
        self.assertEqual(self.una(lugar='por motorizado')['estado'], 'precio')
        self.assertTrue(self.agregar(self.villa)['sumado'])
        self.assertEqual(self.envio_de(orden).dcasa_envio_lugar_id, self.villa)
        self.assertFalse(orden.order_line.filtered('dcasa_envio_agencia'))

    def test_escoger_sin_haber_dado_a_escoger_no_vale(self):
        self.envio_a(self.costa)                             # la ciudad: solo el motorizado
        self.assertNotIn(self.una(lugar=AGENCIA)['estado'], ('agencia', 'precio', 'elegir_via'))
        otra = self.conversacion(nombre='Otra', id_externo='50769990011')
        self.assertNotIn(self.una(conv=otra, lugar='motorizado')['estado'], ('agencia', 'precio', 'elegir_via'))

    def test_solo_dijo_el_distrito_y_todo_va_por_la_agencia(self):
        """«Soy de Chorrera» (conversación 711): se le dice de una vez cómo llega, sin lista ni pregunta."""
        self.ajustes.envio_ambas_lugares = 'Panamá Oeste, Pueblo Ficticio'
        self.env['dcasa.envio.lugar'].with_user(self.gerencia).create([
            {'name': f'Zona {n}', 'tipo': 'corregimiento', 'corr': f'Zona {n}', 'dist': 'Pueblo Ficticio',
             'km': 900.0 + n} for n in range(1, 4)])
        datos = self.una(lugar='pueblo ficticio')
        self.assertEqual((datos['estado'], (datos.get('agencia') or {}).get('destino')), ('agencia', 'Pueblo Ficticio'),
                         datos)
        self.env['dcasa.envio.lugar'].with_user(self.gerencia).create({
            'name': 'Zona 9', 'tipo': 'corregimiento', 'corr': 'Zona 9', 'dist': 'Pueblo Ficticio', 'km': 12.0})
        datos = self.una(lugar='pueblo ficticio')     # a uno sí llega el motorizado: hace falta la barriada
        self.assertEqual(datos['estado'], 'pedir_barriada', datos)

    def test_panama_oeste_sin_precio_del_motorizado_va_por_la_agencia(self):
        self.ajustes.envio_ambas_lugares = 'Panamá Oeste, Provincia Lejana'
        datos = self.envio(lugar='Pueblo Lejano')            # más de 300 km: el motorizado se cotiza aparte
        self.assertEqual((datos['estado'], datos['motivo']), ('agencia', 'sin_motorizado'))

    def test_mas_lejos_de_lo_que_cubre_la_tabla_primero_la_agencia(self):
        """Pedido del dueño, 2026-12-23: fuera de las listas y del máximo de km, primero el Ferguson."""
        datos = self.envio(lugar='Pueblo Lejano')
        self.assertEqual((datos['estado'], datos['motivo']), ('agencia', 'lejos'))
        self.assertIn(AGENCIA, datos['frase_para_el_cliente'])
        self.assertIn('Solo si insiste', datos['instruccion'])
        self.assertIn('pasar_a_vendedora', datos['instruccion'])
        # Sin carretera no es «lejos»: eso lo ve una vendedora.
        self.assertEqual(self.envio(lugar='Monte Sin Camino')['estado'], 'aparte')
        self.ajustes.envio_agencia_monto = 0
        self.assertEqual(self.envio(lugar='Pueblo Lejano')['estado'], 'aparte', 'sin agencia, como antes')

    def test_la_ciudad_sigue_solo_con_el_motorizado(self):
        datos = self.envio_a(self.costa)
        self.assertEqual(datos['estado'], 'precio')
        self.assertNotIn('opciones_envio', datos)

    def test_el_chat_de_la_tienda_tambien_las_dice(self):
        Herramientas = self.env['brian.herramientas'].with_user(self.juan)
        ambas = Herramientas._j_cotizar_envio(lugar_id=self.villa.id)
        self.assertEqual((ambas['estado'], ambas['cotizacion']), ('elegir_via', None))
        interior = Herramientas._j_cotizar_envio(lugar='Boquete')
        self.assertEqual((interior['estado'], interior['cotizacion']), ('agencia', None))
        self.assertEqual(Herramientas._j_cotizar_envio(lugar='Yaviza')['estado'], 'no_enviamos')

    # ------------------------------------------------------------------
    # Por MCP: ver y cambiar las listas
    # ------------------------------------------------------------------

    def test_ver_las_listas_por_mcp(self):
        visto = self.brian(self.vendedora, 'ver_envio_por_agencia')
        self.assertTrue(visto['ok'], visto)
        for region, parametro in ((ER.AGENCIA, 'lugares_agencia'), (ER.AMBAS, 'lugares_ambas'),
                                  (ER.SIN_ENVIO, 'lugares_sin_envio')):
            self.assertEqual(visto['datos'][parametro], FERGUSON_DE_FABRICA[region])
        self.assertIn('lugares_ambas', visto['datos']['como_van_los_lugares'])

    def test_cambiar_las_listas_por_mcp_pide_confirmacion(self):
        catalogo = {h['name']: h for h in self.env['brian.herramientas'].with_user(self.gerente).catalogo()}
        propiedades = catalogo['cambiar_envio_por_agencia']['input_schema']['properties']
        self.assertTrue({'lugares_agencia', 'lugares_ambas', 'lugares_sin_envio'} <= set(propiedades))
        self.assertFalse(self.brian(self.vendedora, 'cambiar_envio_por_agencia',
                                    {'lugares_sin_envio': 'Darién'})['ok'])
        propuesta = self.brian(self.gerente, 'cambiar_envio_por_agencia',
                               {'lugares_sin_envio': 'Darién, Yaviza', 'lugares_ambas': 'Arraiján, La Chorrera'})
        self.assertTrue(propuesta.get('requiere_confirmacion'), propuesta)
        self.assertIn('«A donde no enviamos»', propuesta['resumen'])
        self.assertIn('• Ahora: Darién, Metetí, Yaviza, La Palma\n• Nueva: Darién, Yaviza', propuesta['resumen'])
        self.assertIn('• Nueva: Arraiján, La Chorrera', propuesta['resumen'])
        self.assertEqual(len(self.ajustes._envio_regiones()[ER.SIN_ENVIO]), 4, 'sin confirmar, no cambia nada')
        hecho = self.env['brian.herramientas'].with_user(self.gerente).confirmar(propuesta['accion_id'])
        self.assertTrue(hecho['ok'], hecho)
        self.assertEqual(self.ajustes.envio_sin_envio_lugares, 'Darién, Yaviza')
        self.assertEqual(hecho['datos']['antes']['lugares_sin_envio'], FERGUSON_DE_FABRICA[ER.SIN_ENVIO])
        self.assertNotEqual(self.una(lugar='Metetí')['estado'], 'no_enviamos', 'ya no está en la lista')
        self.assertEqual(self.ajustes._envio_regiones()[ER.AGENCIA], FERGUSON_DE_FABRICA[ER.AGENCIA],
                         'la lista que no se manda se queda como está')
        for malo in ({'lugares_ambas': 'Colón'}, {'lugares_agencia': 5}, {'lugares_sin_envio': 'z' * 61},
                     {'lugares_sin_envio': 'Darién, ' + 'w' * (ER.MAX_LISTA)}):
            with self.subTest(argumentos=malo):
                resultado = self.brian(self.gerente, 'cambiar_envio_por_agencia', malo)
                self.assertFalse(resultado['ok'])
                self.assertFalse(resultado.get('requiere_confirmacion'), 'no llega ni a la tarjeta')
