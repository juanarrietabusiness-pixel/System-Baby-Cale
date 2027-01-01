# ruff: noqa: F821  (lo ejecuta scripts/examen_caleb_datos.py dentro de `odoo-bin shell`: `env`, `leer`, `Command`, `PNG` vienen de ahí)
"""Carga en la base del examen la copia de lo que Caleb ve en vivo: EXAMEN_FIXTURE/fixture.json (si existe).

Ese archivo NO está en el repositorio: son los textos, los ajustes y las existencias del negocio, leídos de producción
solo con herramientas de consulta. Sin él, el examen corre con los datos de fábrica del módulo (sirve para comprobar el
recorrido, no para la nota). Su forma:

  ajustes        {campo de dcasa.juan.ajustes: valor}
  variantes      [{codigo, talla (nombre de la talla como está en vivo), presentacion, precio}]
  existencias    {codigo: cuántas hay}         publicados {codigo: sí/no}        descripciones {codigo: texto de venta}
  regalo         {codigo, nombre, existencias, como (código del producto del que copia la ficha)}
  combos         [{nombre, precio, publicado, partes: [{nombre, codigos: [...]}]}]
  envios         el archivo de lugares y tarifa (la forma de Envíos › Tarifa › Cargar del archivo)
  conocimiento   [{titulo, contenido, etiquetas, siempre_a_la_vista, fuente}]
"""

import base64
import json

