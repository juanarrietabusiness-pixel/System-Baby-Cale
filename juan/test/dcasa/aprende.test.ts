/**
 * Pedido del jefe (2026-12-04), 2.5 y punto 4: si al asistente le falta un dato, NO pasa la conversación: dice que el equipo se
 * lo confirma, lo anota (registrar_pregunta_sin_respuesta) y sigue vendiendo. Pasa a una persona solo en los casos de la entrada
 * «Cuándo se pasa a una persona» del conocimiento. El equipo se lo enseña desde Odoo (Brian: ensenar_a_caleb) y la próxima vez lo
 * contesta con lo enseñado: el conocimiento se lee en Odoo al momento, y la caché de 60 s de las herramientas de lectura es solo
 * de esa conversación.
 *
 * Datos inventados (nada de clientas reales). La entrada «enseñada» la escribe la prueba, como lo haría Gerencia.
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO } from "../../src/config";
import { promptEstable, promptParaFugas } from "../../src/dcasa/prompt";
import { analizar, detectarFuga, TEXTO_SIN_DATO } from "../../src/dcasa/salvaguardas";
import { crearMundo } from "../helpers/mundo";
import { CONOCIMIENTO } from "../helpers/odooFalso";

const PREGUNTA = "¿hacen envíos al interior?";
const LO_DICE = "Eso se lo confirma el equipo por aquí 🙏🏻 ¿Le ayudo con algo más mientras tanto?";
const buscar = { llamadas: [{ nombre: "buscar_conocimiento", args: { consulta: "envíos al interior" } }] };
const ENSENADO = { titulo: "Envíos al interior", texto: "Sí, enviamos al interior del país por encomienda; el costo se lo da el equipo al cotizar.", score: 0.9 };

/** Un Odoo falso cuya base de conocimiento se puede enseñar en medio de la prueba (como ensenar_a_caleb). */
function mundoQueAprende() {
  const m = crearMundo();
  const aprendido: (typeof ENSENADO)[] = [];
  m.odoo.manejadores.buscar_conocimiento = (a) => {
    const q = String(a.consulta ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    const base = CONOCIMIENTO.filter((c) => c.palabras.some((p) => q.includes(p))).map(({ titulo, texto, score }) => ({ titulo, texto, score }));
    const nuevas = aprendido.filter(() => q.includes("interior"));
    return { resultados: [...base, ...nuevas] };
  };
  return { m, ensenar: (e: typeof ENSENADO) => aprendido.push(e) };
}

describe("2.5 · si le falta un dato, el equipo se lo confirma, lo anota y sigue (no pasa la conversación)", () => {
  it("el prompt lo manda y nombra los temas que contesta la dueña", () => {
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("Lo que te falta: si te falta un dato, NO pasas la conversación.");
    for (const tema of ["cuándo llega un agotado", "detalles del interior", "detalles de las toallitas", "el video del fular", "donaciones", "proveedores y ferias", "promociones que no están cargadas"]) {
      expect(p).toContain(tema);
    }
    // Se pasa solo como dice la entrada «Cuándo se pasa a una persona»: la pide, un comprobante, una queja o un problema con una
    // entrega o con lo que recibió (o si una herramienta lo dice).
    expect(p).toMatch(/Pasa a una vendedora \(pasar_a_vendedora\) solo cuando: lo pide; manda un comprobante o un archivo que parece pago; se queja o está molesto; hay un problema con una entrega/);
    expect(p).toContain("reacción en la piel, un cambio, una devolución, un reembolso o una cancelación");
    expect(p).not.toContain("quiere seguir con la entrega (la fecha), flete, financiamiento, apartado o descuento");
    expect(p).not.toContain("es motivo para pasarla (registrar_pregunta_sin_respuesta)");
    expect(p).not.toContain("¿Desea que le pase su consulta para que le escriba?");
  });

  it("la búsqueda floja le dice que no pase la conversación", async () => {
    const m = crearMundo();
    const g = m.guion([buscar, { texto: LO_DICE }]);
    await m.conversar(PREGUNTA);
    const visto = g.prompts()[1];
    expect(visto).toContain("NO la inventes");
    expect(visto).toContain("el equipo se lo confirma por aquí");
    expect(visto).toContain("No pases la conversación por esto");
    // Sin la palabra que enciende «una herramienta pidió pasar» en el Worker.
    expect(visto).not.toMatch(/"instruccion":"[^"]*pasar_a_vendedora/);
  });

  it("lo dice, lo anota, no pasa la conversación y la frase sale tal cual (no es fuga ni promesa)", async () => {
    const m = crearMundo();
    m.guion([
      buscar,
      { llamadas: [{ nombre: "registrar_pregunta_sin_respuesta", args: { pregunta: PREGUNTA, resumen: "Pregunta por envíos fuera de la ciudad" } }] },
      { texto: LO_DICE },
    ]);
    await m.conversar(PREGUNTA);
    await m.pasar(5_000);
    expect(m.odoo.preguntasSinRespuesta).toEqual([{ pregunta: PREGUNTA, resumen: "Pregunta por envíos fuera de la ciudad" }]);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
    expect(m.odoo.estadoActual.estado).not.toBe("humano");
    expect(m.canal.textos.at(-1)).toBe(LO_DICE);
    expect(m.canal.textos).not.toContain(TEXTO_SIN_DATO);
  });

  it("las frases de «el equipo se lo confirma» no se toman por copia del prompt ni por promesa", () => {
    const ctx = { textoDelPrompt: promptParaFugas(CONFIG_POR_DEFECTO), cifrasConocidas: new Set<number>(), preciosProducto: new Set<number>() };
    for (const frase of [
      LO_DICE,
      TEXTO_SIN_DATO,
      "El día de la entrega se lo confirma el equipo por aquí. Mientras tanto, ¿le ayudo con algo más?",
      "Eso se lo confirma el equipo y le contesta por aquí.",
    ]) {
      expect(detectarFuga(frase, ctx), frase).toBeNull();
      expect(analizar(frase, ctx).graves, frase).toEqual([]);
    }
  });
});

