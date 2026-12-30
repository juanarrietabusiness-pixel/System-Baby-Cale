// Conversación 322 (2026-12-14, WhatsApp por QR): la clienta escribió «S» y enseguida «7 libras». El segundo mensaje llegó MIENTRAS
// el bot preparaba la respuesta al primero: salió esa respuesta y, en el turno siguiente, otra para «7 libras». Dos respuestas
// seguidas a lo que era una sola pregunta. Arreglo: si el turno no cambió nada en Odoo, se bota sin enviar y lo pendiente se contesta
// junto, una sola vez. Los datos son de ejemplo: nada de la clienta real.
import { describe, expect, it } from "vitest";
import { crearMundo } from "../helpers/mundo";

const SOLO_S = "La talla S es para bebés de 3 a 6 kg. ¿Cuánto pesa su bebé?";
// Sin datos del catálogo (no hace falta para la ráfaga): lo que trae una caja solo sale del catálogo (2026-12-17).
const JUNTAS = "Con 7 libras, ya le busco la talla que le queda.";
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
        // Sumar el envío a la cotización: una escritura que no se puede repetir sin riesgo (la pregunta sin respuesta sí: 2026-12-23).
        llamadas: [{ nombre: "agregar_envio", args: { lugar_id: 77 } }],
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

  it("se bota dos veces seguidas como mucho: si la clienta sigue escribiendo, la tercera respuesta sí sale", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    const TERCERA = "Con 7 libras y de cierre, la suya es la S.";
    m.guion([
      { texto: SOLO_S, alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: JUNTAS, alGenerar: async () => void (await m.escribir("y de cierre")) },
      { texto: TERCERA, alGenerar: async () => void (await m.escribir("cuánto cuesta")) },
      { texto: OTRA },
    ]);
    await m.escribir("S");
    await m.pasar(16_000); // se bota la primera
    await m.pasar(16_000); // y la segunda
    expect(respuestasDelBot(m, antes)).toEqual([]);
    await m.pasar(16_000); // la tercera sale aunque llegó «cuánto cuesta»
    expect(respuestasDelBot(m, antes)).toEqual([TERCERA]);
    await m.pasar(16_000); // «cuánto cuesta» tiene su respuesta
    expect(respuestasDelBot(m, antes)).toEqual([TERCERA, OTRA]);
  });

  // 2026-12-17: un turno que solo dejó una nota o abrió la oportunidad también se rehace; la misma escritura no vuelve a Odoo.
  it("si el turno solo anotó la conversación, también se bota; la misma nota no se escribe dos veces", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    const nota = { nota: "Pregunta por la talla S" };
    m.guion([
      { llamadas: [{ nombre: "anotar_conversacion", args: nota }], alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: SOLO_S },
      { llamadas: [{ nombre: "anotar_conversacion", args: nota }] },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([]);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    expect(m.odoo.de("anotar_conversacion")).toHaveLength(1);
  });

  it("con la oportunidad abierta en el turno botado, el rehecho no la vuelve a crear (y una nota distinta sí llega)", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    const oportunidad = { resumen: "Pañales talla S", interes: "pañales" };
    m.guion([
      { llamadas: [{ nombre: "crear_oportunidad", args: oportunidad }], alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: SOLO_S },
      {
        llamadas: [
          { nombre: "crear_oportunidad", args: oportunidad },
          { nombre: "anotar_conversacion", args: { nota: "El bebé pesa 7 libras" } },
        ],
      },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    expect(m.odoo.de("crear_oportunidad")).toHaveLength(1);
    expect(m.odoo.de("anotar_conversacion")).toHaveLength(1);
  });

  it("la respuesta guardada solo vale para el turno que rehace: después, la misma nota vuelve a llegar a Odoo", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    const nota = { nota: "Pregunta por la talla S" };
    m.guion([
      { llamadas: [{ nombre: "anotar_conversacion", args: nota }], alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: SOLO_S },
      { texto: JUNTAS },
      { llamadas: [{ nombre: "anotar_conversacion", args: nota }] },
      { texto: OTRA },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
    await m.conversar("otra cosa");
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS, OTRA]);
    expect(m.odoo.de("anotar_conversacion")).toHaveLength(2);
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

// Conversaciones 489 y 494 (2026-12-19): otra vez dos respuestas seguidas. Dos huecos: un turno que miraba los kits (solo lectura) no
// se rehacía, y un mensaje que llegaba mientras se le preguntaba a Odoo si se podía enviar (lo último antes de enviar) no se veía.
describe("conversaciones 489 y 494: los huecos de la ráfaga rehecha", () => {
  it("un turno que solo miró los kits también se bota y se contesta junto", async () => {
    const m = await conversacionEmpezada();
    m.odoo.defs = [...m.odoo.defs, { nombre: "kits_vigentes", descripcion: "Los kits de la tienda.", parametros: { type: "object", properties: {}, required: [] } }];
    m.odoo.manejadores.kits_vigentes = () => ({ kits: [] });
    const antes = m.canal.textos.length;
    m.guion([
      { llamadas: [{ nombre: "kits_vigentes", args: {} }], alGenerar: async () => void (await m.escribir("7 libras")) },
      { texto: SOLO_S },
      { texto: JUNTAS },
    ]);
    await m.escribir("S");
    await m.pasar(16_000);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
  });

  it("si la clienta escribe mientras se le pregunta a Odoo si se puede enviar, también se contesta todo junto", async () => {
    const m = await conversacionEmpezada();
    const antes = m.canal.textos.length;
    const estado = m.odoo.estado.bind(m.odoo);
    let armado = false;
    m.odoo.estado = async (canal, id) => {
      if (armado) {
        armado = false;
        await m.escribir("7 libras");
      }
      return estado(canal, id);
    };
    m.guion([{ texto: SOLO_S, alGenerar: async () => void (armado = true) }, { texto: JUNTAS }]);
    await m.escribir("S");
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([]);
    await m.pasar(16_000);
    expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
  });
});

// 2026-12-23 (conversaciones 512, 519, 527, 562): dos respuestas seguidas otra vez. Un turno que cotizaba el envío (solo lee) o que
// anotaba una pregunta sin respuesta (Odoo la junta) siempre salía.
describe("2026-12-23: cotizar el envío y anotar una pregunta también se rehacen", () => {
  for (const [nombre, args, resultado] of [
    ["cotizar_envio", { lugar: "Zona de Prueba" }, { estado: "cotizado" }],
    ["registrar_pregunta_sin_respuesta", { pregunta: "¿traen regalo?" }, { registrada: true, veces: 1 }],
  ] as const) {
    it(`un turno que solo llamó ${nombre} se bota y se contesta junto`, async () => {
      const m = await conversacionEmpezada();
      m.odoo.manejadores[nombre] = () => resultado;
      const antes = m.canal.textos.length;
      m.guion([
        { llamadas: [{ nombre, args }], alGenerar: async () => void (await m.escribir("7 libras")) },
        { texto: SOLO_S },
        { llamadas: [{ nombre, args }] },
        { texto: JUNTAS },
      ]);
      await m.escribir("S");
      await m.pasar(16_000);
      await m.pasar(16_000);
      expect(respuestasDelBot(m, antes)).toEqual([JUNTAS]);
      // La pregunta anotada no se manda dos veces: el turno rehecho reusa la respuesta guardada.
      if (nombre === "registrar_pregunta_sin_respuesta") expect(m.odoo.de(nombre)).toHaveLength(1);
    });
  }
});
