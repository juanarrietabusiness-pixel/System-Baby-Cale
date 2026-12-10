/**
 * Las rutas de «Conexiones» del panel de Odoo: el QR para vincular WhatsApp, reiniciar y desvincular el puente.
 * Lo que más importa: el QR NUNCA se escribe en un registro (ni al éxito ni en un error), nunca se cachea, y los errores
 * no repiten lo que contestó el puente.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Env } from "../src/env";
import { faltantesDelPuente, manejarConexiones } from "../src/odoo-panel-conexiones";
import { tokenParaCabecera } from "../src/seguridad";

const WA_TOKEN = "token-del-puente-de-prueba-0123456789ñ";
const QR = `data:image/png;base64,${"iVBORw0KGgo".repeat(40)}`;

interface Llamada {
  url: string;
  metodo: string;
  cabeceras: Record<string, string>;
  cuerpo?: string;
}

function puenteFalso(contesta: (ruta: string, metodo: string) => Response | Promise<Response> | "colgado") {
  const llamadas: Llamada[] = [];
  const fetcher = {
    fetch: async (url: string, init?: RequestInit) => {
      const u = new URL(url);
      llamadas.push({ url, metodo: init?.method ?? "GET", cabeceras: Object.fromEntries(new Headers(init?.headers).entries()), cuerpo: init?.body as string | undefined });
      const r = contesta(u.pathname, init?.method ?? "GET");
      if (r === "colgado") return new Promise<Response>(() => {});
      return r;
    },
  } as unknown as Fetcher;
  return { fetcher, llamadas };
}

const jsonRes = (cuerpo: unknown, status = 200) => new Response(JSON.stringify(cuerpo), { status, headers: { "content-type": "application/json" } });
const envCon = (fetcher?: Fetcher, extra: Partial<Env> = {}) => ({ PUENTE: fetcher, WA_TOKEN, ...extra }) as unknown as Env;
const pedir = (ruta: string, metodo: string, env: Env) => manejarConexiones(ruta, new Request(`https://juan.example${ruta}`, { method: metodo, ...(metodo === "POST" ? { body: "{}" } : {}) }), env);

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

/** Todo lo que el Worker pudo imprimir mientras corría la prueba. */
function espiarRegistros() {
  const canales = ["log", "info", "warn", "error", "debug"] as const;
  const espias = canales.map((c) => vi.spyOn(console, c).mockImplementation(() => {}));
  return () => espias.flatMap((e) => e.mock.calls.flat().map((x) => (typeof x === "string" ? x : JSON.stringify(x)))).join("\n");
}

