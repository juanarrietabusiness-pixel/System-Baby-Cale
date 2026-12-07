"""La pantalla «Agentes de IA» sigue la marca de Baby Caleb (docs/MARCA_BABY_CALEB.md), de día y de noche.

* Sistema plano: sin degradados, sin sombras dramáticas, sin ``!important``.
* Ningún amarillo (la marca no lo tiene).
* El naranja es solo RELLENO y lleva letra navy encima, nunca blanca; Montserrat para todo.
* Ningún color suelto: todo color vive en una variable ``--ag-*`` o detrás de un ``var()`` con su valor de reserva.
* Cada par letra/fondo pasa el contraste AA (4.5:1), en la hoja clara y en la de noche.
* La paleta repite los valores de los tokens del panel (``dcasa_interfaz``): los que comparten nombre de papel valen lo
  mismo.
* La hoja de noche va en el paquete oscuro y NO en el claro."""
import re

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open

CLARA = 'dcasa_brian/static/src/scss/agentes.scss'
OSCURA = 'dcasa_brian/static/src/oscuro/agentes.dark.scss'
TOKENS = 'dcasa_interfaz/static/src/scss/tokens.scss'
TOKENS_OSCUROS = 'dcasa_interfaz/static/src/oscuro/tokens.dark.scss'
# --ag-nombre de esta pantalla → --dc-nombre del panel que hace el mismo papel.
MISMO_PAPEL = {
    'relleno': 'naranja', 'relleno-2': 'naranja-puntero', 'en-relleno': 'en-naranja', 'fondo': 'crema',
    'superficie': 'superficie', 'perla': 'perla', 'linea': 'linea', 'linea-fuerte': 'linea-fuerte', 'tinta': 'tinta',
    'tinta-2': 'tinta-2', 'tinta-3': 'tinta-3',
}
HEX = re.compile(r'#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b')

# (letra, fondo): todo lo que se escribe encima de otra cosa en la pantalla.
PARES = [
    ('tinta', 'superficie'), ('tinta', 'fondo'), ('tinta', 'nieve'),
    ('tinta-2', 'superficie'), ('tinta-2', 'fondo'), ('tinta-2', 'perla'), ('tinta-2', 'nieve'),
    ('marino', 'superficie'), ('marino', 'azul-suave'), ('marino', 'fondo'), ('marino', 'nieve'),
    ('azul', 'superficie'), ('azul', 'azul-suave'), ('azul', 'nieve'), ('azul', 'azul-100'),
    ('azul-fuerte', 'azul-100'), ('azul-fuerte', 'azul-suave'),
    ('en-relleno', 'relleno'), ('en-relleno', 'relleno-2'),
    ('en-rojo', 'rojo'), ('en-rojo', 'rojo-2'),
    ('bien', 'bien-fondo'), ('falta', 'falta-fondo'), ('mal', 'mal-fondo'), ('mal', 'superficie'),
]


def leer(ruta):
    with file_open(ruta) as archivo:
        return archivo.read()


def sin_comentarios(scss):
    return re.sub(r'//[^\n]*', '', scss)


def declaraciones(scss, prefijo):
    """``{nombre: valor}`` de cada ``--<prefijo>-nombre: valor;`` de la hoja."""
    return {nombre: valor.strip() for nombre, valor in
            re.findall(rf'--{prefijo}-([a-z0-9-]+):\s*([^;]+);', sin_comentarios(scss))}


def paleta(de_noche):
    """``{nombre: '#RRGGBB'}`` de cada ``--ag-nombre``; la hoja de noche pisa a la clara, como en el navegador."""
    colores = declaraciones(leer(CLARA), 'ag')
    if de_noche:
        colores.update(declaraciones(leer(OSCURA), 'ag'))
    return {nombre: valor.upper() for nombre, valor in colores.items() if HEX.fullmatch(valor)}


def luminancia(color):
    canales = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineal = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]


def contraste(a, b):
    claro, oscuro = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


