import { describe, expect, it, vi } from "vitest";
import { esIlegible, REGISTRO_DE_FALLO_AL_DESCIFRAR, SIN_MENSAJE_EN_EL_NODO, STUB_CIPHERTEXT, vigilarDescifrado } from "../contenedor/lib/ilegibles.mjs";
import { CLIENTE, msgTexto } from "./ayuda/baileys";

const stub = (parametro?: string) => ({
  key: { remoteJid: CLIENTE, fromMe: false, id: "ILEGIBLE1" },
  messageStubType: STUB_CIPHERTEXT,
  messageStubParameters: parametro === undefined ? [] : [parametro],
});

describe("esIlegible: el «stub» de un mensaje que no se pudo descifrar", () => {
  it("CIPHERTEXT sin contenido, con cualquier error de descifrado", () => {
    expect(esIlegible(stub("Bad MAC"))).toBe(true);
    expect(esIlegible(stub("No session record"))).toBe(true);
    expect(esIlegible(stub())).toBe(true);
  });
  it("no: un mensaje normal, otro tipo de stub, o el de «clic a WhatsApp» que llegó sin cifrar", () => {
    expect(esIlegible(msgTexto("hola"))).toBe(false);
    expect(esIlegible({ ...stub("Bad MAC"), messageStubType: 1 })).toBe(false);
    expect(esIlegible(stub(SIN_MENSAJE_EN_EL_NODO))).toBe(false);
    expect(esIlegible(null)).toBe(false);
  });
});

describe("vigilarDescifrado: el logger que cuenta los «failed to decrypt message»", () => {
  it("avisa con la llave del mensaje y sigue escribiendo en el logger de siempre", () => {
    const base = { error: vi.fn(), info: vi.fn(), level: "silent" };
    const alFallar = vi.fn();
    const logger = vigilarDescifrado(base, alFallar);
    const llave = { remoteJid: CLIENTE, id: "X1", fromMe: false };
    logger.error({ key: llave, err: new Error("Key used already or never filled") }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    expect(alFallar).toHaveBeenCalledWith(llave);
    expect(base.error).toHaveBeenCalledOnce();
    logger.error({ key: llave }, "otra cosa");
    logger.info({ key: llave }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    expect(alFallar).toHaveBeenCalledOnce(); // solo ese registro, y solo como error
    expect(base.info).toHaveBeenCalledOnce();
    expect(logger.level).toBe("silent");
  });

  it("los hijos (Baileys crea varios) también avisan", () => {
    const hijo = { error: vi.fn() };
    const base = { error: vi.fn(), child: vi.fn(() => hijo) };
    const alFallar = vi.fn();
    const nieto = vigilarDescifrado(base, alFallar).child({ class: "x" }).child({});
    nieto.error({ key: { id: "Y" } }, REGISTRO_DE_FALLO_AL_DESCIFRAR);
    expect(alFallar).toHaveBeenCalledWith({ id: "Y" });
  });

  it("contar nunca rompe a Baileys, y un logger sin métodos (las pruebas usan {}) no falla", () => {
    const logger = vigilarDescifrado({}, () => {
      throw new Error("roto");
    });
    expect(() => logger.error({ key: { id: "Z" } }, REGISTRO_DE_FALLO_AL_DESCIFRAR)).not.toThrow();
    expect(() => logger.child({}).error({}, "x")).not.toThrow();
  });
});