describe("GET /odoo/qr", () => {
  it("devuelve el QR como imagen PNG, sin caché, y le habla al puente con el token codificado", async () => {
    const p = puenteFalso(() => jsonRes({ qr: QR, edadMs: 12_400, generados: 3, estado: "esperando-qr", ultimoError: null }));
    const res = await pedir("/odoo/qr", "GET", envCon(p.fetcher));
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toEqual({ ok: true, estado: "necesita_qr", qr: QR, edad_s: 12 });
    expect(p.llamadas).toHaveLength(1);
    expect(p.llamadas[0].url).toBe("https://puente/api/qr");
    expect(p.llamadas[0].metodo).toBe("GET");
    expect(p.llamadas[0].cabeceras["x-wa-token-b64"]).toBe(tokenParaCabecera(WA_TOKEN));
  });

  it("traduce el estado del puente a palabras del panel", async () => {
    const casos: [string, string][] = [
      ["esperando-qr", "necesita_qr"],
      ["conectada", "conectado"],
      ["desvinculada", "desvinculada"],
      ["cerrada", "desconectado"],
      ["arrancando", "arrancando"],
      ["apagado", "apagado"],
      ["algo-nuevo", "algo-nuevo"],
    ];
    for (const [crudo, esperado] of casos) {
      const p = puenteFalso(() => jsonRes({ qr: null, estado: crudo }));
      const j = await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>();
      expect([crudo, j.estado]).toEqual([crudo, esperado]);
      expect(j.qr).toBeNull();
    }
  });

  it("con la sesión conectada no hay QR", async () => {
    const p = puenteFalso(() => jsonRes({ qr: null, edadMs: null, estado: "conectada" }));
    expect(await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json()).toEqual({ ok: true, estado: "conectado", qr: null, edad_s: null });
  });

  it("solo acepta una imagen PNG: todo lo demás se descarta", async () => {
    const malos: unknown[] = ["<script>alert(1)</script>", "javascript:alert(1)", "data:text/html;base64,AAAA", "data:image/svg+xml;base64,AAAA", `data:image/png;base64,${"A".repeat(250_000)}`, 5, ["x"], { a: 1 }, true];
    for (const malo of malos) {
      const p = puenteFalso(() => jsonRes({ qr: malo, estado: "esperando-qr" }));
      const j = await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>();
      expect(j.qr).toBeNull();
    }
  });

  it("el QR no se escribe en ningún registro, ni con éxito ni cuando algo sale mal", async () => {
    const leer = espiarRegistros();
    const trozo = QR.slice(30, 90);
    const casos = [
      puenteFalso(() => jsonRes({ qr: QR, estado: "esperando-qr" })),
      puenteFalso(() => jsonRes({ error: QR, qr: QR }, 500)),
      puenteFalso(() => jsonRes({ qr: QR, ultimoError: QR, estado: "esperando-qr" })),
      puenteFalso(() => {
        throw new Error(`falló con ${QR}`);
      }),
      puenteFalso(() => new Response(QR, { status: 200 })),
    ];
    for (const p of casos) await pedir("/odoo/qr", "GET", envCon(p.fetcher));
    expect(leer()).not.toContain(trozo);
    expect(leer()).not.toContain("iVBORw0KGgo");
  });

  it("un error del puente no repite lo que contestó (puede traer el QR)", async () => {
    const p = puenteFalso(() => jsonRes({ error: `no pude: ${QR}` }, 500));
    const res = await pedir("/odoo/qr", "GET", envCon(p.fetcher));
    expect(res.status).toBe(502);
    const texto = await res.text();
    expect(JSON.parse(texto)).toEqual({ ok: false, error: "El puente respondió 500." });
    expect(texto).not.toContain("iVBOR");
  });

  it("el último error del puente se muestra solo si es un texto corto (y nunca un data:)", async () => {
    let p = puenteFalso(() => jsonRes({ qr: null, estado: "cerrada", ultimoError: "Connection Closed" }));
    expect((await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>()).mensaje).toBe("Connection Closed");
    p = puenteFalso(() => jsonRes({ qr: null, estado: "cerrada", ultimoError: QR }));
    expect((await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>()).mensaje).toBeUndefined();
    p = puenteFalso(() => jsonRes({ qr: null, estado: "cerrada", ultimoError: "x".repeat(500) }));
    expect((await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>()).mensaje).toBeUndefined();
  });

  it("si el puente no contesta a tiempo: 504, sin colgarse", async () => {
    vi.useFakeTimers();
    const p = puenteFalso(() => "colgado");
    const pendiente = pedir("/odoo/qr", "GET", envCon(p.fetcher));
    await vi.advanceTimersByTimeAsync(9000);
    const res = await pendiente;
    expect(res.status).toBe(504);
    expect(await res.json()).toEqual({ ok: false, error: "El puente de WhatsApp no contestó." });
  });

  it("si la llamada al puente revienta: 504 y solo el tipo de error en el registro", async () => {
    const leer = espiarRegistros();
    const p = puenteFalso(() => {
      throw new TypeError("fetch failed https://interno.example/secreto?token=abc");
    });
    const res = await pedir("/odoo/qr", "GET", envCon(p.fetcher));
    expect(res.status).toBe(504);
    expect(leer()).toContain("TypeError");
    expect(leer()).not.toContain("interno.example");
    expect(leer()).not.toContain("abc");
  });

  it("sin el puente o sin WA_TOKEN: 503 con los NOMBRES que faltan, y no se llama a nadie", async () => {
    const p = puenteFalso(() => jsonRes({}));
    let res = await pedir("/odoo/qr", "GET", envCon(undefined));
    expect(res.status).toBe(503);
    expect((await res.json<any>()).faltan).toEqual(["PUENTE"]);
    res = await pedir("/odoo/qr", "GET", { PUENTE: p.fetcher } as unknown as Env);
    expect((await res.json<any>()).faltan).toEqual(["WA_TOKEN"]);
    res = await pedir("/odoo/qr", "GET", {} as Env);
    const j = await res.json<any>();
    expect(j.faltan).toEqual(["PUENTE", "WA_TOKEN"]);
    expect(j.error).toMatch(/PUENTE y WA_TOKEN/);
    expect(p.llamadas).toHaveLength(0);
    expect(faltantesDelPuente(envCon(p.fetcher))).toEqual([]);
  });

  it("solo GET", async () => {
    const p = puenteFalso(() => jsonRes({}));
    for (const metodo of ["POST", "PUT", "DELETE"]) expect((await pedir("/odoo/qr", metodo, envCon(p.fetcher))).status).toBe(405);
    expect(p.llamadas).toHaveLength(0);
  });
});

