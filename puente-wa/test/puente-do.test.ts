import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { sqlDePrueba } from "./ayuda/sql";
import { crearCtx, jsonResp, type CtxFalso } from "./ayuda/contenedor-falso";

// La clase `Container` de @cloudflare/containers necesita el runtime de Cloudflare; aquí se cambia por un
// doble que imita lo que importa (ver ayuda/contenedor-falso.ts). El resto de PuenteWa es el código REAL.
vi.mock("@cloudflare/containers", async () => {
  const m = await import("./ayuda/contenedor-falso");
  return { Container: m.ContenedorBase };
});

import { PENDIENTE_INTENTOS_MAX, PuenteWa } from "../src/puente-do";
import { derivarTokenContenedor } from "../src/comun";
import { diarioNuevo } from "../src/vigilancia";

// Valores de PRUEBA: no son ningún secreto real.
const TOKEN = "token-de-prueba-0123456789-abcdefghij";
const CLAVE = "clave-de-prueba-para-la-sesion-0123456789";
const OTRA_CLAVE = "otra-clave-de-prueba-distinta-9876543210-xyz";
const T0 = Date.UTC(2026, 9, 9, 15, 0, 0);
const MIN = 60_000;
const HORA = 60 * MIN;

type Do = PuenteWa & Record<string, any>;

function juanFalso(...estados: number[]) {
  let i = 0;
  const recibidos: string[] = [];
  return {
    recibidos,
    fetch: vi.fn(async (r: Request) => {
      recibidos.push(await r.text());
      return new Response("{}", { status: estados[Math.min(i++, estados.length - 1)] ?? 200 });
    }),
  };
}

async function montar(envExtra: Record<string, unknown> = {}, ctx: CtxFalso = crearCtx()) {
  const env: any = {
    PUENTE_ACTIVO: "on",
    PUENTE_BASE_URL: "https://sistemabk-puente-wa-staging.juanarrietabusiness.workers.dev",
    MEDIOS_HOSTS_PERMITIDOS: "dcasapty.com",
    WA_TOKEN: TOKEN,
    WA_SESION_CLAVE: CLAVE,
    JUAN: juanFalso(200),
    ...envExtra,
  };
  const d = new PuenteWa(ctx as any, env) as Do;
  await Promise.all(ctx.listo);
  return { d, ctx, env };
}

/** El contenedor responde como si WhatsApp estuviera en el estado dado. */
function contenedor(d: Do, conexion: string | null = "conectada", extra: Record<string, unknown> = {}) {
  d.manejador = (u: URL, init?: RequestInit) => {
    if (u.pathname === "/estado") {
      if (conexion === null) throw new Error("no contesta");
      return jsonResp({ conexion, vinculadoComo: "***1919:3@s.whatsapp.net", reconexiones: 2, mensajesRecibidos: 5, ignorados: { no_es_chat: 1 }, enviosEnCola: 0, ultimoError: null, ...extra });
    }
    if (u.pathname === "/reconectar") return jsonResp({ ok: true });
    if (u.pathname === "/logout") return jsonResp({ ok: true });
    if (u.pathname === "/qr") return jsonResp({ qr: "data:image/png;base64,QQQ", estado: conexion, generados: 1 });
    if (u.pathname === "/enviar") {
      const c = JSON.parse(String(init?.body));
      const n = (c.chunks?.length ?? 0) + (c.medios?.length ?? 0);
      return jsonResp({ ok: true, ids: Array.from({ length: n }, (_, i) => `ID${i + 1}`), id_mensaje: `ID${n}`, enviados: { chunks: c.chunks?.length ?? 0, medios: c.medios?.length ?? 0 } });
    }
    if (u.pathname === "/presencia") return jsonResp({ ok: true });
    if (u.pathname === "/foto-perfil") {
      const c = JSON.parse(String(init?.body));
      return c.para === "sin-foto" ? jsonResp({ ok: false, error: "sin foto de perfil" }, 404) : jsonResp({ ok: true, mime: "image/jpeg", base64: "QUJD" });
    }
    return jsonResp({ error: "no existe" }, 404);
  };
}

let telegram: ReturnType<typeof vi.fn>;
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
  vi.setSystemTime(T0);
  telegram = vi.fn(async () => new Response("{}", { status: 200 }));
  vi.stubGlobal("fetch", telegram);
  vi.spyOn(console, "log").mockImplementation(() => {});
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const avanzar = (ms: number) => vi.setSystemTime(Date.now() + ms);
/** Deja correr las promesas pendientes (no usa temporizadores: sirve con los relojes falsos). */
const asentar = async () => {
  for (let i = 0; i < 300; i++) await Promise.resolve();
};
/**
 * Corre una vigilancia dejando avanzar los relojes falsos (las esperas de reintento usan setTimeout). Avanza
 * hasta que termine, cediendo turno a las operaciones reales de cifrado (WebCrypto trabaja fuera del hilo):
 * contar vueltas fijas sería frágil con la máquina cargada.
 */
async function vigilarAvanzando(d: Do, { congelarReloj = false } = {}) {
  let terminada = false;
  const p = d.vigilar().finally(() => {
    terminada = true;
  });
  for (let vuelta = 0; !terminada && vuelta < 400; vuelta++) {
    await asentar();
    await new Promise((r) => setImmediate(r)); // setImmediate no está entre los relojes falsos
    const antes = Date.now();
    await vi.advanceTimersByTimeAsync(600);
    // Los temporizadores siguen corriendo, pero `Date.now()` no se mueve: cuántas vueltas haga depende de lo rápida
    // que sea la máquina, y una prueba que mide una espera no puede depender de eso (CI #304).
    if (congelarReloj) vi.setSystemTime(antes);
  }
  await p;
}

describe("arranque y entorno del contenedor", () => {
  it("el contenedor recibe un token DERIVADO, nunca el WA_TOKEN ni la clave de cifrado", async () => {
    const { d } = await montar();
    expect(d.envVars!.PUENTE_TOKEN).toBe(await derivarTokenContenedor(TOKEN));
    const todo = JSON.stringify(d.envVars!);
    expect(todo).not.toContain(TOKEN);
    expect(todo).not.toContain(CLAVE);
    expect(d.envVars!).toMatchObject({
      PORT: "8080",
      PUENTE_URL: "https://sistemabk-puente-wa-staging.juanarrietabusiness.workers.dev",
      MEDIOS_HOSTS_PERMITIDOS: "dcasapty.com",
    });
  });

  it("cada arranque real sube la época y el contenedor la recibe; las comprobaciones no cuentan como arranque", async () => {
    const { d, ctx } = await montar();
    contenedor(d);
    await d.vigilar();
    expect(d.arranques).toHaveLength(1);
    expect(d.arranques[0].envVars.PUENTE_EPOCA).toBe("1");
    expect(ctx.storage.kv.get("epoca")).toBe(1);

    // 10 vigilancias más con el contenedor ya corriendo: ni arranques nuevos ni épocas nuevas.
    for (let i = 0; i < 10; i++) await d.vigilar();
    expect(d.arranques).toHaveLength(1);
    expect(ctx.storage.kv.get("epoca")).toBe(1);
    expect((await d.diario()).arranquesContenedor).toBe(1);
  });

  it("la época sobrevive a un reinicio del Durable Object", async () => {
    const ctx = crearCtx();
    const a = await montar({}, ctx);
    contenedor(a.d);
    await a.d.vigilar();
    const b = await montar({}, ctx); // el DO se reconstruye con el mismo almacenamiento
    expect(b.d.envVars!.PUENTE_EPOCA).toBe("1");
  });
});

describe("un solo escritor: la época", () => {
  it("solo el contenedor vigente puede escribir la sesión", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar(); // época 1
    expect(await d.kvSet("creds", '{"a":1}', "1")).toEqual({ ok: true });
    expect(await d.kvGet("creds")).toBe('{"a":1}');
    for (const mala of [null, "0", "2", "uno"]) {
      expect(await d.kvSet("creds", "{}", mala)).toMatchObject({ ok: false, status: 409 });
      expect(await d.kvDel("creds", mala)).toMatchObject({ ok: false, status: 409 });
      expect(await d.kvLote({ escribir: { x: "1" } }, mala)).toMatchObject({ ok: false, status: 409 });
    }
    expect(await d.kvGet("creds")).toBe('{"a":1}'); // intacta
  });

  it("un contenedor «zombi» de la época anterior deja de poder escribir tras un reinicio", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar(); // época 1
    await d.matar(); // destruye y arranca de nuevo → época 2
    expect(d.arranques.map((a: any) => a.envVars.PUENTE_EPOCA)).toEqual(["1", "2"]);
    expect(await d.kvSet("creds", "{}", "1")).toMatchObject({ ok: false, status: 409 });
    expect(await d.kvSet("creds", "{}", "2")).toEqual({ ok: true });
  });

  it("leer es inofensivo; solo escribir o borrar exige la época", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar();
    await d.kvLote({ escribir: { "pre-key-1": "uno" } }, "1");
    expect(await d.kvLote({ leer: ["pre-key-1", "nada"] }, null)).toMatchObject({ ok: true, valores: { "pre-key-1": "uno", nada: null } });
  });

  it("la sesión queda CIFRADA en el almacenamiento del Durable Object", async () => {
    const bd = sqlDePrueba();
    const { d } = await montar({}, crearCtx(bd));
    contenedor(d);
    await d.vigilar();
    await d.kvSet("creds", '{"noiseKey":"SECRETO-DE-PRUEBA"}', "1");
    expect(bd.volcado("wa_auth")).not.toContain("SECRETO");
    expect(await d.kvGet("creds")).toContain("SECRETO"); // pero se lee bien
  });
});

