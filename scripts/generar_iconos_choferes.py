#!/usr/bin/env python3
"""Genera los íconos de la app instalable de los choferes (docs/CHOFERES.md › «Avisos en el celular»).

Marca: azul #1340B1 de fondo, «Entregas» en blanco (Anton) y una barra naranja #FED00F que solo toca el azul (el
amarillo
nunca toca el blanco). Plano: sin degradados ni sombras. Uso (desde la raíz del repo, con Pillow instalado):

    python3 scripts/generar_iconos_choferes.py

Escribe en addons/dcasa_choferes/static/src/img/: chofer-192.png, chofer-512.png, chofer-maskable-512.png (el contenido
dentro de la zona segura del 80 %), chofer-apple-180.png y chofer-badge-96.png (blanco sobre transparente, para la barra
de estado de Android).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RAIZ / 'addons/dcasa_base/static/src/fonts/Montserrat-Bold.ttf'
SALIDA = RAIZ / 'addons/dcasa_choferes/static/src/img'
NAVY, NARANJA, CREMA = (27, 50, 70), (238, 146, 74), (249, 246, 237)
BASE = 1024          # se dibuja grande y se reduce: bordes limpios


def dibujar(ancho_relativo):
    """El ícono completo a 1024 px: fondo navy, «Entregas» y la barra naranja, centrados; el grupo ocupa
    ``ancho_relativo`` del ancho."""
    lienzo = Image.new('RGB', (BASE, BASE), NAVY)
    pincel = ImageDraw.Draw(lienzo)
    objetivo = BASE * ancho_relativo
    tamano = 100
    while True:
        fuente = ImageFont.truetype(str(FUENTE), tamano)
        izq, arriba, der, abajo = pincel.textbbox((0, 0), 'Entregas', font=fuente)
        if der - izq >= objetivo:
            break
        tamano += 4
    ancho_texto, alto_texto = der - izq, abajo - arriba
    hueco, barra = round(BASE * 0.06 * ancho_relativo / 0.78), round(BASE * 0.09 * ancho_relativo / 0.78)
    alto_grupo = alto_texto + hueco + barra
    y0 = (BASE - alto_grupo) // 2
    pincel.text(((BASE - ancho_texto) // 2 - izq, y0 - arriba), 'Entregas', font=fuente, fill=CREMA)
    ancho_barra = round(ancho_texto * 0.62)
    x_barra = (BASE - ancho_barra) // 2
    y_barra = y0 + alto_texto + hueco
    pincel.rectangle((x_barra, y_barra, x_barra + ancho_barra, y_barra + barra), fill=NARANJA)
    return lienzo


def insignia():
    """Una «E» blanca sobre transparente: Android solo usa la forma (el canal alfa) en la barra de estado."""
    lienzo = Image.new('RGBA', (BASE, BASE), (0, 0, 0, 0))
    pincel = ImageDraw.Draw(lienzo)
    fuente = ImageFont.truetype(str(FUENTE), 800)
    izq, arriba, der, abajo = pincel.textbbox((0, 0), 'E', font=fuente)
    pincel.text(((BASE - (der - izq)) // 2 - izq, (BASE - (abajo - arriba)) // 2 - arriba), 'E', font=fuente,
                fill=(255, 255, 255, 255))
    return lienzo


def guardar(imagen, nombre, lado):
    SALIDA.mkdir(parents=True, exist_ok=True)
    imagen.resize((lado, lado), Image.LANCZOS).save(SALIDA / nombre, optimize=True)
    print(f'{nombre}: {lado}x{lado}')


if __name__ == '__main__':
    normal = dibujar(0.78)
    guardar(normal, 'chofer-512.png', 512)
    guardar(normal, 'chofer-192.png', 192)
    guardar(normal, 'chofer-apple-180.png', 180)
    guardar(dibujar(0.52), 'chofer-maskable-512.png', 512)      # dentro de la zona segura (círculo del 80 %)
    guardar(insignia(), 'chofer-badge-96.png', 96)