describe("GET /odoo/qr: cuenta atrás y los estados del vínculo (2026-12-02)", () => {
  it("dice cuánto le queda al código (vence_en_s) solo si hay código", async () => {
    const p = puenteFalso(() => jsonRes({ qr: QR, edadMs: 4_000, venceEnMs: 15_600, generados: 2, estado: "esperando-qr" }));
    expect(await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json()).toEqual({ ok: true, estado: "necesita_qr", qr: QR, edad_s: 4, vence_en_s: 15 });
    const sin = puenteFalso(() => jsonRes({ qr: null, venceEnMs: 15_600, estado: "cerrada" }));
    expect(await (await pedir("/odoo/qr", "GET", envCon(sin.fetcher))).json()).not.toHaveProperty("vence_en_s");
  });

  it("vinculando, generando y ocupado llegan al panel tal cual", async () => {
    for (const estado of ["vinculando", "generando", "ocupado"]) {
      const p = puenteFalso(() => jsonRes({ qr: null, estado }));
      expect((await (await pedir("/odoo/qr", "GET", envCon(p.fetcher))).json<any>()).estado).toBe(estado);
    }
  });
});

describe("GET /odoo/whatsapp-estado (la salud del puente, para el panel y para Brian)", () => {
  const estadoDelPuente = {
    ok: true,
    estado: "conectado",
    conectado: true,
    desconectado_min: null,
    ocupado: false,
    vinculado_como: "***1919:3@s.whatsapp.net",
    contenedor: {
      conexion: "conectada",
      vinculando: false,
      sincronizando: false,
      ultimoError: "cierre 428",
      qr: { generados: 4, edadS: 900, venceEnS: null, enPausa: false },
      metricas: {
        memoria: { rssMB: 120.5, rssMaximoMB: 180, contenedorMB: 150, limiteMB: 256, heapUsadoMB: 60 },
        cpu: { porcentaje: 4.2, limitadoPorcentaje: 35.1, limiteVcpu: 0.0625 },
        bucle: { retrasoP99Ms: 850, retrasoMaxMs: 2100 },
        colas: { entrantes: 1, envios: 0 },
        mensajes: { recibidos: 40, procesados: 39, minutosDesdeElUltimo: 3, ultimoEn: "2026-12-02T15:00:00.000Z", ilegibles: 6, ilegiblesEnLaVentana: 2 },
        llaves: { escritas: 10 },
        reconexionesUltimaHora: 2,
      },
      enviosDudosos: 1,
      saliendo: null,
    },
    ultimas_metricas: { en: "2026-12-02T15:00:00.000Z", rssMB: 120.5, rssMaximoMB: 180, heapUsadoMB: 60, cpuPorcentaje: 4.2, retrasoBucleMs: 850 },
    sesion: { total: 1200, preKeys: 900, vinculado: true, instalacionCompleta: true, siguiente: 913, sinSubir: 913 },
    latido: {
      arranquesUltimaHora: 0,
      reiniciosForzados: 1,
      ultimaSalida: "código 137 · runtime_signal",
      epoca: 7,
      salidasPropias: 2,
      ultimaSalidaPropia: { codigo: 76, motivo: "memoria alta", en: "2026-12-02T14:00:00.000Z" },
    },
    lectura: {
      ventana_min: 10,
      ilegibles: 6,
      legibles: 0,
      entregados_a_juan: 0,
      ilegibles_ultima_hora: 9,
      legibles_ultima_hora: 3,
      entregados_ultima_hora: 3,
      ultimo_ilegible: "2026-12-02T15:00:00.000Z",
      umbral: { ilegibles: 5, minutos: 10 },
      reinicios_por_sordera: 1,
      reiniciado_por_sordera: "2026-12-02T14:50:00.000Z",
      pide_qr: true,
      de: "50760261919@s.whatsapp.net",
    },
    pendientes: 0,
    pendientes_apartados: 2,
    cuotas: { ultimo_minuto: 0 },
  };

  it("solo los números y palabras que sirven para decidir (memoria, procesador, bucle, colas, reconexiones, QR, salida)", async () => {
    const p = puenteFalso(() => jsonRes(estadoDelPuente));
    const res = await pedir("/odoo/whatsapp-estado", "GET", envCon(p.fetcher));
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    const j = await res.json<any>();
    expect(j).toMatchObject({
      ok: true,
      estado: "conectado",
      conectado: true,
      contenedor_responde: true,
      conexion: "conectada",
      ultimo_error: "cierre 428",
      memoria: { rss_mb: 120.5, rss_maximo_mb: 180, contenedor_mb: 150, limite_mb: 256 },
      cpu: { porcentaje: 4.2, limitado_porcentaje: 35.1, limite_vcpu: 0.0625 },
      bucle: { retraso_p99_ms: 850, retraso_max_ms: 2100 },
      colas: { entrantes: 1, envios: 0 },
      reconexiones_ultima_hora: 2,
      qr: { generados: 4, edad_s: 900, vence_en_s: null, en_pausa: false },
      latido: {
        arranques_ultima_hora: 0,
        reinicios_forzados: 1,
        ultima_salida: "código 137 · runtime_signal",
        salidas_propias: 2,
        ultima_salida_propia: { codigo: 76, motivo: "memoria alta", en: "2026-12-02T14:00:00.000Z" },
      },
      sesion: { vinculada: true, instalacion_completa: true },
      // Conectado pero sordo (2026-12-10): lo que llegó y no se pudo abrir, lo que hizo el detector y lo que quedó apartado.
      mensajes: { recibidos: 40, procesados: 39, minutos_desde_el_ultimo: 3, ilegibles: 6 },
      envios_dudosos: 1,
      saliendo: null,
      lectura: {
        ventana_min: 10,
        ilegibles: 6,
        legibles: 0,
        entregados_a_juan: 0,
        ilegibles_ultima_hora: 9,
        legibles_ultima_hora: 3,
        entregados_ultima_hora: 3,
        ultimo_ilegible: "2026-12-02T15:00:00.000Z",
        umbral: { ilegibles: 5, minutos: 10 },
        reinicios_por_sordera: 1,
        reiniciado_por_sordera: "2026-12-02T14:50:00.000Z",
        pide_qr: true,
      },
      pendientes_apartados: 2,
    });
    // Campo por campo: lo que el puente agregue de más no pasa.
    expect(j.lectura).not.toHaveProperty("de");
    expect(p.llamadas[0].url).toBe("https://puente/api/estado");
    // Nada de la sesión ni del número del negocio.
    expect(JSON.stringify(j)).not.toMatch(/1919|siguiente|sinSubir|preKeys|epoca/);
  });

  it("si el contenedor no contestó, lo dice (sin inventar cifras)", async () => {
    const p = puenteFalso(() => jsonRes({ ok: true, estado: "desconectado", conectado: false, contenedor: { error: "el contenedor no respondió en 4 s" } }));
    const j = await (await pedir("/odoo/whatsapp-estado", "GET", envCon(p.fetcher))).json<any>();
    expect(j).toMatchObject({ ok: true, conectado: false, contenedor_responde: false, memoria: { rss_mb: null }, reconexiones_ultima_hora: null });
    // Un puente viejo (sin el detector de sordera): todo en null, nada inventado.
    expect(j).toMatchObject({ lectura: { ilegibles: null, pide_qr: false }, latido: { salidas_propias: null, ultima_salida_propia: null }, pendientes_apartados: null, envios_dudosos: null });
  });

  it("puente caído o con error: 504/502 sin repetir su cuerpo; solo GET", async () => {
    const colgado = puenteFalso(() => "colgado");
    vi.useFakeTimers();
    const p = pedir("/odoo/whatsapp-estado", "GET", envCon(colgado.fetcher));
    await vi.advanceTimersByTimeAsync(8100);
    expect((await p).status).toBe(504);
    vi.useRealTimers();
    const malo = puenteFalso(() => jsonRes({ error: "algo con data:image/png" }, 500));
    const r = await pedir("/odoo/whatsapp-estado", "GET", envCon(malo.fetcher));
    expect(r.status).toBe(502);
    expect(await r.text()).not.toContain("data:");
    expect((await pedir("/odoo/whatsapp-estado", "POST", envCon(malo.fetcher))).status).toBe(405);
  });
});

