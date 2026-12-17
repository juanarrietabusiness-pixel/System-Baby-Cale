import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  crearNucleo,
  ESPERA_ESCRITURAS_MS,
  ESTABLE_MS,
  FOTO_PLAZO_MS,
  PLAZOS_DE_ENVIO,
  VERIFICAR_PLAZO_MS,
  conPlazo,
  MEMORIA_MUESTRAS_ALTAS,
  MEMORIA_UMBRAL_FRACCION,
  SALIDA_ESPERA_MAX_MS,
  GRACIA_INTENTO_MS,
  LOTE_ENTRANTES,
  PEDIDO_QR_VIGENTE_MS,
  PRESENCIA_MAX_MS,
  PRESENCIA_REFRESCO_MS,
  QR_PRIMERO_MS,
  QR_SIGUIENTE_MS,
  TANDA_QR_MINIMA_MS,
  VERSION_TOPE_MS,
  VIGILANTE_MS,
} from "../contenedor/nucleo.mjs";
import { ESPERAS_ESCRITURA_MS } from "../contenedor/lib/auth-remoto.mjs";
import { REGISTRO_DE_FALLO_AL_DESCIFRAR, STUB_CIPHERTEXT } from "../contenedor/lib/ilegibles.mjs";
import { SALIDA_LLAVES, SALIDA_MEMORIA } from "../contenedor/lib/salida.mjs";
import { validarWebhook } from "../contenedor/lib/contrato.mjs";
import { RITMO_POR_DEFECTO } from "../contenedor/lib/ritmo.mjs";
import {
  CLIENTE,
  CREDS_VINCULADAS,
  crearBaileysFalso,
  crearPuenteFalso,
  msgAudio,
  msgImagen,
  msgTexto,
  type SockFalso,
} from "./ayuda/baileys";

// Pruebas del núcleo del contenedor con un doble de Baileys. NO se toca WhatsApp.

const QR_CRUDO = "2@QR-CRUDO-DE-PRUEBA,abc,def";

function montar(
  config: Record<string, unknown> = {},
  descargarPersonalizado?: (...a: any[]) => Promise<any>,
  extra: { puente?: ReturnType<typeof crearPuenteFalso>; medidor?: any; azar?: () => number } = {},
) {
  const baileys = crearBaileysFalso();
  // Un Worker compartido entre dos núcleos = un contenedor que se reinicia y relee la sesión guardada.
  const puente = extra.puente ?? crearPuenteFalso();
  const salidas: [number, string][] = [];
  const log = { log: vi.fn(), error: vi.fn() };
  const qr = { toDataURL: vi.fn(async (t: string) => `data:image/png;base64,${Buffer.from(t).toString("base64")}`) };
  const descargar = vi.fn(
    descargarPersonalizado ?? (async (url: string, o: any) => ({ ok: true, bytes: Buffer.from("BYTES-DEL-ARCHIVO"), mime: o.tipo === "imagen" ? "image/jpeg" : "application/pdf", url })),
  );
  /** `dormir` no espera: solo mueve el reloj virtual del socket vigente. */
  const dormido: number[] = [];
  const dormir = async (ms: number) => {
    dormido.push(ms);
    if (baileys.ultimo) baileys.ultimo.reloj.t += ms;
    await Promise.resolve();
  };
  const nucleo = crearNucleo({
    baileys,
    puente: puente as any,
    qr,
    logger: {},
    descargar,
    dormir,
    azar: extra.azar ?? (() => 0.5),
    log,
    config: { ritmo: RITMO_POR_DEFECTO, hostsPermitidos: [], ...config },
    salir: (codigo: number, motivo: string) => {
      salidas.push([codigo, motivo]);
    },
    ...(extra.medidor ? { medidor: extra.medidor } : {}),
  });
  return { baileys, puente, log, qr, descargar, dormido, nucleo, salidas, get sock(): SockFalso { return baileys.ultimo; } };
}
type M = ReturnType<typeof montar>;

async function conectado(m: M) {
  await m.nucleo.arrancar();
  m.sock.conexion({ connection: "open" });
  return m.sock;
}

const post = (m: M, ruta: string, cuerpo: unknown) =>
  m.nucleo.manejar({ metodo: "POST", ruta, cuerpo: typeof cuerpo === "string" ? cuerpo : JSON.stringify(cuerpo) });
const get = (m: M, ruta: string) => m.nucleo.manejar({ metodo: "GET", ruta });
/** Deja correr las promesas pendientes (la cola de entrantes trabaja en segundo plano). */
const asentar = async () => {
  // Solo microtareas: sirve con relojes reales y con los falsos (vi.useFakeTimers también finge setImmediate).
  for (let i = 0; i < 500; i++) await Promise.resolve();
};

let activos: M[] = [];
function nuevo(...args: Parameters<typeof montar>) {
  const m = montar(...args);
  activos.push(m);
  return m;
}
/** Un puente con la sesión YA vinculada (credenciales con `me`): lo que importa cuando se prueba una caída, no un QR. */
function nuevoVinculado(config: Record<string, unknown> = {}, extra: { azar?: () => number } = {}) {
  const puente = crearPuenteFalso();
  puente.kv.set("creds", CREDS_VINCULADAS);
  return nuevo(config, undefined, { puente, ...extra });
}
afterEach(() => {
  for (const m of activos) m.nucleo.detener();
  activos = [];
  vi.useRealTimers();
});

describe("arranque", () => {
  it("abre el socket con las opciones que reducen el riesgo", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    const cfg = m.sock.config;
    expect(cfg.syncFullHistory).toBe(false);
    expect(cfg.markOnlineOnConnect).toBe(false); // el teléfono de la dueña sigue sonando
    // En «Dispositivos vinculados» del teléfono se ve el nombre del negocio, no el de la plantilla (D'CASA).
    expect(cfg.browser[0]).toBe("Baby Caleb Panama");
    expect(cfg.browser[0]).not.toContain("DCASA");
    expect(cfg.version).toEqual([2, 3000, 1]);
    expect(typeof cfg.getMessage).toBe("function");
    expect(m.nucleo.estado.conexion).toBe("arrancando");
  });

  it("si no se puede consultar la versión del protocolo, arranca igual con la de la librería", async () => {
    const m = nuevo();
    m.baileys.fetchLatestBaileysVersion.mockRejectedValueOnce(new Error("fetch failed"));
    await m.nucleo.arrancar();
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.sock.config.version).toBeUndefined();
    expect(m.nucleo.estado.avisoVersion).toContain("sin consultar");
  });

  it("con credenciales guardadas las usa (no pide QR); sin ellas crea unas nuevas", async () => {
    const con = nuevo();
    con.puente.kv.set("creds", JSON.stringify({ registrationId: 777, nextPreKeyId: 5, firstUnuploadedPreKeyId: 5 }));
    await con.nucleo.arrancar();
    expect(con.sock.config.auth.state?.creds ?? con.sock.config.auth.creds).toMatchObject({ registrationId: 777 });
    expect(con.nucleo.estado.credencialesVenianDeAlmacen).toBe(true);

    const sin = nuevo();
    await sin.nucleo.arrancar();
    expect(sin.sock.config.auth.creds).toMatchObject({ registrationId: 1234 });
    expect(sin.nucleo.estado.credencialesVenianDeAlmacen).toBe(false);
  });

  it("si el Worker no contesta al arrancar, reintenta con espera creciente y el proceso sigue en pie", async () => {
    const m = nuevo();
    m.puente.fallar(3); // tres caídas de red seguidas
    await m.nucleo.arrancar();
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.dormido.slice(0, 3)).toEqual([2000, 4000, 8000]);
  });

  it("guarda las credenciales cuando Baileys las actualiza", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    m.puente.llamadas.length = 0;
    m.sock.ev.emit("creds.update", {});
    await asentar();
    const put = m.puente.llamadas.find((l) => l.metodo === "PUT");
    expect(put?.ruta).toBe("/puente/kv?clave=creds");
  });
});

describe("el QR", () => {
  it("se sirve mientras sirve y NUNCA aparece en los registros", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await asentar();
    expect(m.nucleo.estado.conexion).toBe("esperando-qr");
    const r = await get(m, "/qr");
    expect(r.status).toBe(200);
    expect(r.cuerpo.qr).toContain("data:image/png;base64,");
    expect(r.cuerpo).toMatchObject({ generados: 1, estado: "esperando-qr" });
    expect(r.cuerpo.edadMs).toBeGreaterThanOrEqual(0);

    const registros = JSON.stringify([...m.log.log.mock.calls, ...m.log.error.mock.calls]);
    expect(registros).not.toContain(QR_CRUDO);
    expect(registros).not.toContain(Buffer.from(QR_CRUDO).toString("base64"));
    expect(registros).not.toContain("data:image");
    expect(registros).toContain("QR nuevo disponible (#1)");
  });

  it("cada QR vale lo que Baileys lo deja vivo: 60 s el primero, 20 s los siguientes (y dice cuánto le queda)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    const primero = (await get(m, "/qr")).cuerpo;
    expect(primero.qr).not.toBe(null);
    expect(primero.venceEnMs).toBeGreaterThan(QR_PRIMERO_MS - 1000);
    expect(primero.venceEnMs).toBeLessThanOrEqual(QR_PRIMERO_MS);
    await vi.advanceTimersByTimeAsync(QR_PRIMERO_MS - 200);
    expect((await get(m, "/qr")).cuerpo.qr).not.toBe(null); // a los 45 s ya NO se esconde (antes quedaba 15 s en blanco)
    await vi.advanceTimersByTimeAsync(300);
    expect((await get(m, "/qr")).cuerpo.qr).toBe(null);

    m.sock.conexion({ qr: `${QR_CRUDO}-2` }); // el segundo de la tanda
    await vi.advanceTimersByTimeAsync(10);
    expect((await get(m, "/qr")).cuerpo.venceEnMs).toBeLessThanOrEqual(QR_SIGUIENTE_MS);
    await vi.advanceTimersByTimeAsync(QR_SIGUIENTE_MS);
    expect((await get(m, "/qr")).cuerpo.qr).toBe(null);
  });

  it("al cerrarse el socket el QR deja de servirse al instante (antes seguía hasta 25 s: código muerto en pantalla)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    await get(m, "/qr"); // alguien lo está mirando
    m.sock.cierre(408);
    const r = (await get(m, "/qr")).cuerpo;
    expect(r.qr).toBe(null);
    expect(r.venceEnMs).toBe(null);
  });

  it("un QR que llega de un socket que ya no es el vigente no se sirve", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    const viejo = m.sock;
    viejo.cierre(428);
    await vi.advanceTimersByTimeAsync(3100);
    viejo.ev.emit("connection.update", { qr: QR_CRUDO }); // ya le quitaron los oyentes: no tiene voz
    await vi.advanceTimersByTimeAsync(10);
    expect((await get(m, "/qr")).cuerpo.qr).toBe(null);
  });

  it("con la sesión conectada no se sirve ningún QR (cualquiera vincularía OTRO teléfono)", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await asentar();
    m.sock.conexion({ connection: "open" });
    expect(m.nucleo.estado.conexion).toBe("conectada");
    expect((await get(m, "/qr")).cuerpo.qr).toBe(null);
    // aunque llegara otro QR rezagado
    m.sock.conexion({ qr: QR_CRUDO });
    await asentar();
    m.nucleo.estado.conexion = "conectada";
    expect((await get(m, "/qr")).cuerpo.qr).toBe(null);
  });

  it("el estado y los registros enmascaran el número vinculado", async () => {
    const m = nuevo();
    await conectado(m);
    expect(m.nucleo.estado.vinculadoComo).toContain("***");
    expect(m.nucleo.estado.vinculadoComo).not.toContain("50760269999");
    expect(JSON.stringify((await get(m, "/estado")).cuerpo)).not.toContain("50760269999");
  });
});

