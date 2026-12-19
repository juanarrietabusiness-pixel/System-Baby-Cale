/**
 * Si el asistente promete que una persona le escribe, la promesa se cumple (auditoría del 2026-12-19, conversación 493): «Una vendedora le
 * escribirá aquí con los detalles» salió sin `pasar_a_vendedora`, nadie se enteró y la clienta se quedó esperando. Ahora el Worker la pasa
 * de verdad cuando esa respuesta sale; «el equipo se lo confirma» queda anotado para el equipo. Datos de prueba.
 */
import { describe, expect, it } from "vitest";
import { prometeQueLeConfirman, prometeQueLeEscriben } from "../../src/dcasa/textos";
import { crearMundo } from "../helpers/mundo";

describe("qué es una promesa de que una persona le escribe", () => {
  it("dicha como hecho, en cualquier orden", () => {
    expect(prometeQueLeEscriben("Por este mismo chat de WhatsApp. Una vendedora le escribirá aquí con los detalles 👼🏻")).toBe(true);
    expect(prometeQueLeEscriben("En un momento le escribe una vendedora por aquí.")).toBe(true);
    expect(prometeQueLeEscriben("Alguien del equipo la va a contactar hoy.")).toBe(true);
    expect(prometeQueLeEscriben("Una asesora lo atenderá por este chat.")).toBe(true);
  });

  it("una oferta, una condición o una pregunta no lo son", () => {
    expect(prometeQueLeEscriben("¿Quiere que una vendedora le escriba?")).toBe(false);
    expect(prometeQueLeEscriben("Si prefiere, le atiende una vendedora.")).toBe(false);
    expect(prometeQueLeEscriben("La caja de toallitas viene con 960 unidades.")).toBe(false);
    expect(prometeQueLeEscriben("El equipo se lo confirma por aquí.")).toBe(false);
  });

  it("«el equipo se lo confirma» es otra promesa: se le anota al equipo", () => {
    expect(prometeQueLeConfirman("El equipo se lo confirma cuál es exactamente la promoción que vio.")).toBe(true);
    expect(prometeQueLeConfirman("Perfecto, que el equipo le confirme la promoción de wipes por aquí 👼🏻")).toBe(true);
    expect(prometeQueLeConfirman("Ese dato se lo confirma el equipo por aquí.")).toBe(true);
    expect(prometeQueLeConfirman("¿Le confirmo la talla?")).toBe(false);
  });
});

describe("de punta a punta", () => {
  it("prometió una vendedora sin pasarla: sale la respuesta, se pasa de verdad y el asistente calla", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Por este mismo chat de WhatsApp. Una vendedora le escribirá aquí con los detalles de la promoción 👼🏻" }]);
    await m.conversar("¿Por qué vía me confirman la promoción?");
    expect(m.canal.textos.join("\n")).toContain("Una vendedora le escribirá aquí");
    await m.pasar(60_000);
    const pases = m.odoo.de("pasar_a_vendedora");
    expect(pases).toHaveLength(1);
    expect(String(pases[0].args.motivo)).toContain("le escribe por aquí");
    // Calla como cuando él mismo la pasa: lo que escriba la clienta ya no lo contesta el asistente.
    const antes = m.canal.textos.length;
    await m.conversar("Ok, gracias");
    await m.pasar(60_000);
    expect(m.canal.textos.length).toBe(antes);
  });

  it("si la pasó él mismo con la herramienta, no se pasa dos veces", async () => {
    const m = crearMundo();
    m.guion([{ llamadas: [{ nombre: "pasar_a_vendedora", args: { motivo: "Quiere la promoción del anuncio." } }] }, { texto: "Listo. Una vendedora le escribirá aquí con los detalles." }]);
    await m.conversar("Quiero la promoción del anuncio");
    await m.pasar(60_000);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });

  it("una oferta no pasa nada", async () => {
    const m = crearMundo();
    m.guion([{ texto: "La caja de Water Wipes viene con 960 toallitas. ¿Quiere que una vendedora le escriba con más detalles?" }]);
    await m.conversar("¿Cuántas toallitas trae la caja?");
    await m.pasar(60_000);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });

  it("«el equipo se lo confirma» deja la pregunta anotada para el equipo, sin pasarla", async () => {
    const m = crearMundo();
    m.guion([{ texto: "El equipo se lo confirma cuál es exactamente la promoción que vio. Mientras tanto, ¿le ayudo con algo más?" }]);
    await m.conversar("En Instagram me salió esta promoción");
    await m.pasar(60_000);
    expect(m.odoo.de("registrar_pregunta_sin_respuesta")).toHaveLength(1);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });
});
