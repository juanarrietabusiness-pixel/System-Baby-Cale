// Cambio 2 del examen de Caleb (2027-01-01): ante «le aviso», «lo consulto» o «yo le escribo» el asistente se despedía y la venta se iba.
// Ahora el código lo lee en lo que ella escribió y se lo dice al modelo en ese turno (la nota del sistema junto a su mensaje).
import { describe, expect, it } from "vitest";
import { dudaOPospone } from "../../src/dcasa/intencion";
import { crearMundo } from "../helpers/mundo";

describe("dudaOPospone", () => {
  it.each([
    "Bueno, gracias. Yo le escribo.", "Yo le aviso.", "Le voy a preguntar a mi hija, para comprar lo correcto.", "Es que no sé si estará bien comprarlos desde ya.",
    "Si hay que pagar antes de que me lo entreguen, mejor déjelo así.", "lo voy a pensar", "déjeme consultarlo con mi esposo", "ta muy caro", "uy, está carísimo",
    "ahorita no puedo, luego le confirmo", "cualquier cosa le digo", "tengo que hablar con mi mamá primero", "no estoy segura de la talla", "más adelante, por ahora no",
    "me da miedo pagar sin ver", "lo reviso y le cuento",
  ])("«%s»: duda o lo deja para después", (f) => {
    expect(dudaOPospone(f)).toBe(true);
  });

  it.each([
    "no me interesa", "no, gracias", "ya compré en otro lado", "no me escriban más", "número equivocado", "ya no los quiero", "quiero la caja talla S para Chitré",
    "¿cuánto cuesta la caja?", "sí, todo correcto", "gracias", "ok", "mi bebé pesa 20 libras", "a Chitré por Ferguson", "",
  ])("«%s»: no entra", (f) => {
    expect(dudaOPospone(f)).toBe(false);
  });
});

describe("la nota del turno", () => {
  const nota = async (dice: string) => {
    const m = crearMundo();
    const g = m.guion([{ texto: "Con gusto." }]);
    await m.conversar(dice);
    return g.prompts()[0];
  };

  it("cuando duda o lo deja para después, el modelo lo lee en ese turno: contestar la duda y dejar un paso, sin presión ni enlace", async () => {
    const visto = await nota("Bueno, gracias. Yo le escribo.");
    expect(visto).toContain("[Sistema: paso de la venta en este turno (no lo escribió la clienta; no lo menciones). La clienta está dudando o dejando la compra para después");
    expect(visto).toMatch(/No te despidas con un «quedo atento»/);
    expect(visto).toMatch(/UNA sola pregunta/);
    expect(visto).toMatch(/Sin enlace de pago y sin presión/);
  });

  it("la nota dice en qué paso va: sin total, pide solo lo que falta; con el total ya dado, no vuelve a pedir nada", async () => {
    expect(await nota("Yo le aviso.")).toMatch(/todavía no se le ha dado su total.*la PRIMERA de esta lista que todavía no esté contestada/s);
    const m = crearMundo();
    m.odoo.manejadores.cotizar = () => ({ creada: true, cotizacion: "S00209", total: 44, lineas: [{ nombre: "Cama Queen", precio: 40 }], envio: { precio: 4 } });
    const resumen = "Su pedido S00209:\n• 1 × Cama Queen: $40.00\n• Envío a domicilio: Ancón: $4.00\n\n*Total: $44.00*\n\n¿Se la preparo para pagar?";
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: resumen }]);
    await m.conversar("¿cuánto sale la cama queen con envío a Ancón?");
    expect(m.canal.textos.join("\n")).toContain("$44.00");
    const g = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("Bueno, gracias. Yo le escribo.");
    const g2 = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("ok, ¿cómo le pago?");
    expect(g2.prompts()[0]).toMatch(/ya vio su pedido con su total \(\$44\.00\).*llama ahora a enlace_de_pago.*No vuelvas a cotizar/s);
    expect(g.prompts()[0]).toMatch(/ya tiene su pedido armado con su total \(\$44\.00, con el envío\).*sin volver a pedirle datos que ya dio/s);
  });

  it("un no rotundo, una pregunta o un dato no llevan esa nota", async () => {
    for (const dice of ["no me interesa, gracias", "¿cuánto cuesta la cama queen?", "es para Ancón"]) expect(await nota(dice)).not.toContain("[Sistema: paso de la venta en este turno (");
  });
});