describe("sin secretos o apagado: no enciende el contenedor", () => {
  it.each([
    ["sin WA_TOKEN", { WA_TOKEN: undefined }],
    ["sin WA_SESION_CLAVE", { WA_SESION_CLAVE: undefined }],
    ["con WA_TOKEN inservible", { WA_TOKEN: "corto" }],
    ["con PUENTE_ACTIVO apagado", { PUENTE_ACTIVO: "off" }],
    ["con PUENTE_ACTIVO sin definir", { PUENTE_ACTIVO: undefined }],
  ])("%s", async (_n, env) => {
    const { d } = await montar(env);
    contenedor(d);
    await d.vigilar();
    await d.despertar();
    expect(d.arranques).toHaveLength(0);
    expect(d.programadas).toHaveLength(0); // ni siquiera cadena de alarmas
    expect(d.llamadas).toHaveLength(0);
    expect((await d.enviar(JSON.stringify({ para: "60261919", chunks: ["hola"] }))).status).toBe(503);
    expect((await d.qr()).cuerpo).toMatchObject({ qr: null });
  });

  it("si se quitan los secretos (la dueña borra WA_TOKEN), el contenedor que corría se apaga", async () => {
    const ctx = crearCtx();
    const a = await montar({}, ctx);
    contenedor(a.d);
    await a.d.vigilar();
    expect(ctx.container.running).toBe(true);
    const b = await montar({ WA_TOKEN: undefined }, ctx); // el DO se reconstruye con el nuevo entorno
    await b.d.despertar(); // lo llama el cron cada minuto
    expect(ctx.container.running).toBe(false);
    expect(b.d.arranques).toHaveLength(0);
  });

  it("el token del contenedor falta en el entorno si falta WA_TOKEN (no se inventa uno)", async () => {
    const { d } = await montar({ WA_TOKEN: undefined });
    expect(d.envVars!.PUENTE_TOKEN).toBeUndefined();
  });

  it("si la dueña cambia WA_TOKEN, el contenedor vivo se reinicia para tomar el token nuevo (la sesión no se pierde)", async () => {
    const ctx = crearCtx();
    const a = await montar({}, ctx);
    contenedor(a.d);
    await a.d.vigilar();
    await a.d.kvSet("creds", "SESION", "1");

    const b = await montar({ WA_TOKEN: "token-nuevo-de-prueba-9876543210-zyxwvu" }, ctx);
    contenedor(b.d);
    await b.d.vigilar();
    expect(b.d.paradas).toHaveLength(1); // se destruyó el que tenía el token viejo
    expect(b.d.arranques).toHaveLength(1);
    expect(b.d.arranques[0].envVars.PUENTE_TOKEN).toBe(await derivarTokenContenedor("token-nuevo-de-prueba-9876543210-zyxwvu"));
    expect(b.d.arranques[0].envVars.PUENTE_EPOCA).toBe("2");
    expect(await b.d.kvGet("creds")).toBe("SESION");
    // Y sin cambios de token no se reinicia más.
    await b.d.vigilar();
    expect(b.d.paradas).toHaveLength(1);
  });
});

describe("la vigilancia", () => {
  it("encadena SIEMPRE la siguiente (30 s, por schedule(), UNA sola vez por latido)", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar();
    expect(d.programadas).toEqual([{ cuando: 30, callback: "vigilar" }]);
    await d.vigilar();
    expect(d.programadas).toHaveLength(2); // una por latido, sin otros dueños que programen
    expect(d.renovaciones).toBeGreaterThanOrEqual(2); // renueva la actividad a mano
  });

  it("aun si el arranque del contenedor falla, la próxima vigilancia ya quedó pedida", async () => {
    const { d } = await montar();
    d.fallarArranque = true;
    await d.vigilar();
    expect(d.programadas).toHaveLength(1);
    const dia = await d.diario();
    expect(dia.ultimoFalloDelLatido).toContain("puerto");
    expect(dia.latidos).toBe(1);
    // y la vigilancia SIGUIÓ (progreso, alarmas): un contenedor que no contesta ni el ping cuenta como sin conexión
    expect(dia.sinConexionDesde).not.toBe(null);
  });

  it("el cron solo revive la cadena si se cortó (no multiplica las cadenas)", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.despertar(); // nunca latió → arranca
    expect(d.programadas).toHaveLength(1);
    avanzar(30_000);
    await d.despertar(); // latió hace 30 s → no hace nada
    expect(d.programadas).toHaveLength(1);
    avanzar(4 * MIN);
    await d.despertar(); // el último latido está vencido → la reanuda
    expect(d.programadas).toHaveLength(2);
  });

  it("conectado: sin reconexiones ni reinicios", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    for (let i = 0; i < 20; i++) {
      await d.vigilar();
      avanzar(30_000);
    }
    expect(d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(0);
    expect(d.paradas).toHaveLength(0);
    const dia = await d.diario();
    expect(dia).toMatchObject({ latidos: 20, desconectadoSeguidos: 0, sinConexionDesde: null });
  });

  // CAMBIO de sentido (caída del CRM de Baby Caleb, 24-nov-2026): antes a la QUINTA vigilancia seguida (≈2,5 min)
  // se destruía el contenedor, aunque estuviera procesando lo atrasado. Ahora: 10 min de gracia tras arrancar, y el
  // martillo solo tras 10 min sin conexión NI progreso (ver test/vigilancia.test.ts y test/carga.test.ts).
  it("caído desde que arrancó: 10 min de gracia sin tocarlo; si termina la gracia sin conexión ni progreso, el martillo (una vez)", async () => {
    const { d } = await montar();
    contenedor(d, "cerrada");
    const reconexiones = () => d.llamadas.filter((l: any) => l.url.endsWith("/reconectar")).length;
    // Primeros 10 min: el contenedor acaba de arrancar. Ni reconexiones ni martillo.
    for (let i = 0; i < 20; i++) {
      await d.vigilar();
      avanzar(30_000);
    }
    expect(reconexiones()).toBe(0);
    expect(d.paradas).toHaveLength(0);
    // 10,5 min sin conexión y sin una sola llave de tráfico: ahora sí, el martillo.
    avanzar(30_000);
    await d.vigilar();
    expect(d.paradas).toHaveLength(1);
    expect(d.arranques).toHaveLength(2);
    expect((await d.diario()).reiniciosForzados).toBe(1);
  });

  it("vinculando (sin sesión vinculada o con un QR reciente): ni pide reconectar ni destruye, aunque pase la gracia", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    avanzar(11 * MIN); // fuera de la gracia del arranque
    // Entre una tanda de códigos y la siguiente, o instalando lo recién escaneado: «cerrada», pero vinculando.
    contenedor(d, "cerrada", { vinculando: true });
    for (let i = 0; i < 60; i++) {
      await d.vigilar();
      avanzar(30_000);
    }
    expect(d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(0);
    expect(d.paradas).toHaveLength(0);
    // Deja de estar vinculando (pasaron 5 min sin QR y la sesión estaba vinculada): vuelve la vigilancia de siempre.
    contenedor(d, "cerrada", { vinculando: false });
    await d.vigilar();
    expect(d.paradas.length + d.llamadas.filter((l: any) => l.url.endsWith("/reconectar")).length).toBeGreaterThan(0);
  });

  it("el estado público trae la salud del QR (cuántos, edad) y si está vinculando, sin el QR", async () => {
    const { d } = await montar();
    contenedor(d, "esperando-qr", { vinculando: true, qr: { generados: 3, edadS: 12, venceEnS: 8, enPausa: false } });
    await d.vigilar();
    const e: any = await d.estadoPublico();
    expect(e.contenedor).toMatchObject({ vinculando: true, qr: { generados: 3, edadS: 12, venceEnS: 8 } });
    expect(JSON.stringify(e)).not.toContain("data:image");
  });

  it("caído tras haber estado conectado: primero pide reconectar (lo barato)", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    avanzar(11 * MIN); // fuera de la gracia del arranque
    contenedor(d, "cerrada");
    for (let i = 0; i < 4; i++) {
      await d.vigilar();
      avanzar(30_000);
    }
    expect(d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(4);
    expect(d.paradas).toHaveLength(0); // con la regla vieja, aquí ya lo habría destruido
  });

  it("si el contenedor tiene un intento de conexión en curso, no le pide otro", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    avanzar(11 * MIN);
    contenedor(d, "cerrada", { intentoEnCurso: true });
    await d.vigilar();
    expect(d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(0);
  });

  it("caído pasada la gracia: el martillo cae a los 10 min sin progreso y el siguiente espera el doble", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar(); // arranca y conecta
    avanzar(11 * MIN); // fuera de la gracia
    contenedor(d, "cerrada");
    const martillos: number[] = [];
    const t0 = Date.now();
    for (let i = 0; i < 2 * 60 * 2; i++) {
      const antes = d.paradas.length;
      await d.vigilar();
      if (d.paradas.length > antes) martillos.push(Math.round((Date.now() - t0) / MIN));
      avanzar(30_000);
    }
    expect(martillos[0]).toBe(10);
    expect(martillos[1] - martillos[0]).toBe(20);
    expect(martillos[2] - martillos[1]).toBe(40);
    expect(martillos).toHaveLength(3); // en 2 horas: 3 martillos (con la regla vieja eran 48)
  });

  it("el contenedor que ni contesta cuenta como caído", async () => {
    const { d } = await montar();
    contenedor(d, null);
    await d.vigilar();
    expect((await d.diario()).desconectadoSeguidos).toBe(1);
  });

  it("esperando el QR o desvinculado: NUNCA reinicia (tumbaría el QR que se está escaneando)", async () => {
    const { d } = await montar();
    contenedor(d, "esperando-qr");
    for (let i = 0; i < 40; i++) {
      await d.vigilar();
      avanzar(30_000);
    }
    expect(d.paradas).toHaveLength(0);
    expect(d.arranques).toHaveLength(1);
    expect(d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(0);
  });

  it("matar() es un punto y aparte: limpia la racha y vuelve a levantar", async () => {
    const { d } = await montar();
    contenedor(d, "cerrada");
    for (let i = 0; i < 3; i++) await d.vigilar();
    const dia = await d.matar();
    expect(dia.desconectadoSeguidos).toBe(0);
    expect(d.paradas).toHaveLength(1);
    expect(d.arranques).toHaveLength(2);
  });
});

