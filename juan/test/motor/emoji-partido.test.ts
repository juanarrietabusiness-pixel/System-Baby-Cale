/**
 * Un recorte que cae en medio de un emoji deja medio emoji suelto, y Meta rechaza la petición ENTERA («unexpected end of hex escape»):
 * los reintentos mandaban lo mismo y la clienta se quedaba sin respuesta. Los recortes ya no parten emojis y, en la última puerta,
 * ninguna mitad suelta llega al modelo venga de donde venga.
 */
import { generateText } from "ai";
import { describe, expect, it } from "vitest";
import { recortar, sinMitadesDeEmoji } from "../../src/dcasa/texto";
import { clasificarConIa } from "../../src/motor/comentarios";
import { consultasComoTexto, correrTurno } from "../../src/motor/modelo";
import { conTextoEntero, limpiarTextos } from "../../src/motor/texto-entero";
import { modeloGuionado, modeloQueDice, type ModeloGuionado } from "../helpers/modeloGuionado";
import { crearMundo } from "../helpers/mundo";

const MEDIO = "👶".slice(0, 1);
const SUELTA = /\p{Surrogate}/u;
/** Lo que recibió el modelo, sin pasar por JSON (JSON esconde la mitad suelta detrás de «\ud83d»). */
const recibido = (g: ModeloGuionado): string => {
  const textos: string[] = [];
  const andar = (v: unknown): void => {
    if (typeof v === "string") textos.push(v);
    else if (v && typeof v === "object") Object.values(v).forEach(andar);
  };
  g.doGenerateCalls.forEach((c) => andar(c.prompt));
  return textos.join("\n");
};

describe("recortar sin partir un emoji", () => {
  it("el emoji que no cabe entero se queda fuera; lo demás se recorta igual que antes", () => {
    expect(recortar("abc👶", 4)).toBe("abc");
    expect(recortar("abc👶", 5)).toBe("abc👶");
    expect(recortar("abcdef", 4)).toBe("abcd");
    for (let n = 0; n <= 12; n++) expect(recortar("👶👼🏻 hola 🙌🏻", n)).not.toMatch(SUELTA);
  });

  it("quita las mitades sueltas y respeta los emojis enteros", () => {
    expect(sinMitadesDeEmoji(`a${MEDIO}b👼🏻${"👶".slice(1)}`)).toBe("ab👼🏻");
  });

  it("limpia a cualquier profundidad y no copia lo que ya estaba bien", () => {
    const imagen = new Uint8Array([1, 2]);
    const bien = { a: ["👶"], imagen };
    expect(limpiarTextos(bien)).toBe(bien);
    expect(limpiarTextos({ a: [{ b: `x${MEDIO}` }], imagen })).toEqual({ a: [{ b: "x" }], imagen });
  });
});

describe("ninguna mitad de emoji llega al modelo", () => {
  it("un resultado largo cortado justo en el emoji", () => {
    for (let n = 1480; n < 1500; n++) expect(consultasComoTexto([{ herramienta: "x", resultado: "a".repeat(n) + "👶".repeat(20) }])).not.toMatch(SUELTA);
  });

  it("correrTurno limpia las instrucciones y la conversación", async () => {
    const g = modeloQueDice("Con gusto.");
    await correrTurno({ modelo: g, proveedor: "meta", nivel: "rapido", sistemaEstable: `uno${MEDIO}`, sistemaDinamico: `dos${MEDIO}`, mensajes: [{ role: "user", content: `hola${MEDIO}` }], herramientas: {} });
    expect(recibido(g)).toContain("hola");
    expect(recibido(g)).not.toMatch(SUELTA);
  });

  it("la clasificación de un comentario también", async () => {
    const g = modeloQueDice("pregunta");
    await clasificarConIa(`${"a".repeat(999)}👶`, [{ modelo: g, proveedor: "meta", nombre: "m" }]).catch(() => {});
    expect(g.doGenerateCalls.length).toBe(1);
    expect(recibido(g)).not.toMatch(SUELTA);
  });

  it("lo que devuelve una herramienta a mitad del turno se limpia en el paso siguiente", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_conocimiento = () => ({ resultados: [{ titulo: "Pago", texto: `Aceptamos Yappy ${MEDIO}`, score: 1 }] });
    const g = m.guion([{ llamadas: [{ nombre: "buscar_conocimiento", args: { consulta: "pago" } }] }, { texto: "Con gusto le ayudo." }]);
    await m.conversar("¿cómo pago?");
    expect(g.doGenerateCalls.length).toBe(2);
    expect(recibido(g)).toContain("Aceptamos Yappy");
    expect(recibido(g)).not.toMatch(SUELTA);
  });

  it("un mensaje larguísimo de la clienta, cortado en el emoji, se contesta", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "Con gusto le ayudo." }]);
    await m.conversar(`${"a".repeat(1999)}👶 y sigo`);
    expect(recibido(g)).toContain("mensaje muy largo");
    expect(recibido(g)).not.toMatch(SUELTA);
    expect(m.canal.textos.at(-1)).toContain("Con gusto le ayudo.");
  });

  it("el modelo envuelto sigue siendo el mismo modelo", async () => {
    const g = modeloGuionado([{ texto: "ok" }], "otro-modelo");
    expect((await generateText({ model: conTextoEntero(g), prompt: "hola" })).text).toBe("ok");
    expect(conTextoEntero(g)).toMatchObject({ modelId: "otro-modelo" });
  });
});
