"""Arranca Odoo con el reloj corrido a la fecha del examen de Caleb (scripts/examen_caleb.sh).

El examen se corre siempre «el mismo día» (EXAMEN_DESFASE_MS = fecha del examen − ahora), para que la nota de hoy y la
del mes que viene se puedan comparar: los chats de los casos pasaron a fines de diciembre y hablan de «mañana» y
«el 8 de enero».
El reloj sigue andando; solo está corrido. El Worker lleva el mismo desfase (juan/examen/reloj.ts).

Uso: python scripts/examen_caleb_reloj.py <ruta de odoo-bin> [opciones de Odoo…]
"""

import datetime
import os
import runpy
import sys

desfase = int(os.environ.get("EXAMEN_DESFASE_MS") or 0)
if desfase:
    from freezegun import freeze_time

    destino = datetime.datetime.now(datetime.UTC).replace(tzinfo=None) + datetime.timedelta(milliseconds=desfase)
    freeze_time(destino, tick=True).start()

sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
runpy.run_path(sys.argv[0], run_name="__main__")