describe("desvinculación y reconexión", () => {
  it("si el teléfono desvincula (401): borra las credenciales y NO reconecta", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.puente.kv.set("creds", JSON.stringify({ registrationId: 1 }));
    await m.nucleo.arrancar();
    m.sock.conexion({ connection: "open" });
    m.sock.cierre(401);
    await vi.advanceTimersByTimeAsync(5);
    expect(m.nucleo.estado.conexion).toBe("desvinculada");
    expect(m.puente.kv.has("creds")).toBe(false);
    expect(m.puente.sesionesNuevas).toBe(1); // la sesión entera, no solo las credenciales
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce(); // no insiste: generaría un QR tras otro
    expect(m.nucleo.estado.vinculadoComo).toBe(null);
  });

  it("desvinculado desde el teléfono: cuando el panel pide el QR, abre una sesión nueva y sale un código", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.puente.kv.set("creds", JSON.stringify({ registrationId: 1, me: { id: "50760269999:3@s.whatsapp.net" } }));
    await m.nucleo.arrancar();
    m.sock.conexion({ connection: "open" });
    m.sock.cierre(401);
    await vi.advanceTimersByTimeAsync(5);
    const r = (await get(m, "/qr")).cuerpo;
    expect(r.estado).toBe("generando");
    await vi.advanceTimersByTimeAsync(5);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toBeUndefined(); // credenciales nuevas: nada de la identidad vieja
    // otro /qr mientras tanto no abre una tercera conexión
    await get(m, "/qr");
    await vi.advanceTimersByTimeAsync(5);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("cualquier otro cierre reconecta con espera creciente: 3 s, 6 s, 12 s…", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    for (const [i, espera] of [3000, 6000, 12_000].entries()) {
      m.baileys.ultimo.cierre(428);
      await vi.advanceTimersByTimeAsync(espera - 1);
      expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(i + 1);
      await vi.advanceTimersByTimeAsync(2);
      expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(i + 2);
    }
  });

  it("la espera tiene tope de 60 s, y la cuenta solo vuelve a cero con una conexión que DURÓ (no al abrir)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    /** Espera exactamente lo que anunció el núcleo y devuelve cuánto era. */
    const esperarElRetroceso = async () => {
      const espera = Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now();
      await vi.advanceTimersByTimeAsync(espera + 1);
      return espera;
    };
    const esperas: number[] = [];
    for (let i = 0; i < 8; i++) {
      m.baileys.ultimo.cierre(428);
      esperas.push(await esperarElRetroceso());
    }
    expect(esperas).toEqual([3000, 6000, 12_000, 24_000, 48_000, 60_000, 60_000, 60_000]);

    // Abre y se cae enseguida (una conexión que «flapea»): NO vuelve a 3 s. Antes sí, y reintentaba cada 3 s para siempre.
    m.baileys.ultimo.conexion({ connection: "open" });
    await vi.advanceTimersByTimeAsync(5000);
    m.baileys.ultimo.cierre(428);
    expect(await esperarElRetroceso()).toBe(60_000);

    // Abre y DURA un minuto: la próxima caída vuelve a esperar 3 s.
    m.baileys.ultimo.conexion({ connection: "open" });
    await vi.advanceTimersByTimeAsync(ESTABLE_MS);
    m.baileys.ultimo.cierre(428);
    expect(await esperarElRetroceso()).toBe(3000);
  });

  it("el reinicio que WhatsApp pide tras vincular (515) se atiende enseguida", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.baileys.ultimo.cierre(515);
    await vi.advanceTimersByTimeAsync(1001);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("si OTRA sesión tomó el número (440) espera al menos 60 s en vez de pelearse", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.baileys.ultimo.cierre(440);
    await vi.advanceTimersByTimeAsync(59_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(2000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("al reconectar cierra el socket anterior y le quita la voz (un solo escritor)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    const viejo = m.baileys.ultimo;
    viejo.cierre(428);
    await vi.advanceTimersByTimeAsync(3100);
    const nuevoSock = m.baileys.ultimo;
    expect(nuevoSock).not.toBe(viejo);
    expect(viejo.ended).toBe(true);
    expect(viejo.ev.listenerCount("messages.upsert")).toBe(0);
    // Un evento rezagado del socket viejo no pisa el estado ni entrega nada.
    viejo.ev.emit("messages.upsert", { type: "notify", messages: [msgTexto("fantasma")] });
    viejo.ev.emit("connection.update", { connection: "open" });
    await asentar();
    expect(m.puente.entrantes).toHaveLength(0);
    expect(m.nucleo.estado.conexion).not.toBe("conectada");
  });

  it("la cadena de reconexión NO se corta si conectar() falla (la noche muda del 16-sep)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.baileys.ultimo.cierre(428);
    m.puente.fallar(2); // las dos próximas lecturas de credenciales fallan
    await vi.advanceTimersByTimeAsync(3100); // intento 1: falla
    expect(m.nucleo.estado.ultimoError).toContain("reconectar");
    await vi.advanceTimersByTimeAsync(6100); // intento 2: falla
    await vi.advanceTimersByTimeAsync(12_100); // intento 3: ya funciona
    expect(m.baileys.makeWASocket.mock.calls.length).toBeGreaterThanOrEqual(2);
    m.baileys.ultimo.conexion({ connection: "open" });
    expect(m.nucleo.estado.conexion).toBe("conectada");
  });
});

describe("el vigilante", () => {
  it("un socket «conectado» que en realidad está muerto (zombi) se rescata", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    sock.ws.isOpen = false;
    m.nucleo.vigilar();
    expect(m.nucleo.estado).toMatchObject({ conexion: "cerrada", rescatesDelVigilante: 1 });
    expect(m.nucleo.estado.ultimoError).toContain("zombi");
    await vi.advanceTimersByTimeAsync(3100);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("un socket sano no se toca", async () => {
    const m = nuevo();
    await conectado(m);
    m.nucleo.vigilar();
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    expect(m.nucleo.estado.conexion).toBe("conectada");
  });

  it("esperando el QR o desvinculado se deja en paz (reconectar tumbaría el QR que se está mirando)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
  });

  it("si lleva caído y nadie reconecta, lo rescata (pero antes le da tiempo al camino normal)", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await conectado(m);
    // Se pierde el cierre: la conexión murió sin emitir `close` y queda «cerrada» sin ninguna reconexión programada.
    m.sock.ws.isOpen = false;
    m.nucleo.estado.conexion = "cerrada";
    (m.nucleo.estado as any).conexionDesde = Date.now();
    m.nucleo.vigilar();
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0); // acaba de caerse: tiempo al camino normal
    await vi.advanceTimersByTimeAsync(VIGILANTE_MS + 100); // el intervalo del vigilante corre solo
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(1);
    await vi.advanceTimersByTimeAsync(3100);
    expect(m.baileys.makeWASocket.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  // CAMBIO de sentido (2026-11-24, caída del CRM de Baby Caleb): antes CUALQUIER intento tenía 30 s. En el `lite`
  // un inicio de sesión con lo atrasado encima puede tardar más, y reciclarlo a la mitad armó el bucle de 14 h.
  // Ahora un intento cuya conexión sigue viva tiene GRACIA_INTENTO_MS (2 min); uno cuya conexión murió, 30 s.
  it("cada intento nuevo con la conexión viva tiene 2 min para conectar antes de que el vigilante lo recicle", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar(); // t = 0
    m.sock.cierre(428);
    await vi.advanceTimersByTimeAsync(3001); // t = 3 s: nace el 2.º socket, que no llega a abrir (pero su conexión vive)
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(GRACIA_INTENTO_MS).toBe(120_000);
    await vi.advanceTimersByTimeAsync(117_200); // t = 120,2 s: el intento lleva 117 s → todavía se espera
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    await vi.advanceTimersByTimeAsync(30_000); // t = 150,2 s: ya pasó de 2 min sin abrir → lo recicla
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(1);
  });

  it("si la conexión del intento ya murió (sin avisar), solo 30 s: ahí no hay nada que esperar", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar(); // t = 0
    m.sock.cierre(428);
    await vi.advanceTimersByTimeAsync(3001); // t = 3 s: nace el 2.º socket…
    m.sock.ws.isOpen = false; // …y su conexión se cae sin emitir `close`
    await vi.advanceTimersByTimeAsync(27_200); // t = 30,2 s: el intento lleva 27 s
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    await vi.advanceTimersByTimeAsync(30_000); // t = 60,2 s: más de 30 s → lo recicla
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(1);
  });

  it("si un intento lento por fin conecta, la reconexión ya programada no tumba la conexión sana", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.cierre(428); // se programa reconectar en 3 s…
    m.sock.conexion({ connection: "open" }); // …pero el mismo socket llega a abrir antes
    expect(m.nucleo.estado.conexion).toBe("conectada");
    await vi.advanceTimersByTimeAsync(5000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.sock.ended).toBe(false);
  });

  it("anota cuándo vigiló por última vez", async () => {
    const m = nuevo();
    await conectado(m);
    expect(m.nucleo.estado.ultimaVigilancia).toBe(null);
    m.nucleo.vigilar();
    expect(m.nucleo.estado.ultimaVigilancia).not.toBe(null);
  });
});

