import { describe, expect, it, vi } from "vitest";
import { crearClienteKv, crearEstadoRemoto, ESPERAS_ESCRITURA_MS, EscritorObsoleto } from "../contenedor/lib/auth-remoto.mjs";
import { crearPuenteFalso } from "./ayuda/baileys";

// Las escrituras de la sesión (2026-12-10, «conectado pero sordo»): se reintentan, un 409 es definitivo y lo que no se
// guarda se avisa. Antes, un borrado rechazado pasaba por bueno y una escritura caída se perdía sin que nadie lo supiera.

const BufferJSON = { replacer: undefined as any, reviver: undefined as any };

function montar() {
  const puente = crearPuenteFalso();
  const dormido: number[] = [];
  const fallos: { e: Error; obsoleto: boolean; tipo: string }[] = [];
  const kv = crearClienteKv(puente as any, BufferJSON, {
    dormir: async (ms: number) => {
      dormido.push(ms);
    },
    alFallarEscritura: (e, d) => fallos.push({ e, ...d }),
  });
  return { puente, kv, dormido, fallos };
}

describe("crearClienteKv: escrituras con reintento", () => {
  it("un tropiezo de red o un 5xx se reintenta con las esperas de ESPERAS_ESCRITURA_MS y al final se guarda", async () => {
    const m = montar();
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length - 1, 503);
    await m.kv.lote({ escribir: { "session-1": "{}" } });
    expect(m.puente.kv.get("session-1")).toBe("{}");
    expect(m.dormido).toEqual(ESPERAS_ESCRITURA_MS.filter(Boolean));
    expect(m.fallos).toEqual([]);
    expect(m.kv.fallosDeLlaves).toBe(0);
  });

  it("si no se guarda tras todos los intentos: lanza, avisa con tipo «llaves» y lo cuenta", async () => {
    const m = montar();
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length); // error de red las cuatro veces
    await expect(m.kv.lote({ escribir: { "session-1": "{}" } })).rejects.toThrow("fetch failed");
    expect(m.fallos).toHaveLength(1);
    expect(m.fallos[0]).toMatchObject({ obsoleto: false, tipo: "llaves" });
    expect(m.kv.fallosDeLlaves).toBe(1);
  });

  it("un 409 (otro contenedor es el escritor vigente) no se reintenta: EscritorObsoleto al primer intento", async () => {
    const m = montar();
    m.puente.fallar(1, 409);
    await expect(m.kv.lote({ borrar: ["pre-key-1"] })).rejects.toBeInstanceOf(EscritorObsoleto);
    expect(m.dormido).toEqual([]);
    expect(m.fallos).toEqual([expect.objectContaining({ obsoleto: true, tipo: "llaves" })]);
  });

  it("un 4xx que no es 408/429 tampoco se reintenta (repetir no arregla un cuerpo o un token)", async () => {
    const m = montar();
    m.puente.fallar(1, 400);
    await expect(m.kv.set("creds", { a: 1 })).rejects.toThrow("400");
    expect(m.dormido).toEqual([]);
    expect(m.fallos[0]).toMatchObject({ obsoleto: false, tipo: "creds" });
    expect(m.kv.fallosDeLlaves).toBe(0); // las credenciales no son llaves
  });

  it("del MIRA la respuesta: un borrado rechazado ya no pasa por bueno", async () => {
    const m = montar();
    m.puente.kv.set("creds", "{}");
    m.puente.fallar(ESPERAS_ESCRITURA_MS.length, 500);
    await expect(m.kv.del("creds")).rejects.toThrow("500");
    expect(m.puente.kv.has("creds")).toBe(true);
    expect(m.fallos[0]).toMatchObject({ tipo: "creds" });
  });

  it("una lectura no se reintenta ni avisa: quien lee decide", async () => {
    const m = montar();
    m.puente.fallar(1, 503);
    await expect(m.kv.lote({ leer: ["session-1"] })).rejects.toThrow("503");
    expect(m.fallos).toEqual([]);
    expect(m.dormido).toEqual([]);
  });

  it("si quien escucha el aviso lanza, la escritura igual informa su propio error", async () => {
    const puente = crearPuenteFalso();
    const kv = crearClienteKv(puente as any, BufferJSON, {
      dormir: async () => {},
      alFallarEscritura: () => {
        throw new Error("el que escucha se rompió");
      },
    });
    puente.fallar(1, 409);
    await expect(kv.set("session-1", {})).rejects.toBeInstanceOf(EscritorObsoleto);
  });
});

describe("crearEstadoRemoto: un contenedor nuevo relee lo guardado (sin QR)", () => {
  it("las llaves que guardó el anterior se leen igual desde otro cliente", async () => {
    const puente = crearPuenteFalso();
    const baileys = { BufferJSON, initAuthCreds: vi.fn(() => ({ registrationId: 1 })), proto: { Message: { AppStateSyncKeyData: { fromObject: (x: unknown) => x } } } };
    const uno = await crearEstadoRemoto(crearClienteKv(puente as any, BufferJSON), baileys);
    uno.state.creds.me = { id: "50760269999:3@s.whatsapp.net" };
    await uno.saveCreds();
    await uno.state.keys.set({ session: { "507602619.0": { abierta: true } } });

    const dos = await crearEstadoRemoto(crearClienteKv(puente as any, BufferJSON), baileys);
    expect(dos.veniaGuardada).toBe(true);
    expect(dos.state.creds.me.id).toBe("50760269999:3@s.whatsapp.net");
    expect(await dos.state.keys.get("session", ["507602619.0"])).toEqual({ "507602619.0": { abierta: true } });
    expect(baileys.initAuthCreds).toHaveBeenCalledOnce(); // solo el primero, que no tenía nada guardado
  });
});
