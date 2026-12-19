/**
 * Caleb no pelea con Yuli (2026-12-19, pedido del dueño): cuánto calla cuando una persona escribe o cuando él la pasa, y el minuto de
 * cortesía cuando alguien del equipo ya escribió hoy en esa conversación.
 */
import { describe, expect, it } from "vitest";
import { ESPERA_DE_CORTESIA_MS } from "../../src/motor/conversacion";
import { crearMundo } from "../helpers/mundo";

const HORA = 3600_000;

describe("el minuto de cortesía", () => {
  it("Yuli escribió hoy y su pausa venció: Caleb espera un minuto y, si ella contesta, no dice nada", async () => {
    const m = crearMundo({ config: { pausa_por_defecto_minutos: 15 } });
    const g = m.guion([{ texto: "Hola." }, { texto: "no debería salir" }]);
    await m.conversar("hola");
    await m.pasar(30_000);
    await m.escribir("Hola, soy Yuli, ya le ayudo.", { propio: true });
    await m.pasar(20 * 60_000);
    await m.conversar("¿me manda el total?");
    expect(g.doGenerateCalls.length).toBe(1);
    await m.escribir("El total es lo de la factura que le mando.", { propio: true });
    await m.pasar(2 * ESPERA_DE_CORTESIA_MS);
    expect(g.doGenerateCalls.length).toBe(1);
    expect(m.canal.textos.at(-1)).toBe("Hola.");
  });

  it("si nadie contesta en ese minuto, Caleb contesta", async () => {
    const m = crearMundo({ config: { pausa_por_defecto_minutos: 15 } });
    m.guion([{ texto: "Hola." }, { texto: "Con gusto le ayudo." }]);
    await m.conversar("hola");
    await m.pasar(30_000);
    await m.escribir("Hola, soy Yuli.", { propio: true });
    await m.pasar(20 * 60_000);
    await m.conversar("¿hay talla M?");
    expect(m.canal.textos.at(-1)).not.toBe("Con gusto le ayudo.");
    await m.pasar(ESPERA_DE_CORTESIA_MS);
    expect(m.canal.textos.at(-1)).toBe("Con gusto le ayudo.");
    // La espera es una sola: lo siguiente que escriba la clienta se contesta como siempre.
    m.guion([{ texto: "Sí, hay." }]);
    await m.conversar("¿y la G?");
    expect(m.canal.textos.at(-1)).toBe("Sí, hay.");
  });

  it("al otro día ya no espera", async () => {
    const m = crearMundo({ config: { pausa_por_defecto_minutos: 15 } });
    m.guion([{ texto: "Hola." }, { texto: "Buen día." }]);
    await m.conversar("hola");
    await m.pasar(30_000);
    await m.escribir("Hola, soy Yuli.", { propio: true });
    await m.pasar(20 * HORA); // 15:00 UTC (10:00 en Panamá) + 20 h = 6:00 del día siguiente en Panamá
    await m.conversar("buenos días");
    expect(m.canal.textos.at(-1)).toBe("Buen día.");
  });

  it("si se la devolvieron a Caleb, tampoco espera", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Hola." }, { texto: "Aquí estoy." }]);
    await m.conversar("hola");
    await m.pasar(30_000);
    await m.escribir("Hola, soy Yuli.", { propio: true });
    await m.pasar(60_000);
    await m.motor.fijarEstado({ estado: "bot" });
    await m.conversar("¿sigue ahí?");
    expect(m.canal.textos.at(-1)).toBe("Aquí estoy.");
  });
});