describe("mensajes que llegan → JSON del contrato hacia el Worker", () => {
  it("texto de un cliente", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([msgTexto("Hola, ¿tienen camas queen?", { id: "T1" })]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(1);
    const j = m.puente.entrantes[0];
    expect(j).toMatchObject({ id_mensaje: "T1", de: "50760261919", nombre: "Karen", tipo: "texto", texto: "Hola, ¿tienen camas queen?", propio: false });
    expect(validarWebhook(j)).toEqual([]);
    expect(m.puente.llamadas.at(-1)).toMatchObject({ ruta: "/puente/entrante", metodo: "POST" });
    expect(m.nucleo.estado.mensajesRecibidos).toBe(1);
  });

  it("imagen, nota de voz: se descargan en el momento y viajan en base64", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.baileys.downloadMediaMessage.mockResolvedValue(Buffer.from("CONTENIDO"));
    sock.upsert([msgImagen({ id: "I1", caption: "mi comprobante" }), msgAudio({ id: "A1" })]);
    await asentar();
    expect(m.baileys.downloadMediaMessage).toHaveBeenCalledTimes(2);
    expect(m.puente.entrantes.map((e) => e.tipo)).toEqual(["imagen", "audio"]);
    expect(m.puente.entrantes[0]).toMatchObject({ texto: "mi comprobante", medio: { base64: Buffer.from("CONTENIDO").toString("base64"), mime: "image/jpeg" } });
    expect(m.puente.entrantes.every((e) => validarWebhook(e).length === 0)).toBe(true);
    expect(m.nucleo.estado.archivosRecibidos).toBe(2);
  });

  it("la vendedora escribe desde el teléfono → propio:true", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([msgTexto("Buenas, le atiende Marisol", { id: "P1", fromMe: true })]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(1);
    expect(m.puente.entrantes[0]).toMatchObject({ propio: true, de: "50760261919", nombre: null, texto: "Buenas, le atiende Marisol" });
    expect(m.nucleo.estado.respuestasDelTelefono).toBe(1);
    expect(m.nucleo.estado.mensajesRecibidos).toBe(0);
  });

  it("estados, grupos, canales, historial y reacciones NO se entregan", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([
      msgTexto("estado de un contacto", { de: "status@broadcast" }),
      msgTexto("en un grupo", { de: "120363025246125486@g.us" }),
      msgTexto("de un canal", { de: "120363025246125486@newsletter" }),
      msgTexto("difusión", { de: "lista@broadcast" }),
    ]);
    // Lo atrasado VIEJO (de más de 15 min) no se entrega; lo reciente sí (ver «lo atrasado» más abajo).
    sock.upsert([msgTexto("mensaje viejo del historial", { ts: Math.floor(Date.now() / 1000) - 2 * 3600 })], "append");
    sock.upsert([{ ...msgTexto("x"), message: { reactionMessage: { text: "👍" } } }]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(0);
    expect(m.nucleo.estado.ignorados).toMatchObject({ no_es_chat: 4, historial: 1, sin_contenido: 1 });
    expect(m.nucleo.estado.mensajesRecibidos).toBe(0);
  });

  it("un mensaje que WhatsApp entrega dos veces solo se entrega una", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([msgTexto("hola", { id: "DUP" })]);
    sock.upsert([msgTexto("hola", { id: "DUP" })]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(1);
    expect(m.nucleo.estado.ignorados.duplicado).toBe(1);
  });

  it("al contestar a un chat que llegó como @lid, marca como leído su último mensaje", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.lids["987654321098765@lid"] = "50760261919@s.whatsapp.net";
    sock.upsert([msgTexto("hola desde un lid", { id: "LID1", de: "987654321098765@lid" })]);
    await asentar();
    await post(m, "/enviar", { para: "60261919", chunks: ["Hola"] });
    expect(sock.llamadas.find((l) => l.tipo === "readMessages")?.args[0][0]).toMatchObject({ id: "LID1" });
  });

  it("si un mensaje no llegó a Juan, una re-entrega de WhatsApp puede volver a intentarlo", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(3, 503); // los tres intentos fallan
    sock.upsert([msgTexto("hola", { id: "RE1" })]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(0);
    sock.upsert([msgTexto("hola", { id: "RE1" })]); // WhatsApp lo vuelve a entregar
    await asentar();
    expect(m.puente.entrantes).toHaveLength(1);
  });

  it("un chat @lid se resuelve a su número con el mapa de Baileys", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.lids["987654321098765@lid"] = "50760261919@s.whatsapp.net";
    sock.upsert([msgTexto("hola desde un lid", { de: "987654321098765@lid" })]);
    await asentar();
    expect(m.puente.entrantes[0]).toMatchObject({ de: "50760261919", jid: "50760261919@s.whatsapp.net" });
  });

  it("el JSON entrante jamás lleva el mensaje crudo ni nada de las credenciales", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const msg: any = msgImagen({ id: "I2" });
    msg.message.imageMessage.mediaKey = "MEDIA-KEY-SECRETA";
    sock.upsert([msg]);
    await asentar();
    expect(JSON.stringify(m.puente.entrantes)).not.toContain("MEDIA-KEY-SECRETA");
  });
});

describe("entrega al Worker con reintentos", () => {
  it("reintenta si el Worker falla (5xx o red) y entrega UNA sola vez", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(2, 503);
    sock.upsert([msgTexto("hola", { id: "R1" })]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(1);
    expect(m.puente.llamadas.filter((l) => l.ruta === "/puente/entrante")).toHaveLength(3);
    expect(m.dormido).toEqual(expect.arrayContaining([2000, 6000]));
  });

  it("un 4xx no se repite (el cuerpo mal formado no se arregla insistiendo) y queda anotado", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(5, 422);
    sock.upsert([msgTexto("hola", { id: "R2" })]);
    await asentar();
    expect(m.puente.llamadas.filter((l) => l.ruta === "/puente/entrante")).toHaveLength(1);
    expect(m.nucleo.estado.entregasFallidas).toBe(1);
    expect(m.nucleo.estado.ultimoError).toContain("entrante");
  });

  it("si el Worker no vuelve tras los reintentos, lo anota sin perder el proceso", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(10);
    sock.upsert([msgTexto("hola", { id: "R3" })]);
    await asentar();
    expect(m.nucleo.estado.entregasFallidas).toBe(1);
    expect(m.nucleo.estado.conexion).toBe("conectada");
  });
});

describe("POST /foto-perfil", () => {
  const URL_FOTO = "https://pps.whatsapp.net/v/t61.24694-24/abc.jpg";

  it("pide la foto pequeña, la baja SOLO de los servidores de WhatsApp y la devuelve en base64", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.fotos[CLIENTE] = URL_FOTO;
    const r = await post(m, "/foto-perfil", { para: "6026-1919" });
    expect(r.status).toBe(200);
    expect(r.cuerpo).toEqual({ ok: true, mime: "image/jpeg", base64: Buffer.from("BYTES-DEL-ARCHIVO").toString("base64") });
    expect(sock.pedidasFotos).toEqual([[CLIENTE, "preview"]]);
    const [url, opciones] = m.descargar.mock.calls.at(-1)!;
    expect(url).toBe(URL_FOTO);
    expect(opciones.hostsPermitidos).toEqual(["pps.whatsapp.net", "mmg.whatsapp.net"]);
    expect(opciones.maxBytes).toBe(300 * 1024);
    expect(opciones.mimesPermitidos).toEqual(["image/jpeg", "image/png", "image/webp"]);
  });

  it("sin foto (o si la persona no deja verla) es un 404 tranquilo, no un error", async () => {
    const m = nuevo();
    await conectado(m);
    const r = await post(m, "/foto-perfil", { para: "6026-1919" });
    expect(r.status).toBe(404);
    expect(r.cuerpo).toMatchObject({ ok: false });
    expect(m.descargar).not.toHaveBeenCalled();
  });

  it("si la descarga falla (otro servidor, muy pesada) es un 502 con el motivo y sin lanzar", async () => {
    const m = nuevo({}, async () => ({ ok: false, estado: 422, motivo: "el archivo pesa más de 1 MB" }));
    const sock = await conectado(m);
    sock.fotos[CLIENTE] = URL_FOTO;
    const r = await post(m, "/foto-perfil", { para: "6026-1919" });
    expect(r.status).toBe(502);
    expect(r.cuerpo.error).toContain("pesa más de");
  });

  it("no escribe nada ni toca los topes de envío", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.fotos[CLIENTE] = URL_FOTO;
    await post(m, "/foto-perfil", { para: "6026-1919" });
    expect(sock.enviados).toHaveLength(0);
    expect(m.nucleo.estado.mensajesEnviados).toBe(0);
  });

  it("solo personas: un grupo, un estado o un cuerpo roto se rechazan antes de preguntarle nada a WhatsApp", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    for (const cuerpo of [{ para: "120363000000000000@g.us" }, { para: "status@broadcast" }, { para: "" }, {}, "no es json"]) {
      const r = await post(m, "/foto-perfil", cuerpo);
      expect(r.status).toBe(400);
    }
    expect(sock.pedidasFotos).toEqual([]);
  });

  it("sin conexión con WhatsApp responde 409", async () => {
    const m = nuevo();
    const r = await post(m, "/foto-perfil", { para: "6026-1919" });
    expect(r.status).toBe(409);
  });
});

