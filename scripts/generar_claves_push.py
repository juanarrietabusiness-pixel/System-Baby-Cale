#!/usr/bin/env python3
"""Genera un par de claves VAPID nuevo para los avisos push de «Mis entregas» (docs/CHOFERES.md, «Avisos en el celular»)

    python3 scripts/generar_claves_push.py

Imprime las dos claves en la pantalla y NADA MÁS: no escribe ningún archivo. Cópialas directo a donde van (los secretos
de Cloudflare del Worker, o tu entorno local) y borra la pantalla. **Nunca** las pegues en el repositorio, en un chat ni
en un correo. Solo hace falta la librería ``cryptography`` (la misma que ya usa Odoo)."""
import importlib.util
from pathlib import Path

RUTA = Path(__file__).resolve().parent.parent / 'addons' / 'dcasa_choferes' / 'motor' / 'push.py'
especificacion = importlib.util.spec_from_file_location('motor_push_choferes', RUTA)
motor = importlib.util.module_from_spec(especificacion)
especificacion.loader.exec_module(motor)

if __name__ == '__main__':
    privada, publica = motor.generar_claves()
    print('Pega estas tres variables en el entorno (secretos de Cloudflare del Worker).')
    print('No las guardes en el repositorio.\n')
    print(f'{motor.VAR_PUBLICA}={publica}')
    print(f'{motor.VAR_PRIVADA}={privada}')
    print(f'{motor.VAR_SUJETO}=mailto:<un correo de la tienda>   # o una dirección https de la tienda')
