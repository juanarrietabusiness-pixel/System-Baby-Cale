import { createHash, createHmac } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { crearCtx, jsonResp } from "./ayuda/contenedor-falso";

// Traído de D'CASA (#160, 2026-12-11; en Baby Caleb el 2026-12-14): qué pasa con un ENVÍO cuando el contenedor todavía no está listo (no hay instancia, arranca en frío, o ya está pero
// WhatsApp todavía conecta). Aparte de puente-do.test.ts a propósito: estas pruebas miden ESPERAS de segundos con relojes falsos, y
// cualquier trabajo que se resuelva en un hilo real de Node (WebCrypto) cuenta vueltas del reloj falso según qué tan cargada esté la
// máquina (el problema del CI #304). Aquí el arranque no usa WebCrypto de hilo aparte: la huella del token (SHA-256) y el token del
// contenedor (HMAC-SHA256) se calculan igual, con node:crypto, pero al instante. Así el reloj falso solo avanza por las esperas.

vi.mock("@cloudflare/containers", async () => {
  const m = await import("./ayuda/contenedor-falso");
  return { Container: m.ContenedorBase };
});
// El mismo valor que `derivarTokenContenedor` real (la prueba de comun.test.ts lo compara con un HMAC calculado aparte), sin el hilo.
vi.mock("../src/comun", async (original) => {
  const real = await original<typeof import("../src/comun")>();
  return { ...real, derivarTokenContenedor: async (waToken: string) => createHmac("sha256", waToken).update("dcasa-puente-wa/contenedor/v1").digest("hex") };
});

import { PuenteWa } from "../src/puente-do";

// Valores de PRUEBA: no son ningún secreto real.
const TOKEN = "token-de-prueba-0123456789-abcdefghij";
const CLAVE = "clave-de-prueba-para-la-sesion-0123456789";
const T0 = Date.UTC(2026, 11, 11, 15, 0, 0);

type Do = PuenteWa & Record<string, any>;

async function montar(envExtra: Record<string, unknown> = {}) {
  const ctx = crearCtx();
  const env: any = {
    PUENTE_ACTIVO: "on",
    PUENTE_BASE_URL: "https://sistemabk-puente-wa-staging.juanarrietabusiness.workers.dev",
    MEDIOS_HOSTS_PERMITIDOS: "dcasapty.com",
    WA_TOKEN: TOKEN,
    WA_SESION_CLAVE: CLAVE,
    JUAN: { fetch: vi.fn(async () => new Response("{}", { status: 200 })) },
    ...envExtra,
  };
  const d = new PuenteWa(ctx as any, env) as Do;
  await Promise.all(ctx.listo);
  return { d, ctx, env };
}