describe("POST /enviar", () => {
  const cuerpo = { para: "6026-1919", chunks: ["Hola Karen.", "Sí, tenemos camas queen."] };

  it("manda las burbujas y devuelve los ids", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const r = await post(m, "/enviar", cuerpo);
    expect(r.status).toBe(200);
    expect(r.cuerpo).toMatchObject({ ok: true, enviados: { chunks: 2, medios: 0 } });
    expect(r.cuerpo.ids).toHaveLength(2);
    expect(r.cuerpo.id_mensaje).toBe(r.cuerpo.ids[1]);
    expect(sock.enviados.map((e) => [e.args[0], e.args[1].text])).toEqual([
      [CLIENTE, "Hola Karen."],
      [CLIENTE, "Sí, tenemos camas queen."],
    ]);
    expect(m.nucleo.estado.mensajesEnviados).toBe(2);
  });

  it("el eco de lo que envió NO se toma por la vendedora (no hay entrante, no se pausa al bot)", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    await post(m, "/enviar", cuerpo);
    await asentar(); // el doble emite el eco en el mismo tick que termina sendMessage
    expect(sock.enviados).toHaveLength(2);
    expect(m.puente.entrantes).toHaveLength(0);
    expect(m.nucleo.estado.ignorados.eco_del_bot).toBe(2);
    expect(m.nucleo.estado.respuestasDelTelefono).toBe(0);
  });

  it("tras un reinicio, los ids que recuerda el Worker siguen reconociendo el eco", async () => {
    const m = nuevo();
    m.puente.enviados = [{ id: "ENVIADO-ANTES", ts: Date.now() - 60_000 }];
    const sock = await conectado(m);
    sock.upsert([msgTexto("respuesta que mandó el bot antes del reinicio", { id: "ENVIADO-ANTES", fromMe: true })], "append");
    await asentar();
    expect(m.puente.entrantes).toHaveLength(0);
    expect(m.nucleo.estado.ignorados.eco_del_bot).toBe(1);
  });

  it("imágenes y documentos: se descargan con las defensas y salen como archivo", async () => {
    const m = nuevo({ hostsPermitidos: ["dcasapty.com"] });
    const sock = await conectado(m);
    const r = await post(m, "/enviar", {
      para: "60261919",
      chunks: ["Mira esta."],
      medios: [
        { tipo: "imagen", url: "https://dcasapty.com/web/image/1", pie: "Cama Queen HK-BF-022" },
        { tipo: "documento", url: "https://dcasapty.com/cot.pdf", nombre: "Cotización.pdf" },
      ],
    });
    expect(r.status).toBe(200);
    expect(r.cuerpo.enviados).toEqual({ chunks: 1, medios: 2 });
    expect(m.descargar).toHaveBeenCalledTimes(2);
    expect(m.descargar.mock.calls[0][1]).toMatchObject({ tipo: "imagen", hostsPermitidos: ["dcasapty.com"], maxBytes: 6 * 1024 * 1024 });
    expect(m.descargar.mock.calls[1][1]).toMatchObject({ tipo: "documento", maxBytes: 12 * 1024 * 1024 });
    const [, imagen, documento] = sock.enviados.map((e) => e.args[1]);
    expect(imagen).toMatchObject({ caption: "Cama Queen HK-BF-022", mimetype: "image/jpeg" });
    expect(Buffer.from(imagen.image).toString()).toBe("BYTES-DEL-ARCHIVO");
    expect(documento).toMatchObject({ fileName: "Cotización.pdf", mimetype: "application/pdf" });
  });

  it("el video de un producto (2026-12-17): se descarga con las defensas, hasta 16 MB y con más tiempo, y sale como video", async () => {
    const m = nuevo({ hostsPermitidos: ["babycaleb.com"] }, async (url: string) => ({ ok: true, bytes: Buffer.from("MP4"), mime: "video/mp4", url }));
    const sock = await conectado(m);
    const r = await post(m, "/enviar", {
      para: "60261919",
      chunks: ["Ahí va."],
      medios: [{ tipo: "video", url: "https://babycaleb.com/web/content/product.template/1/dcasa_video/video.mp4?unique=ab", mime: "video/mp4", nombre: "Pañal", pie: "Pañal Nateen" }],
    });
    expect(r.status).toBe(200);
    expect(r.cuerpo.enviados).toEqual({ chunks: 1, medios: 1 });
    expect(m.descargar.mock.calls[0][1]).toMatchObject({ tipo: "video", mimesPermitidos: ["video/mp4"], maxBytes: 16 * 1024 * 1024, timeoutMs: 45_000, mimeDeclarado: "video/mp4" });
    const [, video] = sock.enviados.map((e) => e.args[1]);
    expect(video).toMatchObject({ mimetype: "video/mp4", caption: "Pañal Nateen" });
    expect(Buffer.from(video.video).toString()).toBe("MP4");
  });

  it("si un archivo no se puede descargar, NO sale nada (ni el texto): sin respuestas a medias", async () => {
    const m = nuevo({}, async () => ({ ok: false, estado: 422, motivo: "el servidor está en una dirección no pública" }));
    const sock = await conectado(m);
    const r = await post(m, "/enviar", { para: "60261919", chunks: ["Mira"], medios: [{ tipo: "imagen", url: "https://dcasapty.com/a.jpg" }] });
    expect(r.status).toBe(422);
    expect(r.cuerpo.error).toContain("medios[0]");
    expect(sock.enviados).toHaveLength(0);
  });

  it("un fallo de red al descargar es 502", async () => {
    const m = nuevo({}, async () => ({ ok: false, estado: 502, motivo: "no se pudo descargar (ECONNRESET)" }));
    await conectado(m);
    const r = await post(m, "/enviar", { para: "60261919", medios: [{ tipo: "imagen", url: "https://dcasapty.com/a.jpg" }] });
    expect(r.status).toBe(502);
  });

  it("sin conexión con WhatsApp: 409 y no se intenta nada", async () => {
    const m = nuevo();
    await m.nucleo.arrancar(); // sigue «arrancando»
    const r = await post(m, "/enviar", cuerpo);
    expect(r.status).toBe(409);
    expect(r.cuerpo).toMatchObject({ estado: "arrancando" });
    expect(m.sock.enviados).toHaveLength(0);
  });

  it.each([
    ["no es JSON", "esto no es json", 400],
    ["destino inválido", { para: "123", chunks: ["x"] }, 400],
    ["a un grupo", { para: "120363025246125486@g.us", chunks: ["x"] }, 400],
    ["a los estados", { para: "status@broadcast", chunks: ["x"] }, 400],
    ["URL http", { para: "60261919", medios: [{ tipo: "imagen", url: "http://dcasapty.com/a.jpg" }] }, 422],
    ["URL interna", { para: "60261919", medios: [{ tipo: "imagen", url: "https://169.254.169.254/x" }] }, 422],
  ])("rechaza sin enviar: %s", async (_n, c, status) => {
    const m = nuevo();
    const sock = await conectado(m);
    const r = await post(m, "/enviar", c);
    expect(r.status).toBe(status);
    expect(sock.enviados).toHaveLength(0);
    expect(m.descargar).not.toHaveBeenCalled();
  });

  it("si el socket falla a mitad, devuelve 502 con lo que SÍ salió", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.fallarEnElEnvio = 2;
    const r = await post(m, "/enviar", { para: "60261919", chunks: ["uno", "dos", "tres"] });
    expect(r.status).toBe(502);
    expect(r.cuerpo).toMatchObject({ ok: false, parcial: true, enviados: { chunks: 1, medios: 0 } });
    expect(r.cuerpo.ids).toHaveLength(1);
    expect(m.nucleo.estado.mensajesEnviados).toBe(1);
  });

  it("ritmo: al menos 1 s entre burbujas y «escribiendo…» antes de cada texto", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    await post(m, "/enviar", { para: "60261919", chunks: ["uno", "dos", "tres"] });
    const t = sock.enviados.map((e) => e.t);
    expect(t[1] - t[0]).toBeGreaterThanOrEqual(1000);
    expect(t[2] - t[1]).toBeGreaterThanOrEqual(1000);
    expect(sock.llamadas.filter((l) => l.args[0] === "composing")).toHaveLength(3);
  });

  it("marca como leído el último mensaje del cliente antes de contestarle", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const entrante = msgTexto("hola", { id: "L1" });
    sock.upsert([entrante]);
    await asentar();
    await post(m, "/enviar", { para: "60261919", chunks: ["Hola"] });
    const leido = sock.llamadas.find((l) => l.tipo === "readMessages");
    expect(leido?.args[0][0]).toMatchObject({ id: "L1" });
  });

  it("un solo escritor: dos peticiones a la vez NO entrelazan sus burbujas", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    // Cada pausa cede el turno (await), así que sin la cola las burbujas de A y B se alternarían.
    const [a, b] = await Promise.all([
      post(m, "/enviar", { para: "60261919", chunks: ["A1", "A2", "A3"] }),
      post(m, "/enviar", { para: "60262020", chunks: ["B1", "B2", "B3"] }),
    ]);
    expect(a.status).toBe(200);
    expect(b.status).toBe(200);
    expect(sock.enviados.map((e) => e.args[1].text)).toEqual(["A1", "A2", "A3", "B1", "B2", "B3"]);
  });

  it("si la fila de envíos está llena: 503 con cuándo reintentar", async () => {
    const m = nuevo({ ritmo: { ...RITMO_POR_DEFECTO, colaMax: 1 } });
    await conectado(m);
    const [a, b] = await Promise.all([post(m, "/enviar", { para: "60261919", chunks: ["uno"] }), post(m, "/enviar", { para: "60262020", chunks: ["dos"] })]);
    expect([a.status, b.status].sort()).toEqual([200, 503]);
    const lleno = [a, b].find((r) => r.status === 503)!;
    expect(lleno.cuerpo.reintentar_en_s).toBeGreaterThan(0);
  });
});

describe("rutas de operación", () => {
  it("/reconectar: 409 si está desvinculado, y si no programa la reconexión", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await conectado(m);
    m.sock.cierre(428);
    const ok = await post(m, "/reconectar", "");
    expect(ok.status).toBe(200);
    expect(ok.cuerpo.programada).toBe(true);
    await vi.advanceTimersByTimeAsync(60_000);

    m.baileys.ultimo.cierre(401);
    await vi.advanceTimersByTimeAsync(10);
    const no = await post(m, "/reconectar", "");
    expect(no.status).toBe(409);
  });

  it("/logout: cierra la sesión en WhatsApp, borra TODA la sesión guardada y abre una nueva (el QR sale sin «Reiniciar»)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.puente.kv.set("creds", JSON.stringify({ registrationId: 9, me: { id: "50760269999:3@s.whatsapp.net" } }));
    m.puente.kv.set("pre-key-900", JSON.stringify({ viejo: true }));
    m.puente.kv.set("session-50760261919.0", JSON.stringify({ viejo: true }));
    const sock = await conectado(m);
    const r = await post(m, "/logout", "");
    expect(r.status).toBe(200);
    expect(r.cuerpo).toMatchObject({ ok: true, estado: "generando" });
    expect(sock.loggedOut).toBe(true);
    expect(sock.ended).toBe(true);
    expect(m.puente.sesionesNuevas).toBe(1);
    expect([...m.puente.kv.keys()]).toEqual([]); // ni las pre-keys ni las sesiones de la identidad vieja
    await asentar();
    // Una conexión NUEVA, con credenciales nuevas (no las de memoria del socket anterior)
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toBeUndefined();
    expect(m.sock.config.auth.creds.registrationId).toBe(1234);
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    expect((await get(m, "/qr")).cuerpo).toMatchObject({ estado: "esperando-qr" });
    expect((await get(m, "/qr")).cuerpo.qr).not.toBe(null);
  });

  it("/logout: el cierre 401 que provoca el propio logout no deja el puente «desvinculado»", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.logout = async () => {
      sock.loggedOut = true;
      sock.cierre(401); // Baileys termina el logout cerrando con 401
    };
    await post(m, "/logout", "");
    await asentar();
    expect(m.nucleo.estado.conexion).not.toBe("desvinculada");
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("/logout: si no se pudo borrar la sesión guardada, lo dice (502) y NO reconecta con la vieja", async () => {
    const m = nuevo();
    await conectado(m);
    // la red al Worker se cayó: ni sesion-nueva ni el borrado de creds (cada escritura se reintenta)
    m.puente.fallar(2 * ESPERAS_ESCRITURA_MS.length);
    const r = await post(m, "/logout", "");
    expect(r.status).toBe(502);
    expect(m.nucleo.estado.conexion).toBe("desvinculada");
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
  });

  it("rutas que no existen: 404", async () => {
    const m = nuevo();
    expect((await get(m, "/nada")).status).toBe(404);
  });

  it("/estado: sin tokens y con contadores", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([msgTexto("hola")]);
    await asentar();
    const e = (await get(m, "/estado")).cuerpo;
    expect(e).toMatchObject({ conexion: "conectada", mensajesRecibidos: 1, enviosEnCola: 0 });
    expect(JSON.stringify(e)).not.toMatch(/token|TOKEN|authorization/i);
  });

  it("los errores se anotan SIN números completos", async () => {
    const m = nuevo();
    m.nucleo.anotarError("prueba", new Error("falló el envío a 50760261919@s.whatsapp.net"));
    expect(m.nucleo.estado.ultimoError).toBe("prueba: falló el envío a ***1919@s.whatsapp.net");
    expect(JSON.stringify(m.log.error.mock.calls)).not.toContain("50760261919");
  });
});

// ── Lo que se agregó tras la caída del CRM de Baby Caleb (24-nov-2026) ─────────────────────────────

const ahoraS = () => Math.floor(Date.now() / 1000);

describe("reconexión liviana", () => {
  it("no baja historial viejo: solo el arranque inicial (mapas de LID), nombres y datos chicos", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    const filtro = m.sock.config.shouldSyncHistoryMessage;
    expect(m.sock.config.syncFullHistory).toBe(false);
    expect(typeof filtro).toBe("function");
    const tipos = { INITIAL_BOOTSTRAP: 0, INITIAL_STATUS_V3: 1, FULL: 2, RECENT: 3, PUSH_NAME: 4, NON_BLOCKING_DATA: 5, ON_DEMAND: 6 };
    const si = Object.entries(tipos).filter(([, n]) => filtro({ syncType: n })).map(([k]) => k);
    expect(si.sort()).toEqual(["INITIAL_BOOTSTRAP", "NON_BLOCKING_DATA", "PUSH_NAME"]);
  });

  it("si la librería trae la caché de llaves de Baileys, las lecturas pasan por ella (las escrituras siguen yendo al Worker)", async () => {
    const m = nuevo();
    const envoltura = vi.fn((keys: any) => ({ ...keys, envuelta: true }));
    (m.baileys as any).makeCacheableSignalKeyStore = envoltura;
    await m.nucleo.arrancar();
    expect(envoltura).toHaveBeenCalledOnce();
    expect(m.sock.config.auth.keys.envuelta).toBe(true);
    expect(m.sock.config.auth.creds).toMatchObject({ registrationId: 1234 });
  });

  it("los mensajes de un paquete grande se atienden en tandas, cediendo el turno entre una y otra", async () => {
    const cedidas: number[] = [];
    const m = montarConCeder(() => {
      cedidas.push(1);
      return Promise.resolve();
    });
    const sock = await conectado(m);
    const n = LOTE_ENTRANTES * 4 + 3;
    sock.upsert(Array.from({ length: n }, (_, i) => msgTexto(`hola ${i}`, { id: `T${i}`, de: `5076000${String(i).padStart(4, "0")}@s.whatsapp.net` })));
    // la primera tanda se atiende enseguida (lo normal, uno o dos mensajes, no espera nada)
    expect(m.nucleo.estado.mensajesRecibidos).toBe(LOTE_ENTRANTES);
    await asentar();
    expect(m.nucleo.estado.mensajesRecibidos).toBe(n);
    expect(cedidas).toHaveLength(4);
  });
});

