/**
 * La ubicación de antes y la de ahora (incidentes del 2026-12-02). Clientas con un punto guardado de una compra en la web dijeron por nota de
 * voz «no estoy allá… envíenlo a mi ubicación actual, cuánto sería hasta donde estoy» y «me mudé y quiero saber cuánto cuesta el envío»: el
 * asistente cotizó (y pasó a una vendedora) con la dirección de antes.
 *
 *   · Odoo ya no cotiza un punto de antes sin preguntar: devuelve `confirmar_ubicacion` (sin precio ni vendedora) y solo con el sí de la
 *     clienta (`confirmada: true`) da el precio. El modelo ve `confirmada` en el esquema de `cotizar_envio` (si Odoo no lo declara, el Worker
 *     lo pone y no se lo manda).
 *   · Si en ese turno la clienta dijo que se mudó o pide su ubicación actual, el Worker no deja usar la de antes: quita `confirmada` y cambia
 *     `confirmar_ubicacion` por la orden de pedirle la de ahora.
 *   · Con su ubicación, el destino se nombra con SU zona («Envío a Brisas del Golf, San Miguelito: $5.»), no con el lugar de la tabla que
 *     pone el precio (un sitio conocido): la guardia lo deja pasar porque Odoo pone esa zona entre los nombres del respaldo.
 */
import { describe, expect, it } from "vitest";
import { diceQueNoEstaAhi } from "../../src/dcasa/intencion";
import { analizar, type LugarDeEnvio } from "../../src/dcasa/salvaguardas";
import { PARAMETRO_CONFIRMADA, sinLaUbicacionDeAntes } from "../../src/motor/herramientas";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { ENVIOS, HERRAMIENTAS_DE_PRUEBA } from "../helpers/odooFalso";
import type { LlamadaGuionada } from "../helpers/modeloGuionado";

/** Lo que devuelve Odoo con un punto guardado de antes (dcasa_ubicacion, `_j_envio_confirmar_ubicacion`). */
const CONFIRMAR = {
  estado: "confirmar_ubicacion",
  ubicacion_guardada: "Villa Lucre, San Miguelito",
  instruccion: "Tenemos guardada su ubicación de antes. Todavía no des ningún precio: pregúntale primero si el envío es ahí, como la vez pasada.",
};

/** El precio con el punto guardado, ya confirmado, nombrando su zona (no el lugar de la tabla que pone el precio). */
const CON_SU_ZONA = {
  estado: "precio",
  por_ubicacion: true,
  zona_de_entrega: "Brisas del Golf, San Miguelito",
  lugar: { lugar_id: 501, nombre: "Brisas del Golf, San Miguelito", zona: "Zona: Rufina Alfaro · San Miguelito · Panamá" },
  envio_normal: 5,
  envio_normal_texto: "$5",
  envio_lleva_itbms: false,
  promocion: null,
  frase_para_el_cliente: "Envío a Brisas del Golf, San Miguelito: $5.",
  cotizacion: null,
  instruccion: "Dile al cliente la frase tal cual.",
  respaldo_envio: {
    lugares: [{ nombres: ["Super 99 Brisas", "Rufina Alfaro", "San Miguelito", "Brisas del Golf"], normal: 5, final: 5, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, cargos: [], lleva_itbms: false }],
    total: null,
  },
};

/** Un Odoo con un punto guardado de antes: sin lugar pide confirmarlo; con `confirmada: true`, el precio. */
function conUbicacionDeAntes(m: Mundo, declaraConfirmada = true) {
  m.odoo.manejadores.cotizar_envio = (a) => (a.lugar || a.lugar_id ? ENVIOS.villaLucre : a.confirmada === true ? CON_SU_ZONA : CONFIRMAR);
  if (declaraConfirmada) {
    m.odoo.defs = HERRAMIENTAS_DE_PRUEBA.map((d) =>
      d.nombre === "cotizar_envio" ? { ...d, parametros: { type: "object", properties: { lugar: { type: "string" }, lugar_id: { type: "integer" }, confirmada: { type: "boolean" } } } } : d,
    );
  }
}

const cotizar = (args: Record<string, unknown>, texto: string) => [{ llamadas: [{ nombre: "cotizar_envio", args } satisfies LlamadaGuionada] }, { texto }];
/** Lo que le devolvieron las herramientas al modelo en su último paso (sin el prompt del sistema), como texto. */
const loQueVio = (m: Mundo) => JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"));

describe("¿dice que no está en la ubicación guardada?", () => {
  it.each([
    "no estoy allá… envíenlo a mi ubicación actual, cuánto sería hasta donde estoy",
    "Me mudé y quiero saber cuánto cuesta el envío",
    "(nota de voz) no, ya no vivo ahí, nos mudamos",
    "es a otra dirección",
    "mándenmelo a donde estoy ahora",
    "ya no es ahí",
    "I moved, how much is shipping to my current location?",
  ])("sí: «%s»", (t) => expect(diceQueNoEstaAhi(t)).toBe(true));

  it.each(["¿cuánto cuesta el envío?", "sí, a la misma de la vez pasada", "estoy interesada en los pañales", "¿dónde están ubicados?", "estoy en casa", ""])(
    "no: «%s»",
    (t) => expect(diceQueNoEstaAhi(t)).toBe(false),
  );
});

