import { describe, expect, it, vi } from "vitest";

import {
  CRON_HORARIO,
  CRON_RESPALDO,
  PAUSA_ALERTA_MS,
  PAUSA_REARRANQUE_MS,
  autorizado,
  avisarTelegram,
  canalTelegram,
  colaDeSalida,
  debeAvisar,
  debeRearrancar,
  handleRequest,
  mensajeDeArranqueFallido,
  mensajeDeParada,
  mismoSecreto,
  politicaDeSueno,
  respuestaArrancando,
  secretosFaltantes,
  servirConArranque,
  tareaDelCron,
  variablesDelContenedor,
  type ResultadoRespaldo,
  type SaludContenedor,
} from "../src/handler";
import { route } from "../src/routing";
// Vite entrega el archivo como texto (ver test/raw.d.ts).
import wranglerJsonc from "../wrangler.jsonc?raw";
import negocioEnv from "../../docker/negocio.env?raw";
import dockerfile from "../../docker/Dockerfile?raw";
import entrypoint from "../../docker/entrypoint.sh?raw";

/** La identidad del negocio: viaja en la imagen (docker/negocio.env), nunca en el entorno del Worker. */
const IDENTIDAD_DEL_NEGOCIO = ["DCASA_COBRA_ITBMS", "DCASA_TIENDA_FISICA", "DCASA_CONOCIMIENTO_INICIAL"] as const;

const TOKEN = "t".repeat(40);
const SECRETOS = {
  ADMIN_PASSWORD: "clave-admin",
  R2_ENDPOINT: "https://cuenta.r2.cloudflarestorage.com",
  R2_BUCKET: "dcasa-respaldos",
  R2_ACCESS_KEY_ID: "id",
  R2_SECRET_ACCESS_KEY: "secreto",
  PGBACKREST_CIPHER_PASS: "cifrado",
};

/** Lee wrangler.jsonc quitando comentarios (respeta las cadenas, p. ej. URLs con //). */
function leerWrangler(): Record<string, any> {
  const texto = wranglerJsonc;
  let salida = "";
  let enCadena = false;
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i];
    if (enCadena) {
      salida += c;
      if (c === "\\") salida += texto[++i];
      else if (c === '"') enCadena = false;
    } else if (c === '"') {
      enCadena = true;
      salida += c;
    } else if (c === "/" && texto[i + 1] === "/") {
      while (i < texto.length && texto[i] !== "\n") i++;
      salida += "\n";
    } else {
      salida += c;
    }
  }
  return JSON.parse(salida.replace(/,(\s*[}\]])/g, "$1"));
}

