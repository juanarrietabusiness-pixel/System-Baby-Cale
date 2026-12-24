"""El service worker de «Mis entregas» (``static/src/sw.js``) corrido de verdad con Node, con un navegador de mentira:
siempre muestra un aviso (aunque llegue vacío o dañado: Safari quita el permiso si no), tocar el aviso abre
``/choferes/disponibles`` (la pestaña de los pedidos por tomar; rediseño del 23 dic 2026) y nunca otra dirección, y
no guarda ni contesta nada. Si el equipo no tiene Node, la prueba se salta."""
import json
import shutil
import subprocess
from pathlib import Path

from odoo.tests import BaseCase, tagged

SW = Path(__file__).resolve().parent.parent / 'static' / 'src' / 'sw.js'
AVISOS = Path(__file__).resolve().parent.parent / 'static' / 'src' / 'avisos.js'

BANCO = r"""
const vm = require('vm');
const fs = require('fs');
const codigo = fs.readFileSync(process.argv[1], 'utf8');
const oyentes = {};
const mostradas = [];
const abiertas = [];
let ventanas = [];
const falso = {
  location: { origin: 'https://tienda.invalid' },
  addEventListener: (tipo, fn) => { oyentes[tipo] = fn; },
  skipWaiting: () => 'listo',
  clients: { claim: () => Promise.resolve(), matchAll: async () => ventanas,
             openWindow: async (url) => { abiertas.push(url); return {}; } },
  registration: { showNotification: async (titulo, opciones) => { mostradas.push({ titulo, opciones }); } },
};
vm.runInNewContext(codigo, { self: falso, URL, Promise });

async function evento(datos) {
  const esperas = [];
  const cerradas = [];
  const e = { data: datos, notification: { close: () => cerradas.push(1) }, waitUntil: (p) => esperas.push(p) };
  return { e, esperas, cerradas };
}
async function push(datos) {
  mostradas.length = 0;
  const { e, esperas } = await evento(datos);
  oyentes.push(e);
  await Promise.all(esperas);
  return mostradas.slice();
}
async function clic(listaDeVentanas) {
  abiertas.length = 0;
  ventanas = listaDeVentanas;
  const { e, esperas, cerradas } = await evento(null);
  oyentes.notificationclick(e);
  await Promise.all(esperas);
  return { abiertas: abiertas.slice(), cerradas: cerradas.length };
}
const ventana = (url, registro) => ({
  url, focus: async () => { registro.push('foco ' + url); return ventana(url, registro); },
  navigate: async (destino) => { registro.push('navega ' + destino); },
});

(async () => {
  const salida = {};
  salida.oyentes = Object.keys(oyentes).sort();
  salida.completo = await push({ json: () => ({ titulo: "Baby Caleb · Pedido nuevo",
                                                cuerpo: 'Hay un pedido nuevo en Zona Uno.',
                                                url: '/choferes', tag: 'oferta-7' }) });
  salida.vacio = await push(null);
  salida.danado = await push({ json: () => { throw new Error('no es JSON'); } });
  salida.arreglo = await push({ json: () => [1, 2, 3] });
  salida.numero = await push({ json: () => 42 });
  salida.tipos = await push({ json: () => ({ titulo: 5, cuerpo: {}, tag: ['x'] }) });
  salida.largo = await push({ json: () => ({ titulo: 'T'.repeat(500), cuerpo: 'C'.repeat(900),
                                             tag: 'E'.repeat(300) }) });
  salida.ajeno = await push({ json: () => ({ titulo: 'x', cuerpo: 'y', url: 'https://evil.example/robar' }) });
  salida.sinVentanas = await clic([]);
  const registro = [];
  salida.conVentana = await clic([ventana('https://tienda.invalid/choferes/entregas', registro)]);
  salida.registro = registro.slice();
  const registro2 = [];
  salida.deOtroSitio = await clic([ventana('https://evil.example/choferes/entregas', registro2),
                                   ventana('https://tienda.invalid/shop', registro2)]);
  salida.registro2 = registro2.slice();
  const registro3 = [];
  salida.laEntrada = await clic([ventana('https://tienda.invalid/choferes', registro3)]);
  salida.registro3 = registro3.slice();
  salida.escuchaFetch = typeof oyentes.fetch;
  console.log(JSON.stringify(salida));
})().catch((error) => { console.error(error); process.exit(1); });
"""