describe("POST /odoo/reiniciar y /odoo/desvincular", () => {
  it("reiniciar le pide al puente /api/reiniciar", async () => {
    const p = puenteFalso(() => jsonRes({ ok: true, mensaje: "Contenedor reiniciado. Vuelve en menos de un minuto y no debe pedir QR.", reinicios_forzados: 1 }));
    const res = await pedir("/odoo/reiniciar", "POST", envCon(p.fetcher));
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toEqual({ ok: true, mensaje: "Contenedor reiniciado. Vuelve en menos de un minuto y no debe pedir QR." });
    expect(p.llamadas.map((l) => [l.metodo, new URL(l.url).pathname])).toEqual([["POST", "/api/reiniciar"]]);
    expect(p.llamadas[0].cabeceras["x-wa-token-b64"]).toBe(tokenParaCabecera(WA_TOKEN));
  });

  it("desvincular le pide al puente /api/desvincular", async () => {
    const p = puenteFalso(() => jsonRes({ ok: true }));
    const res = await pedir("/odoo/desvincular", "POST", envCon(p.fetcher));
    expect(await res.json()).toEqual({ ok: true });
    expect(p.llamadas.map((l) => [l.metodo, new URL(l.url).pathname])).toEqual([["POST", "/api/desvincular"]]);
  });

  it("cada una solo con POST: un GET no desvincula nada", async () => {
    const p = puenteFalso(() => jsonRes({ ok: true }));
    for (const ruta of ["/odoo/reiniciar", "/odoo/desvincular"]) {
      for (const metodo of ["GET", "PUT", "DELETE"]) expect((await pedir(ruta, metodo, envCon(p.fetcher))).status).toBe(405);
    }
    expect(p.llamadas).toHaveLength(0);
  });

  it("si el puente dice que no, se dice por qué (texto corto) con 502", async () => {
    const p = puenteFalso(() => jsonRes({ error: "El puente está apagado." }, 409));
    const res = await pedir("/odoo/desvincular", "POST", envCon(p.fetcher));
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ ok: false, error: "El puente respondió 409: El puente está apagado." });
  });

  it("un error con un texto enorme o con un QR no se repite", async () => {
    for (const cuerpo of [{ error: "e".repeat(500) }, { error: QR }, "no es json"]) {
      const p = puenteFalso(() => (typeof cuerpo === "string" ? new Response(cuerpo, { status: 500 }) : jsonRes(cuerpo, 500)));
      const j = await (await pedir("/odoo/reiniciar", "POST", envCon(p.fetcher))).json<any>();
      expect(j).toEqual({ ok: false, error: "El puente respondió 500." });
    }
  });

  it("sin puente: 503 y no se llama a nadie", async () => {
    for (const ruta of ["/odoo/reiniciar", "/odoo/desvincular"]) {
      const res = await pedir(ruta, "POST", {} as Env);
      expect(res.status).toBe(503);
      expect((await res.json<any>()).faltan).toEqual(["PUENTE", "WA_TOKEN"]);
    }
  });
});

