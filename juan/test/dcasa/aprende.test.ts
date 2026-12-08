/**
 * Pedido del jefe (2026-12-04), 2.5 y punto 4: si al asistente le falta un dato, NO pasa la conversación: dice que lo confirma
 * con el equipo, lo anota (registrar_pregunta_sin_respuesta) y sigue vendiendo. El equipo se lo enseña desde Odoo (Brian:
 * ensenar_a_caleb) y la próxima vez lo contesta con lo enseñado: el conocimiento se lee en Odoo al momento, y la caché de
 * 60 s de las herramientas de lectura es solo de esa conversación.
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
const buscar = { llamadas: [{ nombre: "buscar_conocimiento", args: { consulta: "envíos al interior" } }] };
const ENSENADO = { titulo: "Envíos al interior", texto: "Sí, enviamos al interior del país por encomienda; el costo se lo da el equipo al cotizar.", score: 0.9 };

/** Un Odoo falso cuya base de conocimiento se puede enseñar en medio de la prueba (como ensenar_a_caleb). */
function mundoQueAprende() {
  const m = crearMundo();
  const aprendido: (typeof ENSENADO)[] = [];
  m.odoo.manejadores.buscar_conocimiento = (a) => {
    const q = String(a.consulta ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    const base = CONOCIMIENTO.filter((c) => c.palabras.some((p) => q.includes(p))).map(({ titulo, texto, score }) => ({ titulo, texto, score }));
    const nuevas = aprendido.filter((c) => q.includes("interior"));
    return { resultados: [...base, ...nuevas] };
  };
  return { m, ensenar: (e: typeof ENSENADO) => aprendido.push(e) };
}

describe("2.5 · si le falta un dato, lo confirma con el equipo, lo anota y sigue (no pasa la conversación)", () => {
  it("el prompt lo manda y nombra los temas que contesta la dueña", () => {
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("Lo que te falta: si te falta un dato, NO pasas la conversación.");
    for (const tema of ["cuándo llega un agotado", "detalles del interior", "detalles de las toallitas", "el video del fular", "donaciones", "proveedores y ferias", "promociones que no están cargadas"]) {
      expect(p).toContain(tema);
    }
    // Solo se pasa por un comprobante, si la pide, por una queja o por un problema con una entrega (o si una herramienta lo dice).
    expect(p).toMatch(/Pasa a una vendedora \(pasar_a_vendedora\) solo cuando: lo pide; manda un comprobante o un archivo que parece pago; se queja o está molesto; hay un problema con una entrega/);
    expect(p).not.toContain("quiere seguir con la entrega (la fecha), flete, financiamiento, apartado o descuento");
    expect(p).not.toContain("es motivo para pasarla (registrar_pregunta_sin_respuesta)");
  });

  it("la búsqueda floja le dice que no pase la conversación", async () => {
    const m = crearMundo();
    const g = m.guion([buscar, { texto: "Eso lo confirmo con el equipo 🙏🏻 ¿Le ayudo con algo más mientras tanto?" }]);
    await m.conversar(PREGUNTA);
    const visto = g.prompts()[1];
    expect(visto).toContain("NO la inventes");
    expect(visto).toContain("lo confirmas con el equipo");
    expect(visto).toContain("No pases la conversación por esto");
    // Sin la palabra que enciende «una herramienta pidió pasar» en el Worker.
    expect(visto).not.toMatch(/"instruccion":"[^"]*pasar_a_vendedora/);
  });

  it("lo dice, lo anota, no pasa la conversación y la frase sale tal cual (no es fuga ni promesa)", async () => {
    const m = crearMundo();
    m.guion([
      buscar,
      { llamadas: [{ nombre: "registrar_pregunta_sin_respuesta", args: { pregunta: PREGUNTA, resumen: "Pregunta por envíos fuera de la ciudad" } }] },
      { texto: "Eso lo confirmo con el equipo 🙏🏻 ¿Le ayudo con algo más mientras tanto?" },
    ]);
    await m.conversar(PREGUNTA);
    expect(m.odoo.preguntasSinRespuesta).toEqual([{ pregunta: PREGUNTA, resumen: "Pregunta por envíos fuera de la ciudad" }]);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
    expect(m.odoo.estadoActual.estado).not.toBe("humano");
    expect(m.canal.textos.at(-1)).toBe("Eso lo confirmo con el equipo 🙏🏻 ¿Le ayudo con algo más mientras tanto?");
    expect(m.canal.textos).not.toContain(TEXTO_SIN_DATO);
  });

  it("las frases de «lo confirmo con el equipo» no se toman por copia del prompt ni por promesa", () => {
    const ctx = { textoDelPrompt: promptParaFugas(CONFIG_POR_DEFECTO), cifrasConocidas: new Set<number>(), preciosProducto: new Set<number>() };
    for (const frase of [
      "Eso lo confirmo con el equipo 🙏🏻 ¿Le ayudo con algo más mientras tanto?",
      "El día de la entrega lo confirmo con el equipo. Mientras tanto, ¿le preparo la cotización?",
      "Eso lo confirmo con el equipo y le aviso por aquí.",
    ]) {
      expect(detectarFuga(frase, ctx), frase).toBeNull();
      expect(analizar(frase, ctx).graves, frase).toEqual([]);
    }
  });
});

describe("punto 4 · lo que se enseña se usa la próxima vez", () => {
  it("pregunta desconocida → anotada → el equipo la enseña → la próxima vez contesta con lo enseñado", async () => {
    const { m, ensenar } = mundoQueAprende();
    // 1. No lo sabe: lo anota y sigue.
    m.guion([
      buscar,
      { llamadas: [{ nombre: "registrar_pregunta_sin_respuesta", args: { pregunta: PREGUNTA } }] },
      { texto: "Eso lo confirmo con el equipo 🙏🏻" },
    ]);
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
    m.guion([buscar, { texto: "Eso lo confirmo con el equipo 🙏🏻" }]);
    await m.conversar(PREGUNTA);
    ensenar(ENSENADO);
    const otra = crearMundo({ odoo: m.odoo, idExterno: "50760000001" });
    const g = otra.guion([buscar, { texto: "Sí, enviamos al interior del país por encomienda." }]);
    await otra.conversar(PREGUNTA);
    expect(g.prompts()[1]).toContain(ENSENADO.texto);
  });
});