describe("un punto guardado de antes se confirma antes de cotizar", () => {
  it("el modelo ve `confirmada` en cotizar_envio aunque Odoo no lo declare, y a ese Odoo no se le manda", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m, false);
    const g = m.guion(cotizar({ confirmada: true }, "Listo."));
    await m.conversar("sí, a la misma de la vez pasada");
    const esquema = g.doGenerateCalls[0].tools!.find((t) => t.name === "cotizar_envio") as unknown as { inputSchema: { properties: Record<string, { type: string }> } };
    expect(esquema.inputSchema.properties[PARAMETRO_CONFIRMADA].type).toBe("boolean");
    expect(m.odoo.de("cotizar_envio").map((l) => l.args)).toEqual([{}]);
  });

  it("sin lugar, Odoo pide confirmarla: el modelo ve la zona de antes (sin precio) y no se pasa a nadie", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m);
    m.guion(cotizar({}, "📍 ¿Se lo llevamos a Villa Lucre, San Miguelito, como la vez pasada?"));
    await m.conversar("¿y cuánto es el envío?");
    expect(loQueVio(m)).toContain("confirmar_ubicacion");
    expect(loQueVio(m)).toContain("Villa Lucre, San Miguelito");
    expect(m.canal.textos.join("\n")).toContain("como la vez pasada?");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });

  it("con su sí, `confirmada: true` le llega a Odoo y sale el precio con su zona (la guardia lo deja pasar)", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m);
    m.guion(cotizar({ confirmada: true }, CON_SU_ZONA.frase_para_el_cliente));
    await m.conversar("sí, ahí mismo");
    expect(m.odoo.de("cotizar_envio").map((l) => l.args)).toEqual([{ confirmada: true }]);
    expect(m.canal.textos.join("\n")).toContain("Envío a Brisas del Golf, San Miguelito: $5.");
  });

  it("si dice que se mudó, nunca la de antes: sin `confirmada` y con la orden de pedirle la de ahora (incidente del 2026-12-02)", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m);
    m.guion(cotizar({ confirmada: true }, "📍 ¿Me comparte su ubicación? Toque 📎 › Ubicación."));
    await m.conversar("Me mudé y quiero saber cuánto cuesta el envío");
    expect(m.odoo.de("cotizar_envio").map((l) => l.args)).toEqual([{}]);
    const visto = loQueVio(m);
    expect(visto).toContain("no_esta_ahi");
    expect(visto).not.toContain("confirmar_ubicacion");
    expect(visto).not.toContain("Villa Lucre, San Miguelito");
    expect(m.canal.textos.join("\n")).not.toContain("$");
  });

  it("«envíenlo a mi ubicación actual» por nota de voz: igual", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m);
    m.guion(cotizar({}, "📍 ¿Me comparte su ubicación? Toque 📎 › Ubicación."));
    await m.conversar("(nota de voz) no estoy allá, envíenlo a mi ubicación actual, ¿cuánto sería hasta donde estoy?");
    expect(loQueVio(m)).toContain("no_esta_ahi");
    expect(loQueVio(m)).not.toContain("Villa Lucre, San Miguelito");
  });

  it("si escribe a dónde va, eso se cotiza como siempre (aunque diga que se mudó)", async () => {
    const m = crearMundo();
    conUbicacionDeAntes(m);
    m.guion(cotizar({ lugar: "Villa Lucre" }, ENVIOS.villaLucre.frase_para_el_cliente));
    await m.conversar("me mudé a Villa Lucre, ¿cuánto es el envío?");
    expect(m.odoo.de("cotizar_envio").map((l) => l.args)).toEqual([{ lugar: "Villa Lucre" }]);
    expect(loQueVio(m)).not.toContain("no_esta_ahi");
  });

  it("solo cambia `confirmar_ubicacion`: un punto de hoy o un lugar escrito pasan tal cual", () => {
    expect(sinLaUbicacionDeAntes(CON_SU_ZONA)).toBe(CON_SU_ZONA);
    expect(sinLaUbicacionDeAntes(ENVIOS.villaLucre)).toBe(ENVIOS.villaLucre);
    expect(sinLaUbicacionDeAntes(CONFIRMAR)).toEqual(expect.objectContaining({ estado: "sin_ubicacion", motivo: "no_esta_ahi" }));
    expect(JSON.stringify(sinLaUbicacionDeAntes(CONFIRMAR))).not.toContain("Villa Lucre");
  });
});

describe("el destino con su zona, no con el lugar conocido que pone el precio (2026-12-02: «Envío a Basílica Menor Don Bosco…»)", () => {
  const lugar = (nombres: string[]): LugarDeEnvio => ({ nombres, normal: 15, final: 15, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, cargos: [], llevaItbms: false });
  const ctx = (nombres: string[]) => ({ preciosProducto: new Set<number>(), cifrasConocidas: new Set([15]), envio: { lugares: [lugar(nombres)], total: null } });
  const DEL_LUGAR_DE_LA_TABLA = ["super 99 brisas", "rufina alfaro", "san miguelito"];

  it("la guardia deja nombrar su zona porque Odoo la pone entre los nombres del lugar; sin ella, la tomaría por otro lugar", () => {
    for (const frase of ["Envío a Brisas del Golf, San Miguelito: $15.", "El envío a Brisas del Golf, San Miguelito cuesta $15."]) {
      expect(analizar(frase, ctx([...DEL_LUGAR_DE_LA_TABLA, "brisas del golf"])).graves, frase).toEqual([]);
      expect(analizar(frase, ctx(DEL_LUGAR_DE_LA_TABLA)).graves.map((g) => g.detalle), frase).toContain("costo de entrega");
    }
  });
});
