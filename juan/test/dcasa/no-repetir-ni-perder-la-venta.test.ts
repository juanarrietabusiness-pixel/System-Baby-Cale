/**
 * Conversación 487 (2026-12-30): dijo un costo de envío que no era en una oración que ya no nombraba el envío, la cotización quedó hecha y se le
 * dijo que no se pudo, y el aviso al equipo («si») se perdió. Aquí, cada una de esas tres cosas.
 */
import { describe, expect, it } from "vitest";
import { detectarPromesas, type RespaldoDeEnvio } from "../../src/dcasa/salvaguardas";
import { OdooCliente } from "../../src/odoo/cliente";
import { crearMundo } from "../helpers/mundo";

const lugar = (normal: number): RespaldoDeEnvio => ({
  lugares: [{ nombres: ["escuela inventada", "san francisco"], normal, final: null, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, llevaItbms: false, cargos: [] }] as never,
  total: null,
});

describe("el costo del envío dicho en la oración que sigue", () => {
  const FRASES = [
    "El envío va a Escuela Inventada (San Francisco). El costo es $2.50 🙌🏻 ¿Qué producto le interesa hoy?",
    "El envío es para San Francisco. Son $2.50.",
    "El envío va a San Francisco. Tiene un costo de $2.50",
    "El envío va a San Francisco. 🙌🏻 Cuesta $2.50.",
    "El envío va a San Francisco. La tarifa es de $2.50.",
    "El envío va a San Francisco. Le sale en $2.50.",
  ];
  it("sin respaldo de la herramienta, no sale", () => {
    for (const f of FRASES) expect(detectarPromesas(f, new Set(), undefined), f).toContain("costo de entrega");
  });
  it("con otro precio en la herramienta, tampoco; con el suyo, sí", () => {
    for (const f of FRASES) {
      expect(detectarPromesas(f, new Set(), lugar(4)), f).toContain("costo de entrega");
      expect(detectarPromesas(f, new Set(), lugar(2.5)), f).toEqual([]);
    }
  });
  it("el precio de un producto o el total después de hablar del envío no se toca", () => {
    for (const f of [
      "Hacemos envíos a todo Panamá. El precio es $50.",
      "Le enviamos la caja a su casa. El costo es $50.",
      "Hacemos envíos a su casa. El costo de la caja es $50.",
      "Su pedido lleva el envío a San Francisco. Son $44.",
      "El envío va a San Francisco. El total es $44.",
      "El envío va a San Francisco. Son $50 los pañales.",
    ]) expect(detectarPromesas(f, new Set(), undefined), f).not.toContain("costo de entrega");
  });
});

describe("cotizar se pide otra vez si Odoo no contestó", () => {
  const cliente = (respuestas: (Response | Error)[]) => {
    const rutas: string[] = [];
    const fetcher = { fetch: async (u: RequestInfo | URL) => { rutas.push(String(u)); const r = respuestas.shift()!; if (r instanceof Error) throw r; return r; } };
    return { rutas, odoo: new OdooCliente(fetcher as never, "x", { dormir: async () => {} }) };
  };
  const bien = () => new Response(JSON.stringify({ ok: true, resultado: { creada: true } }), { status: 200 });
  it("una vez más, y con la segunda basta", async () => {
    const c = cliente([new Error("plazo vencido"), bien()]);
    expect(await c.odoo.herramienta("cotizar", {}, 1)).toMatchObject({ ok: true });
    expect(c.rutas).toHaveLength(2);
  });
  it("las que podrían duplicar algo no se repiten", async () => {
    const c = cliente([new Error("plazo vencido"), bien()]);
    expect(await c.odoo.herramienta("crear_oportunidad", {}, 1)).toMatchObject({ ok: false, transitorio: true });
    expect(c.rutas).toHaveLength(1);
  });
  it("un «no» de Odoo no se repite", async () => {
    const c = cliente([new Response(JSON.stringify({ ok: false, error: "falta la talla" }), { status: 422 }), bien()]);
    expect(await c.odoo.herramienta("cotizar", {}, 1)).toMatchObject({ ok: false, rechazo: "falta la talla" });
    expect(c.rutas).toHaveLength(1);
  });
});

describe("el equipo se entera", () => {
  const avisos = (m: ReturnType<typeof crearMundo>) => m.odoo.llamadas.filter((l) => l.nombre === "registrar_pregunta_sin_respuesta");
  it("un «si» llega con la pregunta que contestaba", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Tenemos la promoción de toallitas. ¿Se la preparo?" }, { texto: "Ahorita no pude consultarlo. El equipo se lo confirma por aquí." }]);
    await m.conversar("quiero toallitas");
    await m.conversar("si");
    await m.pasar(2_000);
    expect(avisos(m)).toHaveLength(1);
    const pregunta = String(avisos(m)[0].args.pregunta);
    expect(pregunta).toContain("«si»");
    expect(pregunta).toContain("¿Se la preparo?");
  });
  it("lo que sí dice algo va tal cual", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Eso el equipo se lo confirma por aquí." }]);
    await m.conversar("¿el fular viene en color verde?");
    await m.pasar(2_000);
    expect(avisos(m)[0].args.pregunta).toBe("¿el fular viene en color verde?");
  });
  it("«una vendedora los revisa por aquí» también es una promesa: queda anotada", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Una vendedora los revisa por aquí." }]);
    await m.conversar("le mandé los datos para la promoción");
    await m.pasar(2_000);
    expect(avisos(m)).toHaveLength(1);
  });
});