@tagged('post_install', '-at_install')
class TestLaMarcaDeAgentes(TransactionCase):

    def test_sistema_plano_y_sin_amarillo(self):
        for ruta in (CLARA, OSCURA):
            with self.subTest(ruta=ruta):
                scss = sin_comentarios(leer(ruta))
                self.assertNotIn('gradient(', scss, 'sistema plano: sin degradados')
                self.assertNotIn('text-shadow', scss, 'sistema plano: sin sombras')
                self.assertNotIn('!important', scss)
                for sombra in re.findall(r'(?<![\w-])box-shadow\s*:\s*([^;]+);', scss):
                    self.assertEqual(sombra.strip(), 'none', 'sistema plano: ninguna sombra')
                self.assertNotRegex(scss, r'(?i)#FED00F|--dc-amarillo|--ag-amarillo|yellow',
                                    'ningún amarillo: la marca de Baby Caleb no lo tiene')

    def test_ningun_color_suelto(self):
        """Un color de verdad (``#RRGGBB``) solo se escribe como valor de una variable ``--ag-*``."""
        for ruta in (CLARA, OSCURA):
            for numero, linea in enumerate(sin_comentarios(leer(ruta)).splitlines(), 1):
                if HEX.search(linea) and not re.match(r'\s*--ag-[a-z0-9-]+:', linea):
                    self.fail(f'{ruta}:{numero} tiene un color suelto: {linea.strip()}')

    def test_la_noche_y_el_dia_pasan_el_contraste_aa(self):
        for etiqueta, colores in (('día', paleta(False)), ('noche', paleta(True))):
            for nombre in {n for par in PARES for n in par}:
                self.assertIn(nombre, colores, f'{etiqueta}: no se pudo resolver --ag-{nombre}')
            for letra, fondo in PARES:
                with self.subTest(modo=etiqueta, letra=letra, fondo=fondo):
                    razon = contraste(colores[letra], colores[fondo])
                    self.assertGreaterEqual(
                        razon, 4.5,
                        f'{etiqueta}: {letra} {colores[letra]} sobre {fondo} {colores[fondo]} = {razon:.2f}')

    def test_la_noche_es_navy_poco_saturado(self):
        """El fondo de noche es el navy profundo de la marca, apagado: la saturación (HSL) queda por debajo de 40 %."""
        oscuro = paleta(True)
        for nombre in ('fondo', 'superficie', 'nieve', 'perla'):
            canales = [int(oscuro[nombre][i:i + 2], 16) / 255 for i in (1, 3, 5)]
            mayor, menor = max(canales), min(canales)
            luz = (mayor + menor) / 2
            saturacion = 0 if mayor == menor else (mayor - menor) / (1 - abs(2 * luz - 1))
            self.assertLess(saturacion, 0.40, f'--ag-{nombre} {oscuro[nombre]} está muy saturado')
            self.assertLess(luz, 0.25, f'--ag-{nombre} {oscuro[nombre]} no es de noche')
            self.assertGreater(canales[2], canales[0], f'--ag-{nombre} {oscuro[nombre]} no tiene tono azul')

    def test_la_paleta_es_la_del_panel(self):
        """Los colores que hacen el mismo papel que un token del panel valen lo mismo, de día y de noche."""
        for etiqueta, mia, panel in (
                ('día', declaraciones(leer(CLARA), 'ag'), declaraciones(leer(TOKENS), 'dc')),
                ('noche', {**declaraciones(leer(CLARA), 'ag'), **declaraciones(leer(OSCURA), 'ag')},
                 {**declaraciones(leer(TOKENS), 'dc'), **declaraciones(leer(TOKENS_OSCUROS), 'dc')})):
            for propio, del_panel in MISMO_PAPEL.items():
                with self.subTest(modo=etiqueta, nombre=propio):
                    self.assertEqual(mia[propio].upper(), panel[del_panel].upper(),
                                     f'--ag-{propio} ya no es --dc-{del_panel}')

    def test_el_naranja_es_relleno_con_letra_navy(self):
        """El naranja de la marca solo rellena (botón principal) y lleva letra navy encima, nunca blanca ni crema."""
        for etiqueta, colores in (('día', paleta(False)), ('noche', paleta(True))):
            with self.subTest(modo=etiqueta):
                self.assertEqual(colores['relleno'], '#EE924A')
                self.assertEqual(colores['en-relleno'], '#1B3246')
                self.assertNotIn('#EE924A', {colores[n] for n in ('tinta', 'tinta-2', 'marino', 'azul', 'linea')},
                                 'el naranja de relleno nunca es letra ni borde')

    def test_las_letras_la_forma_y_el_ritmo_son_los_de_la_marca(self):
        familia = declaraciones(leer(CLARA), 'ag')
        for nombre in ('f-titulo', 'f-sub', 'f-cuerpo'):
            self.assertTrue(familia[nombre].startswith('"Montserrat"'), f'--ag-{nombre}: Montserrat para todo')
        self.assertEqual((familia['radio'], familia['radio-chico']), ('16px', '14px'))
        self.assertNotIn('uppercase', sin_comentarios(leer(CLARA)), 'titulares como frase, no en mayúsculas')
        self.assertTrue(re.match(r'^1[5-9]0ms ', familia['trans']) or familia['trans'].startswith('200ms'),
                        'las transiciones duran entre 150 y 200 ms')
        scss = sin_comentarios(leer(CLARA))
        self.assertIn('tabular-nums', scss, 'los números alinean sus cifras')
        self.assertIn('prefers-reduced-motion: reduce', scss, 'quien pide menos movimiento no ve nada moverse')

    def test_lo_que_se_lee_de_fuera_lleva_respaldo_y_lo_propio_existe(self):
        scss = sin_comentarios(leer(CLARA))
        for nombre, cierre in re.findall(r'var\((--(?!ag-)[a-z0-9-]+)\s*([,)])', scss):
            self.assertEqual(cierre, ',', f'var({nombre}) sin respaldo')
        existentes = set(declaraciones(scss, 'ag'))
        usados = set(re.findall(r'var\(--ag-([a-z0-9-]+)', scss))
        self.assertFalse(usados - existentes, f'esta hoja lee variables que no define: {usados - existentes}')
        # La noche solo redefine nombres que la hoja clara ya tiene.
        oscuros = set(declaraciones(leer(OSCURA), 'ag'))
        self.assertFalse(oscuros - existentes, f'la noche redefine nombres que no existen: {oscuros - existentes}')

    def test_la_hoja_de_noche_va_en_su_paquete(self):
        claro = {ruta for ruta, *_resto in self.env['ir.asset']._get_asset_paths('web.assets_backend', {})}
        noche = {ruta for ruta, *_resto in self.env['ir.asset']._get_asset_paths('web.assets_web_dark', {})}
        self.assertIn(f'/{CLARA}', claro)
        self.assertNotIn(f'/{OSCURA}', claro, 'la hoja de noche no entra en el paquete claro')
        self.assertIn(f'/{OSCURA}', noche)
        self.assertIn(f'/{CLARA}', noche, 'el paquete oscuro parte de la hoja clara')
