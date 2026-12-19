/**
 * El combo de la talla junto al precio de la caja (2026-12-19, auditoría pedida por el dueño: «precios con un solo dueño»). El precio del
 * combo y el de la promo de las toallitas salen de Odoo (`combo_sugerido` de cada talla o del producto), nunca del conocimiento.
 * Nombres y precios de prueba.
 */
import { describe, expect, it } from "vitest";
import { conElComboDeLaTalla, fraseDelCombo, nombreLegible } from "../../src/dcasa/combo-sugerido";
import type { CatalogoDelTurno, ProductoDelCatalogo } from "../../src/dcasa/tallas";
import { CatalogoVisto, preciosDelCatalogo } from "../../src/motor/catalogo";

const COMBO = { nombre: "COMBO NUBE CIERRE + TOALLITAS", codigo: "DC-COMBO1", precio: 80, precioTexto: "$80.00" };
const PROMO = { nombre: "PROMO TOALLITAS NUBE 1,000", codigo: "DC-PROMO1", precio: 38, precioTexto: "$38.00" };
const talla = (opcion: string, precio: number, combo = true) => ({
  opcion,
  precio,
  otros: [],
  par: null,
  disponibilidad: "disponible" as const,
  presentacion: `caja de 150 (talla ${opcion})`,
  precioTexto: `$${precio.toFixed(2)}`,
  ...(combo ? { combo: COMBO } : {}),
});
const NUBE: ProductoDelCatalogo = {
  nombre: "Pañales Zumo Cierre",
  codigo: "NUBE-PRUEBA",
  precios: [48, 44],
  combo: [80],
  tallas: [talla("S", 48), talla("M", 48), talla("XL", 44, false)],
};
const TOALLITAS: ProductoDelCatalogo = {
  nombre: "Toallitas Zumo Agua",
  codigo: "TOALLA-PRUEBA",
  precios: [42],
  combo: [38],
  tallas: [],
  presentacion: "caja de 500",
  comboSugerido: PROMO,
};
const CATALOGO: CatalogoDelTurno = { productos: [NUBE, TOALLITAS], kits: [], cuentas: [] };

describe("la frase del combo", () => {
  it("con el nombre legible y el precio tal cual Odoo", () => {
    expect(nombreLegible("COMBO NUBE CIERRE + TOALLITAS")).toBe("Combo Nube Cierre + Toallitas");
    expect(nombreLegible("Combo Nube De Prueba")).toBe("Combo Nube De Prueba");
    expect(fraseDelCombo(COMBO)).toBe("También lo tenemos en el Combo Nube Cierre + Toallitas, a $80.00.");
    expect(fraseDelCombo(PROMO)).toBe("También lo tenemos en la Promo Toallitas Nube 1,000, a $38.00.");
  });
});

describe("junto al precio de la caja", () => {
  it("la talla con su precio: el combo va justo después de esa oración", () => {
    const t = "La talla M de Pañales Zumo Cierre está a $48.00 la caja. ¿Le preparo el pedido?";
    expect(conElComboDeLaTalla(t, CATALOGO, [])).toBe(
      "La talla M de Pañales Zumo Cierre está a $48.00 la caja. También lo tenemos en el Combo Nube Cierre + Toallitas, a $80.00. ¿Le preparo el pedido?",
    );
  });

  it("las toallitas con su precio: la promo", () => {
    const t = "Las Toallitas Zumo Agua están a $42.00 la caja.";
    expect(conElComboDeLaTalla(t, CATALOGO, [])).toBe(`${t} También lo tenemos en la Promo Toallitas Nube 1,000, a $38.00.`);
  });

  it("en una lista, un renglón aparte al terminar la lista", () => {
    const t = ["Pañales Zumo Cierre:", "- Talla M: $48.00", "- Talla XL: $44.00", "¿Cuál le sirve?"].join("\n");
    expect(conElComboDeLaTalla(t, CATALOGO, [])).toBe(
      ["Pañales Zumo Cierre:", "- Talla M: $48.00", "- Talla XL: $44.00", "También lo tenemos en el Combo Nube Cierre + Toallitas, a $80.00.", "¿Cuál le sirve?"].join("\n"),
    );
  });

  it("no se suma: sin precio, una talla sin combo, si ya habla de un combo o una promo, o si ya se le dijo hace poco", () => {
    const sinPrecio = "La talla M de Pañales Zumo Cierre le sirve por su peso.";
    expect(conElComboDeLaTalla(sinPrecio, CATALOGO, [])).toBe(sinPrecio);
    const xl = "La talla XL de Pañales Zumo Cierre está a $44.00.";
    expect(conElComboDeLaTalla(xl, CATALOGO, [])).toBe(xl);
    const conCombo = "La talla M de Pañales Zumo Cierre está a $48.00, y en combo con toallitas a $80.00.";
    expect(conElComboDeLaTalla(conCombo, CATALOGO, [])).toBe(conCombo);
    const t = "La talla S de Pañales Zumo Cierre está a $48.00.";
    expect(conElComboDeLaTalla(t, CATALOGO, ["También lo tenemos en el Combo Nube Cierre + Toallitas, a $80.00."])).toBe(t);
    expect(conElComboDeLaTalla(t, undefined, [])).toBe(t);
  });
});

describe("lo que manda Odoo (combo_sugerido)", () => {
  it("se lee de cada talla y de la ficha de una sola presentación, y su precio respalda la cifra", () => {
    const visto = new CatalogoVisto();
    visto.anotar("tallas_de_hoy", {
      productos: [
        {
          nombre: "Pañales Zumo Cierre",
          codigo: "NUBE-PRUEBA",
          precio: 48,
          variantes: [{ opcion: "M", precio: 48, precio_texto: "$48.00", combo_sugerido: { nombre: "COMBO NUBE", codigo: "DC-C", precio: 80, precio_texto: "$80.00" } }],
        },
        {
          nombre: "Toallitas Zumo Agua",
          codigo: "TOALLA-PRUEBA",
          precio: 42,
          precio_texto: "$42.00",
          combo_sugerido: { nombre: "PROMO TOALLITAS", codigo: "DC-P", precio: 38, precio_texto: "$38.00" },
        },
      ],
    });
    const c = visto.vista();
    const nube = c.productos.find((p) => p.codigo === "NUBE-PRUEBA")!;
    expect(nube.tallas[0].combo).toEqual({ nombre: "COMBO NUBE", codigo: "DC-C", precio: 80, precioTexto: "$80.00" });
    expect(c.productos.find((p) => p.codigo === "TOALLA-PRUEBA")!.comboSugerido!.precioTexto).toBe("$38.00");
    expect(preciosDelCatalogo(c)).toEqual(expect.arrayContaining([80, 38]));
    // Una talla sin combo queda como antes (sin la clave).
    visto.anotar("ver_producto", { producto: { nombre: "Otro de Prueba", codigo: "OTRO", variantes: [{ opcion: "S", precio: 10 }] } });
    expect("combo" in visto.vista().productos.find((p) => p.codigo === "OTRO")!.tallas[0]).toBe(false);
  });
});