/** Como `nuevo()`, pero con un `ceder` propio (para contar las tandas). */
function montarConCeder(ceder: () => Promise<void>) {
  const baileys = crearBaileysFalso();
  const puente = crearPuenteFalso();
  const log = { log: vi.fn(), error: vi.fn() };
  const dormir = async () => {
    await Promise.resolve();
  };
  const nucleo = crearNucleo({
    baileys,
    puente: puente as any,
    qr: { toDataURL: vi.fn(async () => "data:image/png;base64,QQ") },
    logger: {},
    descargar: vi.fn(),
    dormir,
    ceder,
    azar: () => 0.5,
    log,
    config: { ritmo: RITMO_POR_DEFECTO, hostsPermitidos: [] },
  });
  const m = { baileys, puente, log, nucleo, descargar: vi.fn(), dormido: [] as number[], qr: {} as any, get sock(): SockFalso { return baileys.ultimo; } };
  activos.push(m as any);
  return m as any as M;
}

describe("lo atrasado (lo que llegó mientras el puente estaba desconectado)", () => {
  it("lo reciente se atiende; lo viejo NO, pero se cuenta por conversación para avisar a la dueña", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const hace = (min: number) => ahoraS() - min * 60;
    sock.upsert(
      [
        msgTexto("hola, ¿tienen talla M?", { id: "A1", ts: hace(3) }),
        msgTexto("¿siguen ahí?", { id: "A2", ts: hace(2) }),
        msgTexto("de anoche", { id: "V1", ts: hace(9 * 60), de: "50761110000@s.whatsapp.net" }),
        msgTexto("de anoche otra vez", { id: "V2", ts: hace(8 * 60), de: "50761110000@s.whatsapp.net" }),
        msgTexto("de la tarde", { id: "V3", ts: hace(3 * 60), de: "50762220000@s.whatsapp.net" }),
      ],
      "append",
    );
    await asentar();
    expect(m.puente.entrantes.map((e) => e.id_mensaje)).toEqual(["A1", "A2"]);
    expect(m.nucleo.estado.ultimaReconexion).toMatchObject({ atendidos: 2, sinContestar: 3, conversacionesSinContestar: 2, terminada: false });
    // Cuando WhatsApp avisa que ya entregó todo lo atrasado, la cuenta queda cerrada (el Durable Object avisa una vez).
    sock.conexion({ receivedPendingNotifications: true });
    expect(m.nucleo.estado.ultimaReconexion?.terminada).toBe(true);
    // Nunca guarda un número en lo que muestra.
    expect(JSON.stringify(m.nucleo.estado.ultimaReconexion)).not.toContain("5076111");
  });

  it("«sincronizando»: desde que conecta hasta que WhatsApp dice que entregó todo (aunque ese aviso llegue antes del open)", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ connection: "open" });
    expect(m.nucleo.estado.sincronizando).toBe(true);
    m.sock.conexion({ receivedPendingNotifications: true });
    expect(m.nucleo.estado.sincronizando).toBe(false);

    const otro = nuevo();
    await otro.nucleo.arrancar();
    otro.sock.conexion({ receivedPendingNotifications: true }); // llega primero
    otro.sock.conexion({ connection: "open" });
    expect(otro.nucleo.estado.sincronizando).toBe(false);
  });

  it("las descargas de fotos y audios van en fila: nunca dos a la vez, aunque lleguen veinte juntas", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    let enCurso = 0;
    let maximo = 0;
    m.baileys.downloadMediaMessage.mockImplementation(async () => {
      enCurso += 1;
      maximo = Math.max(maximo, enCurso);
      for (let i = 0; i < 5; i++) await Promise.resolve();
      enCurso -= 1;
      return Buffer.from("FOTO");
    });
    sock.upsert(Array.from({ length: 20 }, (_, i) => (i % 2 ? msgImagen({ id: `F${i}` }) : msgAudio({ id: `F${i}` }))));
    await asentar();
    await asentar();
    expect(m.baileys.downloadMediaMessage).toHaveBeenCalledTimes(20);
    expect(maximo).toBe(1);
    expect(m.puente.entrantes).toHaveLength(20);
  });
});

describe("/reconectar paciente", () => {
  it("con la sesión conectada no hace nada", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await conectado(m);
    const r = await post(m, "/reconectar", "");
    expect(r.cuerpo).toMatchObject({ ok: true, ignorada: "ya está conectada" });
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
  });

  it("con un intento de conexión vivo y reciente, NO lo interrumpe (cortarlo es empezar de cero)", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar(); // intento en curso: el socket existe y su conexión vive, pero no abrió
    const r = await post(m, "/reconectar", "");
    expect(r.cuerpo).toMatchObject({ ok: true, programada: false });
    expect(r.cuerpo.ignorada).toContain("intento");
    await vi.advanceTimersByTimeAsync(60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.sock.ended).toBe(false);
    expect((await get(m, "/estado")).cuerpo.intentoEnCurso).toBe(true);
    // Pasado el margen del intento ya no merece paciencia: el vigilante interno lo recicla (un intento nuevo).
    await vi.advanceTimersByTimeAsync(GRACIA_INTENTO_MS);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(1);
  });
});

describe("/estado con métricas", () => {
  it("memoria, procesador, llaves por clase, mensajes, colas y reconexiones: solo números", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const keys = sock.config.auth.keys;
    // Tres ráfagas de «solo pre-keys» (la firma del bucle) y una de tráfico de verdad
    for (let r = 0; r < 3; r++) {
      await keys.set({ "pre-key": Object.fromEntries(Array.from({ length: 5 }, (_, i) => [String(100 + r * 5 + i), { public: "x" }])) });
    }
    await keys.set({ session: { "50760261919.0": "S" }, "pre-key": { "100": null } });
    sock.upsert([msgTexto("hola", { id: "M1" })]);
    await asentar();
    const e = (await get(m, "/estado")).cuerpo;
    expect(e.metricas.llaves).toMatchObject({ preKeysNuevas: 15, preKeysUsadas: 1, trafico: 1, lotesSoloPreKeys: 3 });
    expect(e.metricas.mensajes).toMatchObject({ recibidos: 1, procesados: 1, enLaVentana: 1, minutosDesdeElUltimo: 0 });
    expect(e.metricas.colas).toEqual({ entrantes: 0, envios: 0 });
    expect(e.metricas.memoria.rssMB).toBeGreaterThan(0);
    expect(e.metricas.memoria.heapUsadoMB).toBeGreaterThan(0);
    expect(e.metricas).toHaveProperty("cpu");
    expect(e.metricas).toHaveProperty("bucle");
    expect(e.metricas.reconexionesUltimaHora).toBe(0);
    expect(e.metricas.ventanaMin).toBe(15);
    expect(JSON.stringify(e)).not.toMatch(/50760261919|token|TOKEN/);
  });

  it("cuenta las reconexiones de la última hora (muchas seguidas = bucle, lo avisa el Durable Object)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    for (let i = 0; i < 3; i++) {
      m.baileys.ultimo.cierre(428);
      await vi.advanceTimersByTimeAsync(Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now() + 1);
    }
    expect((await get(m, "/estado")).cuerpo.metricas.reconexionesUltimaHora).toBe(3);
    m.baileys.ultimo.conexion({ connection: "open" }); // conecta y se queda sano
    await vi.advanceTimersByTimeAsync(61 * 60_000);
    expect((await get(m, "/estado")).cuerpo.metricas.reconexionesUltimaHora).toBe(0);
  });
});

// ── Vincular por QR sin tropiezos (2026-12-02: «solo funcionó al décimo intento») ─────────────────────────────────

const YO = { id: "50760269999:3@s.whatsapp.net", name: "Baby Caleb" };

describe("la carrera del 515 (justo después de escanear)", () => {
  it("reconecta DESPUÉS de que se guardaron las credenciales recién vinculadas", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    const soltar = m.puente.demorar("/puente/kv?clave=creds", "PUT"); // la escritura viaja lento (lite, TLS nuevo)
    m.sock.ev.emit("creds.update", { me: YO }); // pair-success
    m.sock.cierre(515);
    await vi.advanceTimersByTimeAsync(1001); // el reinicio de 1 s llega con la escritura todavía en camino
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce(); // espera; no relee unas credenciales viejas
    soltar();
    await vi.advanceTimersByTimeAsync(10);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toMatchObject({ id: YO.id });
    expect(JSON.parse(m.puente.kv.get("creds")!).me.id).toBe(YO.id);
  });

  it("si la escritura falló, usa las credenciales de memoria (vinculadas) y las vuelve a guardar", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length, 503); // el PUT de las credenciales vinculadas no llega (ni reintentando)
    m.sock.ev.emit("creds.update", { me: YO });
    await vi.advanceTimersByTimeAsync(5);
    expect(m.puente.kv.has("creds")).toBe(false);
    m.sock.cierre(515);
    await vi.advanceTimersByTimeAsync(1010);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toMatchObject({ id: YO.id }); // no arranca sin vincular (no sale otro QR)
    expect(JSON.parse(m.puente.kv.get("creds")!).me.id).toBe(YO.id); // y quedó guardado esta vez
  });

  it("si la escritura no termina nunca, reconecta igual pasado el tope (no se queda colgado)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.puente.demorar("/puente/kv?clave=creds", "PUT"); // jamás se suelta
    m.sock.ev.emit("creds.update", { me: YO });
    m.sock.cierre(515);
    await vi.advanceTimersByTimeAsync(1000 + ESPERA_ESCRITURAS_MS + 50);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toMatchObject({ id: YO.id });
  });

  it("las credenciales se guardan en orden: la escritura vieja nunca pisa a la nueva", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    const soltar = m.puente.demorar("/puente/kv?clave=creds", "PUT");
    m.sock.ev.emit("creds.update", { nextPreKeyId: 5 });
    m.sock.ev.emit("creds.update", { me: YO, nextPreKeyId: 6 });
    await vi.advanceTimersByTimeAsync(5);
    const puts = () => m.puente.llamadas.filter((l) => l.ruta === "/puente/kv?clave=creds" && l.metodo === "PUT");
    expect(puts()).toHaveLength(0); // la segunda espera a la primera (ni siquiera sale)
    soltar();
    await vi.advanceTimersByTimeAsync(5);
    expect(puts()).toHaveLength(2);
    expect(JSON.parse(m.puente.kv.get("creds")!)).toMatchObject({ nextPreKeyId: 6, me: { id: YO.id } });
  });
});