describe("503 amable mientras Odoo arranca o restaura (I-07)", () => {
  it("al navegador le da una página que se recarga sola, con Retry-After y sin caché", async () => {
    const res = respuestaArrancando(new Request("https://dcasapty.com/shop", { headers: { Accept: "text/html" } }));
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("15");
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(res.headers.get("X-Content-Type-Options")).toBe("nosniff");
    const html = await res.text();
    expect(html).toContain('http-equiv="refresh" content="15"');
    expect(html).toContain("Escríbenos por WhatsApp");
    // La empresa y su WhatsApp (Baby Caleb, 2026-11-18): nada de la tienda de origen.
    expect(html).toContain("<title>Baby Caleb · Un momento</title>");
    expect(html).toContain('href="https://wa.me/50767575065"');
    expect(html).not.toMatch(/D'CASA|60261919/);
    expect(html).not.toMatch(/gradient/i);
    // Marca Baby Caleb (docs/MARCA_BABY_CALEB.md, 2026-11-19): crema, letra navy, botón naranja con letra navy; nada del
    // azul, del amarillo ni de las letras de D'CASA.
    expect(html).toContain("background:#F9F6ED");
    expect(html).toMatch(/background:#EE924A;color:#1B3246/);
    expect(html).not.toMatch(/1340B1|FED00F|0B2160|Anton|Oswald|uppercase/i);
  });

  it("a Brian, Telegram o un POST le da texto plano", async () => {
    const res = respuestaArrancando(new Request("https://dcasapty.com/brian/mcp", { method: "POST", body: "{}" }));
    expect(res.status).toBe(503);
    expect(res.headers.get("Content-Type")).toContain("text/plain");
    expect(res.headers.get("Retry-After")).toBe("15");
    expect(await res.text()).toBe("Baby Caleb está arrancando. Vuelve a intentar en 15 segundos.\n");
  });

  it("si Odoo está listo reenvía sin arrancar nada", async () => {
    const arrancar = vi.fn(async () => {});
    const res = await servirConArranque(new Request("https://dcasapty.com/"), {
      listo: async () => true,
      arrancar,
      reenviar: async () => new Response("odoo"),
    });
    expect(await res.text()).toBe("odoo");
    expect(arrancar).not.toHaveBeenCalled();
  });

  it("si arranca rápido, la visita espera y recibe la página", async () => {
    const res = await servirConArranque(new Request("https://dcasapty.com/"), {
      listo: async () => false,
      arrancar: async () => {},
      reenviar: async () => new Response("odoo"),
    });
    expect(await res.text()).toBe("odoo");
  });

  it("si la restauración tarda, responde 503 sin esperar de más y sin reenviar", async () => {
    const reenviar = vi.fn();
    const arrancar = vi.fn(() => new Promise<void>(() => {})); // restaurando desde R2…
    const res = await servirConArranque(
      new Request("https://dcasapty.com/", { headers: { Accept: "text/html" } }),
      { listo: async () => false, arrancar, reenviar, esperar: async () => {} },
    );
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("15");
    expect(arrancar).toHaveBeenCalledOnce();
    expect(reenviar).not.toHaveBeenCalled();
  });

  it("si el arranque falla, también es 503 amable (no 500)", async () => {
    const res = await servirConArranque(new Request("https://dcasapty.com/"), {
      listo: async () => false,
      arrancar: async () => {
        throw new Error("pgbackrest restore falló");
      },
      reenviar: vi.fn(),
      esperar: () => new Promise(() => {}),
    });
    expect(res.status).toBe(503);
  });

  it("sin secretos de R2 no enciende el contenedor (no crearía una base vacía)", async () => {
    const arrancar = vi.fn(async () => {});
    const errores = vi.spyOn(console, "error").mockImplementation(() => {});
    const res = await servirConArranque(new Request("https://dcasapty.com/"), {
      listo: async () => false,
      arrancar,
      reenviar: vi.fn(),
      faltantes: () => secretosFaltantes({ ADMIN_PASSWORD: "x" }),
    });
    errores.mockRestore();
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("60");
    expect(arrancar).not.toHaveBeenCalled();
  });

  it("si el Durable Object falla al reenviar, el borde responde 503 amable", async () => {
    const errores = vi.spyOn(console, "error").mockImplementation(() => {});
    const res = await handleRequest(new Request("https://dcasapty.com/shop"), {
      forward: async () => {
        throw new Error("Durable Object reset because its code was updated");
      },
    });
    errores.mockRestore();
    expect(res.status).toBe(503);
    expect(res.headers.get("Retry-After")).toBe("15");
  });
});

describe("/__edge/health combinado con la salud de Odoo", () => {
  const pedir = (salud: () => Promise<SaludContenedor>) => {
    const forward = vi.fn();
    return { forward, res: handleRequest(new Request("https://dcasapty.com/__edge/health"), { forward, salud }) };
  };

  it("200 solo si /dcasa/salud responde bien", async () => {
    const { forward, res } = pedir(async () => ({ contenedor: "healthy", odoo: { status: 200, cuerpo: '{"base":"ok"}' } }));
    const r = await res;
    expect(r.status).toBe(200);
    expect(r.headers.get("Cache-Control")).toBe("no-store");
    expect(await r.json()).toMatchObject({ borde: "ok", odoo: "ok", contenedor: "healthy", salud_http: 200 });
    expect(forward).not.toHaveBeenCalled();
  });

  it("503 si la base falla aunque Odoo responda", async () => {
    const r = await pedir(async () => ({ contenedor: "healthy", odoo: { status: 503 } })).res;
    expect(r.status).toBe(503);
    expect(await r.json()).toMatchObject({ odoo: "error", salud_http: 503 });
  });

  it("apagado o arrancando: lo dice sin despertarlo", async () => {
    const apagado = await pedir(async () => ({ contenedor: "stopped" })).res;
    expect(apagado.status).toBe(503);
    expect(apagado.headers.get("Retry-After")).toBe("15");
    expect(await apagado.json()).toMatchObject({ odoo: "detenido" });
    const arrancando = await pedir(async () => ({ contenedor: "running" })).res;
    expect(await arrancando.json()).toMatchObject({ odoo: "arrancando" });
  });

  it("timeout de /dcasa/salud o Durable Object caído = error", async () => {
    const timeout = await pedir(async () => ({ contenedor: "healthy", odoo: { error: "TimeoutError" } })).res;
    expect(await timeout.json()).toMatchObject({ odoo: "error", detalle: "TimeoutError" });
    const caido = await pedir(async () => {
      throw new Error("DO caído");
    }).res;
    expect(caido.status).toBe(503);
  });

  it("avisa qué secretos faltan", async () => {
    const r = await pedir(async () => ({ contenedor: "stopped", faltan: ["R2_ENDPOINT"] })).res;
    expect(await r.json()).toMatchObject({ odoo: "sin_configurar", faltan: ["R2_ENDPOINT"] });
  });
});

describe("respaldo diario (cron) y a mano (token)", () => {
  const ok: ResultadoRespaldo = { estado: "ok", codigo: 0, duracionMs: 1000 };
  const pedir = (init: RequestInit, token: string | undefined, resultado = ok) => {
    const respaldar = vi.fn(async () => resultado);
    const forward = vi.fn();
    const res = handleRequest(new Request("https://dcasapty.com/__edge/respaldo", init), {
      forward,
      respaldo: { token, respaldar },
    });
    return { res, respaldar, forward };
  };
  const conToken = (t = TOKEN): RequestInit => ({ method: "POST", headers: { Authorization: `Bearer ${t}` } });

  it("el cron diario de madrugada lanza el respaldo; el horario solo despierta", () => {
    expect(tareaDelCron(CRON_RESPALDO)).toBe("respaldo");
    expect(tareaDelCron(CRON_HORARIO)).toBe("despertar");
    expect(tareaDelCron("*/10 * * * *")).toBe("despertar");
    // 08:17 UTC = 03:17 en Panamá (UTC-5, sin horario de verano).
    expect(CRON_RESPALDO).toBe("17 8 * * *");
  });

  it("con el token correcto respalda y devuelve el resultado", async () => {
    const { res, respaldar, forward } = pedir(conToken(), TOKEN);
    const r = await res;
    expect(r.status).toBe(200);
    expect(await r.json()).toEqual(ok);
    expect(respaldar).toHaveBeenCalledOnce();
    expect(forward).not.toHaveBeenCalled();
  });

  it("token equivocado o ausente: 401 sin respaldar", async () => {
    for (const init of [conToken("x".repeat(40)), { method: "POST" }]) {
      const { res, respaldar } = pedir(init, TOKEN);
      expect((await res).status).toBe(401);
      expect(respaldar).not.toHaveBeenCalled();
    }
  });

  it("sin RESPALDO_TOKEN (o uno corto) la ruta no existe y nunca llega a Odoo", async () => {
    for (const token of [undefined, "corto"]) {
      const { res, respaldar, forward } = pedir(conToken("corto"), token);
      expect((await res).status).toBe(404);
      expect(respaldar).not.toHaveBeenCalled();
      expect(forward).not.toHaveBeenCalled();
    }
  });

  it("solo POST", async () => {
    const { res } = pedir({ method: "GET", headers: { Authorization: `Bearer ${TOKEN}` } }, TOKEN);
    expect((await res).status).toBe(405);
  });

  it("fallo → 500, en curso → 409, Odoo apagado → 503", async () => {
    expect((await pedir(conToken(), TOKEN, { estado: "fallo", codigo: 1 }).res).status).toBe(500);
    expect((await pedir(conToken(), TOKEN, { estado: "en_curso" }).res).status).toBe(409);
    expect((await pedir(conToken(), TOKEN, { estado: "omitido" }).res).status).toBe(503);
  });

  it("autorizado compara en tiempo constante y exige Bearer", () => {
    expect(mismoSecreto("abc", "abc")).toBe(true);
    expect(mismoSecreto("abc", "abd")).toBe(false);
    expect(mismoSecreto("abc", "abcd")).toBe(false);
    expect(autorizado(`bearer ${TOKEN}`, TOKEN)).toBe(true);
    expect(autorizado(TOKEN, TOKEN)).toBe(false);
    expect(autorizado(`Bearer ${TOKEN}`, undefined)).toBe(false);
  });

  it("la salida del script se recorta por el final", () => {
    expect(colaDeSalida("corto")).toBe("corto");
    const largo = "a".repeat(3000) + "FIN";
    expect(colaDeSalida(largo).endsWith("FIN")).toBe(true);
    expect(colaDeSalida(largo).length).toBe(2001);
  });

  it("/__edge/* es del borde: rutas desconocidas no van a Odoo", async () => {
    expect(route(new URL("https://dcasapty.com/__edge/respaldo"), "POST")).toEqual({ kind: "respaldo" });
    expect(route(new URL("https://dcasapty.com/__edge/otra"), "GET")).toEqual({ kind: "blocked" });
    expect(route(new URL("https://dcasapty.com/%5F%5Fedge/otra"), "GET")).toEqual({ kind: "blocked" });
  });
});

describe("contenedor único con PostgreSQL local", () => {
  it("pasa R2 y cifrado al contenedor, y ya no pasa nada de Neon", () => {
    const vars = variablesDelContenedor({
      ...SECRETOS,
      DB_HOST: "algo.neon.tech",
      DB_PASSWORD: "x",
      RESPALDO_TOKEN: TOKEN,
      DCASA_PIN_PEPPER: "pimienta",
      BRIAN_API_KEY: "",
      RESEND_API_KEY: "",
    });
    expect(vars).toMatchObject({ ...SECRETOS, DCASA_PIN_PEPPER: "pimienta", APP_VERSION: "dev", DCASA_ENTORNO: "produccion" });
    for (const nombre of ["DB_HOST", "DB_PASSWORD", "DB_SSLMODE", "RESPALDO_TOKEN", "BRIAN_API_KEY", "RESEND_API_KEY"]) {
      expect(vars).not.toHaveProperty(nombre);
    }
    expect(variablesDelContenedor({ DCASA_ENTORNO: "staging" }).DCASA_ENTORNO).toBe("staging");
    expect(variablesDelContenedor({ DCASA_ADJUNTOS: "db" }).DCASA_ADJUNTOS).toBe("db");
    expect(variablesDelContenedor({})).not.toHaveProperty("DCASA_ADJUNTOS");
    expect(variablesDelContenedor({ DCASA_STOCK_PRUEBA: "10" }).DCASA_STOCK_PRUEBA).toBe("10");
    // La identidad del negocio (ITBMS, tienda física, conocimiento inicial) la trae la imagen (docker/negocio.env):
    // aunque alguien la pegue en el panel, el Worker no la pasa (y el arranque la ignoraría: manda la imagen).
    const negocio = variablesDelContenedor({
      DCASA_COBRA_ITBMS: "1", DCASA_TIENDA_FISICA: "1", DCASA_CONOCIMIENTO_INICIAL: "otro",
    });
    for (const nombre of IDENTIDAD_DEL_NEGOCIO) expect(negocio).not.toHaveProperty(nombre);
    // Salidas de emergencia del arranque (#97): sin ellas en la lista, pegarlas en el panel no servía de nada.
    const commit = "0123456789abcdef0123456789abcdef01234567";
    expect(variablesDelContenedor({ DCASA_PERMITIR_BAJAR: commit, DCASA_HUMO: "0" })).toMatchObject({
      DCASA_PERMITIR_BAJAR: commit,
      DCASA_HUMO: "0",
    });
    expect(variablesDelContenedor({})).not.toHaveProperty("DCASA_PERMITIR_BAJAR");
    expect(variablesDelContenedor({})).not.toHaveProperty("DCASA_HUMO");
    expect(
      variablesDelContenedor({ DCASA_BLACK_WEEKEND: "1", DCASA_BLACK_WEEKEND_INICIO: "2026-10-05", DCASA_BLACK_WEEKEND_FIN: "" }),
    ).toMatchObject({ DCASA_BLACK_WEEKEND: "1", DCASA_BLACK_WEEKEND_INICIO: "2026-10-05" });
    expect(variablesDelContenedor({ DCASA_BLACK_WEEKEND_FIN: "" })).not.toHaveProperty("DCASA_BLACK_WEEKEND_FIN");
    // La clave de Resend (correo a clientes, docs/CORREO.md) llega al contenedor cuando existe; vacía, no.
    expect(variablesDelContenedor({ RESEND_API_KEY: "re_clave_de_prueba" }).RESEND_API_KEY).toBe("re_clave_de_prueba");
    // La clave de campañas de Camila (docs/CAMILA.md) es otra: secreto del panel; llega cuando existe, vacía no.
    expect(variablesDelContenedor({ RESEND_CAMPANAS_API_KEY: "re_campanas" }).RESEND_CAMPANAS_API_KEY).toBe("re_campanas");
    expect(variablesDelContenedor({ RESEND_CAMPANAS_API_KEY: "" })).not.toHaveProperty("RESEND_CAMPANAS_API_KEY");
    // Las claves de Google Maps (ubicación de entrega, docs/UBICACION.md): llegan cuando existen; vacías, no.
    expect(variablesDelContenedor({ GOOGLE_MAPS_CLAVE_NAVEGADOR: "AIzaNavegador", GOOGLE_MAPS_CLAVE_SERVIDOR: "AIzaServidor" }))
      .toMatchObject({ GOOGLE_MAPS_CLAVE_NAVEGADOR: "AIzaNavegador", GOOGLE_MAPS_CLAVE_SERVIDOR: "AIzaServidor" });
    expect(variablesDelContenedor({ GOOGLE_MAPS_CLAVE_SERVIDOR: "" })).not.toHaveProperty("GOOGLE_MAPS_CLAVE_SERVIDOR");
    // Las claves VAPID de los avisos push de los choferes (docs/CHOFERES.md): secretos del panel; llegan cuando existen,
    // vacías no. Sin ellas en la lista, pegarlas en el panel no encendía los avisos.
    expect(
      variablesDelContenedor({
        DCASA_VAPID_PUBLIC: "publica_de_prueba",
        DCASA_VAPID_PRIVATE: "privada_de_prueba",
        DCASA_VAPID_SUBJECT: "mailto:tienda@example.com",
      }),
    ).toMatchObject({
      DCASA_VAPID_PUBLIC: "publica_de_prueba",
      DCASA_VAPID_PRIVATE: "privada_de_prueba",
      DCASA_VAPID_SUBJECT: "mailto:tienda@example.com",
    });
    expect(variablesDelContenedor({ DCASA_VAPID_PRIVATE: "" })).not.toHaveProperty("DCASA_VAPID_PRIVATE");
    expect(variablesDelContenedor({})).not.toHaveProperty("DCASA_VAPID_PUBLIC");
    // Las opciones de Brian documentadas como variables (docs/BRIAN.md) llegan al contenedor.
    expect(variablesDelContenedor({ BRIAN_ESFUERZO: "medium", BRIAN_CACHE: "0" })).toMatchObject({
      BRIAN_ESFUERZO: "medium",
      BRIAN_CACHE: "0",
    });
  });

  it("detecta los secretos que faltan para arrancar", () => {
    expect(secretosFaltantes(SECRETOS)).toEqual([]);
    expect(secretosFaltantes({ ...SECRETOS, R2_SECRET_ACCESS_KEY: " ", R2_BUCKET: undefined })).toEqual([
      "R2_SECRET_ACCESS_KEY",
      "R2_BUCKET",
    ]);
  });

  it("24/7 por defecto; staging puede dormir; un valor raro no apaga la tienda", () => {
    expect(politicaDeSueno(undefined)).toEqual({ siempreEncendido: true, sleepAfter: "24h" });
    expect(politicaDeSueno("")).toEqual({ siempreEncendido: true, sleepAfter: "24h" });
    expect(politicaDeSueno("nunca").siempreEncendido).toBe(true);
    expect(politicaDeSueno("1h")).toEqual({ siempreEncendido: false, sleepAfter: "1h" });
    const aviso = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(politicaDeSueno("pronto").siempreEncendido).toBe(true);
    expect(politicaDeSueno("0m").siempreEncendido).toBe(true);
    aviso.mockRestore();
  });

  it("tras una parada rearranca solo en 24/7 y sin bucles", () => {
    const ahora = 1_000_000_000;
    expect(debeRearrancar(true, ahora)).toBe(true);
    expect(debeRearrancar(true, ahora, ahora - 60_000)).toBe(false);
    expect(debeRearrancar(true, ahora, ahora - PAUSA_REARRANQUE_MS)).toBe(true);
    expect(debeRearrancar(false, ahora)).toBe(false);
  });

  it("las variables de alertas y de nivel de log llegan al contenedor", () => {
    const vars = variablesDelContenedor({
      DCASA_ALERTA_TELEGRAM: "0",
      DCASA_ALERTA_DISCO_PCT: "85",
      DCASA_ALERTA_MEMORIA_PCT: "95",
      DCASA_ALERTA_BASE_GB: "1.5",
      DCASA_ALERTA_SILENCIO_H: "6",
      ODOO_LOG_LEVEL: "info",
      DCASA_ALERTA_TELEGRAM_CHAT: "12345",
    });
    expect(vars).toMatchObject({
      DCASA_ALERTA_TELEGRAM: "0",
      DCASA_ALERTA_DISCO_PCT: "85",
      DCASA_ALERTA_MEMORIA_PCT: "95",
      DCASA_ALERTA_BASE_GB: "1.5",
      DCASA_ALERTA_SILENCIO_H: "6",
      ODOO_LOG_LEVEL: "info",
    });
    // El chat del Worker no hace falta dentro del contenedor (Odoo avisa a los admins vinculados).
    expect(vars).not.toHaveProperty("DCASA_ALERTA_TELEGRAM_CHAT");
  });
});

describe("alertas por Telegram desde el Worker (caída o arranque fallido del contenedor)", () => {
  it("el canal exige el token del bot de Brian y un chat_id entero", () => {
    expect(canalTelegram({})).toBeNull();
    expect(canalTelegram({ TELEGRAM_BOT_TOKEN: "123:abc" })).toBeNull();
    expect(canalTelegram({ DCASA_ALERTA_TELEGRAM_CHAT: "777" })).toBeNull();
    expect(canalTelegram({ TELEGRAM_BOT_TOKEN: "123:abc", DCASA_ALERTA_TELEGRAM_CHAT: "@dueña" })).toBeNull();
    expect(canalTelegram({ TELEGRAM_BOT_TOKEN: " 123:abc ", DCASA_ALERTA_TELEGRAM_CHAT: " 777 " })).toEqual({
      token: "123:abc",
      chat: "777",
    });
    expect(canalTelegram({ TELEGRAM_BOT_TOKEN: "123:abc", DCASA_ALERTA_TELEGRAM_CHAT: "-100123" })?.chat).toBe("-100123");
  });

  it("una salida limpia (código 0) no avisa; una caída sí, con entorno, causa y qué pasa después", () => {
    expect(mensajeDeParada({ exitCode: 0, reason: "runtime_signal" }, "produccion", true)).toBeNull();
    const caida = mensajeDeParada({ exitCode: 137, reason: "exit" }, "produccion", true)!;
    expect(caida).toContain("producción");
    expect(caida).toContain("código 137");
    expect(caida).toContain("el proceso terminó solo");
    expect(caida).toContain("Se rearranca solo");
    const staging = mensajeDeParada({ exitCode: 1, reason: "runtime_signal" }, "staging", false)!;
    expect(staging).toContain("staging");
    expect(staging).toContain("lo detuvo Cloudflare (runtime_signal)");
    expect(staging).toContain("No se rearranca solo");
    const sinArrancar = mensajeDeArranqueFallido(undefined, 420_500, "x".repeat(400));
    expect(sinArrancar).toContain("producción");
    expect(sinArrancar).toContain("421 s");
    expect(sinArrancar.length).toBeLessThan(500);
  });

  it("como mucho un aviso cada PAUSA_ALERTA_MS", () => {
    const ahora = 1_000_000_000;
    expect(debeAvisar(ahora)).toBe(true);
    expect(debeAvisar(ahora, ahora - 1000)).toBe(false);
    expect(debeAvisar(ahora, ahora - PAUSA_ALERTA_MS)).toBe(true);
  });

  it("manda sendMessage al bot con el chat y el texto, sin registrar el token", async () => {
    const fetchFn = vi.fn(async () => Response.json({ ok: true, result: {} }));
    const canal = { token: "123:secreto", chat: "777" };
    expect(await avisarTelegram(canal, "hola", fetchFn as unknown as typeof fetch)).toBe(true);
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://api.telegram.org/bot123:secreto/sendMessage");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ chat_id: "777", text: "hola", disable_web_page_preview: true });
  });

  it("si Telegram falla o no responde, devuelve false y no lanza (ni filtra el token)", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const canal = { token: "123:secreto", chat: "777" };
    const rechazo = vi.fn(async () => Response.json({ ok: false, description: "chat not found" }, { status: 400 }));
    expect(await avisarTelegram(canal, "hola", rechazo as unknown as typeof fetch)).toBe(false);
    const caido = vi.fn(async () => {
      throw new Error("red caída");
    });
    expect(await avisarTelegram(canal, "hola", caido as unknown as typeof fetch)).toBe(false);
    const noJson = vi.fn(async () => new Response("<html>", { status: 502 }));
    expect(await avisarTelegram(canal, "hola", noJson as unknown as typeof fetch)).toBe(false);
    for (const llamada of error.mock.calls) expect(String(llamada[0])).not.toContain("secreto");
    error.mockRestore();
  });
});

describe("wrangler.jsonc (producción y staging)", () => {
  const config = leerWrangler();
  const contenedor = (c: Record<string, any>) => c.containers[0];

  it("producción: caja personalizada de 1 vCPU y 3 GiB (el dueño, 2026-11-24), singleton, cerca de Panamá, política default", () => {
    const c = contenedor(config);
    // 3 GiB por vCPU es el mínimo de Cloudflare para una caja personalizada con la política «default».
    expect(c.instance_type).toEqual({ vcpu: 1, memory_mib: 3072, disk_mb: 8000 });
    expect(c.instance_type.memory_mib / c.instance_type.vcpu).toBeGreaterThanOrEqual(3072);
    expect(c.max_instances).toBe(1);
    expect(c.constraints.regions).toEqual(["ENAM"]);
    expect(c.scheduling_policy).toBe("default");
  });

  it("crons = los que entiende el Worker", () => {
    expect(config.triggers.crons).toEqual([CRON_HORARIO, CRON_RESPALDO]);
    expect(config.env.staging.triggers.crons).toEqual([CRON_HORARIO, CRON_RESPALDO]);
  });

  it("sin Neon: la base es local", () => {
    const texto = JSON.stringify(config);
    expect(texto).not.toMatch(/neon/i);
    for (const vars of [config.vars, config.env.staging.vars]) {
      for (const nombre of ["DB_HOST", "DB_PORT", "DB_USER", "DB_SSLMODE"]) expect(vars).not.toHaveProperty(nombre);
    }
  });

  it("producción 24/7", () => {
    expect(politicaDeSueno(config.vars.ODOO_DORMIR_TRAS).siempreEncendido).toBe(true);
    expect(config.vars.DCASA_ENTORNO).toBe("produccion");
    expect(config.vars.DCASA_STOCK_PRUEBA).toBe("0");
    // Sin ITBMS, sin tienda física y el conocimiento inicial: en la imagen (docker/negocio.env), no aquí.
    for (const nombre of IDENTIDAD_DEL_NEGOCIO) expect(config.vars).not.toHaveProperty(nombre);
    // Black Weekend en producción: solo dentro de la ventana de la dueña (hora de Panamá).
    expect(config.vars.DCASA_BLACK_WEEKEND).toBe("0");
    expect(config.vars.DCASA_BLACK_WEEKEND_INICIO).toBe("2026-10-02");
    expect(config.vars.DCASA_BLACK_WEEKEND_FIN).toBe("2026-10-11");
  });

  it("staging: otro Worker, otra instancia y otro bucket de R2", () => {
    const staging = config.env.staging;
    expect(staging.name).not.toBe(config.name);
    expect(staging.vars.R2_BUCKET).not.toBe(config.vars.R2_BUCKET);
    expect(staging.vars.DCASA_ENTORNO).toBe("staging");
    expect(staging.vars.DCASA_STOCK_PRUEBA).toBe("10");
    for (const nombre of IDENTIDAD_DEL_NEGOCIO) expect(staging.vars).not.toHaveProperty(nombre);
    // Black Weekend era una campaña de D'CASA: en la instalación de Baby Caleb queda apagado también en staging.
    expect(staging.vars.DCASA_BLACK_WEEKEND).toBe("0");
    // La puerta del equipo arranca apagada en una instalación nueva (incidente 4: "1" sin Access deja a todos afuera).
    expect(staging.vars.DCASA_PUERTA_OBLIGATORIA).toBe("0");
    expect(staging.vars.CANONICAL_HOST).not.toBe(config.vars.CANONICAL_HOST);
    const c = contenedor(staging);
    expect(c.instance_type).toBe("basic");
    expect(c.max_instances).toBe(1);
    expect(staging.durable_objects.bindings[0].name).toBe("ODOO");
    expect(staging.migrations).toEqual(config.migrations);
    // `routes` se hereda: staging lo pisa con [] para no llevarse el dominio de producción.
    expect(staging.routes).toEqual([]);
  });

  it("babycaleb.com: la raíz como dominio propio y www como ruta; workers.dev sigue (docs/DOMINIO.md, 2026-11-27)", () => {
    // www como RUTA: su CNAME proxiado se queda (un dominio propio no se crea sobre un CNAME) y el borde lo manda a la raíz.
    expect(config.routes).toEqual([
      { pattern: "babycaleb.com", custom_domain: true },
      { pattern: "www.babycaleb.com/*", zone_name: "babycaleb.com" },
    ]);
    expect(config.vars.CANONICAL_HOST).toBe("babycaleb.com");
    expect(config.vars.DCASA_PUERTA_OBLIGATORIA).toBe("0");
    // Con `routes` y sin `workers_dev`, wrangler apaga workers.dev (webhook de Brian, /master de siempre, Juan).
    expect(config.workers_dev).toBe(true);
    expect(config.env.staging.workers_dev ?? config.workers_dev).toBe(true);
    expect(JSON.stringify(config.env.staging)).not.toContain('"babycaleb.com"');
    expect(JSON.stringify(config)).not.toContain("dcasapty");
  });

  it("caché de páginas: KV por entorno; apagada en producción y encendida en staging", () => {
    expect(config.kv_namespaces).toEqual([{ binding: "TIENDA" }]);
    expect(config.env.staging.kv_namespaces).toEqual([{ binding: "TIENDA" }]);
    expect(config.vars.TIENDA_ESTATICA).toBe("off");
    expect(config.env.staging.vars.TIENDA_ESTATICA).toBe("on");
  });

  it("el secreto de la caché de páginas llega al contenedor (Odoo certifica las páginas y avisa)", () => {
    const vars = variablesDelContenedor({ TIENDA_FEED_TOKEN: TOKEN, TIENDA_AVISO_URL: "https://x/__edge/tienda/regenerar" });
    expect(vars.TIENDA_FEED_TOKEN).toBe(TOKEN);
    expect(vars.TIENDA_AVISO_URL).toBe("https://x/__edge/tienda/regenerar");
  });

  it("staging se duerme tras 1 h sin visitas (decisión del dueño de Baby Caleb, 2026-12-02); producción no", () => {
    expect(politicaDeSueno(config.env.staging.vars.ODOO_DORMIR_TRAS)).toEqual({ siempreEncendido: false, sleepAfter: "1h" });
    expect(politicaDeSueno(config.vars.ODOO_DORMIR_TRAS).siempreEncendido).toBe(true);
  });
});

// Staging, 2026-11-25: Cloudflare encendió la imagen 20a754a con las variables del arranque anterior (que no traía
// estas tres) y staging siguió cobrando ITBMS y ofreciendo pago y retiro en la tienda. Desde entonces viajan en la
// imagen y mandan sobre el entorno.
describe("identidad del negocio dentro de la imagen (docker/negocio.env)", () => {
  const valores = Object.fromEntries(
    negocioEnv.split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#")).map((l) => l.split("=")),
  );

  it("Baby Caleb: sin ITBMS, sin tienda física y con su conocimiento inicial (decisiones del dueño, 2026-11-24)", () => {
    expect(valores).toEqual({ DCASA_COBRA_ITBMS: "0", DCASA_TIENDA_FISICA: "0", DCASA_CONOCIMIENTO_INICIAL: "baby_caleb" });
    for (const linea of negocioEnv.split("\n").filter((l) => l.trim() && !l.startsWith("#"))) {
      expect(linea).toMatch(/^[A-Z_]+=[a-z0-9_]*$/); // el formato que entiende el arranque
    }
  });

  it("la imagen lo copia y el arranque lo lee antes de los interruptores, y manda sobre el entorno", () => {
    expect(dockerfile).toContain("COPY docker/negocio.env /usr/local/lib/dcasa/negocio.env");
    const lectura = entrypoint.indexOf("/usr/local/lib/dcasa/negocio.env");
    expect(lectura).toBeGreaterThan(0);
    for (const interruptor of ['"${DCASA_COBRA_ITBMS:-1}" == "0"', '"${DCASA_TIENDA_FISICA:-1}" == "0"',
      '-n "${DCASA_CONOCIMIENTO_INICIAL:-}"']) {
      expect(entrypoint.indexOf(interruptor)).toBeGreaterThan(lectura);
    }
    expect(entrypoint).toContain("manda la imagen");
    for (const nombre of IDENTIDAD_DEL_NEGOCIO) expect(entrypoint).toContain(nombre);
  });
});
