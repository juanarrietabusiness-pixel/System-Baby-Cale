/**
 * Recién devuelta por una persona (incidente del 2026-12-02). Después de que alguien del equipo tocó «Devolver al asistente», la clienta
 * preguntó «¿tú sabes cuál es mi ubicación?» y el asistente la volvió a pasar a una vendedora: «Listo, ya avisé a una vendedora…» salió tres
 * veces en el mismo chat.
 *
 *   · Al devolverla (`POST /odoo/estado` «bot») el Worker anota cuándo; por `RECIEN_DEVUELTA_MS` el contexto del chat dice que la atienda él.
 *   · Si en ese rato el modelo llama a `pasar_a_vendedora` sin un motivo del cliente (pide una persona, se queja, un pago o un archivo,
 *     cambiar la entrega, o contesta a la oferta de una vendedora) ni de una herramienta, no se pasa: recibe que la siga atendiendo.
 *   · «persona» sigue pasando siempre, sin el modelo (regla 1).
 *   · «Ya avisé a una vendedora» no se repite igual si ya se dijo en los últimos mensajes.
 */
import { describe, expect, it } from "vitest";
import { contextoDelChat, LINEA_RECIEN_DEVUELTA } from "../../src/dcasa/prompt";
import { TEXTO_SIN_DATO } from "../../src/dcasa/salvaguardas";
import { AVISOS_DE_VENDEDORA_SIN_REPETIR, sinElAvisoDeVendedora, sinRepetirElAvisoDeVendedora } from "../../src/dcasa/textos";
import { RECIEN_DEVUELTA_MS } from "../../src/motor/conversacion";
import { motivoParaVolverAPasar, RegistroDelTurno } from "../../src/motor/herramientas";
import { CONFIG_POR_DEFECTO } from "../../src/config";
import { AHORA_INICIAL, crearMundo, type Mundo } from "../helpers/mundo";
import { ESTADO_INICIAL } from "../helpers/odooFalso";
import type { PasoDelGuion } from "../helpers/modeloGuionado";

const AVISO_DE_ODOO = "Listo, ya avisé a una vendedora. Te escribe por aquí en unos minutos.";

/** Una vendedora la tomó y la devolvió al asistente (Odoo vuelve a «bot» y avisa al Worker). */
async function devolver(m: Mundo) {
  await m.motor.fijarEstado({ estado: "humano" });
  m.odoo.estadoActual = { ...ESTADO_INICIAL };
  await m.motor.fijarEstado({ estado: "bot" });
}

/** El modelo intenta pasar la conversación y después escribe `texto`. */
const intentaPasar = (texto: string, urgencia = "normal"): PasoDelGuion[] => [
  { llamadas: [{ nombre: "pasar_a_vendedora", args: { motivo: "El cliente pregunta por su ubicación.", urgencia } }] },
  { texto },
];
const ultimoPrompt = (m: Mundo) => JSON.stringify(m.modelo.doGenerateCalls.at(-1)?.prompt ?? "");
/** Lo que le devolvieron las herramientas al modelo en su último paso. */
const resultados = (m: Mundo) => JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"));

describe("el contexto del chat dice que una persona acaba de devolver la conversación", () => {
  const base = { canal: "whatsapp_qr" as const, ahora: AHORA_INICIAL, presentacionEnviada: false };

  it("solo mientras dura", () => {
    expect(contextoDelChat(CONFIG_POR_DEFECTO, { ...base, recienDevuelta: true })).toContain(LINEA_RECIEN_DEVUELTA);
    expect(contextoDelChat(CONFIG_POR_DEFECTO, base)).not.toContain(LINEA_RECIEN_DEVUELTA);
    expect(LINEA_RECIEN_DEVUELTA).toMatch(/no la vuelvas a pasar a una vendedora, salvo que el cliente pida una persona, se queje, hable de un pago o de un comprobante/);
  });

  it("al devolverla, el siguiente turno lo lleva; pasados los 30 minutos, ya no", async () => {
    expect(RECIEN_DEVUELTA_MS).toBe(30 * 60_000);
    const m = crearMundo();
    m.guion([{ texto: "Con gusto." }]);
    await devolver(m);
    await m.conversar("hola, ¿siguen ahí?");
    expect(ultimoPrompt(m)).toContain(LINEA_RECIEN_DEVUELTA);
    await m.pasar(RECIEN_DEVUELTA_MS);
    await m.conversar("¿y tienen talla M?");
    expect(ultimoPrompt(m)).not.toContain(LINEA_RECIEN_DEVUELTA);
  });

  it("si una persona la vuelve a tomar, se olvida", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto." }]);
    await devolver(m);
    await m.motor.fijarEstado({ estado: "humano", pausada_hasta: new Date(m.ahora() + 60_000).toISOString() });
    m.odoo.estadoActual = { ...ESTADO_INICIAL };
    await m.pasar(2 * 60_000);
    await m.conversar("hola");
    expect(ultimoPrompt(m)).not.toContain(LINEA_RECIEN_DEVUELTA);
  });
});