describe("tandas de QR a pedido", () => {
  /** Abre una tanda: el socket emite su QR y pasa el tiempo indicado. */
  async function tanda(m: M, duracionMs: number) {
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(duracionMs);
  }

  it("sin nadie mirando, al acabarse los códigos se queda quieto (sin abrir conexión tras conexión)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    await tanda(m, 160_000);
    m.sock.cierre(408); // «QR refs attempts ended»
    await vi.advanceTimersByTimeAsync(30 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.nucleo.estado.conexion).toBe("esperando-qr");
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    expect(m.nucleo.estado.reconexiones).toBe(0);
    expect((await get(m, "/estado")).cuerpo.qr.enPausa).toBe(true);
  });

  it("cuando el panel pide el QR, despierta y en segundos hay un código nuevo", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    await tanda(m, 160_000);
    m.sock.cierre(408);
    await vi.advanceTimersByTimeAsync(60_000);
    const r = (await get(m, "/qr")).cuerpo;
    expect(r).toMatchObject({ qr: null, estado: "generando" });
    await vi.advanceTimersByTimeAsync(5);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    expect((await get(m, "/qr")).cuerpo).toMatchObject({ estado: "esperando-qr" });
  });

  it("con alguien mirando, otra tanda en 1 s: sin espera creciente y sin contarla como caída", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    for (let i = 0; i < 4; i++) {
      await get(m, "/qr"); // el panel lo pide (cada 2 s, en la vida real)
      await tanda(m, 160_000);
      await get(m, "/qr");
      m.sock.cierre(408);
      expect(Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now()).toBe(1000);
      await vi.advanceTimersByTimeAsync(1001);
      expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(i + 2);
    }
    expect(m.nucleo.estado.reconexiones).toBe(0);
    expect((await get(m, "/estado")).cuerpo.metricas.reconexionesUltimaHora).toBe(0);
  });

  it("si la tanda se corta enseguida (algo falla), espera creciente: nunca un bucle apretado", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    const esperas: number[] = [];
    for (let i = 0; i < 3; i++) {
      await get(m, "/qr");
      await tanda(m, TANDA_QR_MINIMA_MS - 10_000);
      m.sock.cierre(408);
      const espera = Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now();
      esperas.push(espera);
      await vi.advanceTimersByTimeAsync(espera + 1);
    }
    expect(esperas).toEqual([3000, 6000, 12_000]);
  });

  it("el pedido del panel vale 5 min: pasado eso, la tanda que termina ya no abre otra", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    await get(m, "/qr"); // el último pedido: luego el panel se cierra
    await tanda(m, 160_000);
    m.sock.cierre(408); // a los 160 s: todavía vale el pedido → otra tanda
    await vi.advanceTimersByTimeAsync(1001);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    await tanda(m, PEDIDO_QR_VIGENTE_MS - 160_000);
    m.sock.cierre(408); // pasados los 5 min sin pedidos → quieto
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.nucleo.estado.conexion).toBe("esperando-qr");
  });

  it("un cierre de una sesión YA vinculada nunca se toma por fin de tanda (reconecta como siempre)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.puente.kv.set("creds", JSON.stringify({ registrationId: 3, me: YO }));
    await m.nucleo.arrancar();
    m.sock.conexion({ connection: "open" });
    m.sock.cierre(408); // una conexión perdida también es 408
    expect(Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now()).toBe(3000);
    await vi.advanceTimersByTimeAsync(3001);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("tras escanear dice «vinculando» (no «arrancando» ni un QR viejo) hasta que conecta", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    await get(m, "/qr");
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    m.sock.ev.emit("creds.update", { me: YO });
    m.sock.cierre(515);
    expect((await get(m, "/qr")).cuerpo).toMatchObject({ qr: null, estado: "vinculando" });
    await vi.advanceTimersByTimeAsync(1010);
    m.sock.conexion({ connection: "open" });
    expect((await get(m, "/qr")).cuerpo).toMatchObject({ qr: null, estado: "conectada" });
  });
});

describe("la versión de WhatsApp Web", () => {
  it("se consulta UNA vez por proceso (no en cada reconexión, ni en el 515 de después de escanear)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    for (let i = 0; i < 3; i++) {
      m.sock.cierre(515);
      // El primer 515 se atiende en 1 s; los que se repiten sin que la conexión dure ya esperan (ver «blindaje»).
      await vi.advanceTimersByTimeAsync(Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now() + 1);
    }
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(4);
    expect(m.baileys.fetchLatestBaileysVersion).toHaveBeenCalledOnce();
    expect(m.sock.config.version).toEqual([2, 3000, 1]);
  });

  it("si GitHub no contesta en 3 s, arranca con la que trae Baileys", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.baileys.fetchLatestBaileysVersion.mockImplementationOnce(() => new Promise(() => {}));
    const arranque = m.nucleo.arrancar();
    await vi.advanceTimersByTimeAsync(VERSION_TOPE_MS + 10);
    await arranque;
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.sock.config.version).toBeUndefined();
    expect(m.nucleo.estado.avisoVersion).toContain("sin respuesta");
  });
});

describe("nadie le tumba el QR a quien lo está escaneando", () => {
  it("/reconectar con un conectar() todavía leyendo la sesión NO abre otro encima", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    m.sock.cierre(428);
    const soltar = m.puente.demorar("/puente/kv?clave=creds", "GET"); // el siguiente conectar() se queda leyendo
    await vi.advanceTimersByTimeAsync(3001);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    const r = await post(m, "/reconectar", "");
    expect(r.cuerpo).toMatchObject({ ok: true, programada: false });
    expect(r.cuerpo.ignorada).toContain("intento");
    m.nucleo.vigilar(); // el vigilante interno tampoco
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    soltar();
    await vi.advanceTimersByTimeAsync(10);
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.ended).toBe(false);
  });

  it("/estado dice «vinculando» sin sesión vinculada y tras mostrar un QR; conectada, no", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    let e = (await get(m, "/estado")).cuerpo;
    expect(e.vinculando).toBe(true);
    m.sock.conexion({ qr: QR_CRUDO });
    await vi.advanceTimersByTimeAsync(10);
    e = (await get(m, "/estado")).cuerpo;
    expect(e.qr).toMatchObject({ generados: 1, enPausa: false });
    expect(e.qr.venceEnS).toBeGreaterThan(50);
    expect(JSON.stringify(e)).not.toContain("data:image"); // el QR mismo nunca sale por /estado
    m.sock.ev.emit("creds.update", { me: YO });
    m.sock.conexion({ connection: "open" });
    expect((await get(m, "/estado")).cuerpo.vinculando).toBe(false);
  });

  it("con sesión vinculada y sin QR reciente, una caída NO es «vinculando» (la vigilancia sigue atenta)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    m.puente.kv.set("creds", JSON.stringify({ registrationId: 3, me: YO }));
    await m.nucleo.arrancar();
    m.sock.conexion({ connection: "open" });
    m.sock.cierre(428);
    expect((await get(m, "/estado")).cuerpo.vinculando).toBe(false);
  });
});

describe("«escribiendo…» mientras Juan piensa (POST /presencia)", () => {
  const presencias = (s: SockFalso) => s.llamadas.filter((l) => l.tipo === "sendPresenceUpdate").map((l) => l.args[0]);

  it("pone «escribiendo», lo repite cada 10 s y lo quita con «paused»", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    const r = await post(m, "/presencia", { para: "60261919", estado: "composing" });
    expect(r).toMatchObject({ status: 200, cuerpo: { ok: true } });
    expect(sock.llamadas.at(-1)?.args).toEqual(["composing", CLIENTE]);
    await vi.advanceTimersByTimeAsync(PRESENCIA_REFRESCO_MS * 3 + 10);
    expect(presencias(sock)).toEqual(["composing", "composing", "composing", "composing"]);
    await post(m, "/presencia", { para: "60261919", estado: "paused" });
    expect(presencias(sock).at(-1)).toBe("paused");
    await vi.advanceTimersByTimeAsync(PRESENCIA_REFRESCO_MS * 3);
    expect(presencias(sock).at(-1)).toBe("paused"); // ya no se repite
  });

  it("pedidos seguidos no se vuelven una ráfaga hacia WhatsApp", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    for (let i = 0; i < 5; i++) await post(m, "/presencia", { para: "60261919", estado: "composing" });
    expect(presencias(sock)).toEqual(["composing"]);
  });

  it("si Juan se cae a mitad, se apaga solo al tope (no queda «escribiendo» para siempre)", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    await post(m, "/presencia", { para: "60261919", estado: "composing" });
    await vi.advanceTimersByTimeAsync(PRESENCIA_MAX_MS + PRESENCIA_REFRESCO_MS);
    const antes = presencias(sock).length;
    expect(presencias(sock).at(-1)).toBe("paused");
    await vi.advanceTimersByTimeAsync(PRESENCIA_REFRESCO_MS * 5);
    expect(presencias(sock).length).toBe(antes);
    expect(m.nucleo._interno.presencias.size).toBe(0);
  });

  it("al empezar el envío se apaga (el envío pone el suyo) y uno que llega tarde se ignora", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    await post(m, "/presencia", { para: "60261919", estado: "composing" });
    const envio = post(m, "/enviar", { para: "60261919", chunks: ["Hola"] });
    await vi.advanceTimersByTimeAsync(10); // el `dormir` de prueba no espera de verdad: el envío termina ya
    expect((await envio).status).toBe(200);
    expect(m.nucleo._interno.presencias.size).toBe(0);
    const tarde = await post(m, "/presencia", { para: "60261919", estado: "composing" });
    expect(tarde.cuerpo.ignorada).toBeTruthy();
    const despues = presencias(sock).length;
    await vi.advanceTimersByTimeAsync(PRESENCIA_REFRESCO_MS * 2);
    expect(presencias(sock).length).toBe(despues);
    expect(sock.enviados).toHaveLength(1); // nunca escribe un mensaje
  });

  it("sin conexión 409; destino o estado inválido 400; un grupo jamás", async () => {
    const m = nuevo();
    await m.nucleo.arrancar();
    expect((await post(m, "/presencia", { para: "60261919", estado: "composing" })).status).toBe(409);
    m.sock.conexion({ connection: "open" });
    expect((await post(m, "/presencia", { para: "60261919", estado: "bailando" })).status).toBe(400);
    expect((await post(m, "/presencia", { para: "120363025246125486@g.us", estado: "composing" })).status).toBe(400);
    expect((await post(m, "/presencia", "no es json")).status).toBe(400);
  });

  it("si sendPresenceUpdate falla, contesta 200 igual (es un adorno: nunca rompe una respuesta)", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.sendPresenceUpdate = async () => {
      throw new Error("socket cerrado");
    };
    expect((await post(m, "/presencia", { para: "60261919", estado: "composing" })).status).toBe(200);
    m.nucleo.detener();
  });
});

// ── «Conectado pero sordo» (2026-12-10) ──────────────────────────────────────────────────────────────────────────