describe("aviso a la dueña por Telegram", () => {
  const conAvisos = { TELEGRAM_BOT_TOKEN_JUAN: "123456:token-falso-de-prueba", ALERTA_TELEGRAM_CHAT: "-100777" };

  async function caidaDespuesDeConectar(env: Record<string, unknown> = conAvisos) {
    const m = await montar(env);
    contenedor(m.d, "conectada");
    await m.d.vigilar(); // estuvo conectado
    contenedor(m.d, "cerrada");
    return m;
  }

  it("avisa una vez a los 10 min sin conexión, repite a las 2 h y avisa la recuperación", async () => {
    const { d } = await caidaDespuesDeConectar();
    const enviosTelegram = () => telegram.mock.calls.filter((c: any[]) => String(c[0]).startsWith("https://api.telegram.org/"));

    avanzar(30_000);
    await d.vigilar(); // sin conexión desde hace 0 min
    avanzar(9 * MIN);
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(0);

    avanzar(2 * MIN); // ya van 11 min
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(1);
    const [url, init] = enviosTelegram()[0] as [string, RequestInit];
    expect(url).toBe("https://api.telegram.org/bot123456:token-falso-de-prueba/sendMessage");
    expect(JSON.parse(String(init.body))).toMatchObject({ chat_id: "-100777" });
    expect(JSON.parse(String(init.body)).text).toContain("sin conexión");

    avanzar(30 * MIN);
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(1); // no insiste

    avanzar(2 * HORA);
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(2); // a las 2 h, otra vez

    contenedor(d, "conectada");
    avanzar(30_000);
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(3);
    expect(JSON.parse(String((enviosTelegram()[2] as any)[1].body)).text).toContain("volvió a conectarse");
    avanzar(30_000);
    await d.vigilar();
    expect(enviosTelegram()).toHaveLength(3); // ya recuperado, silencio
  });

  it("desvinculado desde el teléfono: el aviso pide escanear el QR", async () => {
    const m = await montar(conAvisos);
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    contenedor(m.d, "desvinculada");
    avanzar(30_000);
    await m.d.vigilar();
    avanzar(11 * MIN);
    await m.d.vigilar();
    expect(JSON.parse(String((telegram.mock.calls[0] as any)[1].body)).text).toContain("QR");
  });

  it("WhatsApp bloqueó la cuenta: avisa ENSEGUIDA, no reinicia ni reconecta, y /api/estado y /salud lo dicen", async () => {
    const m = await montar(conAvisos);
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    const arranques = m.d.arranques.length;
    contenedor(m.d, "bloqueada", { ultimoCierre: 403, bloqueo: { codigo: 403, desde: new Date(T0).toISOString(), explicacion: "WhatsApp restringió la cuenta" } });
    avanzar(30_000);
    await m.d.vigilar();
    const avisos = telegram.mock.calls.filter((c: any[]) => String(c[0]).startsWith("https://api.telegram.org/"));
    expect(avisos).toHaveLength(1); // sin esperar los 10 min
    expect(JSON.parse(String((avisos[0] as any)[1].body)).text).toContain("código 403");
    // Pasa una hora: ni reinicio, ni reconexión, ni otro aviso (el «Sigue igual» es a las 2 h).
    for (let i = 0; i < 6; i++) {
      avanzar(10 * MIN);
      await m.d.vigilar();
    }
    expect(m.d.paradas).toHaveLength(0);
    expect(m.d.arranques).toHaveLength(arranques);
    expect(m.d.llamadas.filter((l: any) => l.url.endsWith("/reconectar"))).toHaveLength(0);
    expect(telegram.mock.calls.filter((c: any[]) => String(c[0]).startsWith("https://api.telegram.org/"))).toHaveLength(1);
    expect(await m.d.estadoPublico()).toMatchObject({ estado: "bloqueado", conectado: false, bloqueo: { codigo: 403 } });
  });

  it("instalación nueva (nunca conectó): jamás avisa", async () => {
    const m = await montar(conAvisos);
    contenedor(m.d, "esperando-qr");
    for (let i = 0; i < 40; i++) {
      await m.d.vigilar();
      avanzar(MIN);
    }
    expect(telegram).not.toHaveBeenCalled();
  });

  it("sin configurar Telegram no falla: solo lo deja en el registro", async () => {
    const { d } = await caidaDespuesDeConectar({});
    avanzar(30_000);
    await d.vigilar();
    avanzar(12 * MIN);
    await expect(d.vigilar()).resolves.toBeUndefined();
    expect(telegram).not.toHaveBeenCalled();
    expect(((await d.diario()) as any).ultimoFalloDelLatido).toBe(null);
  });

  it("si Telegram falla, la vigilancia sigue y el token no sale en los registros", async () => {
    telegram.mockImplementation(async () => {
      throw new Error("sin red hacia api.telegram.org/bot123456:token-falso-de-prueba");
    });
    const { d } = await caidaDespuesDeConectar();
    avanzar(30_000);
    await d.vigilar();
    avanzar(12 * MIN);
    await expect(d.vigilar()).resolves.toBeUndefined();
    const registros = JSON.stringify([...(console.log as any).mock.calls, ...(console.error as any).mock.calls]);
    expect(registros).not.toContain("token-falso-de-prueba");
  });
});