@tagged('post_install', '-at_install')
class TestServiceWorkerDeLosAvisos(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        node = shutil.which('node')
        if not node:
            cls.salida = None
            return
        resultado = subprocess.run([node, '-e', BANCO, '--', str(SW)],
                                   capture_output=True, text=True, timeout=60, check=False)
        if resultado.returncode:
            raise AssertionError(f'El banco de Node falló: {resultado.stderr[-800:]}')
        cls.salida = json.loads(resultado.stdout)

    def setUp(self):
        super().setUp()
        if self.salida is None:
            self.skipTest('Node no está instalado en este equipo')

    def test_los_oyentes_son_los_que_hacen_falta(self):
        self.assertEqual(self.salida['oyentes'], ['activate', 'fetch', 'install', 'notificationclick', 'push'])

    def test_muestra_el_aviso_que_manda_el_servidor(self):
        (aviso,) = self.salida['completo']
        self.assertEqual(aviso['titulo'], "Baby Caleb · Pedido nuevo")
        opciones = aviso['opciones']
        self.assertEqual(opciones['body'], 'Hay un pedido nuevo en Zona Uno.')
        self.assertEqual(opciones['tag'], 'oferta-7')
        self.assertEqual(opciones['data'], {'url': '/choferes/disponibles'})
        self.assertEqual(opciones['icon'], '/dcasa_choferes/static/src/img/chofer-192.png')
        self.assertEqual(opciones['lang'], 'es')

    def test_siempre_muestra_algo_aunque_llegue_vacio_o_danado(self):
        for caso in ('vacio', 'danado', 'arreglo', 'numero', 'tipos'):
            with self.subTest(caso):
                (aviso,) = self.salida[caso]
                self.assertEqual(aviso['titulo'], "Baby Caleb · Pedido nuevo")
                self.assertEqual(aviso['opciones']['body'], 'Hay un pedido nuevo. Ábrelo y tómalo si puedes llevarlo.')
                self.assertNotIn('tag', aviso['opciones'], 'una etiqueta que no es texto no se usa')

    def test_lo_largo_se_recorta(self):
        (aviso,) = self.salida['largo']
        self.assertEqual(len(aviso['titulo']), 80)
        self.assertEqual(len(aviso['opciones']['body']), 200)
        self.assertEqual(len(aviso['opciones']['tag']), 64)

    def test_lo_que_llegue_no_decide_a_donde_se_va(self):
        (aviso,) = self.salida['ajeno']
        self.assertEqual(aviso['opciones']['data'], {'url': '/choferes/disponibles'})

    def test_tocar_el_aviso_abre_choferes(self):
        self.assertEqual(self.salida['sinVentanas'], {'abiertas': ['/choferes/disponibles'], 'cerradas': 1})

    def test_si_ya_hay_una_ventana_de_choferes_la_trae_al_frente_y_la_lleva_a_la_lista(self):
        self.assertEqual(self.salida['conVentana'], {'abiertas': [], 'cerradas': 1})
        self.assertEqual(self.salida['registro'], ['foco https://tienda.invalid/choferes/entregas',
                                                   'navega /choferes/disponibles'])
        self.assertEqual(self.salida['laEntrada']['abiertas'], [])
        self.assertEqual(self.salida['registro3'], ['foco https://tienda.invalid/choferes',
                                                    'navega /choferes/disponibles'])

    def test_una_ventana_de_otro_sitio_o_de_otra_parte_de_la_tienda_no_cuenta(self):
        self.assertEqual(self.salida['deOtroSitio'], {'abiertas': ['/choferes/disponibles'], 'cerradas': 1})
        self.assertEqual(self.salida['registro2'], [])

    def test_no_contesta_peticiones(self):
        self.assertEqual(self.salida['escuchaFetch'], 'function', 'lo pide Chrome para ofrecer instalar la app')
        codigo = SW.read_text()
        self.assertNotIn('respondWith', codigo)
        self.assertNotIn('caches.', codigo)

    def test_los_dos_scripts_son_javascript_valido(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node no está instalado en este equipo')
        for archivo in (SW, AVISOS):
            with self.subTest(archivo.name):
                resultado = subprocess.run([node, '--check', str(archivo)], capture_output=True, text=True, check=False)
                self.assertEqual(resultado.returncode, 0, resultado.stderr)
