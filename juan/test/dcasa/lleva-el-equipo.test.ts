// Examen de Caleb, ronda 2 (2027-01-02): en un chat que viene llevando una persona del equipo, el asistente se presentaba («Buenas, soy
// Caleb») como si el chat empezara, reabría lo que el equipo había acordado y pedía datos otra vez. Ahora, con el último mensaje de la
// tienda escrito por una persona: no sale el saludo automático y el turno lleva la nota de respetar lo acordado.
import { describe, expect, it } from "vitest";
import { sePresentaSolo } from "../../src/motor/conversacion";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { ESTADO_INICIAL } from "../helpers/odooFalso";

/** Una persona del equipo escribe desde el teléfono de la tienda y después devuelve el chat al asistente. */
async function escribeElEquipo(m: Mundo, texto: string) {
  await m.motor.ingest(m.entrante(texto, { propio: true, id_mensaje: `wamid.EQUIPO.${texto.length}` }));
  m.odoo.estadoActual = { ...ESTADO_INICIAL };
  await m.motor.fijarEstado({ estado: "bot" });
}

describe("un chat que viene llevando el equipo", () => {
  it("no lleva el saludo automático y el turno trae la nota de respetar lo acordado", async () => {
    const m = crearMundo();
    await escribeElEquipo(m, "Hola, buenas. La talla M se nos agotó y nos llega la otra semana. Si gusta, le aviso apenas llegue.");
    const g = m.guion([{ texto: "Con gusto, el equipo le avisa apenas llegue." }]);
    await m.conversar("Ok, me avisa entonces. Gracias por todo.");
    const visto = String(g.prompts()[0]);
    expect(visto).toMatch(/\[Sistema: paso de la venta en este turno \(no lo escribió la clienta; no lo menciones\)\. Este chat lo viene llevando una persona del equipo.*Escríbele AHORA a la clienta.*esta nota no se contesta ni se comenta.*no lo reabras.*No saludes ni te presentes.*Lo último que ella escribió, y lo que te toca contestarle a ella: «[^»]+»\.\]/s);
    expect(visto).not.toContain("está dudando");
    const salio = m.canal.textos.join("\n");
    expect(salio).toContain("Con gusto, el equipo le avisa apenas llegue.");
    expect(salio).not.toMatch(/Soy \p{L}+, de /u);
  });

  it("una objeción en un chat del equipo también recibe la nota que la tienda tiene escrita", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_conocimiento = () => ({ encontrados: 1, resultados: [{ titulo: "Muestras", contenido: "No se envían muestras: se vende la caja completa.", etiquetas: "tienen muestras, para probar" }] });
    await escribeElEquipo(m, "Saludos, le escribo para ayudarle a cerrar la venta. ¿Me confirma su ubicación?");
    const g = m.guion([{ texto: "La entiendo." }]);
    await m.conversar("No creo que lo compre, como no tienen muestras…");
    const visto = String(g.prompts()[0]);
    expect(visto).toMatch(/Este chat lo viene llevando una persona del equipo.*De usted, siempre.*La tienda tiene escrito esto y puede tocar lo que ella acaba de decir.*«Muestras: No se envían muestras: se vende la caja completa\.»/s);
  });

  it("si el último mensaje de la tienda es del asistente, la nota del equipo no va", async () => {
    const m = crearMundo();
    await escribeElEquipo(m, "Hola, buenas. Ya le atiendo.");
    m.guion([{ texto: "La cama queen vale $40.00. ¿A qué barriada se la entregamos?" }]);
    await m.conversar("¿cuánto cuesta la cama queen?");
    const g = m.guion([{ texto: "Con gusto." }]);
    await m.conversar("es para Ancón, ¿cuánto sería con el envío?");
    expect(String(g.prompts()[0])).not.toContain("Este chat lo viene llevando una persona del equipo");
  });
});

describe("el saludo automático no repite la presentación", () => {
  it("sePresentaSolo reconoce que el mensaje ya dice quién escribe", () => {
    expect(sePresentaSolo("Soy Caleb, de Baby Caleb Panamá, una tienda en línea.", "Caleb")).toBe(true);
    expect(sePresentaSolo("Le escribe CALEB, el asistente.", "Caleb")).toBe(true);
    expect(sePresentaSolo("Con gusto le ayudo.", "Caleb")).toBe(false);
    expect(sePresentaSolo("Soy Caleb.", undefined)).toBe(false);
    expect(sePresentaSolo("Soy Caleb.", "")).toBe(false);
  });

  it("si el primer mensaje ya se presenta, sale una sola presentación", async () => {
    const m = crearMundo({ config: { nombre_asistente: "Caleb" } });
    m.guion([{ texto: "Soy Caleb, el asistente de la tienda. ¿En qué le puedo ayudar?" }]);
    await m.conversar("¿quién me escribe?");
    expect(m.canal.textos.join("\n").match(/\bSoy Caleb\b/g) ?? []).toHaveLength(1);
    // Y si el primer mensaje no se presenta, el saludo automático sí sale, con el nombre.
    const otro = crearMundo({ config: { nombre_asistente: "Caleb" } });
    otro.guion([{ texto: "Con gusto le ayudo." }]);
    await otro.conversar("hola, buenas");
    expect(otro.canal.textos.join("\n").match(/\bSoy Caleb\b/g) ?? []).toHaveLength(1);
  });
});