describe("copia diaria de la sesión", () => {
  async function conSesion(env: Record<string, unknown> = {}) {
    const m = await montar(env);
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    await m.d.kvSet("creds", JSON.stringify({ nextPreKeyId: 5, firstUnuploadedPreKeyId: 5 }), "1");
    await m.d.kvLote({ escribir: { "pre-key-1": "a", "session-x": "b" } }, "1");
    return m;
  }

  it("la saca al primer latido sano con sesión, y después una por día", async () => {
    const { d } = await conSesion();
    avanzar(30_000);
    await d.vigilar();
    expect(await d.listarCopias()).toHaveLength(1);
    avanzar(30_000);
    await d.vigilar();
    expect(await d.listarCopias()).toHaveLength(1);
    avanzar(24 * HORA);
    await d.vigilar();
    expect(await d.listarCopias()).toHaveLength(2);
  });

  it("recién vinculado, espera a que el dispositivo termine de instalarse antes de la primera copia", async () => {
    const m = await montar();
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    // Quedan llaves por subir (sinSubir ≠ siguiente): todavía instalándose.
    await m.d.kvSet("creds", JSON.stringify({ nextPreKeyId: 813, firstUnuploadedPreKeyId: 645 }), "1");
    avanzar(30_000);
    await m.d.vigilar();
    expect(await m.d.listarCopias()).toHaveLength(0);
    // Termina de instalarse: ahora sí.
    await m.d.kvSet("creds", JSON.stringify({ nextPreKeyId: 813, firstUnuploadedPreKeyId: 813 }), "1");
    avanzar(30_000);
    await m.d.vigilar();
    expect(await m.d.listarCopias()).toHaveLength(1);
  });

  it("no copia una sesión que no está conectada", async () => {
    const { d } = await conSesion();
    contenedor(d, "cerrada");
    avanzar(30_000);
    await d.vigilar();
    expect(await d.listarCopias()).toHaveLength(0);
  });

  it("con R2 apagado (por defecto) no toca R2; con el interruptor encendido sube las filas CIFRADAS", async () => {
    const put = vi.fn(async () => ({}));
    const apagada = await conSesion({ COPIAS: { put } });
    const r1 = await apagada.d.copiarAhora();
    expect(r1.r2.subida).toBe(false);
    expect(put).not.toHaveBeenCalled();

    const encendida = await conSesion({ COPIA_R2: "on", COPIAS: { put } });
    const r2 = await encendida.d.copiarAhora();
    expect(r2.r2.subida).toBe(true);
    const [clave, cuerpo] = put.mock.calls[0] as unknown as [string, string];
    expect(clave).toMatch(/^sesion\/.+\.json$/);
    expect(cuerpo).not.toContain("nextPreKeyId");
    expect(JSON.parse(cuerpo).filas.every((f: any) => f.valor.startsWith("v1."))).toBe(true);
  });

  it("exportarCopia entrega el archivo cifrado de la última copia", async () => {
    const { d } = await conSesion();
    await d.copiarAhora();
    const a = await d.exportarCopia();
    expect(a?.filas.length).toBe(3);
    expect(JSON.stringify(a)).not.toContain("nextPreKeyId");
    expect(await d.exportarCopia("no-existe")).toBe(null);
  });
});

describe("restaurar la sesión", () => {
  async function conCopia() {
    const m = await montar();
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    await m.d.kvSet("creds", '{"version":"BUENA"}', "1");
    const { copia } = await m.d.copiarAhora();
    await m.d.kvSet("creds", '{"version":"DAÑADA"}', "1");
    return { ...m, copia };
  }

  it("apaga el contenedor, guarda lo que había como una copia más, restaura y vuelve a levantar", async () => {
    const { d, copia } = await conCopia();
    avanzar(HORA);
    const r = await d.restaurar({ copia });
    expect(r.status).toBe(200);
    expect(await d.kvGet("creds")).toBe('{"version":"BUENA"}');
    expect(d.paradas).toHaveLength(1);
    expect(d.arranques).toHaveLength(2); // y volvió, con época nueva
    expect(d.arranques[1].envVars.PUENTE_EPOCA).toBe("2");
    expect(await d.listarCopias()).toHaveLength(2); // la dañada quedó guardada por si acaso
  });

  it("sin indicar copia, usa la más reciente", async () => {
    const { d } = await conCopia();
    expect((await d.restaurar({})).status).toBe(200);
    expect(await d.kvGet("creds")).toBe('{"version":"BUENA"}');
  });

  it("una copia que no existe: 404 y no se toca nada", async () => {
    const { d } = await conCopia();
    const r = await d.restaurar({ copia: "no-existe" });
    expect(r.status).toBe(404);
    expect(await d.kvGet("creds")).toBe('{"version":"DAÑADA"}');
    expect(d.paradas).toHaveLength(0);
  });

  it("una copia hecha con OTRA clave se rechaza (422), la sesión queda intacta y el contenedor vuelve", async () => {
    const origen = await montar({ WA_SESION_CLAVE: OTRA_CLAVE });
    contenedor(origen.d, "conectada");
    await origen.d.vigilar();
    await origen.d.kvSet("creds", "DE-OTRA-CLAVE", "1");
    await origen.d.copiarAhora();
    const archivo = await origen.d.exportarCopia();

    const { d } = await conCopia();
    const r = await d.restaurar({ archivo: archivo! });
    expect(r.status).toBe(422);
    expect(await d.kvGet("creds")).toBe('{"version":"DAÑADA"}');
    expect(d.arranques.length).toBe(2); // se apagó para restaurar y volvió a levantar
  });

  it("acepta un archivo exportado (p. ej. bajado de R2) de la misma clave", async () => {
    const { d, copia } = await conCopia();
    const archivo = await d.exportarCopia(copia);
    expect((await d.restaurar({ archivo: archivo! })).status).toBe(200);
    expect(await d.kvGet("creds")).toBe('{"version":"BUENA"}');
  });
});

describe("entrantes que Juan no pudo recibir", () => {
  it("se reintentan en orden hasta que Juan los recibe, y se borran", async () => {
    const juan = juanFalso(500, 500, 200);
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A"}');
    await d.encolarPendiente('{"id_mensaje":"B"}');

    await vigilarAvanzando(d); // Juan sigue caído (dos intentos rápidos fallan)
    expect(juan.recibidos).toEqual(['{"id_mensaje":"A"}', '{"id_mensaje":"A"}']);
    avanzar(5 * MIN);
    await vigilarAvanzando(d); // y ahora sí
    expect(juan.recibidos.slice(2)).toEqual(['{"id_mensaje":"A"}', '{"id_mensaje":"B"}']);
    expect((await d.estadoPublico()).pendientes).toBe(0);
  });

  it("espera cada vez más entre intentos si Juan sigue caído (no se le martilla cada 30 s)", async () => {
    const juan = juanFalso(503);
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A"}');
    // Con el reloj quieto mientras se vigila: «30 s después» son 30 s exactos, aunque la máquina esté lenta y la
    // vigilancia dé muchas vueltas (en el CI el reloj se pasaba del minuto de espera y fallaba a veces).
    await vigilarAvanzando(d, { congelarReloj: true });
    const tras1 = juan.fetch.mock.calls.length;
    expect(tras1).toBeGreaterThan(0);
    avanzar(30_000);
    await vigilarAvanzando(d, { congelarReloj: true }); // aún dentro de la espera
    expect(juan.fetch.mock.calls.length).toBe(tras1);
    avanzar(5 * MIN);
    await vigilarAvanzando(d);
    expect(juan.fetch.mock.calls.length).toBeGreaterThan(tras1);
  });

  it("un pendiente que Juan rechaza por malformado (422) se descarta; no se reintenta eternamente", async () => {
    const juan = juanFalso(422);
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente("{}");
    await vigilarAvanzando(d);
    expect((await d.estadoPublico()).pendientes).toBe(0);
  });
});

describe("fotoPerfil", () => {
  it("le pasa la petición al contenedor y devuelve lo suyo, incluido el 404 de «sin foto»", async () => {
    const m = await montar();
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    const r = await m.d.fotoPerfil(JSON.stringify({ para: "60261919" }));
    expect(r).toEqual({ status: 200, cuerpo: { ok: true, mime: "image/jpeg", base64: "QUJD" } });
    expect(m.d.llamadas.at(-1)).toMatchObject({ url: "http://contenedor/foto-perfil", metodo: "POST" });
    expect((await m.d.fotoPerfil(JSON.stringify({ para: "sin-foto" }))).status).toBe(404);
  });

  it("apagado, demasiado grande o con el contenedor caído: respuestas claras, sin lanzar", async () => {
    const apagado = await montar({ PUENTE_ACTIVO: "0" });
    expect((await apagado.d.fotoPerfil("{}")).status).toBe(503);
    const m = await montar();
    contenedor(m.d, "conectada");
    expect((await m.d.fotoPerfil("x".repeat(3000))).status).toBe(400);
    m.d.manejador = () => {
      throw new Error("no contesta");
    };
    expect((await m.d.fotoPerfil(JSON.stringify({ para: "60261919" }))).status).toBe(502);
  });

  it("no gasta los topes de envío (no escribe nada)", async () => {
    const m = await montar();
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    await m.d.fotoPerfil(JSON.stringify({ para: "60261919" }));
    expect(m.d.llamadas.filter((l: any) => l.url.endsWith("/enviar"))).toHaveLength(0);
  });
});

