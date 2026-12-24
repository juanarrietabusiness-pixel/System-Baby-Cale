/**
 * Los precios de un producto dichos de otro (conversación 603, 2026-12-24). La clienta pidió los pañales de cierre; el asistente dio la M con
 * el precio de los de otra marca y la XL con el de una promo, y la reparación pegó en medio el combo y la otra marca. «Zumo de cierre»
 * también coincidía con el combo que lleva ese pañal, así que la guardia no sabía de cuál se hablaba y aceptaba el precio de cualquiera.
 * Nombres de prueba, con la forma de las fichas reales.
 */
import { describe, expect, it } from "vitest";
import { analizar, notaDeCorreccion, repararConElCatalogo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { notaDePreciosDeHoy } from "../../src/dcasa/peso";
import { productoNombrado } from "../../src/dcasa/tallas";
import { CatalogoVisto, preciosDelCatalogo } from "../../src/motor/catalogo";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { DEF_TALLAS_DE_HOY } from "../helpers/odooFalso";

const combo = (nombre: string, precio: number) => ({ nombre, codigo: "", precio, precio_texto: `$${precio.toFixed(2)}` });
const talla = (opcion: string, precio: number, presentacion: string, disponibilidad = "disponible", suCombo?: ReturnType<typeof combo>) => ({
  opcion,
  precio,
  precio_texto: `$${precio.toFixed(2)}`,
  disponibilidad,
  presentacion,
  ...(suCombo ? { combo_sugerido: suCombo } : {}),
});
const PESOS: Record<string, string> = {
  RN: "4–11 lbs / 2–5 kg",
  S: "7–15 lbs / 3–7 kg",
  M: "8–19 lbs / 4–9 kg",
  L: "19–31 lbs / 9–14 kg",
  XL: "26–55 lbs / 12–25 kg",
  XXL: "+55 lbs / +25 kg",
};
// En Odoo la opción lleva la talla, el peso y la caja: «M · 4–9 kg · 144 pañales».
const zumo = (que: string, t: string, caja: number, precio: number, suCombo?: ReturnType<typeof combo>, hay?: string) =>
  talla(`${t} · ${PESOS[t].split(" / ")[1]} · ${caja} pañales`, precio, `Pañal Zumo Talla ${t} de ${que} — caja de ${caja} (${PESOS[t]})`, hay, suCombo);
const deCierre = (precio: number | null, s?: string, c?: ReturnType<typeof combo>) => [
  zumo("cierre", "RN", 160, precio ?? 50, c),
  zumo("cierre", "S", 160, precio ?? 50, c, s),
  zumo("cierre", "M", 144, precio ?? 50, c),
  zumo("cierre", "XL", 112, precio ?? 45, c),
  zumo("cierre", "XXL", 112, precio ?? 45, c),
];
const dePants = (precio: number, c?: ReturnType<typeof combo>) => ["L", "XL", "XXL"].map((t) => zumo("pants", t, 160, precio, c));

const productos = (s?: string) => [
  { nombre: "COMBO ZUMO CIERRE + WIPES", codigo: "", precio: 85, variantes: deCierre(85, s) },
  { nombre: "COMBO ZUMO PANTS + WIPES", codigo: "", precio: 90, variantes: dePants(90) },
  { nombre: "PAÑALES ZUMO DE CIERRE", codigo: "", precio: 45, variantes: deCierre(null, s, combo("COMBO ZUMO CIERRE + WIPES", 85)) },
  { nombre: "PAÑALES ZUMO PANTS", codigo: "", precio: 55, variantes: dePants(55, combo("COMBO ZUMO PANTS + WIPES", 90)) },
  {
    nombre: "PAÑALES KIWI",
    codigo: "",
    precio: 33,
    variantes: [
      talla("P", 35, "Pañal Kiwi Talla P (S): (7.5 - 13 lb) (3.5 - 6 kg) 150 pañales"),
      talla("M", 35, "Pañal Kiwi Talla M: (13 - 24 lb) (6 - 11 kg) 132 pañales"),
      talla("G", 33, "Pañal Kiwi Talla G (L): (20 - 31 lb) (9 - 14 kg) 126 pañales"),
    ],
  },
  { nombre: "WATER WIPES ZUMO", codigo: "", precio: 45, presentacion: "caja de 960 toallitas", combo_sugerido: combo("PROMO WIPES ZUMO 1,040", 40) },
];

function contexto(mas: Partial<ContextoRevision> = {}, s?: string): ContextoRevision {
  const visto = new CatalogoVisto();
  visto.anotar("tallas_de_hoy", { productos: productos(s) });
  const catalogo = visto.vista();
  return { preciosProducto: new Set(), cifrasConocidas: new Set(preciosDelCatalogo(catalogo)), cifrasDeProducto: new Set(), catalogo, ...mas };
}
const graves = (t: string, ctx = contexto()) => analizar(t, ctx).graves;
const tipos = (t: string, ctx = contexto()) => graves(t, ctx).map((g) => g.tipo);

const DE_LA_603 = [
  "Con gusto. Los pañales Zumo de cierre los tenemos en estas tallas:",
  "RN (4–11 lbs): $25.00",
  "S (7–15 lbs): $30.00",
  "M (8–19 lbs): $35.00",
  "XL (26–55 lbs): $40.00",
  "XXL (+55 lbs): $45.00",
  "¿Cuánto pesa su bebé?",
].join("\n");

describe("de qué producto se habla (conversación 603)", () => {
  const nombre = (t: string) => productoNombrado(t, contexto().catalogo!).unico?.nombre;
  it("el pañal no se confunde con el combo que lo lleva", () => {
    expect(nombre("Los pañales Zumo de cierre")).toBe("PAÑALES ZUMO DE CIERRE");
    expect(nombre("Zumo Pants")).toBe("PAÑALES ZUMO PANTS");
    expect(nombre("El combo Zumo cierre")).toBe("COMBO ZUMO CIERRE + WIPES");
    expect(nombre("Zumo de cierre con wipes")).toBe("COMBO ZUMO CIERRE + WIPES");
    expect(nombre("Water Wipes Zumo")).toBe("WATER WIPES ZUMO");
  });
});

describe("el precio de otro producto no vale", () => {
  it("la lista de la 603: ninguna de las cuatro cifras malas pasa, y la nota de corrección trae las buenas", () => {
    const g = graves(DE_LA_603);
    const detalle = g.map((x) => x.detalle).join(" | ");
    for (const malo of ["$25.00", "$30.00", "$35.00", "$40.00"]) expect(detalle).toContain(malo);
    const nota = notaDeCorreccion(g);
    for (const bueno of ["RN", "S", "M"]) expect(nota).toMatch(new RegExp(`talla ${bueno}[^.]* de PAÑALES ZUMO DE CIERRE[^.]*a \\$50\\.00`, "i"));
    expect(nota).toMatch(/talla XL[^.]* de PAÑALES ZUMO DE CIERRE[^.]*a \$45\.00/i);
    expect(nota).not.toMatch(/combo|kiwi/i);
  });

  it("reparada: solo los pañales de cierre, cada talla con lo suyo y en renglones", () => {
    const r = repararConElCatalogo(DE_LA_603, contexto());
    expect(r).not.toMatch(/combo|kiwi|pants|\$25|\$30|\$35|\$40|\$85/i);
    for (const t of ["RN", "S", "M"]) expect(r).toMatch(new RegExp(`^• ${t} \\([^)]*\\): caja de \\d+, a \\$50\\.00$`, "m"));
    for (const t of ["XL", "XXL"]) expect(r).toMatch(new RegExp(`^• ${t} \\([^)]*\\): caja de 112, a \\$45\\.00$`, "m"));
    expect(r).toContain("¿Cuánto pesa su bebé?");
    expect(graves(r)).toEqual([]);
  });

  it("una talla agotada no entra en la lista reparada", () => {
    const r = repararConElCatalogo(DE_LA_603, contexto({}, "agotado"));
    expect(r).toContain("• M ");
    expect(r).not.toContain("• S ");
  });

  it("Pants, la otra marca y los combos con el precio de otro", () => {
    expect(tipos("Los Zumo Pants:\nL: $50.00\nXL: $45.00")).toEqual(["precio_de_otra_talla", "precio_de_otra_talla"]);
    expect(tipos("Los pañales Kiwi:\nP: $50.00\nG: $33.00")).toEqual(["precio_de_otra_talla"]);
    expect(tipos("El combo Zumo cierre + wipes talla M le queda en $55.00.")).toEqual(["precio_de_otra_talla"]);
    expect(tipos("Los pañales Zumo de cierre están a $35.00.")).toEqual(["precio_de_otra_talla"]);
  });

  it("sin nombrarlo en la respuesta, cuenta el producto que pidió la clienta", () => {
    const ctx = contexto({ pedidoDelCliente: "Hola, estoy interesada en los pañales Zumo de cierre" });
    expect(tipos("Claro, estas son las tallas:\nM: $35.00\nXL: $45.00", ctx)).toEqual(["precio_de_otra_talla"]);
    expect(repararConElCatalogo("Claro:\nM: $30.00", ctx)).toMatch(/50\.00/);
    expect(repararConElCatalogo("Claro:\nM: $30.00", ctx)).not.toMatch(/kiwi|combo/i);
  });
});

describe("lo correcto sigue pasando", () => {
  it.each([
    "Los pañales Zumo de cierre los tenemos en estas tallas:\n• RN (4–11 lbs): 160 pañales, $50.00\n• S: 160 pañales, $50.00\n• M: 144 pañales, $50.00\n• XL: 112 pañales, $45.00\n• XXL: 112 pañales, $45.00\n¿Cuánto pesa su bebé?",
    "Tenemos Zumo Pants en tres tallas:\n• Talla L (19–31 lbs): $55.00\n• Talla XL: $55.00\n• Talla XXL: $55.00",
    "Los pañales Kiwi:\nP: 150 pañales, $35.00\nM: 132 pañales, $35.00\nG: 126 pañales, $33.00",
    "*Pañales Zumo de Cierre RN* — $50.00 (caja de 160)\n*Pañales Zumo de Cierre S* — $50.00 (caja de 160)\nO una opción aún mejor: el *Combo Zumo Cierre + Wipes a $85.00*. Por separado costaría $95.00, así que se ahorra.",
    "Zumo de cierre talla M: $50.00. El combo Zumo cierre + wipes talla M: $85.00.",
    "Las Water Wipes Zumo: en promoción 1,040 toallitas por $40.00, y la caja sola de 960 está en $45.00.",
    "Dos cajas de Zumo de cierre talla M son $100.00.",
    "Zumo de cierre talla M a $50.00 y Kiwi talla M a $35.00.",
    "Con 23 libras le queda la talla L de Zumo Pants a $55.00, y el motorizado son $2.50 aparte.",
    "¿Le preparo una caja de Zumo Pants talla L? O si lo prefiere, un combo muy bueno: Zumo Pants talla L + Water Wipes Zumo por $90.00 (por separado sería $100.00).",
    "Los Zumo de cierre van de $45.00 a $50.00 según la talla.",
    "El precio es *$85.00* por el combo (pañales Zumo de cierre + toallitas de agua Zumo). Ese es el total del combo completo.",
    "Tenemos *Water Wipes Zumo*. Le ofrezco dos opciones:\n• *Caja de 960 toallitas* a $45.00\n• *Promoción por tiempo limitado: 1,040 toallitas por $40.00* (la caja más un paquete de regalo)",
    "Perfecto. ¿Cuántas cajas de wipes le preparo: la de 960 a $45.00 o la promoción de 1,040 por $40.00?",
    "Los Zumo de cierre talla M están a $50.00 la caja de 144. También lo tenemos en el Combo Zumo Cierre + Wipes, a $85.00.",
    "Tenemos estas opciones más económicas:\n• *Pañales Kiwi talla P* a $35.00 (150 pañales)\n• *Pañales Zumo de cierre talla RN* a $50.00 (160 pañales)",
    "Zumo de cierre talla XL a $45.00 y Zumo Pants talla XL a $55.00. ¿Cuál prefiere?",
    "Con los Zumo de cierre M y las wipes en combo le queda en $85.00 y se ahorra $10.00.",
    "Dos cajas de Kiwi M y una de Zumo de cierre M: $120.00 en total.",
    "Tenemos Zumo de cierre, Zumo Pants, Kiwi, los combos desde $85.00 y la promo de wipes a $40.00. ¿Cuál le interesa?",
  ])("%s", (t) => {
    const ctx = contexto({
      cifrasConocidas: new Set([...contexto().cifrasConocidas, 95, 100, 2.5, 10, 120]),
      cifrasDeProducto: new Set([95, 100, 2.5, 10, 1040, 960]),
      cifrasDelConocimiento: new Set([95, 100, 2.5]),
      pedidoDelCliente: "pañales Zumo de cierre",
    });
    expect(graves(t, ctx)).toEqual([]);
  });
});

describe("los precios de hoy para el modelo", () => {
  it("cada producto con sus tallas, sin las agotadas", () => {
    const nota = notaDePreciosDeHoy(contexto({}, "agotado").catalogo!);
    expect(nota).toContain("PAÑALES ZUMO DE CIERRE\n• RN (4–11 lb / 2–5 kg): caja de 160, a $50.00\n• M (8–19 lb / 4–9 kg): caja de 144, a $50.00\n• XL (26–55 lb / 12–25 kg): caja de 112, a $45.00");
    expect(nota).toContain("WATER WIPES ZUMO: caja de 960 toallitas, a $45.00 (PROMO WIPES ZUMO 1,040: a $40.00)");
    expect(notaDePreciosDeHoy({ productos: [], kits: [], cuentas: [] })).toBe("");
  });
});

describe("el turno, de punta a punta", () => {
  const sistemas = (m: Mundo, i: number) =>
    JSON.stringify((m.modelo.doGenerateCalls[i].prompt as { role: string; content: unknown }[]).filter((p) => p.role === "system").map((p) => p.content));

  it("la 603: aunque el modelo insista con los precios malos, a la clienta le llegan los de Odoo", async () => {
    const m = crearMundo();
    m.odoo.defs = [...m.odoo.defs, DEF_TALLAS_DE_HOY];
    m.odoo.manejadores.tallas_de_hoy = () => ({ productos: productos() });
    m.guion([{ texto: DE_LA_603 }, { texto: DE_LA_603 }]);
    await m.conversar("Hola. estoy interesado en los pañales Zumo de cierre.");
    const texto = m.canal.textos.join("\n");
    expect(sistemas(m, 0)).toContain("<precios_de_hoy>");
    expect(sistemas(m, 1)).toContain("Lo correcto, de Odoo:");
    expect(texto).toMatch(/• M \([^)]*\): caja de 144, a \$50\.00/);
    expect(texto).toMatch(/• XL \([^)]*\): caja de 112, a \$45\.00/);
    expect(texto).not.toMatch(/\$(?:25|30|35|40)\.00|kiwi/i);
  });
});
