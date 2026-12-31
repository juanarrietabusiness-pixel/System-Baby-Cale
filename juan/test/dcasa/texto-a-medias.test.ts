// Chat 769 (2026-12-31): a quien ya había dicho que sí le llegó «Paso a saludarle por su pedido de la promo de toallitas Nateen», cortado.
// Nadie miraba si la IA había terminado de escribir.
import { describe, expect, it } from "vitest";
import { hastaLoEntero, terminaEntero } from "../../src/dcasa/texto";
import { crearMundo } from "../helpers/mundo";
import type { PasoDelGuion } from "../helpers/modeloGuionado";

const A_MEDIAS = "Buenas tardes 👼🏻 Paso a saludarle por su pedido de la promo de toallitas Nateen";
const ENTERO = "Buenas tardes 👼🏻 Paso a saludarle por su pedido de la promo de toallitas Nateen. ¿Pudo entrar al enlace?";

async function seguir(guion: PasoDelGuion[]) {
  const m = crearMundo();
  m.guion([{ texto: "Con gusto. ¿A dónde le hacemos el envío?" }]);
  await m.conversar("hola, quiero la promo de toallitas");
  const ultimo = m.ahora();
  const antes = m.canal.textos.length;
  await m.pasar(5 * 3600_000);
  const g = m.guion(guion);
  const r = await m.motor.seguimiento({ conversacion_id: 12, numero: 1, contexto: { interes: "toallitas", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });
  return { r, dicho: m.canal.textos.slice(antes), veces: g.doGenerateCalls.length };
}

describe("un seguimiento a medias no sale", () => {
  it("se pide otra vez y sale el entero", async () => {
    const { r, dicho, veces } = await seguir([{ texto: A_MEDIAS }, { texto: ENTERO }]);
    expect(r).toMatchObject({ resultado: "enviado" });
    expect(dicho.join("\n")).toContain("¿Pudo entrar al enlace?");
    expect(veces).toBe(2);
  });

  it("si la segunda vez también queda a medias, no se manda nada", async () => {
    const { r, dicho, veces } = await seguir([{ texto: A_MEDIAS }]);
    expect(r).toMatchObject({ resultado: "descartado", motivo: "el mensaje quedó a medias" });
    expect(dicho).toEqual([]);
    expect(veces).toBe(2);
  });

  it("«no escribir» no cuenta como mensaje a medias: no se pregunta dos veces", async () => {
    const { r, dicho, veces } = await seguir([{ texto: "NO_ESCRIBIR" }]);
    expect(r).toMatchObject({ resultado: "descartado" });
    expect(dicho).toEqual([]);
    expect(veces).toBe(1);
  });
});

describe("una respuesta que el proveedor cortó por su tope", () => {
  it("llega hasta la última frase entera", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto le ayudo. ¿A dónde le hacemos el envío? Si es en el inte", cortado: true }]);
    await m.conversar("hola, quiero la promo de toallitas");
    expect(m.canal.textos.join("\n")).toContain("¿A dónde le hacemos el envío?");
    expect(m.canal.textos.join("\n")).not.toContain("inte");
  });

  it("si no quedó ninguna entera, se le pide que conteste ya", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto le ayudo con su", cortado: true }, { texto: "¿A dónde le hacemos el envío?" }]);
    await m.conversar("hola, quiero la promo de toallitas");
    expect(m.canal.textos.join("\n")).not.toContain("con su");
    expect(m.canal.textos.join("\n")).toContain("¿A dónde le hacemos el envío?");
  });
});

describe("las piezas", () => {
  it("qué termina entero", () => {
    for (const t of [ENTERO, "Quedo a su orden 🙌🏻", "Quedo a su orden.", "Es *talla L*", "Aquí: https://babycaleb.com/shop", "¡Feliz año!"]) expect(terminaEntero(t), t).toBe(true);
    for (const t of [A_MEDIAS, "Le queda la talla", "Trae 1,040", "Con gusto,", ""]) expect(terminaEntero(t), t).toBe(false);
  });

  it("el punto de una cifra o de un enlace no cierra una frase", () => {
    expect(hastaLoEntero("Son $42.50 con el env")).toBe("");
    expect(hastaLoEntero("Listo. Pague en https://babycaleb.com/mi-com")).toBe("Listo.");
    expect(hastaLoEntero("• Talla L\n• Talla X")).toBe("• Talla L");
  });
});