describe("enviar: ritmo y topes", () => {
  const cuerpo = (para = "60261919", chunks = ["Hola", "Sí hay"]) => JSON.stringify({ para, chunks });

  async function listo(env: Record<string, unknown> = {}) {
    const m = await montar(env);
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    return m;
  }

  it("envía y devuelve lo del contenedor; recuerda los ids enviados", async () => {
    const { d } = await listo();
    const r = await d.enviar(cuerpo());
    expect(r.status).toBe(200);
    expect(r.cuerpo).toMatchObject({ ok: true, ids: ["ID1", "ID2"] });
    expect(d.llamadas.at(-1)).toMatchObject({ url: "http://contenedor/enviar", metodo: "POST" });
    expect((await d.enviadosRecientes()).map((e: any) => e.id)).toEqual(["ID1", "ID2"]);
  });

  it("valida ANTES de despertar al contenedor", async () => {
    const { d } = await listo();
    const antes = d.llamadas.length;
    expect((await d.enviar("no es json")).status).toBe(400);
    expect((await d.enviar(JSON.stringify({ para: "120363025246125486@g.us", chunks: ["x"] }))).status).toBe(400);
    expect((await d.enviar(JSON.stringify({ para: "60261919", medios: [{ tipo: "imagen", url: "http://dcasapty.com/a.jpg" }] }))).status).toBe(422);
    expect((await d.enviar(JSON.stringify({ para: "60261919", medios: [{ tipo: "imagen", url: "https://evil.example.org/a.jpg" }] }))).status).toBe(422); // fuera de la lista de dominios
    expect(d.llamadas.length).toBe(antes);
  });

  it("tope por minuto: espera si falta poco, rechaza (429) si falta mucho", async () => {
    const { d } = await listo({ LIMITE_POR_MINUTO: "4" });
    expect((await d.enviar(cuerpo("60261919", ["a", "b", "c"]))).status).toBe(200);
    // Quedan 1 de 4: pedir 2 más no cabe; la espera (hasta que caduque el primero) es de 60 s > 20 s.
    const r = await d.enviar(cuerpo("60262020", ["d", "e"]));
    expect(r.status).toBe(429);
    expect(r.cuerpo).toMatchObject({ limite: "minuto" });
    expect((r.cuerpo as any).reintentar_en_s).toBeGreaterThan(0);

    // Si solo faltan unos segundos, ESPERA y envía.
    avanzar(45_000);
    const espera = d.enviar(cuerpo("60262020", ["d", "e"]));
    await vi.advanceTimersByTimeAsync(16_000);
    expect((await espera).status).toBe(200);
  });

  it("tope por día", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "5", LIMITE_POR_MINUTO: "60" });
    expect((await d.enviar(cuerpo("60261919", ["1", "2", "3"]))).status).toBe(200);
    avanzar(2 * MIN);
    expect((await d.enviar(cuerpo("60262020", ["4", "5"]))).status).toBe(200);
    avanzar(2 * MIN);
    const r = await d.enviar(cuerpo("60263030", ["6"]));
    expect(r.status).toBe(429);
    expect(r.cuerpo).toMatchObject({ limite: "dia" });
  });

  it("tope de personas nuevas por día (a quienes no nos han escrito antes); los que escribieron no cuentan", async () => {
    const { d } = await listo({ LIMITE_FRIOS_DIA: "2", LIMITE_POR_MINUTO: "60" });
    await d.marcarEntrante("50760269001"); // este sí nos escribió
    expect((await d.enviar(cuerpo("60269001", ["hola"]))).status).toBe(200);
    expect((await d.enviar(cuerpo("60269002", ["hola"]))).status).toBe(200);
    expect((await d.enviar(cuerpo("60269003", ["hola"]))).status).toBe(200);
    const r = await d.enviar(cuerpo("60269004", ["hola"]));
    expect(r.status).toBe(429);
    expect(r.cuerpo).toMatchObject({ limite: "frios" });
    // Seguirle escribiendo a uno de los dos primeros, sí.
    expect((await d.enviar(cuerpo("60269002", ["otra cosa"]))).status).toBe(200);
  });

  describe("«escribiendo…» (presencia)", () => {
    const presencia = (para: string, estado = "composing") => JSON.stringify({ para, estado });
    const aPresencia = (d: Do) => d.llamadas.filter((l: any) => l.url.endsWith("/presencia"));

    it("solo a quien nos escribió: a un «frío» jamás (y no cuesta ningún mensaje del cupo)", async () => {
      const { d } = await listo();
      expect(await d.presencia(presencia("60261919"))).toMatchObject({ status: 200, cuerpo: { ignorada: expect.stringContaining("no nos ha escrito") } });
      expect(aPresencia(d)).toHaveLength(0);
      await d.marcarEntrante("50760261919");
      expect(await d.presencia(presencia("60261919"))).toMatchObject({ status: 200, cuerpo: { ok: true } });
      expect(aPresencia(d)).toHaveLength(1);
      expect(JSON.parse(aPresencia(d)[0].cuerpo)).toEqual({ para: "60261919", estado: "composing" });
      expect((await d.estadoPublico() as any).cuotas.ultimas_24h).toBe(0);
    });

    it("si ya no se le podría contestar (tope del día), no hay «escribiendo»; el tope del minuto no lo frena", async () => {
      const { d } = await listo({ LIMITE_POR_DIA: "2", LIMITE_POR_MINUTO: "2" });
      await d.marcarEntrante("50760261919");
      await d.marcarEntrante("50760262020");
      expect((await d.enviar(cuerpo("60262020", ["1", "2"]))).status).toBe(200); // minuto y día llenos
      expect(await d.presencia(presencia("60261919"))).toMatchObject({ cuerpo: { ignorada: expect.stringContaining("día") } });
      expect(aPresencia(d)).toHaveLength(0);
      const { d: d2 } = await listo({ LIMITE_POR_MINUTO: "2" });
      await d2.marcarEntrante("50760261919");
      await d2.marcarEntrante("50760262020");
      expect((await d2.enviar(cuerpo("60262020", ["1", "2"]))).status).toBe(200); // solo el minuto lleno
      expect(await d2.presencia(presencia("60261919"))).toMatchObject({ cuerpo: { ok: true } });
      expect(aPresencia(d2)).toHaveLength(1);
    });

    it("«paused» pasa siempre; estado o destino inválido es 400; con el contenedor apagado, 409 sin encenderlo", async () => {
      const { d, ctx } = await listo();
      expect((await d.presencia(presencia("60261919", "paused"))).status).toBe(200);
      expect((await d.presencia(presencia("60261919", "bailando"))).status).toBe(400);
      expect((await d.presencia(presencia("120363025246125486@g.us", "paused"))).status).toBe(400);
      ctx.container.running = false;
      const arranques = d.arranques.length;
      expect((await d.presencia(presencia("60261919", "paused"))).status).toBe(409);
      expect(d.arranques.length).toBe(arranques);
    });
  });

  it("lo que no salió se devuelve al tope (un fallo del contenedor no gasta cuota)", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "3", LIMITE_POR_MINUTO: "60" });
    d.manejador = () => jsonResp({ ok: false, error: "No hay conexión con WhatsApp.", estado: "cerrada" }, 409);
    for (let i = 0; i < 5; i++) expect((await d.enviar(cuerpo("60261919", ["a", "b"]))).status).toBe(409);
    contenedor(d, "conectada");
    expect((await d.enviar(cuerpo("60261919", ["a", "b"]))).status).toBe(200); // la cuota sigue intacta
  });

  it("si salió una parte (502 parcial), solo cuenta lo que salió", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "4", LIMITE_POR_MINUTO: "60" });
    d.manejador = () => jsonResp({ ok: false, error: "socket cerrado", parcial: true, ids: ["X1"], enviados: { chunks: 1, medios: 0 } }, 502);
    expect((await d.enviar(cuerpo("60261919", ["a", "b", "c"]))).status).toBe(502);
    contenedor(d, "conectada");
    avanzar(2 * MIN);
    expect((await d.enviar(cuerpo("60261919", ["a", "b", "c"]))).status).toBe(200); // 1 + 3 = 4 ≤ 4
  });

  it("dos envíos a la vez no pasan los dos el mismo tope (se reserva antes de enviar)", async () => {
    const { d } = await listo({ LIMITE_POR_MINUTO: "3" });
    // El «contenedor» tarda un poco: sin la reserva previa, los dos verían el tope libre.
    d.manejador = async () => {
      await asentar();
      return jsonResp({ ok: true, ids: ["A", "B"], enviados: { chunks: 2, medios: 0 } });
    };
    const [a, b] = await Promise.all([d.enviar(cuerpo("60261919", ["1", "2"])), d.enviar(cuerpo("60262020", ["3", "4"]))]);
    expect([a.status, b.status]).toEqual([200, 429]); // 2 + 2 > 3: el segundo ve la reserva del primero
    expect(b.cuerpo).toMatchObject({ limite: "minuto" });
  });

  it("si el contenedor no contesta, 502 y la reserva se devuelve", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "2", LIMITE_POR_MINUTO: "60" });
    d.manejador = () => {
      throw new Error("conexión rota");
    };
    expect((await d.enviar(cuerpo("60261919", ["a", "b"]))).status).toBe(502);
    contenedor(d, "conectada");
    expect((await d.enviar(cuerpo("60261919", ["a", "b"]))).status).toBe(200);
  });
});

