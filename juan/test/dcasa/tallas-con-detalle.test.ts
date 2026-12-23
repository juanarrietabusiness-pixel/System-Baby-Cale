/**
 * La talla con su peso y su caja en el nombre (Odoo de Baby Caleb, 2026-12): «L · 9–14 kg · 160 pañales». El Worker comparaba el nombre
 * entero con lo que escribía el asistente («Pants L»), así que no reconocía ninguna talla: el combo no salía junto al precio de la caja
 * (conversación 577) y la guardia no veía una talla de otro peso (568, 520). Nombres y precios de prueba; los nombres de las tallas y las
 * presentaciones, con la forma de las fichas reales.
 */
import { describe, expect, it } from "vitest";
import { conElComboDeLaTalla } from "../../src/dcasa/combo-sugerido";
import { pesosDelTexto } from "../../src/dcasa/peso";
import { analizar, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { clavesDeLaOpcion, nombraTalla, tallaDeLaOpcion, tallasNombradas } from "../../src/dcasa/tallas";
import { CatalogoVisto, preciosDelCatalogo } from "../../src/motor/catalogo";

const combo = (nombre: string, precio: number) => ({ nombre, codigo: "", precio, precio_texto: `$${precio.toFixed(2)}` });
const COMBO_CIERRE = combo("COMBO ZUMO CIERRE + TOALLITAS", 85);
const COMBO_PANTS = combo("COMBO ZUMO PANTS + TOALLITAS", 90);
const variante = (opcion: string, precio: number, presentacion: string, comboSugerido?: ReturnType<typeof combo>) => ({
  opcion,
  precio,
  precio_texto: `$${precio.toFixed(2)}`,
  disponibilidad: "disponible",
  presentacion,
  ...(comboSugerido ? { combo_sugerido: comboSugerido } : {}),
});

function catalogo() {
  const visto = new CatalogoVisto();
  visto.anotar("tallas_de_hoy", {
    productos: [
      {
        nombre: "PAÑALES ZUMO DE CIERRE",
        codigo: "",
        precio: 50,
        variantes: [
          variante("RN · 2–5 kg · 160 pañales", 50, "Pañal Zumo Talla RN de cierre — caja de 160 (4–11 lbs / 2–5 kg)", COMBO_CIERRE),
          variante("M · 4–9 kg · 144 pañales", 50, "Pañal Zumo Talla M de cierre — caja de 144 (8–19 lbs / 4–9 kg)", COMBO_CIERRE),
          variante("XL · 12–25 kg · 112 pañales", 45, "Pañal Zumo Talla XL de cierre — caja de 112 (26–55 lbs / 12–25 kg)"),
        ],
      },
      {
        nombre: "PAÑALES ZUMO PANTS",
        codigo: "",
        precio: 55,
        variantes: [
          variante("L · 9–14 kg · 160 pañales", 55, "Pañal Zumo Talla L de pants — caja de 160 (19-31 lbs) (9 kg - 14 kg)", COMBO_PANTS),
          variante("XL · 12–17 kg · 160 pañales", 55, "Pañal Zumo Talla XL de pants — caja de 160 (26-37.5 lbs) (12 kg - 17kg)", COMBO_PANTS),
        ],
      },
      {
        nombre: "PAÑALES NUBE",
        codigo: "",
        precio: 35,
        variantes: [
          variante("G · 9–12,5 kg · 126 pañales", 33, "Pañal Nube Talla G (L): (20 - 27.5 lb) (9 - 12.5 kg) 126 pañales"),
          variante("P · 3,5–6 kg · 150 pañales", 35, "Pañal Nube Talla P (S): (7.5 - 13 lb) (3.5 - 6 kg) 150 pañales"),
        ],
      },
    ],
  });
  return visto.vista();
}

function contexto(peso: string): ContextoRevision {
  const cat = catalogo();
  return {
    preciosProducto: new Set(preciosDelCatalogo(cat)),
    cifrasConocidas: new Set(preciosDelCatalogo(cat)),
    cifrasDeProducto: new Set(),
    catalogo: cat,
    tallaPorPeso: { pesos: pesosDelTexto(peso), delCliente: [] },
  };
}

describe("la talla con su peso y su caja en el nombre", () => {
  it("cuenta lo de antes del «·»", () => {
    expect(tallaDeLaOpcion("L · 9–14 kg · 160 pañales")).toBe("L");
    expect(tallaDeLaOpcion("G · 9–12,5 kg · 126 pañales")).toBe("G");
    expect(tallaDeLaOpcion("XL")).toBe("XL");
    expect(tallaDeLaOpcion("Rosado, M")).toBe("Rosado, M");
    expect(clavesDeLaOpcion("G · 9–12,5 kg · 126 pañales")).toEqual(["L"]);
    expect(nombraTalla("Los *Zumo Pants L* a $55", "L · 9–14 kg · 160 pañales")).toBe(true);
  });

  it("el catálogo del turno guarda la talla corta (la caja y el peso siguen en la presentación)", () => {
    const pants = catalogo().productos.find((p) => p.nombre === "PAÑALES ZUMO PANTS")!;
    expect(pants.tallas.map((t) => t.opcion)).toEqual(["L", "XL"]);
    expect(pants.tallas[0].presentacion).toContain("caja de 160");
    // La coma del peso en kilos («9–12,5 kg») ya no la hace pasar por «Rosado, M» (que no se revisa).
    const nube = catalogo().productos.find((p) => p.nombre === "PAÑALES NUBE")!;
    expect(tallasNombradas("La talla G de Nube está a $33.", nube).map((t) => t.opcion)).toEqual(["G"]);
  });

  it("el combo sale junto al precio de la caja (conversación 577)", () => {
    const t =
      "Con 31 libras le quedan: *Zumo de cierre XL* (26 a 55 lb) — 112 pañales, $45. *Zumo Pants L* (19 a 31 lb) — 160 pañales, $55. ¿Cuál prefiere?";
    expect(conElComboDeLaTalla(t, catalogo(), [])).toBe(
      "Con 31 libras le quedan: *Zumo de cierre XL* (26 a 55 lb) — 112 pañales, $45. *Zumo Pants L* (19 a 31 lb) — 160 pañales, $55. También lo tenemos en el Combo Zumo Pants + Toallitas, a $90.00. ¿Cuál prefiere?",
    );
  });

  it("la guardia ve la talla de otro peso: Pants XL para 47 lb (568) y la M de cierre para 20 lb (520)", () => {
    const tipos = (texto: string, peso: string) => analizar(texto, contexto(peso)).graves.map((g) => g.tipo);
    expect(tipos("Le recomiendo los *Zumo Pants XL* (26 a 37.5 lb, caja de 160 pañales): $55.", "pesa 47 libras")).toContain("talla_de_otro_peso");
    expect(tipos("Por ese peso le sirven los *Zumo de cierre M* (8 a 19 lb): 144 pañales a $50.", "20 libras")).toContain("talla_de_otro_peso");
    // La que sí le queda pasa.
    expect(tipos("Le recomiendo los *Zumo Pants L* (19 a 31 lb): 160 pañales a $55.", "20 libras")).not.toContain("talla_de_otro_peso");
  });
});

describe("una talla en la que el producto no viene (conversación 581)", () => {
  const tipos = (texto: string) => analizar(texto, contexto("")).graves.map((g) => g.tipo);

  it("«cierre y Pants, ambos en talla M»: los Pants no vienen en M", () => {
    const graves = analizar("Tenemos pañales Zumo de cierre y Pants, ambos en talla M.", contexto("")).graves;
    expect(graves.map((g) => g.tipo)).toContain("talla_que_no_tiene");
    expect(graves.find((g) => g.tipo === "talla_que_no_tiene")?.hecho).toBe("PAÑALES ZUMO PANTS viene en las tallas L y XL.");
    expect(tipos("Los *Zumo Pants* en talla M están a $55.")).toContain("talla_que_no_tiene");
  });

  it("no se frena: la talla que sí trae, dos productos con su talla cada uno, o si dice en cuáles no viene", () => {
    expect(tipos("Los *Zumo Pants* vienen en L y XL.")).not.toContain("talla_que_no_tiene");
    expect(tipos("Para 20 lb: *Zumo de cierre M* a $50 o *Zumo Pants L* a $55.")).not.toContain("talla_que_no_tiene");
    expect(tipos("Los *Zumo Pants* no vienen en talla M; empiezan en la L.")).not.toContain("talla_que_no_tiene");
    expect(tipos("Los Zumo Pants solo vienen en L y XL, no en M.")).not.toContain("talla_que_no_tiene");
  });

  it("«6kh» son 6 kilos", () => {
    expect(pesosDelTexto("Bueno la última vez pesaba 6kh Kg Va para 3 meses").map((p) => `${p.kg} ${p.unidad}`)).toEqual(["6 kg"]);
    expect(pesosDelTexto("pesaba 14 libras").map((p) => p.lb)).toEqual([14]);
  });
});
