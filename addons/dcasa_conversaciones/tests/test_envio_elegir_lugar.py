"""El lugar del envío sale de lo que se le mostró al cliente y el precio, de su «sí» (incidente del 2026-12-14).

Lo que pasó: la clienta escribió una torre y un barrio, ``cotizar_envio`` dio «varios» (cinco torres del mismo barrio),
ella copió tal cual la primera opción y el asistente le cotizó OTRO lugar, que no estaba en la lista (el modelo volvió
a buscar con texto libre o mandó un ``lugar_id`` equivocado, y el servidor se fiaba). Ahora el servidor recuerda lo que
mostró, resuelve la elección contra eso, pregunta «¿El envío es para …?» antes del precio y, si no es ninguno, pide la
ubicación (WhatsApp) o un punto de referencia.

Los lugares son inventados (no son los de la conversación real ni datos de nadie) y el precio, el de la tarifa
sintética del fixture: ninguna cifra de aquí es de la dueña."""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from ..models.herramientas_juan_envios import PEDIR_PIN, PEDIR_REFERENCIA
from .test_envios_juan import EnviosJuanCase

TORRES = ('Duo Towers', 'P.H. Cobalto Tower', 'Luna Towers 100-200', 'Aurora Tower', 'Brisa Tower')


@tagged('post_install', '-at_install')
class TestElegirElLugarDelEnvio(EnviosJuanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Lugar = cls.env['dcasa.envio.lugar'].with_user(cls.gerencia)
        cls.torres = Lugar.browse()
        for km, nombre in enumerate(TORRES, start=18):
            cls.torres |= Lugar.create({'name': nombre, 'tipo': 'edificio', 'corr': 'Monte Prisma', 'dist': 'Panamá',
                                        'km': float(km)})
        cls.duo = cls.torres[0]
        # El que se cotizó por error, en otro corregimiento y con otro precio.
        cls.otro = Lugar.create({'name': 'Bodega Lejana', 'tipo': 'referencia', 'corr': 'Parque Lejano',
                                 'dist': 'Panamá', 'km': 40.0})
        # Dos que se llaman igual, en dos corregimientos: por el nombre solo no se sabe cuál.
        cls.gemelas = Lugar.create([
            {'name': 'Gemela Prueba', 'tipo': 'edificio', 'corr': 'Monte Prisma', 'dist': 'Panamá', 'km': 19.0},
            {'name': 'Gemela Prueba', 'tipo': 'barrio', 'corr': 'Parque Lejano', 'dist': 'Panamá', 'km': 41.0}])

    def sin_cifras(self, datos):
        self.assertNotIn('$', json.dumps(datos, ensure_ascii=False), 'sin ningún precio')

    def precio_de(self, lugar):
        return self.env['dcasa.envio.tarifa'].sudo().cotizar_lugar(lugar)['total']

    def varios(self, texto='Duo towers, Monteprisma', conv=None):
        """Una búsqueda en limpio (sin lo que recordaba de antes: el mismo texto elegiría de esa lista)."""
        (conv or self.conv).sudo().envio_eleccion = False
        datos = self.una(conv=conv, lugar=texto)
        self.assertEqual(datos['estado'], 'varios', datos)
        return datos

    # ------------------------------------------------------------------
    # El incidente, paso a paso
    # ------------------------------------------------------------------

    def test_la_opcion_copiada_es_ese_lugar_y_el_precio_va_despues_del_si(self):
        lista = self.varios()
        ids = [o['lugar_id'] for o in lista['opciones']]
        self.assertIn(self.duo.id, ids)
        self.assertNotIn(self.otro.id, ids)
        frase = lista['frase_para_el_cliente']
        self.assertIn('Duo Towers (Monte Prisma, Panamá)', frase)
        self.assertIn('¿Cuál es el suyo?', frase, 'de usted')
        self.assertNotIn('tuyo', frase)
        self.sin_cifras(lista)
        # Ella copia la opción tal cual, con otras mayúsculas y sin tilde: ese lugar, sin buscar de nuevo, y primero la
        # pregunta (sin precio).
        pregunta = self.una(lugar='Duo towers (Monte prisma, Panama)')
        self.assertEqual((pregunta['estado'], pregunta['lugar']['lugar_id']), ('confirmar_lugar', self.duo.id))
        self.assertEqual(pregunta['frase_para_el_cliente'], '¿El envío es para Duo Towers (Monte Prisma, Panamá)?')
        self.assertIn(f'lugar_id={self.duo.id}', pregunta['instruccion'])
        self.assertIn('lugar_confirmado=true', pregunta['instruccion'])
        self.sin_cifras(pregunta)
        # El modelo no puede colar otro lugar (el del incidente), ni con el «sí».
        colado = self.una(lugar_id=self.otro.id, lugar_confirmado=True)
        self.assertEqual((colado['estado'], colado['motivo']), ('varios', 'lugar_no_ofrecido'))
        self.assertEqual([o['lugar_id'] for o in colado['opciones']], ids, 'la misma lista otra vez')
        self.sin_cifras(colado)
        # Ella dice que sí: el precio de ESE lugar.
        datos = self.una(lugar_id=self.duo.id, lugar_confirmado=True)
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', self.duo.id))
        self.assertEqual(datos['envio_normal'], self.precio_de(self.duo))
        self.assertNotEqual(datos['envio_normal'], self.precio_de(self.otro), 'el otro lugar cuesta distinto')
        self.assertIn('Duo Towers (Monte Prisma, Panamá)', datos['frase_para_el_cliente'])
        self.assertNotIn('Bodega Lejana', json.dumps(datos, ensure_ascii=False))
        # Quedó como el confirmado: agregar_envio lo reconoce y volver a cotizarlo no pregunta otra vez.
        self.assertTrue(self.env['brian.herramientas']._j_envio_cotizado_en_la_conversacion(self.conv, self.duo.id))
        self.assertEqual(self.una(lugar_id=self.duo.id)['estado'], 'precio')

    def test_el_si_tambien_vale_con_la_opcion_escrita(self):
        self.varios()
        self.una(lugar='Duo Towers')
        datos = self.una(lugar='Duo towers (Monte prisma, Panama)', lugar_confirmado=True)
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', self.duo.id))

    # ------------------------------------------------------------------
    # Elegir de la lista
    # ------------------------------------------------------------------

    def test_elige_por_numero_o_por_nombre(self):
        casos = [('1', 0), ('la 2', 1), ('el segundo', 1), ('la primera', 0), ('opción 3', 2), ('Es la 4', 3),
                 ('la última', -1), ('2️⃣', 1), ('el de {nombre}', 2), ('{nombre}, por favor', 1)]
        for texto, posicion in casos:
            with self.subTest(texto=texto):
                opciones = self.varios()['opciones']
                esperado = opciones[posicion]
                pregunta = self.una(lugar=texto.format(nombre=esperado['nombre']))
                self.assertEqual((pregunta['estado'], pregunta['lugar']['lugar_id']),
                                 ('confirmar_lugar', esperado['lugar_id']))
                self.sin_cifras(pregunta)
        # Con el barrio pegado, como lo escribió al principio: también es la opción.
        self.varios()
        self.assertEqual(self.una(lugar='duo towers monteprisma')['lugar']['lugar_id'], self.duo.id)

    def test_si_no_queda_claro_cual_se_pregunta_otra_vez_con_la_misma_lista(self):
        lista = self.varios()
        otra_vez = self.una(lugar='9')                       # no hay novena opción
        self.assertEqual(otra_vez['estado'], 'varios')
        self.assertEqual([o['lugar_id'] for o in otra_vez['opciones']], [o['lugar_id'] for o in lista['opciones']])
        self.assertIn('¿Cuál de estos es el suyo?', otra_vez['frase_para_el_cliente'])
        self.sin_cifras(otra_vez)
        # Dos opciones con el mismo nombre: el nombre solo no dice cuál; con su corregimiento, sí.
        gemelas = self.varios('gemela prueba')
        self.assertEqual({o['lugar_id'] for o in gemelas['opciones']}, set(self.gemelas.ids))
        otra_vez = self.una(lugar='Gemela Prueba')
        self.assertEqual(otra_vez['estado'], 'varios')
        self.assertEqual([o['lugar_id'] for o in otra_vez['opciones']], [o['lugar_id'] for o in gemelas['opciones']])
        pregunta = self.una(lugar='gemela prueba (parque lejano, panama)')
        self.assertEqual((pregunta['estado'], pregunta['lugar']['lugar_id']), ('confirmar_lugar', self.gemelas[1].id))

    def test_el_nombre_dicho_y_el_lugar_id_mandado_no_coinciden(self):
        lista = self.varios()
        otra = next(o for o in lista['opciones'] if o['lugar_id'] != self.duo.id)
        datos = self.una(lugar='Duo Towers', lugar_id=otra['lugar_id'])
        self.assertEqual(datos['estado'], 'varios', 'dijo una y mandó otra: se le pregunta otra vez')
        self.sin_cifras(datos)

    def test_un_lugar_id_mal_mandado_con_el_texto_bien_vale_el_texto(self):
        self.varios()
        datos = self.una(lugar='Duo towers (Monte prisma, Panama)', lugar_id=self.otro.id)
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.duo.id))

    # ------------------------------------------------------------------
    # Un lugar_id que no se mostró, y la confirmación que no se salta
    # ------------------------------------------------------------------

    def test_un_lugar_id_que_no_se_le_mostro_se_rechaza(self):
        datos = self.una(lugar_id=self.otro.id)
        self.assertEqual(datos['estado'], 'lugar_no_ofrecido')
        self.assertIn('lugar=', datos['instruccion'])
        self.assertNotIn('frase_para_el_cliente', datos)
        self.sin_cifras(datos)
        self.assertFalse(self.env['brian.herramientas']._j_envio_cotizado_en_la_conversacion(self.conv, self.otro.id))

    def test_la_confirmacion_no_se_puede_saltar(self):
        # Un «true» sin la pregunta antes no vale: en la primera búsqueda...
        datos = self.una(lugar='Costa Inventada', lugar_confirmado=True)
        self.assertEqual(datos['estado'], 'confirmar_lugar')
        # ...ni con un lugar de la lista que no se le preguntó.
        lista = self.varios()
        self.una(lugar_id=lista['opciones'][0]['lugar_id'])
        otra = lista['opciones'][1]['lugar_id']
        datos = self.una(lugar_id=otra, lugar_confirmado=True)
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', otra))
        self.sin_cifras(datos)
        # Sin precio dado, agregar_envio no suma nada.
        self.cotizar({'codigo': 'ZZ-SOFA'})
        no = self.agregar(self.env['dcasa.envio.lugar'].browse(otra))
        self.assertEqual((no['sumado'], no['motivo']), (False, 'sin_cotizar_envio'))
        # Con el «sí» a esa pregunta, sí.
        self.assertEqual(self.una(lugar_id=otra, lugar_confirmado=True)['estado'], 'precio')

    # ------------------------------------------------------------------
    # «No es ninguno» y lo que no se encuentra: la ubicación, sin adivinar
    # ------------------------------------------------------------------

    def test_no_es_ninguno_por_whatsapp_pide_la_ubicacion(self):
        self.assertEqual(self.conv.canal, 'whatsapp_qr')
        self.varios()
        datos = self.una(no_es_ninguno=True)
        self.assertEqual((datos['estado'], datos['frase_para_el_cliente']), ('pedir_ubicacion', PEDIR_PIN))
        self.assertIn('📎 › Ubicación', datos['frase_para_el_cliente'])
        self.sin_cifras(datos)
        self.assertEqual(self.una(lugar='la 2')['estado'], 'sin_lista', 'la lista ya no vale')
        # El «no» a «¿El envío es para …?» también.
        pregunta = self.una(lugar='Costa Inventada')
        self.assertEqual(pregunta['estado'], 'confirmar_lugar')
        self.assertEqual(self.una(no_es_ninguno=True)['estado'], 'pedir_ubicacion')
        no = self.una(lugar_id=pregunta['lugar']['lugar_id'], lugar_confirmado=True)
        self.assertEqual(no['estado'], 'lugar_no_ofrecido', 'después del «no», ese lugar ya no se cotiza')

    def test_no_es_ninguno_por_instagram_pide_un_punto_de_referencia(self):
        ig = self.conversacion(nombre='Instagram', canal='instagram', id_externo='igsid-envio-a')
        self.varios(conv=ig)
        datos = self.una(conv=ig, no_es_ninguno=True)
        self.assertEqual((datos['estado'], datos['frase_para_el_cliente']), ('pedir_referencia', PEDIR_REFERENCIA))
        self.assertNotIn('📎', json.dumps(datos, ensure_ascii=False))
        self.sin_cifras(datos)

    def test_lo_que_no_se_encuentra_pide_la_ubicacion_por_whatsapp_y_un_punto_en_instagram(self):
        datos = self.una(lugar='pruebaxx zzz')
        self.assertEqual(datos['estado'], 'no_encontrado')
        self.assertTrue(datos['frase_para_el_cliente'].endswith(PEDIR_PIN))
        self.assertIn('no adivines', datos['instruccion'])
        ig = self.conversacion(nombre='Instagram', canal='instagram', id_externo='igsid-envio-b')
        datos = self.una(conv=ig, lugar='pruebaxx zzz')
        self.assertIn('punto de referencia', datos['frase_para_el_cliente'])
        self.assertNotIn('📎', datos['frase_para_el_cliente'])

    def test_las_frases_son_de_usted(self):
        frases = [self.varios()['frase_para_el_cliente'], self.una(lugar='pruebaxx zzz')['frase_para_el_cliente'],
                  self.una(no_es_ninguno=True)['frase_para_el_cliente'],
                  self.una(lugar='Costa Inventada')['frase_para_el_cliente'],
                  self.env['brian.herramientas']._j_envio_sin_lugar_cerca()['frase_para_el_cliente']]
        for frase in frases:
            with self.subTest(frase=frase):
                for tuteo in ('tuyo', 'dices', 'tu ubicación', ' te ', 'quieres'):
                    self.assertNotIn(tuteo, frase.lower())

    # ------------------------------------------------------------------
    # Lo recordado vence o lo reemplaza otra búsqueda
    # ------------------------------------------------------------------

    def envejecer(self, horas, conv=None):
        conv = conv or self.conv
        memoria = dict(conv.envio_eleccion or {})
        antes = fields.Datetime.to_string(fields.Datetime.now() - timedelta(hours=horas))
        if 'opciones_el' in memoria:
            memoria['opciones_el'] = antes
        for clave in ('pendiente', 'confirmado'):
            if memoria.get(clave):
                memoria[clave] = dict(memoria[clave], el=antes)
        conv.sudo().envio_eleccion = memoria

    def test_las_opciones_vencen_a_las_dos_horas(self):
        lista = self.varios()
        self.envejecer(1)
        self.assertEqual(self.una(lugar='1')['estado'], 'confirmar_lugar', 'a la hora todavía valen')
        self.varios()
        self.envejecer(3)
        self.assertEqual(self.una(lugar='1')['estado'], 'sin_lista')
        self.assertEqual(self.una(lugar_id=lista['opciones'][0]['lugar_id'])['estado'], 'lugar_no_ofrecido')

    def test_la_pregunta_sin_contestar_tambien_vence(self):
        pregunta = self.una(lugar='Costa Inventada')
        self.envejecer(3)
        datos = self.una(lugar_id=pregunta['lugar']['lugar_id'], lugar_confirmado=True)
        self.assertEqual(datos['estado'], 'lugar_no_ofrecido')
        self.sin_cifras(datos)

    def test_otra_busqueda_reemplaza_la_lista(self):
        self.varios()
        self.assertEqual(self.una(lugar='Costa Inventada')['estado'], 'confirmar_lugar')
        self.assertEqual(self.una(lugar='la 2')['estado'], 'sin_lista', 'la lista de antes ya no vale')
        self.assertEqual(self.una(lugar_id=self.duo.id)['estado'], 'lugar_no_ofrecido')

    # ------------------------------------------------------------------
    # El esquema para Juan
    # ------------------------------------------------------------------

    def test_el_esquema_trae_lugar_confirmado_y_no_es_ninguno(self):
        catalogo = {t['name']: t for t in self.env['brian.herramientas'].with_user(self.juan).catalogo()}
        propiedades = catalogo['juan_cotizar_envio']['input_schema']['properties']
        self.assertEqual(propiedades['lugar_confirmado']['type'], 'boolean')
        self.assertIn('confirmar_lugar', propiedades['lugar_confirmado']['description'])
        self.assertEqual(propiedades['no_es_ninguno']['type'], 'boolean')
        self.assertIn('varios', propiedades['lugar_id']['description'])
        spec = self.env['brian.herramientas']._todas()['juan_cotizar_envio']
        self.assertLess(len(spec['descripcion']), 260)