describe("2.5 · cuando la respuesta no pasa la revisión y sale «el equipo se lo confirma», la pregunta queda anotada", () => {
  it("se anota sola (el equipo tiene que saberlo para contestarle) y no se ofrece pasar la conversación", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Le sale en $350." }]);
    await m.conversar("¿cuánto cuesta el fular zzazul?");
    await m.pasar(5_000);
    expect(m.canal.textos.at(-1)).toBe(TEXTO_SIN_DATO);
    expect(m.odoo.preguntasSinRespuesta).toHaveLength(1);
    expect(String(m.odoo.preguntasSinRespuesta[0].pregunta)).toContain("¿cuánto cuesta el fular zzazul?");
    expect(String(m.odoo.preguntasSinRespuesta[0].resumen)).toMatch(/automáticamente.*el equipo se lo confirma/);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
    expect(m.odoo.estadoActual.estado).not.toBe("humano");
  });

  it("si el modelo ya la anotó, no se repite", async () => {
    const m = crearMundo();
    m.guion([{ llamadas: [{ nombre: "registrar_pregunta_sin_respuesta", args: { pregunta: PREGUNTA } }] }, { texto: "Le sale en $350." }]);
    await m.conversar(PREGUNTA);
    await m.pasar(5_000);
    expect(m.canal.textos.at(-1)).toBe(TEXTO_SIN_DATO);
    expect(m.odoo.preguntasSinRespuesta).toEqual([{ pregunta: PREGUNTA }]);
  });

  it("con una búsqueda floja y además TEXTO_SIN_DATO, una sola vez", async () => {
    const m = crearMundo();
    m.guion([buscar, { texto: "Le sale en $350." }]);
    await m.conversar(PREGUNTA);
    await m.pasar(5_000);
    expect(m.canal.textos.at(-1)).toBe(TEXTO_SIN_DATO);
    expect(m.odoo.preguntasSinRespuesta).toHaveLength(1);
    expect(String(m.odoo.preguntasSinRespuesta[0].resumen)).toMatch(/la base de conocimiento no tenía respuesta/);
  });
});

describe("punto 4 · lo que se enseña se usa la próxima vez", () => {
  it("pregunta desconocida → anotada → el equipo la enseña → la próxima vez contesta con lo enseñado", async () => {
    const { m, ensenar } = mundoQueAprende();
    // 1. No lo sabe: lo anota y sigue.
    m.guion([buscar, { llamadas: [{ nombre: "registrar_pregunta_sin_respuesta", args: { pregunta: PREGUNTA } }] }, { texto: LO_DICE }]);
    await m.conversar(PREGUNTA);
    expect(m.odoo.preguntasSinRespuesta).toHaveLength(1);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);

    // 2. Gerencia se lo enseña (en Odoo: ensenar_a_caleb). Pasa más de un minuto: la caché de la conversación ya venció.
    ensenar(ENSENADO);
    await m.pasar(61_000);

    // 3. La próxima vez, la misma búsqueda trae lo enseñado y contesta con eso; no vuelve a anotarla.
    const g = m.guion([buscar, { texto: "Sí, enviamos al interior del país por encomienda; el costo se lo da el equipo al cotizar." }]);
    await m.conversar("¿y entonces sí envían al interior?");
    expect(g.prompts()[1]).toContain(ENSENADO.texto);
    expect(g.prompts()[1]).not.toContain('"sin_respuesta":true');
    expect(m.canal.textos.at(-1)).toContain("enviamos al interior del país por encomienda");
    expect(m.odoo.preguntasSinRespuesta).toHaveLength(1);
  });

  it("en otra conversación lo enseñado vale al momento (la caché es de cada conversación)", async () => {
    const { m, ensenar } = mundoQueAprende();
    m.guion([buscar, { texto: LO_DICE }]);
    await m.conversar(PREGUNTA);
    ensenar(ENSENADO);
    const otra = crearMundo({ odoo: m.odoo, idExterno: "50760000001" });
    const g = otra.guion([buscar, { texto: "Sí, enviamos al interior del país por encomienda." }]);
    await otra.conversar(PREGUNTA);
    expect(g.prompts()[1]).toContain(ENSENADO.texto);
  });
});
