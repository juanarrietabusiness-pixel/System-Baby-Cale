/**
 * Lo que salió del análisis de 1.309 conversaciones del bot anterior (2026-12-02), del lado del Worker:
 *
 *   · J. Un total viejo nunca sale: si el cliente cambió el pedido después de la última cotización, `enlace_de_pago` no va hasta volver a
 *     cotizar en ese turno (`VOLVER_A_COTIZAR`).
 *   · H. Con una palabra de la gente («Pampers» = pañal, «pañitos» = toallitas) o con productos parecidos, Odoo lo dice
 *     (`sinonimos`, `estado: parecidos`) y la guardia no deja decir «no lo manejamos».
 */
import { describe, expect, it } from "vitest";
import { cambiaElPedido } from "../../src/dcasa/intencion";
import { analizar } from "../../src/dcasa/salvaguardas";
import type { DefHerramienta } from "../../src/odoo/cliente";
import { crearMundo, type Mundo } from "../helpers/mundo";

const ENLACE = "https://link.yappy.com.pa/stc/PruebaInventada123";
const DEF_ENLACE_DE_PAGO: DefHerramienta = {
  nombre: "enlace_de_pago",
  descripcion: "El enlace de pago de Yappy y el total de la cotización de esta conversación.",
  parametros: { type: "object", properties: { cotizacion: { type: "string", description: "Número de la cotización" } } },
};

function conEnlace(m: Mundo) {
  m.odoo.defs = [...m.odoo.defs, DEF_ENLACE_DE_PAGO];
  m.odoo.manejadores.enlace_de_pago = () => ({ estado: "listo", enlace: ENLACE, cotizacion: "S00008", total: 534.43, total_texto: "$534.43" });
}

const resultados = (m: Mundo) => JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"));

describe("J · el enlace de pago nunca lleva un total viejo", () => {
  it.each(["mejor 2 cajas", "agrégueme otra caja", "quíteme las toallitas", "en vez de la M, la G", "ya no quiero las toallitas", "al final mejor la talla G"])(
    "cambia el pedido: «%s»",
    (t) => expect(cambiaElPedido(t)).toBe(true),
  );
  it.each(["sí, así está bien", "¿cómo le pago?", "listo", "sí, súmelo a la cotización", "perfecto, gracias"])("no cambia: «%s»", (t) => expect(cambiaElPedido(t)).toBe(false));

  it("si cambió algo después de cotizar, primero vuelve a cotizar en ese turno y después sí va el enlace", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo, ahí va su cotización." }]);
    await m.conversar("cotíceme la cama");
    m.guion([
      { llamadas: [{ nombre: "enlace_de_pago", args: {} }] },
      { llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 2 }] } }] },
      { llamadas: [{ nombre: "enlace_de_pago", args: {} }] },
      { texto: `El total es $534.43. Pague aquí: ${ENLACE}` },
    ]);
    await m.conversar("mejor 2, ¿cómo le pago?");
    const llamadas = m.odoo.llamadas.map((l) => l.nombre).filter((n) => n === "cotizar" || n === "enlace_de_pago");
    expect(llamadas).toEqual(["cotizar", "cotizar", "enlace_de_pago"]);
    expect(JSON.stringify(m.modelo.doGenerateCalls[1].prompt)).toContain("volver_a_cotizar");
    expect(m.canal.textos.join("\n")).toContain(ENLACE);
  });

  it("si no cambió nada, el enlace va directo", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo." }]);
    await m.conversar("cotíceme la cama");
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: `Pague aquí: ${ENLACE}` }]);
    await m.conversar("perfecto, ¿cómo le pago?");
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(1);
    expect(resultados(m)).not.toContain("volver_a_cotizar");
  });
});

describe("H · «Pampers», «pañitos»: lo que dice la gente no es «no lo manejamos»", () => {
  it("con productos encontrados por un sinónimo, la guardia no deja negarlo (y en el chat, se reescribe)", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_productos = () => ({
      encontrados: 1,
      mostrados: 1,
      productos: [{ codigo: "DC-NAT01", nombre: "Pañales Nateen de cierre", precio: 18.5, mas_itbms: false, disponibilidad: "disponible" }],
      sinonimos: [{ dijo: "pampers", es: "pañal" }],
      nota_sinonimos: "«pampers» es como la gente le dice al pañal: no digas que no lo manejas.",
    });
    m.guion([
      { llamadas: [{ nombre: "buscar_productos", args: { consulta: "pampers" } }] },
      { texto: "No manejamos Pampers." },
      { texto: "Tenemos los Pañales Nateen de cierre a $18.50. ¿Qué talla busca?" },
    ]);
    await m.conversar("¿tienen pampers?");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).not.toContain("No manejamos");
    expect(dicho).toContain("Pañales Nateen de cierre");
  });

  it("sin ese respaldo, «no lo manejamos» puede ser cierto (la herramienta dijo no_lo_manejamos)", () => {
    const base = { preciosProducto: new Set<number>(), cifrasConocidas: new Set<number>() };
    expect(analizar("No manejamos bicicletas.", base).graves).toEqual([]);
    expect(analizar("No manejamos Pampers.", { ...base, hayParecidos: true }).graves.map((g) => g.tipo)).toContain("niega_producto");
  });
});
