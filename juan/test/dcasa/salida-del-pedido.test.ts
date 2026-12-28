/**
 * «El motorizado está en camino con…» salió de Caleb sin que nadie lo hubiera despachado (conversación 497, 2026-12-28). El dueño: esos
 * mensajes no salen sin su autorización. Ni el bot ni un agente por el MCP dan por hecho que el pedido salió; una persona a mano, sí.
 */
import { describe, expect, it } from "vitest";
import { analizar, daPorHechaLaSalida, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { crearMundo } from "../helpers/mundo";

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({ preciosProducto: new Set(), cifrasConocidas: new Set(), ...extra }) as ContextoRevision;

describe("dar por hecho que el pedido ya salió", () => {
  it.each([
    "El motorizado está en camino con su pedido.",
    "¡Perfecto! El motorizado está en camino y te escribe cuando esté cerca 🙌🏻",
    "Sí, ya va en camino.",
    "Si, el motorizado ya va para allá.",
    "Su pedido ya salió.",
    "Ya salió su pedido 🙌🏻",
    "Su caja ya fue despachada.",
    "El motorizado está por llegar.",
    "El motorizado va llegando.",
    "Cuando pagó lo despachamos, y ya va en camino.",
  ])("no sale: %s", (o) => {
    expect(daPorHechaLaSalida(o)).toBe(true);
    expect(analizar(o, ctx()).graves.map((g) => g.tipo)).toContain("promesa");
  });

  it.each([
    "El motorizado le escribirá cuando vaya en camino.",
    "El motorizado le escribe cuando esté en camino.",
    "En cuanto su pedido vaya en camino, le avisan por aquí.",
    "El equipo le confirma si ya va en camino.",
    "El equipo le confirma por aquí si su pedido ya salió.",
    "¡Felicidades por su bebé en camino! 👼🏻",
    "Qué alegría que su bebé ya viene en camino.",
    "Si el pago entra antes de la 1:00 p. m., sale hoy.",
    "El motorizado lo lleva al Ferguson por $2.50.",
    "¿A dónde sería su envío?",
    "Ya le preparo su pedido.",
  ])("sí puede salir: %s", (o) => expect(daPorHechaLaSalida(o)).toBe(false));

  it("lo que escribe a mano una persona del equipo no se toca; lo de un agente, sí", () => {
    const o = "El motorizado va en camino.";
    expect(analizar(o, ctx({ escribePersona: true, escritoAMano: true })).graves).toEqual([]);
    expect(analizar(o, ctx()).graves.length).toBeGreaterThan(0);
  });
});

describe("en la conversación", () => {
  it("el modelo lo reescribe", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "El motorizado está en camino con su pedido." }, { texto: "Con gusto. El equipo le confirma la entrega por aquí." }]);
    await m.conversar("Ok, muchas gracias");
    expect(m.canal.textos.join("\n")).not.toMatch(/en camino/);
    expect(g.prompts()[1]).toContain("que el pedido ya salió o va en camino");
  });

  it("si insiste, esa oración no sale y el resto sí", async () => {
    const m = crearMundo();
    m.guion([{ texto: "¡Perfecto! El motorizado está en camino con su pedido. Gracias por su compra." }]);
    await m.conversar("Ok");
    const texto = m.canal.textos.join("\n");
    expect(texto).not.toMatch(/en camino/);
    expect(texto).toContain("Gracias por su compra");
  });
});
