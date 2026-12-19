/**
 * Los mensajes del teléfono del negocio no callan a Caleb por accidente (análisis de 1.309 conversaciones, 2026-12-02: 89 de los 98
 * clientes que se quedaron sin respuesta acababan de recibir un mensaje del teléfono; la respuesta automática de WhatsApp Business saltó
 * 46 veces justo después de que el cliente escribió y el asistente se quedó callado todas las veces).
 *
 * Un mensaje del teléfono (WhatsApp por QR, `propio`) solo toma la conversación si contesta al cliente como una persona: entre
 * `TOMA_DESDE_MS` (10 s) y `TOMA_HASTA_MS` (30 min) después de su último mensaje. Antes de 10 s (la respuesta automática) o sin un
 * mensaje reciente del cliente (la dueña escribiendo para empezar: «¿Desea algún pedido?») se guarda en la historia, el asistente lo ve,
 * y no se calla ni se cancela su seguimiento (a Odoo le llega con `toma: false`). Lo que escribe una vendedora desde el panel, igual que
 * siempre.
 */
import { describe, expect, it } from "vitest";
import { TOMA_DESDE_MS, TOMA_HASTA_MS, tomaLaConversacion } from "../../src/motor/conversacion";
import { crearMundo } from "../helpers/mundo";

const AUTOMATICA = "¡Hola! Gracias por escribir a Baby Caleb. Te responderemos en breve.";

describe("cuándo un mensaje del teléfono toma la conversación", () => {
  it("solo en WhatsApp por QR, y solo si contesta entre 10 s y 24 h después del cliente (antes 30 min; 2026-12-19)", () => {
    expect([TOMA_DESDE_MS, TOMA_HASTA_MS]).toEqual([10_000, 24 * 3600_000]);
    const t = 1_000_000_000;
    expect(tomaLaConversacion("whatsapp_qr", t + 3_000, t)).toBe(false);
    expect(tomaLaConversacion("whatsapp_qr", t + 10_000, t)).toBe(true);
    // Yuli contestando tarde desde el teléfono (conversaciones 481 y 465: a los 40 min y a las 2 h) sí toma la conversación.
    expect(tomaLaConversacion("whatsapp_qr", t + 40 * 60_000, t)).toBe(true);
    expect(tomaLaConversacion("whatsapp_qr", t + 2 * 3600_000, t)).toBe(true);
    expect(tomaLaConversacion("whatsapp_qr", t + 23 * 3600_000, t)).toBe(true);
    expect(tomaLaConversacion("whatsapp_qr", t + 25 * 3600_000, t)).toBe(false);
    expect(tomaLaConversacion("whatsapp_qr", t, null)).toBe(false);
    expect(tomaLaConversacion("whatsapp_qr", t - 5_000, t)).toBe(false);
    expect(tomaLaConversacion("telegram", t + 1_000, t)).toBe(true);
  });
});

describe("el teléfono no calla a Caleb por accidente", () => {
  it("la respuesta automática de WhatsApp Business (a los 2 s) no lo calla: el cliente recibe su respuesta", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "Con gusto le ayudo. ¿Qué talla busca?" }]);
    await m.escribir("hola, ¿tienen pañales?");
    await m.pasar(2_000);
    const r = await m.escribir(AUTOMATICA, { propio: true });
    expect(r.accion).toBe("propio");
    await m.pasar(16_000);
    expect(g.doGenerateCalls.length).toBe(1);
    expect(m.canal.textos.join("\n")).toContain("¿Qué talla busca?");
    const registro = m.odoo.mensajes.find((x) => x.autor === "vendedora")!;
    expect(registro).toMatchObject({ texto: AUTOMATICA, toma: false });
  });

  it("la dueña escribe para empezar («¿Desea algún pedido?»): cuando la clienta contesta, Caleb la atiende", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "¡Qué bueno! ¿Qué talla usa su bebé?" }]);
    await m.escribir("¿Desea algún pedido?", { propio: true });
    await m.pasar(60 * 60_000);
    expect(m.odoo.mensajes.find((x) => x.autor === "vendedora")).toMatchObject({ texto: "¿Desea algún pedido?", toma: false });
    await m.conversar("sí, quiero pañales");
    expect(g.doGenerateCalls.length).toBe(1);
    expect(m.canal.textos.join("\n")).toContain("¿Qué talla usa su bebé?");
    // El asistente sabe a qué contesta: lo que le escribió el teléfono va como nota en el mensaje de la clienta.
    expect(g.prompts()[0]).toContain("[Antes, la tienda le escribió desde su teléfono: «¿Desea algún pedido?»]");
  });

  it("un mensaje mucho después del último del cliente (más de 24 h) tampoco lo calla", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Hola." }, { texto: "Con gusto, ¿qué talla?" }]);
    await m.conversar("hola");
    await m.pasar(25 * 3600_000);
    await m.escribir("¿Pudo ver los pañales?", { propio: true });
    await m.pasar(60_000);
    await m.conversar("sí, quiero la talla M");
    expect(m.canal.textos.at(-1)).toContain("¿qué talla?");
  });

  it("Yuli contestando desde el teléfono a los 40 min sí calla a Caleb (conversación 481)", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "Hola." }, { texto: "no debería salir" }]);
    await m.conversar("hola, ¿tienen pañales?");
    await m.pasar(40 * 60_000);
    await m.escribir("Hola, soy Yuli. Sí, ¿qué talla busca?", { propio: true });
    await m.pasar(30_000);
    expect(m.odoo.mensajes.find((x) => x.autor === "vendedora")!.toma).toBeUndefined();
    await m.conversar("la M");
    await m.pasar(2 * 60_000);
    expect(g.doGenerateCalls.length).toBe(1);
    expect(m.canal.textos.at(-1)).toBe("Hola.");
  });

  it("una persona contestando (a los 12 s) sí toma la conversación, como siempre", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "no debería salir" }]);
    await m.escribir("hola, ¿tienen pañales?");
    await m.pasar(12_000);
    await m.escribir("Hola, soy Ana. Sí tenemos, ¿qué talla?", { propio: true });
    await m.pasar(20_000);
    await m.conversar("la M");
    expect(m.odoo.mensajes.find((x) => x.autor === "vendedora")!.toma).toBeUndefined();
    expect(g.doGenerateCalls.length).toBe(0);
    expect(m.canal.salidas.length).toBe(0);
  });
});