/** El contenedor responde como si WhatsApp estuviera conectado. */
function contenedor(d: Do) {
  d.manejador = (u: URL, init?: RequestInit) => {
    if (u.pathname === "/estado") return jsonResp({ conexion: "conectada", vinculadoComo: "***1919:3@s.whatsapp.net", reconexiones: 0, mensajesRecibidos: 0, enviosEnCola: 0, ultimoError: null });
    if (u.pathname === "/enviar") {
      const c = JSON.parse(String(init?.body));
      const n = (c.chunks?.length ?? 0) + (c.medios?.length ?? 0);
      return jsonResp({ ok: true, ids: Array.from({ length: n }, (_, i) => `ID${i + 1}`), id_mensaje: `ID${n}`, enviados: { chunks: c.chunks?.length ?? 0, medios: c.medios?.length ?? 0 } });
    }
    return jsonResp({ error: "no existe" }, 404);
  };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
  vi.setSystemTime(T0);
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
  vi.spyOn(console, "log").mockImplementation(() => {});
  vi.spyOn(console, "error").mockImplementation(() => {});
  // La huella del token que `#arrancarSolo` calcula en cada arranque: SHA-256, igual que WebCrypto, pero sin salir del hilo.
  vi.spyOn(crypto.subtle, "digest").mockImplementation(async (_algoritmo, datos) => {
    const bytes = ArrayBuffer.isView(datos) ? new Uint8Array(datos.buffer, datos.byteOffset, datos.byteLength) : new Uint8Array(datos as ArrayBuffer);
    return Uint8Array.from(createHash("sha256").update(bytes).digest()).buffer;
  });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Deja correr las promesas pendientes (no usa temporizadores: sirve con los relojes falsos). */
const asentar = async () => {
  for (let i = 0; i < 300; i++) await Promise.resolve();
};

// Antes: 8 s esperando instancia y 503, o hasta ~28 s si el puerto tardaba (más de los 25 s que Odoo le da al Worker de Juan).
// Ahora: un solo reloj de 15 s (`ESPERA_ARRANQUE_ENVIO_S`) para todo el arranque.
describe("enviar: el contenedor está arrancando (sin instancia, en frío, conectando con WhatsApp)", () => {
  const SIN_INSTANCIA = "there is no container instance that can be provided to this durable object";
  const cuerpo = (id?: string) => JSON.stringify({ para: "60261919", chunks: ["a", "b"], ...(id ? { id_envio: id } : {}) });
  const aEnviar = (d: Do) => d.llamadas.filter((l: any) => l.url.endsWith("/enviar"));

  /** El contenedor estuvo prendido y se reinició (un despliegue, una salida 75/76): ahora está apagado. */
  async function frio(env: Record<string, unknown> = {}) {
    const m = await montar({ LIMITE_POR_DIA: "2", LIMITE_POR_MINUTO: "60", ...env });
    contenedor(m.d);
    await m.d.vigilar();
    m.ctx.container.running = false;
    return m;
  }

  /**
   * Deja correr la promesa mientras avanzan los relojes falsos (las pausas usan setTimeout). El cifrado de la sesión usa WebCrypto,
   * que trabaja fuera del hilo: por eso se cede turno de verdad entre vuelta y vuelta, no se cuentan vueltas fijas.
   */
  async function avanzarHasta<T>(p: Promise<T>, pasoMs = 250): Promise<T> {
    let terminada = false;
    const envuelta = p.finally(() => {
      terminada = true;
    });
    for (let vuelta = 0; !terminada && vuelta < 600; vuelta++) {
      await asentar();
      await new Promise((r) => setImmediate(r));
      await vi.advanceTimersByTimeAsync(pasoMs);
    }
    return envuelta;
  }

  it("sin instancia una vez: espera una pausa corta, reintenta y SALE (no devuelve el 503)", async () => {
    const { d } = await frio();
    d.fallosDeArranque = [SIN_INSTANCIA];
    const antes = Date.now();
    const r = await avanzarHasta(d.enviar(cuerpo()));
    expect(r.status, JSON.stringify(r.cuerpo)).toBe(200);
    expect(r.cuerpo).toMatchObject({ ok: true, ids: ["ID1", "ID2"] });
    expect(aEnviar(d)).toHaveLength(1);
    expect(d.fallosDeArranque).toHaveLength(0); // se usó el fallo: de verdad hubo un reintento
    expect(Date.now() - antes).toBeGreaterThanOrEqual(3000); // y con su pausa
    expect(Date.now() - antes).toBeLessThan(10_000);
  });

  it("también reintenta cuando Cloudflare limita los arranques por segundo", async () => {
    const { d } = await frio();
    d.fallosDeArranque = ["you are requesting too many containers per second"];
    expect((await avanzarHasta(d.enviar(cuerpo()))).status).toBe(200);
  });

  it("sin instancia todo el rato: contesta el 503 DENTRO del margen (antes de los 25 s de Odoo), nada salió y la cuota queda intacta", async () => {
    const { d } = await frio();
    d.fallosDeArranque = Array(40).fill(SIN_INSTANCIA);
    const antes = Date.now();
    const r = await avanzarHasta(d.enviar(cuerpo()));
    const tardo = Date.now() - antes;
    expect(r.status).toBe(503);
    expect(r.cuerpo).toMatchObject({ reintentar_en_s: 30 });
    expect(String((r.cuerpo as any).error)).toContain("no container instance");
    expect(tardo).toBeGreaterThanOrEqual(9000); // varios intentos, no uno solo
    expect(tardo).toBeLessThanOrEqual(15_000 + 1000); // y se acaba con el margen
    expect(40 - d.fallosDeArranque.length).toBeGreaterThanOrEqual(3);
    expect(aEnviar(d)).toHaveLength(0);
    // Lo reservado se devolvió: con el tope de 2 al día, el siguiente envío (de 2 burbujas) cabe.
    d.fallosDeArranque = [];
    expect((await avanzarHasta(d.enviar(cuerpo()))).status).toBe(200);
  });

  it("otra falla de arranque (el puerto no abrió) NO se espera: 503 al momento", async () => {
    const { d } = await frio();
    d.fallosDeArranque = ["el puerto 8080 no abrió", SIN_INSTANCIA];
    const r = await avanzarHasta(d.enviar(cuerpo()));
    expect(r).toMatchObject({ status: 503, cuerpo: { reintentar_en_s: 30 } });
    expect(d.fallosDeArranque).toEqual([SIN_INSTANCIA]); // no hubo segundo intento
  });

  it("un arranque en frío que tarda más que el margen: 503 a los 15 s y el arranque SIGUE en segundo plano", async () => {
    const { d } = await frio();
    let abrir!: () => void;
    d.demoraDeArranque = new Promise<void>((r) => (abrir = r));
    const arranquesAntes = d.arranques.length; // el de la primera vez, ya contado
    const antes = Date.now();
    const r = await avanzarHasta(d.enviar(cuerpo()));
    const tardo = Date.now() - antes;
    expect(r.status).toBe(503);
    expect(String((r.cuerpo as any).error)).toContain("sigue arrancando después de 15 s");
    expect(tardo).toBeGreaterThanOrEqual(15_000);
    expect(tardo).toBeLessThan(20_000); // la librería sola daba hasta ~28 s: Odoo ya se había rendido
    expect(aEnviar(d)).toHaveLength(0);
    expect(d.arranques).toHaveLength(arranquesAntes); // todavía no abrió
    // Termina de arrancar: el siguiente envío lo encuentra listo y NO arranca otro (una sola época, un solo arranque).
    abrir();
    const ok = await avanzarHasta(d.enviar(cuerpo()));
    expect(ok.status).toBe(200);
    expect(d.arranques).toHaveLength(arranquesAntes + 1);
  });

  it("si el arranque a medias después FALLA, nadie se queda con un rechazo sin atender", async () => {
    const { d } = await frio();
    let fallar!: () => void;
    d.demoraDeArranque = new Promise<void>((_, rechazar) => (fallar = () => rechazar(new Error("se cayó al empezar"))));
    const r = await avanzarHasta(d.enviar(cuerpo()));
    expect(r.status).toBe(503);
    const sinAtender: unknown[] = [];
    const oir = (e: unknown) => sinAtender.push(e);
    process.on("unhandledRejection", oir);
    try {
      fallar();
      await asentar();
      await new Promise((res) => setImmediate(res));
    } finally {
      process.off("unhandledRejection", oir);
    }
    expect(sinAtender).toEqual([]);
  });

  it("el contenedor ya está pero WhatsApp todavía conecta (409 «arrancando»): espera y manda; la cuota se gasta UNA vez", async () => {
    const { d } = await frio();
    const normal = d.manejador;
    let intentos = 0;
    d.manejador = (u: URL, init?: RequestInit) =>
      u.pathname === "/enviar" && intentos++ < 2 ? jsonResp({ error: "No hay conexión con WhatsApp.", estado: "arrancando" }, 409) : normal(u, init);
    const antes = Date.now();
    const r = await avanzarHasta(d.enviar(cuerpo()));
    expect(r.status).toBe(200);
    expect(aEnviar(d)).toHaveLength(3); // dos 409 antes de que abriera la sesión, y el envío
    expect(Date.now() - antes).toBeGreaterThanOrEqual(6000);
    // Una sola reserva: con el tope de 2 al día, otro envío de 2 burbujas ya no cabe (si se hubiera gastado 3 veces daría lo mismo,
    // pero si se hubiera devuelto de menos, este de abajo daría 200).
    expect((await avanzarHasta(d.enviar(cuerpo()))).status).toBe(429);
  });

  it("409 «arrancando» que no termina: pasado el margen contesta el 409 de siempre y la cuota queda intacta", async () => {
    const { d } = await frio();
    const normal = d.manejador;
    d.manejador = (u: URL, init?: RequestInit) =>
      u.pathname === "/enviar" ? jsonResp({ error: "No hay conexión con WhatsApp.", estado: "arrancando" }, 409) : normal(u, init);
    const antes = Date.now();
    const r = await avanzarHasta(d.enviar(cuerpo()));
    expect(r).toMatchObject({ status: 409, cuerpo: { estado: "arrancando" } });
    expect(Date.now() - antes).toBeLessThanOrEqual(15_000 + 1000);
    expect(aEnviar(d).length).toBeGreaterThanOrEqual(3);
    d.manejador = normal;
    expect((await avanzarHasta(d.enviar(cuerpo()))).status).toBe(200); // lo reservado se devolvió
  });

  it("409 con la conexión «cerrada» o «esperando-qr» NO se espera (no se arregla en 3 s): como siempre, al momento", async () => {
    for (const estado of ["cerrada", "esperando-qr", "desvinculada", "bloqueada"]) {
      const { d } = await frio();
      d.manejador = (u: URL) => (u.pathname === "/enviar" ? jsonResp({ error: "No hay conexión con WhatsApp.", estado }, 409) : jsonResp({ conexion: estado }));
      const r = await avanzarHasta(d.enviar(cuerpo()));
      expect(r.status, estado).toBe(409);
      expect(aEnviar(d), estado).toHaveLength(1);
    }
  });

  it("con el id_envio de Odoo: el mismo pedido que llega mientras se espera al contenedor espera al primero y sale UNA sola vez", async () => {
    const { d } = await frio();
    d.fallosDeArranque = [SIN_INSTANCIA];
    const [a, b] = await avanzarHasta(Promise.all([d.enviar(cuerpo("pedido-1")), d.enviar(cuerpo("pedido-1"))]));
    expect([a.status, b.status]).toEqual([200, 200]);
    expect(aEnviar(d)).toHaveLength(1);
    expect((b.cuerpo as any).repetido).toBe(true);
  });

  describe("ESPERA_ARRANQUE_ENVIO_S = 0 (apagada: como antes del 2026-12-11)", () => {
    it("sin instancia: 503 al momento, sin pausas ni segundo intento", async () => {
      const { d } = await frio({ ESPERA_ARRANQUE_ENVIO_S: "0" });
      d.fallosDeArranque = [SIN_INSTANCIA, SIN_INSTANCIA];
      const r = await d.enviar(cuerpo()); // sin avanzar relojes: si esperara, no terminaría
      expect(r).toMatchObject({ status: 503, cuerpo: { reintentar_en_s: 30 } });
      expect(d.fallosDeArranque).toHaveLength(1);
    });

    it("409 «arrancando»: lo devuelve al momento, sin repetir", async () => {
      const { d } = await frio({ ESPERA_ARRANQUE_ENVIO_S: "0" });
      d.manejador = (u: URL) => (u.pathname === "/enviar" ? jsonResp({ error: "No hay conexión con WhatsApp.", estado: "arrancando" }, 409) : jsonResp({}));
      expect((await d.enviar(cuerpo())).status).toBe(409);
      expect(aEnviar(d)).toHaveLength(1);
    });

    it("con el contenedor ya prendido todo sale igual que siempre", async () => {
      const { d, ctx } = await frio({ ESPERA_ARRANQUE_ENVIO_S: "0" });
      ctx.container.running = true;
      expect((await d.enviar(cuerpo())).status).toBe(200);
    });
  });
});

// Primer contacto (alguien que no nos ha escrito): el Durable Object le pide al contenedor que compruebe antes que ese número
// tenga WhatsApp (cabecera `x-wa-frio: 1`; traído de D'CASA, auditoría del 2026-12-03). `VERIFICAR_NUMERO_FRIO=off` lo apaga.
describe("enviar a un primer contacto: el contenedor comprueba que el número tenga WhatsApp", () => {
  async function conCabeceras(env: Record<string, unknown> = {}) {
    const m = await montar({ LIMITE_POR_DIA: "10", LIMITE_POR_MINUTO: "60", ...env });
    contenedor(m.d);
    m.ctx.container.running = true;
    const normal = m.d.manejador;
    const frios: (string | null)[] = [];
    m.d.manejador = (u: URL, init?: RequestInit) => {
      if (u.pathname === "/enviar") frios.push(new Headers(init?.headers).get("x-wa-frio"));
      return normal(u, init);
    };
    return { ...m, frios };
  }
  const cuerpo = JSON.stringify({ para: "60261919", chunks: ["hola"] });

  it("a quien nunca nos escribió: manda la cabecera", async () => {
    const { d, frios } = await conCabeceras();
    expect((await d.enviar(cuerpo)).status).toBe(200);
    expect(frios).toEqual(["1"]);
  });

  it("con VERIFICAR_NUMERO_FRIO=off no la manda", async () => {
    const { d, frios } = await conCabeceras({ VERIFICAR_NUMERO_FRIO: "off" });
    expect((await d.enviar(cuerpo)).status).toBe(200);
    expect(frios).toEqual([null]);
  });

  it("si el número no tiene WhatsApp (422): no salió nada y lo reservado se devuelve", async () => {
    const { d } = await conCabeceras({ LIMITE_POR_DIA: "1" });
    const normal = d.manejador;
    d.manejador = (u: URL, init?: RequestInit) =>
      u.pathname === "/enviar" ? jsonResp({ ok: false, error: "Ese número no tiene WhatsApp: no se le escribió.", motivo: "sin_whatsapp" }, 422) : normal(u, init);
    const r = await d.enviar(cuerpo);
    expect(r.status).toBe(422);
    d.manejador = normal;
    // Con el tope de 1 al día, el siguiente cabe: el 422 no gastó cupo.
    expect((await d.enviar(cuerpo)).status).toBe(200);
  });
});
