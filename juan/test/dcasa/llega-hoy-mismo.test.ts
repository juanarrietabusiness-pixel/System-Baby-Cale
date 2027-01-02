// El dueño de Baby Caleb (2027-01-02): «Si su pedido entra antes de la 1 p. m., le llega hoy mismo» se dice SOLO en la ciudad y antes de
// la 1 p. m. Antes la guardia la quitaba siempre (que «llega hoy» era una promesa). Ahora pasa con su condición y su hora, cuando la
// entrega es en la ciudad, de lunes a viernes, y todavía no es esa hora. En cualquier otro caso se sigue quitando.
import { describe, expect, it } from "vitest";
import { analizar, llegaHoyConSuCondicion, quitarGraves, type ContextoRevision } from "../../src/dcasa/salvaguardas";

const FRASE = "Si su pedido entra antes de la 1 p. m., le llega hoy mismo.";
const BASE =
  "La entiendo 😊 Somos una tienda en línea aquí en Panamá y trabajamos con pago por adelantado. Apenas paga le enviamos su factura, y el motorizado solo llega a entregarle, sin cobrarle nada en la puerta. " +
  FRASE +
  " ¿Se lo preparo?";
const ctx = (llegaHoy: ContextoRevision["llegaHoy"], extra: Partial<ContextoRevision> = {}): ContextoRevision => ({
  preciosProducto: new Set([50]), cobraItbms: false, cifrasConocidas: new Set([50]), totales: new Set(), mismoDia: true, numerosEnTexto: new Set([0, 1, 12]), llegaHoy, ...extra,
});
const miercoles10 = { minutos: 10 * 60, diaSemana: 3, enLaCiudad: true };
const promesas = (t: string, c: ContextoRevision) => analizar(t, c).graves.filter((g) => g.tipo === "promesa").map((g) => g.detalle);

describe("«le llega hoy mismo»", () => {
  it("en la ciudad, entre semana y antes de la hora: la respuesta base del dueño sale entera", () => {
    expect(promesas(BASE, ctx(miercoles10))).toEqual([]);
    expect(quitarGraves(BASE, ctx(miercoles10))).toContain("le llega hoy mismo");
    for (const t of ["Si su pedido y su pago entran antes de la 1:00 p. m., le llega hoy.", "Si paga antes de la 1 p. m., se lo entregamos hoy mismo."]) expect(llegaHoyConSuCondicion(t, ctx(miercoles10)), t).toBe(true);
  });

  it("por Ferguson o sin saber a dónde va, la frase se quita y lo demás queda", () => {
    const c = ctx({ ...miercoles10, enLaCiudad: false });
    expect(promesas(BASE, c)).toContain("plazo de entrega");
    const queda = quitarGraves(BASE, c);
    expect(queda).not.toContain("hoy mismo");
    expect(queda).toContain("trabajamos con pago por adelantado");
    expect(queda).toContain("¿Se lo preparo?");
  });

  it("después de la hora, el fin de semana o sin la regla en el conocimiento, tampoco sale", () => {
    expect(promesas(BASE, ctx({ ...miercoles10, minutos: 13 * 60 }))).toContain("plazo de entrega");
    expect(promesas(BASE, ctx({ ...miercoles10, minutos: 15 * 60 + 30 }))).toContain("plazo de entrega");
    expect(promesas(BASE, ctx({ ...miercoles10, diaSemana: 0 }))).toContain("plazo de entrega");
    expect(promesas(BASE, ctx({ ...miercoles10, diaSemana: 6 }))).toContain("plazo de entrega");
    expect(promesas(BASE, ctx(miercoles10, { mismoDia: false }))).toContain("plazo de entrega");
    expect(promesas(BASE, ctx(undefined))).toContain("plazo de entrega");
  });

  it("sin la condición o sin la hora sigue siendo una promesa, y una hora que no está en el conocimiento también", () => {
    const c = ctx(miercoles10);
    for (const t of ["Le llega hoy mismo.", "Su pedido le llega hoy.", "Si su pedido entra temprano, le llega hoy mismo.", "Le llega hoy a las 3 de la tarde."]) expect(promesas(t, c), t).toContain("plazo de entrega");
    expect(promesas("Si su pedido entra antes de las 4 p. m., le llega hoy mismo.", c)).toContain("plazo de entrega");
  });
});
