// Examen de Caleb, ronda 2 (2027-01-02): la nota que la tienda tiene escrita para lo que la clienta acaba de decir viaja junto a su
// mensaje. Sale solo si una etiqueta de la nota, de dos palabras o más, está escrita en lo que ella dijo: la dueña decide con las etiquetas.
import { describe, expect, it } from "vitest";
import { etiquetaEn, notasQueTocan, textoDeLasNotasDeLaTienda } from "../../src/dcasa/nota-de-la-tienda";
import { crearMundo } from "../helpers/mundo";

const PAGO = { titulo: "Cuando duda de pagar por adelantado", contenido: "Se le entiende y se le explica: apenas paga se le envía su factura.", etiquetas: "contra entrega, pago cuando retire, cómo sé que mandan, pagar primero" };
const MUESTRAS = { titulo: "Muestras", contenido: "No se envían muestras: se vende la caja completa.", etiquetas: "muestra, para probar, un paquetito, tienen muestras" };
const HORARIO = { titulo: "Horario", contenido: "De lunes a sábado.", etiquetas: "horario, hoy, abren, a qué hora" };
const trajo = (...resultados: unknown[]) => ({ encontrados: resultados.length, resultados });

describe("etiquetaEn", () => {
  it("solo etiquetas de dos palabras o más, en orden y con hasta tres palabras en medio", () => {
    expect(etiquetaEn("Mejor le pago cuando yo lo retire", "pago cuando retire")).toBe("pago cuando retire".length);
    expect(etiquetaEn("¿Cómo sé que sí me lo mandan?", "cómo sé que mandan")).toBeGreaterThan(0);
    expect(etiquetaEn("cuando retire el pago", "pago cuando retire")).toBe(0);
    expect(etiquetaEn("pago hoy y cuando pueda mi esposo mañana lo retire", "pago cuando retire")).toBe(0);
    expect(etiquetaEn("¿tienen alguna MUESTRA?", "tienen muestra")).toBe("tienen muestra".length);
    expect(etiquetaEn("contra entrega, por favor", "muestra, contra entrega, la entrega")).toBe("contra entrega".length);
  });

  it("una palabra de cuatro letras o más vale como comienzo; una más corta, solo entera", () => {
    expect(etiquetaEn("¿Puedo pagarle al motorizado cuando me la entregue?", "pagar al motorizado")).toBeGreaterThan(0);
    expect(etiquetaEn("como no tienen muestras…", "tienen muestra")).toBeGreaterThan(0);
    expect(etiquetaEn("¿es seguro?", "el seguro")).toBe(0);
    expect(etiquetaEn("alto seguro", "al seguro")).toBe(0);
  });

  it("una etiqueta de una sola palabra no cuenta, ni media palabra", () => {
    expect(etiquetaEn("¿tienen alguna muestra?", "muestra, tienen")).toBe(0);
    expect(etiquetaEn("¿llega hoy el pago?", "hoy, pago")).toBe(0);
    expect(etiquetaEn("vi el mostrario de la tienda", "muestra tienda")).toBe(0);
    expect(etiquetaEn("", "una muestra")).toBe(0);
    expect(etiquetaEn("una muestra", "")).toBe(0);
  });
});

describe("notasQueTocan", () => {
  it("sale la nota cuya etiqueta está escrita, sin acentos ni mayúsculas", () => {
    expect(notasQueTocan("¿Y cómo sé que me lo mandan si pago primero? Mejor le PAGO CUANDO LO RETIRE.", trajo(HORARIO, PAGO)).map((n) => n.titulo)).toEqual([PAGO.titulo]);
    expect(notasQueTocan("¿No me vende un paquetito para probar primero?", trajo(PAGO, MUESTRAS)).map((n) => n.titulo)).toEqual([MUESTRAS.titulo]);
  });

  it("sin etiqueta escrita no sale nada, aunque la búsqueda la haya traído", () => {
    expect(notasQueTocan("¿cuánto cuesta la caja talla S?", trajo(PAGO, MUESTRAS, HORARIO))).toEqual([]);
    expect(notasQueTocan("¿me lo pueden traer hoy?", trajo(HORARIO))).toEqual([]);
    expect(notasQueTocan("quiero una muestra", trajo(MUESTRAS))).toEqual([]);
  });

  it("una nota que ya va siempre a la vista no se repite", () => {
    const dice = "le pago contra entrega";
    expect(notasQueTocan(dice, trajo(PAGO))).toHaveLength(1);
    expect(notasQueTocan(dice, trajo(PAGO), ["cuando DUDA de pagar por adelantado "])).toEqual([]);
  });

  it("hasta dos notas, primero la de la etiqueta más larga, y una que no cabe entera no entra", () => {
    const dice = "pago contra entrega, ¿tienen muestras? ¿y a qué hora llega?";
    expect(notasQueTocan(dice, trajo(HORARIO, MUESTRAS, PAGO)).map((n) => n.titulo)).toEqual([MUESTRAS.titulo, PAGO.titulo]);
    expect(notasQueTocan(dice, trajo({ ...MUESTRAS, contenido: "x".repeat(1900) }, PAGO, HORARIO)).map((n) => n.titulo)).toEqual([PAGO.titulo, HORARIO.titulo]);
  });

  it("una respuesta rara de Odoo no rompe nada", () => {
    for (const r of [null, undefined, "x", { resultados: "no" }, { resultados: [null, 3, { titulo: "a" }, { contenido: "", etiquetas: "para probar" }] }]) expect(notasQueTocan("es para probar", r)).toEqual([]);
    expect(textoDeLasNotasDeLaTienda([])).toBe("");
  });
});

describe("la nota de la tienda va junto al mensaje de la clienta", () => {
  it("con la etiqueta en lo que escribió, el modelo recibe el texto de la tienda pegado a su mensaje; sin ella, no", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_conocimiento = () => trajo(PAGO);
    const g = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("Mejor le pago cuando lo retire, ¿sí se puede?");
    const visto = String(g.prompts()[0]);
    expect(visto).toMatch(/\[Sistema: paso de la venta en este turno \(no lo escribió la clienta; no lo menciones\)\..*La tienda tiene escrito esto y puede tocar lo que ella acaba de decir.*«Cuando duda de pagar por adelantado: Se le entiende y se le explica: apenas paga se le envía su factura\.»\]/s);
    const g2 = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("¿y de qué material son las camas?");
    expect(String(g2.prompts()[0]).split("¿y de qué material son las camas?").at(-1)).not.toContain("La tienda tiene escrito esto");
    // Contesta corto y sin preguntar a lo que se le preguntó: su objeción de antes sigue contando.
    const g3 = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("Mejor le pago cuando lo retire.");
    const g4 = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("La cama queen.");
    expect(String(g3.prompts()[0])).toContain("La tienda tiene escrito esto");
    expect(String(g4.prompts()[0]).split("La cama queen.").at(-1)).toContain("La tienda tiene escrito esto");
  });

  it("si Odoo falla en esa búsqueda, el turno sigue igual", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_conocimiento = () => {
      throw new Error("caído");
    };
    m.guion([{ texto: "Con gusto, le ayudo." }]);
    await m.conversar("Mejor le pago cuando lo retire, ¿sí se puede?");
    expect(m.canal.textos.join("\n")).toContain("Con gusto, le ayudo.");
  });
});
