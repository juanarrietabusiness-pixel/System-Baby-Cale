/**
 * El cliente nunca lee lo que el modelo escribe para sí mismo. Dos puertas: (1) si el tope de pasos corta al modelo cuando todavía llamaba
 * herramientas, el texto de ese paso no es la respuesta y se le pide que cierre sin herramientas (también en la corrección); (2) la guardia
 * `narra_su_trabajo` manda a reescribir una respuesta que cuenta sus pasos y, si insiste, le quita esa oración.
 */
import { describe, expect, it } from "vitest";
import { analizar, detectarNarraSuTrabajo, quitarGraves, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { revisarBorrador } from "../../src/odoo-panel-sugerir";
import { crearMundo } from "../helpers/mundo";

const VER = { nombre: "ver_producto", args: { codigo: "CAMA-Q-001" } };
const PREAMBULO = "Reviso la ficha antes de contestarle.";
const BUENA = "La Cama Queen Milán cuesta $499.00 + ITBMS.";
const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({ preciosProducto: new Set(), cifrasConocidas: new Set(), ...extra });

describe("el texto de un paso que seguía llamando herramientas no sale", () => {
  it("al gastar los pasos, cierra sin herramientas y con lo consultado", async () => {
    const m = crearMundo();
    // Una frase que la guardia no conoce: lo que la frena es que el paso no había terminado.
    const g = m.guion([...Array.from({ length: 6 }, () => ({ llamadas: [VER], texto: "Un segundito, ya casi lo tengo." })), { texto: BUENA }]);
    await m.conversar("¿cuánto cuesta la cama queen?");
    expect(g.doGenerateCalls.length).toBe(7);
    expect(g.prompts()[6]).toContain("lo_que_ya_consultaste");
    expect(m.canal.textos.join("\n")).not.toContain("ya casi lo tengo");
    expect(m.canal.textos.at(-1)).toContain("$499.00");
  });

  it("la pasada de corrección también", async () => {
    const m = crearMundo();
    const g = m.guion([
      { llamadas: [VER] },
      { texto: "La Cama Queen Milán cuesta $1,234.00 + ITBMS." },
      ...Array.from({ length: 6 }, () => ({ llamadas: [VER], texto: "Un segundito, ya casi lo tengo." })),
      { texto: BUENA },
    ]);
    await m.conversar("¿cuánto cuesta la cama queen?");
    expect(g.doGenerateCalls.length).toBe(9);
    expect(g.prompts()[8]).toContain("<correccion>");
    expect(m.canal.textos.join("\n")).not.toMatch(/ya casi lo tengo|1,234/);
    expect(m.canal.textos.at(-1)).toContain("$499.00");
  });

  it("si ni al cerrar la corrección escribe, sale el primer borrador reparado", async () => {
    const m = crearMundo();
    m.guion([{ llamadas: [VER] }, { texto: "Con gusto le ayudo con la cama. Cuesta $1,234.00 + ITBMS." }, ...Array.from({ length: 6 }, () => ({ llamadas: [VER] })), { texto: "" }]);
    await m.conversar("¿cuánto cuesta la cama queen?");
    expect(m.canal.textos.at(-1)).toContain("Con gusto le ayudo con la cama.");
    expect(m.canal.textos.join("\n")).not.toContain("1,234");
  });
});

describe("la guardia narra_su_trabajo", () => {
  it.each([
    PREAMBULO,
    "Voy a consultar el catálogo para darle el precio.",
    "Permítame buscarlo en el inventario.",
    "Estoy verificando en el sistema.",
    "La clienta pregunta por la talla M.",
    "El cliente quiere saber el precio del envío.",
    "Respondo a la clienta con el precio.",
    "Según la herramienta, hay talla M.",
    "The customer is asking about diapers.",
    "Let me check the catalog first.",
    // Le contesta a la nota del sistema, no a la clienta (examen de Caleb, 2027-01-02).
    "Estoy listo para continuar.",
    "A la espera de lo que escriba la clienta para responderle confirmando lo que el equipo coordinó, sin reabrir temas ni ofrecer opciones nuevas.",
    "Estoy listo para continuar con Ana respetando lo que el equipo ya coordinó.",
    "Esperando su próximo mensaje para ayudarle de acuerdo a lo acordado.",
    "Estoy listo para ayudarle a Ana con su pregunta.",
    "Le contesto a Ana con lo que corresponde en este turno:",
    "Le respondo a María lo que preguntó.",
    "Voy a esperar su respuesta sobre el peso del bebé para confirmarle la talla correcta.",
  ])("la encuentra: %s", (t) => {
    expect(detectarNarraSuTrabajo(t)).toHaveLength(1);
    expect(analizar(t, ctx()).graves.map((g) => g.tipo)).toContain("narra_su_trabajo");
  });

  it.each([
    "El equipo lo revisa y se lo confirma por aquí.",
    "Perfecto, Ana. Apenas nos lleguen los pañales talla M, le aviso y coordinamos el envío.",
    "Su pedido ya está listo para enviar. Espero su respuesta para coordinar la entrega.",
    "El equipo coordina el despacho de su pedido con los detalles que ya tiene.",
    "Antes de responderle, ¿cuánto pesa su bebé?",
    "Ahorita no pude consultarlo, el equipo se lo confirma.",
    "¿Me permite su ubicación para calcular el envío?",
    "Con gusto le ayudo a buscar la talla. ¿Cuánto pesa su bebé?",
    "Si el cliente quiere cambiar la talla, tiene que avisar antes de la entrega.",
    "El cliente paga el envío al motorizado.",
    "En el catálogo de la página puede ver todas las tallas.",
    "Voy a pasarle con una vendedora.",
    "Let me know your baby's weight.",
  ])("no molesta a: %s", (t) => expect(detectarNarraSuTrabajo(t)).toEqual([]));

  it("quita solo esa oración", () => {
    expect(quitarGraves(`${PREAMBULO} Con gusto le ayudo.`, ctx())).toBe("Con gusto le ayudo.");
  });

  it("en el chat pide reescribir; si insiste, sale sin la oración", async () => {
    const m = crearMundo();
    const g = m.guion([{ llamadas: [VER] }, { texto: `${PREAMBULO} ${BUENA}` }, { texto: `${PREAMBULO} ${BUENA}` }]);
    await m.conversar("¿cuánto cuesta la cama queen?");
    expect(g.prompts()[2]).toContain("contar tus pasos");
    expect(m.canal.textos.join("\n")).not.toContain("Reviso la ficha");
    expect(m.canal.textos.at(-1)).toContain("$499.00");
  });

  it("vale para el borrador que redacta el modelo, no para lo que una persona escribió a mano", () => {
    expect(revisarBorrador(`${PREAMBULO} Con gusto le ayudo con su pedido.`, ctx({ escribePersona: true })).texto).toBe("Con gusto le ayudo con su pedido.");
    expect(analizar("Reviso el inventario y le aviso.", ctx({ escribePersona: true, escritoAMano: true })).graves).toEqual([]);
  });
});
