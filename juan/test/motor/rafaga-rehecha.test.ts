// Conversación 322 (2026-12-14, WhatsApp por QR): la clienta escribió «S» y enseguida «7 libras». El segundo mensaje llegó MIENTRAS
// el bot preparaba la respuesta al primero: salió esa respuesta y, en el turno siguiente, otra para «7 libras». Dos respuestas
// seguidas a lo que era una sola pregunta. Arreglo: si el turno no cambió nada en Odoo, se bota sin enviar y lo pendiente se contesta
// junto, una sola vez. Los datos son de ejemplo: nada de la clienta real.
import { describe, expect, it } from "vitest";
import { crearMundo } from "../helpers/mundo";

const SOLO_S = "La talla S es para bebés de 3 a 6 kg. ¿Cuánto pesa su bebé?";
const JUNTAS = "Con 7 libras le queda la talla S: caja de 160 pañales.";
const OTRA = "Con gusto le ayudo.";

/** Lo que mandó el bot después de la presentación (la primera burbuja de la conversación). */
function respuestasDelBot(m: ReturnType<typeof crearMundo>, desde: number): string[] {
  return m.canal.textos.slice(desde);
}

async function conversacionEmpezada() {
  const m = crearMundo();
  m.guion([{ texto: OTRA }]);
  await m.conversar("hola");
  return m;
}

describe("conversación 322: la clienta escribe mientras el bot piensa y recibe UNA sola respuesta", () => {
  it("si llega otro mensaje antes de enviar y el turno no cambió nada, se bota y se contesta todo junto", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    m.guion([
      {
        texto: SOLO_S,
        alGenerar: async () => {
          await m.escribir("7 libras");
        },
      },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000); // la ráfaga de «S»: el turno se prepara y, mientras, llega «7 libras»
    expect(respuestasDelBot(m, antes)).toEqual([]);
    await m.pasar(16_000); // la ráfaga de «7 libras»
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    // El modelo vio las dos cosas en el turno que sí salió.
    const ultimo = m.modelo.prompts().at(-1) ?? "";
    expect(ultimo).toContain("7 libras");
    expect(ultimo).toMatch(/"S"|\bS\b/);
    // Y no sale nada más después.
    await m.pasar(5 * 60_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    expect(m.registros.some((r) => /escribió mientras el bot pensaba/.test(r.mensaje))).toBe(true);
  });

  it("con solo consultas (buscar productos) en el turno, también se bota y se contesta junto", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    m.guion([
      {
        llamadas: [{ nombre: "buscar_productos", args: { consulta: "pañal talla S" } }],
        alGenerar: async () => {
          await m.escribir("7 libras");
        },
      },
      { texto: SOLO_S },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
  });

  it("si el turno ya escribió en Odoo, su respuesta sale igual (no se arriesga a repetir lo que hizo)", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    m.guion([
      {
        llamadas: [{ nombre: "anotar_conversacion", args: { nota: "Pregunta por la talla S" } }],
        alGenerar: async () => {
          await m.escribir("7 libras");
        },
      },
      { texto: SOLO_S },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([SOLO_S]);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([SOLO_S, JUNTAS]);
  });

  it("se bota una sola vez seguida: si la clienta vuelve a escribir mientras se rehace, esa respuesta sí sale", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    m.guion([
      { texto: SOLO_S, alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: JUNTAS, alGenerar: async () => void (await m.escribir("y de cierre")) },
      { texto: OTRA },
    ]);
    await m.escribir("S");
    await m.pasar(16_000); // se bota la primera
    await m.pasar(16_000); // la rehecha sale aunque llegó «y de cierre»
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    await m.pasar(16_000); // «y de cierre» tiene su respuesta
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS, OTRA]);
  });

  it("sin mensajes nuevos, nada cambia: la respuesta sale en su turno", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    m.guion([{ texto: SOLO_S }]);
    await m.escribir("S");
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([SOLO_S]);
  });
});