describe("estado público", () => {
  it("conectado, con sesión completa y sin ningún secreto", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    await d.kvSet("creds", JSON.stringify({ nextPreKeyId: 813, firstUnuploadedPreKeyId: 813, noiseKey: "SECRETO" }), "1");
    const e = await d.estadoPublico();
    expect(e).toMatchObject({
      ok: true,
      estado: "conectado",
      conectado: true,
      desconectado_min: null,
      activo: true,
      sesion: { vinculado: true, instalacionCompleta: true, siguiente: 813, sinSubir: 813 },
      copias: { r2: "apagada", guardadas: 0 },
      pendientes: 0,
    });
    const texto = JSON.stringify(e);
    for (const secreto of [TOKEN, CLAVE, "SECRETO", await derivarTokenContenedor(TOKEN)]) expect(texto).not.toContain(secreto);
  });

  it("muestra cuánto del ritmo permitido se está usando", async () => {
    const { d } = await montar({ LIMITE_POR_MINUTO: "10", LIMITE_FRIOS_DIA: "5" });
    contenedor(d, "conectada");
    await d.vigilar();
    await d.enviar(JSON.stringify({ para: "60261919", chunks: ["a", "b"] }));
    await d.enviar(JSON.stringify({ para: "60262020", chunks: ["c"] }));
    const e = await d.estadoPublico();
    expect(e.cuotas).toEqual({
      ultimo_minuto: 3,
      ultimas_24h: 3,
      personas_nuevas_24h: 2,
      limites: { por_minuto: 10, por_dia: 400, por_destinatario_hora: 30, personas_nuevas_por_dia: 5 },
    });
  });

  it("necesita QR", async () => {
    const { d } = await montar();
    contenedor(d, "esperando-qr");
    await d.vigilar();
    expect(await d.estadoPublico()).toMatchObject({ estado: "necesita_qr", conectado: false });
  });

  it("desconectado desde hace N minutos", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    contenedor(d, "cerrada");
    avanzar(MIN);
    await d.vigilar();
    avanzar(7 * MIN);
    const e = await d.estadoPublico();
    expect(e).toMatchObject({ estado: "desconectado", conectado: false, desconectado_min: 7 });
    expect(e.desconectado_desde).toBe(new Date(T0 + MIN).toISOString());
  });

  it("apagado: no despierta al contenedor", async () => {
    const { d } = await montar({ PUENTE_ACTIVO: "off" });
    const e = await d.estadoPublico();
    expect(e).toMatchObject({ estado: "apagado", conectado: false, activo: false });
    expect(d.llamadas).toHaveLength(0);
  });

  it("si el contenedor no contesta en 4 s, el estado igual responde con lo que tiene", async () => {
    const { d } = await montar();
    await d.kvGet("x"); // calienta el cifrador: así el tope de 4 s se arma sin esperas reales de por medio
    d.manejador = () => new Promise<Response>(() => {});
    const p = d.estadoPublico();
    await asentar();
    await vi.advanceTimersByTimeAsync(4100);
    const e = await p;
    expect(e.contenedor).toMatchObject({ error: expect.stringContaining("4 s") });
  });

  it("QR que tarda con una sesión ya guardada: «ocupado» (instalando lo recién escaneado), no «arrancando»", async () => {
    const { d } = await montar();
    contenedor(d, "cerrada");
    await d.vigilar(); // época 1
    await d.kvSet("creds", '{"me":{"id":"x"}}', "1");
    d.manejador = () => new Promise<Response>(() => {});
    const p = d.qr();
    await vi.advanceTimersByTimeAsync(4100);
    expect(await p).toEqual({ status: 202, cuerpo: { qr: null, estado: "ocupado" } });
  });

  it("QR: lo pasa tal cual; si tarda, devuelve 202 «arrancando»", async () => {
    const { d } = await montar();
    contenedor(d, "esperando-qr");
    expect(await d.qr()).toMatchObject({ status: 200, cuerpo: { qr: "data:image/png;base64,QQQ" } });
    d.manejador = () => new Promise<Response>(() => {});
    const p = d.qr();
    await vi.advanceTimersByTimeAsync(4100);
    expect(await p).toEqual({ status: 202, cuerpo: { qr: null, estado: "arrancando" } });
  });

  it("desvincular: si el contenedor no termina a tiempo, 504 claro (no deja colgada la pantalla)", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    d.manejador = () => new Promise<Response>(() => {});
    const p = d.desvincular();
    await vi.advanceTimersByTimeAsync(20_100);
    expect((await p).status).toBe(504);
  });

  it("sesión nueva (al desvincular): borra TODO lo de la identidad vieja con copia antes; solo el escritor vigente", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar(); // época 1
    await d.kvLote({ escribir: { creds: '{"me":{"id":"x"}}', "pre-key-1": "a", "pre-key-2": "b", "session-50760261919.0": "s" } }, "1");
    expect(await d.sesionNueva("0")).toMatchObject({ ok: false, status: 409 }); // un zombi no borra nada
    expect(await d.kvGet("creds")).not.toBe(null);
    const r = await d.sesionNueva("1");
    expect(r).toMatchObject({ ok: true, borradas: 4 });
    expect((r as any).copia).toBeTruthy();
    for (const k of ["creds", "pre-key-1", "session-50760261919.0"]) expect(await d.kvGet(k)).toBe(null);
    expect((await d.listarCopias())[0]).toMatchObject({ filas: 4 }); // se puede volver atrás (/api/restaurar)
    expect(await d.sesionNueva("1")).toMatchObject({ ok: true, borradas: 0, copia: null }); // vacía: sin copia
  });

  it("sesión nueva: el respaldo de la poda (pre-keys de la identidad vieja) también se va", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar();
    await d.kvLote({ escribir: Object.fromEntries(Array.from({ length: 1100 }, (_, i) => [`pre-key-${i}`, "x"])) }, "1");
    await d.podar();
    await d.sesionNueva("1");
    expect(await d.deshacerPoda()).toMatchObject({ restauradas: 0 });
  });

  it("desvincular pide al contenedor cerrar la sesión", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    expect(await d.desvincular()).toEqual({ status: 200, cuerpo: { ok: true } });
    expect(d.llamadas.at(-1).url).toBe("http://contenedor/logout");
  });
});

describe("mantenimiento", () => {
  it("podar y recifrar", async () => {
    const { d } = await montar();
    contenedor(d);
    await d.vigilar();
    await d.kvLote({ escribir: Object.fromEntries(Array.from({ length: 1100 }, (_, i) => [`pre-key-${i}`, "x"])) }, "1");
    expect(await d.podar()).toMatchObject({ borradas: 100, conservadas: 1000, respaldo: { llaves: 100 } });
    expect((await d.diario()).ultimaPoda).toMatchObject({ borradas: 100, motivo: "manual" });
    // y se puede deshacer: vuelven las 100
    expect(await d.deshacerPoda()).toMatchObject({ restauradas: 100 });
    expect(await d.recifrar()).toMatchObject({ recifradas: 0 });
  });

  it("el diario nuevo trae los campos esperados", () => {
    expect(Object.keys(diarioNuevo()).sort()).toEqual(
      expect.arrayContaining(["avisoActivo", "desconectadoSeguidos", "sinConexionDesde", "ultimaConexionVista", "ultimoLatidoEn"]),
    );
  });
});

// ── «Conectado pero sordo» (2026-12-10) ──────────────────────────────────────────────────────────────────────────