describe("llaves que no se guardan = reinicio limpio (código propio)", () => {
  it("un 409 al guardar un lote de llaves: pide salir con SALIDA_LLAVES y ya no acepta envíos (503)", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(1, 409);
    await expect(sock.config.auth.keys.set({ session: { "50760261919.0": "S" } })).rejects.toThrow("409");
    expect(m.salidas).toEqual([[SALIDA_LLAVES, expect.stringContaining("409")]]);
    expect(m.nucleo.estado.saliendo).toContain("409");
    const r = await post(m, "/enviar", { para: "60261919", chunks: ["hola"] });
    expect(r.status).toBe(503);
    expect(r.cuerpo.reintentar_en_s).toBe(30);
    expect(sock.enviados).toHaveLength(0);
  });

  it("un lote de llaves que no se guarda tras reintentar: también sale (memoria y guardado ya no coinciden)", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length, 503);
    await expect(sock.config.auth.keys.set({ session: { "50760261919.0": "S" } })).rejects.toThrow();
    expect(m.salidas.map(([c]) => c)).toEqual([SALIDA_LLAVES]);
  });

  it("un tropiezo que se arregla reintentando NO hace salir", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(2, 503);
    await sock.config.auth.keys.set({ session: { "50760261919.0": "S" } });
    expect(m.salidas).toEqual([]);
    expect(m.puente.kv.has("session-50760261919.0")).toBe(true);
  });

  it("unas credenciales sin guardar NO hacen salir: la próxima escritura las guarda enteras (la carrera del 515)", async () => {
    const m = nuevo();
    await conectado(m);
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length, 503);
    m.sock.ev.emit("creds.update", { me: YO });
    await asentar();
    expect(m.salidas).toEqual([]);
  });

  it("pide salir una sola vez aunque fallen varios lotes", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.fallar(3, 409);
    for (let i = 0; i < 3; i++) await sock.config.auth.keys.set({ session: { [`5076026191${i}.0`]: "S" } }).catch(() => {});
    expect(m.salidas).toHaveLength(1);
  });

  it("el contenedor que vuelve relee la sesión guardada: mismas credenciales y llaves, sin QR", async () => {
    const puente = crearPuenteFalso();
    const viejo = nuevo({}, undefined, { puente });
    const sock = await conectado(viejo);
    viejo.sock.ev.emit("creds.update", { me: YO });
    await sock.config.auth.keys.set({ session: { "50760261919.0": "SESION-BUENA" } });
    puente.fallar(1, 409); // el Worker ya no lo reconoce como escritor vigente
    await sock.config.auth.keys.set({ session: { "50760261919.0": "SESION-QUE-NO-QUEDO" } }).catch(() => {});
    expect(viejo.salidas[0][0]).toBe(SALIDA_LLAVES);
    viejo.nucleo.detener();

    const nuevoContenedor = nuevo({}, undefined, { puente });
    await nuevoContenedor.nucleo.arrancar();
    expect(nuevoContenedor.nucleo.estado.credencialesVenianDeAlmacen).toBe(true);
    expect(nuevoContenedor.sock.config.auth.creds.me).toMatchObject({ id: YO.id });
    // lo de memoria que no se guardó NO vuelve: manda lo guardado
    expect(await nuevoContenedor.sock.config.auth.keys.get("session", ["50760261919.0"])).toEqual({ "50760261919.0": "SESION-BUENA" });
    nuevoContenedor.sock.conexion({ connection: "open" });
    expect(nuevoContenedor.qr.toDataURL).not.toHaveBeenCalled();
    expect((await get(nuevoContenedor, "/estado")).cuerpo.qr.generados).toBe(0);
  });
});

describe("envío dudoso: salió, pero sus llaves no se guardaron", () => {
  it("/enviar contesta 502 con dudoso:true y el id (Juan NO lo repite); lo cuenta en /estado", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const original = sock.sendMessage.bind(sock);
    sock.sendMessage = async (jid: string, contenido: any, opciones: any) => {
      const r = await original(jid, contenido, opciones);
      // Baileys guarda las llaves del mensaje DESPUÉS de mandarlo: aquí ese guardado falla y lanza.
      m.puente.fallar(ESPERAS_ESCRITURA_MS.length, 503);
      await sock.config.auth.keys.set({ session: { "50760261919.0": "S" } });
      return r;
    };
    const r = await post(m, "/enviar", { para: "60261919", chunks: ["hola", "segunda"] });
    expect(r.status).toBe(502);
    expect(r.cuerpo).toMatchObject({ ok: false, dudoso: true, ids: [], parcial: false });
    expect(typeof r.cuerpo.id_dudoso).toBe("string");
    expect(sock.enviados).toHaveLength(1); // salió el primero, y nada más
    expect(m.nucleo.estado.enviosDudosos).toBe(1);
    expect(m.salidas.map(([c]) => c)).toEqual([SALIDA_LLAVES]);
  });
});

describe("mensajes ilegibles (lo que llega y no se puede abrir)", () => {
  const ilegible = (id: string, extra: Record<string, unknown> = {}) => ({
    key: { remoteJid: CLIENTE, fromMe: false, id },
    messageStubType: STUB_CIPHERTEXT,
    messageStubParameters: ["Bad MAC"],
    messageTimestamp: Math.floor(Date.now() / 1000),
    ...extra,
  });

  it("el stub CIPHERTEXT se cuenta, no se entrega a Juan, y se le avisa al Worker (POST /puente/ilegibles)", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    sock.upsert([ilegible("C1"), ilegible("C2")]);
    await asentar();
    expect(m.puente.entrantes).toHaveLength(0);
    expect(m.nucleo.estado.mensajesIlegibles).toBe(2);
    expect(m.nucleo.estado.ignorados.ilegible).toBe(2);
    const avisos = m.puente.llamadas.filter((l) => l.ruta === "/puente/ilegibles");
    expect(avisos.reduce((t, a) => t + a.cuerpo.n, 0)).toBe(2);
    const e = (await get(m, "/estado")).cuerpo;
    expect(e.metricas.mensajes).toMatchObject({ ilegibles: 2, ilegiblesEnLaVentana: 2 });
    expect(e.metricas.mensajes.ultimoIlegibleEn).toEqual(expect.any(String));
  });

  it("también los que Baileys rechaza sin entregar (solo queda su «failed to decrypt message»); una vez por id", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const llave = { remoteJid: CLIENTE, fromMe: false, id: "C9" };
    sock.config.logger.error({ key: llave, err: new Error("Key used already or never filled") }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    sock.upsert([ilegible("C9")]); // el mismo mensaje, por las dos vías
    await asentar();
    expect(m.nucleo.estado.mensajesIlegibles).toBe(1);
    // ni lo de grupos ni lo propio
    sock.config.logger.error({ key: { remoteJid: "120363025246125486@g.us", id: "G1" } }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    sock.config.logger.error({ key: { remoteJid: CLIENTE, fromMe: true, id: "P1" } }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    expect(m.nucleo.estado.mensajesIlegibles).toBe(1);
  });

  it("la caché de llaves de Baileys recibe el mismo logger (también cuenta)", async () => {
    const m = nuevo();
    const cache = vi.fn((keys: any) => keys);
    (m.baileys as any).makeCacheableSignalKeyStore = cache;
    await m.nucleo.arrancar();
    expect(cache).toHaveBeenCalledWith(expect.anything(), m.sock.config.logger);
  });
});

describe("memoria: reinicio ordenado antes del 137", () => {
  const medidorCon = (rss: { mb: number }, limiteMB: number | null) => ({
    muestrear: vi.fn(),
    leer: () => ({ memoria: { rssMB: rss.mb, heapUsadoMB: 10, limiteMB }, cpu: {}, bucle: {}, sistema: null }),
  });
  const alto = (limite: number) => Math.ceil(limite * MEMORIA_UMBRAL_FRACCION);

  it(`${MEMORIA_MUESTRAS_ALTAS} muestras seguidas sobre el umbral: sale con SALIDA_MEMORIA`, async () => {
    const rss = { mb: alto(256) };
    const m = nuevo({}, undefined, { medidor: medidorCon(rss, 256) });
    await conectado(m);
    for (let i = 1; i < MEMORIA_MUESTRAS_ALTAS; i++) m.nucleo.vigilar();
    expect(m.salidas).toEqual([]);
    m.nucleo.vigilar();
    expect(m.salidas).toEqual([[SALIDA_MEMORIA, expect.stringContaining("memoria")]]);
  });

  it("una muestra baja en medio reinicia la cuenta (un pico suelto no reinicia nada)", async () => {
    const rss = { mb: alto(256) };
    const m = nuevo({}, undefined, { medidor: medidorCon(rss, 256) });
    await conectado(m);
    for (let i = 0; i < MEMORIA_MUESTRAS_ALTAS * 3; i++) {
      rss.mb = i % MEMORIA_MUESTRAS_ALTAS === 0 ? 50 : alto(256);
      m.nucleo.vigilar();
    }
    expect(m.salidas).toEqual([]);
  });

  it("sin tope conocido (ni cgroup ni memoria de la máquina) no hace nada", async () => {
    const m = nuevo({}, undefined, { medidor: medidorCon({ mb: 10_000 }, null) });
    await conectado(m);
    for (let i = 0; i < 5; i++) m.nucleo.vigilar();
    expect(m.salidas).toEqual([]);
  });

  it("espera a que termine el envío en curso (y no acepta otros mientras)", async () => {
    vi.useFakeTimers();
    const rss = { mb: alto(256) };
    const m = nuevo({}, undefined, { medidor: medidorCon(rss, 256) });
    const sock = await conectado(m);
    let soltar!: () => void;
    const original = sock.sendMessage.bind(sock);
    sock.sendMessage = async (...a: [string, any, any]) => {
      await new Promise<void>((r) => (soltar = r));
      return original(...a);
    };
    const envio = post(m, "/enviar", { para: "60261919", chunks: ["hola"] });
    await vi.advanceTimersByTimeAsync(10_000);
    for (let i = 0; i < MEMORIA_MUESTRAS_ALTAS; i++) m.nucleo.vigilar();
    expect(m.salidas).toEqual([]); // hay un envío a medias
    expect((await post(m, "/enviar", { para: "60261919", chunks: ["otro"] })).status).toBe(503);
    soltar();
    expect((await envio).status).toBe(200);
    await asentar();
    expect(m.salidas.map(([c]) => c)).toEqual([SALIDA_MEMORIA]);
  });

  it(`pero no espera para siempre: a los ${SALIDA_ESPERA_MAX_MS / 60_000} min sale igual`, async () => {
    vi.useFakeTimers();
    const m = nuevo({}, undefined, { medidor: medidorCon({ mb: alto(256) }, 256) });
    const sock = await conectado(m);
    sock.sendMessage = () => new Promise(() => {}); // un envío colgado
    void post(m, "/enviar", { para: "60261919", chunks: ["hola"] });
    await vi.advanceTimersByTimeAsync(10_000);
    for (let i = 0; i < MEMORIA_MUESTRAS_ALTAS; i++) m.nucleo.vigilar();
    expect(m.salidas).toEqual([]);
    await vi.advanceTimersByTimeAsync(SALIDA_ESPERA_MAX_MS);
    m.nucleo.vigilar();
    expect(m.salidas.map(([c]) => c)).toEqual([SALIDA_MEMORIA]);
  });
});

describe("cerrar con orden (SIGTERM y salidas propias)", () => {
  it("espera a que se guarde la escritura en camino antes de dejar salir", async () => {
    const m = nuevo();
    const sock = await conectado(m);
    const soltar = m.puente.demorar("/puente/kv-lote", "POST");
    const guardado = sock.config.auth.keys.set({ session: { "50760261919.0": "S" } });
    let termino: boolean | null = null;
    const cierre = m.nucleo.cerrarConOrden(5_000).then((r: boolean) => (termino = r));
    await asentar();
    expect(termino).toBeNull(); // todavía viaja
    soltar();
    await guardado;
    await cierre;
    expect(termino).toBe(true);
    expect(m.puente.kv.has("session-50760261919.0")).toBe(true);
    expect(sock.ended).toBe(true);
  });

  it("si la escritura no termina, se rinde al tope (false) y no se queda colgado", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    const sock = await conectado(m);
    m.puente.demorar("/puente/kv-lote", "POST"); // jamás se suelta
    void sock.config.auth.keys.set({ session: { "50760261919.0": "S" } });
    const cierre = m.nucleo.cerrarConOrden(1_000);
    await vi.advanceTimersByTimeAsync(1_001);
    expect(await cierre).toBe(false);
  });
});

// ── Blindaje traído de D'CASA (auditoría del 2026-12-03, docs/JUAN_PUENTE.md) ───────────────────────────────────────
// Que el puente no se pelee con WhatsApp: cada una de estas es una forma en que un número termina bloqueado.

/** Cuánto anunció el núcleo que va a esperar antes del próximo intento. */
const espera = (m: M) => Date.parse(m.nucleo.estado.proximoIntentoEn!) - Date.now();

