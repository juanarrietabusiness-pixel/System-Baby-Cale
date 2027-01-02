/**
 * El peso en kilos se compara en kilos (2026-12-19, auditoría pedida por el dueño): «9 kg» son 19.84 lb y la guardia, que comparaba
 * solo en libras, le quitaba la M de cierre aunque su ficha dice «8–19 lbs / 4–9 kg». Las notas dicen las dos unidades.
 */
import { describe, expect, it } from "vitest";
import { ladoDelRango, notaDelPeso, pesoLegible, pesoAclarado, pesosDelTexto, rangoDePeso, rangoLegible, tallasParaElPeso } from "../../src/dcasa/peso";
import { analizar, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import type { CatalogoDelTurno, ProductoDelCatalogo } from "../../src/dcasa/tallas";

const talla = (opcion: string, presentacion: string) => ({ opcion, precio: 50, otros: [], par: null, disponibilidad: "disponible" as const, presentacion, precioTexto: "$50.00" });

// Rangos como los de la ficha de la tienda (cierre y pants), con nombres de prueba.
const CIERRE: ProductoDelCatalogo = {
  nombre: "Pañales Cierre de Prueba",
  codigo: "CIERRE-PRUEBA",
  precios: [50],
  combo: [],
  tallas: [talla("S", "caja de 150 (6–13 lbs / 3–6 kg)"), talla("M", "caja de 144 (8–19 lbs / 4–9 kg)"), talla("XL", "caja de 110 (26–55 lbs / 12–25 kg)")],
};
const PANTS: ProductoDelCatalogo = { nombre: "Pañales Pants de Prueba", codigo: "PANTS-PRUEBA", precios: [55], combo: [], tallas: [talla("L", "caja de 120 (19–31 lbs / 9–14 kg)")] };
const CATALOGO: CatalogoDelTurno = { productos: [CIERRE, PANTS], kits: [], cuentas: [] };

describe("el peso en kilos", () => {
  it("9 kg cabe en la M de cierre (4–9 kg) y en la L de Pants (9–14 kg); 9 kg en libras no hubiera cabido en la M", () => {
    const [nueve] = pesosDelTexto("mi bebé pesa 9 kg");
    expect(nueve.unidad).toBe("kg");
    expect(tallasParaElPeso(nueve, CATALOGO).map((s) => `${s.producto.codigo}:${s.talla.opcion}`)).toEqual(["CIERRE-PRUEBA:M", "PANTS-PRUEBA:L"]);
    expect(ladoDelRango(nueve.lb, rangoDePeso("caja de 144 (8–19 lbs / 4–9 kg)")!)).toBe("encima");
  });

  it("en libras se sigue comparando en libras", () => {
    const [p] = pesosDelTexto("pesa 20 libras");
    expect(tallasParaElPeso(p, CATALOGO).map((s) => s.talla.opcion)).toEqual(["L"]);
  });

  it("la nota del turno dice las dos unidades del peso y del rango", () => {
    const nota = notaDelPeso(pesosDelTexto("pesa 9 kilos"), CATALOGO);
    expect(nota).toContain("Peso del bebé que dio la clienta: 9 kg (19.8 lb) (ya lo tienes: no se lo vuelvas a preguntar).");
    expect(nota).toContain("Pañales Cierre de Prueba talla M (8–19 lb / 4–9 kg)");
    expect(nota).toContain("Pañales Pants de Prueba talla L (19–31 lb / 9–14 kg)");
    expect(pesoLegible({ lb: 76.6, kg: 34.75, unidad: "lb" })).toBe("76.6 lb (34.7 kg)");
    expect(rangoLegible({ min: 8, max: 19 })).toBe("8–19 lb");
  });

  it("la guardia ya no le quita la M a un bebé de 9 kg", () => {
    const ctx: ContextoRevision = {
      preciosProducto: new Set(),
      cifrasConocidas: new Set([50]),
      cifrasDeProducto: new Set(),
      catalogo: CATALOGO,
      tallaPorPeso: { pesos: pesosDelTexto("pesa 9 kg"), delCliente: [] },
    };
    const tipos = analizar("Para su bebé le recomiendo la talla M de Pañales Cierre de Prueba.", ctx).graves.map((x) => x.tipo);
    expect(tipos).not.toContain("talla_de_otro_peso");
    // Con 9 lb sí sería de otro peso para la XL.
    const ctxLb: ContextoRevision = { ...ctx, tallaPorPeso: { pesos: [9], delCliente: [] } };
    expect(analizar("Para su bebé le recomiendo la talla XL de Pañales Cierre de Prueba.", ctxLb).graves.map((x) => x.tipo)).toContain("talla_de_otro_peso");
  });

  it.each(["No llega ni a 45 libras", "pesa menos de 30 lb", "todavía no pasa de 20 libras", "no alcanza las 18 libras"])("«%s» es un tope, no su peso", (frase) => {
    expect(pesosDelTexto(frase)).toEqual([]);
  });

  it("el peso dicho de verdad se sigue leyendo, también junto a un tope", () => {
    expect(pesosDelTexto("pesa 41 libras, no llega ni a 45 libras").map((p) => p.lb)).toEqual([41]);
    expect(pesosDelTexto("mi bebé pesa 22 libras").map((p) => p.lb)).toEqual([22]);
  });

  it("«6.92» y, en otro mensaje, «pero eso es en kilos»: ese es el peso", () => {
    expect(pesoAclarado("6.92", "Pero eso es en kilos.").map((p) => p.kg)).toEqual([6.92]);
    expect(pesoAclarado("como 16", "son libras").map((p) => p.lb)).toEqual([16]);
  });

  it("una pregunta no aclara la unidad, y sin un número solo antes no hay peso", () => {
    expect(pesoAclarado("6.92", "No sé cuánto sería en libras.")).toEqual([]);
    expect(pesoAclarado("6.92", "¿eso es en kilos?")).toEqual([]);
    expect(pesoAclarado("quiero dos cajas", "eso es en kilos")).toEqual([]);
    expect(pesoAclarado("2", "en la tarde, es en Chitré")).toEqual([]);
  });
});