describe("un solo arranque a la vez: la época del contenedor es SIEMPRE la vigente", () => {
  it("dos pedidos casi juntos con el contenedor apagado (uno arranca por la librería): UN arranque, y sus escrituras pasan", async () => {
    const { d, ctx } = await montar();
    d.imitarLibreria = true; // containerFetch arranca solo, como la librería real
    contenedor(d, "conectada");
    // El QR va directo a containerFetch (lo arranca la librería); la foto pasa por #arrancar (sube la época).
    const [foto, qr] = await Promise.all([d.fotoPerfil(JSON.stringify({ para: "60261919" })), d.qr()]);
    expect(foto.status).toBe(200);
    expect(qr.status).toBe(200);
    expect(d.arranques).toHaveLength(1);
    const delContenedor = d.arranques[0].envVars.PUENTE_EPOCA;
    expect(Number(delContenedor)).toBeGreaterThanOrEqual(1); // hubo época nueva
    expect(delContenedor).toBe(String(ctx.storage.kv.get("epoca"))); // y es la que el Durable Object reconoce
    expect(await d.kvSet("creds", "{}", delContenedor)).toEqual({ ok: true });
  });

  it("dos arranques pedidos por el Durable Object a la vez (vigilancia y envío): uno solo, con una sola época nueva", async () => {
    const { d, ctx } = await montar();
    d.imitarLibreria = true;
    contenedor(d, "conectada");
    await Promise.all([d.vigilar(), d.fotoPerfil(JSON.stringify({ para: "60261919" })), d.fotoPerfil(JSON.stringify({ para: "60262020" }))]);
    expect(d.arranques.map((a: any) => a.envVars.PUENTE_EPOCA)).toEqual(["1"]);
    expect(ctx.storage.kv.get("epoca")).toBe(1);
    expect((await d.diario()).arranquesContenedor).toBe(1);
  });

  it("un reinicio a propósito espera al arranque en curso y hace el suyo: el último contenedor tiene la última época", async () => {
    const { d, ctx } = await montar();
    d.imitarLibreria = true;
    contenedor(d, "conectada");
    await Promise.all([d.fotoPerfil(JSON.stringify({ para: "60261919" })), d.matar()]);
    const epocas = d.arranques.map((a: any) => a.envVars.PUENTE_EPOCA);
    expect(ctx.container.running).toBe(true);
    expect(epocas.at(-1)).toBe(String(ctx.storage.kv.get("epoca")));
    expect(await d.kvSet("creds", "{}", epocas.at(-1))).toEqual({ ok: true });
  });

  it("apagado: la librería no puede arrancarlo por su cuenta (containerFetch contesta 500, no enciende nada)", async () => {
    const { d } = await montar({ PUENTE_ACTIVO: "off" });
    d.imitarLibreria = true;
    const r = await d.containerFetch("http://contenedor/estado");
    expect(r.status).toBe(500);
    expect(d.arranques).toHaveLength(0);
  });
});

describe("salidas propias del contenedor (contenedor/lib/salida.mjs)", () => {
  it("75: se cuenta aparte, con palabras; la vigilancia lo levanta con época nueva y la sesión intacta (sin QR)", async () => {
    const { d, ctx } = await montar();
    contenedor(d);
    await d.vigilar(); // época 1
    await d.kvSet("creds", '{"me":{"id":"x"}}', "1");
    const programadas = d.programadas.length;
    ctx.container.running = false;
    await d.onStop({ exitCode: 75, reason: "exit" });
    expect(d.programadas.length).toBe(programadas); // onStop no programa nada: el único dueño de la cadena es vigilar()
    const diario = await d.diario();
    expect(diario.salidasPropias).toBe(1);
    expect(diario.ultimaSalidaPropia).toMatchObject({ codigo: 75 });
    expect(diario.ultimaSalida).toContain("la sesión no se pudo guardar");
    await d.vigilar();
    expect(d.arranques.map((a: any) => a.envVars.PUENTE_EPOCA)).toEqual(["1", "2"]);
    expect(await d.kvGet("creds")).toBe('{"me":{"id":"x"}}');
    const e: any = await d.estadoPublico();
    expect(e.latido).toMatchObject({ salidasPropias: 1, ultimaSalidaPropia: { codigo: 75 } });
  });

  it("76 (memoria) también; un 137 no es salida propia", async () => {
    const { d, ctx } = await montar();
    contenedor(d);
    await d.vigilar();
    ctx.container.running = false;
    await d.onStop({ exitCode: 137, reason: "runtime_signal" });
    expect((await d.diario()).salidasPropias).toBe(0);
    await d.onStop({ exitCode: 76, reason: "exit" });
    expect(await d.diario()).toMatchObject({ salidasPropias: 1, ultimaSalidaPropia: { codigo: 76 } });
    expect((await d.diario()).ultimaSalida).toContain("memoria alta");
  });
});

describe("detector de «conectado pero sordo» (src/sordera.ts)", () => {
  const conAvisos = { TELEGRAM_BOT_TOKEN_JUAN: "123456:token-falso-de-prueba", ALERTA_TELEGRAM_CHAT: "-100777" };
  const avisos = () =>
    telegram.mock.calls.filter((c: any[]) => String(c[0]).startsWith("https://api.telegram.org/")).map((c: any[]) => JSON.parse(String(c[1].body)).text as string);

  it("a las 3 de la mañana: reinicia una vez y avisa; si sigue sordo pide el QR (sin reiniciar más); al volver, lo dice", async () => {
    vi.setSystemTime(Date.UTC(2026, 9, 10, 8, 0, 0)); // 3:00 a. m. en Panamá: fuera de horario
    const { d, ctx } = await montar(conAvisos);
    contenedor(d, "conectada");
    await d.vigilar(); // época 1, conectado
    expect(await d.anotarIlegibles(5, "1")).toEqual({ ok: true });
    await d.vigilar();
    expect(d.arranques.map((a: any) => a.envVars.PUENTE_EPOCA)).toEqual(["1", "2"]); // reinicio con época nueva
    expect(avisos()).toHaveLength(1);
    expect(avisos()[0]).toContain("NO puede abrir los mensajes");
    expect((await d.diario()).sordera).toMatchObject({ reinicios: 1 });

    avanzar(2 * MIN);
    await d.anotarIlegibles(6, String(ctx.storage.kv.get("epoca")));
    await d.vigilar();
    expect(d.arranques).toHaveLength(2); // no reinicia otra vez: sería un bucle
    expect(avisos()).toHaveLength(2);
    expect(avisos()[1]).toContain("Hace falta vincular con QR de nuevo");
    const e: any = await d.estadoPublico();
    // lo que se MUESTRA es la ventana entera (10 min): los 5 de antes del reinicio y los 6 de después
    expect(e.lectura).toMatchObject({ ilegibles: 11, legibles: 0, reinicios_por_sordera: 1, pide_qr: true, umbral: { ilegibles: 5, minutos: 10 } });

    avanzar(3 * MIN);
    await d.anotarIlegibles(5, String(ctx.storage.kv.get("epoca")));
    await d.vigilar();
    expect(avisos()).toHaveLength(2); // dentro del reaviso: no insiste

    avanzar(15 * MIN); // un rato entero sin ilegibles
    await d.vigilar();
    expect(avisos()).toHaveLength(3);
    expect(avisos()[2]).toContain("volvió a leer");
    expect((await d.diario()).sordera).toMatchObject({ reinicioEn: null, avisoQrEn: null, reinicios: 1 });
  });

  it("si llegan más mensajes legibles que ilegibles, no es sordera (una clienta con el teléfono nuevo)", async () => {
    const { d } = await montar(conAvisos);
    contenedor(d, "conectada");
    await d.vigilar();
    for (let i = 0; i < 6; i++) await d.marcarEntrante(`5076026191${i}`);
    await d.anotarIlegibles(5, "1");
    await d.vigilar();
    expect(d.arranques).toHaveLength(1);
    expect(avisos()).toHaveLength(0);
  });

  it("menos del umbral tampoco", async () => {
    const { d } = await montar(conAvisos);
    contenedor(d, "conectada");
    await d.vigilar();
    await d.anotarIlegibles(4, "1");
    await d.vigilar();
    expect(d.arranques).toHaveLength(1);
  });

  it("la cuenta de un contenedor con la época vieja no se anota (409)", async () => {
    const { d } = await montar();
    contenedor(d, "conectada");
    await d.vigilar();
    expect(await d.anotarIlegibles(50, "0")).toMatchObject({ ok: false, status: 409 });
    expect(((await d.estadoPublico()) as any).lectura.ilegibles).toBe(0);
  });

  it("SORDERA_ILEGIBLES y SORDERA_MINUTOS se leen de las variables", async () => {
    const { d } = await montar({ SORDERA_ILEGIBLES: "3", SORDERA_MINUTOS: "20" });
    contenedor(d, "conectada");
    await d.vigilar();
    await d.anotarIlegibles(3, "1");
    await d.vigilar();
    expect(d.arranques).toHaveLength(2);
    expect(((await d.estadoPublico()) as any).lectura.umbral).toEqual({ ilegibles: 3, minutos: 20 });
  });
});