describe("cuánto calla Caleb cuando una persona escribe", () => {
  it("hasta que lo devuelvan: días después sigue callado; al devolverla contesta", async () => {
    const m = crearMundo({ config: { pausa_al_atender: { modo: "hasta_devolver", minutos: 0 } } });
    const g = m.guion([{ texto: "Hola." }, { texto: "Aquí estoy." }]);
    await m.conversar("hola");
    await m.pasar(40 * 60_000);
    await m.escribir("Hola, soy Yuli.", { propio: true });
    await m.pasar(3 * 24 * HORA);
    await m.conversar("¿hola?");
    await m.pasar(2 * ESPERA_DE_CORTESIA_MS);
    expect(g.doGenerateCalls.length).toBe(1);
    await m.motor.fijarEstado({ estado: "bot" });
    await m.conversar("¿me ayuda con la talla?");
    expect(m.canal.textos.at(-1)).toBe("Aquí estoy.");
  });

  it("con Caleb callado, lo que manda una persona desde el panel, Telegram o el MCP sale igual", async () => {
    const m = crearMundo({ config: { pausa_al_atender: { modo: "hasta_devolver", minutos: 0 } } });
    m.guion([{ texto: "Hola." }]);
    await m.conversar("hola");
    await m.motor.enviarVendedora({ texto: "Buenas, le escribe Yuli de Prueba." });
    await m.pasar(HORA);
    const r = await m.motor.enviarVendedora({ texto: "Le confirmo su pedido de Prueba." });
    expect(r.ok).toBe(true);
    expect(m.canal.textos.at(-1)).toBe("Le confirmo su pedido de Prueba.");
  });

  it("el resto del día: calla hasta la medianoche de Panamá", async () => {
    const m = crearMundo({ config: { pausa_al_atender: { modo: "resto_del_dia", minutos: 0 } } });
    const g = m.guion([{ texto: "Hola." }, { texto: "Buenas noches." }]);
    await m.conversar("hola"); // 10:00 en Panamá
    await m.pasar(30_000);
    await m.escribir("Hola, soy Yuli.", { propio: true });
    await m.pasar(13 * HORA); // 23:00 en Panamá
    await m.conversar("¿siguen ahí?");
    await m.pasar(2 * ESPERA_DE_CORTESIA_MS);
    expect(g.doGenerateCalls.length).toBe(1);
    await m.pasar(HORA + 5 * 60_000); // pasó la medianoche
    await m.conversar("¿hola?");
    expect(m.canal.textos.at(-1)).toBe("Buenas noches.");
  });

  it("«humano» sin fecha desde Odoo: es de la persona hasta que se la devuelvan, aunque la pausa propia sea corta", async () => {
    const m = crearMundo({ config: { pausa_por_defecto_minutos: 10 } });
    m.odoo.estadoActual = { ...m.odoo.estadoActual, estado: "humano", pausada_hasta: null };
    const g = m.guion([{ texto: "no debería salir" }]);
    await m.motor.fijarEstado({ estado: "humano" });
    await m.pasar(HORA);
    await m.conversar("hola");
    await m.pasar(2 * ESPERA_DE_CORTESIA_MS);
    expect(g.doGenerateCalls.length).toBe(0);
  });
});

describe("cuánto calla Caleb cuando él la pasa", () => {
  it("al pasar va aparte de al atender: pasarla «hasta que la devuelvan» aunque atender sean 10 minutos", async () => {
    const m = crearMundo({ config: { pausa_por_defecto_minutos: 10, pausa_al_pasar: { modo: "hasta_devolver", minutos: 0 } } });
    const g = m.guion([{ texto: "no debería salir" }]);
    await m.escribir("quiero hablar con una persona");
    await m.pasar(5_000);
    expect(m.odoo.llamadas.some((h) => h.nombre === "pasar_a_vendedora")).toBe(true);
    // Aunque lo último que dijo Odoo fuera «bot», la pausa propia del asistente lo calla (la que vale es la de «al pasar»).
    m.odoo.estadoActual = { ...m.odoo.estadoActual, estado: "bot", bot_activo: true, pausada_hasta: null };
    await m.pasar(3 * HORA);
    await m.conversar("¿hola?");
    await m.pasar(2 * ESPERA_DE_CORTESIA_MS);
    expect(g.doGenerateCalls.length).toBe(0);
  });

  it("al pasar con minutos: vuelve a contestar al vencer", async () => {
    const m = crearMundo({ config: { pausa_al_atender: { modo: "hasta_devolver", minutos: 0 }, pausa_al_pasar: { modo: "minutos", minutos: 30 } } });
    m.guion([{ texto: "De vuelta." }]);
    await m.escribir("quiero hablar con una persona");
    await m.pasar(5_000);
    // Como el Odoo real con «al pasar: 30 minutos»: «humano» con su fecha.
    m.odoo.estadoActual = { ...m.odoo.estadoActual, pausada_hasta: new Date(m.ahora() + 30 * 60_000).toISOString() };
    await m.pasar(31 * 60_000);
    await m.conversar("¿hola?");
    expect(m.canal.textos.at(-1)).toBe("De vuelta.");
  });
});