datos = leer("fixture.json")
if datos:
    Variante = env["product.product"].sudo().with_context(active_test=False)

    def variante(codigo):
        v = Variante.search([("default_code", "=", codigo)], limit=1)
        if not v:
            raise SystemExit(f"El fixture nombra {codigo} y no existe en la base del examen.")
        return v

    # ── Ajustes de Caleb ─────────────────────────────────────────────────────
    A = env["dcasa.juan.ajustes"].sudo().search([], limit=1)
    A.write({k: v for k, v in datos.get("ajustes", {}).items() if k in A._fields})

    # ── Tallas: el nombre como está en vivo, la presentación y el precio ─────
    for d in datos.get("variantes", []):
        v = variante(d["codigo"])
        v.dcasa_presentacion = d["presentacion"]
        if abs(v.lst_price - d["precio"]) > 0.005:
            raise SystemExit(
                f"Precio distinto en {d['codigo']}: aquí {v.lst_price}, en vivo {d['precio']}. "
                "Se revisa a mano: el examen no cambia precios."
            )
        ptav = v.product_template_attribute_value_ids[:1]
        if ptav and ptav.name != d["talla"]:
            # En vivo cada producto tiene sus propias tallas («RN · 2–5 kg · 160 pañales»); de fábrica las comparten.
            # Odoo no deja cambiarle el valor a una variante que ya existe: en esta base de examen se hace por SQL.
            valor = (
                env["product.attribute.value"]
                .sudo()
                .create(
                    {
                        "name": d["talla"],
                        "attribute_id": ptav.attribute_id.id,
                        "sequence": ptav.product_attribute_value_id.sequence,
                    }
                )
            )
            linea = ptav.attribute_line_id
            env.flush_all()
            env.cr.execute(
                "UPDATE product_template_attribute_value SET product_attribute_value_id = %s WHERE id = %s",
                (valor.id, ptav.id),
            )
            env.cr.execute(
                "UPDATE product_attribute_value_product_template_attribute_line_rel "
                "SET product_attribute_value_id = %s "
                "WHERE product_template_attribute_line_id = %s AND product_attribute_value_id = %s",
                (valor.id, linea.id, ptav.product_attribute_value_id.id),
            )
            env.invalidate_all()
    for codigo, texto in datos.get("descripciones", {}).items():
        variante(codigo).product_tmpl_id.description_sale = texto
    for codigo, publicado in datos.get("publicados", {}).items():
        variante(codigo).product_tmpl_id.is_published = publicado

    # ── El paquete de regalo de la promoción ─────────────────────────────────
    regalo = datos.get("regalo")
    if regalo and not Variante.search([("default_code", "=", regalo["codigo"])]):
        base = variante(regalo["como"]).product_tmpl_id
        env["product.template"].sudo().create(
            {
                "name": regalo["nombre"],
                "default_code": regalo["codigo"],
                "type": base.type,
                "is_storable": True,
                "list_price": 0.0,
                "sale_ok": True,
                "purchase_ok": False,
                "categ_id": base.categ_id.id,
                "taxes_id": [Command.set(base.taxes_id.ids)],
                "is_published": False,
                "image_1920": PNG,
            }
        )
        datos.setdefault("existencias", {})[regalo["codigo"]] = regalo.get("existencias", 0)

    # ── Existencias ──────────────────────────────────────────────────────────
    almacen = env["stock.warehouse"].sudo().search([], limit=1)
    for codigo, hay in datos.get("existencias", {}).items():
        v = variante(codigo)
        falta = hay - v.with_context(warehouse_id=almacen.id).qty_available
        if falta:
            env["stock.quant"].sudo()._update_available_quantity(v, almacen.lot_stock_id, falta)

    # ── Combos ───────────────────────────────────────────────────────────────
    Plantilla = env["product.template"].sudo().with_context(active_test=False)
    impuestos = variante("WIPESNAT").product_tmpl_id.taxes_id
    for c in datos.get("combos", []):
        if Plantilla.search([("name", "=", c["nombre"]), ("type", "=", "combo")]):
            continue
        grupos = (
            env["product.combo"]
            .sudo()
            .create(
                [
                    {
                        "name": parte["nombre"],
                        "sequence": n * 10,
                        "combo_item_ids": [
                            Command.create({"product_id": variante(codigo).id}) for codigo in parte["codigos"]
                        ],
                    }
                    for n, parte in enumerate(c["partes"], start=1)
                ]
            )
        )
        Plantilla.create(
            {
                "name": c["nombre"],
                "type": "combo",
                "sale_ok": True,
                "purchase_ok": False,
                "list_price": c["precio"],
                "combo_ids": [Command.set(grupos.ids)],
                "taxes_id": [Command.set(impuestos.ids)],
                "is_published": bool(c.get("publicado")),
                "image_1920": PNG,
            }
        )

    # ── Envíos: lugares y tarifa ─────────────────────────────────────────────
    if datos.get("envios") and not env["dcasa.envio.lugar"].sudo().search_count([]):
        asistente = (
            env["dcasa.envio.importar"]
            .sudo()
            .create(
                {
                    "archivo": base64.b64encode(json.dumps(datos["envios"], ensure_ascii=False).encode("utf-8")),
                    "nombre_archivo": "envios-examen.json",
                    "cargar_lugares": True,
                    "cargar_tarifa": True,
                }
            )
        )
        asistente.action_cargar()
        env["dcasa.envio.tarifa"].sudo().search([], limit=1)._aprobar()

    # ── Conocimiento ─────────────────────────────────────────────────────────
    if datos.get("conocimiento"):
        C = env["dcasa.conocimiento"].sudo().with_context(active_test=False)
        C.search([]).unlink()
        fuentes = dict(C._fields["fuente"].selection)
        for n in datos["conocimiento"]:
            C.create(
                {
                    "titulo": n["titulo"],
                    "contenido": n["contenido"],
                    "etiquetas": n.get("etiquetas") or False,
                    "activo": True,
                    "siempre_a_la_vista": bool(n.get("siempre_a_la_vista")),
                    "fuente": n.get("fuente") if n.get("fuente") in fuentes else "manual",
                }
            )

    print(
        "Copia de lo que Caleb ve en vivo ({}): {} tallas, {} combos, {} lugares de envío, "
        "{} notas ({} siempre a la vista).".format(
            datos.get("tomado", "?")[:10],
            len(datos.get("variantes", [])),
            Plantilla.search_count([("type", "=", "combo")]),
            env["dcasa.envio.lugar"].sudo().search_count([]),
            len(datos.get("conocimiento", [])),
            sum(1 for n in datos.get("conocimiento", []) if n.get("siempre_a_la_vista")),
        )
    )
else:
    print("Sin copia de producción (EXAMEN_FIXTURE/fixture.json): el examen corre con los datos de fábrica.")