describe("pendientes que no entran nunca se apartan (no tapan la cola)", () => {
  function juanQueRechaza(malo: string) {
    const recibidos: string[] = [];
    return {
      recibidos,
      fetch: vi.fn(async (r: Request) => {
        const t = await r.text();
        recibidos.push(t);
        return new Response("{}", { status: t.includes(malo) ? 500 : 200 });
      }),
    };
  }

  it(`uno que falla ${PENDIENTE_INTENTOS_MAX} veces mientras otro sí entra se aparta; el de detrás llega`, async () => {
    const juan = juanQueRechaza('"A"');
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A"}');
    await d.encolarPendiente('{"id_mensaje":"B"}');
    for (let i = 0; i < PENDIENTE_INTENTOS_MAX; i++) {
      await vigilarAvanzando(d);
      avanzar(11 * MIN); // más que la espera más larga entre intentos
    }
    expect(juan.recibidos).toContain('{"id_mensaje":"B"}');
    const e: any = await d.estadoPublico();
    expect(e.pendientes).toBe(0);
    expect(e.pendientes_apartados).toBe(1);
  });

  it("con Juan caído no se aparta nada (no es culpa del mensaje)", async () => {
    const juan = juanFalso(503);
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A"}');
    await d.encolarPendiente('{"id_mensaje":"B"}');
    for (let i = 0; i < PENDIENTE_INTENTOS_MAX + 2; i++) {
      await vigilarAvanzando(d);
      avanzar(11 * MIN);
    }
    const e: any = await d.estadoPublico();
    expect(e.pendientes).toBe(2);
    expect(e.pendientes_apartados).toBe(0);
  });

  it("reintentar a mano: el apartado vuelve a la cola, la próxima vigilancia se lo entrega a Juan y repetirlo no hace nada", async () => {
    const juan = juanQueRechaza('"A"');
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A","de":"50760001111","texto":"dato de clienta"}');
    await d.encolarPendiente('{"id_mensaje":"B"}');
    for (let i = 0; i < PENDIENTE_INTENTOS_MAX; i++) {
      await vigilarAvanzando(d);
      avanzar(11 * MIN);
    }
    expect(((await d.estadoPublico()) as any).pendientes_apartados).toBe(1);

    // Lo que se puede ver: id, cuánto hace e intentos. Nada del mensaje ni del número.
    const lista = await d.apartados();
    expect(lista).toHaveLength(1);
    expect(lista[0]).toMatchObject({ intentos: PENDIENTE_INTENTOS_MAX, vencido: false });
    expect(JSON.stringify(lista)).not.toMatch(/dato de clienta|50760001111|id_mensaje/);

    // Juan ya lo acepta (se arregló lo que fallaba): a mano vuelve a la cola…
    juan.fetch.mockImplementation(async (r: Request) => {
      juan.recibidos.push(await r.text());
      return new Response("{}", { status: 200 });
    });
    const r = await d.reintentarApartados();
    expect(r).toMatchObject({ devueltos: 1, vencidos: 0, sin_lugar: 0, quedan_apartados: 0, pendientes: 1 });
    expect(r.mensaje).toContain("menos de un minuto");
    expect(JSON.stringify(r)).not.toMatch(/dato de clienta|50760001111/);
    // …y la próxima vigilancia se lo entrega, sin esperar la espera creciente que traía.
    juan.recibidos.length = 0;
    await vigilarAvanzando(d);
    expect(juan.recibidos).toEqual(['{"id_mensaje":"A","de":"50760001111","texto":"dato de clienta"}']);
    const e: any = await d.estadoPublico();
    expect([e.pendientes, e.pendientes_apartados]).toEqual([0, 0]);

    // Idempotente.
    expect(await d.reintentarApartados()).toMatchObject({ devueltos: 0, quedan_apartados: 0, mensaje: "No había mensajes apartados que reintentar." });
  });

  it("reintentar a mano nunca escribe el mensaje ni el número en los registros", async () => {
    const juan = juanQueRechaza('"A"');
    const { d } = await montar({ JUAN: juan });
    contenedor(d);
    await d.encolarPendiente('{"id_mensaje":"A","de":"50760001111","texto":"dato de clienta"}');
    await d.encolarPendiente('{"id_mensaje":"B"}');
    for (let i = 0; i < PENDIENTE_INTENTOS_MAX; i++) {
      await vigilarAvanzando(d);
      avanzar(11 * MIN);
    }
    await d.reintentarApartados();
    const registros = [...(console.log as any).mock.calls, ...(console.error as any).mock.calls].flat().map(String).join("\n");
    expect(registros).toContain("devuelto(s) a la cola a mano");
    expect(registros).not.toMatch(/dato de clienta|50760001111/);
  });
});

describe("enviar: id_envio y envío dudoso", () => {
  const conId = (id: string, para = "60261919", chunks = ["a", "b"]) => JSON.stringify({ para, chunks, id_envio: id });
  const aEnviar = (d: Do) => d.llamadas.filter((l: any) => l.url.endsWith("/enviar"));
  async function listo(env: Record<string, unknown> = {}) {
    const m = await montar(env);
    contenedor(m.d, "conectada");
    await m.d.vigilar();
    return m;
  }

  it("el mismo id_envio otra vez devuelve el primer resultado sin reenviar ni gastar cupo", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "2", LIMITE_POR_MINUTO: "60" });
    const a = await d.enviar(conId("turno-1-0-0"));
    const b = await d.enviar(conId("turno-1-0-0"));
    expect(a.status).toBe(200);
    expect(b).toEqual({ status: 200, cuerpo: { ...(a.cuerpo as object), repetido: true } });
    expect(aEnviar(d)).toHaveLength(1);
    expect(((await d.estadoPublico()) as any).cuotas.ultimas_24h).toBe(2);
  });

  it("dos a la vez con el mismo id: solo uno llega al contenedor", async () => {
    const { d } = await listo();
    d.manejador = async () => {
      await asentar();
      return jsonResp({ ok: true, ids: ["A", "B"], enviados: { chunks: 2, medios: 0 } });
    };
    const [a, b] = await Promise.all([d.enviar(conId("doble")), d.enviar(conId("doble"))]);
    expect(aEnviar(d)).toHaveLength(1);
    expect([a.status, b.status]).toEqual([200, 200]);
    expect((b.cuerpo as any).repetido).toBe(true);
  });

  it("lo que seguro no salió (sin conexión, tope) no se recuerda: el mismo id se puede reintentar", async () => {
    const { d } = await listo();
    d.manejador = () => jsonResp({ error: "No hay conexión con WhatsApp.", estado: "cerrada" }, 409);
    expect((await d.enviar(conId("reintento"))).status).toBe(409);
    contenedor(d, "conectada");
    const r = await d.enviar(conId("reintento"));
    expect(r.status).toBe(200);
    expect((r.cuerpo as any).repetido).toBeUndefined();
  });

  it("pasados 15 min, el mismo id es otro pedido", async () => {
    const { d } = await listo();
    await d.enviar(conId("viejo"));
    avanzar(16 * MIN);
    await d.enviar(conId("viejo"));
    expect(aEnviar(d)).toHaveLength(2);
  });

  it("envío dudoso del contenedor: pasa tal cual (Juan no repite), cuenta en los topes, anota su id y se recuerda", async () => {
    const { d } = await listo({ LIMITE_POR_DIA: "2", LIMITE_POR_MINUTO: "60" });
    d.manejador = () =>
      jsonResp({ ok: false, dudoso: true, id_dudoso: "D1", error: "kvLote → 503", ids: [], enviados: { chunks: 0, medios: 0 }, parcial: false }, 502);
    const r = await d.enviar(conId("dudoso"));
    expect(r).toMatchObject({ status: 502, cuerpo: { dudoso: true, id_dudoso: "D1" } });
    expect((await d.enviadosRecientes()).map((e: any) => e.id)).toContain("D1"); // su eco no se toma por la vendedora
    contenedor(d, "conectada");
    expect((await d.enviar(conId("dudoso"))).cuerpo).toMatchObject({ dudoso: true, repetido: true });
    // 1 (el dudoso) + 2 > 2: el dudoso cuenta como enviado
    expect((await d.enviar(conId("otro", "60262020"))).status).toBe(429);
  });

  it("si el contenedor se corta a mitad: 502 dudoso; si ni arrancó: 503, que sí se puede reintentar", async () => {
    const { d, ctx } = await listo();
    d.manejador = () => {
      throw new Error("conexión rota");
    };
    expect(await d.enviar(conId("corte"))).toMatchObject({ status: 502, cuerpo: { dudoso: true } });
    ctx.container.running = false;
    d.fallarArranque = true;
    expect(await d.enviar(conId("sin-arrancar"))).toMatchObject({ status: 503, cuerpo: { reintentar_en_s: 30 } });
    expect(aEnviar(d)).toHaveLength(1);
  });

  it("un id_envio con forma rara es 400", async () => {
    const { d } = await listo();
    expect((await d.enviar(conId("con espacios"))).status).toBe(400);
  });
});
