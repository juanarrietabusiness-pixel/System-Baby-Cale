/**
 * El precio de una caja sacado del conocimiento (conversación 587, 2026-12-23). La entrada de los combos decía «(por separado $95.00)»; el
 * asistente dio ese total como el precio de la caja sola (casi el doble) y la guardia lo dejó pasar, porque cualquier monto del
 * conocimiento respaldaba el de cualquier producto. Nombres de prueba, con la forma de las fichas reales.
 */
import { describe, expect, it } from "vitest";
import { analizar, repararConElCatalogo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { cifrasDelConocimiento } from "../../src/dcasa/conocimiento-fijo";
import { CatalogoVisto, preciosDelCatalogo } from "../../src/motor/catalogo";

const combo = (nombre: string, precio: number) => ({ nombre, codigo: "", precio, precio_texto: `$${precio.toFixed(2)}` });
const variante = (opcion: string, precio: number, presentacion: string, c: ReturnType<typeof combo>) => ({
  opcion,
  precio,
  precio_texto: `$${precio.toFixed(2)}`,
  disponibilidad: "disponible",
  presentacion,
  combo_sugerido: c,
});
const CIERRE = combo("COMBO ZUMO CIERRE + TOALLITAS", 85);
const PANTS = combo("COMBO ZUMO PANTS + TOALLITAS", 90);

function contexto(conRegla = true): ContextoRevision {
  const visto = new CatalogoVisto();
  visto.anotar("tallas_de_hoy", {
    productos: [
      {
        nombre: "PAÑALES ZUMO DE CIERRE",
        codigo: "",
        precio: 50,
        variantes: [
          variante("M · 4–9 kg · 144 pañales", 50, "Pañal Zumo Talla M de cierre — caja de 144 (8–19 lbs / 4–9 kg)", CIERRE),
          variante("XL · 12–25 kg · 112 pañales", 45, "Pañal Zumo Talla XL de cierre — caja de 112 (26–55 lbs / 12–25 kg)", CIERRE),
        ],
      },
      {
        nombre: "PAÑALES ZUMO PANTS",
        codigo: "",
        precio: 55,
        variantes: [variante("L · 9–14 kg · 160 pañales", 55, "Pañal Zumo Talla L de pants — caja de 160 (19-31 lbs)", PANTS)],
      },
    ],
  });
  const catalogo = visto.vista();
  const { montos, numeros } = cifrasDelConocimiento([
    { id: 1, titulo: "Combos", contenido: "Combo cierre $85.00 (por separado $95.00). Combo pants $90.00 (por separado $100.00). A la agencia, $2.50." },
  ]);
  return {
    preciosProducto: new Set(),
    cifrasConocidas: new Set([...preciosDelCatalogo(catalogo), ...montos]),
    numerosEnTexto: new Set(numeros),
    cifrasDeProducto: new Set(montos),
    ...(conRegla ? { cifrasDelConocimiento: new Set(montos) } : {}),
    catalogo,
  };
}

const tipos = (t: string, ctx = contexto()) => analizar(t, ctx).graves.map((g) => g.tipo);
const DE_LA_587 = [
  "Excelente. Con 19 libras, le recomiendo dos opciones de *Zumo*:",
  "• *Zumo de Cierre talla M* (8–19 lb): $95.00 — se ajustan con cintas",
  "• *Zumo Pants talla L* (19–31 lb): $100.00 — se suben como un calzoncito",
  "¿Cuál prefiere?",
].join("\n");

describe("un monto del conocimiento no es el precio de una caja (conversación 587)", () => {
  it("frena los dos precios y los cambia por los de Odoo", () => {
    // Desde la conversación 603 (2026-12-24) se frenan también sin esta regla: no son el precio de esa talla de ese producto.
    expect(tipos(DE_LA_587, contexto(false))).toEqual(["precio_de_otra_talla", "precio_de_otra_talla"]);
    const a = analizar(DE_LA_587, contexto());
    expect(a.graves.filter((g) => g.tipo === "precio_de_otra_talla")).toHaveLength(2);
    const reparado = repararConElCatalogo(DE_LA_587, contexto());
    expect(reparado).not.toMatch(/\$(?:95|100)/);
    expect(reparado).toContain("$50.00");
    expect(reparado).toContain("$55.00");
  });

  it("una talla sin el producto también", () => {
    expect(tipos("La talla M le queda en $95.00.")).toContain("precio_de_otra_talla");
  });

  it("no se frena lo que sí es cierto", () => {
    for (const t of [
      "Los *Zumo de Cierre talla M* están a $50.00 la caja.",
      "El Combo Zumo Cierre talla M está a $85.00 (por separado $95.00).",
      "Con el combo de Zumo Pants L paga $90.00 en lugar de $100.00.",
      "Dos cajas de Zumo de Cierre talla M son $100.00.",
      "Una caja de Zumo de Cierre M y una XL le salen en $95.00.",
      "Le mando los Zumo Pants L, y son $2.50 de envío a la agencia.",
    ]) {
      expect(tipos(t), t).not.toContain("precio_de_otra_talla");
    }
  });
});