describe("recién devuelta, no se vuelve a pasar sin un motivo", () => {
  it("«¿tú sabes cuál es mi ubicación?»: no va a Odoo, el modelo recibe que la atienda él y el bot sigue contestando (incidente)", async () => {
    const m = crearMundo();
    await devolver(m);
    m.guion(intentaPasar("Tenemos guardada su ubicación en Villa Lucre, San Miguelito. ¿Se lo llevamos ahí?"));
    await m.conversar("¿tú sabes cuál es mi ubicación?");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
    expect(resultados(m)).toContain("recien_devuelta");
    expect(m.canal.textos.join("\n")).toContain("¿Se lo llevamos ahí?");
    expect(m.canal.textos.join("\n")).not.toContain("ya avisé a una vendedora");
    expect(m.registros.some((r) => r.mensaje.includes("recién devuelta"))).toBe(true);
    // No quedó en pausa: el siguiente mensaje se contesta.
    m.guion([{ texto: "Perfecto, le confirmo el envío." }]);
    await m.conversar("sí, ahí mismo");
    expect(m.canal.textos.join("\n")).toContain("Perfecto, le confirmo el envío.");
  });

  it("si el modelo igual dice «ya avisé a una vendedora» sin haber avisado, eso no sale", async () => {
    const m = crearMundo();
    await devolver(m);
    m.guion(intentaPasar("Listo, ya avisé a una vendedora para que le atienda por aquí. Ella le escribe en cuanto pueda."));
    const antes = m.canal.textos.length;
    await m.conversar("¿tú sabes cuál es mi ubicación?");
    const nuevos = m.canal.textos.slice(antes).join("\n");
    expect(nuevos).not.toContain("ya avisé");
    expect(nuevos).toContain(TEXTO_SIN_DATO);
    // «El equipo se lo confirma por aquí» es una promesa: la pregunta queda anotada para el equipo (2.5).
    await m.pasar(5_000);
    expect(m.odoo.preguntasSinRespuesta).toHaveLength(1);
    expect(String(m.odoo.preguntasSinRespuesta[0].pregunta)).toContain("¿tú sabes cuál es mi ubicación?");
    expect(sinElAvisoDeVendedora(`Le confirmo su zona. ${AVISO_DE_ODOO}`)).toBe("Le confirmo su zona.");
  });

  it("«persona» pasa siempre, sin el modelo (regla 1)", async () => {
    const m = crearMundo();
    await devolver(m);
    const g = m.guion([{ texto: "(no debe pensar)" }]);
    await m.conversar("quiero hablar con una persona");
    expect(g.doGenerateCalls).toHaveLength(0);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it.each([
    ["una queja", "esto es una estafa, nadie me responde"],
    ["un pago", "ya hice la transferencia, ¿me confirman?"],
    ["cambiar la entrega", "hoy no hay nadie en casa, ¿puede ser mañana?"],
    ["alguien del equipo", "¿me puede atender alguien de la tienda?"],
  ])("con %s, sí pasa", async (_motivo, texto) => {
    const m = crearMundo();
    await devolver(m);
    m.guion(intentaPasar("x"));
    await m.conversar(texto);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it("si el modelo lo marca urgente (reclamo o pago), pasa", async () => {
    const m = crearMundo();
    await devolver(m);
    m.guion(intentaPasar("x", "alta"));
    await m.conversar("no me gustó cómo me trataron");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it("si una herramienta de este turno dice que se pase (las cotizaciones las prepara una vendedora), pasa", async () => {
    const m = crearMundo();
    m.odoo.cotizacionAutomatica = false;
    await devolver(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, ...intentaPasar("x")]);
    await m.conversar("cotícemela por favor");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it("pasados los 30 minutos, todo como siempre", async () => {
    const m = crearMundo();
    await devolver(m);
    await m.pasar(RECIEN_DEVUELTA_MS + 60_000);
    m.guion(intentaPasar("x"));
    await m.conversar("¿tú sabes cuál es mi ubicación?");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it("los motivos, uno por uno", () => {
    const reg = new RegistroDelTurno();
    const sin = { textoDelCliente: "¿tú sabes cuál es mi ubicación?", ultimoDelBot: "Con gusto le ayudo.", trajoArchivo: false };
    expect(motivoParaVolverAPasar(sin, {}, reg)).toBe(false);
    expect(motivoParaVolverAPasar({ ...sin, trajoArchivo: true }, {}, reg), "un archivo puede ser un comprobante").toBe(true);
    expect(motivoParaVolverAPasar({ ...sin, ultimoDelBot: "La entrega se la confirma una vendedora. ¿Desea que le pase su consulta?", textoDelCliente: "sí" }, {}, reg)).toBe(true);
    expect(motivoParaVolverAPasar(sin, { urgencia: "alta" }, reg)).toBe(true);
    const conProducto = new RegistroDelTurno();
    conProducto.haySinPublicar = true;
    expect(motivoParaVolverAPasar(sin, {}, conProducto)).toBe(true);
  });
});

describe("«ya avisé a una vendedora» no se repite igual", () => {
  const PRIMERO = "Listo, ya avisé a una vendedora para que le atienda por aquí. Ella le escribe en cuanto pueda.";

  it("la primera vez sale tal cual; después, otra forma que no se haya dicho", () => {
    expect(sinRepetirElAvisoDeVendedora(PRIMERO, ["Hola, ¿en qué le ayudo?"])).toBe(PRIMERO);
    const segundo = sinRepetirElAvisoDeVendedora(PRIMERO, [PRIMERO]);
    expect(segundo).toBe(AVISOS_DE_VENDEDORA_SIN_REPETIR[0]);
    const tercero = sinRepetirElAvisoDeVendedora(PRIMERO, [PRIMERO, segundo]);
    expect(tercero).toBe(AVISOS_DE_VENDEDORA_SIN_REPETIR[1]);
    expect(sinRepetirElAvisoDeVendedora(PRIMERO, [PRIMERO, segundo, tercero])).toBe(AVISOS_DE_VENDEDORA_SIN_REPETIR[1]);
  });

  it("solo cambia el aviso: lo demás del mensaje queda; y el de fuera de horario (con la hora) no se toca", () => {
    expect(sinRepetirElAvisoDeVendedora(`Con gusto 🙏🏻 ${AVISO_DE_ODOO}`, [AVISO_DE_ODOO])).toBe(`Con gusto 🙏🏻 ${AVISOS_DE_VENDEDORA_SIN_REPETIR[0]}`);
    const deNoche = "Ya dejé su consulta anotada para una vendedora. Le escribe mañana a las 8:00 a. m.";
    expect(sinRepetirElAvisoDeVendedora(deNoche, [deNoche])).toBe(deNoche);
  });

  it("en el chat: pasó, se la devolvieron y pide una persona otra vez → no le sale la misma frase", async () => {
    const m = crearMundo();
    m.guion(intentaPasar(AVISO_DE_ODOO));
    await m.conversar("necesito que me ayuden con mi pedido");
    expect(m.canal.textos.join("\n")).toContain(AVISO_DE_ODOO);
    await devolver(m);
    const antes = m.canal.textos.length;
    await m.conversar("persona");
    const nuevos = m.canal.textos.slice(antes).join("\n");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(2);
    expect(nuevos).not.toContain(AVISO_DE_ODOO);
    expect(nuevos).toContain(AVISOS_DE_VENDEDORA_SIN_REPETIR[0]);
  });
});