@tagged('post_install', '-at_install')
class TestNoSeLeRepiteLaPregunta(EnviosJuanCase):
    """Lo del 30 de diciembre (conversaciones 487, 638, 711 y 736): escogió de la lista y le volvió la misma lista, dio
    su barriada con su corregimiento y le ofrecieron comercios, dijo «soy de …» y entendió que no se llegaba."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Lugar = cls.env['dcasa.envio.lugar'].with_user(cls.gerencia)
        cls.escuelas = cls.Lugar.create([
            {'name': f'Escuela Inventada {cual}', 'tipo': 'referencia', 'corr': corr, 'dist': 'Panamá', 'km': km}
            for cual, corr, km in (('Norte', 'Monte Prisma', 12.0), ('Sur', 'Parque Lejano', 25.0),
                                   ('Este', 'Monte Prisma', 38.0))])

    def dice(self, texto, hace=0):
        self.registrar(texto, id_externo=self.conv.id_externo, ts=fields.Datetime.now() + timedelta(seconds=1 - hace))

    def test_su_numero_vale_aunque_el_modelo_mande_otra_cosa(self):
        lista = self.una(lugar='escuela inventada')
        self.assertEqual(lista['estado'], 'varios', lista)
        segunda = lista['opciones'][1]
        self.dice('2')
        datos = self.una(lugar='escuela inventada')          # el modelo repite lo primero que ella escribió
        self.assertEqual(datos['estado'], 'precio', datos)
        self.assertEqual(datos['lugar']['lugar_id'], segunda['lugar_id'])

    def test_lo_ultimo_que_escribio_manda_sobre_su_numero(self):
        for correccion, posicion in (('ay no, el primero', 0), ('no, mejor la 3', 2), ('perdón, la 1', 0),
                                     ('no, mejor Escuela Inventada {nombre}', 0)):
            for modelo in ('numero', 'texto', 'id'):        # lo que mande el modelo no cambia lo que ella dijo
                with self.subTest(correccion=correccion, modelo=modelo):
                    self.conv.sudo().envio_eleccion = False
                    self.conv.mensaje_ids.sudo().filtered(lambda m: m.autor == 'cliente').ts = '2026-01-01 10:00:00'
                    opciones = self.una(lugar='escuela inventada')['opciones']
                    texto = correccion.format(nombre=opciones[posicion]['nombre'].split()[-1])
                    self.dice('2', hace=1)
                    self.dice(texto)
                    datos = self.una(**{'numero': {'lugar': '2'}, 'texto': {'lugar': texto},
                                        'id': {'lugar_id': opciones[1]['lugar_id']}}[modelo])
                    self.assertEqual((datos['estado'], datos.get('lugar', {}).get('lugar_id')),
                                     ('precio', opciones[posicion]['lugar_id']), datos)

    def test_si_se_corrige_con_otro_lugar_no_se_cotiza_su_numero(self):
        opciones = self.una(lugar='escuela inventada')['opciones']
        self.dice('2', hace=1)
        self.dice('no, mejor Costa Inventada')
        for argumentos in ({'lugar': '2'}, {'lugar_id': opciones[1]['lugar_id']}):
            datos = self.una(**argumentos)
            self.assertEqual(datos['estado'], 'varios', 'no quedó claro: se le pregunta')
            self.assertNotIn('$', json.dumps(datos, ensure_ascii=False))
        datos = self.una(lugar='no, mejor Costa Inventada')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', self.costa.id))

    def test_lo_que_no_la_corrige_no_le_quita_su_numero(self):
        for despues in ('gracias', '¿cuánto sale?', 'no sé si llega hoy', 'por favor'):
            with self.subTest(despues=despues):
                self.conv.sudo().envio_eleccion = False
                self.conv.mensaje_ids.sudo().filtered(lambda m: m.autor == 'cliente').ts = '2026-01-01 10:00:00'
                segunda = self.una(lugar='escuela inventada')['opciones'][1]
                self.dice('2', hace=1)
                self.dice(despues)
                self.assertEqual(self.una(lugar='2')['lugar']['lugar_id'], segunda['lugar_id'])

    def test_ya_te_dije_y_el_numero(self):
        segunda = self.una(lugar='escuela inventada')['opciones'][1]
        self.dice('ya te dije, la 2')
        self.assertEqual(self.una(lugar='ya te dije, la 2')['lugar']['lugar_id'], segunda['lugar_id'])

    def test_el_confirmado_dicho_mas_corto_no_vuelve_a_la_lista(self):
        self.envio(lugar=self.escuelas[1].name)
        datos = self.una(lugar='escuela inventada')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', self.escuelas[1].id))

    def test_su_barriada_y_su_corregimiento_en_cualquier_orden(self):
        barriada = self.Lugar.create({'name': 'Loma Ficticia', 'tipo': 'barrio', 'corr': '30 de Prueba',
                                      'dist': 'Panamá', 'km': 20.0})
        self.Lugar.create([{'name': nombre, 'tipo': 'referencia', 'corr': '30 de Prueba', 'dist': 'Panamá', 'km': km}
                           for nombre, km in (('parque de Loma Ficticia', 21.0), ('Mini Super Loma Ficticia', 30.0))])
        for texto in ('La 30 de prueba _ loma ficticia', 'Loma Ficticia, 30 de Prueba', 'barriada loma ficticia'):
            with self.subTest(texto=texto):
                self.conv.sudo().envio_eleccion = False
                datos = self.una(lugar=texto)
                self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('confirmar_lugar', barriada.id))

    def test_solo_el_distrito_si_llegamos_y_cual_barriada(self):
        self.Lugar.create([{'name': f'Sector {n} de Pueblo Ficticio', 'tipo': 'barrio', 'corr': f'Zona {n}',
                            'dist': 'Pueblo Ficticio', 'km': 20.0 + n} for n in range(1, 5)])
        datos = self.una(lugar='soy de pueblo ficticio')
        self.assertEqual(datos['estado'], 'pedir_barriada', datos)
        self.assertIn('Sí llegamos a Pueblo Ficticio', datos['frase_para_el_cliente'])
        self.assertNotIn('$', json.dumps(datos, ensure_ascii=False))

    def test_si_todos_cuestan_lo_mismo_no_se_le_hace_escoger(self):
        lugares = self.Lugar.create([
            {'name': f'{antes}Rincón Simulado', 'tipo': tipo, 'corr': corr, 'dist': 'Panamá', 'km': 22.0}
            for antes, tipo, corr in (('Farmacia ', 'referencia', 'Monte Prisma'),
                                      ('Altos de ', 'barrio', 'Parque Lejano'))])
        datos = self.una(lugar='rincon simulado')
        self.assertEqual((datos['estado'], datos['lugar']['lugar_id']), ('precio', lugares[1].id), datos)
        self.conv.sudo().envio_eleccion = False
        lugares[0].sudo().km = 45.0                         # uno cuesta distinto: hay que preguntar cuál
        self.assertEqual(self.una(lugar='rincon simulado')['estado'], 'varios')

    def test_con_una_palabra_que_no_es_del_lugar_no_se_supone_el_precio(self):
        self.Lugar.create([{'name': f'Rincón Simulado {n}', 'tipo': 'barrio', 'corr': 'Monte Prisma', 'dist': 'Panamá',
                            'km': 22.0} for n in ('A1', 'B2')])
        self.assertNotEqual(self.una(lugar='rincon simulado de los pinos')['estado'], 'precio')


@tagged('post_install', '-at_install')
class TestElLugarDeConfianza(EnviosJuanCase):
    """El chat de la tienda (sin conversación) sigue como antes: no hay dónde recordar, ni a quién preguntarle."""

    def test_sin_conversacion_el_precio_sale_como_antes(self):
        resultado = self.env['brian.herramientas'].with_user(self.juan).ejecutar(
            'juan_cotizar_envio', {'lugar': 'Costa Inventada'}, canal='juan')
        self.assertEqual(resultado['datos']['estado'], 'precio')
        lugar_id = self.env['brian.herramientas'].with_user(self.juan).ejecutar(
            'juan_cotizar_envio', {'lugar_id': self.costa.id}, canal='juan')
        self.assertEqual(lugar_id['datos']['estado'], 'precio')
        ninguno = self.env['brian.herramientas'].with_user(self.juan).ejecutar(
            'juan_cotizar_envio', {'no_es_ninguno': True}, canal='juan')
        self.assertEqual(ninguno['datos']['estado'], 'pedir_referencia', 'en la tienda no hay pin')