describe("cierres que esperan a una persona («bloqueada»)", () => {
  it.each([
    [402, "restringió"],
    [403, "no deja entrar"],
    [406, "cerró la cuenta"],
  ])("cierre %i: queda «bloqueada», NO reintenta nunca y no borra la sesión", async (codigo, texto) => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await conectado(m);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    m.sock.cierre(codigo);
    await vi.advanceTimersByTimeAsync(10);
    expect(m.nucleo.estado).toMatchObject({ conexion: "bloqueada", bloqueo: { codigo }, ultimoCierre: codigo });
    expect(m.nucleo.estado.ultimoError).toContain(texto);
    await vi.advanceTimersByTimeAsync(24 * 60 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce(); // ni un intento más contra un bloqueo
    expect(m.puente.kv.has("creds")).toBe(true);
    const r = await post(m, "/reconectar", "");
    expect(r.status).toBe(409);
    expect(r.cuerpo.error).toContain("lo decide una persona");
    expect((await get(m, "/qr")).cuerpo.estado).toBe("bloqueada"); // pedir el QR tampoco lo despierta
    await vi.advanceTimersByTimeAsync(60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    m.nucleo.vigilar();
    expect(m.nucleo.estado.rescatesDelVigilante).toBe(0);
    expect((await post(m, "/enviar", { para: "50760261919", chunks: ["hola"] })).status).toBe(409);
  });

  it("«Desvincular» es la salida que decide una persona: borra el bloqueo y abre una sesión nueva para el QR", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await conectado(m);
    m.sock.cierre(403);
    await vi.advanceTimersByTimeAsync(10);
    const r = await post(m, "/logout", "");
    expect(r.status).toBe(200);
    expect(m.nucleo.estado.bloqueo).toBeNull();
    await asentar();
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    expect(m.sock.config.auth.creds.me).toBeUndefined();
  });

  it("si WhatsApp no contesta al cerrar sesión, «Desvincular» no se cuelga: a los 5 s borra igual", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    const sock = await conectado(m);
    sock.logout = () => new Promise<never>(() => {});
    const r = post(m, "/logout", "");
    await vi.advanceTimersByTimeAsync(5100);
    expect((await r).status).toBe(200);
    expect(m.puente.sesionesNuevas).toBe(1);
  });
});

describe("reconectar sin firma de robot", () => {
  it("cada espera lleva ±20 % de azar (nunca la misma cifra exacta)", async () => {
    vi.useFakeTimers();
    const bajo = nuevoVinculado({}, { azar: () => 0 });
    await bajo.nucleo.arrancar();
    bajo.sock.cierre(428);
    expect(espera(bajo)).toBe(2400);
    const alto = nuevoVinculado({}, { azar: () => 1 });
    await alto.nucleo.arrancar();
    alto.sock.cierre(428);
    expect(espera(alto)).toBe(3600);
  });

  it("pasadas diez fallas seguidas, la espera sube hasta 5 min (no un intento por minuto para siempre)", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar();
    const esperas: number[] = [];
    for (let i = 0; i < 13; i++) {
      m.sock.cierre(428);
      esperas.push(espera(m));
      await vi.advanceTimersByTimeAsync(espera(m) + 1);
    }
    expect(esperas.slice(9)).toEqual([60_000, 300_000, 300_000, 300_000]);
  });

  it("el 515 se atiende enseguida la primera vez; repetido sin que la conexión dure, es una falla con espera", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar();
    const esperas: number[] = [];
    for (let i = 0; i < 3; i++) {
      m.sock.conexion({ connection: "open" });
      m.sock.cierre(515);
      esperas.push(espera(m));
      await vi.advanceTimersByTimeAsync(espera(m) + 1);
    }
    expect(esperas).toEqual([1000, 3000, 6000]);
    // Tras una conexión que duró, el 515 vuelve a ser «rápido».
    m.sock.conexion({ connection: "open" });
    await vi.advanceTimersByTimeAsync(ESTABLE_MS);
    m.sock.cierre(515);
    expect(espera(m)).toBe(1000);
  });

  it("440 (otra sesión tomó el número): 1, 2, 4, 8 min… con tope de 15; solo una conexión larga lo olvida", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar();
    const esperas: number[] = [];
    for (let i = 0; i < 6; i++) {
      m.sock.conexion({ connection: "open" });
      await vi.advanceTimersByTimeAsync(ESTABLE_MS); // aunque cada vez dure un minuto
      m.sock.cierre(440);
      esperas.push(espera(m));
      await vi.advanceTimersByTimeAsync(espera(m) + 1);
    }
    expect(esperas).toEqual([60_000, 120_000, 240_000, 480_000, 900_000, 900_000]);
    m.sock.conexion({ connection: "open" });
    await vi.advanceTimersByTimeAsync(30 * 60_000);
    m.sock.cierre(440);
    expect(espera(m)).toBe(60_000);
  });

  it("405 (cliente viejo): espera al menos 60 s y vuelve a consultar la versión", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    await m.nucleo.arrancar();
    expect(m.baileys.fetchLatestBaileysVersion).toHaveBeenCalledOnce();
    m.sock.cierre(405);
    expect(espera(m)).toBe(60_000);
    expect(m.nucleo.estado.ultimoError).toContain("versión más nueva");
    await vi.advanceTimersByTimeAsync(60_001);
    expect(m.baileys.fetchLatestBaileysVersion).toHaveBeenCalledTimes(2);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });
});

describe("QR a pedido: sin nadie mirando no se generan códigos", () => {
  it("sin vincular, un intento que se queda colgado sin dar código no se recicla si nadie lo pide", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar(); // el socket nunca da un QR ni se cierra
    await vi.advanceTimersByTimeAsync(60 * 60_000);
    expect(m.baileys.makeWASocket).toHaveBeenCalledOnce();
    expect(m.nucleo.estado).toMatchObject({ conexion: "esperando-qr", rescatesDelVigilante: 0 });
    expect(m.sock.ended).toBe(true);
    // Alguien abre la pantalla: sale una conexión nueva para el código.
    await get(m, "/qr");
    await asentar();
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
  });

  it("si WhatsApp rechaza una y otra vez el emparejamiento (401 enseguida), pedir el código no arma un bucle", async () => {
    vi.useFakeTimers();
    const m = nuevo();
    await m.nucleo.arrancar();
    const esperas: number[] = [];
    for (let i = 0; i < 3; i++) {
      m.sock.cierre(401);
      await vi.advanceTimersByTimeAsync(5);
      await get(m, "/qr"); // la pantalla sigue preguntando cada 2 s
      await asentar();
      esperas.push(espera(m));
      await vi.advanceTimersByTimeAsync(espera(m) + 1);
    }
    expect(esperas).toEqual([3000, 6000, 12_000]);
  });
});

describe("primer contacto: comprobar que el número tenga WhatsApp", () => {
  const enviarFrio = (m: M, para: string, frio = true) =>
    m.nucleo.manejar({ metodo: "POST", ruta: "/enviar", cuerpo: JSON.stringify({ para, chunks: ["Hola, te escribe Baby Caleb…"] }), frio });

  it("si el número no tiene WhatsApp NO sale nada: 422 «sin_whatsapp», y la respuesta se recuerda", async () => {
    const m = nuevoVinculado();
    const sock = await conectado(m);
    sock.sinWhatsApp.add("50761112222");
    const r = await enviarFrio(m, "50761112222");
    expect(r.status).toBe(422);
    expect(r.cuerpo).toMatchObject({ ok: false, motivo: "sin_whatsapp" });
    expect(sock.enviados).toHaveLength(0);
    expect(m.nucleo.estado.sinWhatsApp).toBe(1);
    await enviarFrio(m, "50761112222");
    expect(sock.llamadas.filter((l) => l.tipo === "onWhatsApp")).toHaveLength(1);
  });

  it("si el número existe, se envía; a quien ya nos escribió (sin la marca) ni se le pregunta", async () => {
    const m = nuevoVinculado();
    const sock = await conectado(m);
    expect((await enviarFrio(m, "50761112222")).status).toBe(200);
    expect((await enviarFrio(m, "50760261919", false)).status).toBe(200);
    expect(sock.llamadas.filter((l) => l.tipo === "onWhatsApp").map((l) => l.args)).toEqual([["50761112222"]]);
    expect(sock.enviados).toHaveLength(2);
  });

  it.each(["indefinido", "falla", "cuelga"] as const)("si no se puede saber (%s), no se escribe a ciegas: 503 para reintentar", async (modo) => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    const sock = await conectado(m);
    sock.modoOnWhatsApp = modo;
    const envio = enviarFrio(m, "50761112222");
    await vi.advanceTimersByTimeAsync(VERIFICAR_PLAZO_MS + 1000);
    const r = await envio;
    expect(r.status).toBe(503);
    expect(r.cuerpo).toMatchObject({ motivo: "sin_comprobar", reintentar_en_s: 60 });
    expect(sock.enviados).toHaveLength(0);
  });

  it("con la comprobación apagada (salida de emergencia) envía sin preguntar", async () => {
    const m = nuevoVinculado({ verificarFrios: false });
    const sock = await conectado(m);
    sock.sinWhatsApp.add("50761112222");
    expect((await enviarFrio(m, "50761112222")).status).toBe(200);
    expect(sock.llamadas.filter((l) => l.tipo === "onWhatsApp")).toHaveLength(0);
  });
});

describe("lo que se podía colgar tiene tope", () => {
  it("un envío que no termina no cuelga la fila: 502 dudoso (no se repite a ciegas) y la conexión enferma se recicla", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    const sock = await conectado(m);
    sock.colgarEnElEnvio = 2; // la segunda burbuja nunca termina
    const envio = post(m, "/enviar", { para: "50760261919", chunks: ["uno", "dos", "tres"] });
    await vi.advanceTimersByTimeAsync(PLAZOS_DE_ENVIO.textoMs + 5000);
    const r = await envio;
    expect(r.status).toBe(502);
    expect(r.cuerpo).toMatchObject({ ok: false, dudoso: true, parcial: true, enviados: { chunks: 1, medios: 0 } });
    expect(r.cuerpo.ids).toHaveLength(1);
    expect(typeof r.cuerpo.id_dudoso).toBe("string");
    expect(sock.ended).toBe(true); // se soltó ya: lo que quedó a medias no sale después por sorpresa
    expect(m.nucleo.estado.conexion).toBe("cerrada");
    await vi.advanceTimersByTimeAsync(3100);
    expect(m.baileys.makeWASocket).toHaveBeenCalledTimes(2);
    // La fila quedó libre: el siguiente envío no espera al colgado.
    m.sock.conexion({ connection: "open" });
    expect((await post(m, "/enviar", { para: "50760261919", chunks: ["cuatro"] })).status).toBe(200);
  });

  it("la foto de perfil que no llega en 8 s es «sin foto», no una petición colgada", async () => {
    vi.useFakeTimers();
    const m = nuevoVinculado();
    const sock = await conectado(m);
    (sock as any).profilePictureUrl = () => new Promise<never>(() => {});
    const r = post(m, "/foto-perfil", { para: "50760261919" });
    await vi.advanceTimersByTimeAsync(FOTO_PLAZO_MS + 100);
    expect((await r).status).toBe(404);
  });

  it("conPlazo: pasa lo que llega a tiempo y rechaza con palabras lo que no", async () => {
    vi.useFakeTimers();
    await expect(conPlazo(Promise.resolve(7), 1000, "algo")).resolves.toBe(7);
    const colgada = conPlazo(new Promise<never>(() => {}), 2000, "la versión");
    const esperada = expect(colgada).rejects.toThrow("la versión: no contestó en 2 s");
    await vi.advanceTimersByTimeAsync(2001);
    await esperada;
  });
});