describe("los mensajes apartados del puente (2026-12-10): verlos y reintentarlos a mano", () => {
  it("GET /odoo/whatsapp-apartados: solo id, minutos, intentos y si venció; nada que el puente mande de más", async () => {
    const p = puenteFalso(() =>
      jsonRes({
        ok: true,
        total: 2,
        apartados: [
          { id: 7, llego_hace_min: 40, apartado_hace_min: 20, intentos: 5, vencido: false, texto: "dato de clienta", de: "50760001111" },
          { id: 9, llego_hace_min: 3000, apartado_hace_min: 2900, intentos: 6, vencido: true },
          "basura",
        ],
      }),
    );
    const res = await pedir("/odoo/whatsapp-apartados", "GET", envCon(p.fetcher));
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    const j = await res.json<any>();
    expect(j).toEqual({
      ok: true,
      total: 2,
      apartados: [
        { id: 7, llego_hace_min: 40, apartado_hace_min: 20, intentos: 5, vencido: false },
        { id: 9, llego_hace_min: 3000, apartado_hace_min: 2900, intentos: 6, vencido: true },
      ],
    });
    expect(JSON.stringify(j)).not.toMatch(/dato de clienta|50760001111/);
    expect(p.llamadas.map((l) => [l.metodo, new URL(l.url).pathname])).toEqual([["GET", "/api/apartados"]]);
    expect(p.llamadas[0].cabeceras["x-wa-token-b64"]).toBe(tokenParaCabecera(WA_TOKEN));
  });

  it("un puente viejo (sin la ruta) o caído: 502/504 sin repetir lo que contestó", async () => {
    const viejo = puenteFalso(() => jsonRes({ error: "no existe" }, 404));
    const r = await pedir("/odoo/whatsapp-apartados", "GET", envCon(viejo.fetcher));
    expect(r.status).toBe(502);
    expect(await r.json()).toEqual({ ok: false, error: "El puente respondió 404." });
    const colgado = puenteFalso(() => "colgado");
    vi.useFakeTimers();
    const pendiente = pedir("/odoo/reintentar-apartados", "POST", envCon(colgado.fetcher));
    await vi.advanceTimersByTimeAsync(8100);
    expect((await pendiente).status).toBe(504);
  });

  it("POST /odoo/reintentar-apartados le pide al puente /api/apartados/reintentar y pasa solo las cuentas", async () => {
    const leer = espiarRegistros();
    const p = puenteFalso(() =>
      jsonRes({ ok: true, devueltos: 2, vencidos: 1, sin_lugar: 0, quedan_apartados: 1, pendientes: 2, mensaje: "2 mensaje(s) volvieron a la fila.", cuerpo: "dato de clienta" }),
    );
    const res = await pedir("/odoo/reintentar-apartados", "POST", envCon(p.fetcher));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true, devueltos: 2, vencidos: 1, sin_lugar: 0, quedan_apartados: 1, pendientes: 2, mensaje: "2 mensaje(s) volvieron a la fila." });
    expect(p.llamadas.map((l) => [l.metodo, new URL(l.url).pathname])).toEqual([["POST", "/api/apartados/reintentar"]]);
    expect(leer()).not.toContain("dato de clienta");
  });

  it("cada una con su método: un GET no reintenta nada", async () => {
    const p = puenteFalso(() => jsonRes({ ok: true }));
    for (const metodo of ["GET", "PUT", "DELETE"]) expect((await pedir("/odoo/reintentar-apartados", metodo, envCon(p.fetcher))).status).toBe(405);
    for (const metodo of ["POST", "PUT"]) expect((await pedir("/odoo/whatsapp-apartados", metodo, envCon(p.fetcher))).status).toBe(405);
    expect(p.llamadas).toHaveLength(0);
  });

  it("si el puente dice que no, se dice por qué (texto corto) con 502; sin puente, 503", async () => {
    const p = puenteFalso(() => jsonRes({ error: "El puente todavía no está configurado." }, 503));
    const res = await pedir("/odoo/reintentar-apartados", "POST", envCon(p.fetcher));
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ ok: false, error: "El puente respondió 503: El puente todavía no está configurado." });
    const sin = await pedir("/odoo/reintentar-apartados", "POST", {} as Env);
    expect(sin.status).toBe(503);
    expect((await sin.json<any>()).faltan).toEqual(["PUENTE", "WA_TOKEN"]);
  });
});
