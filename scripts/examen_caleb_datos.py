# ruff: noqa: F821  (`env` lo inyecta `odoo-bin shell`)
"""Datos de la base del examen de Caleb (scripts/examen_caleb.sh). Se ejecuta con `odoo-bin shell`.

Solo para la base local del examen. Deja:

* la clave del administrador y una vendedora (llegan por variables de entorno generadas al momento);
* `web.base.url` = https://babycaleb.com, como en producción;
* una pasarela de pago de prueba publicada (la de demostración de Odoo), para que el enlace de pago exista como en vivo;
* si hay una carpeta con la copia de lo que Caleb ve en vivo (EXAMEN_FIXTURE: catálogo, existencias, combos, envíos,
  conocimiento y ajustes), la carga. Esa carpeta NO está en el repositorio: son los textos y ajustes del negocio.
"""

import json
import os

from odoo import Command

CLAVE_ADMIN = os.environ["INTEGRACION_CLAVE_ADMIN"]
CLAVE_VENDEDORA = os.environ["INTEGRACION_CLAVE_VENDEDORA"]
FIXTURE = os.environ.get("EXAMEN_FIXTURE", "")
PNG = b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="

parametros = env["ir.config_parameter"].sudo()
parametros.set_param("web.base.url", "https://babycaleb.com")
parametros.set_param("web.base.url.freeze", "True")

env.ref("base.user_admin").write({"login": "admin", "password": CLAVE_ADMIN})
vendedora = env["res.users"].search([("login", "=", "vendedora_integra")])
if vendedora:
    vendedora.write({"password": CLAVE_VENDEDORA})
else:
    vendedora = (
        env["res.users"]
        .with_context(no_reset_password=True)
        .create(
            {
                "name": "Vendedora Examen",
                "login": "vendedora_integra",
                "password": CLAVE_VENDEDORA,
                "group_ids": [
                    Command.set([env.ref("base.group_user").id, env.ref("sales_team.group_sale_salesman").id])
                ],
            }
        )
    )


def leer(nombre):
    ruta = os.path.join(FIXTURE, nombre)
    if not FIXTURE or not os.path.exists(ruta):
        return None
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


# ── La identidad del negocio, como la aplica el arranque de producción (docker/negocio.env y docker/entrypoint.sh) ──
# DCASA_COBRA_ITBMS=0 (los precios de lista son los finales) y DCASA_TIENDA_FISICA=0 (solo en línea).
from odoo.addons.dcasa_base import aplicar_sin_itbms  # noqa: E402

print(f"Sin ITBMS: {aplicar_sin_itbms(env)} productos")
print("Sin tienda física:", ", ".join(env["website"]._dcasa_aplicar_sin_tienda_fisica()) or "nada que apagar")

# ── La pasarela de pago de prueba ────────────────────────────────────────────
demo = env["payment.provider"].sudo().search([("code", "=", "demo")], limit=1)
if demo and demo.state == "disabled":
    demo.write({"state": "test", "is_published": True})
print(
    "Pasarelas:",
    [(p.code, p.state, p.is_published) for p in env["payment.provider"].sudo().search([("state", "!=", "disabled")])],
)

# ── Fotos: en vivo los productos publicados tienen foto; aquí, un píxel ──────
for plantilla in env["product.template"].sudo().search([("sale_ok", "=", True), ("image_1920", "=", False)]):
    plantilla.image_1920 = PNG

exec(open(os.path.join(os.environ["EXAMEN_RAIZ"], "scripts", "examen_caleb_fixture.py"), encoding="utf-8").read())  # noqa: S102

print(f"Sin ITBMS (tras la copia): {aplicar_sin_itbms(env)} productos")
env.cr.commit()
print("Datos del examen listos.")
