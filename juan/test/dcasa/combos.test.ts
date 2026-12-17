/**
 * Los productos «Combo» de Odoo (plan del dueño, 2026-12-17): la guardia de Caleb y la del seguimiento tienen que aceptar el precio del
 * combo y las tallas que se escogen en él (un buen mensaje «Combo Nube talla S a $30.00» no se descarta) y seguir frenando una talla
 * agotada del combo. Odoo manda un combo como un producto con tallas («variantes»: una por talla, con el precio y la etiqueta del combo
 * con esa talla) y, en la ficha de una parte, los combos que la llevan («combos»).
 *
 * Productos, códigos y cifras de PRUEBA: nada de aquí es un precio, un producto ni un dato real.
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO } from "../../src/config";
import { promptEstable } from "../../src/dcasa/prompt";
import { analizar, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { tallasSinRespaldo } from "../../src/dcasa/seguimiento";
import type { CatalogoDelTurno } from "../../src/dcasa/tallas";
import { CatalogoVisto, catalogoConMemoria, guardarEnLaMemoria, leerMemoriaDelCatalogo, memoriaComoTexto, preciosDelCatalogo } from "../../src/motor/catalogo";

// ver_producto del combo, como lo arma Odoo (herramientas_juan_combos.py).
const COMBO = {
  nombre: "Combo Nube de Prueba",
  codigo: "ZZ-CNUBE",
  precio: 30,
  precio_texto: "$30.00",
  disponibilidad: "disponible",
  es_combo: true,
  partes: [
    { nombre: "Pañal", disponibilidad: "disponible", producto: "Pañales Nube de Prueba", opciones: [{ opcion: "RN", disponibilidad: "disponible" }, { opcion: "S", disponibilidad: "pocas" }, { opcion: "M", disponibilidad: "agotado" }] },
    { nombre: "Toallitas", disponibilidad: "disponible", producto: "Toallitas Nube de Prueba", presentacion: "caja de 3 paquetes de 80 toallitas" },
  ],
  precio_varia_por_talla: false,
  variantes: [
    { opcion: "RN", precio: 30, precio_texto: "$30.00", disponibilidad: "disponible", presentacion: "Pañales caja de 40 + caja de 3 paquetes de 80 toallitas" },
    { opcion: "S", precio: 30, precio_texto: "$30.00", disponibilidad: "pocas", presentacion: "Pañales caja de 36 + caja de 3 paquetes de 80 toallitas" },
    { opcion: "M", precio: 30, precio_texto: "$30.00", disponibilidad: "agotado", presentacion: "Pañales caja de 32 + caja de 3 paquetes de 80 toallitas" },
  ],
};

// ver_producto de una parte (el pañal suelto) con el combo que la lleva.
const PANAL = {
  nombre: "Pañales Nube de Prueba",
  codigo: "ZZ-PANAL",
  precio: 12,
  precio_texto: "$12.00",
  variantes: [
    { opcion: "RN", precio: 12, precio_texto: "$12.00", disponibilidad: "disponible", presentacion: "Pañales caja de 40" },
    { opcion: "S", precio: 12, precio_texto: "$12.00", disponibilidad: "pocas", presentacion: "Pañales caja de 36" },
    { opcion: "M", precio: 12, precio_texto: "$12.00", disponibilidad: "agotado", presentacion: "Pañales caja de 32" },
  ],
  combos: [{ nombre: "Combo Nube de Prueba", codigo: "ZZ-CNUBE", precio: 30, precio_texto: "$30.00", disponibilidad: "disponible", tallas_de_este_producto: ["RN", "S"] }],
};

function catalogo(...fichas: Record<string, unknown>[]): CatalogoDelTurno {
  const c = new CatalogoVisto();
  for (const f of fichas) c.anotar("ver_producto", f);
  return c.vista();
}

const ctx = (cat: CatalogoDelTurno): ContextoRevision => ({
  preciosProducto: new Set(),
  // Las cifras ya «conocidas» (como las de una herramienta de este turno): lo que se mira es si el catálogo las respalda para esa talla.
  cifrasConocidas: new Set([12, 30]),
  cifrasDeProducto: new Set(),
  catalogo: cat,
});

const tipos = (texto: string, cat: CatalogoDelTurno) => analizar(texto, ctx(cat)).graves.map((g) => g.tipo);

describe("el combo visto por su cuenta: sus tallas y su precio", () => {
  it("lo anota como un producto con tallas (las de la parte que se escoge) y su precio", () => {
    const [combo] = catalogo(COMBO).productos;
    expect(combo.codigo).toBe("ZZ-CNUBE");
    expect(combo.tallas.map((t) => [t.opcion, t.precio, t.disponibilidad])).toEqual([
      ["RN", 30, "disponible"],
      ["S", 30, "pocas"],
      ["M", 30, "agotado"],
    ]);
  });

  it("un buen mensaje del combo en talla S pasa", () => {
    const cat = catalogo(PANAL, COMBO);
    expect(tipos("El Combo Nube de Prueba en talla S está a $30.00.", cat)).toEqual([]);
    expect(tipos("El Combo Nube de Prueba (pañales talla S + toallitas) sale en $30.00 por todo.", cat)).toEqual([]);
  });

  it("decir que hay la talla agotada del combo se sigue frenando", () => {
    expect(tipos("Sí, tenemos el Combo Nube de Prueba en talla M disponible.", catalogo(PANAL, COMBO))).toEqual(["talla_agotada"]);
  });
});

describe("el combo ofrecido desde la ficha de una parte («combos»)", () => {
  it("su precio dicho junto a la talla del pañal pasa", () => {
    expect(tipos("Los Pañales Nube de Prueba talla S también vienen en combo con toallitas a $30.00.", catalogo(PANAL))).toEqual([]);
  });

  it("sin ese combo en la ficha, la misma cifra no tiene respaldo (como antes)", () => {
    const { combos: _sin, ...sinCombos } = PANAL;
    expect(tipos("Los Pañales Nube de Prueba talla S también vienen en combo con toallitas a $30.00.", catalogo(sinCombos))).toEqual(["precio_inventado"]);
  });

  it("el precio del combo respalda una cifra y se guarda en la memoria de la conversación", () => {
    const cat = catalogo(PANAL);
    expect(preciosDelCatalogo(cat)).toContain(30);
    const ahora = 1_800_000_000_000;
    const memoria = leerMemoriaDelCatalogo(memoriaComoTexto(guardarEnLaMemoria({ productos: [], kits: [], cuentas: [] }, cat, ahora)), ahora);
    const [panal] = catalogoConMemoria(memoria, { productos: [], kits: [], cuentas: [] }).productos;
    expect(panal.combo).toContain(30);
  });
});

describe("el seguimiento: la talla del combo, solo si hoy hay", () => {
  it("la talla S del combo pasa; la M (agotada) no", () => {
    const hoy = catalogo(COMBO);
    expect(tallasSinRespaldo("¿Le preparo el Combo Nube de Prueba en talla S?", hoy)).toEqual([]);
    expect(tallasSinRespaldo("¿Le preparo el Combo Nube de Prueba en talla M?", hoy)).toEqual(["la M de Combo Nube de Prueba (agotada)"]);
  });
});

describe("el prompt de Caleb: los combos, en corto", () => {
  it("un solo precio por todo, la talla en «opcion» al cotizar y el combo ofrecido desde la ficha de una parte", () => {
    const regla = promptEstable(CONFIG_POR_DEFECTO).split("\n").find((l) => l.startsWith("- Combos:")) ?? "";
    expect(regla).toContain("es_combo");
    expect(regla).toContain("nunca sumes ni restes el precio de las partes");
    expect(regla).toContain("«opcion» = esa talla");
    expect(regla).toContain("Una talla «agotado» no se ofrece");
    expect(regla).toContain("«combos» de ver_producto");
    expect(regla).not.toMatch(/\d/);
  });
});
